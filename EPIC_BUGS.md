# Epic Bugs

Consolidated bug list from metrics and process reviews.

---

## BUG-1: Fatal Agent Errors Don't Record Metrics

**Severity**: MEDIUM

**Location**: `agent/agent.py:117-127` (query), `agent/agent.py:191-202` (query_structured)

```python
except Exception as e:
    self._config.events.claude_completed(
        model=self._config.model,
        cost_usd=0.0,        # ← HARDCODED ZERO
        input_tokens=0,       # ← HARDCODED ZERO
        output_tokens=0,      # ← HARDCODED ZERO
        cached_tokens=0,      # ← HARDCODED ZERO
    )
    sys.exit(f"Agent fatal error: {e}...")
```

**Issue**: When agent encounters fatal error:
1. `record_invocation()` is NOT called
2. Event emits hardcoded zeros
3. `sys.exit()` prevents state save
4. Token consumption is completely lost

**Fix**: Record partial metrics before `sys.exit()`.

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

## BUG-4: Model Name Parsing is Fragile

**Severity**: LOW

**Location**: `agent/metrics.py:47-55`

```python
def _get_model_metrics(self, model: str) -> ModelMetrics:
    model_lower = model.lower()
    if "haiku" in model_lower:
        return self.haiku
    elif "opus" in model_lower:
        return self.opus
    else:
        return self.sonnet  # Default fallback
```

**Issue**: Substring matching could misclassify future model names containing multiple keywords.

**Fix**: Use explicit model version matching against known model IDs.

---

## Summary

| Bug ID | Severity | Issue |
|--------|----------|-------|
| BUG-1 | MEDIUM | Fatal errors don't record partial metrics |
| BUG-2 | MEDIUM | Resume doesn't restore TUI metrics |
| BUG-3 | MEDIUM | TUI metrics diverge from state |
| BUG-4 | LOW | Model name parsing is fragile |
