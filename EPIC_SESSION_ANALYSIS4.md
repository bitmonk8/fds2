# Epic QA Session 2: 20260202_224709_e08f7f09

- **Session log**: `.epic/local/logs/20260202_224709_e08f7f09.md`
- **Session index**: `.epic/local/logs/20260202_224709_e08f7f09.index.md`
- **Session 1 analysis**: `EPIC_SESSION_ANALYSIS3.md`
- **Rate limit analysis**: [`EPIC_RATE_LIMIT.md`](EPIC_RATE_LIMIT.md)

## Purpose

This document is part of the epic tool's QA process. The goal is to verify fixes made after session 1 and discover new issues.

The fds2 `REQUIREMENTS.md` (modernize C++ practices) serves as a **test workload** — a hard problem likely to push epic to its limits. The code changes produced by these sessions are not intended to land in main. They exist only to exercise epic's behavior.

**Session 1** (analyzed in `EPIC_SESSION_ANALYSIS3.md`) discovered 9 problems (P1–P9) in epic. Fixes were applied (prompt fixes, mechanical validation, structured discovery, complexity circuit breaker, conditional changes).

**Session 2** (this document) ran the same workload against the improved epic to answer:
1. Which session 1 fixes are confirmed working?
2. Which session 1 fixes remain untested?
3. What new issues were discovered?

---

## Session Metrics

| Metric | Value |
|--------|-------|
| Duration | ~7.5 hours (22:47 Feb 2 → 06:26 Feb 3) |
| Tasks | 141 started, 35 completed, 105 failed |
| Claude calls | 513 (25,276,770 in / 917,015 out) |
| Cost | $191.50 |
| Commits | 140 (7 code, 133 epic state) |
| Build failures | 15 |

For reference, session 1 ran ~19 hours, cost $214.26, started 94 tasks (74 completed, 19 failed), had 107 build failures.

---

## Session 1 Fix Verification

### Confirmed Fixed

| # | Session 1 Problem | Evidence |
|---|------------------|----------|
| P1 | Planner-reviewer conflict on version constants | Version constant conversion succeeded without dead-code reviewer conflict |
| P9 | Ambiguous dead code review criterion | Version constants passed review — no false rejection |
| P3 | Reviewer agents running excessive builds | Zero reviewer-initiated builds (session 1 had 338). Reviewers used only read-only tools (Read, Grep, Glob, git diff). All 15 session 2 build failures were orchestrator-triggered automatic builds after implementation. |

### Untested

These fixes were not exercised because the session did not reach the relevant requirements.

| # | Session 1 Problem | Why Untested |
|---|------------------|-------------|
| P2 | Name collision on FDS_dbi/meta rename | Session never reached type prefix removal |
| P4 | Temp file in project root (garbled path) | No temp files created |
| P6 | False-positive findings triggering replans | Session didn't get far enough to trigger findings-based replans |
| P7 | Pending tasks ordered before completed tasks | Insufficient plan recovery events to test |

### Partially Addressed

| # | Session 1 Problem | Status |
|---|------------------|--------|
| P5 | `nul` file causing git errors | Still present — `git add failed: error: short read while indexing nul` appears at L649900 |
| P8 | No complexity circuit breaker | Scope tracker exists but misfires — see new issue N2 below |

---

## New Issues Discovered

### N1: Rate Limit Not Detected

A Claude Max subscription rate limit was hit at 04:35. Epic did not detect the condition and entered an unbounded failure loop: 83 plan task attempts over ~25 minutes until the rate limit window rolled over.

This is analyzed in detail in [`EPIC_RATE_LIMIT.md`](EPIC_RATE_LIMIT.md), including root cause (subscription auth returns rate limits as response text, not HTTP errors) and a proposed detection/wait strategy (**S1**, defined in that document).

### N2: Scope Tracker False Positives

- **Design document**: [`EPIC_PHASE4_COMPLEXITY_CIRCUIT_BREAKER.md`](EPIC_PHASE4_COMPLEXITY_CIRCUIT_BREAKER.md)
- **Implementation commit**: `303f15d` (`epic: phase 4 complexity circuit breaker for scope explosion`)
- **Implementation**: `tools/epic/tasks/implementation.py`, `_get_diff_stats()` (lines 755–785)

**All 4 early endian removal attempts failed** with "Scope exceeded planner estimates by >3x" despite modifying only 1-2 source files. The scope tracker reported 12-15 "modified lines" against planner estimates of 2-4.

**How the scope tracker works**: The planner sets three line-based estimates per implementation task (`max_lines_modified`, `max_lines_added`, `max_lines_deleted`). The scope check runs at a single call site (`implementation.py:343-346`) in the task's attempt loop:

```
for each attempt (1..MAX_FIX_ATTEMPTS):
    1. _implement() or apply fix       ← agent runs to completion
    2. _get_diff_stats()                ← git diff HEAD --numstat
    3. _check_scope_exceeded()          ← compare to 3x planner estimates
    4. if exceeded → rollback, fail     ← task terminates, no verification
    5. verification: build → review → lint → test
    6. if verification fails → prepare fix, loop back to 1
```

The check is **not** interleaved during agent execution — no timer, no callback. It runs synchronously after `_implement()` returns (or after a fix is applied), before any verification. It runs on every iteration: after initial implementation and after each fix attempt. If scope is exceeded at step 3, the task rolls back and terminates immediately without ever reaching build/review/lint/test.

`_get_diff_stats()` runs `git diff HEAD --numstat`, sums lines across all files (`modified = min(added, deleted)` per file), and trips the circuit breaker if any metric exceeds 3x the estimate.

**Root cause**: `_get_diff_stats()` applies **no file filtering**. `.epic/state.json` (18,990 lines, ~1 MB) is not gitignored and changes on every task status update. Epic updates state.json when the task starts, when `_implement()` is dispatched, and during the agent's work — so by the time the scope check runs `git diff HEAD --numstat`, state.json has accumulated several writes worth of churn since the last commit. When the agent makes a 2-line source edit, the diff also includes 10-13 lines of state.json churn, inflating the "modified" count past the 3x threshold.

Evidence from the 4 endian removal attempts:

| Attempt | Estimated modified | Reported modified | Actual source change | state.json contribution |
|---------|-------------------|-------------------|---------------------|------------------------|
| 1 (L152824) | 2 | 13 | ~2 lines | ~11 lines |
| 2 (L162720) | 2 | 12 | ~2 lines | ~10 lines |
| 3 (L202365) | 2 | 15 | ~2 lines | ~13 lines |
| 4 (L232215) | 4 | 14 | ~4 lines | ~10 lines |

The state.json contribution varies between attempts because epic updates task status (and thus state.json) between each attempt.

**Session's own diagnosis was incorrect**: Investigation task `68f15ea6` concluded "the scope tracker counts file reads/analysis operations as modifications." This is wrong — the implementation uses `git diff HEAD --numstat`, which can only see working tree changes, not file reads. The investigation correctly identified that git commits only touched intended source files, but misattributed the inflation to read-counting rather than state.json churn in the diff.

**Reproduction case**: The node.h endian conditional removal (a 4-line delete) required 13 tasks:
- 4 failed implementation attempts (scope exceeded)
- 4 plan tasks (scope exceeded recovery)
- 2 research tasks (investigating the cause)
- 2 more plan tasks (using research findings)
- 1 successful implementation

#### S2: Pathspec filter on `_get_diff_stats()` *(one-line fix)*

Add a pathspec exclusion to the `git diff` call in `_get_diff_stats()`: `git diff HEAD --numstat -- ':!.epic/'`. The epic state must remain source-controlled, so gitignoring is not an option.

**What changes**: One line in `implementation.py:_get_diff_stats()` (~line 770) — append `-- ':!.epic/'` to the `git diff HEAD --numstat` command.

- **Complexity**: Minimal — single argument added to an existing subprocess call
- **Risk**: Low — pathspec exclusion is a well-understood git feature; no control flow changes; only affects scope tracking, not the actual diff used for commits or rollbacks
- **Likelihood of success**: High — the root cause is definitively identified (state.json churn in unfiltered diff), and the fix directly addresses it

### N3: Structured Extraction is Fundamentally Fragile — Replace with Custom Tools

The current two-query extraction design (`output_format` + `StructuredOutput` tool via Haiku) is unreliable. The two-query workaround — where Sonnet generates labeled prose and Haiku extracts structured data — was itself a mitigation for `output_format` fragility, and this session demonstrates it doesn't work. 3 permanent task failures and 8 task-level retries on DKBUF_MAXKEYSIZE were caused by extraction failures alone.

**Evidence from this session**:

| Line | Time | Task | Schema | Outcome |
|------|------|------|--------|---------|
| L338034 | 02:13:39 | Verify big endian removal | `VerifyOutput` | Permanent failure |
| L552710 | 04:01:51 | DKBUF_MAXKEYSIZE conversion | `AnalysisResult` | Permanent failure |
| L553570 | 04:03:09 | DKBUF_MAXKEYSIZE retry | `AnalysisResult` | Permanent failure |

In all cases, Haiku skipped calling the `StructuredOutput` tool entirely and generated prose instead ("Let me correct that", "I need to fix the format"). Blind retries with fresh clients and identical prompts reproduced the same failure every time.

**Known upstream issue**: [claude-agent-sdk-python#374](https://github.com/anthropics/claude-agent-sdk-python/issues/374) — "Structured outputs seems to be flaky." Multiple users report the same patterns: model skips calling `StructuredOutput` and returns free-form text, calls it with a stringified JSON blob, or wraps output in extraneous keys. Failures worsen with complex schemas and longer conversations. No upstream fix has been published.

#### S3: Replace `output_format` / `StructuredOutput` with custom tools *(architectural change)*

For each schema type (e.g. `AnalysisResult`, `VerifyOutput`), define a custom tool whose input parameters match the schema. The primary model (Sonnet/Opus) calls this tool directly as part of its response — no separate Haiku extraction step. The prompt instructs: "Analyze the data and YOU MUST call the `submit_<type>` tool with your findings."

This eliminates:
- The two-query design entirely (no Haiku extraction client, no prose-to-structured conversion)
- The `output_format` mechanism and its `StructuredOutput` tool
- The blind retry loop (`agent.py:349-403`)

Claude's native tool calling enforces exact parameter matching against the tool's input schema. This is reportedly more reliable than `output_format` for structured data and is the community consensus for production use (per issue #374 discussion).

- **Complexity**: Medium — requires defining custom tool schemas for each structured output type, updating all call sites that currently use `output_format`, and removing the two-query extraction path. Touches `agent.py` (extraction retry loop), task modules that produce structured output (plan, implementation, review, verification), and the Haiku extraction client setup
- **Risk**: Medium — replaces a known-fragile mechanism with a reportedly more reliable one, but tool-calling reliability is not guaranteed either. Rollback path is straightforward (revert to `output_format`). The main risk is incomplete migration leaving some code paths on the old mechanism
- **Likelihood of success**: Medium-high — tool calling is the recommended approach per upstream issue discussion, and eliminates the Haiku intermediary that causes most failures. However, complex schemas may still trigger edge cases in tool parameter validation

### N4: Planner Ignores Findings and Repeats Failed Approaches

**Context**: The MAX_PAGESIZE macro-to-constexpr conversion (see shared context below) was attempted 4 times. The first two tasks failed due to N2/N3 infrastructure bugs. The remaining two demonstrate N4.

**Shared context for N4 and N5**: The MAX_PAGESIZE macro references `fds::internal::PAGEBASE`:
```cpp
#define MAX_PAGESIZE (fds::internal::PAGEBASE ? 0x10000 : 0x8000)
```
Converting this to `constexpr` fails because `internal.h` cannot include `page.h` (where `PAGEBASE` is defined) — `page.h` already includes `internal.h`, creating a circular dependency. The macro works because macros expand at point-of-use (after all headers are included). A constexpr variable must be evaluated at its declaration point, where `PAGEBASE` is not yet visible.

**What happened**: Task `89d8f346` spent ~20 internal fix attempts on this conversion (see N5). Its agent eventually diagnosed the circular dependency and recorded this in FINDINGS. The orchestrator created PLAN task `753f7403`, which created Task `1ca2c4b2` — another implementation task with the same in-place replacement approach. The planner's description: *"Previous failures were transient infrastructure errors (structured extraction failures and scope tracker miscounts), not code problems."* The planner attributed all failures to infrastructure despite the FINDINGS containing the circular dependency diagnosis. Task 4 never executed (session ended).

#### Root Cause

The replan flow when a build fails:

1. `orchestrator.py:_replan_on_failure` (line 806) writes error details into a FINDINGS document (lines 857–905)
2. Creates a PLAN sibling task via `_create_plan_sibling` (line 907)
3. `plan.py:_build_context` (line 1017) assembles planner context: task tree, visible documents (including FINDINGS), trigger info, requirements
4. `plan.py:_build_planner_prompt` (line 1112) formats the prompt and invokes Opus

Three gaps combine to produce the repeated approach:

**Gap 1: Trigger context is minimal.** The trigger info passed to the planner (`plan.py:1035–1043`) contains only `task_id`, `task_type`, `task_description`, `task_status`, and `verification_criteria`. It does **not** include the error message or retry count. The planner must locate error details by finding the right FINDINGS document among all visible documents — there is no direct "this task failed because X" in the trigger section.

**Gap 2: No error analysis instructions in planner prompt.** The `PLAN_PLANNER` prompt (`plan.py:148–422`) has a "Recovery Planning Pattern" section (lines 239–248) that says "Analyze findings: What do they tell us? Is the path forward clear?" but gives no guidance on:
- Comparing the current error to errors from previous attempts
- Detecting that the same error is recurring
- Classifying error types (compilation vs link vs test vs transient)
- When to conclude an approach is fundamentally invalid vs a fixable mistake

**Gap 3: No cross-attempt history.** The retry context (`plan.py:1142–1155`) only tracks rejected **plans** (plan verification feedback), not failed **implementations**. The planner has no structured way to see "approaches X, Y, Z were all tried and all produced the same `C2065: 'PAGEBASE': undeclared identifier` error." It must reconstruct this from scattered FINDINGS documents, which it doesn't do because Gap 2 doesn't instruct it to.

The result: each replan cycle, the planner sees error details buried in documents, has no instruction to analyze error patterns, and no structured history of what was already tried. It treats each failure as a fresh problem and produces the same approach.

#### Proposed Fixes

**S4: Single central FINDINGS document** *(structural change)*

Replace per-task FINDINGS documents with one project-level `.epic/FINDINGS.md`. All task types (not just failed implementations) can contribute findings. The planner sees all findings naturally without hunting through `findings_{task_id}` entries scattered across the task tree.

**What changes:**

1. **New document path**: `.epic/FINDINGS.md` at the epic root, not per-task directories. A single `read_document` / `write_document` target.

2. **All tasks can contribute**: Any task type (implementation, plan, research, review, verification) that discovers something writes to the central document. Current write sites (orchestrator scope-exceeded at `orchestrator.py:491`, orchestrator failure at `orchestrator.py:872`, implementation discoveries at `implementation.py:1147`) are expanded to include all task types.

3. **Document lifecycle — not append-only**: An append-only design causes unbounded growth and stale/incorrect findings accumulating over time. Tasks need three operations on FINDINGS.md:

   - **Add**: Record new discoveries (timestamped, task-attributed).
   - **Update**: Correct or supersede earlier findings when new information contradicts them. Example: task 1 records "circular dependency between A.h and B.h is blocking"; task 5 resolves it — the finding should be marked resolved, not left as an open blocker.
   - **Prune**: Remove findings that are no longer relevant to remaining tasks. As the project evolves and requirements are completed, findings related to completed work become noise. Some periodic step (likely during planning or at task completion) must evaluate remaining findings against the remaining task tree and remove irrelevant entries.

   This makes each task responsible not just for contributing new findings but for maintaining the document's accuracy. The document should reflect current project reality, not be a historical log.

4. **Remove Phase 5B integration machinery**: `_try_integrate_into_parent()` and `_integrate_findings()` in `base.py:215–293` become unnecessary — there is no parent document to integrate into, just one document everyone writes to directly. This also eliminates the Haiku extraction call that integration currently requires (which is itself subject to N3's `StructuredOutput` fragility).

5. **Simplify document visibility**: `get_global_documents()` and `get_visible_documents()` no longer need to iterate all tasks collecting per-task findings. The planner reads one file. Other task types that need findings context also read the same file.

6. **Planner context shrinks**: `plan.py:_build_context` passes one `findings` entry in the `documents` dict instead of N `findings_{task_id}` entries. The planner receives one coherent chronological document instead of scattered fragments.

**How this fixes N4's gaps:**

- **Gap 1 (trigger context is minimal)**: The planner no longer needs the trigger to point at the right findings — all findings are in one place, already visible.
- **Gap 3 (no cross-attempt history)**: The document accumulates chronologically. Three failed attempts at MAX_PAGESIZE appear as three consecutive sections with the same `C2065` error. The pattern is self-evident without instructions.
- **Gap 2 (no error analysis instructions)**: Largely addressed by data format. If a small prompt nudge is still wanted, it's 2–3 lines ("review FINDINGS.md for recurring errors before proposing the same approach"), not a 20-line protocol competing for attention in an already 274-line planner prompt.

**Complexity and risk (revised assessment):**

- **Complexity**: Higher than initially estimated. The append-only version (~80 lines) is straightforward but insufficient. The full lifecycle version requires:
  - Write/update/prune operations on a shared document (~80 lines for the basic read/write plumbing)
  - Judgment logic for tasks to decide what to update or prune — this is the hard part. Tasks need context about the remaining task tree and must distinguish "stale" from "still applicable." This is either prompt-driven (unreliable, hard to tune) or requires structured finding entries with metadata (requirement linkage, status flags) that tasks can evaluate mechanically.
  - A prune trigger — when does pruning happen? Every task completion? Only during planning? A separate maintenance step? Each choice has tradeoffs.
  - Phase 5B removal (net reduction, but requires verifying no other code depends on the integration path)

- **Risk**: Medium. The centralization itself is low-risk (sequential execution, no concurrency). The lifecycle management is the risk surface: an overly aggressive prune step could delete findings that are still relevant; an LLM-driven update step could corrupt or misinterpret earlier findings; a too-conservative approach collapses back to append-only growth. Getting the update/prune judgment right is a design problem that may require iteration.

- **Likelihood of success**: The centralization (making findings visible) is high confidence. The lifecycle management (keeping findings accurate and lean) is uncertain — it depends on whether tasks can reliably judge relevance, which is itself an LLM reliability question.

**Suggested approach**: Implement centralization first (all tasks write to one document, Phase 5B removal). Observe growth patterns in a QA session. Then design the update/prune mechanism based on real data about how fast findings accumulate and how quickly they become stale. Trying to design the full lifecycle up front risks over-engineering for a growth pattern that may not materialize, or under-engineering for one that does.

**S5: Enrich trigger context with failure description** *(minimal code change, implement before S4)*

When a task fails and triggers a replan, pass a failure description into the planner's trigger context. The description is derived from the S6 changelog (if available) or falls back to the task's raw error output.

In `plan.py:_build_context` (lines 1034–1043), collect failure descriptions from failed siblings:

```python
if trigger_task.parent_id:
    parent = self.state.tasks[trigger_task.parent_id]
    failure_descriptions = []
    for cid in parent.children:
        sibling = self.state.tasks[cid]
        if (sibling.status == TaskStatus.FAILED
                and sibling.type == trigger_task.type):
            desc = sibling.changelog_summary or sibling.error_summary or "unknown"
            failure_descriptions.append(
                f"- Task {cid[:8]}: {desc}"
            )
    if failure_descriptions:
        trigger_info["prior_failures"] = "\n".join(failure_descriptions)
```

And in `_build_planner_prompt`, format it into the trigger string:

```python
if trigger.get("prior_failures"):
    trigger_str += (
        f"\n- Prior failed attempts at this requirement:\n"
        f"{trigger['prior_failures']}\n"
        f"- Do NOT repeat an approach that already failed. "
        f"If all prior attempts hit the same error, the approach is likely invalid."
    )
```

The `changelog_summary` field comes from S6's Haiku-summarized changelog — specifically the `recurring_error` field and the last attempt's root cause diagnosis. If S6 is not yet implemented or the changelog call failed, `error_summary` (the existing build error output) serves as fallback.

- **Complexity**: ~15 lines across two functions in `plan.py`, plus a `changelog_summary` property on the task state
- **Risk**: Low — adds read-only data to an existing context dict; no control flow changes
- **Likelihood of success**: High — gives the planner an explicit failure description that makes repeated-approach detection trivial, without requiring the planner to hunt through FINDINGS documents

### N5: Memoryless Internal Fix Loop

**Context**: Same MAX_PAGESIZE conversion as N4. Task `89d8f346` was given the in-place constexpr replacement approach.

**What happened**: The agent made the replacement, got `C2065: 'PAGEBASE': undeclared identifier`, and entered the internal fix loop (`implementation.py:320`, `MAX_FIX_ATTEMPTS=20`). Across ~20 attempts, the agent repeatedly tried variations to resolve the undeclared identifier — different include orderings, forward declarations, relocation attempts — all hitting the same fundamental circular dependency. It eventually converged on the correct fix (move `MAX_PAGESIZE` to `page.h`), but this changed 4 lines instead of 1, triggering the scope tracker (N2). ~18 fix attempts were wasted re-discovering what could have been identified on attempt 1 with knowledge of prior attempts.

#### Root Cause

Each fix attempt is a **fresh agent call with no conversation history** (`implementation.py:_fix()` calls `query()` which creates a one-shot session). The fix agent receives only:
1. The original plan (`solution_document`)
2. Current build errors (deduplicated to 3 per pattern, truncated to 130 lines)
3. A text summary of what was previously implemented (`implementation_summary`)
4. A regression warning if the prior fix increased error count

The fix agent does **not** see:
- What previous fix attempts changed (no diffs)
- Why previous fixes didn't work (no history of prior errors)
- How many attempts have been made (attempt number is used for model selection but not shown in prompt)

The only cycle detection is a `_seen_states` hash set (`implementation.py:335`) that hashes `git diff HEAD` output. This catches exact code state duplicates but not "same approach, slightly different code." In the MAX_PAGESIZE case, each fix attempt likely produced slightly different code (different line arrangements, different include orderings) while all hitting the same fundamental `PAGEBASE undeclared` error — different enough to evade cycle detection, similar enough to be the same mistake.

`MAX_FIX_ATTEMPTS` is 20 (`implementation.py:248`). This is the only upper bound.

#### Proposed Fixes

**S6: Haiku-summarized changelog** *(prompt enrichment via implementation.py)*

Use a Haiku `simple_query` call after each fix attempt to produce a condensed changelog entry. The changelog accumulates across attempts and is fed into subsequent fix prompts.

Each entry contains: attempt number, what changed (1-2 sentences), error signature, whether the agent identified the root cause, and an approach category label. A top-level `recurring_error` field flags when the same error keeps appearing.

**Schema**: `ChangelogEntry` (Pydantic model) containing a list of `FixAttemptSummary` objects. Uses `simple_query()` (single-query Haiku with `output_format`), not the two-query extraction path.

**Experimental validation** (2026-02-03):

Tested via `epic --selftest` using real fix-loop data from this session (task `89d8f346`, 3 fix attempts for MAX_PAGESIZE conversion). Results:

| Check | Result |
|-------|--------|
| Structured output produced | Yes — all fields populated, schema validated |
| Attempt count correct | Yes — 3 attempts returned |
| Per-attempt summaries accurate | Yes — correctly described namespace qualifier removal, revert to macro, re-application |
| Root cause identification | Correct — attempt 2 flagged `root_cause_identified=True` (header dependency), others False |
| Approach categories useful | Yes — "remove namespace qualifier", "revert to macro", "commit/persistence failure" |
| Recurring error detected | Yes — "PAGEBASE undeclared identifier / header dependency ordering issue" |
| Latency | 12s (single Haiku call) |
| Cost | ~$0.03 per call |

**Self-test location**: `tools/epic/self_test.py`, `ChangelogEntry` / `FixAttemptSummary` schemas and `_FIX_LOOP_TEST_DATA` (lines 38–176). Test runs as part of `epic --selftest`.

**Tradeoffs**:
- Adds one Haiku call per fix attempt (~$0.03, ~12s). Over 20 attempts: ~$0.60 and ~4 min added latency. Marginal compared to the Sonnet/Opus fix calls themselves (~$0.10-0.25 each)
- Haiku summarization can lose nuance or hallucinate details. Mitigation: include both the changelog AND the raw current error in the fix prompt
- Depends on `simple_query` / `output_format` reliability. The test passed, but `output_format` has a ~10% failure rate per N3. Mitigation: fall back to raw error string extraction if the Haiku call fails

**Recommendation**: Implement S6. The changelog gives the fix agent the context needed to recognize repeated failures and change approach or report the root cause.

### N6: `nul` File Not Cleaned Up

**Status**: Fixed in `43d3ae6`.

Epic sessions create a `nul` file in the project root. On Windows, `nul` is a reserved device name, which causes `git add` errors (`error: short read while indexing nul`). Session 1 documented 9+ such errors; session 2 shows the same at L649900.

Two prior fix attempts (`b86fd3f`, `6e6c24f`) failed silently. Both used `os.remove()` with UNC `\\?\` prefix after `Path.resolve()`, but `Path.resolve()` on a path ending in `nul` resolves to the NUL device rather than a filesystem path. Both wrapped cleanup in `contextlib.suppress(BaseException)`, hiding the failure.

**Fix** (commit `43d3ae6`, `fix(epic): extract artifact cleanup from git_utils, log suppressed errors`):

1. **Extracted `tools/epic/cleanup.py`** — Moved artifact cleanup out of `git_utils.py` into its own module. Replaced `git status --porcelain` parsing with `os.walk()` to find reserved files directly on the filesystem. Deletion uses `os.remove()` with UNC `\\?\` prefix constructed without `Path.resolve()` (experimentally confirmed to work for `nul` on Windows; regular `os.remove()` and `Path.unlink()` fail with "Access denied").

2. **Replaced `contextlib.suppress(BaseException)`** in `agent.py` — All three silent exception suppressions (two cleanup calls, one extraction client disconnect) now use try/except that logs the full exception type, message, and traceback via `config.events.log_message("ERROR", ...)`.

3. **Added startup cleanup** in `epic.py` — Calls `cleanup_artifacts_sync()` after logging setup but before any agent work, removing stale artifacts from previous sessions.

**Phase 2 document**: [`EPIC_PHASE2_MECHANICAL_VALIDATION.md`](EPIC_PHASE2_MECHANICAL_VALIDATION.md) (section 2B)

---

## Issue Summary

| # | Issue | Root Cause Identified? | Fix Proposed? | Details |
|---|-------|----------------------|---------------|---------|
| N1 | Rate limit not detected | Yes | Yes (S1 in external doc) | [`EPIC_RATE_LIMIT.md`](EPIC_RATE_LIMIT.md) |
| N2 | Scope tracker false positives | Yes (state.json churn included in unfiltered `git diff`) | Yes (S2: pathspec filter) | See N2 above |
| N3 | Structured extraction fragility | Yes (`output_format` / `StructuredOutput` unreliable) | Yes (S3: replace with custom tools) | See N3 above |
| N4 | Planner ignores findings and repeats failed approaches | Yes (minimal trigger context, no error analysis instructions, no cross-attempt history) | Yes (S5: failure description in trigger, then S4: single central FINDINGS doc) | See N4 above |
| N5 | Memoryless internal fix loop | Yes (each fix attempt is a fresh agent call with no history) | Yes (S6: Haiku-summarized changelog) | See N5 above |
| N6 | `nul` file not cleaned up | Yes | Fixed — `43d3ae6` on main | See N6 above |

---

## Test Coverage Gaps

The session only exercised requirements 1–2 (endian removal, macro conversion). Requirements 3–5 (type prefix removal, namespace organization, namespace cleanup) were never reached. The session 1 problems related to those requirements (P2 name collision, P6 false-positive replans) remain unverified.

A future QA session starting from requirement 3 would cover these gaps without re-doing requirements 1–2.
