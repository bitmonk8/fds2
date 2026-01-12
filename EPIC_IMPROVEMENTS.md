# Epic Tool Improvements

## 1. Initial Agent Briefing ✅ COMPLETED

### Problem
The requirements capture agent asks about tests unnecessarily. The epic tool auto-runs build/lint/test via `please build`, `please lint`, `please test`. The agent lacks context about what epic provides.

### Solution
Update prompts in `tools/epic/prompts.py` (CAPTURE_GREETING, CAPTURE_INITIAL):
- Remove questions about test availability
- Add longer greeting explaining epic's capabilities
- Offer to explain how epic works if user asks

### Files
- `tools/epic/prompts.py`: Modify CAPTURE_GREETING, CAPTURE_INITIAL
- `tools/epic/interactive.py`: No changes needed

### Effort
Small - prompt text changes only.

### Resolution
Fixed in `tools/epic/prompts.py`. Added EPIC CAPABILITIES section to both CAPTURE_GREETING and CAPTURE_INITIAL prompts explaining automatic build/lint/test. Added explicit instructions to never ask about tests or testing infrastructure.

---

## 2. Right View Text Cutoff ✅ COMPLETED

### Problem
Text in WorkLog (right panel) is truncated horizontally.

### Solution
Investigate RichLog widget configuration in `tools/epic/tui/widgets.py:374-480`. Options:
- Enable horizontal scrolling
- Enable word wrap (preferred)
- Check `max_width` or `wrap` parameter on RichLog

### Files
- `tools/epic/tui/widgets.py`: WorkLog class (line 374+)

### Effort
Small - widget configuration change.

### Resolution
Fixed in `tools/epic/tui/widgets.py:390`. Added `wrap=True` parameter to RichLog instantiation.

---

## 3. Verbose Subtask Titles ✅ COMPLETED

### Problem
Subtask titles repeat parent task context, wasting space in the narrow left panel. Important info may be truncated.

### Solution
When generating subtasks in decompose phase:
- Strip redundant context from subtask names
- Front-load unique/distinguishing information
- Optionally: show only leaf task name, rely on tree hierarchy for context

### Files
- `tools/epic/phases/decompose.py`: `parse_subtasks()` function
- `tools/epic/prompts.py`: DECOMPOSE_PROMPT - instruct agent to generate concise names

### Effort
Small - prompt guidance + optional post-processing in parse_subtasks().

### Resolution
Fixed in two places:
1. `tools/epic/prompts.py`: Added TITLE STYLE section to DECOMPOSE_TASK prompt with 50-char limit guidance and good/bad examples
2. `tools/epic/phases/decompose.py`: Added `_truncate_title()` helper that truncates titles >50 chars at word boundaries with "..." suffix

---

## 4. Right View Section Headers ✅ COMPLETED

### Problem
When a new task/phase starts, there's no clear visual separator in the WorkLog.

### Solution
Add prominent section headers when starting tasks. The `add_phase_start()` method exists but may need more visual prominence.

### Files
- `tools/epic/tui/widgets.py`: `WorkLog.add_phase_start()` method
- Consider: larger separator, different styling, blank lines

### Effort
Small - styling change.

### Resolution
Fixed in `tools/epic/tui/widgets.py:403-423`. Enhanced `add_phase_start()` with:
- Phase-specific color coding (cyan, blue, green, yellow, magenta, red)
- Full-width separator lines (40 chars)
- Arrow icon prefix for phase name
- Blank line before section for spacing

---

## 5. Flatten Verify Element ✅ COMPLETED

### Problem
Left view shows:
```
└── Verify
    ├── Build
    ├── Lint
    └── Test
```
User wants Build/Lint/Test shown directly without "Verify" wrapper. Any hidden Verify work should also be visible.

### Solution
Modify TaskTreePanel to:
- Not create "Verify" parent node
- Show Build, Lint, Test as direct children of Execute
- Surface any hidden Verify activities as separate visible items

### Files
- `tools/epic/tui/widgets.py`: `TaskTreePanel.update_verify_step()`, `update_execute_sub_phase()`
- `tools/epic/event_emitter.py`: May need new event types

### Effort
Medium - tree structure refactoring.

### Resolution
Fixed in `tools/epic/tui/widgets.py`. Three changes:
1. `update_execute_sub_phase()`: Rename "Verify" to "Review" for display (agent review step)
2. `update_verify_step()`: Parent Build/Lint/Test directly under subtask node
3. Result: Review (agent verification) and Build/Lint/Test appear as siblings of Analyze, Implement, Commit

---

## 6. Flatten Execute Element ✅ COMPLETED

### Problem
Left view shows:
```
Task
└── Execute
    ├── Analyze
    ├── Implement
    └── Verify
```
User wants Analyze, Implement, Verify (flattened) shown directly under task, not nested under Execute.

### Solution
Modify TaskTreePanel to show execute sub-phases as direct children of the task node.

### Files
- `tools/epic/tui/widgets.py`: `TaskTreePanel.update_execute_sub_phase()`
- Tree node parent assignment logic

### Effort
Medium - tree structure refactoring. Can combine with #5.

### Resolution
Fixed in `tools/epic/tui/widgets.py`. Two changes:
1. `update_subtask_phase()`: Skip creating EXECUTE phase node entirely
2. `update_execute_sub_phase()`: Parent sub-phases directly under subtask node
3. Result: Analyze, Implement, Build, Lint, Test, Commit appear directly under subtask

---

## 7. Click-to-Jump Navigation + Tail Mode ✅ COMPLETED

### Problem
Right view auto-follows tail. Hard to review past output. No way to jump to specific task output.

### Solution
1. Make left view items clickable
2. On click: scroll right view to that item's output (need to track output positions)
3. Add 't' keybinding to resume tail-follow mode
4. Display "'t' Tail" in footer alongside "'q' Quit"

### Files
- `tools/epic/tui/widgets.py`:
  - `TaskTreePanel`: Add click handlers
  - `WorkLog`: Track anchor positions per phase/task, add `scroll_to_anchor()` method
- `tools/epic/tui/app.py`: Add 't' keybinding, update footer

### Implementation Details
- Store line/position markers when `add_phase_start()` is called
- Map tree nodes to position markers
- On click: disable auto-scroll, call `scroll_to_anchor()`
- On 't': re-enable auto-scroll, scroll to end

### Effort
Medium-Large - requires position tracking, click handlers, scroll control.

### Resolution
Fixed in two files:
1. `tools/epic/tui/widgets.py`: Added anchor tracking to WorkLog:
   - `_anchors: dict[str, float]` stores scroll positions
   - `_auto_scroll: bool` controls auto-scroll behavior
   - `add_anchor(key)` records current position
   - `scroll_to_anchor(key)` jumps to position and disables auto-scroll
   - `enable_tail_mode()` re-enables auto-scroll
   - All write methods call `_maybe_auto_scroll()` to scroll when enabled
2. `tools/epic/tui/app.py`:
   - Added 't' keybinding with `action_tail_mode()`
   - Added `on_tree_node_selected()` handler for click-to-jump
   - Added `_compute_anchor_key()` to map node data to anchor keys
   - Event handlers create anchors for phases, subtasks, sub-phases, and verify steps

---

## 8. Full Decomposition Before Execution ✅ COMPLETED

### Problem
Currently decomposition happens incrementally - only "next" subtask visible. User wants full recursive decomposition upfront to see entire plan.

### Solution
Change decompose phase to:
1. Create all subtasks first
2. Recursively estimate magnitude for each
3. Recursively decompose LARGE subtasks
4. Display full tree
5. Then begin execution

### Files
- `tools/epic/phases/decompose.py`: `run_decompose()` - separate planning from execution
- `tools/epic/orchestrator.py`: May need new phase or phase restructuring
- `tools/epic/tui/widgets.py`: Ensure tree can display pending subtasks

### Current Behavior (decompose.py)
```python
for subtask in state.subtasks:
    # Executes immediately after creation
    await _run_subtask(subtask, ...)
```

### New Behavior
```python
# Phase 1: Recursive planning
await _plan_all_subtasks_recursively(state)  # New function

# Phase 2: Sequential execution
for subtask in state.subtasks:
    await _run_subtask(subtask, ...)
```

### Effort
Large - significant restructuring of decompose phase.

### Resolution
Implemented in multiple files:
1. `tools/epic/phases/decompose.py`: Added `_plan_all_recursively()` function that recursively runs magnitude estimation and decomposition for all subtasks before execution begins. Called after `_create_initial_subtasks()` in `run_decompose()`.
2. `tools/epic/event_emitter.py`: Added `planning_subtask()` method to EventEmitter, NullEmitter, and TUIEmitter
3. `tools/epic/tui/events.py`: Added `PlanningSubtask` event class
4. `tools/epic/tui/app.py`: Added `on_planning_subtask()` handler
5. `tools/epic/tui/widgets.py`: Added `add_planning_subtask()` method to TaskTreePanel and "planning" status color (cyan)

Flow: After creating initial subtasks, `_plan_all_recursively()` iterates each PENDING subtask, runs magnitude estimation, and if LARGE, decomposes it into sub-subtasks and recurses. This builds the entire task tree before any execution begins.

---

## 9. Parent Task Replan on Failure ✅ COMPLETED

### Problem
When a subtask completely fails, parent should evaluate if new approach is needed and replan.

### Solution
Current code has `_replan_subtasks()` with MAX_REPLAN_ATTEMPTS=2. Verify this works correctly:
- After subtask failure, does parent evaluate alternatives?
- Is re-planning triggered automatically?
- Does the new plan get shown in the UI?

### Files
- `tools/epic/phases/decompose.py`: `_replan_subtasks()`
- Review failure handling in subtask execution loop

### Effort
Small-Medium - may be working, needs verification and possible enhancement.

### Resolution
Investigation confirmed replanning works automatically but lacked UI feedback. Added:
1. `ReplanStarted` event in `tools/epic/tui/events.py`
2. `replan_started()` method in `EventEmitter`, `NullEmitter`, `TUIEmitter`
3. `add_replan()` method in `WorkLog` widget with prominent yellow separator
4. Event emission in `decompose.py` before `_replan_subtasks()` call
5. Handler in `app.py` to display replan notification in WorkLog

Now when replanning occurs, users see a prominent yellow banner showing attempt number and failed subtask name.

---

## 10. Fix Token Count Display ✅ COMPLETED

### Problem
"In" token count shows cached + uncached tokens. User expects "In" to show only uncached (new) tokens.

### Current Code (widgets.py:90-102)
```python
total_input = input_tokens + cached_tokens  # BUG: Shows total context, not new tokens
```

### Solution
Change to show uncached input tokens only:
```python
total_input = input_tokens  # Only new/uncached tokens
```

Also verify aggregation across sessions is correct in:
- `tools/epic/state.py`: TokenMetrics.add()
- `tools/epic/claude_client.py`: Token extraction from response

### Files
- `tools/epic/tui/widgets.py`: Line 90-102 in SummaryPanel
- `tools/epic/state.py`: TokenMetrics class (verify aggregation)

### Effort
Small - arithmetic change + verification.

### Resolution
Fixed in `tools/epic/tui/widgets.py:90-91`. Changed from `self.input_tokens + self.cached_tokens` to just `self.input_tokens`. Cache hits displayed separately.

---

## 11. Parent Task Verification ✅ COMPLETED

### Problem
When all subtasks complete, parent auto-completes without verifying its own objectives. Wrong assumptions during decomposition aren't caught.

### Solution
Add parent verification step after all subtasks complete:
1. After subtasks done, run verification agent
2. Agent checks if parent task's original goals are met
3. If not met: amend plan with additional subtasks
4. If impossible to meet: fail parent (triggers grandparent replan)

### Files
- `tools/epic/phases/decompose.py`: Add verification step after subtask loop
- `tools/epic/prompts.py`: Add PARENT_VERIFY prompt
- `tools/epic/state.py`: May need parent verification state field

### Effort
Medium-Large - new verification logic and prompts.

### Resolution
Implemented in multiple files:
1. `tools/epic/state.py`: Added `parent_verify_attempts` field to EpicState for tracking attempts
2. `tools/epic/prompts.py`: Added `PARENT_VERIFY` prompt with three response types: OBJECTIVES_MET, GAPS_ADDRESSABLE, GAPS_UNADDRESSABLE
3. `tools/epic/tui/events.py`: Added `ParentVerifyStarted` and `ParentVerifyCompleted` events
4. `tools/epic/event_emitter.py`: Added emitter methods for new events to EventEmitter, NullEmitter, TUIEmitter
5. `tools/epic/phases/decompose.py`: Added `_verify_parent_objectives()`, `_parse_parent_verify_response()`, `_amend_plan_with_subtasks()` functions; integrated verification into main loop after all subtasks complete
6. `tools/epic/tui/app.py`: Added handlers for UI feedback

Flow: After all subtasks complete, invoke Claude with PARENT_VERIFY prompt. If OBJECTIVES_MET, complete. If GAPS_ADDRESSABLE, add new subtasks and continue loop. If GAPS_UNADDRESSABLE, fail. Max 2 verification cycles before failing.

---

## Priority Ordering (by dependency and impact)

1. ~~**#10 Token Count** - Small, quick fix, improves accuracy~~ ✅
2. ~~**#2 Text Cutoff** - Small, improves usability~~ ✅
3. ~~**#4 Section Headers** - Small, improves readability~~ ✅
4. ~~**#1 Agent Briefing** - Small, improves UX~~ ✅
5. ~~**#3 Subtask Titles** - Small, improves readability~~ ✅
6. ~~**#5 + #6 Flatten Verify/Execute** - Medium, combine into one change~~ ✅
7. ~~**#9 Replan on Failure** - Small-Medium, verify existing functionality~~ ✅
8. ~~**#7 Click-to-Jump** - Medium-Large, significant UX improvement~~ ✅
9. ~~**#11 Parent Verification** - Medium-Large, correctness improvement~~ ✅
10. ~~**#8 Full Decomposition** - Large, major architectural change~~ ✅
