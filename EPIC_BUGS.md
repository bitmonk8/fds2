# Epic Tool Bug Report

Investigation Date: 2026-01-20
Session Analyzed: `.epic/logs/20260120_155849_e66c812d.md`

---

## Critical Bugs

### BUG-001: Failed Tasks Do Not Trigger Replanning

**Severity**: CRITICAL
**Location**: `tools/epic/orchestrator.py:456-471`, `tools/epic/state.py:172-186`

**Symptom**: Tasks 1 and 2 are marked FAILED but replanning did not fix them. Task 3 started running with predecessors still failed.

**Evidence from state.json**:
- Task `28cf74f4` (Phase 1.1): status=FAILED, replan_count=0
- Task `c87d4910` (Phase 1.2): status=FAILED, replan_count=0
- Task `e8fa7121` (Phase 1.3): status=RUNNING

**Evidence from logs** (line 2429):
```
WARNING: Task 28cf74f4... marked as producing findings but no NEW_*.md found
```

**Root Cause**:
1. `_replan_on_failure()` requires `NEW_FINDINGS.md` or `NEW_DESIGN.md` to be produced by the failed task
2. When the task fails without producing findings, the replanner has nothing to work with
3. `get_next_pending_task()` only returns PENDING tasks, so FAILED tasks are skipped
4. No mechanism exists to retry failed tasks or mark them for re-execution

**Expected Behavior**: Failed tasks should trigger replanning or retry, not be silently skipped.

---

### BUG-002: Requirements Capture Metrics Not Persisted

**Severity**: CRITICAL
**Location**: `tools/epic/epic.py:107-112`, `tools/epic/tui/app.py:89-110`

**Symptom**: Haiku model shows 0 sessions/0 tokens in state.json despite being actively used.

**Evidence**:
- Log shows: `16:07:54.911 Claude completed (claude-3-5-haiku-20241022): $0.0203, 3s, 3in/135out/0cached`
- state.json shows: `"haiku": { "sessions": 0, "input_tokens": 0, ... }`

**Root Cause**:
1. Requirements capture phase creates its own `AgentMetrics()` instance in `interactive.py:65`
2. Metrics are returned in `CapturedRequirements` dataclass (lines 299-310)
3. `epic.py` extracts them as `initial_*` variables (lines 107-112)
4. These values are stored in `EpicApp._initial_*` but **never transferred** to `state.agent_metrics`
5. No code path exists to merge initial metrics into the persisted state

**Impact**: Total session costs are underreported by entire requirements gathering phase.

---

## High Severity Bugs

### BUG-003: Missing TUI Event Handlers for Task Progress Visibility

**Severity**: HIGH
**Location**: `tools/epic/tui/app.py`

**Symptom**: No visibility into what implementation tasks are doing (build, test, review phases).

**Root Cause**: Events are defined in `events.py` but handlers are missing in `app.py`:
- `ExecuteSubPhaseStarted` (events.py:174) - no handler
- `ExecuteSubPhaseCompleted` (events.py:183) - no handler
- `VerifyStepStarted` (events.py:194) - no handler
- `VerifyStepCompleted` (events.py:203) - no handler
- `ParentVerifyStarted` (events.py:297) - no handler
- `ParentVerifyCompleted` (events.py:307) - no handler
- `PlanningSubtask` (events.py:320) - no handler
- `SubtasksReady` (events.py:339) - no handler

**Impact**: TUI shows tasks as "running" but provides no detail about analyze/implement/verify/commit sub-phases.

---

### BUG-004: Screenshots Not Captured on Plan Changes

**Severity**: HIGH
**Location**: `tools/epic/tui/app.py:321-400`

**Symptom**: Only 7 screenshots over 1.5 hour session. Gap from screenshot_0005 to screenshot_0021.

**Root Cause**: Several event handlers do NOT call `_take_screenshot()`:
- `on_replan_completed()` (line 385) - MISSING screenshot
- `on_task_tree_updated()` (line 393) - MISSING screenshot
- `on_state_updated()` (line 321) - MISSING screenshot

**Comparison**: `on_replan_started()` does take a screenshot, but completion does not.

**Evidence**: Screenshot numbering gap suggests 15+ screenshots worth of events occurred but weren't captured.

---

### BUG-005: Task Naming Uses Phase Numbers Instead of Hierarchy

**Severity**: HIGH
**Location**: `tools/epic/replanner.py:479-510`, `tools/epic/phases/decompose.py`

**Symptom**: Tasks have names like "Phase 1.1:", "Phase 2.4:" instead of hierarchical parent-child structure.

**Evidence from state.json**:
```
"Phase 1.1: Migrate internal cursor type..."
"Phase 1.2: Migrate internal txn type..."
"Phase 2.4: Update public API and tests..."
```

**Root Cause**:
1. Claude's design output creates descriptions with "Phase X.Y" nomenclature
2. `_add_task()` in replanner uses descriptions verbatim without normalization
3. No hierarchical restructuring (e.g., creating "Phase 1" parent with subtasks)
4. No enforcement of naming conventions

**Impact**: Tree view shows flat list with long numbered names instead of logical hierarchy.

---

## Medium Severity Bugs

### BUG-006: Tail Mode Doesn't Re-engage After User Interaction

**Severity**: MEDIUM
**Location**: `tools/epic/tui/widgets.py:615-637`

**Symptom**: Tail feature doesn't follow in the log view after clicking a task.

**Root Cause**:
1. `enable_tail_mode()` sets `_auto_scroll = True`
2. User click calls `scroll_to_anchor()` which sets `_auto_scroll = False`
3. No automatic re-engagement of tail mode during subsequent log updates
4. User must manually press 't' to re-enable

---

### BUG-007: Task Tree Text Width Calculation Incorrect

**Severity**: MEDIUM
**Location**: `tools/epic/tui/widgets.py:323-340`

**Symptom**: Text too wide in task view, covering other content.

**Root Cause**:
```python
# Hard-coded 40 char width doesn't match CSS width: 40 (units)
available = 40 - 2 - (4 * child_depth) - extra_prefix_len
```
1. Assumes 40 characters but CSS uses different units
2. Doesn't account for rich text markup (colors, bold) adding visual width
3. `extra_prefix_len` parameter never passed, always defaults to 0

---

### BUG-008: Overview Panel Shows "EPIC: --" Instead of Name

**Severity**: MEDIUM
**Location**: `tools/epic/tui/widgets.py:231,251`, `tools/epic/tui/app.py:321-328`

**Symptom**: Overview displays "EPIC: --" instead of actual epic name/branch.

**Root Cause**:
```python
branch_display = self._clamp_text(self.branch or '--', branch_max)
```
The `StateUpdated` event only sets branch if `event.branch` is truthy:
```python
if event.branch:
    summary.branch = event.branch
```
If branch is empty/None initially, it never gets set.

---

### BUG-009: Overview String Clamping Doesn't Account for Terminal Width

**Severity**: MEDIUM
**Location**: `tools/epic/tui/widgets.py:143-149, 224-232`

**Symptom**: Long strings cover other information in overview.

**Root Cause**:
```python
panel_width = 80  # Hard-coded, doesn't match actual terminal
```
Rich text markup (e.g., `[b]...[/b]`) counts toward character limit but doesn't consume visual width.

---

### BUG-010: Tasks Not Reasonably Commit-Sized

**Severity**: MEDIUM
**Location**: Task decomposition in `tools/epic/phases/decompose.py`

**Symptom**: Each task contains 4-5 distinct operations that should be separate commits.

**Example from state.json**:
```
"Phase 1.1: ... Add member declarations ... convert implementations ...
update all call sites ... remove freestanding declarations"
```

This single task involves:
1. Add declarations (commit 1)
2. Convert implementations (commit 2)
3. Update call sites (commit 3)
4. Remove old declarations (commit 4)

**Impact**: Atomic verification becomes impossible; partial failures require full rollback.

---

### BUG-011: No Explore/Research Tasks Created

**Severity**: MEDIUM
**Location**: `tools/epic/orchestrator.py:170-267`

**Symptom**: Plan only shows IMPLEMENTATION tasks, no EXPLORE or RESEARCH tasks visible.

**Evidence from state.json**: Root DESIGN task has 8 children, all IMPLEMENTATION type.

**Root Cause**: Initial task tree skeleton includes EXPLORE/RESEARCH tasks, but design phase completion triggered replanning that replaced them entirely with implementation tasks.

---

## Low Severity Bugs

### BUG-012: Metrics Update Frequency Too Low

**Severity**: LOW
**Location**: `tools/epic/orchestrator.py`, `tools/epic/state.py:225-230`

**Symptom**: Token counts update very infrequently.

**Root Cause**: State only saved at task boundaries (completion, failure, replan). During long-running tasks, metrics are not persisted until the task finishes.

---

### BUG-013: Schema Version Mismatch in Documentation

**Severity**: LOW
**Location**: README.md vs state.json

**Symptom**: Documentation inconsistent with implementation.

**Evidence**:
- README states "schema version is 2"
- Actual state.json has `schema_version: 3`

---

### BUG-014: Keybindings Not Documented

**Severity**: LOW
**Location**: README.md

**Missing Documentation**:
- `q`: Quit
- `t`: Toggle tail mode
- `m`: Toggle metrics view

---

### BUG-015: Screenshot Failures Silently Logged

**Severity**: LOW
**Location**: `tools/epic/tui/app.py:172-181`

**Root Cause**:
```python
except Exception as e:
    logger.debug(f"Screenshot failed: {e}")  # DEBUG level, invisible
```

Failed screenshots are not visible unless DEBUG logging enabled.

---

## Summary Table

| Bug ID | Severity | Component | Impact |
|--------|----------|-----------|--------|
| BUG-001 | CRITICAL | Replanner/State | Failed tasks skipped, no retry |
| BUG-002 | CRITICAL | Metrics | Requirements phase costs lost |
| BUG-003 | HIGH | TUI Events | No task progress visibility |
| BUG-004 | HIGH | Screenshots | Plan changes not captured |
| BUG-005 | HIGH | Task Naming | Poor hierarchy, long names |
| BUG-006 | MEDIUM | TUI Log | Tail mode broken after click |
| BUG-007 | MEDIUM | TUI Tree | Text overflow/truncation |
| BUG-008 | MEDIUM | TUI Overview | Epic name not shown |
| BUG-009 | MEDIUM | TUI Overview | String overflow |
| BUG-010 | MEDIUM | Decompose | Non-atomic tasks |
| BUG-011 | MEDIUM | Orchestrator | Missing explore/research tasks |
| BUG-012 | LOW | State | Infrequent metrics updates |
| BUG-013 | LOW | Docs | Schema version mismatch |
| BUG-014 | LOW | Docs | Missing keybinding docs |
| BUG-015 | LOW | Screenshots | Silent failures |

---

## Recommended Priority Fixes

1. **BUG-001**: Implement proper failed task handling (retry mechanism or explicit user notification)
2. **BUG-002**: Transfer initial metrics to state.agent_metrics before orchestration
3. **BUG-003**: Add missing event handlers for sub-phase progress
4. **BUG-004**: Add `_take_screenshot()` calls to replan_completed, task_tree_updated, state_updated handlers
5. **BUG-005**: Add task description post-processing or enforce naming conventions in prompts
