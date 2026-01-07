# Epic Tool Upgrade: Hierarchical Progress View + Live Activity

## Status
**IMPLEMENTED** - All three goals complete

Implementation completed with:
- Design decisions: `tools/epic/DESIGN_DECISIONS.md`
- Implementation plan: `tools/epic/IMPLEMENTATION_PLAN.md`

## Goals (Why)

### Goal 1: Subtask Progress Visibility
When epic decomposes a large task into subtasks, the user has no visibility into progress. The UI shows "Implementing" for extended periods without indicating which subtask is active, completed, or pending. This makes it impossible to gauge progress or understand what epic is doing.

### Goal 2: Live Claude Activity
Epic currently launches Claude Code CLI instances as subprocesses. The CLI output is captured but not streamed to the user. The user cannot see what Claude is thinking/doing in real-time - they only see results after each CLI invocation completes. Switching to Claude Agent SDK would enable streaming Claude's responses to the UI.

### Goal 3: Token Usage Visibility
Currently only elapsed time is shown. User has no visibility into API token consumption (cost driver).

## Problem Statements

### Problem 1: Flat Progress View
The left-side progress view is always flat. It shows phases (Setup → Requirements → Research → Magnitude → Decompose → Execute) but does not expand to show subtask breakdown during execution. Users see a stalled "Implementing" indicator with no detail.

### Problem 2: No Live Activity Stream
- Claude Code CLI is invoked via subprocess with `capture_output=True`
- User sees nothing until the entire CLI call completes
- Long-running Claude interactions appear as frozen UI
- No visibility into Claude's reasoning, tool usage, or progress

### Problem 3: No Token Metrics
- Only elapsed time displayed
- No input/output/cached token counts
- User cannot gauge API cost

## Current Behavior

### Progress View
1. UI displays flat phase list: Setup, Requirements, Research, etc.
2. During LARGE task decomposition, UI shows "Decompose" then "Execute"
3. While executing subtasks, UI remains on "Execute/Implementing" with no subtask visibility
4. User cannot see: which subtask is running, which completed, which pending, or how deep the breakdown goes

### Claude Invocation
1. `claude_client.py` spawns `claude -p "prompt" --output-format json`
2. Waits for process to complete
3. Parses JSON response
4. User sees nothing during execution

### Metrics Display
- Shows elapsed time for root task
- No token counts

## Desired Behavior

### Tree Structure (Goal 1)
1. Progress view becomes a **tree structure** (not flat list)
2. When a task decomposes into subtasks, the tree expands to show children
3. Tree supports **unlimited depth** (subtasks can themselves decompose)
4. Each node shows status:
   - Completed tasks (checkmark or similar)
   - Current/active task (highlighted, with current phase inline)
   - Pending tasks (dimmed or different style)
5. Tree updates in real-time as subtasks complete

### Subtask Display (Goal 1)
- Subtasks appear as single rows (not expanded into child phases)
- Current phase shown **inline** on the subtask row: `▶ Add unit tests (Researching)`
- Completed subtasks show checkmark, no phase needed
- Pending subtasks show pending indicator, no phase

### Collapse/Expand Behavior (Goal 1)
- **Default state**: All nodes expanded
- **Auto-scroll**: Current work item always visible in viewport
- **Collapse restriction**: Only completed task groups can be collapsed
- **User interaction**: Primarily view-only; user can collapse completed groups to reduce noise

### Depth Handling (Goal 1)
- Tree data structure: unlimited depth
- View depth: may limit for practical display (TBD - could also just scroll)

### Live Activity Stream (Goal 2)
- Replace Claude Code CLI with Claude Agent SDK
- Stream to main content area (right side of UI)
- Show **both** Claude's text responses and tool calls
- Tool calls shown with details: "Reading src/auth.py lines 1-50", "Editing src/auth.py"
- User sees Claude's reasoning as it happens

### Token Metrics (Goal 3)
- Display alongside elapsed time (existing location)
- Show totals for entire epic run:
  - Input tokens
  - Output tokens
  - Cached tokens

### Example Tree View
```
▼ Root Task: "Refactor authentication system"
  ✓ Setup
  ✓ Requirements
  ✓ Research
  ✓ Magnitude → LARGE
  ▼ Execute (3 subtasks)
    ✓ Extract auth module from monolith
    ▶ Add unit tests for auth module (Executing)
    ○ Integrate auth module with session manager
```

With deeper nesting:
```
▼ Root Task: "Refactor authentication system"
  ✓ Setup
  ...
  ▼ Execute (3 subtasks)
    ✓ Extract auth module from monolith
    ▼ Add unit tests for auth module (Decomposing)
      ✓ Unit tests for login flow
      ▶ Unit tests for logout flow (Executing)
      ○ Unit tests for token refresh
    ○ Integrate auth module with session manager
```

### Example Metrics Display
```
Elapsed: 12m 34s | Input: 125K | Output: 8.2K | Cached: 98K
```

## Scope
- Modify TUI left-side progress view from flat list to tree
- Emit subtask hierarchy events from orchestrator
- Support arbitrary nesting depth
- Show status indicators for completed/active/pending
- Show current phase inline for active subtasks
- Auto-scroll to keep current item visible
- Allow collapsing completed groups only
- Replace Claude Code CLI invocation with Claude Agent SDK
- Stream Claude text + tool calls to main content area
- Display cumulative token counts (input/output/cached)

## Out of Scope
- Changes to orchestrator logic (already works correctly)
- Changes to subtask execution order (remains sequential)
- Subprocess spawning for subtasks (confirmed not happening)

## Open Questions (RESOLVED)

### Goal 1 (Tree View)
1. **What TUI framework is used?** → Textual (Python TUI framework) with Rich text formatting
2. **Does EventEmitter already emit subtask events?** → Yes, SubtaskStarted/SubtaskCompleted existed but decompose.py wasn't calling them. Fixed.

### Goal 2 (Live Activity)
3. **Is Claude Agent SDK available as a Python package?** → Yes: `pip install claude-agent-sdk`
4. **Does Claude Agent SDK provide streaming callbacks?** → Yes, async iteration with AssistantMessage, TextBlock, ToolUseBlock types

### Goal 3 (Token Metrics)
5. **Does Claude Agent SDK expose token counts?** → Yes, via `message.usage` (input_tokens, output_tokens, cache_read_input_tokens)

## Key Files

### Modified
- `tools/epic/state.py` - Added TokenMetrics dataclass
- `tools/epic/tui/events.py` - Extended events with tokens, parent_task_id, streaming
- `tools/epic/tui/widgets.py` - Added StreamPanel, updated TaskTreePanel for recursion
- `tools/epic/tui/app.py` - Added stream handlers, token display
- `tools/epic/event_emitter.py` - Extended with token params and streaming methods
- `tools/epic/phases/decompose.py` - Added emitter calls for subtask lifecycle
- `tools/epic/orchestrator.py` - Passes emitter to decompose
- `tools/epic/claude_client.py` - Added async streaming with SDK fallback

### Created
- `tools/epic/DESIGN_DECISIONS.md` - Architecture and design choices
- `tools/epic/IMPLEMENTATION_PLAN.md` - Detailed implementation steps
- `tools/epic/requirements.txt` - Python dependencies including claude-agent-sdk
