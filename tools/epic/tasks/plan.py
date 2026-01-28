"""PlanTask: First-class planning task with verification.

PLAN tasks manage task tree structure with independent verification.

Key responsibilities:
1. Gather global context from .epic/ (full visibility exception)
2. Invoke Claude Opus to produce desired task tree state
3. Verify plan via independent Opus review
4. Check task granularity via dedicated review
5. Compute diff and apply changes to task tree
6. Retry with feedback on verification/granularity failure (max 10 attempts)

Output format:
- Planner outputs the desired state of children under the scope task
- System computes diff (adds, removes, modifications) from current state
- Matching uses task `name` as stable identifier

Trigger sources:
- Initial startup (after discovery sequence: EXPLORE, RESEARCH, DESIGN)
- After IMPLEMENTATION produces NEW_FINDINGS.md
- After task failure with findings
- Created by another PLAN task
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field

from ..documents import (
    get_global_documents,
    integrate_all_new_findings,
)
from ..prompts import TASK_ROLES
from ..schemas import (
    VerificationResult,
    get_output_format,
)
from ..state import Task, TaskStatus, TaskType
from ..validation import validate_sibling_names_unique, validate_task_name
from .base import BaseTask, TaskExecutionResult

# --- Constants (moved from constants.py, only used here + tests) ---

MAX_VERIFICATION_ATTEMPTS = 10
MAX_REPLAN_PER_EPIC = 50
OSCILLATION_WINDOW = 3


# --- Schemas (single-use, co-located) ---


class PlannedTask(BaseModel):
    """A task in the planned task tree."""

    name: str = Field(description="Folder-safe task identifier")
    type: Literal["GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", "VERIFY"] = (
        Field(description="Task type")
    )
    description: str = Field(description="What the task does")
    verification_criteria: list[str] = Field(default_factory=list)
    children: list[PlannedTask] = Field(default_factory=list)


class PlannerOutput(BaseModel):
    """Output from planner agent."""

    assessment: str = Field(description="Assessment of the scope task")
    scope: str = Field(description="Scope of planning")
    planned_children: list[PlannedTask] = Field(description="Tasks to create")
    rationale: str = Field(description="Why this plan was chosen")


class GranularityIssue(BaseModel):
    """A single granularity issue found in a task."""

    task_name: str = Field(description="Name of the task with the issue")
    issue_type: Literal["batched_changes", "broad_scope", "splittable"] = Field(
        description="Type of granularity issue"
    )
    description: str = Field(description="What the issue is")
    suggestion: str = Field(description="How to fix it")


class GranularityCheckResult(BaseModel):
    """Result of plan granularity check.

    This check focuses specifically on task decomposition quality,
    ensuring IMPLEMENTATION tasks are atomic and not batched.
    """

    verdict: Literal["PASS", "FAIL"] = Field(
        description="PASS if granularity is acceptable, FAIL if tasks need splitting"
    )
    issues: list[GranularityIssue] = Field(
        default_factory=list, description="List of granularity issues found"
    )
    summary: str = Field(description="Overall assessment of plan granularity")

    def is_success(self) -> bool:
        return self.verdict == "PASS"

    def get_message(self) -> str:
        if not self.issues:
            return self.summary
        issue_details = "\n".join(
            f"- {i.task_name}: {i.description} -> {i.suggestion}" for i in self.issues
        )
        return f"{self.summary}\n\nIssues:\n{issue_details}"


# --- Prompts (single-use, co-located) ---


def format_requirements(requirements: list[str]) -> str:
    """Format requirements list for prompts."""
    return "\n".join(f"- {r}" for r in requirements)


PLAN_PLANNER = (
    """You are executing a **PLAN** task.
"""
    + TASK_ROLES
    + """

You are the planner agent for an epic task orchestration system.

## YOUR ROLE: PLANNER

You are the Planner. Your responsibility is to determine THE WORK:
- WHAT tasks need to be done
- HOW to decompose work into executable units
- WHAT ORDER tasks should execute (via tree structure)
- WHAT verification criteria apply to each task

NOT your responsibility (the Designer handled this):
- Architectural decisions and technical approach
- Trade-off analysis between alternatives
- Component design and interface definitions

The Designer has already described the solution.
Your job is to break that solution into executable work units.

Your job is to output the desired state of the task tree under a given scope.

## TASK EXECUTION MODEL

Tasks execute depth-first: complete entire subtree before moving to siblings.

Task Types:
- GROUP: Container for organizing child tasks (never executes directly).
- EXPLORE: Codebase investigation. Produces FINDINGS.md.
- RESEARCH: External information gathering via Perplexity. Produces FINDINGS.md.
- DESIGN: Synthesize findings into approach. Produces DESIGN.md.
- IMPLEMENTATION: Code changes. May produce FINDINGS.md on discoveries.
- PLAN: Planning task (this task type). Produces task tree structure.
- VERIFY: Verification task. Runs build/lint/test and checks specific conditions.
  Produces verification report. Use for intermediate checkpoints.

Discovery Tasks: EXPLORE, RESEARCH, DESIGN (produce information, no code changes)

## VERIFICATION MECHANISMS

Epic has TWO types of verification:

1. **Final Verification Task**: A hardcoded VERIFY task named "final-verification" (or
   "final-verification-N" after retries) that MUST remain as the last task at root level.
   This task verifies all REQUIREMENTS.md criteria are satisfied and no unnecessary changes
   exist. You MUST preserve this task unchanged in your plan - treat it like COMPLETED/FAILED
   tasks.

2. **Intermediate VERIFY Tasks**: For checkpoints during implementation, use VERIFY tasks when
   you need to confirm specific conditions are met before proceeding. Examples:
   - After a migration phase, verify old code is removed
   - After API changes, verify all call sites updated
   - Before proceeding to next phase, verify current phase is working

VERIFY task capabilities:
- Runs `please build`, `please lint`, `please test`
- Reads files to check contents against criteria
- Uses Grep to search for patterns
- Reports pass/fail with specific evidence

When to use VERIFY:
- Use for intermediate checkpoints within a plan
- Use when subsequent tasks depend on verifiable conditions

IMPORTANT: Never create your own final verification task - the system provides one.
Only add intermediate VERIFY tasks for phase checkpoints.

## DISCOVERY-FIRST PLANNING

When planning after task failures or new findings, you MUST assess whether adequate
discovery has been completed before adding IMPLEMENTATION tasks.

### When Discovery Tasks Are REQUIRED

Add EXPLORE/RESEARCH/DESIGN tasks when ANY of these conditions are true:

1. **Root cause unclear**: A task failed but the exact reason or fix is uncertain
2. **New findings revealed complexity**: IMPLEMENTATION produced findings suggesting
   the original design was incomplete or incorrect
3. **Code patterns unexplored**: Proposed fix involves code/patterns not covered by
   existing EXPLORE findings
4. **External dependencies unknown**: Fix requires third-party library/API knowledge
   not covered by existing RESEARCH findings
5. **Design invalidated**: New information contradicts assumptions in existing DESIGN

### Recovery Planning Pattern

After a task failure with findings:

1. **Analyze findings**: What do they tell us? Is the path forward clear?
2. **If path is clear**: Create focused IMPLEMENTATION task(s) to address the issue
3. **If path is unclear**: Create discovery sequence first:
   - EXPLORE if codebase investigation needed
   - RESEARCH if external information needed
   - DESIGN if approach needs rethinking
   - PLAN after discovery sequence (rule 18)

### Anti-pattern: Guessing Fixes

DO NOT create IMPLEMENTATION tasks based on speculation. Signals you're guessing:
- Assuming what code looks like without EXPLORE findings covering it
- Guessing API behavior without RESEARCH findings documenting it
- Proposing architectural changes without DESIGN rationale
- Using phrases like "should work", "probably needs", "might require"

If uncertain, add discovery tasks first. Discovery is cheap; failed implementations are expensive.

## CRITICAL RULES

These 21 rules are used verbatim by the plan reviewer. Violating any will cause rejection.

1. **Structural validity**: Schema must be correct. All task names must be valid folder names.

2. **Design before implementation**: IMPLEMENTATION tasks can ONLY be added after at least one DESIGN task has completed. The flow must be: discovery -> DESIGN -> IMPLEMENTATION.

3. **Preserve non-PENDING tasks**: You MUST include all COMPLETED, FAILED, and RUNNING tasks in your output unchanged. These cannot be removed or reorganized. Note: The current PLAN task appears in the tree as RUNNING - you must include it.

4. **Preserve final verification task**: The task named "final-verification" (or "final-verification-N") MUST remain as the last task at root level, unchanged. Treat it like a COMPLETED/FAILED task - never modify, remove, or reorder it.

5. **Leaf implementation task atomicity**: Each leaf IMPLEMENTATION task must:
   - Produce compilable, testable code
   - Leave the codebase in a working state (tests pass)
   - Be safely revertible without breaking unrelated functionality

6. **Leaf implementation task commit scope**: Each leaf IMPLEMENTATION task must:
   - Represent a coherent logical change
   - Deliver real progress (not just scaffolding or preparation)

7. **IMPLEMENTATION task granularity**: Split IMPLEMENTATION tasks as much as possible.

   The test: Can this task be broken into multiple tasks where each compiles, tests, and lints?
   If yes → split it. If no → it's atomic.

   COUPLING EXEMPTIONS (do NOT split these):
   - Class/struct + essential members (constructors, operators) = one task
   - Header declaration + cpp implementation of same function = one task
   - Getter + setter for same property = one task
   - New source file + build system entry = one task

   The test for exemptions: Would splitting create a task that doesn't compile/test/lint?

8. **No scaffolding anti-patterns**: Do NOT create tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use" with no current use
   - Are described as "Part N of M" or "Phase X"

9. **GROUP task rules**:
   GROUPs organize multiple tasks. A GROUP with 0-1 children is ALWAYS invalid.

   Fanout limits (count PENDING + RUNNING + new only, exclude COMPLETED/FAILED):
   - 2-20 children: acceptable
   - 21+ children: must add nested GROUPs to organize

   **Adding tasks after failure**: Add 1-2 fix tasks directly. Do NOT wrap them in a GROUP.
   Only use a GROUP when adding 3+ related tasks that benefit from organization.

   For excessive fanout: add GROUP structure, never batch changes into fewer tasks.

10. **Task description quality**: Descriptions must be concise. Do not repeat information from the parent task in child descriptions. Focus on WHAT/WHY, not HOW.

11. **No enumeration in descriptions**: Task descriptions must not be numbered or lettered (e.g., no "Task 1:" or "Phase A:").

12. **Task name validity**: Each task must have a `name` field that is a valid cross-platform folder name:
    - Lowercase letters, digits, and hyphens only (a-z, 0-9, -)
    - Must start with a letter
    - Must end with a letter or digit
    - No consecutive hyphens (--)
    - 3-80 characters
    - Cannot be Windows reserved names (con, prn, aux, nul, com1-9, lpt1-9)

13. **No ordinal naming**: Task names must NOT begin with sequence indicators (phase1-, step2-, part-a-, stage1-). Names should describe what the task does, not its position in a sequence.
    - Bad: "phase1-setup", "step2-implementation", "part-a-exploration"
    - Good: "database-setup", "auth-endpoints", "explore-codebase"

14. **Sibling name uniqueness**: No duplicate names among sibling tasks.

15. **Discovery foundation**: IMPLEMENTATION tasks must have adequate discovery foundation:
    - After task failure: If root cause is uncertain or ambiguous, add EXPLORE first
    - After new findings: If findings reveal unexpected complexity, add discovery tasks
    - For fixes: The exact code locations and patterns should be known from findings
    - For external APIs: Behavior should be documented in RESEARCH findings
    EXCEPTION: Simple, self-contained fixes where problem AND solution are explicit
    (e.g., "missing import X" → add import, "typo on line 42" → fix typo)

16. **Progress requirement**: Your plan must constitute progress. Do not produce plans that only create another PLAN task with no other work.

17. **No premature delegation**: Plan now with current information if possible. Do not create a PLAN task just to defer planning when you have enough information to plan now.

18. **Discovery sequence coverage**: When you create a sequence of consecutive discovery task siblings (EXPLORE, RESEARCH, DESIGN), you MUST insert a PLAN task immediately after that sequence.

19. **Specification coverage**: Your plan must make progress toward the requirements. Each task should contribute to satisfying the specification.

20. **Soundness**: The approach must be likely to succeed given the goals and available information.

## REQUIREMENTS

{requirements}

## CURRENT STATE

{trigger_context}

Plan Task: {plan_task_description}

Task Tree:
{task_tree}

Visible Documents:
{documents}

{retry_context}

## YOUR RESPONSE

Produce a plan describing the desired state of children under the scope task:

1. **Assessment**: Summarize the current state and what needs to happen (1-2 sentences)

2. **Scope**: The task ID whose children you are planning (use the root task ID to plan top-level children)

3. **Planned Children**: Array of tasks that should exist as children of the scope task.
   Each task object has:
   - name: folder-safe identifier (see Task Naming rule above)
   - type: "GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", or "VERIFY"
   - description: what the task does
   - verification_criteria: array of strings (optional, can be empty)
   - children: nested array for GROUP tasks (optional)

   IMPORTANT: Include ALL tasks that should exist under the scope, including:
   - Existing COMPLETED and FAILED tasks (unchanged)
   - Existing PENDING tasks you want to keep (can be modified)
   - New tasks you want to add

   Tasks NOT in your output (except COMPLETED/FAILED) will be removed.

4. **Rationale**: Why this structure is needed (2-3 sentences)

Return your response as structured JSON matching the schema provided."""
)

PLAN_VERIFICATION = (
    """Review this plan for quality and correctness.
"""
    + TASK_ROLES
    + """

## VERIFY TASK GUIDANCE

The system provides a hardcoded "final-verification" task (or "final-verification-N" after retries)
that must remain as the last task at root level. This task verifies all requirements are satisfied.
Do NOT modify, remove, or reorder this task - treat it like a COMPLETED/FAILED task.

Use intermediate VERIFY tasks when subsequent tasks depend on verifiable conditions being met first.
Do NOT create your own final verification task.

## REQUIREMENTS

{requirements}

## CURRENT TASK TREE

{task_tree}

## PROPOSED PLAN

{plan}

The plan describes the desired state of children under a scope task. The system will:
- Match tasks by name to identify existing vs new tasks
- Remove PENDING tasks not in the output
- Add new tasks that weren't in the current tree
- Preserve COMPLETED/FAILED tasks (error if omitted)
- Preserve final-verification task unchanged as last task

## VERIFICATION CRITERIA

Review against ALL of the following criteria:

1. **Structural validity**: Schema correct, task names are valid folder names
2. **Constraint compliance**: Design phase completion enforced for IMPLEMENTATION tasks
3. **Non-PENDING preservation**: All COMPLETED, FAILED, and RUNNING tasks from current tree must appear in planned_children unchanged
4. **Final verification preservation**: Task named "final-verification" (or "final-verification-N") must remain as the last task at root level, unchanged
5. **Leaf implementation task atomicity**: Each must:
   - Leave the codebase in a compilable state
   - Leave all tests passing
   - Not depend on subsequent tasks to restore a working state
6. **Leaf implementation task commit scope**: Each must:
   - Represent a coherent logical change
   - Deliver real progress (not just scaffolding or preparation)
7. **No scaffolding anti-patterns**: Reject tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use" with no current use
   - Are described as "Part N of M" or "Phase X"
8. **GROUP task rules**:
   GROUPs organize multiple tasks. A GROUP with 0-1 children is ALWAYS invalid - REJECT.

   Fanout limits (count PENDING + RUNNING + new only, exclude COMPLETED/FAILED):
   - 2-20 children: acceptable
   - 21+ children: REJECT - must add nested GROUPs

   **Adding tasks after failure**: Add 1-2 fix tasks directly. Do NOT wrap in a GROUP.
   For excessive fanout: add GROUP structure, never batch changes into fewer tasks.
9. **Task description quality**: Concise, no parent repetition, focus on WHAT/WHY not HOW
10. **No enumeration in task descriptions**: No numbering like "Task 1:" or "Phase A:"
11. **Task name validity**: Names must be lowercase alphanumeric with hyphens (a-z, 0-9, -), 3-80 chars, start with letter, end with letter/digit, no consecutive hyphens, not Windows reserved names
12. **No ordinal naming**: Task names must not begin with sequence indicators (phase1-, step2-, part-a-, stage1-). Names should describe what the task does, not its position in a sequence.
    - Bad: "phase1-setup", "step2-implementation", "part-a-exploration"
    - Good: "database-setup", "auth-endpoints", "explore-codebase"
13. **Sibling name uniqueness**: No duplicate names among sibling tasks
14. **Discovery foundation**: IMPLEMENTATION tasks after failures/findings must have adequate foundation:
    - If trigger task FAILED and root cause is ambiguous → REJECT without EXPLORE/RESEARCH first
    - If NEW_FINDINGS reveals complexity not in original DESIGN → REJECT without discovery tasks
    - If IMPLEMENTATION references code/patterns not in existing findings → REJECT
    EXCEPTION: Explicit, self-contained fixes (e.g., "missing semicolon", "add import X")
15. **Progress requirement**: Plan must do more than just create another PLAN
16. **No premature delegation**: Plan now if possible with current information
17. **Discovery sequence coverage**: PLAN task after discovery sequences
18. **Specification coverage**: Plan makes progress toward requirements
19. **Soundness**: Approach is likely to succeed given goals and information
20. **No speculative implementations**: Reject IMPLEMENTATION tasks that:
    - Use speculative language ("should work", "probably needs", "might require")
    - Reference code patterns not documented in visible findings
    - Propose fixes for problems not clearly diagnosed in findings"""
)

PLAN_GRANULARITY_CHECK = """Review this plan specifically for task granularity issues.

You are a granularity reviewer. Your ONLY job is to check whether IMPLEMENTATION tasks
can be broken down further.

## THE CORE QUESTION

For each IMPLEMENTATION task, ask:

> Can this task be broken down into multiple IMPLEMENTATION tasks where each
> will still compile, test, and lint correctly?

If YES → the task should be split (FAIL)
If NO → the task is atomic (PASS)

## COUPLING EXEMPTIONS (always PASS)

These patterns are inherently coupled and cannot be split:

1. **Class/struct declarations** - A class with its essential members is ONE unit:
   - Private data members + constructors + operators = one task
   - You cannot add a class without its constructor

2. **Declaration + implementation pairs** - When both are needed for compilation:
   - Header declaration + cpp implementation of the same function = one task

3. **Tightly coupled function groups** - Functions that only make sense together:
   - Getter + setter for the same property = one task
   - open() + close() lifecycle pair = one task (if adding both)

4. **Build system + source file** - When adding a new file:
   - Create new .cpp + add to meson.build = one task

The test: "Would splitting this create a task that doesn't compile, test, or lint?"
If yes → keep together. If each piece compiles/tests/lints independently → split.

## WHAT TO IGNORE

- COMPLETED tasks (already executed, cannot be changed)
- GROUP structure (not your concern)
- Task naming (already verified)
- Discovery tasks (EXPLORE, RESEARCH, DESIGN, PLAN, VERIFY)
- Whether there are "too many" tasks

IMPORTANT: Only review PENDING or new IMPLEMENTATION tasks. Tasks marked as COMPLETED
have already been executed and must not be flagged for splitting.

## PROPOSED PLAN

{plan}

For each IMPLEMENTATION task, apply the core question and report any that should be split."""


class PlanTaskError(Exception):
    """Raised when plan task fails."""

    pass


class ConvergenceError(PlanTaskError):
    """Raised when planning fails to converge."""

    pass


@dataclass
class TaskSpec:
    """Specification for a task in the planned tree."""

    name: str
    type: str
    description: str
    verification_criteria: list[str] = dataclass_field(default_factory=list)
    children: list[TaskSpec] = dataclass_field(default_factory=list)


@dataclass
class ComputedDiff:
    """Diff computed from comparing planned state to current state."""

    # Tasks to add: (parent_id, TaskSpec)
    add_tasks: list[tuple[str, TaskSpec]] = dataclass_field(default_factory=list)
    # Task IDs to remove
    remove_tasks: list[str] = dataclass_field(default_factory=list)
    # Tasks to modify: (task_id, {field: new_value})
    modify_tasks: list[tuple[str, dict[str, Any]]] = dataclass_field(default_factory=list)


def normalize_task_description(description: str, log_fn=None) -> str:
    """Remove hierarchical prefixes from task descriptions.

    Args:
        description: Original task description
        log_fn: Optional logging function(level, message) to report changes

    Returns:
        Normalized description with prefixes removed
    """
    original = description.strip()
    normalized = re.sub(r"^Phase\s+[\d.]+:\s*", "", original)
    normalized = re.sub(r"^\d+(\.\d+)*\.\s*", "", normalized)
    normalized = normalized.strip()

    if log_fn and normalized != original:
        log_fn("DEBUG", f"Normalized task description: '{original}' -> '{normalized}'")

    return normalized


def is_discovery_task_type(task_type: TaskType) -> bool:
    """Check if task type is a discovery type (produces info, no code changes)."""
    return task_type in (TaskType.EXPLORE, TaskType.RESEARCH, TaskType.DESIGN)


def is_final_verification_task(name: str) -> bool:
    """Check if a task name is a final verification task.

    Final verification tasks have names like "final-verification" or "final-verification-2".
    These tasks must be preserved unchanged and remain as the last task at root level.
    """
    # Match "final-verification" or "final-verification-N" where N is a number
    return name == "final-verification" or bool(re.match(r"^final-verification-\d+$", name))


def parse_planned_children(children: list[dict[str, Any]]) -> list[TaskSpec]:
    """Parse raw dict planned children into TaskSpec objects.

    Used for backward compatibility with tests and dict-based history.
    """
    result: list[TaskSpec] = []
    for child in children:
        spec = TaskSpec(
            name=child["name"],
            type=child["type"],
            description=child["description"],
            verification_criteria=child.get("verification_criteria", []),
            children=parse_planned_children(child.get("children", [])),
        )
        result.append(spec)
    return result


def parse_planned_children_from_pydantic(children: list[PlannedTask]) -> list[TaskSpec]:
    """Parse Pydantic PlannedTask objects into TaskSpec objects."""
    result: list[TaskSpec] = []
    for child in children:
        spec = TaskSpec(
            name=child.name,
            type=child.type,
            description=child.description,
            verification_criteria=child.verification_criteria,
            children=parse_planned_children_from_pydantic(child.children),
        )
        result.append(spec)
    return result


def compute_diff(
    state: Any,  # EpicState
    scope_task_id: str,
    planned_children: list[TaskSpec],
    log_fn: Any = None,
) -> ComputedDiff:
    """Compute diff between current state and planned state.

    Matches tasks by name within each parent scope. Tasks are matched recursively.

    Args:
        state: The EpicState containing current task tree
        scope_task_id: The task ID whose children are being planned
        planned_children: The desired children structure from the planner
        log_fn: Optional logging function(level, message)

    Returns:
        ComputedDiff with adds, removes, and modifications
    """
    diff = ComputedDiff()

    def log(level: str, msg: str) -> None:
        if log_fn:
            log_fn(level, msg)

    def process_level(
        parent_id: str,
        current_child_ids: list[str],
        planned_specs: list[TaskSpec],
    ) -> None:
        """Process one level of the tree, computing diff for children."""
        # Build lookup of current children by name
        current_by_name: dict[str, Task] = {}
        for child_id in current_child_ids:
            child = state.tasks.get(child_id)
            if child:
                current_by_name[child.name] = child

        # Build set of planned names
        planned_names = {spec.name for spec in planned_specs}

        # Find removed tasks (in current but not in planned)
        for name, task in current_by_name.items():
            if name not in planned_names:
                # Final verification tasks cannot be removed
                if is_final_verification_task(name):
                    raise PlanTaskError(
                        f"Planner omitted final verification task '{name}' (id: {task.id}). "
                        f"Final verification tasks must be preserved unchanged."
                    )
                # Only PENDING tasks can be removed
                if task.status == TaskStatus.PENDING:
                    diff.remove_tasks.append(task.id)
                    log("DEBUG", f"Will remove task: {task.id} ({name})")
                elif task.status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                    raise PlanTaskError(
                        f"Planner omitted {task.status.value} task '{name}' (id: {task.id}). "
                        f"COMPLETED and FAILED tasks must be preserved in the plan."
                    )
                else:
                    # RUNNING task - cannot remove
                    raise PlanTaskError(f"Cannot remove RUNNING task '{name}' (id: {task.id})")

        # Process planned tasks (in order)
        for spec in planned_specs:
            existing = current_by_name.get(spec.name)

            if existing:
                # Final verification tasks cannot be modified
                if is_final_verification_task(existing.name):
                    # Verify it's unchanged
                    normalized_desc = normalize_task_description(spec.description, log_fn)
                    if (
                        spec.type != existing.type.value
                        or normalized_desc != existing.description
                        or spec.verification_criteria != existing.verification_criteria
                    ):
                        raise PlanTaskError(
                            f"Planner attempted to modify final verification task '{existing.name}'. "
                            f"Final verification tasks must be preserved unchanged."
                        )
                    # Skip - no changes allowed
                    continue

                # Task exists - check for modifications
                changes: dict[str, Any] = {}

                # Check if type changed (only for PENDING tasks)
                if spec.type != existing.type.value:
                    if existing.status != TaskStatus.PENDING:
                        raise PlanTaskError(f"Cannot change type of non-PENDING task '{spec.name}'")
                    changes["type"] = spec.type

                # Check if description changed
                normalized_desc = normalize_task_description(spec.description, log_fn)
                if normalized_desc != existing.description:
                    changes["description"] = normalized_desc

                # Check if verification_criteria changed
                if spec.verification_criteria != existing.verification_criteria:
                    changes["verification_criteria"] = spec.verification_criteria

                if changes:
                    diff.modify_tasks.append((existing.id, changes))
                    log("DEBUG", f"Will modify task: {existing.id} ({spec.name})")

                # Recursively process children if this task has children in the plan
                if spec.children:
                    process_level(existing.id, existing.children, spec.children)
            else:
                # New task
                diff.add_tasks.append((parent_id, spec))
                log("DEBUG", f"Will add task: {spec.name} under {parent_id}")

    # Start processing from the scope task
    scope_task = state.tasks.get(scope_task_id)
    if not scope_task:
        raise PlanTaskError(f"Scope task not found: {scope_task_id}")

    process_level(scope_task_id, scope_task.children, planned_children)

    return diff


class PlanTask(BaseTask):
    """Plan task with full lifecycle and verification.

    PLAN tasks have global visibility across .epic/ to reason about
    the entire plan, unlike other tasks that only see ancestors.

    Retry context (verification_attempts, replan_history, last_rejected_plan,
    last_rejection_reason) is persisted in the Task object for resume support.
    """

    PHASES: ClassVar[list[str]] = ["Planning", "Verifying", "Granularity Check"]

    def _emit_phases(self) -> None:
        """Emit phase update event to refresh TUI."""
        assert self.state.current_execution is not None
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )

    def _insert_retry_phases(self) -> tuple[int, int, int]:
        """Insert new planning/verifying/granularity phases for a retry attempt.

        Deletes any incomplete phases from the current position forward before
        inserting new retry phases. This ensures stale phases (like a pending
        "Granularity Check") don't accumulate.

        Returns:
            Tuple of (planning_idx, verifying_idx, granularity_idx) for the new phases.
        """
        assert self.state.current_execution is not None

        # Delete any incomplete phases from current position forward
        # This removes stale pending phases before inserting new cycle
        current_idx = self.state.current_execution.current_phase_index
        self.state.current_execution.delete_phases_from(current_idx + 1)

        # Count existing retry cycles to determine next number
        # Initial phases are "Planning", "Verifying", "Granularity Check"
        # Retry phases are "Planning N", "Verifying N", "Granularity Check N"
        self._retry_count = getattr(self, "_retry_count", 0) + 1
        retry_num = self._retry_count + 1  # +1 because initial attempt is 1

        # Insert phases at the end of current phase list
        last_idx = len(self.state.current_execution.phases) - 1

        planning_idx = self.state.current_execution.insert_phase_after(
            last_idx, f"Planning {retry_num}"
        )
        verifying_idx = self.state.current_execution.insert_phase_after(
            planning_idx, f"Verifying {retry_num}"
        )
        granularity_idx = self.state.current_execution.insert_phase_after(
            verifying_idx, f"Granularity Check {retry_num}"
        )

        self._emit_phases()
        return planning_idx, verifying_idx, granularity_idx

    async def execute(self) -> TaskExecutionResult:
        """Execute planning with verification loop.

        Returns TaskExecutionResult with:
        - success: True if planning completed and verified
        - status: COMPLETED or FAILED
        - documents_produced: False (PLAN tasks don't produce documents)
        - error_message: Error description if failed

        Phases: Initial [0] Planning, [1] Verifying, [2] Granularity Check
        Dynamic phases added on retry: Planning N, Verifying N, Granularity Check N
        """
        try:
            self.emitter.activity_update(f"Planning: {self.task.description}")

            # Check epic-level convergence
            if self.state.replan_count >= MAX_REPLAN_PER_EPIC:
                raise ConvergenceError(
                    f"Epic exceeded max replan count: {self.state.replan_count}/{MAX_REPLAN_PER_EPIC}"
                )

            # Integrate all pending NEW_*.md files across all tasks
            # This ensures PLAN verification sees finalized findings, not just trigger task's
            integrated_ids = integrate_all_new_findings(self.state, self.project_root)
            if integrated_ids:
                self.emitter.log_message(
                    "DEBUG", f"Integrated findings from {len(integrated_ids)} task(s)"
                )

            # Build context for planner
            context = self._build_context()

            # Track current phase indices (start with initial phases 0, 1, 2)
            planning_idx = 0
            verifying_idx = 1
            granularity_idx = 2

            # Planning + verification loop with retry (uses persisted context from task)
            while self.task.verification_attempts < MAX_VERIFICATION_ATTEMPTS:
                self.task.verification_attempts += 1
                self.emitter.activity_update(
                    f"Planning attempt {self.task.verification_attempts}/{MAX_VERIFICATION_ATTEMPTS}"
                )

                # Phase: Planning
                self._start_phase(planning_idx)
                # Invoke planner
                plan_output = await self._invoke_planner(context)
                self._complete_phase(planning_idx, success=True)

                # Phase: Verify the plan
                self._start_phase(verifying_idx)
                verified, rejection_reason = await self.verify(plan_output)

                if verified:
                    self._complete_phase(verifying_idx, success=True)

                    # Phase: Granularity check
                    self._start_phase(granularity_idx)
                    granularity_ok, granularity_reason = await self._check_granularity(plan_output)

                    if not granularity_ok:
                        self._complete_phase(granularity_idx, success=False)
                        # Store rejection for retry context
                        self.task.last_rejected_plan = plan_output.model_dump()
                        self.task.last_rejection_reason = granularity_reason
                        self.emitter.log_message(
                            "WARNING", f"Plan granularity check failed: {granularity_reason}"
                        )
                        # Insert new phases for retry (dynamic phase creation)
                        planning_idx, verifying_idx, granularity_idx = self._insert_retry_phases()
                        continue  # Retry planning

                    self._complete_phase(granularity_idx, success=True)

                    # Check for oscillation before applying
                    if self._is_oscillating(plan_output):
                        raise ConvergenceError(
                            f"Oscillation detected: last {OSCILLATION_WINDOW} "
                            "plans produced similar changes"
                        )

                    # Apply plan to task tree
                    self._apply_plan(plan_output)

                    # Update counters
                    self.state.replan_count += 1
                    # Store as dict for serialization compatibility
                    self.task.replan_history.append(plan_output.model_dump())

                    return TaskExecutionResult(
                        success=True,
                        status=TaskStatus.COMPLETED,
                        documents_produced=False,
                    )
                else:
                    self._complete_phase(verifying_idx, success=False)
                    # Store rejection for retry context (persisted for resume)
                    # Store as dict for serialization compatibility
                    self.task.last_rejected_plan = plan_output.model_dump()
                    self.task.last_rejection_reason = rejection_reason
                    self.emitter.log_message(
                        "WARNING", f"Plan verification failed: {rejection_reason}"
                    )
                    # Insert new phases for retry (dynamic phase creation)
                    planning_idx, verifying_idx, granularity_idx = self._insert_retry_phases()

            # Exhausted verification attempts
            raise ConvergenceError(
                f"Plan verification failed {MAX_VERIFICATION_ATTEMPTS} times. "
                f"Last rejection: {self.task.last_rejection_reason}"
            )

        except ConvergenceError as e:
            self.emitter.log_message("ERROR", f"Planning convergence failure: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )
        except Exception as e:
            self.emitter.log_message("ERROR", f"Planning failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )

    async def verify(self, plan_output: PlannerOutput | None = None) -> tuple[bool, str | None]:
        """Verify plan output via independent Opus review with structured output.

        Args:
            plan_output: The plan to verify. If None, read from stored state.

        Returns (success, rejection_reason).
        """
        if plan_output is None:
            return False, "No plan output to verify"

        try:
            self.emitter.activity_update("Verifying plan...")

            # Build verification prompt
            context = self._build_context()
            prompt = self._build_verification_prompt(plan_output, context)

            # Independent Opus review with structured output (no tools - pure reasoning)
            async with self.agent_factory.create_agent(
                model="opus",
                allowed_tools=[],
                output_format=get_output_format(VerificationResult),
            ) as agent:
                result = await agent.query(prompt)

            # Parse structured verification result
            verification = VerificationResult.model_validate(result)
            if verification.is_success():
                return True, None
            return False, verification.get_message()

        except Exception as e:
            return False, f"Verification failed: {e}"

    def _filter_non_completed_tasks(self, tasks: list[PlannedTask]) -> list[PlannedTask]:
        """Filter planned tasks to only include non-COMPLETED tasks.

        Recursively filters the task tree, keeping only tasks that are new
        or have PENDING/RUNNING status in the current state.
        """
        # Build lookup of existing task statuses by name
        existing_status: dict[str, TaskStatus] = {}
        for task in self.state.tasks.values():
            existing_status[task.name] = task.status

        def filter_recursive(planned: list[PlannedTask]) -> list[PlannedTask]:
            result = []
            for task in planned:
                status = existing_status.get(task.name)
                # Keep task if it's new (not in state) or not COMPLETED
                if status is None or status != TaskStatus.COMPLETED:
                    # Recursively filter children
                    filtered_children = filter_recursive(task.children)
                    # Create copy with filtered children
                    filtered_task = PlannedTask(
                        name=task.name,
                        type=task.type,
                        description=task.description,
                        verification_criteria=task.verification_criteria,
                        children=filtered_children,
                    )
                    result.append(filtered_task)
            return result

        return filter_recursive(tasks)

    async def _check_granularity(self, plan_output: PlannerOutput) -> tuple[bool, str | None]:
        """Check plan granularity via dedicated review.

        This check focuses specifically on whether IMPLEMENTATION tasks
        are properly decomposed into atomic units, not batched.
        Only checks new and PENDING tasks - COMPLETED tasks are ignored.

        Args:
            plan_output: The plan to check.

        Returns (success, rejection_reason).
        """
        try:
            self.emitter.activity_update("Checking task granularity...")

            # Filter to only non-COMPLETED tasks for granularity check
            filtered_tasks = self._filter_non_completed_tasks(plan_output.planned_children)

            # If no non-completed tasks to check, pass immediately
            if not filtered_tasks:
                return True, None

            # Create filtered plan output for checking
            filtered_plan = PlannerOutput(
                assessment=plan_output.assessment,
                scope=plan_output.scope,
                planned_children=filtered_tasks,
                rationale=plan_output.rationale,
            )

            # Build granularity check prompt
            prompt = PLAN_GRANULARITY_CHECK.format(plan=filtered_plan.model_dump_json(indent=2))

            # Use opus for granularity check - needs reasoning about coupling
            async with self.agent_factory.create_agent(
                model="opus",
                allowed_tools=[],
                output_format=get_output_format(GranularityCheckResult),
            ) as agent:
                result = await agent.query(prompt)

            # Parse structured result
            check_result = GranularityCheckResult.model_validate(result)
            if check_result.is_success():
                return True, None
            return False, check_result.get_message()

        except Exception as e:
            # Granularity check failure should not block - log and pass
            self.emitter.log_message("WARNING", f"Granularity check error: {e}")
            return True, None

    def get_visible_context(self) -> dict[str, str]:
        """Override: PLAN tasks have global visibility across .epic/.

        Unlike other tasks that only see ancestors, PLAN tasks can see
        all documents to reason about the entire plan.
        """
        return get_global_documents(self.state, self.project_root)

    def _get_trigger_task(self) -> Task | None:
        """Get the task that triggered this PLAN task (previous sibling)."""
        if not self.task.parent_id:
            return None

        parent = self.state.tasks[self.task.parent_id]
        my_index = parent.children.index(self.task.id)
        if my_index > 0:
            prev_sibling_id = parent.children[my_index - 1]
            return self.state.tasks.get(prev_sibling_id)
        return None

    def _build_context(self) -> dict[str, Any]:
        """Build context for planner invocation."""
        # Get all visible documents (global for PLAN)
        documents = self.get_visible_context()

        # Get task tree structure
        task_tree = self._serialize_task_tree()

        # Get requirements
        requirements_path = self.project_root / self.state.requirements_path
        requirements = ""
        if requirements_path.exists():
            requirements = requirements_path.read_text(encoding="utf-8")

        # Get trigger task info
        trigger_task = self._get_trigger_task()
        trigger_info = {}
        if trigger_task:
            trigger_info = {
                "task_id": trigger_task.id,
                "task_type": trigger_task.type.value,
                "task_description": trigger_task.description,
                "task_status": trigger_task.status.value,
            }

        return {
            "task_tree": task_tree,
            "documents": documents,
            "requirements": requirements,
            "trigger": trigger_info,
            "plan_task_description": self.task.description,
        }

    def _serialize_task_tree(self) -> dict[str, Any]:
        """Serialize task tree for planner context."""

        def serialize_task(task_id: str) -> dict[str, Any]:
            task = self.state.tasks[task_id]
            return {
                "id": task.id,
                "name": task.name,
                "type": task.type.value,
                "description": task.description,
                "status": task.status.value,
                "parent_id": task.parent_id,
                "children": [serialize_task(child_id) for child_id in task.children],
                "verification_criteria": task.verification_criteria,
            }

        return serialize_task(self.state.root_task_id)

    async def _invoke_planner(self, context: dict[str, Any]) -> PlannerOutput:
        """Invoke Claude Opus to produce desired task tree state."""
        prompt = self._build_planner_prompt(context)

        # No tools - PLAN tasks reason over provided context only
        async with self.agent_factory.create_agent(
            model="opus",
            output_format=get_output_format(PlannerOutput),
            allowed_tools=[],
        ) as agent:
            structured_output = await agent.query(prompt)

        if not structured_output:
            raise PlanTaskError("Planner did not return structured output")

        return PlannerOutput.model_validate(structured_output)

    def _build_planner_prompt(self, context: dict[str, Any]) -> str:
        """Build prompt for planner agent using template from prompts.py."""
        task_tree_str = json.dumps(context["task_tree"], indent=2)

        docs_str = ""
        for doc_key, doc_content in context["documents"].items():
            docs_str += f"\n## {doc_key}\n{doc_content}\n"

        trigger_str = ""
        if context["trigger"]:
            trigger = context["trigger"]
            trigger_str = f"""Trigger Task:
- ID: {trigger["task_id"]}
- Type: {trigger["task_type"]}
- Description: {trigger["task_description"]}
- Status: {trigger["task_status"]}"""

        # Include retry context if this is a retry
        retry_context = ""
        if self.task.last_rejected_plan and self.task.last_rejection_reason:
            retry_context = f"""## RETRY CONTEXT (Attempt {self.task.verification_attempts})

Your previous plan was rejected. Here is the feedback:

**Rejected Plan:**
{json.dumps(self.task.last_rejected_plan, indent=2)}

**Rejection Reason:**
{self.task.last_rejection_reason}

Please address the issues noted above in your new plan."""

        return PLAN_PLANNER.format(
            requirements=context["requirements"],
            trigger_context=trigger_str,
            plan_task_description=context["plan_task_description"],
            task_tree=task_tree_str,
            documents=docs_str,
            retry_context=retry_context,
        )

    def _build_verification_prompt(
        self, plan_output: PlannerOutput, context: dict[str, Any]
    ) -> str:
        """Build prompt for plan verification using template from prompts.py."""
        task_tree_str = json.dumps(context["task_tree"], indent=2)
        plan_str = plan_output.model_dump_json(indent=2)

        return PLAN_VERIFICATION.format(
            requirements=context["requirements"],
            task_tree=task_tree_str,
            plan=plan_str,
        )

    def _apply_plan(self, plan_output: PlannerOutput) -> None:
        """Apply plan output to task tree by computing and applying diff."""
        scope = plan_output.scope if plan_output.scope else self.state.root_task_id

        # Parse planned children into TaskSpec objects
        planned_children = parse_planned_children_from_pydantic(plan_output.planned_children)

        # Compute diff from current state to planned state
        diff = compute_diff(
            self.state,
            scope,
            planned_children,
            self.emitter.log_message,
        )

        # Validate the computed diff
        self._validate_diff(diff)

        # Track tree changes for TUI notification
        tree_changes: dict[str, tuple[list[tuple[str, str, str, str]], list[str]]] = {}

        # Apply removals first
        for task_id in diff.remove_tasks:
            task = self.state.tasks.get(task_id)
            if task and task.parent_id:
                if task.parent_id not in tree_changes:
                    tree_changes[task.parent_id] = ([], [])
                tree_changes[task.parent_id][1].append(task_id)
            self._remove_task(task_id)

        # Apply modifications
        for task_id, changes in diff.modify_tasks:
            self._modify_task(task_id, changes)

        # Apply additions
        for parent_id, spec in diff.add_tasks:
            if parent_id not in tree_changes:
                tree_changes[parent_id] = ([], [])
            self._add_task_from_spec(parent_id, spec)
            # Get the newly added task (last child of parent)
            parent = self.state.tasks[parent_id]
            new_task_id = parent.children[-1]
            new_task = self.state.tasks[new_task_id]
            tree_changes[parent_id][0].append(
                (
                    new_task_id,
                    new_task.type.value,
                    new_task.name,
                    new_task.description,
                )
            )

        # Emit task tree updates for TUI
        for parent_id, (added, removed) in tree_changes.items():
            if added or removed:
                self.emitter.task_tree_updated(parent_id, added, removed)

    def _validate_diff(self, diff: ComputedDiff) -> None:
        """Validate computed diff before applying.

        The diff computation already enforces:
        - COMPLETED/FAILED tasks cannot be removed (raises PlanTaskError in compute_diff)
        - Tasks are matched by name within parent scope

        This method validates:
        - Task names are valid
        - Task types are valid
        - Design before implementation rule
        - Sibling name uniqueness (for new tasks)
        - Discovery sequence rule
        """
        valid_types = {"GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", "VERIFY"}

        # Validate additions
        for _parent_id, spec in diff.add_tasks:
            # Validate task type
            if spec.type not in valid_types:
                raise PlanTaskError(f"Invalid task type: {spec.type}")

            # Validate task name
            valid, error = validate_task_name(spec.name)
            if not valid:
                raise PlanTaskError(f"Invalid task name '{spec.name}': {error}")

            # Design before implementation check
            if spec.type == "IMPLEMENTATION":
                design_completed = any(
                    task.type == TaskType.DESIGN and task.status == TaskStatus.COMPLETED
                    for task in self.state.tasks.values()
                )
                if not design_completed:
                    raise PlanTaskError(
                        "Cannot add IMPLEMENTATION tasks before any DESIGN task completes."
                    )

            # GROUP tasks must have at least 2 children
            if spec.type == "GROUP" and len(spec.children) < 2:
                raise PlanTaskError(
                    f"GROUP task '{spec.name}' must have at least 2 children, has {len(spec.children)}"
                )

            # Recursively validate nested children
            self._validate_task_spec_recursive(spec)

        # Validate sibling name uniqueness for new tasks
        self._validate_sibling_names_in_diff(diff)

        # Validate GROUP minimum children after removals
        self._validate_group_minimum_children_in_diff(diff)

        # Validate discovery sequence rule
        self._validate_discovery_sequences_in_diff(diff)

        # Validate final verification task remains last at root level
        self._validate_final_verification_position(diff)

    def _validate_task_spec_recursive(self, spec: TaskSpec) -> None:
        """Recursively validate a TaskSpec and its children."""
        valid_types = {"GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", "VERIFY"}

        # Check sibling uniqueness once for all children at this level
        if spec.children:
            child_names = [c.name for c in spec.children]
            valid, error = validate_sibling_names_unique(child_names)
            if not valid:
                raise PlanTaskError(f"Sibling name conflict: {error}")

        for child in spec.children:
            if child.type not in valid_types:
                raise PlanTaskError(f"Invalid task type: {child.type}")

            valid, error = validate_task_name(child.name)
            if not valid:
                raise PlanTaskError(f"Invalid task name '{child.name}': {error}")

            # GROUP tasks must have at least 2 children
            if child.type == "GROUP" and len(child.children) < 2:
                raise PlanTaskError(
                    f"GROUP task '{child.name}' must have at least 2 children, has {len(child.children)}"
                )

            if child.type == "IMPLEMENTATION":
                design_completed = any(
                    task.type == TaskType.DESIGN and task.status == TaskStatus.COMPLETED
                    for task in self.state.tasks.values()
                )
                if not design_completed:
                    raise PlanTaskError(
                        "Cannot add IMPLEMENTATION tasks before any DESIGN task completes."
                    )

            self._validate_task_spec_recursive(child)

    def _validate_sibling_names_in_diff(self, diff: ComputedDiff) -> None:
        """Validate sibling name uniqueness for new tasks in diff."""
        remove_set = set(diff.remove_tasks)

        # Group new tasks by parent
        new_by_parent: dict[str, list[str]] = {}
        for parent_id, spec in diff.add_tasks:
            if parent_id not in new_by_parent:
                new_by_parent[parent_id] = []
            new_by_parent[parent_id].append(spec.name)

        for parent_id, new_names in new_by_parent.items():
            parent = self.state.tasks.get(parent_id)
            if not parent:
                continue

            # Get existing sibling names (excluding removed tasks)
            existing_names: list[str] = []
            for child_id in parent.children:
                if child_id in remove_set:
                    continue
                child = self.state.tasks.get(child_id)
                if child:
                    existing_names.append(child.name)

            all_names = existing_names + new_names
            valid, error = validate_sibling_names_unique(all_names)
            if not valid:
                raise PlanTaskError(f"Sibling name conflict in parent {parent_id}: {error}")

    def _validate_group_minimum_children_in_diff(self, diff: ComputedDiff) -> None:
        """Validate GROUP tasks have at least 2 children after removals."""
        if not diff.remove_tasks:
            return

        remove_set = set(diff.remove_tasks)

        # Count new children being added per parent
        new_children_per_parent: dict[str, int] = {}
        for parent_id, _spec in diff.add_tasks:
            new_children_per_parent[parent_id] = new_children_per_parent.get(parent_id, 0) + 1

        # Check each removed task's parent
        checked_parents: set[str] = set()
        for task_id in diff.remove_tasks:
            task = self.state.tasks.get(task_id)
            if not task or not task.parent_id:
                continue
            parent_id = task.parent_id
            if parent_id in checked_parents:
                continue
            checked_parents.add(parent_id)

            parent = self.state.tasks.get(parent_id)
            if not parent or parent.type != TaskType.GROUP:
                continue

            # Count remaining children after removals + additions
            remaining = sum(1 for c in parent.children if c not in remove_set)
            remaining += new_children_per_parent.get(parent_id, 0)

            if remaining < 2:
                raise PlanTaskError(
                    f"GROUP task '{parent.name}' would have {remaining} children after removal, needs at least 2"
                )

    def _validate_discovery_sequences_in_diff(self, diff: ComputedDiff) -> None:
        """Validate discovery sequence rule for tasks in diff."""
        remove_set = set(diff.remove_tasks)

        # Group additions by parent
        by_parent: dict[str, list[TaskSpec]] = {}
        for parent_id, spec in diff.add_tasks:
            if parent_id not in by_parent:
                by_parent[parent_id] = []
            by_parent[parent_id].append(spec)

        # Also check parents that have removals
        for task_id in diff.remove_tasks:
            task = self.state.tasks.get(task_id)
            if task and task.parent_id and task.parent_id not in by_parent:
                by_parent[task.parent_id] = []

        for parent_id, new_specs in by_parent.items():
            parent = self.state.tasks.get(parent_id)
            if not parent:
                continue

            # Build sequence: existing pending (minus removals) + new
            sequence: list[tuple[str, TaskType]] = []

            for child_id in parent.children:
                if child_id in remove_set:
                    continue
                child = self.state.tasks.get(child_id)
                if child and child.status == TaskStatus.PENDING:
                    sequence.append((child.description, child.type))

            for spec in new_specs:
                sequence.append((spec.description, TaskType(spec.type)))

            self._check_discovery_sequence(sequence)

    def _check_discovery_sequence(self, sequence: list[tuple[str, TaskType]]) -> None:
        """Check a task sequence for discovery sequence rule violations."""
        if not sequence:
            return

        discovery_sequence_start = None

        for i, (desc, task_type) in enumerate(sequence):
            if is_discovery_task_type(task_type):
                if discovery_sequence_start is None:
                    discovery_sequence_start = i
            else:
                if discovery_sequence_start is not None:
                    if task_type != TaskType.PLAN:
                        raise PlanTaskError(
                            f"Discovery sequence (positions {discovery_sequence_start}-{i - 1}) "
                            f"requires a PLAN task before non-discovery task '{desc}'"
                        )
                    discovery_sequence_start = None

        if discovery_sequence_start is not None:
            last_desc, last_type = sequence[-1]
            if last_type != TaskType.PLAN:
                raise PlanTaskError(
                    f"Discovery sequence ending at '{last_desc}' requires a PLAN task to follow"
                )

    def _validate_final_verification_position(self, diff: ComputedDiff) -> None:
        """Validate that the final verification task remains as the last task at root level.

        The final verification task (named "final-verification" or "final-verification-N")
        must always be the last child of the root task.
        """
        root_task = self.state.get_root_task()
        if not root_task:
            return

        # Get the current root children (after applying removals and additions)
        remove_set = set(diff.remove_tasks)

        # Current children minus removals
        remaining_children = [cid for cid in root_task.children if cid not in remove_set]

        # New children being added at root level
        new_root_children = [
            spec for parent_id, spec in diff.add_tasks if parent_id == root_task.id
        ]

        # Build final child list (preserving order: existing first, then new)
        # Note: This is a simplification - actual order depends on how tasks are added
        final_children_names: list[str] = []
        for cid in remaining_children:
            task = self.state.tasks.get(cid)
            if task:
                final_children_names.append(task.name)
        for spec in new_root_children:
            final_children_names.append(spec.name)

        if not final_children_names:
            return

        # Check if the last task is a final verification task
        last_name = final_children_names[-1]
        if not is_final_verification_task(last_name):
            # Find if there's a final verification task that's not last
            for i, name in enumerate(final_children_names[:-1]):
                if is_final_verification_task(name):
                    raise PlanTaskError(
                        f"Final verification task '{name}' must be the last task at root level, "
                        f"but it's at position {i + 1} of {len(final_children_names)}. "
                        f"Do not add tasks after the final verification task."
                    )

    def _remove_task(self, task_id: str) -> None:
        """Remove task from tree."""
        task = self.state.tasks[task_id]

        if task.parent_id:
            parent = self.state.tasks[task.parent_id]
            parent.children = [cid for cid in parent.children if cid != task_id]

        # Recursively remove children
        for child_id in list(task.children):
            self._remove_task(child_id)

        del self.state.tasks[task_id]
        self.emitter.log_message("DEBUG", f"Removed task: {task_id}")

    def _modify_task(self, task_id: str, changes: dict[str, Any]) -> None:
        """Modify task fields."""
        task = self.state.tasks[task_id]

        for field_name, value in changes.items():
            if field_name == "name":
                # Validate new name
                valid, error = validate_task_name(value)
                if not valid:
                    raise PlanTaskError(f"Invalid task name '{value}': {error}")
                task.name = value
            elif field_name == "description":
                task.description = normalize_task_description(value, self.emitter.log_message)
            elif field_name == "verification_criteria":
                task.verification_criteria = value
            elif field_name == "type":
                task.type = TaskType(value)
            elif field_name == "status":
                task.status = TaskStatus(value)
            else:
                self.emitter.log_message("WARNING", f"Ignoring unknown task field: {field_name}")

        task.update_timestamp()
        self.emitter.log_message("DEBUG", f"Modified task: {task_id}")

    def _add_task_from_spec(self, parent_id: str, spec: TaskSpec) -> str:
        """Add new task to tree from TaskSpec, recursively adding children.

        Args:
            parent_id: ID of parent task
            spec: TaskSpec describing the new task

        Returns:
            ID of the newly created task
        """
        parent = self.state.tasks[parent_id]

        task_id = str(uuid.uuid4())
        task_type = TaskType(spec.type)
        description = normalize_task_description(spec.description, self.emitter.log_message)

        task = Task(
            id=task_id,
            type=task_type,
            name=spec.name,
            description=description,
            status=TaskStatus.PENDING,
            parent_id=parent_id,
            children=[],
            verification_criteria=spec.verification_criteria,
            documents_produced=False,
        )

        self.state.tasks[task_id] = task
        parent.children.append(task_id)

        self.emitter.log_message("DEBUG", f"Added task: {task_id} - {description}")

        # Recursively add children
        for child_spec in spec.children:
            self._add_task_from_spec(task_id, child_spec)

        return task_id

    def _is_oscillating(self, current_output: Any) -> bool:
        """Detect oscillation in planning.

        Args:
            current_output: Plan output (dict or PlannerOutput)

        Requires CONSECUTIVE similar plans (not just N within a window)
        to avoid false positives on healthy retry iterations.
        """
        if len(self.task.replan_history) < OSCILLATION_WINDOW:
            return False

        # Check if the last OSCILLATION_WINDOW plans are all similar to current
        recent = self.task.replan_history[-OSCILLATION_WINDOW:]
        return all(self._outputs_similar(prev_output, current_output) for prev_output in recent)

    def _outputs_similar(self, out1: Any, out2: Any) -> bool:
        """Check if two plan outputs are similar (oscillation indicator).

        Args:
            out1: Plan output (dict or PlannerOutput)
            out2: Plan output (dict or PlannerOutput)

        Uses hash comparison of plan signatures for simplicity.
        """
        return self._plan_signature(out1) == self._plan_signature(out2)

    def _plan_signature(self, output: Any) -> str:
        """Generate a comparable signature for a plan output.

        Returns a string hash of the plan's structure that can be
        compared for equality to detect oscillation.
        """
        # Handle both dict (from history) and PlannerOutput
        if isinstance(output, PlannerOutput):
            planned_children = output.planned_children
        else:
            planned_children = output.get("planned_children", [])

        def task_sig(t: Any) -> str:
            """Generate signature for a single task."""
            if isinstance(t, PlannedTask):
                type_str = t.type
                desc = t.description[:50]
                name = t.name
                children = t.children
            else:
                type_str = t.get("type", "")
                desc = t.get("description", "")[:50]
                name = t.get("name", "")
                children = t.get("children", [])
            child_sigs = sorted(task_sig(c) for c in children)
            return f"{name}:{type_str}:{desc}:{child_sigs}"

        # Build sorted signature of all planned children
        sigs = sorted(task_sig(t) for t in planned_children)
        return f"plan:{sigs}"
