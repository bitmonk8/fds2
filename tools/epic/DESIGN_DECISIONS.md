# Epic Tool Upgrade - Design Decisions

## Research Findings Summary

### Current Architecture
- **TUI Framework**: Textual (Python) with Rich text formatting
- **Progress View**: Tree widget with 6 phase nodes + subtask children under EXECUTE
- **Event System**: 8 event types (PhaseStarted/Completed, SubtaskStarted/Completed, ClaudeStarted/Completed, ActivityUpdate, StateUpdated)
- **Claude Invocation**: subprocess.run() with capture_output=True (blocking, no streaming)
- **State Management**: JSON files (epic_state.json, epic_state_<id>.json)

### Claude Agent SDK
- **Package**: `claude-agent-sdk` (pip install)
- **Streaming**: Async iteration with message types (AssistantMessage, TextBlock, ToolUseBlock)
- **Hooks**: PreToolUse, PostToolUse for tool execution callbacks
- **Token Counts**: Available via `message.usage` (input_tokens, output_tokens, cache_read_input_tokens)

---

## Goal 1: Hierarchical Tree View

### Decision 1.1: Recursive Subtask Nesting

**Decision**: Support unlimited nesting depth with lazy expansion.

**Rationale**:
- Current implementation only adds subtasks under EXECUTE phase
- Need to support subtasks decomposing into their own subtasks
- Textual Tree widget already supports arbitrary depth

**Implementation**:
- Modify `TaskTreePanel.add_subtask()` to accept parent_id parameter
- Add method to find parent node by task_id
- Subtasks of subtasks attach to their parent node, not EXECUTE phase

### Decision 1.2: Node Status Icons

**Decision**: Use existing icon scheme with phase inline for running tasks.

| Status | Icon | Display |
|--------|------|---------|
| pending | `○` | `○ Subtask description` |
| running | `▶` | `▶ Subtask description (Executing)` |
| completed | `✓` | `✓ Subtask description` |
| failed | `✗` | `✗ Subtask description` |

**Rationale**: Consistent with current design, adds phase context for active work.

### Decision 1.3: Collapse Behavior

**Decision**: All nodes expanded by default; only completed groups collapsible.

**Implementation**:
- Override Tree widget's expand/collapse to enforce restriction
- Track completion state per node
- Auto-scroll current work item into viewport

### Decision 1.4: Event Extension

**Decision**: Add parent_task_id to SubtaskStarted event for tree placement.

**Current**:
```python
class SubtaskStarted(Message):
    task_id: str
    description: str
    index: int
    total: int
```

**New**:
```python
class SubtaskStarted(Message):
    task_id: str
    parent_task_id: str | None  # NEW: None for root task's subtasks
    description: str
    index: int
    total: int
```

### Decision 1.5: Gap Fix - Decompose Phase Events

**Problem**: decompose.py logs subtask transitions but doesn't emit events.

**Fix**: Add event emission in decompose.py around lines 59 and 68:
```python
# Before subtask execution
self.emitter.subtask_started(subtask_entry.task_id, subtask_entry.description, i, len(state.subtasks))

# After subtask completion
self.emitter.subtask_completed(subtask_entry.task_id, "COMPLETED")
```

---

## Goal 2: Live Activity Streaming

### Decision 2.1: Replace CLI with Agent SDK

**Decision**: Replace subprocess-based Claude Code CLI with claude-agent-sdk async streaming.

**Current** (claude_client.py):
```python
result = subprocess.run(cmd, capture_output=True, ...)
data = json.loads(result.stdout)
```

**New**:
```python
from claude_agent_sdk import query, ClaudeAgentOptions

async for message in query(prompt=prompt, options=options):
    # Stream text and tool use events
```

**Rationale**:
- Enables real-time visibility into Claude's reasoning
- Shows tool calls as they happen
- Eliminates frozen UI during long operations

### Decision 2.2: Stream Target

**Decision**: Stream to main content area (right side), replacing LogPanel functionality.

**Options Considered**:
1. Stream to LogPanel (existing) - Too narrow, mixed with log output
2. Stream to new dedicated panel - Additional layout complexity
3. **Stream to ActivityPanel area expanded** - Clean separation, larger area

**Implementation**:
- Replace or significantly expand ActivityPanel
- Show Claude text responses as markdown
- Show tool calls with operation details

### Decision 2.3: Tool Call Display Format

**Decision**: Show tool name and key parameters, formatted inline.

**Examples**:
```
▶ Reading src/auth.py lines 1-50
▶ Editing src/auth.py (lines 23-45)
▶ Running: pytest tests/test_auth.py
✓ Read complete (142 lines)
✗ Edit failed: file locked
```

### Decision 2.4: Async Integration

**Decision**: Use Textual worker threads with async callbacks.

**Implementation**:
```python
async def _run_orchestrator_async(self):
    async for message in self.claude_client.stream(prompt):
        self.post_message(ClaudeStreamEvent(message))

def _start_orchestrator(self):
    self.run_worker(self._run_orchestrator_async, thread=False)  # Async worker
```

### Decision 2.5: Session Continuation

**Decision**: Maintain session_id for multi-turn Claude conversations.

**Implementation**:
- Store session_id in ClaudeClient instance
- Pass `resume=session_id` for continuation calls
- Clear on phase boundary or explicit reset

### Decision 2.6: Backward Compatibility

**Decision**: Keep subprocess fallback for environments without Agent SDK.

**Implementation**:
```python
class ClaudeClient:
    def __init__(self, ..., use_sdk: bool = True):
        self._use_sdk = use_sdk and self._sdk_available()

    async def stream(self, prompt):
        if self._use_sdk:
            async for msg in self._stream_sdk(prompt):
                yield msg
        else:
            result = self._invoke_cli(prompt)
            yield ClaudeResponse.from_json(result)
```

---

## Goal 3: Token Metrics

### Decision 3.1: Metric Aggregation

**Decision**: Aggregate tokens at root task level across all subtasks.

**Metrics tracked**:
- `total_input_tokens`: Sum of input tokens across all invocations
- `total_output_tokens`: Sum of output tokens
- `total_cached_tokens`: Sum of cache_read_input_tokens

### Decision 3.2: Display Location

**Decision**: Add to SummaryPanel alongside elapsed time.

**Current**:
```
Elapsed: 12:34
```

**New**:
```
Elapsed: 12:34 | In: 125K | Out: 8.2K | Cache: 98K
```

### Decision 3.3: State Extension

**Decision**: Add metrics to EpicState for persistence and aggregation.

```python
@dataclass
class TokenMetrics:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0

@dataclass
class EpicState:
    # ... existing fields ...
    token_metrics: TokenMetrics = field(default_factory=TokenMetrics)
```

### Decision 3.4: Event Extension

**Decision**: Add token counts to ClaudeInvocationCompleted event.

**Current**:
```python
class ClaudeInvocationCompleted(Message):
    cost_usd: float
    duration_ms: int
```

**New**:
```python
class ClaudeInvocationCompleted(Message):
    cost_usd: float
    duration_ms: int
    input_tokens: int
    output_tokens: int
    cached_tokens: int
```

---

## Implementation Strategy

### Phase 1: Infrastructure (Goal 3 + Event Fixes)
1. Add TokenMetrics to state.py
2. Extend ClaudeInvocationCompleted event with token counts
3. Add token aggregation to orchestrator
4. Update SummaryPanel to display metrics
5. Fix decompose.py to emit subtask events

### Phase 2: Tree View (Goal 1)
1. Extend SubtaskStarted with parent_task_id
2. Modify TaskTreePanel for recursive nesting
3. Implement collapse restriction logic
4. Add auto-scroll behavior
5. Update event handlers in app.py

### Phase 3: Live Streaming (Goal 2)
1. Add claude-agent-sdk dependency
2. Create async streaming wrapper in ClaudeClient
3. Add ClaudeStreamEvent message type
4. Create StreamPanel widget for live output
5. Update orchestrator phases to use async streaming
6. Implement tool call formatting

### Testing Strategy
- Unit tests for new event payloads
- Integration tests for tree nesting
- Manual testing for streaming UI
- Fallback testing without SDK installed

---

## Risk Mitigation

### Risk: Agent SDK API Changes
**Mitigation**: Pin version, maintain subprocess fallback

### Risk: Async Complexity
**Mitigation**: Textual has good async worker support; use their patterns

### Risk: Tree Performance with Deep Nesting
**Mitigation**: Limit displayed depth (e.g., 5 levels), collapse completed branches

### Risk: Token Count Accuracy
**Mitigation**: Accept estimates; document that counts are approximate

---

## Dependencies

### New Package
```
claude-agent-sdk>=0.1.0
```

### Existing (no changes)
```
textual
rich
```
