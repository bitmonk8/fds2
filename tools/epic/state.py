"""State management for epic orchestrator - new task-based model."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from epic.agent.metrics import AgentMetrics

# Epic directory constants - single source of truth for paths
EPIC_DIR = ".epic"
EPIC_LOCAL_DIR = f"{EPIC_DIR}/local"

# Deterministic path ensures reproducible state across resume
REQUIREMENTS_PATH = f"{EPIC_DIR}/REQUIREMENTS.md"


class TaskType(Enum):
    """Task type determines execution behavior and verification."""

    GROUP = "GROUP"  # Container task for organizing children (never executes)
    RESEARCH = "RESEARCH"
    DESIGN = "DESIGN"
    IMPLEMENTATION = "IMPLEMENTATION"
    PLAN = "PLAN"
    VERIFY = "VERIFY"  # Verify conditions, run tests/build/lint, check success criteria


class TaskStatus(Enum):
    """Task status tracks execution state."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class PhaseStatus(Enum):
    """Status of a task execution phase."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class PhaseInfo:
    """Information about a task execution phase."""

    name: str
    status: PhaseStatus = PhaseStatus.PENDING

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status.value}

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> PhaseInfo:
        return cls(name=data["name"], status=PhaseStatus(data["status"]))


@dataclass
class CurrentExecution:
    """Tracks internal phases of the currently executing task.

    Only applies to the current task - not pending/completed/failed tasks.
    This is transient state (not persisted) used for TUI display.
    """

    task_id: str
    phases: list[PhaseInfo]
    current_phase_index: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "phases": [p.to_dict() for p in self.phases],
            "current_phase_index": self.current_phase_index,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CurrentExecution:
        return cls(
            task_id=data["task_id"],
            phases=[PhaseInfo.from_dict(p) for p in data["phases"]],
            current_phase_index=data.get("current_phase_index", 0),
        )

    def start_phase(self, index: int) -> None:
        """Mark phase at index as in_progress."""
        if 0 <= index < len(self.phases):
            self.current_phase_index = index
            self.phases[index].status = PhaseStatus.IN_PROGRESS

    def complete_phase(self, index: int, success: bool = True) -> None:
        """Mark phase at index as completed or failed."""
        if 0 <= index < len(self.phases):
            self.phases[index].status = PhaseStatus.COMPLETED if success else PhaseStatus.FAILED

    def get_phases_for_event(self) -> list[dict[str, str]]:
        """Get phases in format suitable for event emission."""
        return [p.to_dict() for p in self.phases]

    def insert_phase_after(self, after_index: int, name: str) -> int:
        """Insert a new pending phase after the given index.

        Args:
            after_index: Index of the phase to insert after
            name: Name of the new phase

        Returns:
            Index of the newly inserted phase
        """
        new_phase = PhaseInfo(name=name)
        insert_at = after_index + 1
        self.phases.insert(insert_at, new_phase)
        return insert_at

    def delete_phases_from(self, start_index: int) -> None:
        """Delete all phases from start_index to end, keeping the last phase.

        Used to clean up incomplete verification phases before inserting
        a new verification cycle. The last phase (typically Committing)
        is preserved.

        Args:
            start_index: Index to start deletion from (inclusive)
        """
        if start_index >= len(self.phases) - 1:
            return  # Nothing to delete (or would delete last phase)

        # Keep phases before start_index and the last phase
        self.phases = [*self.phases[:start_index], self.phases[-1]]

    def insert_phases_before_last(self, phase_names: list[str]) -> int:
        """Insert multiple pending phases before the last phase.

        Used to insert a complete verification cycle (Fix, Quick Build,
        Review, Build, Lint, Test) before Committing.

        Args:
            phase_names: List of phase names to insert

        Returns:
            Index of the first inserted phase
        """
        if not phase_names:
            return len(self.phases) - 1

        insert_at = len(self.phases) - 1  # Before the last phase
        new_phases = [PhaseInfo(name=name) for name in phase_names]
        self.phases = [*self.phases[:insert_at], *new_phases, self.phases[-1]]
        return insert_at


@dataclass
class Task:
    """Task in the execution tree."""

    id: str
    type: TaskType
    name: str  # Short, folder-safe identifier (lowercase alphanumeric + hyphens)
    description: str
    status: TaskStatus
    parent_id: str | None
    children: list[str]
    verification_criteria: list[str]
    documents_produced: bool  # True if FINDINGS.md or DESIGN.md was created/updated
    discovery_scope: str | None = None  # Only used by RESEARCH tasks
    # Structured discoveries from IMPLEMENTATION tasks (list of {summary, category} dicts).
    # Persisted so the subsequent PLAN task can receive classified context.
    actionable_discoveries: list[dict[str, str]] = field(default_factory=list)
    retry_count: int = 0  # Retry attempts after failure without findings
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    # PLAN task retry context (persisted for resume)
    verification_attempts: int = 0  # Current verification attempt count
    replan_history: list[dict] = field(default_factory=list)  # Previous plan outputs
    last_rejected_plan: dict | None = None  # Most recent rejected plan
    last_rejection_reason: str | None = None  # Reason for last rejection
    # Complexity estimate from planner (IMPLEMENTATION tasks only)
    complexity: dict[str, int] | None = None
    # Haiku-summarized fix loop changelog (S6). Stored on failed IMPLEMENTATION
    # tasks so the planner can see what was tried and why it failed (S5).
    changelog_summary: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "type": self.type.value,
            "name": self.name,
            "description": self.description,
            "status": self.status.value,
            "parent_id": self.parent_id,
            "children": self.children,
            "verification_criteria": self.verification_criteria,
            "documents_produced": self.documents_produced,
            "retry_count": self.retry_count,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        # Only include discovery_scope if set (saves space)
        if self.discovery_scope is not None:
            result["discovery_scope"] = self.discovery_scope
        if self.actionable_discoveries:
            result["actionable_discoveries"] = self.actionable_discoveries
        # Only include PLAN retry context if non-default (saves space)
        if self.verification_attempts > 0:
            result["verification_attempts"] = self.verification_attempts
        if self.replan_history:
            result["replan_history"] = self.replan_history
        if self.last_rejected_plan:
            result["last_rejected_plan"] = self.last_rejected_plan
        if self.last_rejection_reason:
            result["last_rejection_reason"] = self.last_rejection_reason
        if self.complexity is not None:
            result["complexity"] = self.complexity
        if self.changelog_summary:
            result["changelog_summary"] = self.changelog_summary
        return result

    @classmethod
    def from_dict(cls, data: dict) -> Task:
        return cls(
            id=data["id"],
            type=TaskType(data["type"]),
            name=data["name"],
            description=data["description"],
            status=TaskStatus(data["status"]),
            parent_id=data.get("parent_id"),
            children=data.get("children", []),
            verification_criteria=data.get("verification_criteria", []),
            # Backward compat: old state files use findings_produced
            documents_produced=data.get("documents_produced", data.get("findings_produced", False)),
            discovery_scope=data.get("discovery_scope"),
            actionable_discoveries=data.get("actionable_discoveries", []),
            retry_count=data.get("retry_count", 0),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
            # PLAN task retry context
            verification_attempts=data.get("verification_attempts", 0),
            replan_history=data.get("replan_history", []),
            last_rejected_plan=data.get("last_rejected_plan"),
            last_rejection_reason=data.get("last_rejection_reason"),
            complexity=data.get("complexity"),
            changelog_summary=data.get("changelog_summary"),
        )

    def update_timestamp(self) -> None:
        self.updated_at = datetime.now().isoformat()


@dataclass
class EpicState:
    """Epic execution state with task tree."""

    schema_version: int
    epic_run_id: str  # Unique identifier for this epic execution
    requirements_path: str
    tasks: dict[str, Task]
    root_task_id: str
    current_task_id: str | None
    replan_count: int
    branch: str
    agent_metrics: AgentMetrics = field(default_factory=AgentMetrics)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    # Transient state for TUI (not persisted to disk)
    current_execution: CurrentExecution | None = field(default=None, repr=False)

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "epic_run_id": self.epic_run_id,
            "requirements_path": self.requirements_path,
            "tasks": {task_id: task.to_dict() for task_id, task in self.tasks.items()},
            "root_task_id": self.root_task_id,
            "current_task_id": self.current_task_id,
            "replan_count": self.replan_count,
            "branch": self.branch,
            "agent_metrics": self.agent_metrics.to_dict(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> EpicState:
        tasks = {task_id: Task.from_dict(task_data) for task_id, task_data in data["tasks"].items()}
        agent_metrics_data = data.get("agent_metrics", {})
        return cls(
            schema_version=data["schema_version"],
            epic_run_id=data.get("epic_run_id", data.get("task_id", "")),  # Backward compat
            requirements_path=data["requirements_path"],
            tasks=tasks,
            root_task_id=data["root_task_id"],
            current_task_id=data.get("current_task_id"),
            replan_count=data.get("replan_count", 0),
            branch=data["branch"],
            agent_metrics=AgentMetrics.from_dict(agent_metrics_data),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
        )

    def update_timestamp(self) -> None:
        self.updated_at = datetime.now().isoformat()

    def get_task(self, task_id: str) -> Task | None:
        return self.tasks.get(task_id)

    def get_root_task(self) -> Task:
        return self.tasks[self.root_task_id]

    def get_current_task(self) -> Task | None:
        if self.current_task_id:
            return self.tasks.get(self.current_task_id)
        return None

    def get_parent(self, task: Task) -> Task | None:
        if task.parent_id:
            return self.tasks.get(task.parent_id)
        return None

    def get_ancestors(self, task: Task) -> list[Task]:
        """Get all ancestors from parent to root."""
        ancestors = []
        current = task
        while current.parent_id:
            parent = self.get_parent(current)
            if not parent:
                break
            ancestors.append(parent)
            current = parent
        return ancestors

    def get_preceding_siblings(self, task: Task) -> list[Task]:
        """Get siblings that appear before this task in execution order.

        Siblings are tasks with the same parent. Preceding siblings are those
        that appear earlier in the parent's children list (and thus execute first).

        This is used for document visibility - a DESIGN task should see the
        output of preceding RESEARCH tasks.
        """
        if not task.parent_id:
            return []

        parent = self.get_parent(task)
        if not parent:
            return []

        preceding = []
        for child_id in parent.children:
            if child_id == task.id:
                # Stop when we reach the current task
                break
            child = self.tasks.get(child_id)
            if child:
                preceding.append(child)

        return preceding

    def get_document_path(self, task: Task) -> str:
        """Compute document path for a task based on hierarchy using task names.

        Returns relative path like "root" or "root/research" or "root/impl/add-auth"
        """
        if task.parent_id is None:
            return task.name

        # Build path from ancestors (root first) using task names
        ancestors = self.get_ancestors(task)
        ancestors.reverse()  # Root first

        # Path is: ancestor_names... / task_name
        path_parts = [ancestor.name for ancestor in ancestors]
        path_parts.append(task.name)
        return "/".join(path_parts)

    def get_children(self, task: Task) -> list[Task]:
        """Get direct children in order."""
        return [self.tasks[child_id] for child_id in task.children if child_id in self.tasks]

    def get_structural_map(self, task: Task) -> list[dict[str, Any]]:
        """Build structural map showing task position in tree.

        Returns list of levels from root to current task's parent,
        each with the siblings at that level.
        """
        levels: list[dict[str, Any]] = []

        # Build ancestor chain (root first)
        ancestors = self.get_ancestors(task)
        ancestors.reverse()  # Root first

        # For each ancestor, show its siblings
        for ancestor in ancestors:
            parent = self.get_parent(ancestor)
            if parent:
                siblings = self.get_children(parent)
                level: dict[str, Any] = {
                    "parent_name": parent.name,
                    "siblings": [
                        {
                            "name": s.name,
                            "type": s.type.value,
                            "status": s.status.value,
                            "is_current_ancestor": s.id == ancestor.id,
                        }
                        for s in siblings
                    ],
                }
                levels.append(level)

        # Add current level (task's siblings)
        parent = self.get_parent(task)
        if parent:
            siblings = self.get_children(parent)
            level = {
                "parent_name": parent.name,
                "siblings": [
                    {
                        "name": s.name,
                        "type": s.type.value,
                        "status": s.status.value,
                        "is_current": s.id == task.id,
                    }
                    for s in siblings
                ],
            }
            levels.append(level)

        return levels

    def get_next_pending_task(self) -> Task | None:
        """Get next pending task in depth-first order.

        GROUP tasks are skipped as they don't execute directly - they
        complete automatically when all children complete.
        """

        def _traverse(task: Task) -> Task | None:
            # Skip GROUP tasks - they complete via children, not direct execution
            if task.status == TaskStatus.PENDING and task.type != TaskType.GROUP:
                return task
            for child_id in task.children:
                child = self.tasks.get(child_id)
                if child:
                    result = _traverse(child)
                    if result:
                        return result
            return None

        root = self.get_root_task()
        return _traverse(root)

    def complete_finished_group_tasks(self) -> list[Task]:
        """Mark GROUP tasks as COMPLETED when all children are done.

        Returns list of GROUP tasks that were completed.
        """
        completed = []

        def _check_group(task: Task) -> None:
            if task.type != TaskType.GROUP or task.status != TaskStatus.PENDING:
                return

            # Check all children recursively first
            for child_id in task.children:
                child = self.tasks.get(child_id)
                if child:
                    _check_group(child)

            # Now check if all children are completed
            children = self.get_children(task)
            if children and all(c.status == TaskStatus.COMPLETED for c in children):
                task.status = TaskStatus.COMPLETED
                task.update_timestamp()
                completed.append(task)

        root = self.get_root_task()
        _check_group(root)
        return completed


CURRENT_SCHEMA_VERSION = 7


def get_epic_dir(project_root: Path) -> Path:
    """Get the .epic directory, creating it if needed."""
    epic_dir = project_root / EPIC_DIR
    epic_dir.mkdir(parents=True, exist_ok=True)
    return epic_dir


def get_state_file_path(project_root: Path) -> Path:
    """Get path to state.json."""
    return get_epic_dir(project_root) / "state.json"


def load_state(project_root: Path) -> EpicState | None:
    """Load state from state.json.

    Resets any RUNNING tasks to PENDING on load, since a task left in
    RUNNING state indicates the process crashed mid-execution.
    """
    state_file = get_state_file_path(project_root)
    if not state_file.exists():
        return None
    try:
        with open(state_file, encoding="utf-8") as f:
            data = json.load(f)

        schema_version = data.get("schema_version", 1)
        if schema_version != CURRENT_SCHEMA_VERSION:
            raise StateVersionError(
                f"State schema version {schema_version} does not match current version {CURRENT_SCHEMA_VERSION}. "
                "Cannot resume from incompatible state."
            )

        state = EpicState.from_dict(data)

        # Reset any RUNNING tasks to PENDING (indicates crashed mid-execution)
        reset_count = _reset_running_tasks(state)
        if reset_count > 0:
            # Save state with reset tasks
            save_state(state, project_root)

        return state
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        raise StateCorruptionError(f"Failed to load state from {state_file}: {e}") from e


def _reset_running_tasks(state: EpicState) -> int:
    """Reset any RUNNING tasks to PENDING.

    Called on state load to handle tasks that were interrupted mid-execution.

    Returns:
        Number of tasks reset
    """
    reset_count = 0
    for task in state.tasks.values():
        if task.status == TaskStatus.RUNNING:
            task.status = TaskStatus.PENDING
            task.update_timestamp()
            reset_count += 1
    return reset_count


def save_state(state: EpicState, project_root: Path) -> None:
    """Save state to state.json."""
    state.update_timestamp()
    state_file = get_state_file_path(project_root)
    with open(state_file, "w", encoding="utf-8") as f:
        json.dump(state.to_dict(), f, indent=2)


def cleanup_state_file(project_root: Path) -> bool:
    """Delete state file on successful completion. Returns True if deleted."""
    state_file = get_state_file_path(project_root)
    if state_file.exists():
        state_file.unlink()
        return True
    return False


class StateCorruptionError(Exception):
    """Raised when state file is corrupted or invalid."""

    pass


class StateVersionError(Exception):
    """Raised when state schema version is incompatible."""

    pass
