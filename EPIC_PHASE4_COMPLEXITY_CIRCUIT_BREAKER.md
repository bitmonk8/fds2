# Phase 4: Complexity Circuit Breaker

- **Analysis document**: `EPIC_SESSION_ANALYSIS3.md`
- **Dependencies**: Phase 3 (`EPIC_PHASE3_STRUCTURED_DISCOVERY.md`) — uses the structured discovery schema for `scope_exceeded` signaling
- **Depends on this**: None
- **Risk**: High
- **Estimated savings**: ~$50-70/session on scope-explosion tasks

Deploy only after Phase 3 is validated. Depends on the structured discovery schema for the `scope_exceeded` signaling path.

---

## 4A. Planner-Communicated Complexity Expectations with Early Rejection

**Target**: `tools/epic/tasks/plan.py` (schema + prompt); `tools/epic/tasks/implementation.py` (diff-stat check + rejection path); `tools/epic/orchestrator.py` (rejection vs. failure distinction)
**Problems addressed**: P8, P2 — scope explosion (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: ~$50-70/session on scope-explosion tasks

### Problem Context

The planner designs tasks to be "simple" — single-file renames, single-type conversions, isolated scope. But once a task enters implementation, there is no mechanism to detect that the task has turned out to be not simple, and no mechanism to abort early and return the problem to the planner with an explanation.

Instead, the implementation agent keeps retrying until either:
- It accidentally lands on a passing state (success by attrition)
- It hits the 20-attempt safety limit (hard failure, full revert)
- The session is terminated externally

The planner only re-engages after a hard failure (3x task failure triggers replan). There is no soft escalation path.

Manifestations from the session:

| Task | Expected Complexity | Actual Complexity | Attempts | Outcome |
|------|-------------------|-------------------|----------|---------|
| `b760ea2d` — version constants (P1) | Simple macro->constexpr | Unresolvable reviewer conflict | 14 | Session killed |
| `40e1094b` — rename FDS_dbi + FDS_meta (P2) | Simple type rename | 22+ name collisions on `meta`, 250+ on `dbi` | 3x20 = 60 | 3x hard failure, then replan |
| `4c075188` — rename FDS_meta in meta.h | Simple type rename | Same collision problem; 60+ C2275 errors per attempt | 3x20 = 60 | 3x hard failure, then two-stage fix |
| `6ae6a774` — delete `__diff_tmp.txt` (P4) | Trivial file delete | Unicode-garbled path + `nul` interference | 3 | 3x failure, replan, workaround |

P2 alone: 60 implementation attempts across 3 task runs, ~$50, ~8 hours — all producing zero committed code. A single escalation after the first 5 attempts would have saved ~$45 and ~7 hours.

### Solution

#### Planner-side: complexity estimate fields on task specs

The planner must populate a `complexity` object on every IMPLEMENTATION task spec:

```python
class TaskComplexity(BaseModel):
    max_lines_modified: int = Field(description="Max lines expected to be changed")
    max_lines_added: int = Field(description="Max new lines expected")
    max_lines_deleted: int = Field(description="Max lines expected removed")
```

Add as optional field on IMPLEMENTATION task specs. Update planner prompt to instruct: "Estimate conservatively. Round up by 50% if unsure." ~15 lines schema + ~10 lines prompt.

#### Extend the discovery category enum

Add `scope_exceeded` to the `DiscoveryCategory` enum (extending Phase 3's schema from `EPIC_PHASE3_STRUCTURED_DISCOVERY.md`):

```python
class DiscoveryCategory(str, Enum):
    OBSERVATION = "observation"
    NEW_WORK = "new_work"
    DESIGN_INVALIDATED = "design_invalidated"
    KNOWLEDGE_GAP = "knowledge_gap"
    SCOPE_EXCEEDED = "scope_exceeded"  # Added by Phase 4
```

#### Implementer-side: mechanical threshold check

In the implementation agent's retry loop (`implementation.py`), add a periodic `git diff --stat` check. If any metric exceeds **3x** the planner's estimate, stop immediately and return a rejection with a `scope_exceeded` discovery item containing: planner estimates, actual counts, and a description of what caused the explosion. ~30-40 lines.

#### Orchestrator: rejection vs. failure distinction

In `orchestrator.py`, distinguish rejection from failure:

```python
scope_exceeded = any(
    d.category == DiscoveryCategory.SCOPE_EXCEEDED
    for d in impl_result.discoveries
)
if scope_exceeded:
    # Skip retry loop, immediate replan with rejection context
    await self._replan(state, task, trigger_reason="scope exceeded")
```

Three implementation outcomes:

1. **Success** — task completed, commit produced
2. **Rejection** — task stopped early because scope exceeded expectations. Triggers immediate replan (no retries). The planner receives the structured rejection reason and must re-scope: split the task, add prerequisites, or redesign the approach. The planner must not re-emit the same task unchanged.
3. **Failure** — task exhausted its attempt budget without succeeding. Existing retry-then-replan behavior applies.

~100-120 lines across 3-4 files.

### Tuning

The 3x multiplier needs calibration. Start at 3x, collect data from 2-3 sessions, adjust. If the planner consistently underestimates, increase to 5x or switch to a fixed absolute threshold (e.g., 500 lines) as fallback.

### Impact Estimate

The single largest savings opportunity. P2 alone cost ~$50 and ~8 hours with zero productive output. With early rejection, the first attempt would have been rejected after ~5 edits (~$8 cost), saving ~$42 and ~7 hours on P2 alone. Estimated total savings across all P8 manifestations: ~$50-70 per session. Wall-time savings: ~8-10 hours.

### Risk Analysis

**Breakage risk**: Medium — premature rejection is the primary danger. If the planner systematically underestimates (likely — LLMs are optimistic), even the 3x multiplier may not prevent frequent false rejections. A task estimated at 30 lines that legitimately needs 150 would be rejected at 90 lines, forcing a replan that re-emits the same task with a higher estimate — creating a retry loop at the planner level instead of the implementer level. The `git diff --stat` check counts lines across all files, but the planner's estimate may be per-file or per-scope — the comparison semantics must be precisely defined.

**Doesn't-work risk**: Medium-high — the entire proposal rests on the planner's ability to produce meaningful line-count estimates. If the planner cannot do this reliably (untested), the circuit breaker fires on noise rather than signal. A simpler alternative — a fixed absolute threshold (e.g., 500 lines) — would be less precise but immune to estimation error.

**Iteration risk**: High — the 3x multiplier, the estimate granularity (per-file vs. total), the check frequency, and the planner's estimation prompt all need tuning. Each parameter change requires a real session to validate. Expect 3-5 iteration cycles.
