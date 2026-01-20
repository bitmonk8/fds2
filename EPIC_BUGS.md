# Epic Tool Bug Report

Investigation Date: 2026-01-20
Session Analyzed: `.epic/logs/20260120_155849_e66c812d.md`

---

## Medium Severity Bugs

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

## Summary Table

| Bug ID | Severity | Component | Impact |
|--------|----------|-----------|--------|
| BUG-010 | MEDIUM | Decompose | Non-atomic tasks |
| BUG-011 | MEDIUM | Orchestrator | Missing explore/research tasks |
