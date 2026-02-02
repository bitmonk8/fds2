# Phase 2: Mechanical Validation and Cleanup

- **Analysis document**: `EPIC_SESSION_ANALYSIS3.md`
- **Dependencies**: None (both changes are independent of each other and of Phase 1)
- **Depends on this**: None
- **Risk**: Very low to low
- **Estimated savings**: ~$12-33/session

Both changes are independent of each other and of Phase 1. They are pure Python logic — no LLM behavioral dependencies, no schema changes.

---

## 2A. Validate Task Ordering Invariant Mechanically

**Target**: `tools/epic/tasks/plan.py` — `_validate_plan()` (~line 1425) and `_fix_non_pending_tasks()` (~line 1184)
**Problems addressed**: P7 (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: Prevents P7 class entirely; defense-in-depth for Phase 1D (`EPIC_PHASE1_PROMPT_FIXES.md`)

### Problem Context

After a replan, the planner inserted new PENDING tasks before existing COMPLETED tasks in the child list. The `_fix_non_pending_tasks()` function restores dropped completed tasks at `min(original_idx, len(corrected))`, which can place restored completed tasks after new pending tasks when the planner produces a shorter list with different ordering. The `_validate_plan()` function checks 7 things but does not check that pending tasks never appear before completed/failed tasks.

### Solution

Two edits:

**Edit 1** — `_fix_non_pending_tasks()`: After all completed/failed task re-injections (after the loop ending ~line 1233), stable-sort the child list so all non-pending tasks precede all pending tasks, preserving relative order within each group:

```python
# Ensure non-pending tasks precede pending tasks (stable sort)
def _ordering_key(task_id):
    task = state.tasks[task_id]
    return 0 if task.status != TaskStatus.PENDING else 1

corrected.sort(key=_ordering_key)
```

**Edit 2** — `_validate_plan()`: Add a check after existing validations:

```python
# Validate: no PENDING task before a COMPLETED/FAILED task
seen_pending = False
for child_id in parent.children:
    child = state.tasks[child_id]
    if child.status == TaskStatus.PENDING:
        seen_pending = True
    elif seen_pending and child.status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
        raise PlanTaskError(
            f"Ordering violation: PENDING task before {child.status.value} task "
            f"'{child.name}' in children of '{parent.name}'"
        )
```

~15 lines total across 2 locations in one file.

### Impact Estimate

P7 caused ~$5-10 in redundant task execution in this session. The mechanical check prevents this entirely with zero runtime cost (pure Python list traversal). More importantly, it prevents silent correctness bugs — a misordered task list can cause the orchestrator to execute work out of dependency order, producing cascading failures.

### Risk Analysis

**Breakage risk**: Near-zero — the stable sort preserves relative ordering within each group (non-pending, pending), so no existing correct orderings are disturbed. The validation check only rejects plans that violate an invariant the orchestrator already depends on.

**Doesn't-work risk**: Near-zero — this is a mechanical invariant check with a clear specification. Either the list is correctly ordered or it isn't. No LLM behavior dependency.

**Iteration risk**: Very low — the logic is simple enough to get right on the first implementation. Unit-testable with synthetic data. Expect 0-1 iterations.

---

## 2B. Centralize Agent Artifact Cleanup in agent.py

**Target**: `tools/epic/agent/agent.py` — `query()` method's finally block; `tools/epic/git_utils.py` — `async_cleanup_artifacts()`; `tools/epic/tasks/implementation.py` ~line 403
**Problems addressed**: P4, P5 (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: ~$12-23/session (artifact-related failures and git errors eliminated)

### Problem Context

Agents create junk files that interfere with git and the project tree:

1. **Windows reserved filenames** (P5): `nul`, `con`, `aux`, etc. — created when the model emits bash commands targeting `/dev/null`-style paths on Windows.
2. **Stray temp/diff files** (P4): Files like `__diff_tmp.txt`, scratch files, or files with garbled Unicode paths — created when agents redirect output or create working files in the project tree.

The existing cleanup function `async_cleanup_artifacts()` in `git_utils.py` handles category 1 but is only called from one location: `implementation.py:403`, before the verification phase of implementation tasks. Files created during planning, investigation, or other non-implementation agent queries are not cleaned up.

### Solution

Three edits:

**Edit 1** — Extend `async_cleanup_artifacts()` in `git_utils.py` to also detect and remove stray temp files. Add patterns for `__diff_tmp*`, `__temp*`, and untracked files with non-ASCII characters in the project root:

```python
# Additional artifact patterns (beyond Windows reserved names)
ARTIFACT_PATTERNS = [
    r"^__diff_tmp",
    r"^__temp",
    r"\.tmp$",
]
```

Add a loop after the existing reserved-name cleanup that checks untracked files against these patterns and removes matches. ~15-20 lines.

**Edit 2** — In `agent.py`'s `query()` finally block (alongside the existing `_disconnect()` call), add the cleanup call when the query had write/execute tool access:

```python
finally:
    await self._disconnect()
    if self._tools & (Tools.EXECUTE | Tools.WRITE):
        await async_cleanup_artifacts(self.project_root)
```

~3 lines.

**Edit 3** — Remove the old call site at `implementation.py:403`.

~25-30 lines total across 3 files.

### Impact Estimate

P4 consumed 4 task attempts (~$3-5) to delete one garbled temp file. P5 caused errors in 9+ incidents, each requiring agent recovery time (~$1-2 per incident). Total direct savings: ~$12-23 per session. Wall-time savings: ~30-60 minutes from avoided git error recovery.

### Risk Analysis

**Breakage risk**: Low — the cleanup only targets untracked files matching specific artifact patterns. Keep patterns narrow and specific (`__diff_tmp*`, `__temp*`, Windows reserved names); do not use broad globs like `*.tmp` without also checking that the file was created during the current agent query (timestamp comparison). The move from `implementation.py` to `agent.py` increases cleanup frequency (every write-capable query vs. only implementation verification phases), which has negligible cost.

**Doesn't-work risk**: Very low — the existing cleanup for reserved filenames already works. Garbled-Unicode filenames may not match any pattern reliably because the garbling is unpredictable. The "non-ASCII untracked files" heuristic catches these but risks false-positiving on legitimate non-ASCII filenames in internationalized projects. For this codebase (English-only filenames), the risk is negligible.

**Iteration risk**: Very low — pattern list may need occasional extension. Expect 0-1 iterations.
