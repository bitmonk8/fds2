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

Epic has TWO verification mechanisms:

1. **Implicit Final Verification**: When all tasks complete, epic automatically verifies
   against the root task requirements. You do NOT need to create a final "verify everything"
   task - epic handles this automatically.

2. **Explicit VERIFY Tasks**: For intermediate checkpoints, use VERIFY tasks when you need
   to confirm specific conditions are met before proceeding. Examples:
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
- Do NOT use for final epic verification (implicit)

When NOT to use VERIFY:
- Do NOT create "verify complete migration" as the last task - epic does this automatically
- Do NOT use VERIFY for simple checks that IMPLEMENTATION tasks handle internally

## CRITICAL RULES

These 19 rules are used verbatim by the plan reviewer. Violating any will cause rejection.

1. **Structural validity**: Schema must be correct. All task names must be valid folder names.

2. **Design before implementation**: IMPLEMENTATION tasks can ONLY be added after at least one DESIGN task has completed. The flow must be: discovery -> DESIGN -> IMPLEMENTATION.

3. **Preserve non-PENDING tasks**: You MUST include all COMPLETED, FAILED, and RUNNING tasks in your output unchanged. These cannot be removed or reorganized. Note: The current PLAN task appears in the tree as RUNNING - you must include it.

4. **Leaf implementation task atomicity**: Each leaf IMPLEMENTATION task must:
   - Produce compilable, testable code
   - Leave the codebase in a working state (tests pass)
   - Be safely revertible without breaking unrelated functionality

5. **Leaf implementation task commit scope**: Each leaf IMPLEMENTATION task must:
   - Represent a coherent logical change
   - Deliver real progress (not just scaffolding or preparation)

6. **Task granularity**: Prefer smaller tasks. If a task can be split, it should be.
   - Simple atomic changes are valid: "rename function X", "move Y to new file", "add parameter to Z"
   - Each task must compile and pass tests
   - Smaller tasks are easier to review, debug, and revert
   - Do NOT batch multiple independent changes into one IMPLEMENTATION task

7. **No scaffolding anti-patterns**: Do NOT create tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use" with no current use
   - Are described as "Part N of M" or "Phase X"

8. **Non-leaf task fanout**: ~7 children is ideal. If you have ~20+ children, group them.
   - **GROUP minimum children**: GROUP tasks MUST have at least 2 children. A group of 1 is not a group.
   - **GROUPs preserve granularity**: Use GROUPs to organize many fine-grained tasks, NOT to justify batching multiple changes into fewer coarse tasks. 20 functions to convert = GROUP with 20 single-function tasks, not 4 tasks each converting 5 functions.

9. **Task description quality**: Descriptions must be concise. Do not repeat information from the parent task in child descriptions. Focus on WHAT/WHY, not HOW.

10. **No enumeration in descriptions**: Task descriptions must not be numbered or lettered (e.g., no "Task 1:" or "Phase A:").

11. **Task name validity**: Each task must have a `name` field that is a valid cross-platform folder name:
    - Lowercase letters, digits, and hyphens only (a-z, 0-9, -)
    - Must start with a letter
    - Must end with a letter or digit
    - No consecutive hyphens (--)
    - 3-80 characters
    - Cannot be Windows reserved names (con, prn, aux, nul, com1-9, lpt1-9)

12. **No ordinal naming**: Task names must NOT begin with sequence indicators (phase1-, step2-, part-a-, stage1-). Names should describe what the task does, not its position in a sequence.
    - Bad: "phase1-setup", "step2-implementation", "part-a-exploration"
    - Good: "database-setup", "auth-endpoints", "explore-codebase"

13. **Sibling name uniqueness**: No duplicate names among sibling tasks.

14. **Research/Explore coverage**: If exploration is needed to understand the codebase, create suitable EXPLORE or RESEARCH tasks.

15. **Progress requirement**: Your plan must constitute progress. Do not produce plans that only create another PLAN task with no other work.

16. **No premature delegation**: Plan now with current information if possible. Do not create a PLAN task just to defer planning when you have enough information to plan now.

17. **Discovery sequence coverage**: When you create a sequence of consecutive discovery task siblings (EXPLORE, RESEARCH, DESIGN), you MUST insert a PLAN task immediately after that sequence.

18. **Specification coverage**: Your plan must make progress toward the requirements. Each task should contribute to satisfying the specification.

19. **Soundness**: The approach must be likely to succeed given the goals and available information.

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

VERIFY tasks are for intermediate checkpoints, NOT final verification (epic handles that automatically).
Use VERIFY when subsequent tasks depend on verifiable conditions being met first.
Do NOT create "verify complete migration" as the last task.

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

## VERIFICATION CRITERIA

Review against ALL of the following criteria:

1. **Structural validity**: Schema correct, task names are valid folder names
2. **Constraint compliance**: Design phase completion enforced for IMPLEMENTATION tasks
3. **Non-PENDING preservation**: All COMPLETED, FAILED, and RUNNING tasks from current tree must appear in planned_children unchanged
4. **Leaf implementation task atomicity**: Each must:
   - Produce compilable, testable code
   - Leave the codebase in a working state (tests pass)
   - Be safely revertible without breaking unrelated functionality
5. **Leaf implementation task commit scope**: Each must:
   - Represent a coherent logical change
   - Deliver real progress (not just scaffolding or preparation)
6. **Task granularity (basic check)**: Tasks should be reasonably sized.
   - Detailed granularity analysis is done in a separate phase
   - Here, just flag obvious issues: tasks with 10+ items listed, or "all" language
7. **No scaffolding anti-patterns**: Reject tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use" with no current use
   - Are described as "Part N of M" or "Phase X"
8. **Non-leaf task fanout**: ~7 children is good, flag if ~20+ that could be grouped
   - **GROUP minimum children**: GROUP tasks must have at least 2 children - a group of 1 is not a group
9. **Task description quality**: Concise, no parent repetition, focus on WHAT/WHY not HOW
10. **No enumeration in task descriptions**: No numbering like "Task 1:" or "Phase A:"
11. **Task name validity**: Names must be lowercase alphanumeric with hyphens (a-z, 0-9, -), 3-80 chars, start with letter, end with letter/digit, no consecutive hyphens, not Windows reserved names
12. **No ordinal naming**: Task names must not begin with sequence indicators (phase1-, step2-, part-a-, stage1-). Names should describe what the task does, not its position in a sequence.
    - Bad: "phase1-setup", "step2-implementation", "part-a-exploration"
    - Good: "database-setup", "auth-endpoints", "explore-codebase"
13. **Sibling name uniqueness**: No duplicate names among sibling tasks
14. **Research/Explore coverage**: If exploration needed, suitable tasks exist
15. **Progress requirement**: Plan must do more than just create another PLAN
16. **No premature delegation**: Plan now if possible with current information
17. **Discovery sequence coverage**: PLAN task after discovery sequences
18. **Specification coverage**: Plan makes progress toward requirements
19. **Soundness**: Approach is likely to succeed given goals and information

Be strict but reasonable."""
)

PLAN_GRANULARITY_CHECK = """Review this plan specifically for task granularity issues.

You are a granularity reviewer. Your ONLY job is to check whether IMPLEMENTATION tasks
are properly decomposed into atomic units. Other aspects of the plan (structure, naming,
discovery sequences, etc.) have already been verified.

## WHAT TO CHECK

Focus exclusively on IMPLEMENTATION tasks. For each one, check:

1. **Batched Changes**: Does the task description list multiple independent changes?
   - Red flags: commas separating items, "and" joining items, numbered lists
   - Example BAD: "Convert foo, bar, baz to member functions"
   - Example GOOD: "Convert foo to member function"

2. **Broad Scope**: Does the task touch many unrelated things?
   - Red flags: "all", "every", "multiple", affecting many files for different reasons
   - Example BAD: "Update all cursor functions"
   - Example GOOD: "Convert cursor_pop to member function"

3. **Splittable Work**: Could the task be split into independent pieces that each compile?
   - If converting N functions and each could be done separately, it should be N tasks
   - If renaming N variables where each is independent, it should be N tasks

## GRANULARITY PRINCIPLE

**One logical change = One task**

A "logical change" is the smallest unit that:
- Compiles and passes tests on its own
- Makes sense as a standalone commit
- Can be reverted without affecting unrelated work

When in doubt, prefer MORE granular tasks. It's better to have 20 tiny tasks under a
GROUP than 5 medium tasks that bundle unrelated changes.

## COUPLING EXEMPTIONS (always PASS)

These patterns are inherently coupled and should NOT be flagged:

1. **Class/struct declarations** - A class with its essential members is ONE unit:
   - Private data members + constructors + operators = one task
   - Example GOOD: "Add db_handle class with private pointer, constructors, and comparison operators"
   - You cannot add a class without its constructor; you cannot add a private member without accessors

2. **Declaration + implementation pairs** - When both are needed for compilation:
   - Header declaration + cpp implementation of the same function = one task
   - Example GOOD: "Add foo() declaration to header and implement in cpp"

3. **Tightly coupled function groups** - Functions that only make sense together:
   - Getter + setter for the same property = one task
   - open() + close() lifecycle pair = one task (if adding both)
   - Example GOOD: "Add get_value and set_value methods for the config property"

4. **Build system + source file** - When adding a new file:
   - Create new .cpp + add to meson.build = one task
   - Example GOOD: "Create src/foo.cpp and add to meson.build"

The key question: "Would splitting this create a commit that doesn't compile or is useless on its own?"
If yes, keep together. If each piece is independently useful, split.

## WHEN TO PASS

- All IMPLEMENTATION tasks represent single atomic changes
- No task descriptions contain lists of independent items
- Tasks that mention multiple things do so because they're inherently coupled (see exemptions above)

## WHEN TO FAIL

- Any IMPLEMENTATION task bundles multiple independent changes
- A task could be split and the splits would each be valid commits
- Task descriptions use enumeration patterns (comma lists, "and", bullets)

## PROPOSED PLAN

{plan}

Review each IMPLEMENTATION task and report any granularity issues found."""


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

    async def execute(self) -> TaskExecutionResult:
        """Execute planning with verification loop.

        Returns TaskExecutionResult with:
        - success: True if planning completed and verified
        - status: COMPLETED or FAILED
        - documents_produced: False (PLAN tasks don't produce documents)
        - error_message: Error description if failed

        Phases: [0] Planning, [1] Verifying, [2] Granularity Check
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

            # Planning + verification loop with retry (uses persisted context from task)
            while self.task.verification_attempts < MAX_VERIFICATION_ATTEMPTS:
                self.task.verification_attempts += 1
                self.emitter.activity_update(
                    f"Planning attempt {self.task.verification_attempts}/{MAX_VERIFICATION_ATTEMPTS}"
                )

                # Phase 0: Planning
                self._start_phase(0)
                # Invoke planner
                plan_output = await self._invoke_planner(context)
                self._complete_phase(0, success=True)

                # Phase 1: Verify the plan
                self._start_phase(1)
                verified, rejection_reason = await self.verify(plan_output)

                if verified:
                    self._complete_phase(1, success=True)

                    # Phase 2: Granularity check
                    self._start_phase(2)
                    granularity_ok, granularity_reason = await self._check_granularity(plan_output)

                    if not granularity_ok:
                        self._complete_phase(2, success=False)
                        # Store rejection for retry context
                        self.task.last_rejected_plan = plan_output.model_dump()
                        self.task.last_rejection_reason = granularity_reason
                        self.emitter.log_message(
                            "WARNING", f"Plan granularity check failed: {granularity_reason}"
                        )
                        continue  # Retry planning

                    self._complete_phase(2, success=True)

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
                    self._complete_phase(1, success=False)
                    # Store rejection for retry context (persisted for resume)
                    # Store as dict for serialization compatibility
                    self.task.last_rejected_plan = plan_output.model_dump()
                    self.task.last_rejection_reason = rejection_reason
                    self.emitter.log_message(
                        "WARNING", f"Plan verification failed: {rejection_reason}"
                    )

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

    async def _check_granularity(self, plan_output: PlannerOutput) -> tuple[bool, str | None]:
        """Check plan granularity via dedicated review.

        This check focuses specifically on whether IMPLEMENTATION tasks
        are properly decomposed into atomic units, not batched.

        Args:
            plan_output: The plan to check.

        Returns (success, rejection_reason).
        """
        try:
            self.emitter.activity_update("Checking task granularity...")

            # Build granularity check prompt
            prompt = PLAN_GRANULARITY_CHECK.format(plan=plan_output.model_dump_json(indent=2))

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
