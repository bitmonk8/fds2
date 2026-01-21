"""PlanTask: First-class planning task with verification.

PLAN tasks manage task tree modifications with independent verification.

Key responsibilities:
1. Gather global context from .epic/ (full visibility exception)
2. Invoke Claude Opus to produce plan modifications
3. Verify modifications via independent Opus review
4. Apply modifications to task tree
5. Retry with feedback on verification failure (max 10 attempts)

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
from pathlib import Path
from typing import Any, Optional

from .base import BaseTask, TaskExecutionResult
from ..state import Task, TaskType, TaskStatus, EpicState
from ..documents import (
    integrate_new_findings,
    create_task_document_path,
    get_global_documents,
    DocumentType,
)
from ..model_config import resolve_model


# Convergence limits
MAX_VERIFICATION_ATTEMPTS = 10
MAX_REPLAN_PER_EPIC = 50

# Oscillation detection
OSCILLATION_WINDOW = 3
OSCILLATION_SIMILARITY_THRESHOLD = 0.7


class PlanTaskError(Exception):
    """Raised when plan task fails."""
    pass


class ConvergenceError(PlanTaskError):
    """Raised when planning fails to converge."""
    pass


def normalize_task_description(description: str) -> str:
    """Remove hierarchical prefixes from task descriptions."""
    desc = description.strip()
    desc = re.sub(r'^Phase\s+[\d.]+:\s*', '', desc)
    desc = re.sub(r'^\d+(\.\d+)*\.\s*', '', desc)
    return desc.strip()


def is_discovery_task_type(task_type: TaskType) -> bool:
    """Check if task type is a discovery type (produces info, no code changes)."""
    return task_type in (TaskType.EXPLORE, TaskType.RESEARCH, TaskType.DESIGN)


class PlanTask(BaseTask):
    """Plan task with full lifecycle and verification.

    PLAN tasks have global visibility across .epic/ to reason about
    the entire plan, unlike other tasks that only see ancestors.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._replan_history: list[dict[str, Any]] = []
        self._verification_attempts = 0
        self._last_rejected_plan: Optional[dict[str, Any]] = None
        self._last_rejection_reason: Optional[str] = None

    async def execute(self) -> TaskExecutionResult:
        """Execute planning with verification loop.

        Returns TaskExecutionResult with:
        - success: True if planning completed and verified
        - status: COMPLETED or FAILED
        - findings_produced: False (PLAN tasks don't produce findings)
        - error_message: Error description if failed
        """
        try:
            self.emitter.activity_update(f"Planning: {self.task.description}")

            # Check epic-level convergence
            if self.state.replan_count >= MAX_REPLAN_PER_EPIC:
                raise ConvergenceError(
                    f"Epic exceeded max replan count: {self.state.replan_count}/{MAX_REPLAN_PER_EPIC}"
                )

            # Integrate any NEW_*.md files from triggering task
            trigger_task = self._get_trigger_task()
            if trigger_task:
                integrate_new_findings(self.state, trigger_task, self.project_root)

            # Build context for planner
            context = self._build_context()

            # Planning + verification loop with retry
            while self._verification_attempts < MAX_VERIFICATION_ATTEMPTS:
                self._verification_attempts += 1
                self.emitter.activity_update(
                    f"Planning attempt {self._verification_attempts}/{MAX_VERIFICATION_ATTEMPTS}"
                )

                # Invoke planner
                plan_output = await self._invoke_planner(context)

                # Verify the plan
                verified, rejection_reason = await self.verify(plan_output)

                if verified:
                    # Check for oscillation before applying
                    if self._is_oscillating(plan_output):
                        raise ConvergenceError(
                            f"Oscillation detected: last {OSCILLATION_WINDOW} "
                            "plans produced similar changes"
                        )

                    # Apply modifications to task tree
                    self._apply_modifications(plan_output)

                    # Update counters
                    self.state.replan_count += 1
                    self._replan_history.append(plan_output)

                    return TaskExecutionResult(
                        success=True,
                        status=TaskStatus.COMPLETED,
                        findings_produced=False,
                    )
                else:
                    # Store rejection for retry context
                    self._last_rejected_plan = plan_output
                    self._last_rejection_reason = rejection_reason
                    self.emitter.log_message(
                        "WARNING",
                        f"Plan verification failed: {rejection_reason}"
                    )

            # Exhausted verification attempts
            raise ConvergenceError(
                f"Plan verification failed {MAX_VERIFICATION_ATTEMPTS} times. "
                f"Last rejection: {self._last_rejection_reason}"
            )

        except ConvergenceError as e:
            self.emitter.log_message("ERROR", f"Planning convergence failure: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                findings_produced=False,
                error_message=str(e),
            )
        except Exception as e:
            self.emitter.log_message("ERROR", f"Planning failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                findings_produced=False,
                error_message=str(e),
            )

    async def verify(self, plan_output: Optional[dict[str, Any]] = None) -> tuple[bool, Optional[str]]:
        """Verify plan output via independent Opus review.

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

            # Independent Opus review (no tools - pure reasoning over context)
            async with self.agent_factory.create_agent(
                model=resolve_model("opus"),
                allowed_tools=[],
            ) as agent:
                result = await agent.query(prompt)

            # Parse verification result
            result_upper = result.upper()
            if "PLAN_VERIFIED" in result_upper or "VERIFIED" in result_upper:
                return True, None
            else:
                # Extract rejection reason
                return False, result.strip()

        except Exception as e:
            return False, f"Verification failed: {e}"

    def get_visible_context(self) -> dict[str, str]:
        """Override: PLAN tasks have global visibility across .epic/.

        Unlike other tasks that only see ancestors, PLAN tasks can see
        all documents to reason about the entire plan.
        """
        return get_global_documents(self.state, self.project_root)

    def _get_trigger_task(self) -> Optional[Task]:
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
                "type": task.type.value,
                "description": task.description,
                "status": task.status.value,
                "parent_id": task.parent_id,
                "children": [serialize_task(child_id) for child_id in task.children],
                "verification_criteria": task.verification_criteria,
            }

        return serialize_task(self.state.root_task_id)

    async def _invoke_planner(self, context: dict[str, Any]) -> dict[str, Any]:
        """Invoke Claude Opus to produce plan modifications."""
        prompt = self._build_planner_prompt(context)

        # Define output schema for structured response
        output_schema = {
            "type": "object",
            "properties": {
                "assessment": {"type": "string"},
                "scope": {"type": "string"},
                "modifications": {
                    "type": "object",
                    "properties": {
                        "add_tasks": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "parent_id": {"type": "string"},
                                    "type": {"type": "string"},
                                    "description": {"type": "string"},
                                    "verification_criteria": {
                                        "type": "array",
                                        "items": {"type": "string"}
                                    },
                                },
                                "required": ["parent_id", "type", "description"],
                            },
                        },
                        "remove_tasks": {
                            "type": "array",
                            "items": {"type": "string"}
                        },
                        "modify_tasks": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "task_id": {"type": "string"},
                                    "changes": {"type": "object"},
                                },
                                "required": ["task_id", "changes"],
                            },
                        },
                    },
                },
                "rationale": {"type": "string"},
            },
            "required": ["assessment", "scope", "modifications", "rationale"],
        }

        output_format = {"type": "json_schema", "schema": output_schema}
        # No tools - PLAN tasks reason over provided context only
        async with self.agent_factory.create_agent(
            model=resolve_model("opus"),
            output_format=output_format,
            allowed_tools=[],
        ) as agent:
            structured_output = await agent.query_structured(prompt)

        if not structured_output:
            raise PlanTaskError("Planner did not return structured output")

        return structured_output

    def _build_planner_prompt(self, context: dict[str, Any]) -> str:
        """Build prompt for planner agent."""
        task_tree_str = json.dumps(context["task_tree"], indent=2)

        docs_str = ""
        for doc_key, doc_content in context["documents"].items():
            docs_str += f"\n## {doc_key}\n{doc_content}\n"

        trigger_str = ""
        if context["trigger"]:
            trigger = context["trigger"]
            trigger_str = f"""
Trigger Task:
- ID: {trigger["task_id"]}
- Type: {trigger["task_type"]}
- Description: {trigger["task_description"]}
- Status: {trigger["task_status"]}
"""

        # Include retry context if this is a retry
        retry_context = ""
        if self._last_rejected_plan and self._last_rejection_reason:
            retry_context = f"""
## RETRY CONTEXT (Attempt {self._verification_attempts})

Your previous plan was rejected. Here is the feedback:

**Rejected Plan:**
{json.dumps(self._last_rejected_plan, indent=2)}

**Rejection Reason:**
{self._last_rejection_reason}

Please address the issues noted above in your new plan.
"""

        prompt = f"""You are the planner agent for an epic task orchestration system.

Your job is to determine how to update the task tree based on the current state and any new information.

## TASK EXECUTION MODEL

Tasks execute depth-first: complete entire subtree before moving to siblings.

Task Types:
- EXPLORE: Codebase investigation. Produces FINDINGS.md.
- RESEARCH: External information gathering via Perplexity. Produces FINDINGS.md.
- DESIGN: Synthesize findings into approach. Produces DESIGN.md.
- IMPLEMENTATION: Code changes. May produce FINDINGS.md on discoveries.
- PLAN: Planning task (this task type). Produces task tree modifications.

Discovery Tasks: EXPLORE, RESEARCH, DESIGN (produce information, no code changes)

## CRITICAL RULES

1. **Discovery Sequence Rule**: When you create a sequence of consecutive discovery task siblings (EXPLORE, RESEARCH, DESIGN), you MUST insert a PLAN task immediately after that sequence.

2. **Design Before Implementation**: IMPLEMENTATION tasks can ONLY be added after at least one DESIGN task has completed. The flow must be: discovery -> DESIGN -> IMPLEMENTATION.

3. **Progress Requirement**: Your plan must constitute progress. Do not produce plans that only create another PLAN task with no other work.

4. **No Enumeration**: Task names must not be numbered or lettered (e.g., no "Task 1:" or "Phase A:").

5. **Only Modify PENDING/RUNNING**: Never modify COMPLETED or FAILED tasks.

## REQUIREMENTS

{context["requirements"]}

## CURRENT STATE

{trigger_str}

Plan Task: {context["plan_task_description"]}

Task Tree:
{task_tree_str}

Visible Documents:
{docs_str}

{retry_context}

## YOUR RESPONSE

Produce a plan with:

1. **Assessment**: Summarize the current state and what needs to happen (1-2 sentences)

2. **Scope**: Which level needs changes (task ID or "root")

3. **Modifications**:
   - add_tasks: Array of {{parent_id, type, description, verification_criteria}}
     - type must be: "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", or "PLAN"
     - verification_criteria: array of strings (can be empty)
   - remove_tasks: Array of task IDs to remove (only PENDING tasks)
   - modify_tasks: Array of {{task_id, changes}}

4. **Rationale**: Why these changes are needed (2-3 sentences)

Return your response as structured JSON matching the schema provided."""

        return prompt

    def _build_verification_prompt(
        self, plan_output: dict[str, Any], context: dict[str, Any]
    ) -> str:
        """Build prompt for plan verification."""
        task_tree_str = json.dumps(context["task_tree"], indent=2)
        plan_str = json.dumps(plan_output, indent=2)

        prompt = f"""Review this plan for quality and correctness.

## REQUIREMENTS

{context["requirements"]}

## CURRENT TASK TREE

{task_tree_str}

## PROPOSED PLAN

{plan_str}

## VERIFICATION CRITERIA

Review against ALL of the following criteria:

1. **Structural validity**: Schema correct, referenced tasks exist
2. **Constraint compliance**: Design phase completion enforced for IMPLEMENTATION tasks
3. **Dependency checking**: No circular dependencies, proper ordering
4. **Leaf implementation task atomicity**: Each should produce compilable, testable code
5. **Leaf implementation task commit scope**: Each should be a single logical commit
6. **Non-leaf task fanout**: ~7 children is good, flag if ~20+ that could be grouped
7. **Task naming quality**: Concise, no parent repetition, focus on WHAT/WHY not HOW
8. **No enumeration in task names**: No numbering like "Task 1:" or "Phase A:"
9. **Research/Explore coverage**: If exploration needed, suitable tasks exist
10. **Progress requirement**: Plan must do more than just create another PLAN
11. **No premature delegation**: Plan now if possible with current information
12. **Discovery sequence coverage**: PLAN task after discovery sequences
13. **Specification coverage**: Plan makes progress toward requirements
14. **Soundness**: Approach is likely to succeed given goals and information

## RESPONSE FORMAT

If plan passes ALL criteria:
PLAN_VERIFIED: Plan is valid and well-structured.

If plan has issues:
PLAN_REJECTED: <specific issue from criteria above>
DETAILS: <what needs to change>

Be strict. Reject plans that violate any criterion."""

        return prompt

    def _apply_modifications(self, plan_output: dict[str, Any]) -> None:
        """Apply modifications to task tree atomically."""
        mods = plan_output.get("modifications", {})

        # Validate before applying
        self._validate_modifications(mods)

        # Track tree changes for TUI notification
        tree_changes: dict[str, tuple[list[tuple[str, str, str]], list[str]]] = {}

        # Apply removals first
        for task_id in mods.get("remove_tasks", []):
            task = self.state.tasks.get(task_id)
            if task and task.parent_id:
                if task.parent_id not in tree_changes:
                    tree_changes[task.parent_id] = ([], [])
                tree_changes[task.parent_id][1].append(task_id)
            self._remove_task(task_id)

        # Apply modifications
        for mod in mods.get("modify_tasks", []):
            self._modify_task(mod["task_id"], mod["changes"])

        # Apply additions
        for add_spec in mods.get("add_tasks", []):
            parent_id = add_spec["parent_id"]
            if parent_id not in tree_changes:
                tree_changes[parent_id] = ([], [])
            self._add_task(add_spec)
            # Get the newly added task (last child of parent)
            parent = self.state.tasks[parent_id]
            new_task_id = parent.children[-1]
            new_task = self.state.tasks[new_task_id]
            tree_changes[parent_id][0].append((
                new_task_id,
                new_task.type.value,
                new_task.description,
            ))

        # Emit task tree updates for TUI
        for parent_id, (added, removed) in tree_changes.items():
            if added or removed:
                self.emitter.task_tree_updated(parent_id, added, removed)

    def _validate_modifications(self, mods: dict[str, Any]) -> None:
        """Validate modifications before applying."""
        # Check that removed tasks exist and are modifiable
        for task_id in mods.get("remove_tasks", []):
            if task_id not in self.state.tasks:
                raise PlanTaskError(f"Cannot remove non-existent task: {task_id}")
            task = self.state.tasks[task_id]
            if task.status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                raise PlanTaskError(
                    f"Cannot remove completed/failed task: {task_id} ({task.status.value})"
                )

        # Check that modified tasks exist
        for mod in mods.get("modify_tasks", []):
            task_id = mod["task_id"]
            if task_id not in self.state.tasks:
                raise PlanTaskError(f"Cannot modify non-existent task: {task_id}")

        # Check additions
        for add_spec in mods.get("add_tasks", []):
            parent_id = add_spec["parent_id"]
            if parent_id not in self.state.tasks:
                raise PlanTaskError(f"Cannot add task to non-existent parent: {parent_id}")

            # Validate task type
            task_type = add_spec["type"]
            valid_types = ["EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN"]
            if task_type not in valid_types:
                raise PlanTaskError(f"Invalid task type: {task_type}")

            # Design before implementation check
            if task_type == "IMPLEMENTATION":
                design_completed = any(
                    task.type == TaskType.DESIGN and task.status == TaskStatus.COMPLETED
                    for task in self.state.tasks.values()
                )
                if not design_completed:
                    raise PlanTaskError(
                        "Cannot add IMPLEMENTATION tasks before any DESIGN task completes."
                    )

        # Validate discovery sequence rule
        self._validate_discovery_sequences(mods)

        # Validate no circular dependencies
        self._validate_no_circular_dependencies(mods)

    def _validate_discovery_sequences(self, mods: dict[str, Any]) -> None:
        """Validate that PLAN tasks follow discovery sequences."""
        add_tasks = mods.get("add_tasks", [])
        if not add_tasks:
            return

        # Group added tasks by parent
        by_parent: dict[str, list[dict]] = {}
        for spec in add_tasks:
            parent_id = spec["parent_id"]
            if parent_id not in by_parent:
                by_parent[parent_id] = []
            by_parent[parent_id].append(spec)

        # Check each parent's additions for discovery sequences
        for parent_id, children in by_parent.items():
            discovery_sequence_start = None

            for i, child in enumerate(children):
                child_type = TaskType(child["type"])

                if is_discovery_task_type(child_type):
                    if discovery_sequence_start is None:
                        discovery_sequence_start = i
                else:
                    # Non-discovery task - check if we need a PLAN
                    if discovery_sequence_start is not None:
                        # There was a discovery sequence before this
                        # Check if previous task was PLAN
                        if i > 0 and children[i - 1]["type"] != "PLAN":
                            # Also check if current task is PLAN
                            if child_type != TaskType.PLAN:
                                raise PlanTaskError(
                                    f"Discovery sequence ending at position {i-1} "
                                    f"requires a PLAN task before non-discovery task '{child['description']}'"
                                )
                        discovery_sequence_start = None

            # Check if sequence ends at the end of additions
            if discovery_sequence_start is not None:
                last_child = children[-1]
                if last_child["type"] != "PLAN":
                    raise PlanTaskError(
                        "Discovery sequence at end of additions requires a PLAN task to follow"
                    )

    def _validate_no_circular_dependencies(self, mods: dict[str, Any]) -> None:
        """Validate no circular dependencies in task tree after modifications.

        Checks:
        1. Parent IDs for new tasks are not being removed
        2. The resulting tree structure has no cycles (safety net)
        """
        remove_tasks = set(mods.get("remove_tasks", []))
        add_tasks = mods.get("add_tasks", [])

        # Check that new tasks aren't being added to parents that are being removed
        for add_spec in add_tasks:
            parent_id = add_spec["parent_id"]
            if parent_id in remove_tasks:
                raise PlanTaskError(
                    f"Cannot add task to parent {parent_id} which is being removed"
                )

            # Also check ancestors of the parent aren't being removed
            current_id = parent_id
            while current_id:
                if current_id in remove_tasks:
                    raise PlanTaskError(
                        f"Cannot add task: ancestor {current_id} is being removed"
                    )
                task = self.state.tasks.get(current_id)
                if task:
                    current_id = task.parent_id
                else:
                    break

        # Build simulated tree to detect cycles (safety net)
        # Since add_tasks creates new UUIDs and we only allow valid parent_ids,
        # cycles are impossible in normal operation, but this catches edge cases
        simulated_parents: dict[str, str | None] = {}

        # Copy existing parent relationships (excluding removed tasks)
        for task_id, task in self.state.tasks.items():
            if task_id not in remove_tasks:
                simulated_parents[task_id] = task.parent_id

        # Add new tasks (using placeholder IDs based on position)
        for i, add_spec in enumerate(add_tasks):
            new_id = f"__new_{i}__"
            simulated_parents[new_id] = add_spec["parent_id"]

        # Check for cycles by walking up from each node
        for start_id in simulated_parents:
            visited: set[str] = set()
            current: str | None = start_id
            while current:
                if current in visited:
                    raise PlanTaskError(
                        f"Circular dependency detected involving task {current}"
                    )
                visited.add(current)
                current = simulated_parents.get(current)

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

        for field, value in changes.items():
            if field == "description":
                task.description = normalize_task_description(value)
            elif field == "verification_criteria":
                task.verification_criteria = value
            elif field == "type":
                task.type = TaskType(value)
            elif field == "status":
                task.status = TaskStatus(value)
            else:
                self.emitter.log_message(
                    "WARNING",
                    f"Ignoring unknown task field: {field}"
                )

        task.update_timestamp()
        self.emitter.log_message("DEBUG", f"Modified task: {task_id}")

    def _add_task(self, spec: dict[str, Any]) -> None:
        """Add new task to tree."""
        parent_id = spec["parent_id"]
        parent = self.state.tasks[parent_id]

        task_id = str(uuid.uuid4())
        task_type = TaskType(spec["type"])
        description = normalize_task_description(spec["description"])
        verification_criteria = spec.get("verification_criteria", [])

        task = Task(
            id=task_id,
            type=task_type,
            description=description,
            status=TaskStatus.PENDING,
            parent_id=parent_id,
            children=[],
            document_path="",
            verification_criteria=verification_criteria,
            findings_produced=False,
            replan_count=0,
        )

        self.state.tasks[task_id] = task
        parent.children.append(task_id)
        task.document_path = create_task_document_path(self.state, task)

        self.emitter.log_message("DEBUG", f"Added task: {task_id} - {description}")

    def _is_oscillating(self, current_output: dict[str, Any]) -> bool:
        """Detect oscillation in planning."""
        if len(self._replan_history) < OSCILLATION_WINDOW:
            return False

        recent = self._replan_history[-OSCILLATION_WINDOW:]
        similar_count = 0

        for prev_output in recent:
            if self._outputs_similar(prev_output, current_output):
                similar_count += 1

        return similar_count >= OSCILLATION_WINDOW - 1

    def _outputs_similar(self, out1: dict[str, Any], out2: dict[str, Any]) -> bool:
        """Check if two plan outputs are similar (oscillation indicator)."""
        m1 = out1.get("modifications", {})
        m2 = out2.get("modifications", {})

        add1 = len(m1.get("add_tasks", []))
        add2 = len(m2.get("add_tasks", []))
        remove1 = len(m1.get("remove_tasks", []))
        remove2 = len(m2.get("remove_tasks", []))
        modify1 = len(m1.get("modify_tasks", []))
        modify2 = len(m2.get("modify_tasks", []))

        total1 = add1 + remove1 + modify1
        total2 = add2 + remove2 + modify2

        # No-op plans don't indicate oscillation
        if total1 == 0 or total2 == 0:
            return False

        similarity = 1.0 - abs(total1 - total2) / max(total1, total2)
        return similarity >= OSCILLATION_SIMILARITY_THRESHOLD
