# Phase 1: Prompt and Normalization Fixes

- **Analysis document**: `EPIC_SESSION_ANALYSIS3.md`
- **Dependencies**: None (all 4 changes are independent)
- **Depends on this**: Phase 3 (`EPIC_PHASE3_STRUCTURED_DISCOVERY.md`) supersedes 1A; Phase 5 (`EPIC_PHASE5_CONDITIONAL_CHANGES.md`) 5A is gated on 1B results
- **Risk**: Very low to low
- **Estimated savings**: ~$25-54/session + ~105-145 min wall time

All four changes are independent of each other. They touch only prompt strings and one short Python block. No schema changes, no architectural changes, no new files. Each can be deployed and evaluated independently.

---

## 1A. Normalize "None" Discoveries to Null

**Target**: `tools/epic/tasks/implementation.py` ~line 968-971
**Problems addressed**: P6 (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: ~$13-39/session (13 false-positive replans eliminated)

### Problem Context

The implementation agent frequently writes prose like `"None"`, `"None - proceeded as planned"`, or `"No unexpected findings"` in the `discoveries` field instead of returning `null`. Python's truthiness check treats any non-empty string as truthy, so a FINDINGS.md is created and a replan is triggered even when the agent explicitly states there were no discoveries.

### Solution

Insert a normalization block after extracting `impl_result.discoveries` and before the truthiness check that creates FINDINGS.md. If the value is a string that means "no findings" (e.g. starts with "None", "No ", "N/A", or is short and contains "none"/"no findings"/"as planned"), set it to `None`.

```python
# Normalize "None"-meaning strings to actual None
if impl_result.discoveries and isinstance(impl_result.discoveries, str):
    d = impl_result.discoveries.strip().lower()
    if (
        d.startswith("none")
        or d.startswith("no ")
        or d.startswith("n/a")
        or (len(d) < 80 and any(k in d for k in ("no findings", "as planned", "as expected", "no unexpected")))
    ):
        impl_result.discoveries = None
```

~10 lines. Bridge fix — superseded by Phase 3's structured discovery schema (`EPIC_PHASE3_STRUCTURED_DISCOVERY.md`).

### Impact Estimate

Prevents 13 false-positive replans (~$13-39 saved per session) at zero runtime cost — a string match in Python, no LLM call. Does not catch novel prose patterns the agent might invent.

### Risk Analysis

**Breakage risk**: Near-zero — the normalization only fires when the string matches patterns like "None", "No findings", etc. Worst case: a genuine discovery that happens to start with "None" (e.g., "None of the expected symbols exist in the file") gets suppressed. Mitigation: log normalized values so suppressed discoveries are visible in session logs; keep the pattern narrow.

**Doesn't-work risk**: Low — catches the 13 observed false-positive patterns from this session. Does not catch novel prose. Coverage is partial but the cost of a miss is only one unnecessary replan (~$1-3).

**Iteration risk**: Very low — the pattern list may need occasional extension. Each extension is a one-line change.

---

## 1B. Add "DO NOT RUN BUILD" to Reviewer Prompts

**Target**: `tools/epic/tasks/implementation.py` — reviewer prompt templates for `file-verification`, `commit-quality`, `artifact-check` (around line 116-160 area)
**Problems addressed**: P3 (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: ~$2-5/session tokens + ~45-85 min wall time (338 unnecessary builds eliminated)

### Problem Context

The "DO NOT RUN BUILD/LINT/TEST" instruction exists in the analyze, implement, and fix prompts — and those agents mostly comply. The ~338 build commands in the session were overwhelmingly run by the **reviewer agents** (file-verification, commit-quality, artifact-check), whose prompts contain no such prohibition.

The reviewer agents ran builds because many tasks included `"Build succeeds"` as a verification criterion. The file-verification reviewer, seeing this criterion and having no instruction to the contrary, ran the build to verify it. This is rational agent behavior given its prompt — the problem is prompt coverage, not agent non-compliance.

### Solution

Append to each reviewer's prompt template:

```
DO NOT RUN BUILD, LINT, OR TEST COMMANDS.
The orchestrator runs builds automatically. Your job is to verify by reading source files only.
If a verification criterion says "Build succeeds", skip it — the orchestrator verifies this separately.
```

Apply the same instruction to the `commit-quality` and `artifact-check` reviewer prompt templates.

Additionally, in the planner prompt (`plan.py`), add an instruction to not emit "Build succeeds" as a verification criterion on IMPLEMENTATION tasks, since the orchestrator already gates on build success.

~15 lines of prompt text across 2 files. No logic changes.

### Impact Estimate

Direct savings: ~$2-5 in tokens, ~45-85 minutes wall time per session. Indirect savings: eliminates exploratory build-system probing. Also removes "Build succeeds" as a verification criterion, reducing reviewer scope and token usage.

### Risk Analysis

**Breakage risk**: Very low — the instruction is additive. The only failure mode is the reviewer ignoring the instruction and running builds anyway, which is the status quo — no regression possible.

**Doesn't-work risk**: Low-medium — expect ~70-90% reduction in reviewer-initiated builds, not 100%. Phase 5A (`EPIC_PHASE5_CONDITIONAL_CHANGES.md`) covers the remainder if needed.

**Iteration risk**: Very low — the prompt text is straightforward.

---

## 1C. Clarify Dead Code Review Criterion

**Target**: `tools/epic/tasks/implementation.py` — commit-quality reviewer prompt, the check list starting with `"1. Is all new code immediately used?"`
**Problems addressed**: P9, P1 — session termination cause (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: ~$5 + ~60 min on P1; prevents session-killing reviewer conflicts on conversion tasks

### Problem Context

The commit-quality reviewer's dead code check is:

> `1. Is all new code immediately used? (no dead code)`

The phrase "new code" is ambiguous. The reviewer interpreted it as "all code that appears as additions in the diff" — which includes constexpr replacements of pre-existing macros. This caused a 14-attempt retry loop that terminated the session.

### Solution

Replace:
```
1. Is all new code immediately used? (no dead code)
```

With:
```
1. Does the implementation introduce new functionality that has no consumers?
   (Renaming, converting, or reformulating existing symbols — e.g., macro to
   constexpr — is not new dead code, even if the original symbol was unused.
   Only flag code that creates wholly new functions, types, or variables with
   zero call sites.)
```

~4 lines changed in one string literal.

### Impact Estimate

P1 consumed 14 attempts over ~67 minutes and was the direct cause of session termination. With the clarified criterion, the task succeeds on the first or second attempt. Savings: ~$5 and ~60 minutes on P1, plus the session would not have been killed.

### Risk Analysis

**Breakage risk**: Low — the new wording is strictly more permissive for conversions while retaining the original intent for novel code. An agent could introduce a wholly new unused function and claim it is a "conversion", but the reviewer can check the diff to confirm the old symbol was removed and the new one replaces it.

**Doesn't-work risk**: Low — the P1 scenario is straightforward (macro->constexpr conversion). The new wording directly addresses it.

**Iteration risk**: Very low — expect 0-1 iterations.

---

## 1D. Strengthen Planner Prompt: Pending-After-Completed Ordering Rule

**Target**: `tools/epic/tasks/plan.py` — planner system prompt, rules section
**Problems addressed**: P7 (see `EPIC_SESSION_ANALYSIS3.md`)
**Estimated savings**: ~$5-10 (redundant task execution from misordering)

### Problem Context

The planner prompt Rule #3 says to preserve non-pending tasks during replanning, but does not constrain where new pending tasks are placed relative to them. This allowed the planner to insert new PENDING tasks before existing COMPLETED tasks in the child list.

### Solution

Add rule:

```
All new PENDING tasks must be placed after all existing COMPLETED and FAILED tasks
in the child list. Non-pending tasks are fixed anchors — new work goes after them,
never before.
```

~2 sentences added to prompt. Complements the mechanical check in Phase 2A (`EPIC_PHASE2_MECHANICAL_VALIDATION.md`).

### Impact Estimate

P7 caused ~$5-10 in redundant task execution. The prompt rule reduces planner retries caused by ordering violations. Combined with the mechanical check (Phase 2A), this eliminates the P7 class entirely.

### Risk Analysis

**Breakage risk**: Near-zero — the rule is additive. It constrains behavior that was previously unconstrained, and the constraint matches what the orchestrator already assumes.

**Doesn't-work risk**: Low — the planner may still occasionally violate the rule (prompt compliance is never 100%), but the mechanical validation check (Phase 2A) catches violations.

**Iteration risk**: Very low — one sentence, clear semantics, no ambiguity.
