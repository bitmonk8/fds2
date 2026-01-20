"""Replanner agent for epic task tree management.

The replanner runs after any task that produces NEW_*.md files (new findings or design).
It determines the appropriate scope of changes and updates the task tree accordingly.

Key responsibilities:
1. Integrate NEW_*.md files into permanent FINDINGS.md/DESIGN.md documents
2. Invoke Claude to assess findings and determine plan modifications
3. Apply modifications to task tree (add/remove/modify tasks)
4. Propagate intent (WHY, negative cases, anti-patterns) to new tasks
5. Detect convergence issues (replan limits, oscillation)

Convergence controls:
- MAX_REPLAN_PER_TASK: Each task can trigger at most 10 replans
- MAX_REPLAN_PER_EPIC: Epic can have at most 50 total replans
- Oscillation detection: Fail if 3 consecutive replans produce similar changes

Scope judgment:
The replanner determines the appropriate scope of changes:
- Minor findings: Update only current task's subtasks
- Significant findings: Update parent task's siblings
- Major discoveries: Restructure from root

The replanner uses Claude's judgment to determine scope, not hard-coded heuristics.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .event_emitter import EventEmitter

from .state import EpicState, Task, TaskType, TaskStatus
from .documents import (
    integrate_new_findings,
    has_new_findings,
    get_visible_documents,
    read_document,
    DocumentType,
    create_task_document_path,
)
from .agent import AgentFactory
from .model_config import resolve_model


# Convergence limits
MAX_REPLAN_PER_TASK = 10
MAX_REPLAN_PER_EPIC = 50

# Oscillation detection
OSCILLATION_WINDOW = 3
OSCILLATION_SIMILARITY_THRESHOLD = 0.7


def normalize_task_description(description: str) -> str:
    """Remove hierarchical prefixes from task descriptions.

    Strips patterns like:
    - "Phase X.Y: " (e.g., "Phase 1.1: Migrate cursor")
    - Numbered list prefixes (e.g., "1. " or "1.2. ")
    """
    desc = description.strip()
    # Remove "Phase X.Y:" style prefixes
    desc = re.sub(r'^Phase\s+[\d.]+:\s*', '', desc)
    # Remove numbered list prefixes like "1. " or "1.2. "
    desc = re.sub(r'^\d+(\.\d+)*\.\s*', '', desc)
    return desc.strip()


class ReplannerError(Exception):
    """Raised when replanning fails."""
    pass


class ConvergenceError(ReplannerError):
    """Raised when replanning fails to converge."""
    pass


class Replanner:
    """Coordinates replanning process after tasks produce findings."""

    def __init__(
        self,
        state: EpicState,
        project_root: Path,
        agent_factory: AgentFactory,
        emitter: EventEmitter,
    ):
        self.state = state
        self.project_root = project_root
        self.agent_factory = agent_factory
        self.emitter = emitter
        self._replan_history: list[dict[str, Any]] = []

    async def replan(self, completed_task: Task) -> bool:
        """
        Main entry point for replanning.

        Args:
            completed_task: Task that just completed and produced NEW_*.md files

        Returns:
            True if modifications were made, False if no NEW_*.md found

        Raises:
            ConvergenceError: If replanning exceeds limits or oscillates
            ReplannerError: If replanning fails for other reasons
        """
        self.emitter.activity_update(f"Replanning after task: {completed_task.description}")

        # Check convergence limits
        if completed_task.replan_count >= MAX_REPLAN_PER_TASK:
            raise ConvergenceError(
                f"Task {completed_task.id} exceeded max replan count: "
                f"{completed_task.replan_count}/{MAX_REPLAN_PER_TASK}"
            )

        if self.state.replan_count >= MAX_REPLAN_PER_EPIC:
            raise ConvergenceError(
                f"Epic exceeded max replan count: {self.state.replan_count}/{MAX_REPLAN_PER_EPIC}"
            )

        # Integrate NEW_*.md files into permanent documents
        integrated = integrate_new_findings(self.state, completed_task, self.project_root)
        if not integrated:
            self.emitter.log_message(
                "WARNING",
                f"Task {completed_task.id} marked as producing findings but no NEW_*.md found"
            )
            return False

        # Build context for replanner
        context = self._build_context(completed_task)

        # Invoke Claude replanner
        self.emitter.activity_update("Invoking replanner agent...")
        modifications = await self._invoke_replanner(context, completed_task)

        # Check for oscillation
        if self._is_oscillating(modifications):
            raise ConvergenceError(
                f"Oscillation detected: last {OSCILLATION_WINDOW} replans produced similar changes"
            )

        # Apply modifications to task tree
        self._apply_modifications(modifications, completed_task)

        # Update replan counters
        completed_task.replan_count += 1
        self.state.replan_count += 1

        # Record this replan in history
        self._replan_history.append(modifications)

        self.emitter.activity_update(
            f"Replanning complete: {len(modifications.get('add_tasks', []))} added, "
            f"{len(modifications.get('remove_tasks', []))} removed, "
            f"{len(modifications.get('modify_tasks', []))} modified"
        )

        return True

    def _build_context(self, completed_task: Task) -> dict[str, Any]:
        """Build context for replanner invocation."""
        # Get visible documents for completed task
        documents = get_visible_documents(self.state, completed_task, self.project_root)

        # Get task tree structure
        task_tree = self._serialize_task_tree()

        # Get new findings
        new_findings = read_document(
            self.project_root, completed_task, DocumentType.FINDINGS
        ) or ""
        new_design = read_document(
            self.project_root, completed_task, DocumentType.DESIGN
        ) or ""

        # Get requirements
        requirements_path = self.project_root / self.state.requirements_path
        requirements = requirements_path.read_text(encoding="utf-8") if requirements_path.exists() else ""

        return {
            "task_tree": task_tree,
            "documents": documents,
            "new_findings": new_findings,
            "new_design": new_design,
            "requirements": requirements,
            "completed_task_id": completed_task.id,
            "completed_task_description": completed_task.description,
            "completed_task_type": completed_task.type.value,
        }

    def _serialize_task_tree(self) -> dict[str, Any]:
        """Serialize task tree for replanner context."""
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

    async def _invoke_replanner(
        self, context: dict[str, Any], completed_task: Task
    ) -> dict[str, Any]:
        """Invoke Claude to determine plan modifications."""
        # Build prompt
        prompt = self._build_replanner_prompt(context, completed_task)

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
                "restructure": {"type": "boolean"},
                "rationale": {"type": "string"},
            },
            "required": ["assessment", "scope", "modifications", "restructure", "rationale"],
        }

        # Invoke agent with structured output
        output_format = {"type": "json_schema", "schema": output_schema}
        async with self.agent_factory.create_agent(
            model=resolve_model("opus"),
            output_format=output_format,
        ) as agent:
            structured_output = await agent.query_structured(prompt)

        if not structured_output:
            raise ReplannerError("Replanner did not return structured output")

        return structured_output

    def _build_replanner_prompt(
        self, context: dict[str, Any], completed_task: Task
    ) -> str:
        """Build prompt for replanner agent."""
        # Format task tree
        task_tree_str = json.dumps(context["task_tree"], indent=2)

        # Format documents
        docs_str = ""
        for doc_key, doc_content in context["documents"].items():
            docs_str += f"\n## {doc_key}\n{doc_content}\n"

        # Get intent information from requirements
        requirements = context["requirements"]

        prompt = f"""You are the replanner agent for an epic task orchestration system.

Your job is to determine how to update the task tree based on new findings from a completed task.

## TASK EXECUTION MODEL

Tasks execute depth-first: complete entire subtree before moving to siblings. Users watch this progression in a TUI.

Task Types:
- EXPLORE: Codebase investigation. Produces FINDINGS.md.
- RESEARCH: External information gathering via Perplexity. Produces FINDINGS.md.
- DESIGN: Synthesize findings into approach. Produces DESIGN.md.
- IMPLEMENTATION: Code changes. May produce FINDINGS.md on discoveries.

## INTENT PRESERVATION

When creating or modifying tasks, propagate relevant WHY context, negative cases, and anti-patterns from ancestor tasks to descendants. This ensures intent flows through the task hierarchy.

From requirements:
{requirements}

## REPLANNING PHILOSOPHY

Your scope judgment determines impact:
- Minor findings: Update only current task's subtasks
- Significant findings: Update parent task's siblings
- Major discoveries: Restructure from root

Preserve completed work where possible. When findings invalidate assumptions, replan at the level where the assumption originated.

## CURRENT STATE

Completed Task:
- ID: {context["completed_task_id"]}
- Type: {context["completed_task_type"]}
- Description: {context["completed_task_description"]}

New Findings:
{context["new_findings"]}

New Design:
{context["new_design"]}

Task Tree:
{task_tree_str}

Visible Documents:
{docs_str}

## YOUR RESPONSE

Analyze the findings and determine:

1. **Assessment**: Summarize findings and their significance (1-2 sentences)

2. **Scope**: Which level needs changes?
   - Task ID where changes should apply
   - Or "root" to restructure from top

3. **Modifications**: Specific changes to apply
   - add_tasks: Array of {{parent_id, type, description, verification_criteria}}
     - type must be: "EXPLORE", "RESEARCH", "DESIGN", or "IMPLEMENTATION"
     - verification_criteria: array of strings (can be empty)
   - remove_tasks: Array of task IDs to remove (only PENDING tasks)
   - modify_tasks: Array of {{task_id, changes}} where changes is object with fields to update

4. **Restructure**: Boolean - does this require hierarchy restructuring?

5. **Rationale**: Why these changes are needed (2-3 sentences)

IMPORTANT:
- Only modify PENDING or RUNNING tasks. Never modify COMPLETED or FAILED tasks.
- IMPLEMENTATION tasks can ONLY be added after at least one DESIGN task has completed.
  The flow must be: EXPLORE/RESEARCH -> DESIGN -> IMPLEMENTATION. Never skip design phase.
- When adding Implementation tasks, ensure they're atomic and verifiable.
- Propagate WHY intent, negative cases, and anti-patterns to new tasks.
- If findings are minor and plan is still valid, return empty modifications.

Return your response as structured JSON matching the schema provided."""

        return prompt

    def _apply_modifications(
        self, modifications: dict[str, Any], trigger_task: Task
    ) -> None:
        """Apply modifications to task tree atomically."""
        mods = modifications.get("modifications", {})

        # Validate before applying
        self._validate_modifications(mods)

        # Track tree changes for TUI notification
        # Map: parent_task_id -> (children_added, children_removed)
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

        # Handle restructuring if needed
        if modifications.get("restructure", False):
            self.emitter.log_message("INFO", "Restructuring task hierarchy")
            self._restructure_task_paths()

        # Emit task tree updates for TUI
        for parent_id, (added, removed) in tree_changes.items():
            if added or removed:
                self.emitter.task_tree_updated(parent_id, added, removed)

    def _validate_modifications(self, mods: dict[str, Any]) -> None:
        """Validate modifications before applying."""
        # Check that removed tasks exist and are not completed
        for task_id in mods.get("remove_tasks", []):
            if task_id not in self.state.tasks:
                raise ReplannerError(f"Cannot remove non-existent task: {task_id}")
            task = self.state.tasks[task_id]
            if task.status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                raise ReplannerError(
                    f"Cannot remove completed/failed task: {task_id} ({task.status.value})"
                )

        # Check that modified tasks exist
        for mod in mods.get("modify_tasks", []):
            task_id = mod["task_id"]
            if task_id not in self.state.tasks:
                raise ReplannerError(f"Cannot modify non-existent task: {task_id}")

        # Check that parent tasks exist for additions
        for add_spec in mods.get("add_tasks", []):
            parent_id = add_spec["parent_id"]
            if parent_id not in self.state.tasks:
                raise ReplannerError(f"Cannot add task to non-existent parent: {parent_id}")

            # Validate task type
            task_type = add_spec["type"]
            if task_type not in ["EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION"]:
                raise ReplannerError(f"Invalid task type: {task_type}")

            # BUG-011: Prevent adding IMPLEMENTATION tasks before design phase completes
            if task_type == "IMPLEMENTATION":
                design_completed = any(
                    task.type == TaskType.DESIGN and task.status == TaskStatus.COMPLETED
                    for task in self.state.tasks.values()
                )
                if not design_completed:
                    raise ReplannerError(
                        "Cannot add IMPLEMENTATION tasks before any DESIGN task completes. "
                        "EXPLORE and RESEARCH tasks must complete first, then DESIGN synthesizes "
                        "findings into an implementation approach."
                    )

    def _remove_task(self, task_id: str) -> None:
        """Remove task from tree."""
        task = self.state.tasks[task_id]

        # Remove from parent's children
        if task.parent_id:
            parent = self.state.tasks[task.parent_id]
            parent.children = [cid for cid in parent.children if cid != task_id]

        # Recursively remove all children
        for child_id in list(task.children):
            self._remove_task(child_id)

        # Remove from tasks dict
        del self.state.tasks[task_id]

        self.emitter.log_message("DEBUG", f"Removed task: {task_id} - {task.description}")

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
                    f"Ignoring unknown task field modification: {field}"
                )

        task.update_timestamp()
        self.emitter.log_message("DEBUG", f"Modified task: {task_id}")

    def _add_task(self, spec: dict[str, Any]) -> None:
        """Add new task to tree."""
        parent_id = spec["parent_id"]
        parent = self.state.tasks[parent_id]

        # Create new task
        task_id = str(uuid.uuid4())
        task_type = TaskType(spec["type"])
        description = normalize_task_description(spec["description"])
        verification_criteria = spec.get("verification_criteria", [])

        # Generate document path
        task = Task(
            id=task_id,
            type=task_type,
            description=description,
            status=TaskStatus.PENDING,
            parent_id=parent_id,
            children=[],
            document_path="",  # Will be set below
            verification_criteria=verification_criteria,
            findings_produced=False,
            replan_count=0,
        )

        # Add to state and parent's children before computing document path
        # (create_task_document_path needs task in parent.children for sibling index)
        self.state.tasks[task_id] = task
        parent.children.append(task_id)
        task.document_path = create_task_document_path(self.state, task)

        self.emitter.log_message("DEBUG", f"Added task: {task_id} - {description}")

    def _restructure_task_paths(self) -> None:
        """Restructure document paths after hierarchy changes."""
        def update_paths(task_id: str) -> None:
            task = self.state.tasks[task_id]
            task.document_path = create_task_document_path(self.state, task)
            for child_id in task.children:
                update_paths(child_id)

        # Update all paths starting from root
        update_paths(self.state.root_task_id)

    def _is_oscillating(self, current_mods: dict[str, Any]) -> bool:
        """Detect oscillation in replanning."""
        if len(self._replan_history) < OSCILLATION_WINDOW:
            return False

        # Get last N modifications (excluding current)
        recent = self._replan_history[-OSCILLATION_WINDOW:]

        # Check similarity between consecutive replans
        similar_count = 0
        for prev_mods in recent:
            if self._modifications_similar(prev_mods, current_mods):
                similar_count += 1

        return similar_count >= OSCILLATION_WINDOW - 1

    def _modifications_similar(self, mods1: dict[str, Any], mods2: dict[str, Any]) -> bool:
        """Check if two modifications are similar (indicating oscillation).

        Oscillation means the replanner is making similar changes repeatedly,
        e.g., adding then removing the same tasks. No-op replans (zero changes)
        are not counted as similar since they don't represent oscillating behavior.
        """
        m1 = mods1.get("modifications", {})
        m2 = mods2.get("modifications", {})

        add1 = len(m1.get("add_tasks", []))
        add2 = len(m2.get("add_tasks", []))
        remove1 = len(m1.get("remove_tasks", []))
        remove2 = len(m2.get("remove_tasks", []))
        modify1 = len(m1.get("modify_tasks", []))
        modify2 = len(m2.get("modify_tasks", []))

        total1 = add1 + remove1 + modify1
        total2 = add2 + remove2 + modify2

        # No-op replans don't indicate oscillation
        if total1 == 0 or total2 == 0:
            return False

        # Similar if counts are close
        similarity = 1.0 - abs(total1 - total2) / max(total1, total2)
        return similarity >= OSCILLATION_SIMILARITY_THRESHOLD
