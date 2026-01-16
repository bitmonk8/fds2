# Epic Tool: Improving the UI

## Current State

The Epic TUI (`tools/epic/tui/`) has three views built with Textual:

### 1. SummaryPanel (Top - "Overview")
- **Location:** Top of screen, 5 lines tall
- **File:** `widgets.py` → `SummaryPanel(Static)`
- **Displays:**
  - Branch name, problem statement
  - Current phase (SETUP, REQUIREMENTS, RESEARCH, MAGNITUDE, DECOMPOSE, EXECUTE)
  - Magnitude estimate, elapsed time
  - Session count (API calls)
  - Token metrics: input, output, cache hits
  - Status indicator (RUNNING/COMPLETED/FAILED/PENDING)

### 2. TaskTreePanel (Left - "Plan")
- **Location:** Left side, 40 chars wide
- **File:** `widgets.py` → `TaskTreePanel(Widget)`
- **Displays:**
  - Tree with 7 phases: Capture → Setup → Requirements → Research → Magnitude → Decompose → Execute
  - Subtasks under EXECUTE with status
  - Sub-phases per subtask (Analyze, Implement, Review, Commit)
  - Verification steps (Build, Lint, Test)
- **Features:**
  - Color-coded status (dim→cyan→yellow→green→red)
  - Auto-scroll to current node ("tail mode")
  - Click to jump to WorkLog section

### 3. WorkLog (Right - "Log")
- **Location:** Right side, fills remaining width
- **File:** `widgets.py` → `WorkLog(Widget)`
- **Displays:** Unified timeline of phase markers, Claude output, tool invocations, metrics, errors

```
┌─────────────────────────────────────────┐
│  SummaryPanel → OverviewPanel           │  5 lines
├──────────────────┬──────────────────────┤
│ TaskTreePanel →  │  WorkLog →           │
│ PlanPanel        │  LogPanel            │
└──────────────────┴──────────────────────┘
```

## Problems / Improvement Areas

### OverviewPanel

**Problem:** No text truncation. Long branch names or problem statements overflow and cover up the metrics (time, tokens, sessions) on Line 3.

Current layout (3 lines):
```
Line 1: EPIC: {branch}                                    [{status}]
Line 2: Problem: {problem_statement}
Line 3: Phase: X  Magnitude: Y  Elapsed: Z | Sessions: N | In: X | Out: Y | Cache: Z
```

When `{branch}` or `{problem_statement}` is too long, it wraps/overflows into Line 3, obscuring metrics.

**Principle:** One piece of information should never cover up another. Rightmost text is more important than leftmost (recent > old). Clamped text should show `...` indicator.

### PlanPanel

**Problem 1: Sync Issues**

The tree gets out of sync with the actual plan because it's incrementally updated as tasks are added/completed.

**Solution:** Re-render the entire tree whenever the plan changes. Plan changes are infrequent, so performance is not a concern.

**Problem 2: Excessive Detail for Non-Active Tasks**

Each SMALL task shows all subtasks (Analyze, Implement, Review, Commit) and verification steps (Build, Lint, Test). This is:
- Useful for the currently active task (shows progress)
- Noise for completed tasks (we only care that it's done)
- Noise for pending tasks (we don't care about future phases)

**Solution:** Only show subtask detail for the currently active SMALL task. Completed/pending tasks collapse to a single line. Active task shows one sub-element with current activity name.

---

## Proposed Improvements

### 1. OverviewPanel Text Clamping

**Requirements:**
- Calculate available width for each text field
- Clamp text that would overflow, preserving the END of the string (rightmost = more important)
- Show `...` prefix when text is clamped (e.g., `...ng branch name`)
- Metrics (Time, Sessions, Tokens) must never be obscured

**Layout strategy:**
```
Line 1: EPIC: {branch (clamped)}                         [{status}]
        ^-- variable width --^                           ^-- fixed --^

Line 2: Problem: {problem (clamped to single line)}

Line 3: Phase: X | Mag: Y | Elapsed: Z | Sessions: N | In: X | Out: Y | Cache: Z
        ^-- all fixed-width, never clamped --^
```

**Clamping logic:**
```python
def clamp_text(text: str, max_width: int) -> str:
    if len(text) <= max_width:
        return text
    # Keep rightmost chars (more important), prefix with ...
    return "..." + text[-(max_width - 3):]
```

### 2. PlanPanel Full Re-render

**Requirements:**
- On any plan change event, rebuild the entire tree from scratch
- Do not rely on incremental node insertions/deletions
- Tree state (expanded/collapsed, scroll position) may be reset on re-render (acceptable tradeoff)

**Implementation:**
- Identify events that indicate plan changes (subtask added, task status changed, etc.)
- Clear all tree nodes
- Rebuild from current plan state

### 3. View Titles in Borders

**Problem:** Users don't know the vocabulary for each view. The colored borders help distinguish them but don't communicate purpose.

**Solution:** Add border titles using Textual's built-in `border_title` property. Titles render inside the border line, taking no extra vertical space.

**Proposed titles and class renames:**
| Current Class | New Class | Border Title |
|---------------|-----------|--------------|
| SummaryPanel  | OverviewPanel | "Overview" |
| TaskTreePanel | PlanPanel | "Plan" |
| WorkLog       | LogPanel | "Log" |

**Example:**
```
┌─ Overview ───────────────────────────────────────────────────────────────────┐
│ EPIC: my-branch                                                   [RUNNING] │
│ Problem: Fix the authentication flow...                                      │
│ Phase: EXECUTE | Mag: SMALL | Elapsed: 5m 23s | Sessions: 12 | In: 45K | ...│
├─ Plan ───────────────┬─ Log ────────────────────────────────────────────────┤
│ ▼ Execute            │ [14:23:05] Starting subtask 2...                     │
│   [✓] Task 1         │ > Reading src/auth.py                                │
│   ▼ [→] Task 2       │ > Editing src/auth.py                                │
│     [→] Implementing │ ...                                                  │
│   [ ] Task 3         │                                                      │
└──────────────────────┴──────────────────────────────────────────────────────┘
```

**Implementation:** Set `border_title` attribute on each widget, either in CSS or in the widget's `__init__`/`compose`.

### 4. PlanPanel Collapsed Non-Active Tasks

**Requirements:**
- Completed SMALL tasks: Show as single node with checkmark, no children
- Pending SMALL tasks: Show as single node, no children
- Active SMALL task: Show single child with current activity name (e.g., "Implementing..." or "Building...")
- Top-level phases (Capture, Setup, etc.) still show as expandable structure

**Before:**
```
▼ Execute
  ▼ [✓] Task 1: Fix auth
    [✓] Analyze
    [✓] Implement
    [✓] Review
    [✓] Build
    [✓] Lint
    [✓] Test
    [✓] Commit
  ▼ [→] Task 2: Add logging    ← currently active
    [✓] Analyze
    [→] Implement              ← current phase
    [ ] Review
    [ ] Build
    [ ] Lint
    [ ] Test
    [ ] Commit
  ▼ [ ] Task 3: Update docs
    [ ] Analyze
    [ ] Implement
    ...
```

**After:**
```
▼ Execute
  [✓] Task 1: Fix auth
  ▼ [→] Task 2: Add logging
    [→] Implementing...
  [ ] Task 3: Update docs
```
