# Epic Agent Refactor - Design Proposal

## Motivation

The current `ClaudeClient` class has accumulated technical debt:

1. **Misleading name** - "ClaudeClient" suggests it wraps `ClaudeSDKClient`, but it actually wraps the `query()` function
2. **Vestigial session management** - Tracks `_session_id` and exposes `continue_session` parameter, but never uses them (all calls use `continue_session=False` since commit 7d94f0a)
3. **Mixed responsibilities** - Combines configuration, metrics tracking, event emission, and invocation logic
4. **Wrong SDK primitive** - Uses `query()` for one-shot queries when the architecture suggests multi-turn conversations
5. **Unclear ownership** - Not obvious whether ClaudeClient owns the conversation or just provides infrastructure

## Dependencies

This design depends on the **Claude Agent SDK** for Python:
- Package: `claude-agent-sdk` (install via `pip install claude-agent-sdk`)
- Documentation: https://platform.claude.com/docs/en/agent-sdk/python

### SDK API Reference

**Imports:**
```python
from claude_agent_sdk import (
    ClaudeSDKClient,
    ClaudeAgentOptions,
    AssistantMessage,
    TextBlock,
    ToolUseBlock,
    ToolResultBlock,
    ResultMessage,
)
```

**ClaudeAgentOptions (relevant fields):**
```python
@dataclass
class ClaudeAgentOptions:
    cwd: str | Path | None = None
    model: str | None = None
    permission_mode: str | None = None  # "default" | "acceptEdits" | "plan" | "bypassPermissions"
    allowed_tools: list[str] = field(default_factory=list)
    max_turns: int | None = None
    system_prompt: str | SystemPromptPreset | None = None
```

**ClaudeSDKClient methods:**
```python
class ClaudeSDKClient:
    def __init__(self, options: ClaudeAgentOptions | None = None)
    async def connect(self, prompt: str | None = None) -> None
    async def query(self, prompt: str, session_id: str = "default") -> None  # Returns None!
    async def receive_response(self) -> AsyncIterator[Message]  # Use this to get messages
    async def interrupt(self) -> None
    async def disconnect(self) -> None
```

**Critical SDK behavior:** `ClaudeSDKClient.query()` returns `None`. To receive messages, call `receive_response()` after `query()`.

**Message types:**
```python
@dataclass
class AssistantMessage:
    content: list[ContentBlock]  # TextBlock | ToolUseBlock | ToolResultBlock
    model: str

@dataclass
class TextBlock:
    text: str

@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]

@dataclass
class ResultMessage:
    duration_ms: int
    duration_api_ms: int
    is_error: bool
    num_turns: int
    session_id: str
    total_cost_usd: float | None = None
    usage: dict[str, Any] | None = None  # {"input_tokens": int, "output_tokens": int, "cache_read_input_tokens": int}
    result: str | None = None
```

The Agent class wraps `ClaudeSDKClient` and uses `query()` + `receive_response()` for streaming.

---

## Proposed Architecture

Replace `ClaudeClient` with a five-class design that separates concerns:

```
AgentFactory (creates agents with config)
    │
    ├─> AgentConfig (configuration with defaults/overrides)
    ├─> AgentMetrics (token tracking, costs, session count)
    └─> AgentEvents (event emission abstraction)
         │
         └─> Agent (wraps ClaudeSDKClient, represents conversation)
```

### Design Principles

1. **Separation of Concerns** - Each class has single responsibility
2. **Dependency Injection** - Tasks receive `AgentFactory`, not shared agents
3. **Agent Ownership** - Each consumer creates and owns its own agents via factory (agents are not shared)
4. **Explicit Conversations** - Agent instance = one multi-turn conversation
5. **Context Management** - Agent supports `async with` for resource cleanup
6. **Correct SDK Primitive** - Agent wraps `ClaudeSDKClient` (not `query()`)
7. **Minimal Error Handling** - Let unexpected errors crash; only handle specific retryable cases (connection errors, rate limits)

---

## Class Specifications

### 1. AgentMetrics

**Responsibility:** Track token usage, costs, and session statistics.

```python
@dataclass
class TokenMetrics:
    """Token usage statistics."""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0

    def add(self, input_tok: int, output_tok: int, cached_tok: int) -> None:
        """Add tokens from a response."""
        self.input_tokens += input_tok
        self.output_tokens += output_tok
        self.cached_tokens += cached_tok


class AgentMetrics:
    """Metrics aggregation for agent invocations."""

    def __init__(self):
        self.tokens = TokenMetrics()
        self.session_count: int = 0
        self.total_cost_usd: float = 0.0

    def record_invocation(
        self,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        cost_usd: float,
    ) -> None:
        """Record metrics from a single invocation."""
        self.tokens.add(input_tokens, output_tokens, cached_tokens)
        self.session_count += 1
        self.total_cost_usd += cost_usd

    def get_summary(self) -> dict[str, Any]:
        """Get metrics summary for reporting."""
        return {
            "input_tokens": self.tokens.input_tokens,
            "output_tokens": self.tokens.output_tokens,
            "cached_tokens": self.tokens.cached_tokens,
            "session_count": self.session_count,
            "total_cost_usd": self.total_cost_usd,
        }
```

**Rationale:**
- Encapsulates all metrics logic in one place
- Can be passed to tasks/orchestrator for aggregation
- Immutable summary method for reporting

---

### 2. AgentEvents

**Responsibility:** Event delegation - receives events from Agent and forwards to receivers.

**Note:** The existing `EventEmitter` is misnamed - it's actually a receiver/handler. This refactor clarifies the roles:
- `AgentEvents` - Emits/delegates events (used by Agent)
- `EventEmitter` (existing) - Receives/handles events (rename to `EventReceiver` is out of scope)

**Required EventEmitter interface (verified against `tools/epic/event_emitter.py`):**
```python
class EventEmitter(ABC):
    @abstractmethod
    def activity_update(self, message: str) -> None: ...
    @abstractmethod
    def log_message(self, level: str, message: str) -> None: ...
    @abstractmethod
    def stream_text(self, text: str) -> None: ...
    @abstractmethod
    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None: ...
    @abstractmethod
    def claude_started(self, prompt: str) -> None: ...
    @abstractmethod
    def claude_completed(self, cost_usd: float, duration_ms: int, input_tokens: int, output_tokens: int, cached_tokens: int) -> None: ...
```

```python
class AgentEvents:
    """Event delegator for Agent.

    Receives events from Agent and forwards to one or more receivers.
    Wraps the existing EventEmitter (which acts as a receiver).
    """

    def __init__(self, receiver: EventEmitter):
        """Initialize with event receiver.

        Args:
            receiver: EventEmitter instance to forward events to
        """
        self._receiver = receiver

    def activity_update(self, message: str) -> None:
        """Forward activity update to receiver."""
        self._receiver.activity_update(message)

    def log_message(self, level: str, message: str) -> None:
        """Forward log message to receiver."""
        self._receiver.log_message(level, message)

    def stream_text(self, text: str) -> None:
        """Forward streamed text to receiver."""
        self._receiver.stream_text(text)

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        """Forward tool use event to receiver."""
        self._receiver.stream_tool_use(tool_name, tool_input, status)

    def claude_started(self, prompt: str) -> None:
        """Forward claude started event to receiver."""
        self._receiver.claude_started(prompt)

    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None:
        """Forward completion event to receiver."""
        self._receiver.claude_completed(
            cost_usd, duration_ms, input_tokens, output_tokens, cached_tokens
        )
```

**Rationale:**
- Clear separation: Agent emits → AgentEvents delegates → EventEmitter receives
- Wrapper allows future extension (multiple receivers, filtering, buffering)
- Does not require renaming existing EventEmitter (out of scope)

---

### 3. AgentConfig

**Responsibility:** Hold agent configuration (project root, model, metrics, events).

```python
@dataclass
class AgentConfig:
    """Configuration for agent instances."""

    project_root: Path
    metrics: AgentMetrics
    events: AgentEvents
    model: str | None = None

    # Additional configuration options
    permission_mode: str = "bypassPermissions"
    allowed_tools: list[str] | None = None
    max_turns: int | None = None
    system_prompt: str | None = None

    # Retry configuration
    max_retries: int = 3
    initial_retry_delay: float = 1.0  # seconds
    max_retry_delay: float = 30.0  # seconds
    retry_multiplier: float = 2.0

    def with_overrides(self, **overrides) -> "AgentConfig":
        """Create new config with overrides applied."""
        from dataclasses import replace
        return replace(self, **overrides)
```

**Rationale:**
- Centralizes all configuration in one immutable structure
- `with_overrides()` enables functional-style config modification
- Dependency injection ready (metrics, events passed in)

---

### 4. Agent

**Responsibility:** Wrap `ClaudeSDKClient` for multi-turn conversations with streaming, metrics tracking, and retry logic.

```python
class Agent:
    """Agent wrapping ClaudeSDKClient for multi-turn conversations.

    Each Agent instance represents one conversation session.
    Use async context manager for automatic resource cleanup.

    Example:
        async with agent_factory.create_agent() as agent:
            response1 = await agent.query("First question")
            response2 = await agent.query("Follow-up question")
    """

    def __init__(
        self,
        config: AgentConfig,
        client: ClaudeSDKClient,
    ):
        """Initialize agent (use AgentFactory.create_agent() instead)."""
        self._config = config
        self._client = client
        self._connected = False

    async def __aenter__(self) -> "Agent":
        """Enter async context - connect to Claude."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Exit async context - disconnect from Claude."""
        await self.disconnect()

    async def connect(self) -> None:
        """Connect to Claude Code."""
        if self._connected:
            return

        self._config.events.log_message("DEBUG", "Connecting to Claude Code...")
        await self._client.connect()
        self._connected = True

    async def query(self, prompt: str) -> str:
        """Send a query and receive response with retry logic.

        Args:
            prompt: The message to send to Claude

        Returns:
            The complete text response from Claude

        Raises:
            RuntimeError: If not connected (use async with or call connect())
            SystemExit: On fatal errors (non-retryable failures)
        """
        if not self._connected:
            raise RuntimeError("Agent not connected. Use async with or call connect()")

        import time

        # Emit start event
        self._config.events.claude_started(prompt)

        start_time = time.time()

        # Send query and receive response with retry
        try:
            full_result, metrics = await self._retry_with_backoff(
                lambda: self._execute_query(prompt),
                "query"
            )
        except Exception as e:
            # Fatal error - emit event and terminate
            duration_ms = int((time.time() - start_time) * 1000)
            self._config.events.log_message("ERROR", f"Fatal agent error: {e}")
            self._config.events.claude_completed(0.0, duration_ms, 0, 0, 0)
            import sys
            sys.exit(f"Agent fatal error: {e}. See logs for details.")

        duration_ms = int((time.time() - start_time) * 1000)

        # Record metrics
        self._config.metrics.record_invocation(
            metrics["input_tokens"],
            metrics["output_tokens"],
            metrics["cached_tokens"],
            metrics["cost_usd"],
        )

        # Emit completion event
        self._config.events.claude_completed(
            metrics["cost_usd"],
            duration_ms,
            metrics["input_tokens"],
            metrics["output_tokens"],
            metrics["cached_tokens"],
        )

        return full_result

    async def _execute_query(self, prompt: str) -> tuple[str, dict]:
        """Execute query and stream response (internal, called by retry logic).

        Returns:
            Tuple of (result_text, metrics_dict)
        """
        full_result = ""
        input_tokens = 0
        output_tokens = 0
        cached_tokens = 0
        cost_usd = 0.0

        # Send query (returns None - must use receive_response())
        await self._client.query(prompt)

        # Stream response
        async for message in self._client.receive_response():
            # Handle different message types
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        full_result += block.text
                        self._config.events.stream_text(block.text)
                    elif isinstance(block, ToolUseBlock):
                        self._config.events.stream_tool_use(
                            block.name,
                            block.input,
                            "running"
                        )

            elif isinstance(message, ResultMessage):
                # Extract metrics from result
                if message.usage:
                    input_tokens = message.usage.get("input_tokens", 0)
                    output_tokens = message.usage.get("output_tokens", 0)
                    cached_tokens = message.usage.get("cache_read_input_tokens", 0)

                if message.total_cost_usd:
                    cost_usd = message.total_cost_usd

        metrics = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cached_tokens": cached_tokens,
            "cost_usd": cost_usd,
        }

        return full_result, metrics

    async def _retry_with_backoff(self, operation, operation_name: str) -> Any:
        """Execute operation with exponential backoff retry.

        Retries on transient failures (connection errors, rate limits).
        Does not retry on permanent failures (invalid request, auth errors).
        """
        import asyncio

        delay = self._config.initial_retry_delay
        last_error = None

        for attempt in range(self._config.max_retries + 1):
            try:
                return await operation()
            except Exception as e:
                last_error = e
                if not self._is_retryable(e) or attempt == self._config.max_retries:
                    raise
                self._config.events.log_message(
                    "WARNING",
                    f"{operation_name} failed (attempt {attempt + 1}), retrying in {delay:.1f}s: {e}"
                )
                await asyncio.sleep(delay)
                delay = min(delay * self._config.retry_multiplier, self._config.max_retry_delay)

        raise last_error  # Should not reach here

    def _is_retryable(self, error: Exception) -> bool:
        """Determine if error is transient and worth retrying."""
        # Retry on connection errors, timeouts, rate limits (529, 503)
        # Do not retry on auth errors (401, 403), bad requests (400)
        error_str = str(error).lower()
        retryable_patterns = ["timeout", "connection", "rate limit", "529", "503", "overloaded"]
        return any(pattern in error_str for pattern in retryable_patterns)

    async def interrupt(self) -> None:
        """Interrupt current Claude execution."""
        if not self._connected:
            raise RuntimeError("Agent not connected")
        await self._client.interrupt()

    async def disconnect(self) -> None:
        """Disconnect from Claude Code."""
        if not self._connected:
            return

        self._config.events.log_message("DEBUG", "Disconnecting from Claude Code...")
        await self._client.disconnect()
        self._connected = False

    @property
    def config(self) -> AgentConfig:
        """Get agent configuration."""
        return self._config
```

**Rationale:**
- Uses `ClaudeSDKClient` for true multi-turn conversations
- Context manager ensures proper cleanup
- Each Agent instance = one conversation (clear ownership)
- Streaming and metrics built-in
- Events emitted at appropriate lifecycle points

---

### 5. AgentFactory

**Responsibility:** Create Agent instances with configuration management.

```python
class AgentFactory:
    """Factory for creating Agent instances with dependency injection.

    Example:
        # Setup factory with defaults
        metrics = AgentMetrics()
        events = LoggingEmitter()
        factory = AgentFactory(
            project_root=Path("/project"),
            metrics=metrics,
            events=events,
            default_model="claude-sonnet-4-5-20250929",
        )

        # Create agents with config overrides
        async with factory.create_agent() as agent:
            # Uses default model
            await agent.query("Hello")

        async with factory.create_agent(model="claude-opus-4-5") as agent:
            # Uses Opus override
            await agent.query("Complex task")
    """

    def __init__(
        self,
        project_root: Path,
        metrics: AgentMetrics,
        events: AgentEvents,
        default_model: str | None = None,
        default_permission_mode: str = "bypassPermissions",
        default_allowed_tools: list[str] | None = None,
    ):
        """Initialize factory with default configuration.

        Args:
            project_root: Project working directory
            metrics: Shared metrics instance for all agents
            events: Shared event emitter for all agents
            default_model: Default Claude model to use
            default_permission_mode: Default permission mode
            default_allowed_tools: Default allowed tools list
        """
        self._default_config = AgentConfig(
            project_root=project_root,
            metrics=metrics,
            events=events,
            model=default_model,
            permission_mode=default_permission_mode,
            allowed_tools=default_allowed_tools,
        )

    def create_agent(
        self,
        model: str | None = None,
        permission_mode: str | None = None,
        allowed_tools: list[str] | None = None,
        max_turns: int | None = None,
        system_prompt: str | None = None,
    ) -> Agent:
        """Create a new Agent instance with optional config overrides.

        Args:
            model: Override default model
            permission_mode: Override permission mode
            allowed_tools: Override allowed tools
            max_turns: Override max turns
            system_prompt: Override system prompt

        Returns:
            Agent instance ready for use with async context manager
        """
        # Build config with overrides
        overrides = {}
        if model is not None:
            overrides["model"] = model
        if permission_mode is not None:
            overrides["permission_mode"] = permission_mode
        if allowed_tools is not None:
            overrides["allowed_tools"] = allowed_tools
        if max_turns is not None:
            overrides["max_turns"] = max_turns
        if system_prompt is not None:
            overrides["system_prompt"] = system_prompt

        config = self._default_config.with_overrides(**overrides)

        # Create ClaudeSDKClient with config
        from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions

        options = ClaudeAgentOptions(
            cwd=str(config.project_root),
            model=config.model,
            permission_mode=config.permission_mode,
            allowed_tools=config.allowed_tools or [],
            max_turns=config.max_turns,
            system_prompt=config.system_prompt,
        )

        client = ClaudeSDKClient(options=options)

        return Agent(config=config, client=client)
```

**Rationale:**
- Encapsulates agent creation logic
- Dependency injection (metrics, events shared across agents)
- Clean override mechanism (only specify what changes)
- Default configuration in one place

---

## Migration Path

### Phase 1: Introduce New Classes (Parallel)

1. Add `AgentMetrics`, `AgentEvents`, `AgentConfig` classes
2. Add `AgentFactory` and `Agent` classes
3. Keep existing `ClaudeClient` working

### Phase 2: Migrate Tasks

1. Update `BaseTask` to accept `AgentFactory` instead of `ClaudeClient`
2. Tasks create their own `Agent` instances via factory (agents are not shared)
3. Each task owns its agent's lifecycle via context manager
4. Example:
   ```python
   # Old (BaseTask with ClaudeClient)
   async def execute(self):
       response = await self.claude_client.invoke(
           prompt,
           continue_session=False,
           model=resolve_model("sonnet")
       )

   # New (BaseTask with AgentFactory)
   async def execute(self):
       async with self.agent_factory.create_agent(
           model=resolve_model("sonnet")
       ) as agent:
           result = await agent.query(prompt)
   ```

### Phase 3: Update Orchestrator

1. Replace `ClaudeClient` creation with `AgentFactory`
2. Pass factory to tasks instead of client
3. Metrics aggregation still works (shared `AgentMetrics` instance)

### Phase 4: Remove ClaudeClient

1. Delete `claude_client.py`
2. Clean up imports

---

## Benefits

### 1. Correct Abstraction

- **Agent = Conversation** - Crystal clear what an agent represents
- **ClaudeSDKClient** - Using the right SDK primitive for multi-turn

### 2. Separation of Concerns

- **AgentMetrics** - Pure metrics tracking logic
- **AgentEvents** - Pure event emission interface
- **AgentConfig** - Pure configuration holder
- **Agent** - Pure conversation orchestration
- **AgentFactory** - Pure construction logic

### 3. Explicit Resource Management

```python
async with agent_factory.create_agent() as agent:
    # Agent connected
    response = await agent.query("Hello")
    # Agent automatically disconnected
```

### 4. Flexible Configuration

```python
# Default config
async with factory.create_agent() as agent:
    await agent.query("Simple task")

# Opus override for complex task
async with factory.create_agent(model="opus") as agent:
    await agent.query("Complex task")

# Read-only agent
async with factory.create_agent(
    permission_mode="default",
    allowed_tools=["Read", "Grep", "Glob"]
) as agent:
    await agent.query("Analyze codebase")
```

### 5. True Multi-Turn Support

```python
async with factory.create_agent() as agent:
    # First question
    response1 = await agent.query("What is the capital of France?")

    # Follow-up (Claude remembers context!)
    response2 = await agent.query("What's the population?")
```

### 6. Testability

- Mock `AgentFactory` to inject test agents
- Mock `AgentEvents` to verify event emissions
- Mock `AgentMetrics` to verify tracking
- Agent becomes easy to test in isolation

---

## Code Examples

### Current Pattern (with ClaudeClient)

```python
# In ImplementationTask
response = await self.claude_client.invoke(
    prompt,
    continue_session=False,  # Always False! Vestigial parameter
    model=resolve_model("sonnet")
)
self.track_tokens(response)
```

**Problems:**
- `continue_session=False` is misleading (implies choice)
- Token tracking manual
- No clear conversation boundaries
- Using `query()` under the hood (one-shot primitive)

### Proposed Pattern (with Agent)

```python
# In ImplementationTask
async with self.agent_factory.create_agent(
    model=resolve_model("sonnet")
) as agent:
    result = await agent.query(prompt)
    # Metrics automatically tracked
```

**Improvements:**
- Context manager makes resource management explicit
- No `continue_session` confusion (Agent = conversation)
- Metrics tracking automatic
- Using `ClaudeSDKClient` under the hood (multi-turn primitive)
- Clear conversation scope

---

## Design Decisions

### 1. One-shot mode

**Decision: No convenience method.** Always use async context manager, even for single queries.

```python
async with factory.create_agent() as agent:
    result = await agent.query("one shot")
```

Rationale: Consistent API, explicit resource management, no special cases.

### 2. Retry logic

**Decision: Agent implements retries.** Agent includes exponential backoff retry logic for transient failures.

Rationale: Provides consistent retry behavior regardless of SDK implementation details.

### 3. Streaming input

**Decision: Not supported (YAGNI).** Agent.query() accepts `str` only.

Rationale: Epic doesn't use streaming input. Add later if needed.

### 4. Error handling

**Decision: Fatal errors terminate the application.**

On non-retryable errors:
1. Emit `log_message("ERROR", ...)` with error details
2. Emit `claude_completed(...)` with zero metrics to ensure event stream is consistent
3. Call `sys.exit()` with short error message referring to logs

Rationale: Epic tasks should not silently fail or partially succeed. A fatal agent error indicates a fundamental problem (auth failure, invalid config, SDK error) that cannot be recovered. Terminating immediately with clear logs is preferable to propagating exceptions that may be caught incorrectly.

### 5. Thread safety

**Decision: Not thread-safe (single-threaded by design).**

`AgentMetrics` uses simple integer/float operations without locking. This is acceptable because epic executes tasks sequentially in a single thread.

Rationale: Adding thread safety would add complexity for no benefit. Epic's orchestrator runs one task at a time.

---

## Implementation Checklist

**Phase 1: New module `tools/epic/agent/`**
- [ ] Create `tools/epic/agent/__init__.py` (exports public API)
- [ ] Create `tools/epic/agent/metrics.py` with `AgentMetrics`, `TokenMetrics`
- [ ] Create `tools/epic/agent/events.py` with `AgentEvents` class
- [ ] Create `tools/epic/agent/config.py` with `AgentConfig`
- [ ] Create `tools/epic/agent/agent.py` with `Agent`
- [ ] Create `tools/epic/agent/factory.py` with `AgentFactory`

**Phase 2: Validation**
- [ ] Python syntax validation: `python -m py_compile tools/epic/agent/*.py`
- [ ] Import validation: `python -c "from tools.epic.agent import Agent, AgentFactory, AgentConfig, AgentMetrics, AgentEvents"`
- [ ] Manual smoke test with real Claude interaction

**Note:** Epic is single-threaded. No thread safety considerations required for `AgentMetrics`.

**Phase 3: Migration**
- [ ] Update `BaseTask` to accept `AgentFactory`
- [ ] Update all task types (`ExploreTask`, `ResearchTask`, `DesignTask`, `ImplementationTask`)
- [ ] Update `Orchestrator` to create `AgentFactory`
- [ ] Update `Replanner` to accept `AgentFactory`

**Phase 4: Cleanup**
- [ ] Remove `tools/epic/claude/claude_client.py`
- [ ] Update documentation

---

## Alternative Considered: Keep ClaudeClient

**Why not just fix ClaudeClient?**

1. Remove `continue_session` parameter
2. Remove `_session_id` tracking
3. Rename to `ClaudeInvoker`

**Rejection rationale:**
- Still uses wrong primitive (`query()` vs `ClaudeSDKClient`)
- Still mixes concerns (config, metrics, events, invocation)
- Doesn't make conversation boundaries explicit
- Misses opportunity for better architecture

The proposed design is cleaner long-term investment.
