# Epic Improvements

Improvements to the epic orchestrator based on findings in [`EPIC_SESSION_ANALYSIS.md`](EPIC_SESSION_ANALYSIS.md) (session `20260128_223808_62994434`).

Grouped by functional area. Implementation order reflects dependencies: infrastructure first, then planning, then downstream consumers.

---

## Group A: Agent Infrastructure — Structured Output (Session Analysis #1)

**Core concern**: Reliable structured JSON extraction from agents that use both tools and structured output.

**Problem**: The Claude Agent SDK failed to return structured JSON 4 times during analysis. The model produced prose instead of calling the StructuredOutput tool. Each failure triggered a full retry costing ~$1.39 avg. The failure occurs when an agent has both tool access and structured output — the model uses tools correctly but then "forgets" to emit the structured JSON.

**Approach**: Implement the two-query split at the agent infrastructure level so all structured queries benefit, not just analysis. Each agent carries two `ClaudeSDKClient` instances: one for the primary query using the agent's configured model, and one for structured extraction always using Haiku. Modify the existing `query()` flow to use both:

1. **Query 1 (primary client, configured model)**: Run the prompt as-is on the agent's configured model with tools. Collect the prose response (`result_text`). No structured output constraint.
2. **Query 2 (extraction client, Haiku)**: Use the dedicated Haiku client with `output_format` set and `tools=[]`. Prompt it to convert the prose from Query 1 into the required schema. On failure, only Query 2 retries — Query 1's work is preserved.

**When the split applies**: Always, for every agent that uses `output_format`. Even tool-free agents (plan verifier, granularity check) benefit: if the structured output step fails, only the cheap Haiku extraction retries — the expensive primary query is preserved. This avoids paying the full cost of rerunning complex verification or analysis work due to a mechanical structured output failure.

**Files**: `agent/factory.py` (construct agents with two clients), `agent/agent.py` (modify `query()` to use primary client for prose, extraction client for structured output)

---

## Group B: Planning Robustness (Session Analysis #9)

**Core concern**: Make the planning pipeline robust against mechanical failures and give the verifier complete information.

Three changes to `plan.py` and its verification prompt:

### B.1 Auto-Inject Non-PENDING Tasks

**Problem**: The planner must manually preserve COMPLETED, FAILED, and RUNNING tasks in its output. Forgetting causes mechanical rejection, wasting an attempt.

**Approach**: The planner continues to output the full task tree (including non-PENDING tasks) so it can specify exact ordering and placement of new/modified tasks relative to existing ones. Python post-processing in `plan.py:_apply_plan()` then validates and fixes the output: if any non-PENDING task is missing or has altered fields, Python re-injects it from the current state. The prompt rules still instruct the planner to preserve these tasks, but mechanical errors are caught and corrected automatically rather than causing a rejection cycle.

### B.2 Run Structural Checks Before AI Verification

**Problem**: Python-enforceable structural criteria (task IDs, naming, final-verification preservation) run after AI verification. The AI verifier wastes time checking things Python already validates.

**Approach**: In `plan.py:verify()`, run `_validate_plan()` before the Opus verification call. If structural validation fails, return the error directly without invoking the AI verifier. The AI verifier's prompt should be updated to remove structural criteria it no longer needs to check, focusing on semantic correctness only.

### B.3 Give Verifier Access to Discovery Findings

**Problem**: The plan verifier rejected a valid plan because it couldn't read Explore findings. It flagged "missing types" that the findings confirmed don't exist.

**Approach**: Include discovery findings directly in the verification prompt. The planner's `_build_context()` already collects visible documents, and `verify()` already receives this context dict — but `_build_verification_prompt()` currently drops the `documents` key, only formatting `requirements`, `task_tree`, and `plan`. Fix: format `context["documents"]` into the verification prompt the same way `_build_planner_prompt()` does. No tool access needed.

**Files**: `tasks/plan.py`, `prompts.py` (`PLAN_VERIFICATION` template)

---

## Group C: Scope Control (Session Analysis #2, #6)

**Core concern**: Prevent scope creep in implementation analysis by providing full task identity, structural context, and filtered documents. Also addresses stale discovery context (Session Analysis #6, item 4.1) — the filtering pre-step naturally drops stale information.

**Problem**: The analysis phase expanded task bfb9e6bb from "migrate db type" to all three types, because REQUIREMENTS and success criteria mentioned broader scope than the TASK field. Contributing factors: (1) the analysis only received `task.description` — not `task.name` or `task.verification_criteria`, giving incomplete task identity; (2) all accumulated discovery/design documents were injected verbatim with no relevance filtering; (3) the agent had no structural context about where the task sits relative to siblings, so it couldn't see what was outside its responsibility.

**Approach — three changes**:

1. **Full task identity in prompt**: Inject `task.name`, `task.description`, and `task.verification_criteria` into the analysis prompt. Today only `description` is included. The name provides a concise scope signal (e.g. "migrate-db-type"), and verification criteria define exactly what success looks like — both help bound scope.

2. **Structural map ("you are here")**: Include the parent chain from the current task to the root, with sibling tasks at each level. For each task in the map, show `name`, `type`, and `status`. Mark the current task clearly. This lets the agent see what was already done (COMPLETED siblings), what will be done later (PENDING siblings), and therefore what is outside its responsibility. Keep this compact — names/types/statuses only, no full descriptions.

3. **Context filtering pre-step**: Before the main analysis, run a lightweight Haiku query that receives the task identity (name, description, verification criteria) plus the visible documents, and outputs only the excerpts relevant to this specific task. The filtered context replaces the raw visible documents in the analysis prompt. This addresses both scope creep (irrelevant context that invites expansion) and stale discovery data — the filter naturally drops information that doesn't relate to the current task.

**Files**: `tasks/implementation.py` (`_analyze()`, new `_filter_context()` method), `state.py` (helper to build structural map)

---

## Group D: Implementation Fix Loop (Session Analysis #3, #8)

**Core concern**: Control fix loop cost through budgets, regression detection, smart model selection, error deduplication, and artifact cleanup.

Two items unified into one fix-loop overhaul:

### D.1 Fix Loop Budget, Regression Detection, and Model Selection

**Problem**: The fix loop has no attempt budget, no regression detection, and one-directional model escalation. A single task consumed $11.57 across 13 fix attempts, including a $6.54 regression on attempt 8. Opus was used for fixes with as few as 6 errors, and never de-escalated.

**Approach — four changes, implemented as one unit**:

1. **Two-tier attempt budget**: Cap total fix attempts at 20. Cap Opus attempts at 5. If the Opus budget is exhausted, mark the task FAILED with findings describing what was tried. The orchestrator's existing replan-on-failure mechanism handles the rest. The total budget of 20 allows for multiple Sonnet iterations on simpler rinse-repeat fixes without prematurely failing.

2. **Dynamic model selection**: Choose model per fix attempt based on error count. Escalate to Opus when errors are numerous or complex. De-escalate to Sonnet when error count drops below a threshold (e.g. 10 unique errors). Current code escalates to Opus after attempt 1 and never de-escalates — this makes model selection bidirectional.

3. **Regression detection**: After each fix, compare the new error count to the previous. If errors increase, revert the fix and record the regression in the fix context. The next fix attempt sees what went wrong. Since fixes are not committed individually, use `git stash push` before each fix attempt to snapshot the current state. On regression, `git stash pop` restores the pre-fix state (preserving progress from earlier successful fixes). On success, drop the stash.

4. **Error deduplication**: Before passing build errors to the fix prompt, deduplicate by error message pattern. Group errors by the error text (stripping file paths and line numbers), keep the first 3 occurrences of each unique error, and append a count of remaining occurrences. Cap total error lines at ~50. (Addresses the 6,607 errors from a few root causes repeated across 53 compilation units.)

**Implementation detail**: Track error count across attempts in `_handle_verification_failure()`. Parse compiler error count from build output (already captured). Store as `self._last_error_count` and `self._opus_attempts`. Revert on regression via `git stash push`/`git stash pop`. Deduplication as a helper function in `git_utils.py` or new `error_utils.py`.

### D.2 Artifact Cleanup After Implementation

**Problem**: The only verification "failures" were caused by a 0-byte `nul` file (Windows artifact), not code issues.

**Approach**: Run artifact cleanup in Python immediately after the implement phase completes (before verification begins). Check `git status --porcelain` for files matching `WINDOWS_RESERVED_NAMES` from `validation.py` and remove them. On Windows, these files require special handling — `del nul` fails; use `os.remove` with the `\\?\` extended path prefix or similar workaround. Add a `cleanup_artifacts()` function in `git_utils.py` that reuses the existing `WINDOWS_RESERVED_NAMES` set from `validation.py`.

**Files**: `tasks/implementation.py`, `git_utils.py` (or new `error_utils.py`)

---

## Group E: Verification Overhaul (Session Analysis #8)

**Core concern**: Replace monolithic verification with selective, triage-based review to cut cost without sacrificing correctness.

**Problem**: Implementation verification cost $9.53 across 18 sessions but never caught a code correctness issue. Every implementation was correct on first execution. Verification accounts for 32-38% of session cost. A single monolithic Opus review runs every check on every task regardless of relevance.

**Approach**: Split verification into a triage step and individual reviewers:

1. **Triage (Sonnet)**: Receives the task description, implementation summary, and a registry of available reviewers — each with a name and short description of when it's relevant. Outputs a list of reviewers to run. Cheap and fast.

2. **Reviewers (Opus, run individually)**: Each selected reviewer runs as a separate Opus query with a focused prompt and tool access (Read, Grep). Only the reviewers selected by triage actually run.

**Reviewer registry** (derived from the current monolithic prompt sections):

| Reviewer | When relevant |
|----------|--------------|
| `file-verification` | Always — verifies criteria against actual source files |
| `commit-quality` | Tasks that add new code — checks for dead code, vertical slice |
| `artifact-check` | Tasks that create/modify files — checks for scripts, temp files, debug code |

Additional reviewers can be added as the system evolves (e.g. API surface review, namespace review). The registry is data, not code — adding a reviewer means adding a name, relevance description, and prompt template.

**Files**: `tasks/implementation.py` (`_verify_task()` → triage + reviewer loop, reviewer registry)

---

## Group F: Discovery Pipeline (Session Analysis #4, #5, #6)

**Core concern**: Improve completeness, accuracy, and focus of discovery information flowing into design and implementation.

Three changes spanning explore, research, design, and document management:

### F.1 Document Accuracy as Task Responsibility

**Problem**: Discovery documents become stale because no task takes responsibility for updating them after the codebase changes. The current "integration" mechanism (`integrate_all_new_findings` in `documents.py`) is purely mechanical — it appends `NEW_FINDINGS.md` to `FINDINGS.md` during PLAN tasks. It never reconciles content with the actual state of the codebase. The PLAN task's role is file merging, not content accuracy.

**Approach**: Every task type that observes or changes reality is responsible for updating findings documents to reflect reality as it is after that task completes:

- **Implementation tasks** change reality (move functions, rename types, modify files). After passing review and before commit, the implementation task must update ancestor findings documents to reflect what changed — e.g., correcting "struct db is in namespace fds" to "struct db is in namespace fds::internal", updating line numbers, removing references to things that no longer exist.

- **Verification tasks** verify that reality matches expectations. If verification discovers discrepancies between documents and reality (even if the code is correct), it must update documents to accurately describe the current state.

- **Discovery tasks** (Explore, Research) already write findings. No change needed — they describe reality at the time they run.

The PLAN task's integration role changes: instead of being responsible for content accuracy, it becomes responsible for organizing and structuring documents according to task context (deciding which findings belong where in the document hierarchy, merging duplicates, etc.).

**Implementation detail**: Add a post-verification, pre-commit step to implementation tasks that receives the current findings documents and the implementation summary, and outputs updated findings. This could be a lightweight Haiku query or part of the existing commit phase. For verification tasks, include document update instructions in the verification prompt — if the verifier reads a file and finds it differs from what findings claim, it updates the findings as part of its output.

**Files**: `tasks/implementation.py` (post-verify document update step), `tasks/verify.py` (document update in verification output), `documents.py` (helpers for targeted document updates)

### F.2 Explore Completeness

**Problem**: The Explore task missed free functions with raw pointer params — items that a grep would have found mechanically. Downstream tasks (Design, Implementation) operated on incomplete information, leading to scope misses. No verification exists to catch exploration gaps before leaving the discovery phase.

**Approach — three layers, each catching different failure modes**:

1. **Strengthen Explore prompt**: Instruct the Explore agent to provide specific, verifiable references — file paths, line numbers, grep patterns used, and results. The output should show what searches were performed, not just conclusions. This makes gaps visible in the output and increases first-pass completeness.

2. **Explore verification phase (Opus)**: After Explore completes, run an Opus verification agent that receives the requirements and the Explore output. It determines whether the findings are sufficient (all items the requirements reference are accounted for) and whether there is excess information (findings that don't relate to the requirements). Outputs a list of missing information and a list of irrelevant information. If missing information is identified, loop back to a targeted Explore pass to fill the gaps — similar to the implementation fix loop. Opus is cost-effective here: high input tokens (reading requirements + findings) but low output tokens (short list of gaps). The "too much information" signal can also feed into the context filtering work (Group C).

3. **Design knowledge requests**: Change the Design task's output schema to include a `knowledge_gaps: list[str]` field — open questions which, if answered, would produce a better design. The planner receives these gaps and can create targeted Explore or Research tasks before proceeding to implementation. This catches gaps that only become apparent when synthesizing findings into a concrete approach.

Each layer has decreasing cost-of-fix: a miss caught in Explore verification costs one more Explore cycle; a miss caught at Design costs Explore + re-Design; a miss not caught until Implementation is the expensive scenario from the session.

**Files**: `tasks/explore.py` (prompt strengthening, verification phase with fix loop), `tasks/design.py` (knowledge_gaps output field), `tasks/plan.py` (consume design knowledge gaps)

### F.3 Question-Driven Research

**Problem**: The Research task produced ~220 lines of generic C++ best practices, most irrelevant. Two elements actively misled downstream tasks (Pimpl tangent, `std::function` suggestion). The research was unfocused because it had no specific questions to answer — it generated broad "best practices" content instead.

**Approach**: Restructure Research into two phases:

1. **Gap analysis (Sonnet)**: Receives REQUIREMENTS.md and all available discovery documents. Identifies knowledge gaps regarding external information — language features, tools, libraries, best practices for specific problems, algorithms for specific problem types. Outputs a list of concrete questions, each with a justification for why the answer is needed (not "nice to know" but "blocks design/implementation without this"). If no questions are identified, Research is skipped entirely.

2. **Question answering (per-question agents)**: For each question from the gap analysis, run a separate agent with access to research tools (Perplexity MCP, web search). Each agent answers one specific question and returns a focused response. Results are collected into a structured findings document organized by question.

This eliminates unfocused research entirely. Every line in the research output traces back to a specific question with a stated justification. If the gap analysis finds no questions, the Design task proceeds from Explore findings + requirements alone.

**Files**: `tasks/research.py` (restructure into gap analysis + per-question agents), `orchestrator.py` (skip research when no gaps identified)

---

## Group G: Recovery Path (Session Analysis #7)

**Core concern**: Let the planner decide recovery strategy instead of forcing rigid EXPLORE-first recovery.

**Problem**: After a clearly-diagnosed verification failure (specific lines, known fix pattern), recovery ran a rigid EXPLORE + PLAN + 6 IMPL cycle at 5x the necessary cost ($19.78 vs ~$4 optimal). The orchestrator forced an EXPLORE phase regardless of whether the problem was already understood.

**Approach**: Failed verification always triggers a PLAN task — never EXPLORE directly. The planner receives the verification findings and decides what's needed:

- If the problem is simple and clearly diagnosed (exact files, lines, fix pattern), the planner adds a single implementation task with the fix.
- If the problem needs investigation, the planner adds Explore tasks before implementation.
- The planner is free to choose any combination of task types based on what the verification findings tell it.

This removes the rigid "always EXPLORE after failure" rule and lets the planner make the judgment call. The verification findings are passed to the PLAN task as context, so the planner has full information about what failed and why.

**Files**: `orchestrator.py` (failure recovery path — always create PLAN sibling), `tasks/plan.py` (ensure verification findings are included in planner context)

---

## Group H: Async Execution (Session Analysis TUI)

**Core concern**: Non-blocking shell command execution to keep the TUI responsive.

**Problem**: The TUI becomes unresponsive during shell command executions (build, lint, test). `run_command()` in `git_utils.py` uses synchronous `subprocess.run()`, which blocks the asyncio event loop when called from async task methods.

**Approach**: Use `asyncio.create_subprocess_exec` — Python's native async subprocess API. This runs subprocesses without blocking the event loop and without threads. Supports `PIPE` for stdout/stderr capture and timeouts via `asyncio.wait_for`.

**Implementation detail**:

1. Add an async variant `async_run_command()` in `git_utils.py` using `asyncio.create_subprocess_exec` with `stdout=asyncio.subprocess.PIPE`, `stderr=asyncio.subprocess.PIPE`. Use `asyncio.wait_for(proc.communicate(), timeout=...)` for timeout support. On timeout, `proc.kill()` and `await proc.wait()`.
2. Update all callers in async task methods (`implementation.py`, `verify.py`) to use `await async_run_command()` instead of `run_command()`.
3. Keep the synchronous `run_command()` for non-async callers (setup, tests).

**Files**: `git_utils.py`, `tasks/implementation.py`, `tasks/verify.py`

---

## Implementation Order

| Order | Group | Items | Core concern |
|-------|-------|-------|-------------|
| 1 | A | 6.1 | Agent structured output (infrastructure, no deps) |
| 2 | B | 1.1, 1.2, 1.3 | Planning robustness |
| 3 | C | 2.2, 4.1 | Scope control + stale context |
| 4 | D | 2.1, 3.2 | Fix loop overhaul |
| 5 | E | 3.1 | Verification overhaul |
| 6 | F | 4.2, 4.3, 4.4 | Discovery pipeline |
| 7 | G | 5.1 | Recovery path |
| 8 | H | 7.1 | Async execution |

**Rationale**: A first because other groups benefit from reliable structured output. B next because planning feeds everything downstream. C before D because scope control affects what the fix loop sees. E after D because verification runs after implementation. F can proceed independently but benefits from B and C being in place. G and H are independent and low-risk.
