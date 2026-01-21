# Epic Bugs

Consolidated bug list from metrics and process reviews.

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
| BUG-3 | MEDIUM | TUI metrics diverge from state |
