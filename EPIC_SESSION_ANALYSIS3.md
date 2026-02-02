# Epic Session Analysis: 20260201_162228_f5e0e853

- **Session log**: `.epic/local/logs/20260201_162228_f5e0e853.md`
- **Session index**: `.epic/local/logs/20260201_162228_f5e0e853.index.md`

## Session Overview

| Metric | Value |
|--------|-------|
| Duration | ~19 hours (16:22 Feb 1 → 11:12 Feb 2) |
| Tasks | 94 started, 74 completed, 19 failed |
| Claude calls | 949 (haiku: 49, opus: 385, sonnet: 515) |
| Cost | $214.26 (haiku $0.93, opus $126.50, sonnet $86.83) |
| Commits | 98 |
| Build failures | 107 (2,649 compiler errors total) |
| Replan events | 19 |

---

## Problems

This section describes each problem observed during the session. Problems are stated as-is — what happened, why, and what it cost. Solutions are in the referenced phase documents.

### P1: Planner-Reviewer Conflict on Version Constants (Session Termination Cause)

**Task**: `b760ea2d` — Convert FDS_VERSION_MAJOR/MINOR/PATCH/DATE to constexpr
**Status**: Running when session was killed
**Location in log**: L471680 onward (note: the index file references L495027 but this exceeds the log's 479,627 lines; the actual task start is at L471680)

The implementation agent converted version macros to `constexpr` but also created `VERSION_FULL`, `verint()`, and `VERSION_DATE` as constexpr symbols. The `commit-quality` reviewer flagged these as dead code — they have no consumers anywhere in the codebase. The agent was then asked to fix, but was terminated mid-fix.

The task description (from the macro conversion plan) instructed creation of constexpr equivalents for ALL version macros, including `FDS_VERINT` and `FDS_VERSION_FULL`. But the reviewer applied the "no dead code" rule strictly. The implementation agent was caught between conflicting instructions: the plan said to create them, the reviewer said to remove them. This is an unresolvable loop.

**Retry count**: 14 attempts over ~71 minutes (10:01 → 11:12)

**Retry sequence**:

| # | Time | Action Taken | Review Result | Reason |
|---|------|-------------|---------------|--------|
| 1 | 10:07 | Created all constexpr: `VERSION_MAJOR/MINOR/PATCH`, `VERSION_FULL`, `verint()`, `VERSION_DATE` | commit-quality FAILED | "`verint()` and `VERSION_FULL` are dead code" |
| 2 | ~10:09 | Removed `VERSION_DATE`, `verint()`, `VERSION_FULL` (fix from attempt 1) | commit-quality FAILED | Implementation summary still claimed the removed symbols were added; reviewer flagged inconsistency |
| 3–12 | 10:09–11:02 | Cycled through variations — re-adding symbols, trying different implementation patterns, removing again | commit-quality FAILED (each) | Each variation still produced unused symbols that violated the dead-code rule |
| 13 | 11:02 | Removed all three unused symbols; kept only `VERSION_MAJOR`, `VERSION_MINOR`, `VERSION_PATCH` | file-verification PASSED, commit-quality FAILED | Constexpr variables duplicated macro literal values (no single source of truth); implementation summary claimed `VERSION_DATE`/`verint()`/`VERSION_FULL` existed when they had been removed |
| 14 | 11:07 | Fix: derived constexpr from macros (single source of truth), re-added `VERSION_DATE`, `verint()`, `VERSION_FULL` | commit-quality FAILED | "`VERSION_FULL`, `verint()`, and `VERSION_DATE` are declared but never used anywhere in the codebase" |

The session was terminated after attempt 14 failed (11:12).

**Pattern**: Not a clean two-state alternation. The agent cycled through two interpretations:

- **Interpretation A** (remove dead code): Strip `verint()`, `VERSION_FULL`, `VERSION_DATE` — only keep what has consumers. This never fully passed — attempt 13 got closest but commit-quality still failed because the remaining constexpr duplicated macro values verbatim (no single source of truth) and the implementation summary was stale.
- **Interpretation B** (fulfill task description): The plan says to create constexpr equivalents for all version macros, so they must exist. The agent tried multiple implementation strategies (standalone constexpr, macro-derived constexpr, different scoping) but the reviewer rejected every variation because zero call sites exist.

The commit-quality reviewer raised **different objections** depending on which interpretation the agent followed: dead code when symbols were present, duplication/stale summary when symbols were absent. No implementation satisfied both constraints simultaneously within 14 attempts.

### P2: Name Collision on FDS_dbi/meta Rename (3x Failure, $50 Wasted)

**Task**: `40e1094b` — Rename FDS_dbi to dbi, FDS_meta to meta
**Attempts**: 3, all failed hitting the 20-attempt safety limit
**Log lines**: L248951 → L290007
**Estimated cost**: ~$50

Each attempt followed the same pattern:
1. Agent renames `FDS_meta` → `meta` across all files
2. Lint (clang-tidy) or build fails because 22+ local variables named `meta` now shadow the type name `meta` (the first attempt passed MSVC compilation but failed clang-tidy; subsequent attempts hit MSVC errors on `dbi` collisions as well)
3. Errors: `must use 'struct' tag to refer to type 'meta' in this scope`, `struct 'meta' is hidden by a non-type declaration of 'meta'`, `conflicting declaration`
4. Agent tries to fix by renaming variables, adding namespace qualifications, etc.
5. Fixes cascade — each fix introduces new errors in related code
6. Reaches 20-attempt limit, reverts all changes

The name `meta` was already used as a local variable name in 22+ locations across `env.cpp`, `copy.cpp`, and other files. The identifier collision analysis (`.epic/root/type-prefix-removal/research-meta-rename-failure/FINDINGS.md`) confirmed:
- `meta` variable collisions: CRITICAL BLOCKING (22+ instances)
- `dbi` parameter collisions: MODERATE (250+ instances)

After the 3rd failure, epic triggered a replan that split the work: first rename all local variables named `meta`, then rename the types. This eventually succeeded, but the 3 failed attempts cost ~$50 and ~8 hours.

The planner did not check for identifier collisions before creating the rename task. A simple grep for `\bmeta\b` in `.cpp` files would have revealed the problem.

### P3: Reviewer Agents Running Builds (Prompt Coverage Gap)

The implementation prompt explicitly states:
> `IMPORTANT - DO NOT RUN BUILD/LINT/TEST: The epic orchestrator runs build, lint, and test automatically after your work completes.`

This instruction exists in the analyze, implement, and fix prompts — and those agents mostly comply. However, the **reviewer agent prompts** (file-verification, commit-quality, artifact-check) do not contain this instruction. The ~338 build commands in the session were overwhelmingly run by reviewer agents, not implementation agents. The reviewers ran builds because many tasks included `"Build succeeds"` as a verification criterion, and the reviewer prompt instructs them to verify all criteria by reading files and running checks.

Selected examples:

| Log Line | Command | Context |
|----------|---------|---------|
| L77298 | `python please.py build` | Agent verifying after namespace merge |
| L77299 | `python please.py build --wipe` | Agent doing clean rebuild |
| L80432 | `meson compile -C build` | Agent trying different build commands |
| L84824-84828 | 5 build attempts | Agent trying please.bat, please.py, ninja |
| L88821 | `python please.py build` | Agent verifying consolidation |
| L100836-100837 | build + test | Agent running both |
| L106349-106350 | build + test | Agent running both |
| L125716-125717 | build + test | Agent running both |
| L139681, L144892 | build | Agent in anonymous namespace tasks |
| L162150-162151 | 2 build attempts | Agent in platform.cpp task |
| L222685 | build | Agent in rename task |
| L239100-239101 | build + test | Agent in node rename task |

Some agents also ran `meson setup`, tried to figure out the build system, created builddir directories, and ran `ninja -t clean`. Each unnecessary build takes ~8-15 seconds and costs tokens for processing the output. Agents trying multiple build variants (meson, ninja, please.py, please.bat) cost more due to repeated output processing.

**Waste estimate**: ~$2-5 in tokens, ~5-10 minutes wall time for the builds themselves; more for the exploratory build-system probing.

### P4: Agent Created Temp File in Project Root with Garbled Path

**Task**: `6ae6a774` — Delete `__diff_tmp.txt`
**Attempts**: 3 failures, then replan + success on 4th approach

During the env.cpp consolidation task (~L106417), an agent ran:
```
git diff src/env.cpp > C:\UnitySrc\fds2\__diff_tmp.txt
```

Due to Windows path encoding issues, the file was created with a garbled path: `C：UnitySrcfds2__diff_tmp.txt` (fullwidth colon `：` U+FF1A instead of ASCII `:`). Git tracked it as `"C\357\200\272UnitySrcfds2__diff_tmp.txt"`.

The file got committed accidentally. When a cleanup task was created, it failed 3 times because the agent couldn't target the Unicode-garbled filename, and git add errors (`error: short read while indexing nul`) compounded the problem.

### P5: `nul` File Causing Persistent Git Errors

Throughout the session, git operations repeatedly failed with:
- `error: invalid path 'nul'`
- `error: short read while indexing nul`

The file `nul` appears in `git status` as untracked. On Windows, `nul` is a reserved device name (equivalent to `/dev/null`). An agent likely created this file by redirecting to `nul` in a non-Windows-aware shell context. Once created, it causes problems for git because Windows can't normally create/read a file named `nul`. These files can appear anywhere in the project tree, not just the root — an agent working in a subdirectory can create `src/nul`, `tests/nul`, etc.

This error appeared in at least 9 distinct incidents across the session. (The originally cited log lines L84402, L160672, L170317, L200336, L342899 are incorrect — those lines contain unrelated content. Actual `invalid path 'nul'` errors appear at lines including L82908, L227373, L313903, L317492, L412091 among others, and `short read while indexing nul` errors at L153217, L162522, L191443, L322404 among others.)

This is a known issue with Claude Code on Windows — the underlying model sometimes emits bash commands that write to `nul` expecting `/dev/null` behavior. Since epic uses Claude Agent SDK (which uses Claude Code under the hood), the problem surfaces here. Ideally it would be fixed upstream in Claude Code, Claude Agent SDK, or the model's training data, but that is outside our control.

There is existing cleanup code in `git_utils.py:async_cleanup_artifacts()` that detects and removes Windows reserved filenames from `git status`. However, it is only called from one location: `implementation.py:403`, before the verification phase of implementation tasks. This means `nul` files created during planning, investigation, or other non-implementation agent queries are not cleaned up, and can accumulate and interfere with subsequent git operations across different task types.

### P6: False-Positive Implementation Findings Triggering Unnecessary Replans

19 plan events occurred during the session. The orchestrator triggers a replan whenever an implementation task produces a `FINDINGS.md` file (`orchestrator.py:491-497`). A `FINDINGS.md` is created whenever the agent returns a non-null `discoveries` field in its structured output (`implementation.py:971`). The agent prompt says: *"discoveries: Any unexpected findings (optional, null if none)"*.

The root cause of most unnecessary replans is that agents wrote prose like `"None"`, `"None - the implementation proceeded exactly as planned"`, or `"No unexpected findings"` in the discoveries field instead of returning `null`. Python's truthiness check (`if impl_result.discoveries:`) treats any non-empty string as truthy, so a FINDINGS.md is created and a replan is triggered even when the agent explicitly states there were no discoveries.

The FINDINGS.md files from each replan-triggering task confirm this:

| # | Type | Necessary? | FINDINGS.md content | New work? |
|---|------|-----------|---------------------|-----------|
| 1 | After discovery | Yes | Initial plan | — |
| 2 | After impl. findings | No | "None - the implementation proceeded exactly as planned" | No |
| 3 | After impl. findings | No | Found incorrect closing comment (already fixed in-place during impl.) | No |
| 4 | After impl. findings | No | "No unexpected findings during implementation" | No |
| 5 | After impl. findings | No | Noted `using namespace` directive was already unused (observation, not new work) | No |
| 6 | After impl. findings | No | "page.cpp already satisfies the requirement" (no work was needed) | No |
| 7 | After impl. findings | No | "planning granularity issue" (observation about epic, not new codebase work) | No |
| 8 | After task failure | Yes | Verification failed (namespace issues) | — |
| 9 | After impl. findings | Yes | Build failure prediction: meta.h function implementations in env.cpp also need moving | Yes |
| 10 | After task failure | Yes | `__diff_tmp.txt` delete failed 3x | — |
| 11 | After impl. findings | No | "file had already been removed" (status report) | No |
| 12 | After impl. findings | No | Replacement count lower than estimated (observation, not new work) | No |
| 13 | After task failure | Yes | `FDS_dbi`/`meta` rename failed 3x | — |
| 14 | Research plan | Yes | Investigating collision issue | — |
| 15 | After impl. findings | No | "None - the implementation proceeded exactly as planned" | No |
| 16 | After impl. findings | No | "This task is a duplicate of already-completed work" (meta-observation) | No |
| 17 | After impl. findings | No | "this task is purely documentation synchronization" (meta-observation) | No |
| 18 | After impl. findings | No | "Device or resource busy" error on .epic logs (irrelevant to implementation) | No |
| 19 | After impl. findings | No | "None. All changes followed the expected pattern" | No |

**Summary**: Of 19 plan events, 5 were necessary (initial plan, failure recoveries, investigation). Only 1 "after implementation findings" replan (#9, meta.h functions) discovered genuinely new work. The remaining 13 "after implementation findings" replans were false positives — the agents reported non-findings in the discoveries field, creating FINDINGS.md files that unconditionally triggered replanning. (Note: all 19 plan events produced 0 new child tasks, meaning even the "necessary" failure-recovery replans were operationally wasted — the planner found nothing to change. The "13 false positives" count specifically refers to the findings-triggered subset where the FINDINGS.md content was non-actionable.)

**Two distinct failures**:

1. **Agent-side**: The implementation agent does not reliably distinguish between "I have findings that affect the plan" and "I completed the task and here is a status report." The prompt says `null if none`, but agents write English prose meaning "none" instead of the literal `null`. This is the primary cause — it created 13 false-positive FINDINGS.md files.

2. **Orchestrator-side**: The replan trigger (`orchestrator.py:491-497`) is binary: if FINDINGS.md exists, replan. There is no evaluation of whether the findings actually describe new work. The orchestrator trusts that any FINDINGS.md represents material discoveries requiring plan adjustment, but this trust is misplaced given the agent behavior above.

Each replan costs ~$1-3 (reads requirements, reads all source files, generates task list). The 13 false-positive replans wasted ~$13-39.

### P7: Replan Inserted Pending Tasks Before Completed Tasks (Ordering Violation)

After a replan, the TUI showed a PENDING task executing *before* already-completed tasks in the plan view. Screenshot `screenshot_0980.svg` captures this state — the task list within `type-prefix-removal` shows:

```
→ [gear] Rename Fds Meta Type Initial   (IN PROGRESS)
✓ [plan] Failure Recovery Plan           (COMPLETED)
✓ [research] Research Meta Rename        (COMPLETED)
✓ [plan] Plan Meta Rename Recovery       (COMPLETED)
✓ [gear] Rename Meta Local Variables     (COMPLETED)
✓ [gear] Rename Fds Dbi Type            (COMPLETED)
✓ [gear] Rename Fds Meta Type           (COMPLETED)
```

A pending task is executing at position N while 6 completed tasks sit at positions N+1 through N+6. The planner is never allowed to insert pending tasks before completed tasks — depth-first execution depends on this invariant.

**What happened**: The replan created `rename-fds-meta-type-initial` (and `rename-fds-dbi-type-initial`) as new PENDING tasks and placed them before the failure recovery sequence and the successful re-execution of the same work — all of which were already COMPLETED. The ordering invariant was violated: new pending tasks were inserted before completed tasks in the child list.

**Why the framework didn't catch it**: The mechanical validation in `_validate_plan()` (`plan.py:1425`) checks 7 things: preservation of non-pending tasks, final verification position, task specs (name/type validity), design-before-implementation ordering, GROUP minimum children, sibling name uniqueness, and discovery sequences. It does **not** check that pending tasks never appear before completed/failed tasks.

The `_fix_non_pending_tasks()` function (`plan.py:1184`) is supposed to re-inject completed tasks that the planner drops. It restores them at `min(original_idx, len(corrected))` (line 1224), where `original_idx` is the position in the *old* child list and `corrected` is the *new* planner output. When the planner produces a shorter list with different ordering, the clamped index can place a restored completed task *after* new pending tasks — or equivalently, new pending tasks end up *before* restored completed tasks. The function does not verify the resulting order after all insertions.

**Waste**: ~$5-10 on redundant execution plus the replan itself.

### P8: Implementation Tasks Have No Complexity Circuit Breaker

The planner designs tasks to be "simple" — single-file renames, single-type conversions, isolated scope. Granularity checks and review criteria attempt to ensure this at planning time. But once a task enters implementation, there is no mechanism to detect that the task has turned out to be not simple, and no mechanism to abort early and return the problem to the planner with an explanation.

Instead, the implementation agent keeps retrying — applying fixes, hitting new errors, applying more fixes — until either:
- It accidentally lands on a passing state (success by attrition)
- It hits the 20-attempt safety limit (hard failure, full revert)
- The session is terminated externally

The planner only re-engages after a hard failure (3x task failure triggers replan). There is no soft escalation path where the implementation agent can say "this is more complex than expected, here's what I found, please re-scope."

**Manifestations across the session:**

| Task | Expected Complexity | Actual Complexity | Attempts | Outcome |
|------|-------------------|-------------------|----------|---------|
| `b760ea2d` — version constants (P1) | Simple macro→constexpr | Unresolvable reviewer conflict; no valid implementation exists | 14 | Session killed |
| `40e1094b` — rename FDS_dbi + FDS_meta (P2) | Simple type rename | 22+ name collisions on `meta`, 250+ on `dbi`; required prerequisite variable renames | 3×20 = 60 | 3x hard failure, then replan |
| `4c075188` — rename FDS_meta in meta.h | Simple type rename | Same collision problem as P2; 60+ C2275 errors per attempt across 30+ locations in env.cpp | 3×20 = 60 | 3x hard failure, then two-stage fix |
| `2fb13b52` — consolidate page.h namespaces | Mechanical merge | 8 namespace blocks with macros interspersed in global scope; JSON parsing failures during analysis | 3 | Succeeded on 3rd attempt |
| `6ae6a774` — delete `__diff_tmp.txt` (P4) | Trivial file delete | Unicode-garbled path + `nul` file interference; agent couldn't target the filename | 3 | 3x failure, replan, workaround |

In every case, the implementation agent spent its full attempt budget grinding through the problem rather than escalating. The 20-attempt limit is the only circuit breaker, and it is a blunt instrument — it doesn't distinguish between "making progress with minor setbacks" and "fundamentally wrong approach that will never converge."

**The cost of missing escalation:**

- P2 alone: 60 implementation attempts across 3 task runs, ~$50, ~8 hours — all producing zero committed code. A single escalation after the first 5 attempts (when the collision pattern was already clear) would have saved ~$45 and ~7 hours.
- P1: 14 attempts over 67 minutes on an inherently unresolvable conflict. An escalation after attempt 3 or 4 (when both interpretations had already failed) would have saved ~50 minutes and surfaced the planner-reviewer rule conflict for human resolution.

### P9: Ambiguous "Dead Code" Review Criterion Misclassifies Converted Symbols

The commit-quality reviewer's dead code check is defined as:

> `1. Is all new code immediately used? (no dead code)`

The intent of this rule is to prevent implementation agents from *introducing* new functionality that has no consumers — e.g., writing a helper function that nothing calls, or adding a constant that nothing references.

The rule does not intend to block agents from *converting* existing symbols that were already unused. If a macro like `FDS_VERINT` had zero consumers before the task, converting it to `constexpr verint()` does not introduce new dead code — the symbol was already dead. The conversion is the task's purpose, not a quality violation.

However, the phrase "new code" is ambiguous. The reviewer interpreted it as "all code that appears as additions in the diff" — which includes constexpr replacements of pre-existing macros. Under this interpretation, converting an unused macro to an unused constexpr is flagged as dead code, because the constexpr is "new" in the diff.

This ambiguity is the direct cause of **P1**: the reviewer correctly applied the rule as written, but the rule as written does not match the rule as intended. The planner-reviewer conflict is not a logic error — it is a specification error in the review prompt.

**Current prompt text** (in `implementation.py`):
```
Check:
1. Is all new code immediately used? (no dead code)
2. Does this complete a vertical slice?
3. Is this a single logical change?
4. No scaffolding or "for future use" code?
```

---

## What Went Well

Not everything went wrong. This section records what worked as intended, to preserve context on which parts of the epic framework are functioning correctly and should not be changed.

1. **Namespace consolidation** (tasks 1-15): Successfully consolidated namespace blocks across all header and source files. Methodical, mostly issue-free.

2. **Big endian removal** (`189d08c7`): Clean, single-pass success.

3. **Anonymous namespace migration** (env.cpp through page.cpp): Systematic, mostly successful, with only 2 self-correcting failures.

4. **Self-correction on meta rename**: After 3 failures, the system correctly identified the root cause (name collisions), investigated, and designed a multi-step approach that succeeded. This is intended epic behavior.

5. **Build verification**: The epic orchestrator's build-lint-test pipeline caught real issues consistently and prevented broken code from being committed.

6. **Task granularity**: Individual tasks were well-scoped (single file or single type rename), making failures containable and reversible.

---

## Cost Breakdown by Phase

| Phase | Approx Cost | Approx Time |
|-------|-------------|-------------|
| Discovery + initial plan | ~$5 | 30 min |
| Big endian removal | ~$2 | 10 min |
| Namespace consolidation (headers) | ~$15 | 2 hr |
| Namespace consolidation (cpp files) | ~$25 | 3 hr |
| Anonymous namespace migration | ~$20 | 2 hr |
| FDS_dbi/meta rename (3 failures) | ~$50 | 8 hr |
| FDS_dbi/meta rename (investigation + success) | ~$20 | 2 hr |
| Remaining type renames | ~$50 | 3 hr |
| Version constant conversion (stuck) | ~$5 | 1 hr |
| Replanning overhead | ~$20 | 1 hr |
| **Total** | **~$214** | **~19 hr** |

The FDS_dbi/meta rename failure consumed ~$50 (23% of total cost) and ~8 hours (42% of total time) with no productive output.

---

## P6 Deep Dive: Document Flow and Replan Trigger Discrepancies

The intended design for epic's document flow is:

1. **Tasks modify existing documents** — they don't produce new standalone documents. Each task is responsible for updating the project's shared documents (FINDINGS.md, DESIGN.md) to reflect the current reality after their work.
2. **Replanning is conditional** — it happens only when changes necessitate new plan, exploration, or design work. Not every finding warrants a replan.
3. **Replan tasks are targeted** — when a replan is needed, the PLAN task should receive structured instructions: *what changed* and *what kind of plan change is needed* (e.g., "new work discovered", "design is broken", "critical knowledge gap detected").

Investigation of the current codebase reveals this design is only partially implemented. The following discrepancies were found:

### D1: Implementation Tasks Create Standalone FINDINGS.md Instead of Updating Existing Documents

**Location**: `implementation.py:971-987`

When the implementation agent returns a non-null `discoveries` field, a new `FINDINGS.md` file is created under the task's own document directory via `write_document()`. This is a standalone document — it does not integrate the new knowledge into any existing ancestor or sibling document.

Separately, the implementation task calls `_update_findings_documents()` (`base.py:126-180`) which uses Sonnet to detect and fix *factually wrong* statements in ancestor documents. But this mechanism only corrects stale facts — it doesn't integrate new findings into the project's shared knowledge base.

The two mechanisms are disconnected:
- **New knowledge** → standalone FINDINGS.md (triggers replan)
- **Stale fact correction** → ancestor document updates (no replan impact)

### D2: Orchestrator Replan Trigger Is Binary — No Classification

**Location**: `orchestrator.py:491-497`

```python
if has_documents(self.project_root, state, task):
    task.documents_produced = True
    save_state(state, self.project_root)
    self.emitter.activity_update("New findings detected, replanning...")
    await self._replan(state, task)
```

The `has_documents()` function (`documents.py:86-91`) checks whether FINDINGS.md or DESIGN.md exists on disk. If either exists, a replan is unconditionally triggered. There is no classification of:
- Whether the findings describe actionable new work
- Whether the findings affect the current plan at all
- What *kind* of plan change is needed

The PLAN task created by `_create_plan_sibling()` (`orchestrator.py:628-632`) receives a description that varies by trigger type: `"Plan (after implementation findings)"`, `"Plan (after task failure)"`, or `"Plan (after discovery)"`. This distinguishes the trigger category but carries no structured metadata about *what changed* or *what action is needed*. The planner knows it was triggered by "implementation findings" but not what those findings contain or what plan change they imply.

### D3: Plan Task Receives No Structured "What Changed" Directive

**Location**: `plan.py:994-1009`

The planner's context includes trigger task metadata:
```python
trigger_info = {
    "task_id": trigger_task.id,
    "task_type": trigger_task.type.value,
    "task_description": trigger_task.description,
    "task_status": trigger_task.status.value,
    "task_verification_criteria": trigger_task.verification_criteria,
}
```

This tells the planner *which task* triggered replanning and its status. It does not tell the planner:
- **What changed**: A structured summary of the discovery or failure
- **Why replanning is needed**: Whether this is new work, broken design, knowledge gap, etc.
- **What plan change is expected**: Add tasks, restructure, investigate further, etc.

The planner must read the full FINDINGS.md (via global document visibility) and infer all of this from unstructured prose. This is the root cause of the expensive generic replanning observed in P6 — the planner reads all documents, re-evaluates the entire plan, and often produces the same plan because no actual change was needed.

### D4: Implementation Agent Cannot Signal "Observation Only — No Replan Needed"

**Location**: `implementation.py:35`, `implementation.py:950-956`

The `ImplementationResult` schema has:
```python
discoveries: str | None = Field(default=None, description="Unexpected findings")
```

The agent prompt says:
```
- discoveries: "Any unexpected findings" (optional, null if none)
```

This is a binary signal: null = no findings, non-null = findings exist → FINDINGS.md created → replan triggered. There is no way for the agent to say:
- "I noticed X but it doesn't affect the plan" (observation)
- "I found Y and this definitely needs new tasks" (actionable finding)
- "I found Z and the design assumption about W is wrong" (design invalidation)

The P6 false-positive problem is a direct consequence: agents want to note observations but the only way to do so triggers a full replan. So they write prose like "None — proceeded as planned" in the discoveries field, which Python's truthiness check treats as non-null.

### D5: Discovery Tasks Always Produce New Standalone Documents

**Location**: `discovery_base.py:110-112`

```python
output_content = self._format_structured_output(result)
write_document(
    self.project_root, self.state, self.task, self.document_type, output_content
)
```

Every discovery task (RESEARCH, DESIGN) creates its own document under its own task directory. Research tasks (`research.py`) do update their own FINDINGS.md iteratively across rounds, but they never integrate findings into a parent or sibling document. Each task's knowledge is isolated in its own file.

This means the project's knowledge is fragmented across many small documents keyed by task ID. The planner must read all of them (via `get_global_documents()`) and mentally reconstruct the unified picture.

### D6: `_update_findings_documents()` Only Corrects Stale Facts, Doesn't Integrate New Knowledge

**Location**: `base.py:126-161`

The `_update_findings_documents()` method queries Sonnet to find *factually wrong* statements in ancestor documents and fix them via text replacement. Its prompt explicitly says:

```
Only flag statements that are FACTUALLY WRONG based on current reality
(e.g., references to things that have been renamed, moved, or no longer exist).
Do not flag stylistic issues or add new information.
```

The phrase "Do not ... add new information" means this mechanism is deliberately limited to corrections. It cannot be used to integrate new discoveries into existing documents. It is a stale-fact cleanup tool, not a knowledge integration tool.

---

## Solution Projects

Solutions are organized into 5 phased projects, ordered by the ratio of (impact x confidence) to (risk x complexity). Each project document contains complete solution proposals, implementation plans, risk analysis, and interdependencies.

### Dependency Graph

```
Phase 1A ──────────────────────────────── (bridge, superseded by 3A)
Phase 1B ──────────────────────────────── (standalone, evaluate before 5A)
Phase 1C ──────────────────────────────── (standalone)
Phase 1D ───────┐
                ├──── Phase 2A ───────── (mechanical enforcement of 1D)
                │
Phase 2B ──────────────────────────────── (standalone)

Phase 3A ──────────────────────────────── (supersedes 1A, enables 4A)
                │
                ├──── Phase 4A ───────── (uses 3A's discovery schema)
                │
                ├──── Phase 5A ───────── (only if 1B insufficient)
                └──── Phase 5B ───────── (only if fragmentation is measurable problem)
```

### Summary Table

| Phase | Document | Risk | Savings/session | Depends on |
|-------|----------|------|-----------------|------------|
| 1 | [`EPIC_PHASE1_PROMPT_FIXES.md`](EPIC_PHASE1_PROMPT_FIXES.md) | Very low – Low | $25-54 + 105-145 min | — |
| 2 | [`EPIC_PHASE2_MECHANICAL_VALIDATION.md`](EPIC_PHASE2_MECHANICAL_VALIDATION.md) | Very low – Low | $12-33 | — |
| 3 | [`EPIC_PHASE3_STRUCTURED_DISCOVERY.md`](EPIC_PHASE3_STRUCTURED_DISCOVERY.md) | Medium | $19-51 | Supersedes 1A |
| 4 | [`EPIC_PHASE4_COMPLEXITY_CIRCUIT_BREAKER.md`](EPIC_PHASE4_COMPLEXITY_CIRCUIT_BREAKER.md) | High | $50-70 | Phase 3 |
| 5 | [`EPIC_PHASE5_CONDITIONAL_CHANGES.md`](EPIC_PHASE5_CONDITIONAL_CHANGES.md) | Medium – High | Conditional | Evidence from 1B, 3 |
