# Epic Tool Upgrade - Implementation Plan

## Overview

Three goals, implemented in dependency order:
1. **Phase 1**: Token Metrics + Event Fixes (foundation)
2. **Phase 2**: Hierarchical Tree View
3. **Phase 3**: Live Activity Streaming

---

## Phase 1: Token Metrics + Event Fixes

### Step 1.1: Add TokenMetrics to State

**File**: `tools/epic/state.py`

```python
@dataclass
class TokenMetrics:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0

    def add(self, input_t: int, output_t: int, cached_t: int) -> None:
        self.input_tokens += input_t
        self.output_tokens += output_t
        self.cached_tokens += cached_t

@dataclass
class EpicState:
    # ... existing fields ...
    token_metrics: TokenMetrics = field(default_factory=TokenMetrics)
```

### Step 1.2: Extend ClaudeResponse with Token Counts

**File**: `tools/epic/claude_client.py`

```python
@dataclass
class ClaudeResponse:
    result: str
    is_error: bool
    cost_usd: float
    duration_ms: int
    session_id: str
    input_tokens: int      # NEW
    output_tokens: int     # NEW
    cached_tokens: int     # NEW
    raw: dict

    @classmethod
    def from_json(cls, data: dict) -> ClaudeResponse:
        usage = data.get("usage", {})
        return cls(
            result=data.get("result", ""),
            is_error=data.get("is_error", False),
            cost_usd=data.get("cost_usd", 0.0),
            duration_ms=data.get("duration_ms", 0),
            session_id=data.get("session_id", ""),
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            cached_tokens=usage.get("cache_read_input_tokens", 0),
            raw=data,
        )
```

### Step 1.3: Extend ClaudeInvocationCompleted Event

**File**: `tools/epic/tui/events.py`

```python
class ClaudeInvocationCompleted(Message):
    def __init__(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None:
        self.cost_usd = cost_usd
        self.duration_ms = duration_ms
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cached_tokens = cached_tokens
        super().__init__()
```

### Step 1.4: Update EventEmitter Interface

**File**: `tools/epic/event_emitter.py`

```python
class EventEmitter(ABC):
    @abstractmethod
    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None: ...
```

Update TUIEmitter and NullEmitter implementations accordingly.

### Step 1.5: Update ClaudeClient to Emit Token Counts

**File**: `tools/epic/claude_client.py`

```python
if self._emitter:
    self._emitter.claude_completed(
        response.cost_usd,
        response.duration_ms,
        response.input_tokens,
        response.output_tokens,
        response.cached_tokens,
    )
```

### Step 1.6: Add Token Aggregation to Orchestrator

**File**: `tools/epic/orchestrator.py`

After each Claude invocation, aggregate tokens:
```python
state.token_metrics.add(
    response.input_tokens,
    response.output_tokens,
    response.cached_tokens,
)
save_state(state, self.project_root)
```

### Step 1.7: Update SummaryPanel Display

**File**: `tools/epic/tui/widgets.py`

```python
class SummaryPanel(Static):
    # Add reactive properties
    input_tokens: reactive[int] = reactive(0)
    output_tokens: reactive[int] = reactive(0)
    cached_tokens: reactive[int] = reactive(0)

    def _format_tokens(self, count: int) -> str:
        if count >= 1000:
            return f"{count / 1000:.1f}K"
        return str(count)

    def compose(self) -> ComposeResult:
        # Update to include: In: 125K | Out: 8.2K | Cache: 98K
```

### Step 1.8: Add Event Handler for Token Updates

**File**: `tools/epic/tui/app.py`

```python
def on_claude_invocation_completed(self, event: ClaudeInvocationCompleted) -> None:
    summary = self.query_one("#summary", SummaryPanel)
    summary.input_tokens += event.input_tokens
    summary.output_tokens += event.output_tokens
    summary.cached_tokens += event.cached_tokens
```

### Step 1.9: Fix Decompose Phase Event Emission

**File**: `tools/epic/phases/decompose.py`

Add emitter parameter to `run_decompose()` and emit events:

```python
def run_decompose(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    run_subtask_fn,
    emitter: EventEmitter,  # NEW
) -> None:
    # Before executing subtask:
    emitter.subtask_started(
        subtask_entry.task_id,
        subtask_entry.description,
        i,
        len(state.subtasks),
    )

    # After successful completion:
    emitter.subtask_completed(subtask_entry.task_id, "COMPLETED")

    # After failure:
    emitter.subtask_completed(subtask_entry.task_id, "FAILED")
```

Update orchestrator.py to pass emitter to run_decompose().

---

## Phase 2: Hierarchical Tree View

### Step 2.1: Extend SubtaskStarted Event

**File**: `tools/epic/tui/events.py`

```python
class SubtaskStarted(Message):
    def __init__(
        self,
        task_id: str,
        parent_task_id: str | None,  # NEW
        description: str,
        index: int,
        total: int,
    ) -> None:
        self.task_id = task_id
        self.parent_task_id = parent_task_id
        self.description = description
        self.index = index
        self.total = total
        super().__init__()
```

### Step 2.2: Update EventEmitter Interface

**File**: `tools/epic/event_emitter.py`

```python
@abstractmethod
def subtask_started(
    self,
    task_id: str,
    parent_task_id: str | None,
    description: str,
    index: int,
    total: int,
) -> None: ...
```

### Step 2.3: Modify TaskTreePanel for Recursive Nesting

**File**: `tools/epic/tui/widgets.py`

```python
class TaskTreePanel(Static):
    def __init__(self):
        super().__init__()
        self._task_nodes: dict[str, TreeNode] = {}  # task_id -> node mapping
        self._root_task_id: str | None = None

    def set_root_task(self, task_id: str) -> None:
        """Set the root task ID for the tree."""
        self._root_task_id = task_id

    def add_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        status: str = "pending",
    ) -> None:
        """Add a subtask, nesting under parent if provided."""
        tree = self.query_one("#task-tree", Tree)

        # Find parent node
        if parent_task_id and parent_task_id in self._task_nodes:
            parent_node = self._task_nodes[parent_task_id]
        else:
            # Default to EXECUTE phase for root task's subtasks
            parent_node = self._find_execute_phase_node(tree)

        icon = self._status_icon(status)
        desc_short = description[:40] + "..." if len(description) > 40 else description
        node = parent_node.add(f"{icon} {desc_short}", data={
            "task_id": task_id,
            "status": status,
            "description": description,
        })
        parent_node.expand()

        # Track for future nesting
        self._task_nodes[task_id] = node

        # Auto-scroll to new node
        self._scroll_to_node(node)

    def update_subtask_status(self, task_id: str, status: str) -> None:
        """Update subtask status icon."""
        if task_id not in self._task_nodes:
            return

        node = self._task_nodes[task_id]
        data = node.data or {}
        icon = self._status_icon(status)
        desc = data.get("description", "")
        desc_short = desc[:40] + "..." if len(desc) > 40 else desc

        node.set_label(f"{icon} {desc_short}")
        node.data["status"] = status

    def update_subtask_phase(self, task_id: str, phase: str) -> None:
        """Update running subtask to show current phase inline."""
        if task_id not in self._task_nodes:
            return

        node = self._task_nodes[task_id]
        data = node.data or {}
        if data.get("status") != "running":
            return

        icon = self._status_icon("running")
        desc = data.get("description", "")
        desc_short = desc[:35] + "..." if len(desc) > 35 else desc
        node.set_label(f"{icon} {desc_short} ({phase})")

    def _scroll_to_node(self, node: TreeNode) -> None:
        """Scroll tree to make node visible."""
        tree = self.query_one("#task-tree", Tree)
        tree.scroll_to_node(node)
```

### Step 2.4: Implement Collapse Restriction

**File**: `tools/epic/tui/widgets.py`

```python
class RestrictedTree(Tree):
    """Tree that only allows collapsing completed groups."""

    def action_toggle_node(self) -> None:
        """Override to restrict collapse to completed nodes."""
        if self.cursor_node is None:
            return

        node = self.cursor_node
        data = node.data or {}
        status = data.get("status", "pending")

        # Only allow collapse if all children are completed
        if node.is_expanded:
            if not self._all_children_completed(node):
                return  # Don't collapse

        super().action_toggle_node()

    def _all_children_completed(self, node: TreeNode) -> bool:
        for child in node.children:
            child_data = child.data or {}
            if child_data.get("status") not in ("completed", "COMPLETED"):
                return False
            if not self._all_children_completed(child):
                return False
        return True
```

### Step 2.5: Update Event Handler for Nested Subtasks

**File**: `tools/epic/tui/app.py`

```python
def on_subtask_started(self, event: SubtaskStarted) -> None:
    tree = self.query_one("#task-tree", TaskTreePanel)
    tree.add_subtask(
        event.task_id,
        event.parent_task_id,
        event.description,
        "running",
    )

    activity = self.query_one("#activity", ActivityPanel)
    desc_short = event.description[:50] + "..." if len(event.description) > 50 else event.description
    activity.activity = f"Subtask [{event.index}/{event.total}]: {desc_short}"
```

### Step 2.6: Add Phase Update for Running Subtasks

**File**: `tools/epic/tui/app.py`

```python
def on_phase_started(self, event: PhaseStarted) -> None:
    tree = self.query_one("#task-tree", TaskTreePanel)
    tree.update_phase_status(event.phase, "running")

    # Update running subtask with phase info
    if hasattr(self, '_current_subtask_id') and self._current_subtask_id:
        tree.update_subtask_phase(self._current_subtask_id, event.phase)
```

---

## Phase 3: Live Activity Streaming

### Step 3.1: Add claude-agent-sdk Dependency

Create or update `tools/epic/requirements.txt`:
```
textual>=0.40.0
rich>=13.0.0
claude-agent-sdk>=0.1.0
```

### Step 3.2: Create Streaming Message Types

**File**: `tools/epic/tui/events.py`

```python
class ClaudeStreamText(Message):
    """Streamed text chunk from Claude."""
    def __init__(self, text: str) -> None:
        self.text = text
        super().__init__()

class ClaudeStreamToolUse(Message):
    """Tool invocation from Claude."""
    def __init__(self, tool_name: str, tool_input: dict, status: str = "running") -> None:
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.status = status  # "running", "completed", "failed"
        super().__init__()
```

### Step 3.3: Create Async Claude Client

**File**: `tools/epic/claude_client.py`

```python
from typing import AsyncIterator

class ClaudeClient:
    def __init__(
        self,
        project_root: Path,
        emitter: Optional["EventEmitter"] = None,
        use_sdk: bool = True,
    ):
        self.project_root = project_root
        self._emitter = emitter
        self._session_id: str | None = None
        self._use_sdk = use_sdk and self._sdk_available()

    def _sdk_available(self) -> bool:
        try:
            import claude_agent_sdk
            return True
        except ImportError:
            return False

    async def stream(
        self,
        prompt: str,
        continue_session: bool = False,
    ) -> AsyncIterator[StreamEvent]:
        """Stream Claude response with text and tool events."""
        if self._use_sdk:
            async for event in self._stream_sdk(prompt, continue_session):
                yield event
        else:
            # Fallback: blocking call, yield single response
            response = self.invoke(prompt, continue_session)
            yield StreamComplete(response)

    async def _stream_sdk(
        self,
        prompt: str,
        continue_session: bool,
    ) -> AsyncIterator[StreamEvent]:
        from claude_agent_sdk import query, ClaudeAgentOptions

        options = ClaudeAgentOptions(
            allowed_tools=["Read", "Edit", "Write", "Glob", "Grep", "Bash"],
            cwd=str(self.project_root),
        )

        if continue_session and self._session_id:
            options.resume = self._session_id

        async for message in query(prompt=prompt, options=options):
            # Extract session ID
            if hasattr(message, 'session_id'):
                self._session_id = message.session_id

            # Yield text blocks
            if hasattr(message, 'content'):
                for block in message.content:
                    if hasattr(block, 'text'):
                        yield StreamText(block.text)
                    elif hasattr(block, 'name'):  # Tool use
                        yield StreamToolUse(
                            block.name,
                            getattr(block, 'input', {}),
                        )

            # Yield usage stats on completion
            if hasattr(message, 'usage'):
                yield StreamUsage(
                    message.usage.input_tokens,
                    message.usage.output_tokens,
                    getattr(message.usage, 'cache_read_input_tokens', 0),
                )

@dataclass
class StreamText:
    text: str

@dataclass
class StreamToolUse:
    tool_name: str
    tool_input: dict
    status: str = "running"

@dataclass
class StreamUsage:
    input_tokens: int
    output_tokens: int
    cached_tokens: int

@dataclass
class StreamComplete:
    response: ClaudeResponse
```

### Step 3.4: Create StreamPanel Widget

**File**: `tools/epic/tui/widgets.py`

```python
class StreamPanel(Static):
    """Panel for displaying live Claude output."""

    DEFAULT_CSS = """
    StreamPanel {
        height: 1fr;
        border: solid cyan;
        padding: 0 1;
        overflow-y: auto;
    }
    """

    def compose(self) -> ComposeResult:
        yield RichLog(id="stream-log", highlight=True, markup=True)

    def append_text(self, text: str) -> None:
        """Append streamed text."""
        log = self.query_one("#stream-log", RichLog)
        log.write(text)

    def append_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        """Append tool use indicator."""
        log = self.query_one("#stream-log", RichLog)

        icon = {"running": "▶", "completed": "✓", "failed": "✗"}.get(status, "?")
        color = {"running": "yellow", "completed": "green", "failed": "red"}.get(status, "white")

        # Format tool display
        detail = self._format_tool_detail(tool_name, tool_input)
        log.write(f"[{color}]{icon}[/] {detail}")

    def _format_tool_detail(self, tool_name: str, tool_input: dict) -> str:
        """Format tool invocation for display."""
        if tool_name == "Read":
            path = tool_input.get("file_path", "?")
            return f"Reading {path}"
        elif tool_name == "Edit":
            path = tool_input.get("file_path", "?")
            return f"Editing {path}"
        elif tool_name == "Write":
            path = tool_input.get("file_path", "?")
            return f"Writing {path}"
        elif tool_name == "Bash":
            cmd = tool_input.get("command", "?")[:50]
            return f"Running: {cmd}"
        elif tool_name == "Glob":
            pattern = tool_input.get("pattern", "?")
            return f"Searching: {pattern}"
        elif tool_name == "Grep":
            pattern = tool_input.get("pattern", "?")
            return f"Grep: {pattern}"
        else:
            return f"{tool_name}"

    def clear(self) -> None:
        """Clear the stream panel."""
        log = self.query_one("#stream-log", RichLog)
        log.clear()
```

### Step 3.5: Update App Layout

**File**: `tools/epic/tui/app.py`

```python
def compose(self) -> ComposeResult:
    yield Header()
    yield SummaryPanel(id="summary")
    with Horizontal():
        yield TaskTreePanel(id="task-tree")
        with Vertical(id="right-pane"):
            yield ActivityPanel(id="activity")
            yield StreamPanel(id="stream")  # NEW: replaces LogPanel
    yield Footer()
```

### Step 3.6: Add Stream Event Handlers

**File**: `tools/epic/tui/app.py`

```python
def on_claude_stream_text(self, event: ClaudeStreamText) -> None:
    stream = self.query_one("#stream", StreamPanel)
    stream.append_text(event.text)

def on_claude_stream_tool_use(self, event: ClaudeStreamToolUse) -> None:
    stream = self.query_one("#stream", StreamPanel)
    stream.append_tool_use(event.tool_name, event.tool_input, event.status)
```

### Step 3.7: Update Orchestrator for Async Streaming

**File**: `tools/epic/orchestrator.py`

```python
async def _run_from_state_async(self, state: EpicState) -> None:
    """Async version of phase execution with streaming."""
    while state.status == Status.RUNNING:
        # ... phase setup ...

        if state.phase == Phase.EXECUTE:
            await run_execute_async(state, self.project_root, self.claude, self.emitter)
        # ... other phases ...

async def _run_orchestrator_async(self):
    state = load_state(self.project_root)
    await self._run_from_state_async(state)
```

### Step 3.8: Update Execute Phase for Streaming

**File**: `tools/epic/phases/execute.py`

```python
async def run_execute_async(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: EventEmitter,
) -> None:
    """Execute with streaming Claude responses."""

    # Clear stream panel
    emitter.stream_clear()

    # Stream solution analysis
    async for event in claude.stream(EXECUTE_ANALYZE, continue_session=False):
        if isinstance(event, StreamText):
            emitter.stream_text(event.text)
        elif isinstance(event, StreamToolUse):
            emitter.stream_tool_use(event.tool_name, event.tool_input, event.status)
        elif isinstance(event, StreamUsage):
            state.token_metrics.add(event.input_tokens, event.output_tokens, event.cached_tokens)

    # ... continue with implementation and verification ...
```

### Step 3.9: Extend EventEmitter for Streaming

**File**: `tools/epic/event_emitter.py`

```python
class EventEmitter(ABC):
    # ... existing methods ...

    @abstractmethod
    def stream_text(self, text: str) -> None:
        """Emit streamed text chunk."""

    @abstractmethod
    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        """Emit tool use event."""

    @abstractmethod
    def stream_clear(self) -> None:
        """Clear stream panel."""

class TUIEmitter(EventEmitter):
    def stream_text(self, text: str) -> None:
        from .tui.events import ClaudeStreamText
        self.app.post_message(ClaudeStreamText(text))

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        from .tui.events import ClaudeStreamToolUse
        self.app.post_message(ClaudeStreamToolUse(tool_name, tool_input, status))

    def stream_clear(self) -> None:
        from .tui.events import ClaudeStreamClear
        self.app.post_message(ClaudeStreamClear())
```

---

## Testing Plan

### Phase 1 Tests
- [ ] TokenMetrics aggregation
- [ ] ClaudeResponse.from_json with usage field
- [ ] SummaryPanel token display formatting
- [ ] Decompose phase event emission

### Phase 2 Tests
- [ ] Subtask nesting under parent
- [ ] Deep nesting (3+ levels)
- [ ] Collapse restriction enforcement
- [ ] Auto-scroll behavior

### Phase 3 Tests
- [ ] SDK availability detection
- [ ] Streaming text accumulation
- [ ] Tool use formatting
- [ ] Fallback to subprocess
- [ ] Session continuation

---

## Rollout

1. Implement Phase 1 (token metrics) - testable independently
2. Implement Phase 2 (tree view) - testable independently
3. Implement Phase 3 (streaming) - requires Phase 1 complete
4. Integration testing with full epic run
5. Update EPIC_UPGRADE.md status to "Complete"
