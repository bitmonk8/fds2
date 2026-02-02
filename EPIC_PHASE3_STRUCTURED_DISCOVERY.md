# Phase 3: Structured Discovery Output

- **Analysis document**: `EPIC_SESSION_ANALYSIS3.md`
- **Dependencies**: None (can be implemented standalone)
- **Supersedes**: Phase 1A (`EPIC_PHASE1_PROMPT_FIXES.md`) — the `discoveries` field changes from `str | None` to `list[DiscoveryItem]`, making the string normalization moot
- **Enables**: Phase 4 (`EPIC_PHASE4_COMPLEXITY_CIRCUIT_BREAKER.md`) — the `scope_exceeded` category uses this schema
- **Enables**: Phase 5B (`EPIC_PHASE5_CONDITIONAL_CHANGES.md`) — observation-category items feed into the knowledge-integration mechanism
- **Risk**: Medium
- **Estimated savings**: ~$19-51/session

This is the most impactful structural change. Deploy after Phase 1-2 (`EPIC_PHASE1_PROMPT_FIXES.md`, `EPIC_PHASE2_MECHANICAL_VALIDATION.md`) have been validated in a real session.

---

## 3A. Structured Discovery Output with Replan Classification

**Target**: `tools/epic/tasks/implementation.py` (schema + prompt + processing); `tools/epic/orchestrator.py` (replan trigger); `tools/epic/documents.py` (remove `has_documents()` dependency)
**Problems addressed**: P6 (all false positives), D1, D2, D3, D4 (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: ~$19-51/session

### Problem Context

The current `discoveries: str | None` field in `ImplementationResult` is a binary signal: null = no findings, non-null = findings exist -> FINDINGS.md created -> replan triggered. There is no way for the agent to distinguish between:
- "I noticed X but it doesn't affect the plan" (observation)
- "I found Y and this definitely needs new tasks" (actionable finding)
- "I found Z and the design assumption about W is wrong" (design invalidation)

The orchestrator's replan trigger (`orchestrator.py:491-497`) is also binary: if FINDINGS.md exists, replan. No evaluation of whether the findings describe new work.

The PLAN task receives a generic trigger string like `"Plan (after implementation findings)"` with no structured metadata about what changed or what action is needed. The planner must read all documents and infer everything from unstructured prose.

### Solution

#### Step 1 — New schema in `implementation.py`:

```python
class DiscoveryCategory(str, Enum):
    OBSERVATION = "observation"
    NEW_WORK = "new_work"
    DESIGN_INVALIDATED = "design_invalidated"
    KNOWLEDGE_GAP = "knowledge_gap"

class DiscoveryItem(BaseModel):
    summary: str = Field(description="What was discovered")
    category: DiscoveryCategory = Field(description=(
        "observation=informational only (no replan), "
        "new_work=new tasks needed, "
        "design_invalidated=design assumptions broken, "
        "knowledge_gap=critical unknowns found"
    ))

class ImplementationResult(BaseModel):
    implementation_summary: str
    discoveries: list[DiscoveryItem] = Field(default_factory=list)
```

Note: `scope_exceeded` category is omitted here — it is added in Phase 4 (`EPIC_PHASE4_COMPLEXITY_CIRCUIT_BREAKER.md`) when the complexity circuit breaker is implemented. Keeping the enum minimal reduces agent classification errors.

#### Step 2 — Update the implementation agent prompt

Replace the one-line discoveries instruction with ~15 lines of category descriptions. Emphasize: "If you have nothing to report, leave discoveries as an empty list. Do not create items with category 'observation' just to narrate that everything went as planned."

#### Step 3 — Replace `orchestrator.py:491-497`:

```python
# Old: if has_documents(self.project_root, state, task):
# New:
actionable = [
    d for d in impl_result.discoveries
    if d.category != DiscoveryCategory.OBSERVATION
]
if actionable:
    summaries = "; ".join(d.summary for d in actionable)
    trigger_reason = f"implementation findings: {summaries}"
    self.emitter.activity_update(f"Actionable findings detected, replanning...")
    await self._replan(state, task, trigger_reason=trigger_reason)
```

The `has_documents()` check is removed. Observation-only discoveries are logged but do not trigger replans. This subsumes the "Remove Automatic Replan on Document Existence" proposal (D2).

#### Step 4 — Update `plan.py` trigger_info

Include the structured discovery items so the planner receives classified context instead of a generic string.

~60-70 lines across 2-3 files.

### Design Discrepancy Resolution

This change addresses the following discrepancies from the analysis document:

- **D1** (standalone FINDINGS.md): FINDINGS.md no longer triggers replans; replan decisions flow through structured discovery output. FINDINGS.md is still written for actionable discoveries (used by retry logic and human review)
- **D2** (binary replan trigger): Replan is classified — only actionable categories trigger it
- **D3** (no structured directive to planner): Planner receives category + summary, not a generic string
- **D4** (no observation-only signal): `observation` category exists and does not trigger replan

### Impact Estimate

Eliminates 13 false-positive replans (~$13-39 saved). Additional savings from structured planner directives: each necessary replan becomes cheaper because the planner receives a classified trigger instead of re-reading all documents — estimated ~$1-2 saved per necessary replan (6 necessary replans = ~$6-12). Total: ~$19-51 saved per session. Wall-time savings: ~20-40 minutes.

### Risk Analysis

**Breakage risk**: Low — the schema change is backward-incompatible (`str | None` -> `list[DiscoveryItem]`), but there are no external consumers; it is internal to the epic framework. If the new orchestrator logic has a bug (e.g., incorrectly treating all discoveries as observations), necessary replans would be suppressed. Mitigation: add a log line for every replan-suppression decision with the full discovery list.

**Doesn't-work risk**: Medium — the core question is whether agents reliably classify discoveries into the correct category. The 4-category taxonomy is richer than the current binary, which means more ways to get it wrong. An agent that classifies genuine new work as "observation" would suppress a necessary replan. The category boundary between "observation" and "new_work" is inherently fuzzy. Concrete examples in the prompt are essential.

**Iteration risk**: Medium — expect 2-3 iterations on the prompt to get category boundaries right. Each iteration requires a real session to evaluate. The Phase 1A bridge fix (`EPIC_PHASE1_PROMPT_FIXES.md`) buys time for this iteration.

### Validation

Run one epic session on a comparable task set. Verify:
- (a) no false-positive replans
- (b) genuine findings still trigger replans
- (c) agents classify categories correctly in >80% of cases
