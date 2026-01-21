# Epic Bugs

Consolidated bug list from metrics and process reviews.

---

## BUG-2: Resume Doesn't Restore TUI Metrics Display

**Severity**: MEDIUM

**Location**: `tui/app.py:343`

```python
def on_state_hydrate(self, event: StateHydrate) -> None:
    tree_panel = self.query_one("#task-tree", PlanPanel)
    tree_panel.hydrate_from_state(event.tasks)  # Only task tree!
```

**Issue**: When resuming an epic:
1. Hydration syncs task tree to TUI
2. Metrics are NOT synced
3. TUI metrics display starts at 0

**Impact**: User resumes epic and sees metrics counter at zero, even though actual accumulated metrics are in state file.

**Fix**: Add metrics to `StateHydrate` event and sync `OverviewPanel` properties during hydration.

---

## BUG-3: TUI Metrics Diverge from State

**Severity**: MEDIUM

**Location**: `tui/app.py:294-317`

**Issue**: TUI metrics are updated from events, not fetched from persisted state. Two sources of truth:
1. In-memory `AgentMetrics` in orchestrator (source of truth, persisted)
2. TUI widget properties (display only, not persisted)

**Risk**: If TUI misses an event, metrics won't match state file. Combined with BUG-2, this creates permanent desync on resume.

**Fix**: TUI should periodically fetch metrics from state, or metrics should be pushed from state rather than accumulated from events.

---

## Summary

| Bug ID | Severity | Issue |
|--------|----------|-------|
| BUG-2 | MEDIUM | Resume doesn't restore TUI metrics |
| BUG-3 | MEDIUM | TUI metrics diverge from state |
