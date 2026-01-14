# Epic Plan Improvements

## Problem Statement

The epic system's decomposition phase can create subtasks that **cannot independently produce a working codebase**. Each subtask must pass build/lint/test before the next runs, but the decomposition logic doesn't enforce this constraint effectively.

### Observed Failure Case

During the FDS2 naming migration epic, decomposition produced:

```
Tasks 1-4: File renames (completed successfully)
Tasks 5-8: Wrap HEADERS in namespace fds::internal{}
Task 15:   Wrap IMPLEMENTATIONS in namespace fds{}
```

When task 5 executed:
- Headers wrapped in `namespace fds::internal { struct FDS_txn; }`
- Implementations still used unqualified `FDS_txn`
- Result: **100+ compilation errors**

The subtask was marked FAILED, triggering replan. But the replan faced the same structural problem - headers and implementations were treated as separate work units when they must change atomically.

### Root Cause Analysis

1. **Prompt guidance insufficient**: `EPIC_EXECUTION_CONTEXT` mentions atomicity but lacks concrete examples of violations
2. **No decomposition validation**: Plans proceed directly to execution without feasibility review
3. **Late failure detection**: Build runs after task verification, wasting iteration cycles
4. **No distinction between "failed to implement" vs "impossible to implement"**: Both trigger the same retry/replan logic

---

## Improvement 1: Strengthen DECOMPOSE_TASK Prompt

### Location
`tools/epic/prompts.py` - `DECOMPOSE_TASK` template (line 291)

### Rationale
The current prompt says subtasks must leave code compilable, but doesn't provide concrete examples of violations. The model needs explicit anti-patterns to avoid.

### Implementation

Add after line 333 (before the closing of DECOMPOSE_TASK):

```python
ATOMICITY_EXAMPLES = """
ATOMICITY CONSTRAINT (CRITICAL - READ CAREFULLY):

For EACH subtask, mentally simulate:
1. All prior subtasks completed and committed
2. Execute ONLY this subtask
3. Run: please build && please lint && please test
4. If ANY would fail → decomposition is INVALID, restructure

COMMON VIOLATIONS (do NOT create plans with these patterns):

❌ VIOLATION: Namespace/type changes split across subtasks
   - Task 5: "Wrap headers in namespace X"
   - Task 8: "Update implementations to use namespace X"
   Problem: After task 5, implementations reference unqualified types → build fails

✅ CORRECT: Group by compilation unit
   - Task 5: "Wrap txn.h AND txn.cpp in namespace X"
   - Task 6: "Wrap cursor.h AND cursor.cpp in namespace X"

❌ VIOLATION: Rename split from usage updates
   - Task 3: "Rename MDB_val to FDS_val in headers"
   - Task 7: "Update all usages of MDB_val to FDS_val"
   Problem: After task 3, usages reference non-existent type → build fails

✅ CORRECT: Atomic rename
   - Task 3: "Rename MDB_val to FDS_val everywhere"

❌ VIOLATION: Add strict checking before fixes
   - Task 2: "Enable -Werror flag"
   - Task 5: "Fix warnings in module X"
   Problem: After task 2, existing warnings become errors → build fails

✅ CORRECT: Fix first, enable second
   - Task 2: "Fix all warnings in codebase"
   - Task 5: "Enable -Werror flag"

❌ VIOLATION: Interface change before implementation
   - Task 4: "Add new parameter to function signature in header"
   - Task 6: "Update function implementation to use new parameter"
   Problem: After task 4, declaration/definition mismatch → build fails

✅ CORRECT: Change together
   - Task 4: "Add new parameter to function (header + implementation)"

GOLDEN RULE: If a change touches a .h file, the corresponding .cpp changes
MUST be in the SAME subtask unless the header change is purely additive
(new declarations that don't affect existing code).
"""
```

Modify `DECOMPOSE_TASK` to include this:

```python
DECOMPOSE_TASK = """Break down this LARGE task into subtasks.
{epic_context}
{atomicity_examples}
PROBLEM:
...
```

---

## Improvement 2: Decomposition Review Phase

### Location
New file: `tools/epic/phases/decompose_review.py`
Modification: `tools/epic/phases/decompose.py`

### Rationale
Even with better prompts, the model may still produce invalid decompositions. A dedicated review phase catches violations before execution begins.

### Implementation

#### New file: `decompose_review.py`

```python
"""Decomposition review - validate subtask atomicity before execution."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import List, Tuple

from ..claude_client import ClaudeClient
from ..state import EpicState, SubtaskState

logger = logging.getLogger("epic")

DECOMPOSE_REVIEW_PROMPT = """Review this task decomposition for atomicity violations.

PARENT TASK:
{problem_description}

PROPOSED SUBTASKS (in execution order):
{subtask_list}

REVIEW CRITERIA:
For each subtask, determine if it can compile independently:
1. Assume all PRIOR subtasks have completed successfully
2. Assume NO LATER subtasks have executed
3. Would `please build` succeed after this subtask?

SPECIFIC CHECKS:
- Header changes: Does the subtask also update corresponding implementations?
- Type renames: Does the subtask update ALL usages, not just declarations?
- Namespace wrapping: Are declarations AND definitions wrapped together?
- New dependencies: Does the dependency target exist before it's referenced?

RESPONSE FORMAT:

If all subtasks can compile independently:
REVIEW_RESULT: APPROVED
CONFIDENCE: HIGH|MEDIUM|LOW
NOTES: <any observations>

If any subtask cannot compile independently:
REVIEW_RESULT: REJECTED
VIOLATIONS:
- Subtask {n}: {description} - VIOLATION: {why it cannot compile independently}
- Subtask {m}: {description} - VIOLATION: {reason}
RESTRUCTURE_SUGGESTION:
{how to fix the decomposition - which subtasks to merge or reorder}
"""

MAX_REVIEW_ITERATIONS = 2


async def review_decomposition(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
) -> Tuple[bool, str]:
    """
    Review decomposition for atomicity violations.

    Returns:
        Tuple of (approved: bool, feedback: str)
        - If approved: (True, "")
        - If rejected: (False, restructure_suggestion)
    """
    subtask_list = _format_subtask_list(state.subtasks)

    prompt = DECOMPOSE_REVIEW_PROMPT.format(
        problem_description=state.problem.description,
        subtask_list=subtask_list,
    )

    logger.info("  → Reviewing decomposition for atomicity...")
    response = await claude.invoke(prompt, continue_session=False)

    return _parse_review_response(response.result)


def _format_subtask_list(subtasks: List[SubtaskState]) -> str:
    """Format subtasks for review prompt."""
    lines = []
    for i, sub in enumerate(subtasks, 1):
        verification = sub.verification_criteria or "(none)"
        lines.append(f"{i}. {sub.description}")
        lines.append(f"   VERIFY: {verification}")
    return "\n".join(lines)


def _parse_review_response(response: str) -> Tuple[bool, str]:
    """Parse review response to extract approval status and feedback."""
    # Check for APPROVED
    if re.search(r"REVIEW_RESULT:\s*APPROVED", response, re.IGNORECASE):
        logger.info("  → Decomposition approved")
        return (True, "")

    # Check for REJECTED
    if re.search(r"REVIEW_RESULT:\s*REJECTED", response, re.IGNORECASE):
        # Extract restructure suggestion
        match = re.search(
            r"RESTRUCTURE_SUGGESTION:\s*\n(.+?)(?:\n\n|\Z)",
            response,
            re.DOTALL | re.IGNORECASE
        )
        suggestion = match.group(1).strip() if match else response
        logger.warning(f"  → Decomposition rejected: {suggestion[:100]}...")
        return (False, suggestion)

    # Ambiguous response - default to approved with warning
    logger.warning("  → Could not parse review response, defaulting to approved")
    return (True, "")


class DecomposeReviewError(Exception):
    """Raised when decomposition review fails repeatedly."""
    pass
```

#### Modify `decompose.py`

Add import at top:
```python
from .decompose_review import review_decomposition, MAX_REVIEW_ITERATIONS, DecomposeReviewError
```

Modify `_create_initial_subtasks` to include review loop:

```python
async def _create_initial_subtasks(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
) -> None:
    """Create initial subtask decomposition with review."""
    # ... existing code to get subtask_count ...

    review_iterations = 0
    rejection_feedback = ""

    while review_iterations < MAX_REVIEW_ITERATIONS:
        review_iterations += 1

        # Build prompt (include rejection feedback if this is a retry)
        prompt = DECOMPOSE_TASK.format(
            epic_context=EPIC_EXECUTION_CONTEXT,
            problem_description=state.problem.description,
            requirements=format_requirements(state.problem.requirements),
            solution_approach=state.research.solution_approach,
            subtask_count=subtask_count,
        )

        if rejection_feedback:
            prompt += f"\n\nPREVIOUS ATTEMPT REJECTED:\n{rejection_feedback}\n\nCreate a revised decomposition that addresses these issues."

        logger.info(f"  → Breaking into {subtask_count} subtasks (attempt {review_iterations})...")
        response = await claude.invoke(prompt, continue_session=False)

        subtask_data = parse_subtasks(response.result)
        if not subtask_data:
            raise DecomposeError("Failed to parse subtasks from Claude response")

        # Temporarily store subtasks for review
        state.subtasks = []
        descriptions = [d for d, _ in subtask_data]
        for i, (description, verification) in enumerate(subtask_data):
            siblings = [d for j, d in enumerate(descriptions) if j != i]
            subtask_state = create_subtask_state(state, description, siblings, verification)
            subtask_entry = SubtaskState(
                task_id=subtask_state.task_id,
                description=description,
                status=Status.PENDING,
                embedded_state=subtask_state,
                verification_criteria=verification,
            )
            state.subtasks.append(subtask_entry)

        # Review the decomposition
        approved, feedback = await review_decomposition(state, project_root, claude)

        if approved:
            logger.info(f"  → Created {len(subtask_data)} subtasks (approved on attempt {review_iterations})")
            save_state(state, project_root)
            return

        rejection_feedback = feedback
        logger.info(f"  → Decomposition rejected, retrying...")
        state.subtasks = []  # Clear for retry

    raise DecomposeReviewError(
        f"Decomposition rejected after {MAX_REVIEW_ITERATIONS} attempts. "
        f"Last feedback: {rejection_feedback}"
    )
```

---

## Improvement 3: Feasibility Check in Execute Phase

### Location
`tools/epic/phases/execute.py`
`tools/epic/prompts.py`

### Rationale
Some subtasks are structurally impossible to complete independently, regardless of implementation skill. Detecting this early prevents wasted Claude API calls and provides better error messages for replanning.

### Implementation

#### Add to `prompts.py`:

```python
EXECUTE_FEASIBILITY_CHECK = """Based on your analysis, determine if this subtask
can be completed while maintaining a compilable codebase.

SUBTASK:
{problem_description}

YOUR ANALYSIS:
{solution_document}

SIBLING SUBTASKS (for context):
{sibling_tasks}

FEASIBILITY CRITERIA:
1. Can ALL changes be made in a single commit?
2. Will the codebase compile after these changes?
3. Are there dependencies on later subtasks that would break compilation?

RESPONSE FORMAT:

If the subtask CAN be completed independently:
FEASIBILITY: YES
PROCEED: <brief confirmation>

If the subtask CANNOT be completed independently:
FEASIBILITY: NO
BLOCKER: <specific reason why compilation would fail>
DEPENDENCY: <which later subtask this depends on, if applicable>
RECOMMENDATION: <how the parent task should restructure>

Examples of infeasible subtasks:
- "Wrap headers in namespace X" when implementations aren't wrapped until later
- "Rename type A to B in declarations" when usages updated in separate subtask
- "Add parameter to function signature" when implementation updated separately
"""
```

#### Modify `execute.py`:

Add new exception class:
```python
class InfeasibleSubtaskError(Exception):
    """Raised when a subtask cannot be completed independently."""
    pass
```

Add feasibility check after analysis (after line 130):

```python
# 5a+: Feasibility check
logger.info("  → 5a+: Checking subtask feasibility...")
sibling_tasks = "\n".join(f"- {s}" for s in state.sibling_descriptions) if state.sibling_descriptions else "(none)"

feasibility_prompt = EXECUTE_FEASIBILITY_CHECK.format(
    problem_description=state.problem.description,
    solution_document=state.execution.solution_document,
    sibling_tasks=sibling_tasks,
)
feasibility_response = await claude.invoke(feasibility_prompt, continue_session=True)

if "FEASIBILITY: NO" in feasibility_response.result.upper():
    # Extract recommendation for replan
    match = re.search(r"RECOMMENDATION:\s*(.+?)(?:\n\n|\Z)", feasibility_response.result, re.DOTALL)
    recommendation = match.group(1).strip() if match else "Restructure subtasks"

    raise InfeasibleSubtaskError(
        f"Subtask cannot be completed independently.\n"
        f"Analysis: {feasibility_response.result}\n"
        f"Recommendation: {recommendation}"
    )

logger.info("  → Feasibility confirmed, proceeding with implementation")
```

#### Modify `decompose.py` to handle InfeasibleSubtaskError differently:

```python
from .execute import ExecuteError, InfeasibleSubtaskError

# In the execution loop, catch InfeasibleSubtaskError separately:
try:
    await run_subtask_fn(subtask_entry.task_id, project_root)
    # ... success handling ...
except InfeasibleSubtaskError as e:
    # Infeasible subtasks should trigger immediate replan, not retry
    log_exception(e, f"Subtask infeasible: {subtask_entry.description}")
    subtask_entry.status = Status.FAILED
    subtask_entry.failure_reason = f"INFEASIBLE: {str(e)}"
    logger.error(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → INFEASIBLE")
    emitter.subtask_completed(subtask_entry.task_id, "INFEASIBLE")
    save_state(state, project_root)
    failed_subtask = subtask_entry
    break
except Exception as e:
    # ... existing error handling ...
```

---

## Improvement 4: Build-First Verification

### Location
`tools/epic/phases/execute.py`

### Rationale
Currently the execute phase runs:
1. Implement
2. Verify task requirements (reads files, checks criteria)
3. Verify project requirements (build/lint/test)

If a subtask is infeasible, we waste time on steps 1-2 before discovering build failure. Running a quick build check immediately after implementation catches structural problems faster.

### Implementation

Modify `run_execute` to add build check after implementation (after line 147):

```python
# 5b+: Quick build check (early failure detection)
logger.info("  → 5b+: Quick build check...")
sub_phase_start_build = datetime.now()
if emitter:
    emitter.execute_sub_phase_started(task_id, "QuickBuild")

quick_build = subprocess.run(
    ["python", "please.py", "build"],
    capture_output=True,
    text=True,
    cwd=project_root,
    timeout=120,  # 2 minute timeout for quick check
)

if emitter:
    duration_ms = int((datetime.now() - sub_phase_start_build).total_seconds() * 1000)
    emitter.execute_sub_phase_completed(
        task_id,
        "QuickBuild",
        duration_ms,
        success=(quick_build.returncode == 0)
    )

if quick_build.returncode != 0:
    # Build failed immediately - likely structural problem
    error_summary = quick_build.stderr[:500] if quick_build.stderr else quick_build.stdout[:500]

    # Check if this looks like a structural issue vs implementation bug
    structural_indicators = [
        "undefined type",
        "undeclared identifier",
        "no member named",
        "use of undefined",
        "incomplete type",
        "no matching function",
        "cannot convert",
    ]

    is_structural = any(ind in error_summary.lower() for ind in structural_indicators)

    if is_structural and attempt == 1:
        # First attempt with structural failure - likely infeasible subtask
        raise InfeasibleSubtaskError(
            f"Build failed with structural errors on first attempt. "
            f"This subtask may require changes that depend on later subtasks.\n"
            f"Error: {error_summary}"
        )
    else:
        # Implementation bug - continue to fix cycle
        logger.warning(f"  → Build failed: {error_summary[:100]}...")
        if attempt < state.execution.max_verification_attempts:
            failures_file = write_temp_file(
                project_root, "quick_build_failure.txt",
                f"Build Output:\n{quick_build.stdout}\n\nBuild Errors:\n{quick_build.stderr}"
            )
            prompt = EXECUTE_FIX.format(
                failures_file=failures_file,
                implementation_summary=implementation_summary,
            )
            response = await claude.invoke(prompt, continue_session=True)
            implementation_summary = response.result
            continue
        else:
            raise ExecuteError(f"Build failed after {attempt} attempts: {error_summary}")

logger.info("  → Build passed, proceeding to verification")
```

---

## Implementation Order

Recommended sequence (each builds on previous):

1. **Improvement 1: Prompt Strengthening**
   - Lowest risk, immediate benefit
   - No new code paths, just better guidance

2. **Improvement 4: Build-First Verification**
   - Simple code addition
   - Reduces wasted iterations
   - Provides data for infeasibility detection

3. **Improvement 3: Feasibility Check**
   - Requires new prompt and error type
   - Builds on build-first to distinguish structural vs implementation errors
   - Needs decompose.py modification for special handling

4. **Improvement 2: Decomposition Review**
   - Most complex, new phase
   - Requires review loop in decompose
   - Should be implemented last as it catches issues earliest in pipeline

---

## Success Metrics

After implementation, the following should be true:

1. **Namespace migration tasks**: Headers and implementations grouped in same subtask
2. **Rename tasks**: All usages updated in same subtask as declaration
3. **Infeasible detection**: Structural failures identified within 1 iteration, not 3
4. **Replan quality**: Rejected decompositions produce valid plans on retry
5. **Build pass rate**: First-attempt build success rate increases (measure before/after)

---

## Appendix: Current Code Locations

| Component | File | Key Functions |
|-----------|------|---------------|
| Decomposition prompt | `tools/epic/prompts.py:291` | `DECOMPOSE_TASK` |
| Decomposition logic | `tools/epic/phases/decompose.py:181` | `_create_initial_subtasks` |
| Execution logic | `tools/epic/phases/execute.py:82` | `run_execute` |
| Project verification | `tools/epic/phases/execute.py:238` | `verify_project_requirements` |
| Replan logic | `tools/epic/phases/decompose.py:276` | `_replan_subtasks` |
| State management | `tools/epic/state.py` | `EpicState`, `SubtaskState` |
