# Epic Session Analysis — Problems and Solutions

**Session**: `20260128_223808_62994434`
**Total cost**: $52.46 | **Wall-clock**: 3h 50m | **149 API calls**

---

## 1. SDK Structured Output Failures

### Problem

The Claude Agent SDK failed to return parseable structured JSON 4 times across 3 tasks, all during the Analysis phase using Sonnet. The model produced prose instead of calling the `StructuredOutput` tool.

### Evidence

| Task | Failed Session Cost | Input | Output | Cached |
|------|-------------------:|------:|-------:|-------:|
| 720a81d1 (cursor migration) | $0.48 | 32,585 | 6,393 | 639,349 |
| 720a81d1 (cursor migration) | $0.79 | 131,887 | 6,577 | 660,900 |
| b0bbfce4 (test updates) | $0.79 | 39,605 | 10,183 | 1,287,430 |
| b78944e3 (set_* functions) | $0.42 | 38,011 | 9,368 | 436,009 |
| **Total wasted** | **$2.48** | | | |

Each failure triggered a full retry. Total cost of failures: **$4.79** for work that should have cost ~$2.31.

The analysis phase uses `output_format={"type": "json_schema", "schema": ...}` with the `AnalysisResult` Pydantic model (7 fields including nested `ApproachStrategy`) while also having tool access. The model reads files and reasons correctly, then fails to emit the structured JSON — it "forgets" to call the StructuredOutput tool.

### Solution: Two-Query Split

Split analysis into two sequential queries:

1. **Query 1 (unstructured, Sonnet)**: Read files, analyze task, produce free-form prose. No structured output constraint.
2. **Query 2 (structured, Haiku)**: Convert prose to `AnalysisResult` JSON. No tool access. On failure, **only Query 2 retries** — Query 1 work is preserved.

**Cost comparison**:

| Scenario | Current | Two-Query |
|----------|--------:|----------:|
| Normal analysis (no failure) | ~$0.50 | ~$0.50 + $0.001 |
| Per-failure cost | ~$1.39 avg | ~$0.02–0.05 |
| Overhead across 16 tasks | $0 | ~$0.016 (Haiku) |
| This session's failure cost | $4.79 | ~$0.10 |
| **Net savings this session** | — | **~$4.69** |

Breaks even if 1 structured output failure occurs per session.

---

## 2. First Task Over-Scoping

### Problem

Task bfb9e6bb ("Atomically migrate **db** type") was expanded by the analysis phase to migrate all three types (db, txn, cursor) simultaneously, causing catastrophic build failures and a 49-minute fix loop.

### Evidence

The task description mentions `db` four times and does not mention `txn` or `cursor`. The analysis output (L8748-8791) planned changes for all three types:

- Deleted forward declarations of `db`/`txn`/`cursor` (not just db)
- Updated `txn_handle::ptr_` and `cursor_handle::ptr_` in addition to `db_handle::ptr_`
- Moved `struct txn` and `struct cursor` to `fds::internal`
- A Python script replaced 322 instances across 28 files for all three type names

**Conflicting prompt signals caused the expansion:**

| Source | Scope |
|--------|-------|
| TASK field | Narrow: "migrate db type" |
| REQUIREMENTS field | Broad: "Move opaque types from `fds` to `fds::internal`" |
| Success criteria | Broad: `grep -E "(db\|table\|cursor\|transaction\|index\|blob)\*"` |
| VISIBLE CONTEXT | Broad: "opaque types (db, txn, cursor)" |

**Consequence**: 6,607 compiler errors on first build. The subsequent txn and cursor migration tasks ($4.70 combined) were redundant — already done by the over-scoped first task.

**Cost of this single task**: $16.21 (49 min), of which $11.57 (71%) was the fix loop.

### Solutions

1. **Scope firewall in analysis prompt**: Explicit instruction: "Only address types/functions named in the TASK field. Requirements are context-only."
2. **Scope validation gate**: After analysis output, verify planned changes align with task description. Flag expansions beyond stated scope.
3. **Staged compilation**: Build one `.cpp` file first to catch header errors before full build.

---

## 3. Fix Loop Cost Explosion

### Problem

The fix loop on task bfb9e6bb consumed $11.57 across 13 attempts (37 minutes), including a $6.54 regression on attempt 8. Escalation to Opus was one-directional — never de-escalated even when errors dropped to single digits.

### Evidence

| Attempt | Model | Cost | Error Count | Notes |
|---------|-------|-----:|------------:|-------|
| Execute | Sonnet | $1.83 | — | Initial implementation |
| Fix 1 | Sonnet | $0.50 | 6607 | |
| Fix 2 | Opus | $0.99 | 5950 | First escalation |
| Fix 3 | Opus | $0.62 | 375 | Progress |
| Fix 4 | Opus | $0.20 | 15 | |
| Fix 5 | Opus | $0.20 | 6 | Sonnet could handle this |
| Fix 6 | Opus | $0.22 | 6 | Same error, no progress |
| Fix 7 | Opus | $0.40 | 96 | |
| **Fix 8** | **Opus** | **$6.54** | **452** | **Regression: 96→452** |
| Fix 9 | Opus | $1.37 | 18 | Undoing Fix 8's damage |
| Fix 10 | Opus | $0.28 | 24 | |
| Fix 11-12 | Opus | $0.75 | 0 | |

Fix 8 details: 107K input, 29K output, 10.2M cached tokens, 864 seconds (14.4 minutes). It made a large-scale change that created new problems.

### Solutions

1. **Fix attempt budget**: Cap at 5 attempts. If 5 Opus attempts fail, the approach is wrong — trigger replan with findings. Would have saved **~$8.45** on this task.
2. **De-escalation**: When error count drops below 10, return to Sonnet. Fixes 4-6 had 6-15 errors — Sonnet handles these at 1/5 cost.
3. **Regression detection**: If error count increases after a fix, revert that fix and try a different approach. Would have prevented the $6.54 waste.
4. **Error deduplication**: Send only the first 5-10 unique errors to the model. The 6,607 errors stemmed from a few root causes repeated across 53 compilation units.

---

## 4. Research Phase Generated Misleading Content

### Problem

The Research task produced ~220 lines of generic C++ best practices, most irrelevant. Two elements actively misled downstream tasks.

### Evidence

**Misleading element 1 — Pimpl tangent**: Research emphasized standard Pimpl practice ("Do NOT place opaque types in a separate public namespace like `internal`" — L3141), directly contradicting the requirements and the codebase's architecture. The Design task had to reconcile this contradiction (L1576-1577). It propagated into all downstream prompts as "CRITICAL CONTRADICTION" and "SCOPE AMBIGUITY."

**Misleading element 2 — `std::function` suggestion**: Research recommended `std::function` for callbacks (L3170-3171), which Design correctly rejected (heap allocation, ABI changes). But the suggestion persisted in Design Review Notes as ambiguity about the assert_func approach, adding unnecessary decision overhead.

**Irrelevant content**: Pimpl patterns (not used), anonymous namespace best practices (generic), callback patterns from SQLite/Boost/LLVM (tangential), ABI compatibility theory (internal refactoring), Doxygen configuration (project doesn't use Doxygen).

### Solution

The Research task could have been omitted entirely. The Design task would have produced the same output based on Explore findings + requirements alone. Consider gating research on whether the Explore phase identified unknowns that require external knowledge.

---

## 5. Explore Gap Caused Final Verification Failure

### Problem

The Explore task did not catalog free functions in `fds.h` that accept raw pointer parameters. This gap propagated through Design into Implementation as a blind spot.

### Evidence

The Explore task identified handle class members and the `assert_func` typedef but missed functions like `table_open(internal::txn*, ...)`. The Design therefore didn't address moving these functions to the internal namespace. The final verification (442a6aa5) found `internal::txn*` parameters exposed in public function signatures at lines 630, 671, 681 of `fds.h`.

This triggered a full recovery cycle costing **$19.78 and 65 minutes** (Section 7 below).

### Solution

Add a grep-based completeness check during Design verification: `grep "internal::" fds.h | grep -v "private:"` would have caught exposed internal types before implementation began.

---

## 6. Stale Discovery Data in Later Tasks

### Problem

Discovery documents were included verbatim in all implementation task prompts, unchanged from session start. By the later tasks, they contained false information.

### Evidence

By task 5b31b0f9 (L80188, running at 01:33), the Explore findings from 22:38 were **3 hours stale**:
- Findings stated "Opaque types are NOT yet in `fds::internal`" — false by this point
- Stated "Lines 168-170: `struct db;`, `struct txn;`, `struct cursor;` in the `fds` namespace" — all three had been migrated
- Line numbers were wrong

The discovery context was **70% of the prompt text** for implementation tasks (303 of 432 lines), yet only ~8.5% of total session input (once tool reads are included). Implementation tasks ignored the stale details and read actual files — making the discovery context dead weight that buried task-specific instructions.

### Solutions

1. **Expire or trim discovery context**: After N implementation tasks, drop raw discovery findings from prompts. The analysis phase reads current files anyway.
2. **Reduce prompt ratio**: Include only the Design approach and task-relevant findings, not all accumulated discovery. The task-specific instructions (28% of prompt) are buried under discovery boilerplate (70%).

---

## 7. Over-Engineered Verification Failure Recovery

### Problem

After the final verification failure (clearly diagnosed: specific lines, known fix pattern), the recovery pipeline ran a full discovery-plan-implement cycle at **5x the necessary cost**.

### Evidence

| Approach | Tasks | Duration | Cost |
|----------|------:|----------|-----:|
| **Actual**: EXPLORE + PLAN + 6 IMPL + verify | 10 | 65 min | $19.78 |
| **Optimal**: 1 IMPL + verify | 2 | ~12-15 min | $3-5 |
| **Overhead ratio** | **5x** | **~5x** | **~4-5x** |

The verification report already identified the exact problem, exact lines, and exact fix pattern. The EXPLORE task ($1.04, 382s) was unnecessary. The PLAN task ($6.56, 395s) split a uniform operation into 6 tasks. Each of the 6 implementation tasks followed an identical pattern: move function declarations from `fds` to `fds::internal`.

**Root cause**: Rigid rules force EXPLORE after failures (Rule 15) and maximum task splitting (Rule 7), even for clearly-diagnosed, uniform problems.

### Solutions

1. **Severity-based recovery**: If verification failure is clearly diagnosed with specific lines and known patterns, skip EXPLORE and allow direct IMPLEMENTATION.
2. **Uniform-pattern consolidation**: When multiple implementation tasks follow identical patterns, allow consolidation. One "move all remaining internal-typed functions" task would have sufficed.
3. **Recovery budget awareness**: Track recovery cost as percentage of session total. Alert when recovery exceeds 20%.

---

## 8. Implementation Verification Cost vs. Value

### Problem

Implementation verification cost $9.53 across 18 sessions but never caught a code correctness issue. Every Sonnet implementation was correct on first execution. The only finding was a 0-byte `nul` file (Windows artifact).

### Evidence

| Metric | Value |
|--------|-------|
| Total verification sessions | 18 |
| First-pass VERIFIED | 14/16 (87.5%) |
| First-pass FAILED | 2/16 (12.5%) |
| Failures caused by code issues | 0 |
| Failures caused by `nul` file artifact | 2 |
| Total verification cost | $9.53 |
| Average per verification | $0.53, ~105s |

Additionally, granularity reviews always passed: 8+ reviews at ~$0.04-0.06 each = ~$0.40 total, zero issues found.

Estimated total verification spend (plan + design + implementation + granularity): **$17-20 of $52.46 total (32-38%)**.

### Solutions

1. **Python artifact check**: `git status --porcelain` before AI verification. Would have caught the `nul` file at zero cost.
2. **Skip granularity review for single-file tasks**: Tasks touching ≤2 files are inherently atomic. Saves ~$0.40/session.
3. **Tiered verification**: Use Sonnet for first-pass, escalate to Opus only if issues found. Would halve costs for passing tasks (~$4.75 saved).
4. **Reuse build/test results**: Verify phase re-runs builds/tests/lint that the execute phase already ran. Read the execute log instead.

---

## 9. Initial Plan Required 4 Attempts

### Problem

The initial Plan task (140d57de) was rejected 3 times before acceptance, costing ~$1.56 (8 AI sessions).

### Evidence

| Attempt | Rejection Reason | Category | Preventable? |
|---------|-----------------|----------|--------------|
| 1 | Tasks not independently compilable — decomposed by file instead of by type | Conceptual error | No (requires C++ knowledge) |
| 2a | RUNNING task not preserved in output | Mechanical rule violation | **Yes — Python can auto-inject** |
| 2b | "Missing types" (table/index/blob) — verifier couldn't read findings showing these don't exist | Verifier overreach | **Yes — give verifier findings access** |
| 3 | EXPLORE+PLAN group with no IMPLEMENTATION — premature delegation | Over-conservative planning | No (requires judgment) |

**Key structural issues**:

- The planner must juggle ~8 concerns simultaneously (atomicity, preservation, coverage, naming, scoping, grouping, delegation, dependencies). Each attempt fixed one issue but exposed another.
- The verifier could not read discovery documents (tool access failed at L5277-5280), so it rejected based on literal requirements text rather than codebase reality.
- RUNNING task preservation is a mechanical JSON structure rule with no judgment involved.

### Solutions

1. **Auto-inject non-PENDING tasks**: Python post-processing merges COMPLETED, FAILED, and RUNNING tasks into planner output. Planner only outputs NEW and MODIFIED tasks. Eliminates all "preservation" errors.
2. **Run Python structural checks before AI verification**: Criteria 1, 3, 4, 8, 11, 12, 13 are already enforced in Python but run *after* AI verification. Moving them *before* would let the AI verifier focus on semantic criteria only.
3. **Give verifier access to findings**: The verifier's false rejection of "missing types" occurred because it couldn't read the Explore findings confirming only db/txn/cursor exist.

**Estimated savings**: 2 attempts instead of 4 = ~$0.78 saved, ~2.5 minutes faster.

---

## 10. No Parallel Task Execution

### Problem

All 30+ tasks ran sequentially despite multiple windows where independent tasks could have run concurrently.

### Evidence

Two clear parallelization windows:

1. **After cursor migration** (00:09): assert_func change, documentation audit, file-local helpers exploration, and test header cleanup are independent. Running 4 in parallel would save ~20 minutes.
2. **After replan** (01:34): The 6 "move functions to internal" tasks are independent (each modifies different functions). Running 3 pairs in parallel would save ~20 minutes.

**Estimated parallel speedup: ~40 minutes (17% of 3h 50m total).**

---

## Summary: Ranked by Cost Impact

| # | Problem | Wasted Cost | Wasted Time | Fix Difficulty |
|---|---------|------------:|------------:|----------------|
| 1 | Over-engineered recovery (Section 7) | ~$15 | ~50 min | Medium — add diagnosis-aware recovery |
| 2 | Fix loop explosion (Section 3) | ~$8.45 | ~25 min | Easy — add budget cap and regression detection |
| 3 | First task over-scoping (Section 2) | ~$6.50 | ~35 min | Medium — scope firewall in analysis prompt |
| 4 | SDK structured output failures (Section 1) | ~$4.69 | ~10 min | Easy — two-query split |
| 5 | Verification cost/value ratio (Section 8) | ~$4.75 | ~15 min | Easy — tiered verification |
| 6 | Plan attempt overhead (Section 9) | ~$0.78 | ~2.5 min | Easy — Python pre-checks + auto-inject |
| 7 | No parallelization (Section 10) | $0 | ~40 min | Medium — concurrent task execution |
| **Total addressable** | | **~$40** | **~3h** | |
