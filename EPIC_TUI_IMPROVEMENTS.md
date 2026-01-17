# Epic TUI Improvements

Analysis of TUI issues observed in epic session screenshots.

---

## Root Cause: Architectural Violation

The individual issues below stem from a fundamental architectural problem: the TUI maintains its own parallel state instead of rendering directly from `EpicState`.

### Current Architecture (Broken)

```
EpicState (state.py)              PlanPanel._plan_state (widgets.py)
┌─────────────────────────┐       ┌─────────────────────────┐
│ Complete truth          │       │ Duplicate subset        │
│ - phase                 │       │ - phases{}              │
│ - subtasks[]            │  ──X──│ - subtasks{}            │  ← NO direct link
│ - status                │       │ - active_activity       │
│ - timing                │       └─────────────────────────┘
│ - errors                │                  ↑
│ - verification          │           Events (incremental)
│                         │                  │
│ Persisted to disk       │         Orchestrator emits events
└─────────────────────────┘
```

**Problems with current design:**

1. `PlanPanel` maintains `_plan_state` dict - a duplicate, not derived from `EpicState`
2. Events incrementally update `_plan_state` via methods like `add_subtask()`, `update_phase_status()`
3. On resume, `_plan_state` starts **blank** - no hydration from persisted `EpicState`
4. `_rebuild_tree()` rebuilds from `_plan_state`, not from `EpicState`
5. State can diverge if events are lost or misordered

**Key code locations:**
- `widgets.py:148-152` - `_plan_state` declaration (the duplicate)
- `widgets.py:210-303` - `_rebuild_tree()` renders from `_plan_state`
- `widgets.py:304-407` - incremental update methods modify `_plan_state`
- `app.py:225-256` - event handlers call incremental updates

### Correct Architecture (Intent)

```
EpicState (state.py)
┌─────────────────────────┐
│ Single source of truth  │
│ Complete state          │──────→ PlanPanel.render_from(state)
│ Persisted to disk       │        (no local _plan_state)
└─────────────────────────┘
           ↑
    Orchestrator updates
    EpicState, saves to disk,
    signals PlanPanel to re-render
```

**Correct behavior:**
1. `EpicState` is the only plan state - complete, persistable
2. `PlanPanel` has no `_plan_state` - renders directly from `EpicState` snapshot
3. Orchestrator updates `EpicState`, then signals view to refresh
4. On resume, `EpicState` loads from disk, view renders from it immediately
5. No incremental updates to view - always full rebuild from `EpicState`

### Required Refactoring

1. **Delete `_plan_state`** from `PlanPanel`
2. **Add `render_from_state(state: EpicState)`** method that rebuilds tree directly from `EpicState`
3. **Remove incremental update methods**: `add_subtask()`, `update_phase_status()`, `add_planning_subtask()`, etc.
4. **Change event flow**: Events signal "state changed", view queries `EpicState` and rebuilds
5. **On resume**: Load `EpicState` from disk, call `render_from_state()` immediately

---

## Issue 1: Completed Phases Show Grey Instead of Green on Resume

**Symptom**: When a session is resumed, all completed phases (Capture, Setup, Requirements, etc.) appear grey/dim instead of green.

**Root Cause**: Direct consequence of the architectural violation above.

`PlanPanel` initializes `_plan_state` with all phases as `"pending"`. On resume, `EpicState` is loaded but never used to populate the view. The view starts blank and only updates via events emitted during forward execution.

**Fix**: Implement the correct architecture. When `PlanPanel` renders from `EpicState` directly, completed phases will show as green because their status is preserved in the persisted state.

---

## Issue 2: Remove "E:" / "D:" Prefix on Task Names

**Symptom**: Tasks show prefixes like "E:**Remove all type..." where "E:" appears unexpectedly.

**Root Cause**: `tools/epic/tui/widgets.py:264-270`

LARGE subtasks get a mode prefix when in "decomposing" or "executing" mode:
```python
if mode == "decomposing":
    mode_prefix = "D:"
elif mode == "executing":
    mode_prefix = "E:"
```

This feature adds no value - the current phase is already visible in the tree structure and overview panel.

**Fix**: Remove the feature entirely.

1. Delete mode prefix logic in `widgets.py:264-270`:
```python
# DELETE these lines:
mode = task_state.get("mode", "")
mode_prefix = ""
if mode == "decomposing":
    mode_prefix = "D:"
elif mode == "executing":
    mode_prefix = "E:"
```

2. Remove `{mode_prefix}` from label formatting in `widgets.py:274-280`.

3. Delete `update_subtask_mode()` method in `widgets.py:409-419`.

4. Delete `subtask_mode_changed()` calls in `orchestrator.py:199,211`.

5. Delete `SubtaskModeChanged` event class in `events.py`.

6. Delete event handler `on_subtask_mode_changed()` in `app.py`.

---

## Issue 3: Subtasks Shown Under "Execute" Parent Element

**Symptom**: All subtasks appear as children of "Execute" phase node. User wants subtasks shown directly without the Execute wrapper.

**Root Cause**: `tools/epic/tui/widgets.py:246-259`

Subtasks without an explicit parent default to the phase node:
```python
if parent_id and parent_id in self._task_nodes:
    parent_node = self._task_nodes[parent_id]
else:
    phase_key = f"phase:{under_phase}"
    parent_node = self._task_nodes.get(phase_key)
```

By design, all EXECUTE subtasks are nested under the EXECUTE phase.

**Fix Options**:
1. **Flatten hierarchy**: For `under_phase="EXECUTE"`, add subtasks directly to `tree.root` instead of under the phase node.
2. **Hide EXECUTE phase node**: Don't render the EXECUTE phase node at all, treat EXECUTE subtasks as root-level siblings of the phase nodes.
3. **Collapse EXECUTE visually**: Keep the structure but auto-expand EXECUTE and hide its label (tree customization).

**Recommended**: Option 2 - skip creating the EXECUTE phase node in `_rebuild_tree()`, add EXECUTE subtasks directly to root.

---

## Issue 4: Decompose Phase Should Never Have Children

**Symptom**: Decompose phase shows an expansion arrow and has child nodes. DECOMPOSE should be a leaf node with no children.

**Root Cause**: Two code paths add children to DECOMPOSE:

1. **Planning subtasks** - `widgets.py:346-364` `add_planning_subtask()`:
```python
self._plan_state["subtasks"][task_id] = {
    ...
    "under_phase": "DECOMPOSE",  # BUG: causes subtask to appear under DECOMPOSE
}
```

2. **Parent verify nodes** - `widgets.py:421-459` `add_parent_verify_node()`:
```python
decompose_node.add(label, ...)  # BUG: adds child directly to DECOMPOSE
```

**Fix**: Remove DECOMPOSE from expandable phases and delete child-adding code.

1. In `widgets.py:162,237`, change:
```python
allow_expand = phase in ("EXECUTE", "DECOMPOSE")
# TO:
allow_expand = phase == "EXECUTE"
```

2. Delete `add_planning_subtask()` method entirely, or change it to not add to tree.

3. Delete `add_parent_verify_node()` and `update_parent_verify_status()` methods.

4. Delete `PlanningSubtask` event handling in `app.py`.

5. Delete `ParentVerifyStarted` / `ParentVerifyCompleted` event handling in `app.py`.

---

## Issue 5: Redundant "Task Progress" Root Element

**Symptom**: The Plan view has a root element "Task Progress" that contains all phases. Since it's the only root, it's redundant and adds unnecessary hierarchy depth.

**Root Cause**: `tools/epic/tui/widgets.py:156`

```python
tree: Tree[dict] = Tree("Task Progress", id="task-tree-inner")
tree.root.expand()
```

Textual's `Tree` widget requires a root label.

**Fix Options**:
1. **Use show_root=False**: Textual Tree widget supports `show_root=False` parameter:
```python
tree: Tree[dict] = Tree("Task Progress", id="task-tree-inner")
tree.show_root = False
```
This hides the root node but keeps phases as direct visible children.

2. **Empty root label**: Set root label to empty string (may have visual artifacts).

**Recommended**: Option 1 - use `show_root = False`.

---

## Summary of Required Changes

| Issue | Change |
|-------|--------|
| **Architecture** | Delete `_plan_state`, render directly from `EpicState` |
| Grey completed phases | Fixed by architecture change |
| E:/D: prefix | Remove feature entirely (delete mode tracking code) |
| Execute parent wrapper | Skip EXECUTE phase node, add subtasks to root |
| Decompose children | Remove DECOMPOSE from expandable, delete child-adding code |
| Task Progress root | Set `tree.show_root = False` |

---

## Implementation Priority

1. **Architecture refactor** - Fix the root cause, eliminates Issue 1 automatically
2. **Task Progress root** - Simple one-line fix
3. **E:/D: prefix** - Remove feature, delete code from multiple files
4. **Decompose children** - Remove child-adding code, make DECOMPOSE a leaf node
5. **Execute wrapper** - Requires tree structure redesign, test thoroughly
