# Epic Process Review

Review of the epic tool's development process implementation against its README documentation.

## Executive Summary

The epic tool implementation is **highly faithful to its documented design**. The core architecture, task types, model selection strategy, and convergence controls are correctly implemented. However, several issues were found in prompt quality, unused code paths, and minor documentation imprecisions.

---

## Documentation vs Implementation

### Verified Correct Implementations

| Feature | README Location | Implementation | Status |
|---------|-----------------|----------------|--------|
| Task Types (EXPLORE, RESEARCH, DESIGN, IMPLEMENTATION) | Line 65-77 | state.py:TaskType enum | CORRECT |
| Task States (PENDING, RUNNING, COMPLETED, FAILED, NEEDS_REPLAN) | Line 78-84 | state.py:TaskStatus enum | CORRECT |
| Model Selection: Explore=Sonnet | Line 90-96 | explore.py:119 | CORRECT |
| Model Selection: Research=Haiku | Line 90-96 | research.py:119 | CORRECT |
| Model Selection: Design=Opus | Line 90-96 | design.py:119 | CORRECT |
| Model Selection: Implementation=Sonnet/Opus escalation | Line 90-96 | implementation.py:185-210 | CORRECT |
| MAX_REPLAN_PER_TASK=10 | Line 104 | replanner.py:23 | CORRECT |
| MAX_REPLAN_PER_EPIC=50 | Line 104 | replanner.py:24 | CORRECT |
| OSCILLATION_WINDOW=3 | Line 104 | replanner.py:25 | CORRECT |
| MAX_VERIFICATION_ATTEMPTS=3 | Line 104 | implementation.py:28 | CORRECT |
| ESCALATION_THRESHOLD=1 | Line 104 | implementation.py:29 | CORRECT |
| Document visibility (self + ancestors only) | Line 125-135 | documents.py:45-78 | CORRECT |
| Initial plan has no implementation tasks | Line 52-58 | orchestrator.py:245-260 | CORRECT |
| Design phase enforced before implementation | BUG-011 fix | replanner.py:462-473 | CORRECT |
| Code rollback on failure, findings preserved | Line 180-185 | orchestrator.py:385-395 | CORRECT |
| Depth-first execution | Line 45 | orchestrator.py:295-340 | CORRECT |

### Discrepancy Found

**Oscillation Window Description** (Minor)

- README Line 104: `OSCILLATION_WINDOW | 3 | Consecutive similar replans trigger failure`
- Implementation (replanner.py:573): `return similar_count >= OSCILLATION_WINDOW - 1`

The actual threshold is `>= 2` similar replans in the last 3 attempts, not exactly 3 consecutive. The README wording is imprecise - should say "2 or more similar replans in the last 3 trigger failure."

---

## Prompt Quality Issues

### Critical Issues

**ISSUE-P1: Unused Prompt Templates**

The following prompts in `prompts.py` are defined but not used by their corresponding task implementations:

| Prompt | Location | Task File | Issue |
|--------|----------|-----------|-------|
| `RESEARCH_CODEBASE` | prompts.py:245-259 | explore.py | Task builds custom prompt via `_build_exploration_prompt()` |
| `RESEARCH_EXTERNAL` | prompts.py:261-275 | research.py | Task builds custom prompt |
| `RESEARCH_APPROACH` | prompts.py:277-291 | design.py | Task builds custom prompt |

**Impact**: Two sources of truth for prompts. If prompts.py is updated, task behavior won't change.

**Recommendation**: Either consolidate to use prompts.py templates, or remove unused templates and document that task-specific prompts are authoritative.

---

**ISSUE-P2: StructuredOutput Tool Reference (Nonexistent)**

Location: `prompts.py:415` (MAGNITUDE_ANALYSIS prompt)

```
Do NOT respond with natural language. Use the StructuredOutput tool immediately.
```

The `StructuredOutput` tool does not exist in the implementation. Implementation uses regular JSON parsing.

**Recommendation**: Change to:
```
RESPONSE FORMAT:
Respond with EXACTLY this format:

MAGNITUDE: SMALL or LARGE
REASON: <brief explanation>
SUBTASK_COUNT: <2-10, only if LARGE>
```

---

**ISSUE-P3: Missing Verification Criteria Examples**

Location: `prompts.py:519-557` (EXECUTE_VERIFY_TASK)

The verification prompt references `{verification_criteria}` but provides no concrete examples of what verification should look like.

**Recommendation**: Add examples:
```
VERIFICATION EXAMPLES:
- "All function signatures updated" → grep new_name src/*.cpp | wc -l
- "No backward compat references remain" → grep "FDS_OLD_NAME" returns empty
- "Builds without warnings" → please build output shows zero warnings
```

---

### High-Priority Issues

**ISSUE-P4: DECOMPOSE_TASK Atomicity Confusion**

Location: `prompts.py:419-481`

The "SINGLE-COMMIT REQUIREMENT" section contradicts LARGE task semantics. Text says "one atomic operation" but LARGE subtasks allow multiple commits per subtask.

**Recommendation**: Clarify:
```
For SMALL subtasks: Must be completable in one atomic commit.
For LARGE subtasks: Can span multiple commits but shouldn't decompose further at decomposition time.
Each commit must leave codebase workable (buildable, tests passing).
```

---

**ISSUE-P5: CAPTURE_FOLLOWUP Missing Stop Criteria**

Location: `prompts.py:82-96`

Prompt doesn't specify when to stop asking follow-up questions and declare `READY_TO_FINALIZE`. Could loop indefinitely.

**Recommendation**: Add explicit stopping criteria:
```
Finalize when:
- WHY is clear (motivation understood)
- WHAT is concrete (specific deliverables)
- SUCCESS_CRITERIA is verifiable
- NEGATIVE_CASES documented
- ANTI_PATTERNS identified

If all satisfied, respond with READY_TO_FINALIZE
```

---

**ISSUE-P6: REPLAN_SUBTASKS Forbids Investigation**

Location: `prompts.py:615`

```
CRITICAL: You MUST output the REVISED_SUBTASKS section below. Do NOT use tools or investigate further
```

This may prevent agents from checking files needed to understand failures.

**Recommendation**: Change to:
```
You have sufficient context from:
- The failure reason
- Previous work on this epic
- The original problem and solution approach

Output revised subtasks immediately without additional investigation.
```

---

### Moderate Issues

**ISSUE-P7: PARENT_VERIFY Outcome Criteria Vague**

Location: `prompts.py:634-681`

Three outcomes (OBJECTIVES_MET, GAPS_ADDRESSABLE, GAPS_UNADDRESSABLE) lack clear decision criteria.

**Recommendation**: Add explicit criteria:
```
OBJECTIVES_MET: All original requirements satisfied
GAPS_ADDRESSABLE: Gaps exist but CAN be addressed with 1-3 additional subtasks
GAPS_UNADDRESSABLE: Fundamental blocker OR >3 subtasks needed
```

---

**ISSUE-P8: VERIFY_AGAINST_INTENT Missing Actionability Definition**

Location: `prompts.py:684-738`

Prompt asks for `FIX_SUBTASKS` but doesn't define what makes them "actionable."

**Recommendation**: Add examples of good vs bad subtasks.

---

**ISSUE-P9: Inconsistent Parameter Names**

Location: `prompts.py:774-796` (SUBTASK_CONTEXT)

Uses `{parent_why}` vs `{why_section}` in other prompts. Inconsistent naming makes templates harder to use correctly.

---

**ISSUE-P10: EXECUTE_FEASIBILITY_CHECK Never Used**

Location: `prompts.py:798-831`

Prompt exists but is not referenced in any task implementation. Appears to be incomplete/abandoned feature.

**Recommendation**: Either complete the implementation or remove the dead code.

---

## Implementation Bugs

### BUG-I1: Agent Fatal Errors Don't Record Metrics

Location: `agent/agent.py:116-128`

```python
except Exception as e:
    self._config.events.claude_completed(
        model=self._config.model,
        cost_usd=0.0,           # ← HARDCODED ZERO
        input_tokens=0,          # ← HARDCODED ZERO
        output_tokens=0,         # ← HARDCODED ZERO
        cached_tokens=0,         # ← HARDCODED ZERO
    )
    sys.exit(f"Agent fatal error: {e}...")
```

When agent encounters fatal error:
1. `record_invocation()` is NOT called
2. Event emits zeros
3. `sys.exit()` prevents state save
4. Token consumption is completely lost

**Severity**: CRITICAL

---

### BUG-I2: Resume Doesn't Restore TUI Metrics

Location: `tui/app.py:343-346`

```python
def on_state_hydrate(self, event: StateHydrate) -> None:
    tree_panel = self.query_one("#task-tree", PlanPanel)
    tree_panel.hydrate_from_state(event.tasks)  # Only task tree, not metrics!
```

On resume, TUI metrics display starts at 0 even though `state.agent_metrics` contains accumulated values.

**Severity**: MEDIUM - User sees wrong metrics count after resume.

---

### BUG-I3: Interactive Capture Metrics Could Be Lost

Location: `interactive.py:65-310`

Interactive capture creates its own `AgentMetrics()` instance that is never persisted. Metrics are extracted as primitive values and manually copied to orchestrator state. If capture session is interrupted, all metrics are lost.

**Severity**: HIGH

---

### BUG-I4: Model Name Parsing is Fragile

Location: `agent/metrics.py:47-55`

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

Substring matching could misclassify future model names containing multiple keywords (e.g., `claude-sonnet-with-opus-capabilities`).

**Severity**: LOW - Works for current model names.

---

## Summary of Findings

| Category | Count | Critical | High | Medium | Low |
|----------|-------|----------|------|--------|-----|
| Documentation Discrepancies | 1 | 0 | 0 | 1 | 0 |
| Prompt Quality Issues | 10 | 2 | 4 | 4 | 0 |
| Implementation Bugs | 4 | 1 | 1 | 1 | 1 |

---

## Recommendations

### Priority 1 (Do First)
1. Fix BUG-I1: Record partial metrics before fatal exit
2. Fix ISSUE-P2: Remove nonexistent StructuredOutput tool reference
3. Consolidate prompts: Decide between prompts.py templates vs task-specific prompts

### Priority 2 (Important)
4. Fix BUG-I2: Sync metrics during TUI hydration on resume
5. Fix BUG-I3: Persist interactive metrics immediately
6. Fix ISSUE-P4: Clarify SMALL vs LARGE atomicity in decomposition
7. Fix ISSUE-P5: Add explicit stopping criteria to CAPTURE_FOLLOWUP

### Priority 3 (Nice to Have)
8. Fix ISSUE-P7: Add explicit outcome criteria to PARENT_VERIFY
9. Remove or complete ISSUE-P10: EXECUTE_FEASIBILITY_CHECK
10. Standardize parameter names across prompts (ISSUE-P9)

---

## Conclusion

The epic tool's implementation is fundamentally sound and faithful to its documented design. The main areas for improvement are:

1. **Prompt consolidation**: Multiple sources of truth for prompts create maintenance burden
2. **Error handling**: Fatal errors should preserve partial metrics
3. **TUI state sync**: Resume functionality should restore display metrics
4. **Prompt clarity**: Several prompts lack concrete examples or clear decision criteria

The core orchestration logic, replanner, and verification loops are correctly implemented as documented.
