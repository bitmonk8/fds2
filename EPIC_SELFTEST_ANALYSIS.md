# Epic Selftest Analysis

Analysis of selftest runs performed on 2026-02-07.

## 1. Test Description

### Test Categories

| Category | Tests | Purpose |
|----------|-------|---------|
| Simple Query | (not yet implemented) | Validate basic agent invocation, tool access, structured output |
| Individual Tasks | task.research, task.design, task.implementation, task.verify, task.plan | Validate each task type in isolation |
| Orchestration | orchestration.simple | Validate full workflow from plan to completion |

### Individual Task Tests

| Test | Duration | Verification Method | What It Validates |
|------|----------|---------------------|-------------------|
| task.research | 101s | Checks findings recorded via query | Discovery loop, document generation |
| task.design | 125s | Checks Approach section exists | Design synthesis from research |
| task.implementation | ~320s | `pytest tests/ -q` + assertion | Code changes, commit, real verification |
| task.verify | TBD | `pytest tests/ -q` (pre-populated) | Verification passes when code is correct |
| task.verify_failed | TBD | `pytest tests/ -q` (empty) | Verification fails when code is missing |
| task.plan | 149s | Checks task tree generated | Plan generation, task structure |

### Orchestration Test

| Test | Fixture | Verification | What It Validates |
|------|---------|--------------|-------------------|
| orchestration.simple | simple_project (Python) | `ruff check src/` + `pytest tests/ -q` | Full workflow with real verification |

The simple_project fixture:
- `src/calc.py`: Contains only `# Calculator module` (no functions)
- `tests/test_calc.py`: Imports `from src.calc import add` and tests `add(2, 3) == 5`
- Success requires agent to actually write `add()` function to `src/calc.py`

### Test Execution Results (2026-02-07)

| Test | Status | Notes |
|------|--------|-------|
| task.research | PASS | |
| task.design | PASS | |
| task.implementation | PASS | Uses fake verification |
| task.verify | PASS | Uses fake verification |
| task.plan | PASS | |
| orchestration.simple | 2/8 SUCCESS | See Problem 1 |

### Test Execution Results (2026-02-08)

| Test | Status | Duration | Notes |
|------|--------|----------|-------|
| task.implementation | PASS | 325s | Real pytest verification, 2 commits |
| task.implementation | PASS | 321s | Rerun after Bug 6 fix, 2 commits |
| task.verify | PASS | 130s | Real pytest verification |
| task.verify_failed | PASS | 149s | Correctly detects missing code |

Bugs fixed during this run:
- Bug 4: SelfTestEmitter not connected
- Bug 5: Git stash drops prior changes
- Bug 6: Parameter envelope wrapping (see Appendix)

### Test Execution Results (2026-02-08, Action 6)

| Test | Status | Duration | Notes |
|------|--------|----------|-------|
| task.research | FAIL | 109s | Expects FINDINGS.md, agent created IMPLEMENTATION.md |
| task.design | PASS | 116s | Agent created FINDINGS.md in this run |
| task.plan | PASS | 141s | Generated 5 tasks |

**Discovery: FINDINGS.md Hardcoding Issue** (FIXED 2026-02-09)

The task.research test failed because:
1. The test asserted `"FINDINGS.md" in docs` (self_test.py:592)
2. The research task checked `"FINDINGS.md" in reader.list_documents()` (research.py:184, 207)
3. But the document store librarian created IMPLEMENTATION.md instead

This was an architectural problem, not a test bug. See Problem 7 for the fix applied.

---

## 2. Discovered Problems

### Problem 1: Orchestration Fails Despite Individual Task Tests Passing

**Observation**: 6 of 8 orchestration sessions failed. The agent completes implementation tasks and reports success, but `src/calc.py` is never modified. VERIFY fails with `ImportError: cannot import name 'add'`.

**Impact**: HIGH - Core functionality broken. Agent cannot complete real implementation tasks.

### Problem 2: Individual Task Tests Use Fake Verification

**Observation**: task.implementation uses `python -c "print('build ok')"` instead of real tests. task.verify uses `python -c "exit(0)"`. Neither validates actual file modifications.

**Impact**: HIGH - Tests pass without validating core behavior. Problems only surface in expensive orchestration tests.

### Problem 3: Logging Insufficient for Root Cause Analysis

**Observation**: Original logs did not capture tool inputs, tool rejections, or full structured output. Could not determine if Write/Edit was called, rejected, or never attempted.

**Impact**: MEDIUM - Resolved. Logging improvements implemented but not yet validated with a selftest run.

### Problem 4: No Test Gating

**Observation**: Orchestration tests can run even when individual task tests would fail. No prerequisite checks prevent expensive test runs when cheaper tests would catch the same issues.

**Impact**: HIGH - 8 orchestration sessions consumed significant resources. Some ran 12+ hours before failing.

### Problem 5: Review Failure Does Not Block Task Completion

**Observation**: The file-verification reviewer correctly detects that `src/calc.py` was not modified, but this does not prevent the implementation task from reporting success. From session 154407 log line 652: `SUB_PHASE_COMPLETED: review -> FAILED` followed by task completing successfully.

**Impact**: HIGH - This breaks the entire verification chain. If review failure doesn't block completion:
- Implementation tasks can "succeed" without implementing anything
- Test gating becomes ineffective (gated tests pass despite actual failure)
- The problem propagates to VERIFY task which then fails

**Requirement**: Review MUST pass for an implementation task to be marked successful.

### Problem 6: JSON Buffer Overflow in Background Runs

**Observation**: Background selftest runs fail with `Fatal error in message reader: JSON message exceeded maximum buffer size of 1048576 bytes`.

**Impact**: MEDIUM - Prevents running selftests as background tasks.

### Problem 7: FINDINGS.md Hardcoding Violates Document Store Architecture

**Status**: FIXED (2026-02-09)

**Observation**: Both the test (`self_test.py:592`) and research task (`research.py:184, 207`) hardcoded checks for `"FINDINGS.md"`. The document store librarian is designed to have discretion over document naming and structure, but this hardcoding constrained it.

**Evidence**:
- task.research test failed because librarian created IMPLEMENTATION.md
- task.design test passed because librarian created FINDINGS.md
- Same librarian, different naming choices - behavior is non-deterministic

**Impact**: HIGH - Architectural violation. The research task could not function correctly when the librarian exercised its intended discretion.

**Root Cause**: The research task was designed around a specific document name rather than querying the document store for existing knowledge.

**Fix Applied**:
1. Removed `_initialize()` method that created FINDINGS.md template
2. Changed `Question.section` and `MissingInfo.section` to `topic` fields
3. Updated all prompts to reference "topic areas" instead of "sections in FINDINGS.md"
4. Changed exception handler to query for any recorded findings instead of checking filename
5. Updated test to verify findings exist via `reader.query()` instead of checking for specific filename
6. Updated `Correction` and `IntegrationSummary` schemas to use `topic` instead of `section`

The research task now uses `record()` like other tasks and lets the librarian decide document organization.

---

## 3. Detailed Analysis

### Analysis of Problem 1: Why src/calc.py Is Never Modified

#### Session Outcomes

8 orchestration.simple sessions in `C:\Users\thomasa\AppData\Local\Temp\epic_selftest_logs\`:

| Session | Duration | Outcome | Key Observation |
|---------|----------|---------|-----------------|
| 125858 | 8s | Aborted | Uncommitted changes detected |
| 130056 | 19h | FAILED | Pydantic validation errors |
| 132142 | 20h 44m | FAILED | Infinite replan loop |
| **135145** | **2h 5m** | **SUCCESS** | Explicit imperative instructions |
| **140801** | **3h 55m** | **SUCCESS** | Bash workaround |
| 142500 | 14h 38m | FAILED | 25+ verification failures |
| 154407 | 11h 56m | False SUCCESS | Marked complete but file unchanged |
| 180611 | 3h 55m+ | FAILED | 6 impl tasks, none wrote file |

#### Evidence That File Was Never Modified

From session 180611 logs:
- Line 788: "Git history confirms src/calc.py was never modified after initial commit."
- Line 1119: "src/calc.py contains only '# Calculator module'"
- Line 1391: "agents wrote to .epic/ docs instead of src/calc.py"

Git commits show "4 files changed" but these are `.epic/` metadata files, not source files.

#### Hypotheses (RESOLVED 2026-02-08)

| Hypothesis | Description | Status | Evidence |
|------------|-------------|--------|----------|
| H1: Prompt insufficient | Agent never calls Write/Edit | REJECTED | Logs show Edit tool called on src/calc.py |
| H2: Tool rejected | Permission filter blocks Write/Edit | REJECTED | No TOOL_REJECTED events for src/calc.py |
| H3: Git staging issue | Write succeeds but not staged | REJECTED | Edit succeeds, but stash logic discards changes |
| **H4: Stash drops changes** | Rate-limit stash logic loses prior changes | **CONFIRMED** | See Bug 5 in Appendix |

#### What Made Successful Sessions Different

**Session 135145** - Explicit imperative instructions:
```
(1) Use Write tool with file_path='src/calc.py' and content='...'
(2) Use Read tool on src/calc.py to verify the function appears
(3) Run 'git diff src/calc.py' to confirm the file shows as modified
Do NOT complete if git diff shows no changes to src/calc.py.
```

**Session 140801** - Bash workaround:
```bash
echo 'def add(a, b):\n    return a + b' >> src/calc.py
```

Both bypassed the normal Write tool flow.

#### Anomaly: Pytest Passes During Implementation, Fails During VERIFY

| Time | Event | Result |
|------|-------|--------|
| 18:17:49 | Implementation pytest | "3 passed in 0.19s" |
| 18:18:48 | git commit | "4 files changed" |
| 18:19:10 | VERIFY pytest | ImportError |

80 seconds between passing and failing pytest. Unexplained.

### Analysis of Problem 2: Fake Verification Masks Root Cause

#### Comparison of Verification Methods

| Test | Verification Command | Checks File Content? | Can Pass Without File Modification? |
|------|---------------------|---------------------|-------------------------------------|
| task.implementation | `pytest tests/ -q` + assertion | YES | NO (fixed 2026-02-08) |
| task.verify | `python -c "exit(0)"` | NO | YES |
| orchestration.simple | Real `pytest tests/ -q` | YES | NO |

#### Code Locations

- task.implementation: `self_test.py` lines 715-875 (updated 2026-02-08)
- task.verify: `self_test.py` lines ~878-970
- orchestration.simple: `self_test.py` lines ~1130-1310

#### Consequence

Individual task tests validate:
- Task machinery runs without crashing
- Structured output extraction works
- Commits are created

They do NOT validate:
- Agent actually writes to source files
- File content is correct
- Real verification passes

The orchestration test is the first test that verifies actual file modifications via real pytest.

### Analysis of Problem 3: Logging Gaps

#### What Original Logs Did NOT Capture

| Missing Information | Impact |
|---------------------|--------|
| Full agent prompts | Only first 200 chars logged |
| Agent responses | StreamTextEvent skipped |
| Tool call inputs | Only tool name logged, not file paths or content |
| Tool call outputs | Not logged |
| Tool rejections | Invisible when permission filter denies |
| Structured output values | Only keys logged, not data |

#### Logging Improvements Made (2026-02-08)

| Change | File | Purpose |
|--------|------|---------|
| Created `log_formatter.py` | NEW | Shared formatting for tool inputs, structured output |
| Added `ToolRejectedEvent` | events.py | Captures rejections with filter name |
| Updated SelfTestEmitter | event_emitter.py | Full prompts, tool inputs, structured output |
| Updated permission filters | agent.py, document_store.py | Emit rejection events |

**SDK Limitation**: Tool results are not logged because Claude Agent SDK executes tools internally. We see tool invocation requests but not execution results.

### Analysis of Problem 4: Missing Test Gating

Current test execution:
1. Tests run independently with no prerequisites
2. Orchestration test can run even if individual task tests fail
3. No early termination when foundational issues exist

Cost of ungated tests:
- 8 orchestration sessions
- Combined runtime: 70+ hours
- Most failed due to the same underlying issue

### Analysis of Problem 5: Review Failure Does Not Block Task Completion

#### Evidence from Logs

Session 154407 line 652-656:
```
[17:04:03.517] SUB_PHASE_COMPLETED: review -> FAILED
[17:04:03.517] LOG [WARNING]: Review failed: [file-verification] The add(a, b) function
is NOT present in src/calc.py. The file only contains a module docstring comment on
line 1 (`# Calculator module`) and is otherwise empty.
```

Despite this explicit failure, the implementation task continued and eventually reported success.

#### Expected Behavior

According to `implementation.py` lines 1315-1345, reviewer failure SHOULD trigger the fix loop:
1. `_verify_task()` returns `(False, error_message)`
2. This triggers `_handle_verification_failure()`
3. Which runs the fix loop (up to 20 attempts)

#### Actual Behavior

The fix loop runs but never succeeds in writing the file. After exhausting attempts (or some other exit condition), the task is marked complete despite review failure.

#### Code Investigation Needed

Check `implementation.py` for:
1. What happens when fix loop exhausts all attempts?
2. Is there a path where task completion bypasses review success?
3. Is there a timeout or other condition that allows completion despite failure?

#### Why This Is Critical

If this bug is fixed:
- Implementation task will fail when review fails
- With real verification in task.implementation test, the test will fail
- With test gating, orchestration test cannot run
- Problem surfaces early and cheap, not late and expensive

---

## 4. Recommended Actions

Actions numbered in execution order (respecting dependencies).

### Action 1: Fix Review Failure Must Block Task Completion

**Status**: ADDRESSED (2026-02-08)

**Original Problem**: Implementation tasks could "succeed" despite failing review because:
1. The blocking logic was correct, but triage could skip file-verification on retry
2. Reviewers could incorrectly pass

**Investigation Findings**:
- The control flow in `_verify_task()` and `_handle_verification_failure()` was correct
- The bug was in the review selection: triage-based reviewer selection could skip critical reviewers
- Session 154407 showed first review failed, fix applied, second review passed (incorrectly)

**Fix Applied**: Added mandatory `objective-check` review (see Bug 3 in Appendix):
- Runs BEFORE triage reviewers, every time
- Verifies the fundamental question: "was the task objective achieved?"
- Uses Opus to read actual files and verify changes
- Only proceeds to triage reviewers if objective-check passes

**Dependency**: This must be fixed BEFORE test gating (Actions 10-13) to have any effect.

### Action 2: Update task.implementation to Use Real Verification

**Status**: ADDRESSED (2026-02-08)

**Purpose**: Catch file-write failures at the individual task level, not orchestration level.

**Changes Made**:
1. Copies `simple_project` fixture (src/calc.py, tests/test_calc.py, conftest.py, pyproject.toml) to temp dir
2. Changed verification from `python -c "print('build ok')"` to `pytest tests/ -q`
3. Updated task description: implement `add(a: int, b: int) -> int` in src/calc.py
4. Added assertion: test fails if `src/calc.py` does not contain `def add`

**Code Location**: `self_test.py` lines 715-875

**Validation Required**: Run `epic --selftest task.implementation` to confirm the test now catches file-write failures.

### Action 3: Run task.implementation Selftest with Updated Logging

**Status**: COMPLETED (2026-02-08)

**Purpose**: Determine which hypothesis (H1, H2, H3) is correct at the individual task level.

**Prerequisites**:
- Action 1 fixed (review failure blocks completion)
- Action 2 implemented (real verification in task.implementation test)

**Method**: Run `task.implementation` selftest with simple_project fixture and real pytest verification.

**Results**: Test initially failed, revealing two bugs (see Appendix: Bugs Fixed During Investigation):
1. **Bug 4: SelfTestEmitter not connected** - Tool events were not being logged because AgentEvents had no receiver
2. **Bug 5: Git stash drops prior changes** - Rate-limit handler stashed prior changes then dropped them on success

**Root Cause of Problem 1 (CONFIRMED)**: The git stash logic in `rate_limit.py` was designed to protect against partial writes during rate limiting. On success, it dropped the stash instead of popping it. This discarded any uncommitted changes from prior queries (e.g., the implementation's edit to src/calc.py was lost when the document store recording ran).

**Fixes Applied**:
1. Connected SelfTestEmitter as receiver for AgentEvents in `self_test.py:create_test_environment()`
2. Redesigned stash logic in `rate_limit.py` to use push+apply pattern (backup without hiding)

**Final Result**: `task.implementation` selftest now PASSES (260s, 2 commits)

### Action 4: Update task.verify to Use Real Verification

**Status**: IMPLEMENTED (2026-02-08)

**Purpose**: Ensure verification task actually validates something.

**Previous**: Empty `description=""` and `verification_criteria=[]` to skip AI checks. Verification command was `python -c "exit(0)"` (always passes).

**Changes Made**:
1. **task.verify** (pass path):
   - Copies simple_project fixture
   - Pre-populates src/calc.py with working `add` function
   - Uses real pytest verification: `pytest tests/ -q`
   - Sets meaningful criteria: `["src/calc.py contains def add function", "All pytest tests pass"]`
   - Validates src/calc.py contains `def add` after execution

2. **task.verify_failed** (fail path - NEW):
   - Copies simple_project fixture WITHOUT add function
   - Uses real pytest verification (which will fail)
   - Validates that `result.success == False` and `result.status == FAILED`
   - Validates that error_message is provided

**Code Location**: `self_test.py` lines 881-1092

**Validation Required**: Run `epic --selftest task.verify` and `epic --selftest task.verify_failed` to confirm tests work correctly.

### Action 5: Run task.verify Selftest with Updated Logging

**Status**: COMPLETED (2026-02-08)

**Purpose**: Validate verification task works correctly with real verification.

**Prerequisites**:
- Action 3 issues resolved
- Action 4 implemented (real verification in task.verify test)

**Method**: Run `task.verify` selftest with real verification commands.

**Results**:
| Test | Status | Duration | Notes |
|------|--------|----------|-------|
| task.verify | PASS | 130s | status=COMPLETED, real pytest verification |
| task.verify_failed | PASS | 149s | status=FAILED, correctly detects missing code |

**Logs**:
- `task_verify_20260208_192100.log`
- `task_verify_failed_20260208_192319.log`

**Conclusion**: Verification task works correctly with real verification. Both pass and fail paths validated.

### Action 6: Run Remaining Task Selftests

**Status**: COMPLETED (2026-02-08)

**Purpose**: Validate other task types (research, design, plan) work correctly.

**Prerequisite**: Actions 3 and 5 issues resolved.

**Method**:
1. Run `task.research`, `task.design`, `task.plan` selftests
2. Examine each log file to verify:
   - All agent queries executed as expected
   - No surprising errors or unexpected behavior
   - Structured output extraction succeeded
   - Document store operations completed correctly
3. Document any anomalies or issues discovered

**Results**:

| Test | Status | Duration | Notes |
|------|--------|----------|-------|
| task.research | FAIL | 109s | Expects FINDINGS.md, agent created IMPLEMENTATION.md |
| task.design | PASS | 116s | status=COMPLETED, design verified |
| task.plan | PASS | 141s | status=COMPLETED, generated 5 tasks |

**Logs**:
- `task_research_20260208_193624.log`
- `task_design_20260208_194948.log`
- `task_plan_20260208_195208.log`

**Discovery**: task.research failure revealed Problem 7 (FINDINGS.md hardcoding). The test and research task both checked for a specific document name, but the document store librarian has discretion over naming. In task.design, the librarian created FINDINGS.md; in task.research, it created IMPLEMENTATION.md. This non-deterministic behavior exposed an architectural flaw.

**Log Analysis - No Other Issues Found**:
- task.design: Agent queries executed correctly, structured output extracted, design verified by Opus reviewer
- task.plan: Generated valid task tree with 5 tasks, plan verified and granularity checked

**Problem 7 Fixed (2026-02-09)**: ResearchTask redesigned to use `record()` like other tasks. Test now verifies findings via `reader.query()` instead of checking for specific filename. Action 7 is now unblocked.

### Action 7: Run orchestration.simple Selftest

**Purpose**: Validate full workflow with all task types working.

**Prerequisite**: All individual task tests pass (Actions 3, 5, 6).

**Method**: Run `orchestration.simple` with logging enabled.

**Expected outcome**: If individual tasks are fixed, orchestration should succeed. If it fails, the logs will show which integration point is broken.

### Action 8: Review Git Staging Logic in Orchestrator (parallel)

**Purpose**: Verify whether orchestrator auto-stages all files or only `.epic/` files.

**Method**: Code review of commit logic in orchestrator. Search for `git add` commands.

**Question to answer**: Does the orchestrator require explicit staging of source files?

### Action 9: Investigate Pytest Pass/Fail Anomaly (parallel)

**Purpose**: Understand why pytest passes during implementation but fails 80 seconds later during VERIFY.

**Method**: Add logging to capture:
- Working directory for each pytest invocation
- File state (hash or content) before pytest runs
- Python import cache state

### Action 10: Implement Simple Query Tests

**Purpose**: Validate basic agent functionality before running any task tests.

**Tests to implement**:
- Agent can be invoked and responds
- Agent has access to expected tools
- Structured output extraction works
- Basic Read/Write operations succeed

**Gate**: Task tests cannot run until simple query tests pass.

### Action 11: Gate Task Tests on Simple Query Tests

**Purpose**: Prevent running expensive task tests when basic functionality is broken.

**Implementation**: In selftest runner:
```python
def run_selftests(filter=None):
    # Always run simple query tests first
    if not run_simple_query_tests():
        logger.error("Simple query tests failed - skipping task tests")
        return False

    if filter and filter.startswith("query."):
        return True  # Only simple tests requested

    # Run individual task tests
    if not run_task_tests(filter):
        logger.error("Task tests failed - skipping orchestration")
        return False

    if filter and filter.startswith("task."):
        return True  # Only task tests requested

    # Run orchestration tests
    return run_orchestration_tests(filter)
```

### Action 12: Gate Orchestration Tests on Task Tests

**Purpose**: Prevent running 12+ hour orchestration tests when individual tasks fail.

**Prerequisites**:
- Action 1 must be fixed (review failure blocks task completion)
- Actions 2 and 4 must be implemented (real verification in task tests)
- task.implementation and task.verify must pass before orchestration.simple can run

### Action 13: Add Early Termination to Orchestration Tests

**Purpose**: Stop orchestration test early when it enters a failure loop.

**Implementation**:
- Track consecutive verification failures
- Terminate after N failures with same error pattern
- Log "Terminating: detected infinite replan loop"

**Threshold**: 3 consecutive failures with same root cause.

### Action 14: Fix Root Cause Based on Investigation Results

Depends on findings from Actions 3, 5, 6, 7 (selftest runs):

| If Hypothesis | Then Fix |
|---------------|----------|
| H1: Prompt insufficient | Add imperative requirements to implementation prompt |
| H2: Tool rejected | Fix permission filter to allow source file writes |
| H3: Git staging issue | Fix orchestrator to stage all modified files |

### Action 15: Fix JSON Buffer Overflow

**Purpose**: Enable background selftest runs.

**Method**: Investigate message size growth, implement chunking or streaming for large outputs.

---

## Appendix: Session Log Locations

Logs in `C:\Users\thomasa\AppData\Local\Temp\epic_selftest_logs\`:

| Session | Log File |
|---------|----------|
| 125858 | `orchestration_simple_20260207_125858.log` |
| 130056 | `orchestration_simple_20260207_130056.log` |
| 132142 | `orchestration_simple_20260207_132142.log` |
| 135145 | `orchestration_simple_20260207_135145.log` |
| 140801 | `orchestration_simple_20260207_140801.log` |
| 142500 | `orchestration_simple_20260207_142500.log` |
| 154407 | `orchestration_simple_20260207_154407.log` |
| 180611 | `orchestration_simple_20260207_180611.log` |

## Appendix: Bugs Fixed During Investigation

### Bug 1: StructuredOutput Input Envelope

**Symptom**: Pydantic validation errors for models like `AnalysisResult`

**Fix**: Added unwrapping logic in `agent.py` to detect `{"input": {...}}` envelope.

**Commit**: `fix(epic): unwrap StructuredOutput input envelope in extraction`

### Bug 2: Logging Gaps

**Symptom**: Could not determine root cause from logs.

**Fix**: Created SelfTestEmitter, added tool input/rejection logging.

**Commit**: `feat(epic): add SelfTestEmitter and fix selftest fixtures`

### Bug 3: Review Could Pass Despite Objective Not Achieved

**Symptom**: Implementation tasks could complete successfully even when the task objective was not achieved. The triage-based review system could skip or incorrectly pass file-verification, allowing tasks to "succeed" without actually implementing anything.

**Root Cause**: The review system relied on triage to select reviewers, and file-verification was auto-included as a "safety net". However, this approach had gaps:
1. Triage could select different reviewers on retry after a fix
2. Reviewers could incorrectly pass
3. No mandatory first-pass check for the fundamental question: "was the objective achieved?"

**Fix**: Added mandatory `objective-check` review that runs BEFORE triage reviewers:
1. New `_run_objective_check()` method in `implementation.py`
2. Always runs first, uses Opus to verify task objective was achieved by reading actual files
3. Only proceeds to triage reviewers if objective-check passes
4. Removed auto-include of file-verification from triage (now redundant for basic case)

**Code Changes**:
- `tasks/implementation.py`: Added `_run_objective_check()`, modified `_verify_task()` to run it first
- `tasks/implementation.py`: Updated `_triage_reviewers()` prompt and removed file-verification auto-include

### Bug 4: SelfTestEmitter Not Connected to AgentEvents

**Symptom**: Tool events (TOOL_USE, TOOL_REJECTED) were not appearing in selftest logs despite SelfTestEmitter being created.

**Root Cause**: `create_test_environment()` in `self_test.py` created an `AgentEvents()` with no receiver, then created a `SelfTestEmitter` but never connected them.

**Evidence**: First selftest run showed no TOOL_USE events despite the agent calling Edit on src/calc.py.

**Fix**: Added `config_factory.events.set_receiver(emitter)` after creating the SelfTestEmitter.

**Code Change**: `self_test.py:create_test_environment()` - connect emitter to events

### Bug 5: Git Stash Drops Prior Query Changes

**Symptom**: Implementation correctly edited src/calc.py (visible in logs), but the commit only contained .epic/docs files. The edit was lost.

**Root Cause**: Rate-limit handler in `rate_limit.py` stashes local changes before mutable queries to protect against partial writes. On success, it dropped the stash instead of popping it. This discarded any uncommitted changes from prior queries.

**Sequence**:
1. Implementation agent edits src/calc.py (uncommitted)
2. Document store recording starts a mutable query
3. Stash: src/calc.py edit saved and working directory reverted
4. Document store writes to .epic/docs/
5. Success: stash DROPPED (src/calc.py edit lost forever)
6. Commit only sees .epic/docs/ changes

**Evidence**: Log showed `Stashing local changes before mutable query` at 17:26:58, then commit at 17:28:11 with only .epic/docs files.

**Fix**: Redesigned stash logic to backup changes without hiding them from the query:

**Final Fix** (2026-02-08): Redesigned to use push+apply pattern:
1. `git stash push` - save changes as backup (hides them temporarily)
2. `git stash apply` - immediately restore changes (query sees them, stash remains as backup)
3. On success: `git stash drop` - discard backup (changes already in working directory)
4. On rate limit: `git rollback` + `git stash pop` - discard all changes, restore from backup

**Code Changes**:
- `git_utils.py`: Added `async_git_stash_apply()` function
- `agent/rate_limit.py`: Updated stash logic to use push+apply pattern

### Bug 6: StructuredOutput Parameter Envelope

**Symptom**: Pydantic validation error for `TriageResult`:
```
Field required [type=missing, input_value={'parameter': {'selected_...}}, input_type=dict]
```

**Root Cause**: Claude sometimes wraps structured output in `{"parameter": {...}}` instead of returning the JSON directly. Bug 1 fixed `{"input": {...}}` wrapping but not `{"parameter": {...}}`.

**Evidence**: Log line 986 showed:
```
TOOL_USE: mcp__output__submit_result: {"parameter": {"selected_reviewers": ...}}
```

**Fix**: Extended envelope unwrapping in `agent.py` to handle both `"input"` and `"parameter"` keys:
```python
for envelope_key in ("input", "parameter"):
    if envelope_key in raw_input and isinstance(raw_input[envelope_key], dict):
        captured = raw_input[envelope_key]
        break
```

**Code Change**: `agent/agent.py` lines 495-508

### Bug 7: __pycache__ Committed in Selftest Fixtures

**Symptom**: Selftest commits include Python bytecode cache files.

**Evidence**: Log lines 1454-1457 show:
```
create mode 100644 __pycache__/conftest.cpython-313-pytest-8.4.2.pyc
create mode 100644 src/__pycache__/__init__.cpython-313.pyc
create mode 100644 src/__pycache__/calc.cpython-313.pyc
create mode 100644 tests/__pycache__/test_calc.cpython-313-pytest-8.4.2.pyc
```

**Impact**: LOW - Does not affect test correctness, but commits unnecessary artifacts.

**Status**: FIXED

**Fix**: Added `.gitignore` to `selftest_fixtures/simple_project/` with `__pycache__/` exclusion.
