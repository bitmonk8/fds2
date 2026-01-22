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
from typing import Any

from ..constants import (
    MAX_REPLAN_PER_EPIC,
    MAX_VERIFICATION_ATTEMPTS,
    OSCILLATION_WINDOW,
    get_verification_output_format,
    parse_verification_result,
)
from ..documents import (
    create_task_document_path,
    get_global_documents,
    integrate_all_new_findings,
)
from ..prompts import PLAN_PLANNER, PLAN_VERIFICATION
from ..state import Task, TaskStatus, TaskType
from ..validation import validate_sibling_names_unique, validate_task_name
from .base import BaseTask, TaskExecutionResult


class PlanTaskError(Exception):
    """Raised when plan task fails."""

    pass


class ConvergenceError(PlanTaskError):
    """Raised when planning fails to converge."""

    pass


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


class PlanTask(BaseTask):
    """Plan task with full lifecycle and verification.

    PLAN tasks have global visibility across .epic/ to reason about
    the entire plan, unlike other tasks that only see ancestors.

    Retry context (verification_attempts, replan_history, last_rejected_plan,
    last_rejection_reason) is persisted in the Task object for resume support.
    """

    async def execute(self) -> TaskExecutionResult:
        """Execute planning with verification loop.

        Returns TaskExecutionResult with:
        - success: True if planning completed and verified
        - status: COMPLETED or FAILED
        - documents_produced: False (PLAN tasks don't produce documents)
        - error_message: Error description if failed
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
                    self.task.replan_history.append(plan_output)

                    return TaskExecutionResult(
                        success=True,
                        status=TaskStatus.COMPLETED,
                        documents_produced=False,
                    )
                else:
                    # Store rejection for retry context (persisted for resume)
                    self.task.last_rejected_plan = plan_output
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

    async def verify(self, plan_output: dict[str, Any] | None = None) -> tuple[bool, str | None]:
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
                output_format=get_verification_output_format(),
            ) as agent:
                result = await agent.query_structured(prompt)

            # Parse structured verification result
            return parse_verification_result(result)

        except Exception as e:
            return False, f"Verification failed: {e}"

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
                                    "name": {"type": "string"},
                                    "description": {"type": "string"},
                                    "verification_criteria": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                },
                                "required": ["parent_id", "type", "name", "description"],
                            },
                        },
                        "remove_tasks": {"type": "array", "items": {"type": "string"}},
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
            model="opus",
            output_format=output_format,
            allowed_tools=[],
        ) as agent:
            structured_output = await agent.query_structured(prompt)

        if not structured_output:
            raise PlanTaskError("Planner did not return structured output")

        return structured_output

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
        self, plan_output: dict[str, Any], context: dict[str, Any]
    ) -> str:
        """Build prompt for plan verification using template from prompts.py."""
        task_tree_str = json.dumps(context["task_tree"], indent=2)
        plan_str = json.dumps(plan_output, indent=2)

        return PLAN_VERIFICATION.format(
            requirements=context["requirements"],
            task_tree=task_tree_str,
            plan=plan_str,
        )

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
            tree_changes[parent_id][0].append(
                (
                    new_task_id,
                    new_task.type.value,
                    new_task.description,
                )
            )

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
            valid_types = ["GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN"]
            if task_type not in valid_types:
                raise PlanTaskError(f"Invalid task type: {task_type}")

            # Validate task name
            task_name = add_spec.get("name")
            if not task_name:
                raise PlanTaskError("Task must have a name")
            valid, error = validate_task_name(task_name)
            if not valid:
                raise PlanTaskError(f"Invalid task name '{task_name}': {error}")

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

        # Validate sibling name uniqueness
        self._validate_sibling_name_uniqueness(mods)

        # Validate discovery sequence rule
        self._validate_discovery_sequences(mods)

        # Validate no circular dependencies
        self._validate_no_circular_dependencies(mods)

    def _validate_sibling_name_uniqueness(self, mods: dict[str, Any]) -> None:
        """Validate that sibling tasks have unique names.

        Checks both existing siblings and new tasks being added to the same parent.
        """
        add_tasks = mods.get("add_tasks", [])
        remove_tasks = set(mods.get("remove_tasks", []))

        # Group new tasks by parent
        new_tasks_by_parent: dict[str, list[str]] = {}
        for spec in add_tasks:
            parent_id = spec["parent_id"]
            if parent_id not in new_tasks_by_parent:
                new_tasks_by_parent[parent_id] = []
            new_tasks_by_parent[parent_id].append(spec["name"])

        # Check each parent's children for name collisions
        for parent_id, new_names in new_tasks_by_parent.items():
            parent = self.state.tasks.get(parent_id)
            if not parent:
                continue

            # Get existing sibling names (excluding removed tasks)
            existing_names: list[str] = []
            for child_id in parent.children:
                if child_id in remove_tasks:
                    continue
                child = self.state.tasks.get(child_id)
                if child:
                    existing_names.append(child.name)

            # Combine existing and new names, check for duplicates
            all_names = existing_names + new_names
            valid, error = validate_sibling_names_unique(all_names)
            if not valid:
                raise PlanTaskError(f"Sibling name conflict in parent {parent_id}: {error}")

    def _validate_discovery_sequences(self, mods: dict[str, Any]) -> None:
        """Validate that PLAN tasks follow discovery sequences.

        Per the discovery sequence rule: when creating consecutive discovery
        tasks (EXPLORE, RESEARCH, DESIGN), a PLAN task must follow before
        any non-discovery task.

        Validates the FULL execution sequence including existing pending tasks
        plus new additions, since new tasks are appended to the end.
        """
        add_tasks = mods.get("add_tasks", [])
        remove_tasks = set(mods.get("remove_tasks", []))

        # Group added tasks by parent
        by_parent: dict[str, list[dict]] = {}
        for spec in add_tasks:
            parent_id = spec["parent_id"]
            if parent_id not in by_parent:
                by_parent[parent_id] = []
            by_parent[parent_id].append(spec)

        # Also check parents that have removals but no additions
        for task_id in remove_tasks:
            task = self.state.tasks.get(task_id)
            if task and task.parent_id and task.parent_id not in by_parent:
                by_parent[task.parent_id] = []

        # Check each affected parent's full execution sequence
        for parent_id, new_children in by_parent.items():
            parent = self.state.tasks.get(parent_id)
            if not parent:
                continue

            # Build full sequence: existing pending children (minus removals) + new additions
            full_sequence: list[tuple[str, TaskType]] = []

            # Add existing pending children (excluding those being removed)
            for child_id in parent.children:
                if child_id in remove_tasks:
                    continue
                child = self.state.tasks.get(child_id)
                if child and child.status == TaskStatus.PENDING:
                    full_sequence.append((child.description, child.type))

            # Add new children (appended to end)
            for spec in new_children:
                full_sequence.append((spec["description"], TaskType(spec["type"])))

            # Validate the full sequence
            self._check_discovery_sequence(full_sequence)

    def _check_discovery_sequence(self, sequence: list[tuple[str, TaskType]]) -> None:
        """Check a task sequence for discovery sequence rule violations.

        Args:
            sequence: List of (description, TaskType) tuples in execution order
        """
        if not sequence:
            return

        discovery_sequence_start = None

        for i, (desc, task_type) in enumerate(sequence):
            if is_discovery_task_type(task_type):
                if discovery_sequence_start is None:
                    discovery_sequence_start = i
            else:
                # Non-discovery task encountered
                if discovery_sequence_start is not None:
                    # There was a discovery sequence before this
                    # Current task must be PLAN to satisfy the rule
                    if task_type != TaskType.PLAN:
                        raise PlanTaskError(
                            f"Discovery sequence (positions {discovery_sequence_start}-{i - 1}) "
                            f"requires a PLAN task before non-discovery task '{desc}'"
                        )
                    discovery_sequence_start = None

        # Check if sequence ends with discovery tasks (no trailing PLAN)
        if discovery_sequence_start is not None:
            last_desc, last_type = sequence[-1]
            if last_type != TaskType.PLAN:
                raise PlanTaskError(
                    f"Discovery sequence ending at '{last_desc}' requires a PLAN task to follow"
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
                raise PlanTaskError(f"Cannot add task to parent {parent_id} which is being removed")

            # Also check ancestors of the parent aren't being removed
            current_id = parent_id
            while current_id:
                if current_id in remove_tasks:
                    raise PlanTaskError(f"Cannot add task: ancestor {current_id} is being removed")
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
                    raise PlanTaskError(f"Circular dependency detected involving task {current}")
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
            if field == "name":
                # Validate new name
                valid, error = validate_task_name(value)
                if not valid:
                    raise PlanTaskError(f"Invalid task name '{value}': {error}")
                task.name = value
                # Update document_path to reflect new name
                task.document_path = create_task_document_path(self.state, task)
            elif field == "description":
                task.description = normalize_task_description(value, self.emitter.log_message)
            elif field == "verification_criteria":
                task.verification_criteria = value
            elif field == "type":
                task.type = TaskType(value)
            elif field == "status":
                task.status = TaskStatus(value)
            else:
                self.emitter.log_message("WARNING", f"Ignoring unknown task field: {field}")

        task.update_timestamp()
        self.emitter.log_message("DEBUG", f"Modified task: {task_id}")

    def _add_task(self, spec: dict[str, Any]) -> None:
        """Add new task to tree."""
        parent_id = spec["parent_id"]
        parent = self.state.tasks[parent_id]

        task_id = str(uuid.uuid4())
        task_type = TaskType(spec["type"])
        task_name = spec["name"]
        description = normalize_task_description(spec["description"], self.emitter.log_message)
        verification_criteria = spec.get("verification_criteria", [])

        task = Task(
            id=task_id,
            type=task_type,
            name=task_name,
            description=description,
            status=TaskStatus.PENDING,
            parent_id=parent_id,
            children=[],
            document_path="",
            verification_criteria=verification_criteria,
            documents_produced=False,
        )

        self.state.tasks[task_id] = task
        parent.children.append(task_id)
        task.document_path = create_task_document_path(self.state, task)

        self.emitter.log_message("DEBUG", f"Added task: {task_id} - {description}")

    def _is_oscillating(self, current_output: dict[str, Any]) -> bool:
        """Detect oscillation in planning.

        Requires CONSECUTIVE similar plans (not just N within a window)
        to avoid false positives on healthy retry iterations.
        """
        if len(self.task.replan_history) < OSCILLATION_WINDOW:
            return False

        # Check if the last OSCILLATION_WINDOW plans are all similar to current
        recent = self.task.replan_history[-OSCILLATION_WINDOW:]
        return all(self._outputs_similar(prev_output, current_output) for prev_output in recent)

    def _outputs_similar(self, out1: dict[str, Any], out2: dict[str, Any]) -> bool:
        """Check if two plan outputs are similar (oscillation indicator).

        Uses hash comparison of modification signatures for simplicity.
        """
        return self._plan_signature(out1) == self._plan_signature(out2)

    def _plan_signature(self, output: dict[str, Any]) -> str:
        """Generate a comparable signature for a plan output.

        Returns a string hash of the plan's modifications that can be
        compared for equality to detect oscillation.
        """
        mods = output.get("modifications", {})

        # Build sorted signature components
        add_sigs = sorted(
            f"{t.get('type', '')}:{t.get('description', '')[:50]}"
            for t in mods.get("add_tasks", [])
        )
        remove_sigs = sorted(mods.get("remove_tasks", []))
        modify_sigs = sorted(m.get("task_id", "") for m in mods.get("modify_tasks", []))

        # Combine into single comparable string
        return f"add:{add_sigs}|rem:{remove_sigs}|mod:{modify_sigs}"
