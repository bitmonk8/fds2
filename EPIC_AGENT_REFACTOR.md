# Epic Agent Refactor - Design Proposal

## Motivation

The current `ClaudeClient` class has accumulated technical debt:

1. **Misleading name** - "ClaudeClient" suggests it wraps `ClaudeSDKClient`, but it actually wraps the `query()` function
2. **Vestigial session management** - Tracks `_session_id` and exposes `continue_session` parameter, but never uses them (all calls use `continue_session=False` since commit 7d94f0a)
3. **Mixed responsibilities** - Combines configuration, metrics tracking, event emission, and invocation logic
4. **Wrong SDK primitive** - Uses `query()` for one-shot queries when the architecture suggests multi-turn conversations
5. **Unclear ownership** - Not obvious whether ClaudeClient owns the conversation or just provides infrastructure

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
2. **Dependency Injection** - Factory injects dependencies into Agent
3. **Explicit Conversations** - Agent instance = one multi-turn conversation
4. **Context Management** - Agent supports `async with` for resource cleanup
5. **Correct SDK Primitive** - Agent wraps `ClaudeSDKClient` (not `query()`)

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

**Responsibility:** Event emission abstraction (rename/alias of current `EventEmitter`).

```python
# This is just a type alias/rename for clarity
AgentEvents = EventEmitter

# Or, if we want explicit interface:
class AgentEvents(Protocol):
    """Protocol for agent event emission."""

    def activity_update(self, message: str) -> None: ...
    def log_message(self, level: str, message: str) -> None: ...
    def stream_text(self, text: str) -> None: ...
    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None: ...
    def claude_started(self, preview: str) -> None: ...
    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None: ...
```

**Rationale:**
- Makes the event emission interface explicit
- Provides clear contract for what events Agent can emit
- Allows multiple implementations (LoggingEmitter, TuiEmitter)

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

**Responsibility:** Wrap `ClaudeSDKClient` for multi-turn conversations with streaming and metrics tracking.

```python
class Agent:
    """Agent wrapping ClaudeSDKClient for multi-turn conversations.

    Each Agent instance represents one conversation session.
    Use async context manager for automatic resource cleanup.

    Example:
        async with agent_factory.create_agent() as agent:
            await agent.query("First question")
            response1 = await agent.receive_response()

            await agent.query("Follow-up question")
            response2 = await agent.receive_response()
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

    async def connect(self, initial_prompt: str | None = None) -> None:
        """Connect to Claude Code with optional initial prompt."""
        if self._connected:
            return

        self._config.events.log_message("DEBUG", "Connecting to Claude Code...")
        await self._client.connect(prompt=initial_prompt)
        self._connected = True

    async def query(self, prompt: str) -> None:
        """Send a query in this conversation.

        Args:
            prompt: The message to send to Claude

        Raises:
            RuntimeError: If not connected (use async with or call connect())
        """
        if not self._connected:
            raise RuntimeError("Agent not connected. Use async with or call connect()")

        # Emit events
        preview = prompt[:100] + "..." if len(prompt) > 100 else prompt
        self._config.events.claude_started(preview)

        # Send query to Claude
        await self._client.query(prompt)

    async def receive_response(self) -> str:
        """Receive response from Claude and collect metrics.

        Returns:
            The complete text response from Claude
        """
        if not self._connected:
            raise RuntimeError("Agent not connected")

        import time
        start_time = time.time()

        full_result = ""
        input_tokens = 0
        output_tokens = 0
        cached_tokens = 0
        cost_usd = 0.0

        # Stream response and collect metrics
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

        duration_ms = int((time.time() - start_time) * 1000)

        # Record metrics
        self._config.metrics.record_invocation(
            input_tokens,
            output_tokens,
            cached_tokens,
            cost_usd,
        )

        # Emit completion event
        self._config.events.claude_completed(
            cost_usd,
            duration_ms,
            input_tokens,
            output_tokens,
            cached_tokens,
        )

        return full_result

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
2. Tasks create `Agent` instances via factory with config overrides
3. Example:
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
           await agent.query(prompt)
           result = await agent.receive_response()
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
    await agent.query("Hello")
    response = await agent.receive_response()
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
    await agent.query("What is the capital of France?")
    response1 = await agent.receive_response()

    # Follow-up (Claude remembers context!)
    await agent.query("What's the population?")
    response2 = await agent.receive_response()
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
    await agent.query(prompt)
    result = await agent.receive_response()
    # Metrics automatically tracked
```

**Improvements:**
- Context manager makes resource management explicit
- No `continue_session` confusion (Agent = conversation)
- Metrics tracking automatic
- Using `ClaudeSDKClient` under the hood (multi-turn primitive)
- Clear conversation scope

---

## Open Questions

### 1. Should Agent support one-shot mode?

**Option A:** Agent always connects/disconnects (current design)
```python
async with factory.create_agent() as agent:
    await agent.query("one shot")
    result = await agent.receive_response()
```

**Option B:** Add convenience method for one-shot
```python
result = await factory.query_once("one shot", model="sonnet")
```

**Recommendation:** Start with Option A (purity), add Option B if needed.

### 2. Should we keep retry logic?

Current `ClaudeClient` has exponential backoff retry logic. Should `Agent` inherit this?

**Option A:** Agent does retries (duplicates SDK retry logic)
**Option B:** Rely on SDK's internal retries
**Option C:** Factory-level retry wrapper

**Recommendation:** Option B (SDK handles it), add Option C if needed.

### 3. How to handle streaming input?

ClaudeSDKClient supports streaming input via `AsyncIterable[dict]`. Should Agent expose this?

**Option A:** Agent.query() accepts `str | AsyncIterable[dict]`
**Option B:** Separate `Agent.stream_query()` method
**Option C:** Don't expose (YAGNI)

**Recommendation:** Option C initially (epic doesn't use streaming input).

---

## Implementation Checklist

- [ ] Create `agent_metrics.py` with `AgentMetrics` class
- [ ] Create type alias `AgentEvents = EventEmitter` in `event_emitter.py`
- [ ] Create `agent_config.py` with `AgentConfig` class
- [ ] Create `agent.py` with `Agent` class
- [ ] Create `agent_factory.py` with `AgentFactory` class
- [ ] Write unit tests for each class
- [ ] Update `BaseTask` to accept `AgentFactory`
- [ ] Update all task types (`ExploreTask`, `ResearchTask`, `DesignTask`, `ImplementationTask`)
- [ ] Update `Orchestrator` to create `AgentFactory`
- [ ] Update `Replanner` to accept `AgentFactory`
- [ ] Remove `claude_client.py`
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
