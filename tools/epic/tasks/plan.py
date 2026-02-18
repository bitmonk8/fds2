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
- Initial startup (after discovery sequence: RESEARCH, DESIGN)
- After IMPLEMENTATION records findings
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

from ..agent import Tools, query
from ..prompts import TASK_ROLES
from ..schemas import VerificationResult
from ..state import Task, TaskStatus, TaskType
from ..validation import validate_sibling_names_unique, validate_task_name
from .base import BaseTask, TaskExecutionResult

# --- Constants (moved from constants.py, only used here + tests) ---

MAX_VERIFICATION_ATTEMPTS = 10
MAX_REPLAN_PER_EPIC = 50
OSCILLATION_WINDOW = 3


# --- Schemas (single-use, co-located) ---


class TaskComplexity(BaseModel):
    """Planner-estimated complexity bounds for an IMPLEMENTATION task.

    Used by the implementation agent's circuit breaker to detect scope explosion.
    If actual diff stats exceed 3x these estimates, the task is rejected early
    and returned to the planner for re-scoping.
    """

    max_lines_modified: int = Field(description="Max lines expected to be changed")
    max_lines_added: int = Field(description="Max new lines expected")
    max_lines_deleted: int = Field(description="Max lines expected removed")


class PlannedTask(BaseModel):
    """A task in the planned task tree."""

    name: str = Field(description="Folder-safe task identifier")
    type: Literal["GROUP", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", "VERIFY"] = Field(
        description="Task type"
    )
    description: str = Field(description="What the task does")
    verification_criteria: list[str] = Field(default_factory=list)
    children: list[PlannedTask] = Field(default_factory=list)
    discovery_scope: str | None = Field(
        default=None,
        description="What to investigate (RESEARCH tasks only). Controls scope of discovery.",
    )
    complexity: TaskComplexity | None = Field(
        default=None,
        description=(
            "Estimated complexity bounds (IMPLEMENTATION tasks only). "
            "Used by circuit breaker to detect scope explosion."
        ),
    )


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
- RESEARCH: Gather information from the codebase and/or external sources. Has access to
  codebase tools (Read, Glob, Grep) and web tools (WebSearch, Perplexity). Uses
  discovery_scope field to define what to investigate. Records findings to DocumentStore.
- DESIGN: Synthesize findings into approach. Records design to DocumentStore.
- IMPLEMENTATION: Code changes. May record discoveries to DocumentStore.
- PLAN: Planning task (this task type). Produces task tree structure.
- VERIFY: Verification task. Runs build/lint/test and checks specific conditions.
  Produces verification report. Use for intermediate checkpoints.

Discovery Tasks: RESEARCH, DESIGN (produce information, no code changes)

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
- Runs the project's configured build, lint, and test commands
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

Add RESEARCH/DESIGN tasks when ANY of these conditions are true:

1. **Root cause unclear**: A task failed but the exact reason or fix is uncertain
2. **New findings revealed complexity**: IMPLEMENTATION produced findings suggesting
   the original design was incomplete or incorrect
3. **Code patterns unexplored**: Proposed fix involves code/patterns not covered by
   existing RESEARCH findings
4. **External dependencies unknown**: Fix requires third-party library/API knowledge
   not covered by existing RESEARCH findings
5. **Design invalidated**: New information contradicts assumptions in existing DESIGN

### Recovery Planning Pattern

After a task failure with findings:

1. **Analyze findings**: What do they tell us? Is the path forward clear?
2. **If path is clear**: Create focused IMPLEMENTATION task(s) to address the issue
3. **If path is unclear**: Create discovery sequence first:
   - RESEARCH with targeted discovery_scope for codebase or external investigation
   - DESIGN if approach needs rethinking
   - PLAN after discovery sequence (rule 18)

### Knowledge Gaps from Design Documents

Design documents may contain a "## Knowledge Gaps" section listing unresolved questions
identified by the Designer. When these gaps exist in the visible documents:

1. **Check for gaps**: Look for a "KNOWLEDGE GAPS FROM DESIGN DOCUMENTS" section in the
   visible documents. Each gap is extracted from a design document's Knowledge Gaps section.
2. **Create targeted tasks**: For each gap, create a RESEARCH task with a focused
   discovery_scope to resolve it. RESEARCH can investigate both codebase and external sources.
3. **Order matters**: Schedule these gap-resolving tasks BEFORE any IMPLEMENTATION tasks
   that depend on the answers. If the gap affects an implementation choice, the implementation
   task must come after the gap is resolved.
4. **Follow discovery sequence rule**: If you add RESEARCH tasks to resolve gaps,
   remember rule 18: insert a PLAN task after the discovery sequence.

### Anti-pattern: Guessing Fixes

DO NOT create IMPLEMENTATION tasks based on speculation. Signals you're guessing:
- Assuming what code looks like without RESEARCH findings covering it
- Guessing API behavior without RESEARCH findings documenting it
- Proposing architectural changes without DESIGN rationale
- Using phrases like "should work", "probably needs", "might require"

If uncertain, add discovery tasks first. Discovery is cheap; failed implementations are expensive.

## CRITICAL RULES

These 21 rules are used verbatim by the plan reviewer. Violating any will cause rejection.

1. **Structural validity**: Schema must be correct. All task names must be valid folder names.

2. **Design before implementation**: IMPLEMENTATION tasks can ONLY be added after at least one DESIGN task has completed. The flow must be: discovery -> DESIGN -> IMPLEMENTATION.

3. **Preserve non-PENDING tasks**: You MUST include all COMPLETED, FAILED, and RUNNING tasks in your output unchanged. These cannot be removed or reorganized. Note: The current PLAN task appears in the tree as RUNNING - you must include it. All new PENDING tasks must be placed after all existing COMPLETED and FAILED tasks in the child list. Non-pending tasks are fixed anchors — new work goes after them, never before.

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
   - Remove method/function + update its call sites = one task (single refactoring)

   The test for exemptions: Would splitting create a task that doesn't compile/test/lint?
   EXCEPTION: "Remove X + update callers" stays together even if technically splittable,
   because the call site updates only exist due to the removal - it's one semantic change.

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
    - Good: "database-setup", "auth-endpoints", "research"

14. **Sibling name uniqueness**: No duplicate names among sibling tasks.

15. **Discovery foundation**: IMPLEMENTATION tasks must have adequate discovery foundation:
    - After task failure: If root cause is uncertain or ambiguous, add RESEARCH first
    - After new findings: If findings reveal unexpected complexity, add discovery tasks
    - For fixes: The exact code locations and patterns should be known from findings
    - For external APIs: Behavior should be documented in RESEARCH findings
    EXCEPTION: Simple, self-contained fixes where problem AND solution are explicit
    (e.g., "missing import X" → add import, "typo on line 42" → fix typo)

16. **Progress requirement**: Your plan must constitute progress. Do not produce plans that only create another PLAN task with no other work.

17. **No premature delegation**: Plan now with current information if possible. Do not create a PLAN task just to defer planning when you have enough information to plan now.

18. **Discovery sequence coverage**: When you create a sequence of consecutive discovery task siblings (RESEARCH, DESIGN), you MUST insert a PLAN task immediately after that sequence.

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
   - type: "GROUP", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", or "VERIFY"
   - description: what the task does
   - verification_criteria: array of strings (optional, can be empty).
     Do NOT include "Build succeeds" or "Tests pass" as verification criteria on
     IMPLEMENTATION tasks — the orchestrator already gates on build/test success
     automatically. Verification criteria should focus on functional correctness
     that requires reading source files to verify.
   - children: nested array for GROUP tasks (optional)
   - discovery_scope: what to investigate (RESEARCH tasks only, optional). Be specific
     so the question generator can determine when coverage is sufficient.
   - complexity: estimated complexity bounds (IMPLEMENTATION tasks only, optional).
     Provide for every IMPLEMENTATION task. Contains:
     - max_lines_modified: max lines expected to be changed
     - max_lines_added: max new lines expected
     - max_lines_deleted: max lines expected removed
     Estimate conservatively. Round up by 50% if unsure. These estimates are used
     by a circuit breaker: if actual changes exceed 3x any estimate, the task is
     stopped early and returned to you for re-scoping.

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

## VISIBLE DOCUMENTS

{documents}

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

Note: Structural checks (task name validity, sibling uniqueness, non-PENDING preservation,
final-verification preservation) are enforced programmatically before this review.
Focus on semantic quality below.

## VERIFICATION CRITERIA

Review against ALL of the following criteria:

1. **Constraint compliance**: Design phase completion enforced for IMPLEMENTATION tasks
2. **Leaf implementation task atomicity**: Each must:
   - Leave the codebase in a compilable state
   - Leave all tests passing
   - Not depend on subsequent tasks to restore a working state
3. **Leaf implementation task commit scope**: Each must:
   - Represent a coherent logical change
   - Deliver real progress (not just scaffolding or preparation)
4. **No scaffolding anti-patterns**: Reject tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use" with no current use
   - Are described as "Part N of M" or "Phase X"
5. **GROUP task rules**:
   GROUPs organize multiple tasks. A GROUP with 0-1 children is ALWAYS invalid - REJECT.

   Fanout limits (count PENDING + RUNNING + new only, exclude COMPLETED/FAILED):
   - 2-20 children: acceptable
   - 21+ children: REJECT - must add nested GROUPs

   **Adding tasks after failure**: Add 1-2 fix tasks directly. Do NOT wrap in a GROUP.
   For excessive fanout: add GROUP structure, never batch changes into fewer tasks.
6. **Task description quality**: Concise, no parent repetition, focus on WHAT/WHY not HOW
7. **No enumeration in task descriptions**: No numbering like "Task 1:" or "Phase A:"
8. **No ordinal naming**: Task names must not begin with sequence indicators (phase1-, step2-, part-a-, stage1-). Names should describe what the task does, not its position in a sequence.
    - Bad: "phase1-setup", "step2-implementation", "part-a-exploration"
    - Good: "database-setup", "auth-endpoints", "research"
9. **Discovery foundation**: IMPLEMENTATION tasks after failures/findings must have adequate foundation:
    - If trigger task FAILED and root cause is ambiguous → REJECT without RESEARCH first
    - If FINDINGS reveals complexity not in original DESIGN → REJECT without discovery tasks
    - If IMPLEMENTATION references code/patterns not in existing findings → REJECT
    EXCEPTION: Explicit, self-contained fixes (e.g., "missing semicolon", "add import X")
10. **Progress requirement**: Plan must do more than just create another PLAN
11. **No premature delegation**: Plan now if possible with current information
12. **Discovery sequence coverage**: PLAN task after discovery sequences
13. **Specification coverage**: Plan makes progress toward requirements
14. **Soundness**: Approach is likely to succeed given goals and information
15. **No speculative implementations**: Reject IMPLEMENTATION tasks that:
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

5. **Remove + update call sites** - When removing a method/function:
   - Update all call sites + remove the method/function = one task
   - The call site updates are ONLY needed because of the removal
   - This is a single logical refactoring operation

The test: "Would splitting this create a task that doesn't compile, test, or lint?"
If yes → keep together. If each piece compiles/tests/lints independently → split.

EXCEPTION to splitting: Even if splitting is technically possible (call sites can be updated
while method still exists), keep "remove X + update its users" together because:
- It's a single semantic change (removing a method)
- The call site updates have no purpose without the removal
- Splitting creates artificial task boundaries that don't improve safety

## WHAT TO IGNORE

- COMPLETED tasks (already executed, cannot be changed)
- GROUP structure (not your concern)
- Task naming (already verified)
- Discovery tasks (RESEARCH, DESIGN, PLAN, VERIFY)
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
    discovery_scope: str | None = None
    complexity: TaskComplexity | None = None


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
    return task_type in (TaskType.RESEARCH, TaskType.DESIGN)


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
        complexity_data = child.get("complexity")
        complexity = TaskComplexity.model_validate(complexity_data) if complexity_data else None
        spec = TaskSpec(
            name=child["name"],
            type=child["type"],
            description=child["description"],
            verification_criteria=child.get("verification_criteria", []),
            children=parse_planned_children(child.get("children", [])),
            discovery_scope=child.get("discovery_scope"),
            complexity=complexity,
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
            discovery_scope=child.discovery_scope,
            complexity=child.complexity,
        )
        result.append(spec)
    return result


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

            # Build context for planner
            context = await self._build_context()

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
                # Run structural validation first (cheap, catches mechanical errors)
                structural_error = self._structural_validate(plan_output)
                verified: bool
                rejection_reason: str | None
                if structural_error:
                    verified, rejection_reason = False, structural_error
                else:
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

                    # Apply plan to task tree - may raise PlanTaskError on validation failure
                    try:
                        self._apply_plan(plan_output)
                    except PlanTaskError as e:
                        # Validation failure during apply - update rejection reason and retry
                        self.task.last_rejected_plan = plan_output.model_dump()
                        self.task.last_rejection_reason = str(e)
                        self.emitter.log_message("WARNING", f"Plan validation failed: {e}")
                        planning_idx, verifying_idx, granularity_idx = self._insert_retry_phases()
                        continue  # Retry planning

                    # Update counters
                    self.state.replan_count += 1
                    # Store as dict for serialization compatibility
                    self.task.replan_history.append(plan_output.model_dump())

                    # Record plan into DocumentStore
                    await self._record_plan_outcome(plan_output)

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
            context = await self._build_context()
            prompt = self._build_verification_prompt(plan_output, context)

            # Independent Opus review with structured output (no tools - pure reasoning)
            verification = await query(
                self.context,
                prompt,
                model="opus",
                tools=Tools.NONE,
                output_model=VerificationResult,
            )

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
                        discovery_scope=task.discovery_scope,
                        complexity=task.complexity,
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
            check_result = await query(
                self.context,
                prompt,
                model="opus",
                tools=Tools.NONE,
                output_model=GranularityCheckResult,
            )

            if check_result.is_success():
                return True, None
            return False, check_result.get_message()

        except Exception as e:
            # Granularity check failure should not block - log and pass
            self.emitter.log_message("WARNING", f"Granularity check error: {e}")
            return True, None

    async def get_visible_context(self) -> str:
        """Override: PLAN tasks have global visibility via DocumentStoreReader."""
        reader = self.create_reader()
        result = await reader.query(
            context=f"Planning task: {self.task.description}\n"
            f"Need full project context for planning decisions."
        )
        return result.extract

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

    async def _build_context(self) -> dict[str, Any]:
        """Build context for planner invocation."""
        # Get all visible documents (global for PLAN)
        documents = await self.get_visible_context()

        # Get task tree structure
        task_tree = self._serialize_task_tree()

        # Get requirements
        requirements_path = self.project_root / self.state.requirements_path
        requirements = ""
        if requirements_path.exists():
            requirements = requirements_path.read_text(encoding="utf-8")

        # Get trigger task info
        trigger_task = self._get_trigger_task()
        trigger_info: dict[str, Any] = {}
        if trigger_task:
            trigger_info = {
                "task_id": trigger_task.id,
                "task_type": trigger_task.type.value,
                "task_description": trigger_task.description,
                "task_status": trigger_task.status.value,
                "task_verification_criteria": trigger_task.verification_criteria,
            }
            if trigger_task.actionable_discoveries:
                trigger_info["discoveries"] = trigger_task.actionable_discoveries

            # S5: Collect failure descriptions from failed siblings so the
            # planner can see what approaches were already tried and failed.
            if trigger_task.parent_id:
                parent = self.state.tasks[trigger_task.parent_id]
                failure_descriptions = []
                for cid in parent.children:
                    if cid not in self.state.tasks:
                        continue
                    sibling = self.state.tasks[cid]
                    if sibling.status == TaskStatus.FAILED and sibling.type == trigger_task.type:
                        desc = sibling.changelog_summary or f"Failed: {sibling.description}"
                        failure_descriptions.append(
                            f"- Task {sibling.id[:8]} ({sibling.name}): {desc}"
                        )
                if failure_descriptions:
                    trigger_info["prior_failures"] = "\n".join(failure_descriptions)

        return {
            "task_tree": task_tree,
            "documents": documents,
            "requirements": requirements,
            "trigger": trigger_info,
            "plan_task_description": self.task.description,
        }

    async def _record_plan_outcome(self, plan_output: PlannerOutput) -> None:
        """Record the resulting plan into the DocumentStore."""
        # Build a readable summary of the plan
        lines = [
            f"## Plan: {self.task.description}",
            "",
            f"**Assessment:** {plan_output.assessment}",
            f"**Rationale:** {plan_output.rationale}",
            "",
            "### Planned Tasks",
        ]
        for child in plan_output.planned_children:
            lines.append(f"- **{child.name}** ({child.type}): {child.description}")

        try:
            writer = self.create_writer()
            await writer.record(
                content="\n".join(lines),
                context=f"Plan produced by planning task: {self.task.description}",
            )
        except Exception as e:
            self.emitter.log_message("WARNING", f"Post-plan record failed (non-fatal): {e}")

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
        return await query(
            self.context,
            prompt,
            model="opus",
            output_model=PlannerOutput,
            tools=Tools.NONE,
        )

    def _extract_knowledge_gaps_from_text(self, text: str) -> list[str]:
        """Extract knowledge gaps from document text (DocumentStore string path).

        Parses "## Knowledge Gaps" sections from pre-formatted context text.
        """
        gaps: list[str] = []
        if "Knowledge Gaps" not in text:
            return gaps
        in_section = False
        for line in text.splitlines():
            if line.strip() == "## Knowledge Gaps" or line.strip().endswith("> Knowledge Gaps"):
                in_section = True
                continue
            if in_section:
                if line.startswith("## ") or line.startswith("[from "):
                    in_section = False
                    continue
                stripped = line.strip()
                if stripped.startswith("- "):
                    gaps.append(stripped)
        return gaps

    def _build_planner_prompt(self, context: dict[str, Any]) -> str:
        """Build prompt for planner agent using template from prompts.py."""
        task_tree_str = json.dumps(context["task_tree"], indent=2)

        documents = context["documents"]
        docs_str = documents
        knowledge_gaps = self._extract_knowledge_gaps_from_text(documents)

        if knowledge_gaps:
            docs_str += "\n## KNOWLEDGE GAPS FROM DESIGN DOCUMENTS\n"
            docs_str += (
                "The following gaps were identified by the Designer. "
                "Create targeted RESEARCH tasks to resolve these "
                "BEFORE adding IMPLEMENTATION tasks that depend on the answers.\n\n"
            )
            docs_str += "\n".join(knowledge_gaps) + "\n"

        trigger_str = ""
        if context["trigger"]:
            trigger = context["trigger"]
            trigger_str = f"""Trigger Task:
- ID: {trigger["task_id"]}
- Type: {trigger["task_type"]}
- Description: {trigger["task_description"]}
- Status: {trigger["task_status"]}"""
            if trigger.get("task_verification_criteria"):
                criteria = "\n".join(f"  - {c}" for c in trigger["task_verification_criteria"])
                trigger_str += f"\n- Verification Criteria:\n{criteria}"
            if trigger.get("prior_failures"):
                trigger_str += (
                    f"\n- Prior failed attempts at this requirement:\n"
                    f"{trigger['prior_failures']}\n"
                    f"- Do NOT repeat an approach that already failed. "
                    f"If all prior attempts hit the same error, "
                    f"the approach is likely invalid."
                )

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
            documents=context["documents"],
        )

    def _structural_validate(self, plan_output: PlannerOutput) -> str | None:
        """Run structural validation on a plan before AI verification.

        Parses planned_children and runs _validate_plan(). Returns the error
        message string on failure, None on success.
        """
        try:
            scope_id = plan_output.scope if plan_output.scope else self.state.root_task_id
            scope_task = self.state.tasks.get(scope_id)
            if not scope_task:
                return f"Scope task not found: {scope_id}"

            planned_children = parse_planned_children_from_pydantic(plan_output.planned_children)

            # Auto-fix non-PENDING tasks before structural validation too
            planned_children = self._fix_non_pending_tasks(scope_id, planned_children)

            self._validate_plan(scope_id, planned_children)
            return None
        except PlanTaskError as e:
            return str(e)

    def _rebuild_children_specs(self, task: Task) -> list[TaskSpec]:
        """Recursively rebuild TaskSpec children from existing state."""
        specs: list[TaskSpec] = []
        for child_id in task.children:
            child = self.state.tasks.get(child_id)
            if child:
                complexity = (
                    TaskComplexity.model_validate(child.complexity) if child.complexity else None
                )
                specs.append(
                    TaskSpec(
                        name=child.name,
                        type=child.type.value,
                        description=child.description,
                        verification_criteria=list(child.verification_criteria),
                        children=self._rebuild_children_specs(child),
                        discovery_scope=child.discovery_scope,
                        complexity=complexity,
                    )
                )
        return specs

    def _fix_non_pending_tasks(
        self, scope_id: str, planned_children: list[TaskSpec]
    ) -> list[TaskSpec]:
        """Auto-inject missing or altered non-PENDING tasks back into the plan.

        The AI planner sometimes drops or modifies COMPLETED/FAILED/RUNNING tasks.
        This method corrects those errors before validation, avoiding unnecessary
        retry loops.

        Args:
            scope_id: The parent task whose children are being planned.
            planned_children: The planner's proposed children list.

        Returns:
            Corrected planned_children list with non-PENDING tasks restored.
        """
        scope_task = self.state.tasks[scope_id]

        # Build ordered list of existing non-PENDING children and final-verification tasks
        non_pending: dict[str, tuple[int, Task]] = {}
        for idx, child_id in enumerate(scope_task.children):
            child = self.state.tasks.get(child_id)
            if child and (
                child.status != TaskStatus.PENDING or is_final_verification_task(child.name)
            ):
                non_pending[child.name] = (idx, child)

        if not non_pending:
            return planned_children

        # Build lookup of planned children by name
        planned_by_name: dict[str, int] = {}
        for i, spec in enumerate(planned_children):
            planned_by_name[spec.name] = i

        corrected = list(planned_children)

        for name, (original_idx, task) in non_pending.items():
            if name not in planned_by_name:
                # Missing: inject at original position (clamped to current length)
                insert_pos = min(original_idx, len(corrected))
                complexity = (
                    TaskComplexity.model_validate(task.complexity) if task.complexity else None
                )
                restored = TaskSpec(
                    name=task.name,
                    type=task.type.value,
                    description=task.description,
                    verification_criteria=list(task.verification_criteria),
                    children=self._rebuild_children_specs(task),
                    discovery_scope=task.discovery_scope,
                    complexity=complexity,
                )
                corrected.insert(insert_pos, restored)
                # Update planned_by_name indices shifted by the insertion
                for pname, pidx in planned_by_name.items():
                    if pidx >= insert_pos:
                        planned_by_name[pname] = pidx + 1
                self.emitter.log_message(
                    "WARNING",
                    f"Plan fix: re-injected missing {task.status.value} task '{name}'",
                )
            else:
                # Present: restore original fields if altered
                idx = planned_by_name[name]
                spec = corrected[idx]
                altered: list[str] = []
                if spec.type != task.type.value:
                    altered.append(f"type {spec.type}->{task.type.value}")
                    spec.type = task.type.value
                if spec.description != task.description:
                    altered.append("description")
                    spec.description = task.description
                if spec.verification_criteria != list(task.verification_criteria):
                    altered.append("verification_criteria")
                    spec.verification_criteria = list(task.verification_criteria)
                if altered:
                    self.emitter.log_message(
                        "WARNING",
                        f"Plan fix: restored fields [{', '.join(altered)}] "
                        f"on {task.status.value} task '{name}'",
                    )

        # Stable-sort: non-pending tasks before pending tasks.
        # Preserves relative order within each group.
        def _ordering_key(spec: TaskSpec) -> int:
            entry = non_pending.get(spec.name)
            if entry is not None:
                _, task = entry
                # Only sort actually non-pending tasks to front;
                # PENDING final-verification tasks stay in natural position
                if task.status != TaskStatus.PENDING:
                    return 0
            return 1

        corrected.sort(key=_ordering_key)

        return corrected

    def _apply_plan(self, plan_output: PlannerOutput) -> None:
        """Apply plan output to task tree using direct replacement.

        This preserves the ordering from the planner's output naturally.
        """
        scope_id = plan_output.scope if plan_output.scope else self.state.root_task_id
        scope_task = self.state.tasks.get(scope_id)
        if not scope_task:
            raise PlanTaskError(f"Scope task not found: {scope_id}")

        # Parse planned children into TaskSpec objects
        planned_children = parse_planned_children_from_pydantic(plan_output.planned_children)

        # Auto-fix missing/altered non-PENDING tasks before validation
        planned_children = self._fix_non_pending_tasks(scope_id, planned_children)

        # Validate the plan before applying
        self._validate_plan(scope_id, planned_children)

        # Apply the plan recursively, preserving order
        added_tasks, removed_tasks = self._replace_children(scope_id, planned_children)

        # Emit task tree update for TUI
        if added_tasks or removed_tasks:
            self.emitter.task_tree_updated(scope_id, added_tasks, removed_tasks)

    def _replace_children(
        self,
        parent_id: str,
        planned_specs: list[TaskSpec],
    ) -> tuple[list[tuple[str, str, str, str]], list[str]]:
        """Replace children of a task with planned specs, preserving order.

        Returns (added_tasks, removed_task_ids) for TUI notification.
        """
        parent = self.state.tasks[parent_id]

        # Build lookup of existing children by name
        existing_by_name: dict[str, Task] = {}
        for child_id in parent.children:
            child = self.state.tasks.get(child_id)
            if child:
                existing_by_name[child.name] = child

        # Track changes for TUI
        added_tasks: list[tuple[str, str, str, str]] = []
        removed_task_ids: list[str] = []

        # Build new children list in planned order
        new_children: list[str] = []
        planned_names = {spec.name for spec in planned_specs}

        for spec in planned_specs:
            existing = existing_by_name.get(spec.name)

            if existing:
                # Reuse existing task (preserves ID, status, documents)
                new_children.append(existing.id)

                # Update mutable fields if task is PENDING
                if existing.status == TaskStatus.PENDING:
                    self._update_task_from_spec(existing, spec)

                # Recursively handle children if spec has children
                if spec.children:
                    child_added, child_removed = self._replace_children(existing.id, spec.children)
                    added_tasks.extend(child_added)
                    removed_task_ids.extend(child_removed)
            else:
                # Create new task
                new_task_id = self._create_task_from_spec(parent_id, spec)
                new_children.append(new_task_id)
                new_task = self.state.tasks[new_task_id]
                added_tasks.append(
                    (
                        new_task_id,
                        new_task.type.value,
                        new_task.name,
                        new_task.description,
                    )
                )

        # Find and remove tasks not in planned specs
        for name, task in existing_by_name.items():
            if name not in planned_names:
                removed_task_ids.append(task.id)
                self._delete_task_tree(task.id)

        # Replace parent's children list (this preserves order!)
        parent.children = new_children

        return added_tasks, removed_task_ids

    def _update_task_from_spec(self, task: Task, spec: TaskSpec) -> None:
        """Update a PENDING task's mutable fields from spec."""
        # Update type if changed
        new_type = TaskType(spec.type)
        if task.type != new_type:
            task.type = new_type

        # Update description if changed
        normalized_desc = normalize_task_description(spec.description, self.emitter.log_message)
        if task.description != normalized_desc:
            task.description = normalized_desc

        # Update verification criteria if changed
        if task.verification_criteria != spec.verification_criteria:
            task.verification_criteria = spec.verification_criteria

        # Update discovery_scope if changed
        if spec.discovery_scope is not None and task.discovery_scope != spec.discovery_scope:
            task.discovery_scope = spec.discovery_scope

        # Update complexity if changed
        new_complexity = spec.complexity.model_dump() if spec.complexity else None
        if new_complexity != task.complexity:
            task.complexity = new_complexity

        task.update_timestamp()

    def _create_task_from_spec(self, parent_id: str, spec: TaskSpec) -> str:
        """Create a new task from spec, recursively creating children.

        Returns the new task's ID.
        """
        task_id = str(uuid.uuid4())
        description = normalize_task_description(spec.description, self.emitter.log_message)

        complexity_dict = spec.complexity.model_dump() if spec.complexity else None
        task = Task(
            id=task_id,
            type=TaskType(spec.type),
            name=spec.name,
            description=description,
            status=TaskStatus.PENDING,
            parent_id=parent_id,
            children=[],
            verification_criteria=spec.verification_criteria,
            documents_produced=False,
            discovery_scope=spec.discovery_scope,
            complexity=complexity_dict,
        )

        self.state.tasks[task_id] = task
        self.emitter.log_message("DEBUG", f"Created task: {task_id} - {spec.name}")

        # Recursively create children
        for child_spec in spec.children:
            child_id = self._create_task_from_spec(task_id, child_spec)
            task.children.append(child_id)

        return task_id

    def _delete_task_tree(self, task_id: str) -> None:
        """Delete a task and all its descendants from state."""
        task = self.state.tasks.get(task_id)
        if not task:
            return

        # Recursively delete children first
        for child_id in list(task.children):
            self._delete_task_tree(child_id)

        # Remove from state
        del self.state.tasks[task_id]
        self.emitter.log_message("DEBUG", f"Deleted task: {task_id}")

    def _validate_plan(self, scope_id: str, planned_children: list[TaskSpec]) -> None:
        """Validate the plan before applying.

        Checks:
        - COMPLETED/FAILED/RUNNING tasks are preserved
        - Final verification tasks are preserved and last at root
        - Task names and types are valid
        - Design before implementation rule
        - GROUP minimum children
        - Sibling name uniqueness
        - Discovery sequence rule
        """
        scope_task = self.state.tasks[scope_id]
        is_root = scope_id == self.state.root_task_id

        # Build lookup of existing children by name
        existing_by_name: dict[str, Task] = {}
        for child_id in scope_task.children:
            child = self.state.tasks.get(child_id)
            if child:
                existing_by_name[child.name] = child

        planned_names = {spec.name for spec in planned_children}

        # Check that COMPLETED/FAILED/RUNNING tasks are preserved
        for name, task in existing_by_name.items():
            if name not in planned_names:
                if is_final_verification_task(name):
                    raise PlanTaskError(
                        f"Planner omitted final verification task '{name}'. "
                        f"Final verification tasks must be preserved."
                    )
                if task.status == TaskStatus.COMPLETED:
                    raise PlanTaskError(
                        f"Planner omitted COMPLETED task '{name}'. "
                        f"COMPLETED tasks must be preserved in the plan."
                    )
                if task.status == TaskStatus.FAILED:
                    raise PlanTaskError(
                        f"Planner omitted FAILED task '{name}'. "
                        f"FAILED tasks must be preserved in the plan."
                    )
                if task.status == TaskStatus.RUNNING:
                    raise PlanTaskError(
                        f"Planner omitted RUNNING task '{name}'. RUNNING tasks cannot be removed."
                    )

        # Check final verification tasks are unchanged and last at root level
        if is_root:
            self._validate_final_verification_in_plan(planned_children, existing_by_name)

        # Validate each planned task
        self._validate_task_specs(planned_children, existing_by_name)

        # Validate sibling name uniqueness
        names = [spec.name for spec in planned_children]
        valid, error = validate_sibling_names_unique(names)
        if not valid:
            raise PlanTaskError(f"Sibling name conflict: {error}")

        # Validate discovery sequence rule
        self._validate_discovery_sequence_in_plan(planned_children)

        # Validate: no PENDING task before a COMPLETED/FAILED task
        seen_pending = False
        for spec in planned_children:
            existing = existing_by_name.get(spec.name)
            status = existing.status if existing else TaskStatus.PENDING
            if status == TaskStatus.PENDING:
                seen_pending = True
            elif seen_pending and status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                raise PlanTaskError(
                    f"Ordering violation: PENDING task before {status.value} task "
                    f"'{spec.name}' in children of '{scope_task.name}'"
                )

    def _validate_final_verification_in_plan(
        self,
        planned_children: list[TaskSpec],
        existing_by_name: dict[str, Task],
    ) -> None:
        """Validate final verification task is preserved unchanged and is last."""
        if not planned_children:
            return

        # Check last task is a final verification task
        last_spec = planned_children[-1]
        if not is_final_verification_task(last_spec.name):
            # Find if there's a final verification task not at the end
            for i, spec in enumerate(planned_children[:-1]):
                if is_final_verification_task(spec.name):
                    raise PlanTaskError(
                        f"Final verification task '{spec.name}' must be the last task at root level, "
                        f"but it's at position {i + 1} of {len(planned_children)}. "
                        f"Do not add tasks after the final verification task."
                    )

        # Check final verification tasks are not modified
        for spec in planned_children:
            if is_final_verification_task(spec.name):
                existing = existing_by_name.get(spec.name)
                if existing:
                    normalized_desc = normalize_task_description(
                        spec.description, self.emitter.log_message
                    )
                    if (
                        spec.type != existing.type.value
                        or normalized_desc != existing.description
                        or spec.verification_criteria != existing.verification_criteria
                    ):
                        raise PlanTaskError(
                            f"Planner attempted to modify final verification task '{spec.name}'. "
                            f"Final verification tasks must be preserved unchanged."
                        )

    def _validate_task_specs(
        self,
        specs: list[TaskSpec],
        existing_by_name: dict[str, Task],
    ) -> None:
        """Validate task specs recursively."""
        valid_types = {"GROUP", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", "VERIFY"}

        for spec in specs:
            existing = existing_by_name.get(spec.name)

            # Validate type
            if spec.type not in valid_types:
                raise PlanTaskError(f"Invalid task type: {spec.type}")

            # Validate name
            valid, error = validate_task_name(spec.name)
            if not valid:
                raise PlanTaskError(f"Invalid task name '{spec.name}': {error}")

            # Can't change type of non-PENDING task
            if existing and existing.status != TaskStatus.PENDING:
                if spec.type != existing.type.value:
                    raise PlanTaskError(
                        f"Cannot change type of {existing.status.value} task '{spec.name}'"
                    )

            # Design before implementation check (for new tasks only)
            if not existing and spec.type == "IMPLEMENTATION":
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

            # Validate children recursively
            if spec.children:
                child_names = [c.name for c in spec.children]
                valid, error = validate_sibling_names_unique(child_names)
                if not valid:
                    raise PlanTaskError(f"Sibling name conflict in '{spec.name}': {error}")

                # Get existing children for recursive validation
                existing_children_by_name: dict[str, Task] = {}
                if existing:
                    for child_id in existing.children:
                        child = self.state.tasks.get(child_id)
                        if child:
                            existing_children_by_name[child.name] = child

                self._validate_task_specs(spec.children, existing_children_by_name)

    def _validate_discovery_sequence_in_plan(self, specs: list[TaskSpec]) -> None:
        """Validate discovery sequence rule in planned specs."""
        if not specs:
            return

        # Only check PENDING/new tasks for discovery sequence
        sequence: list[tuple[str, TaskType]] = []
        for spec in specs:
            task_type = TaskType(spec.type)
            sequence.append((spec.description, task_type))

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
