"""State management for epic orchestrator - new task-based model."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional


class TaskType(Enum):
    """Task type determines execution behavior and verification."""
    EXPLORE = "EXPLORE"
    RESEARCH = "RESEARCH"
    DESIGN = "DESIGN"
    IMPLEMENTATION = "IMPLEMENTATION"


class TaskStatus(Enum):
    """Task status tracks execution state."""
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    NEEDS_REPLAN = "NEEDS_REPLAN"


@dataclass
class TokenMetrics:
    """Token usage tracking."""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0

    def add(self, input_t: int, output_t: int, cached_t: int) -> None:
        self.input_tokens += input_t
        self.output_tokens += output_t
        self.cached_tokens += cached_t

    def to_dict(self) -> dict:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
        }

    @classmethod
    def from_dict(cls, data: dict) -> TokenMetrics:
        return cls(
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            cached_tokens=data.get("cached_tokens", 0),
        )


@dataclass
class Task:
    """Task in the execution tree."""
    id: str
    type: TaskType
    description: str
    status: TaskStatus
    parent_id: Optional[str]
    children: list[str]
    document_path: str
    verification_criteria: list[str]
    findings_produced: bool
    replan_count: int
    token_metrics: TokenMetrics = field(default_factory=TokenMetrics)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type.value,
            "description": self.description,
            "status": self.status.value,
            "parent_id": self.parent_id,
            "children": self.children,
            "document_path": self.document_path,
            "verification_criteria": self.verification_criteria,
            "findings_produced": self.findings_produced,
            "replan_count": self.replan_count,
            "token_metrics": self.token_metrics.to_dict(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Task:
        token_metrics_data = data.get("token_metrics", {})
        return cls(
            id=data["id"],
            type=TaskType(data["type"]),
            description=data["description"],
            status=TaskStatus(data["status"]),
            parent_id=data.get("parent_id"),
            children=data.get("children", []),
            document_path=data["document_path"],
            verification_criteria=data.get("verification_criteria", []),
            findings_produced=data.get("findings_produced", False),
            replan_count=data.get("replan_count", 0),
            token_metrics=TokenMetrics.from_dict(token_metrics_data),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
        )

    def update_timestamp(self) -> None:
        self.updated_at = datetime.now().isoformat()


@dataclass
class EpicState:
    """Epic execution state with task tree."""
    schema_version: int
    task_id: str  # Epic run ID (matches NEW_EPIC.md spec)
    requirements_path: str
    tasks: dict[str, Task]
    root_task_id: str
    current_task_id: Optional[str]
    replan_count: int
    branch: str
    token_metrics: TokenMetrics = field(default_factory=TokenMetrics)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "task_id": self.task_id,
            "requirements_path": self.requirements_path,
            "tasks": {task_id: task.to_dict() for task_id, task in self.tasks.items()},
            "root_task_id": self.root_task_id,
            "current_task_id": self.current_task_id,
            "replan_count": self.replan_count,
            "branch": self.branch,
            "token_metrics": self.token_metrics.to_dict(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> EpicState:
        tasks = {
            task_id: Task.from_dict(task_data)
            for task_id, task_data in data["tasks"].items()
        }
        token_metrics_data = data.get("token_metrics", {})
        return cls(
            schema_version=data["schema_version"],
            task_id=data["task_id"],
            requirements_path=data["requirements_path"],
            tasks=tasks,
            root_task_id=data["root_task_id"],
            current_task_id=data.get("current_task_id"),
            replan_count=data.get("replan_count", 0),
            branch=data["branch"],
            token_metrics=TokenMetrics.from_dict(token_metrics_data),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
        )

    def update_timestamp(self) -> None:
        self.updated_at = datetime.now().isoformat()

    def get_task(self, task_id: str) -> Optional[Task]:
        return self.tasks.get(task_id)

    def get_root_task(self) -> Task:
        return self.tasks[self.root_task_id]

    def get_current_task(self) -> Optional[Task]:
        if self.current_task_id:
            return self.tasks.get(self.current_task_id)
        return None

    def get_parent(self, task: Task) -> Optional[Task]:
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

    def get_children(self, task: Task) -> list[Task]:
        """Get direct children in order."""
        return [self.tasks[child_id] for child_id in task.children if child_id in self.tasks]

    def get_next_pending_task(self) -> Optional[Task]:
        """Get next pending task in depth-first order."""
        def _traverse(task: Task) -> Optional[Task]:
            if task.status == TaskStatus.PENDING:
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


CURRENT_SCHEMA_VERSION = 2


def get_epic_dir(project_root: Path) -> Path:
    """Get the .epic directory, creating it if needed."""
    epic_dir = project_root / ".epic"
    epic_dir.mkdir(parents=True, exist_ok=True)
    return epic_dir


def get_state_file_path(project_root: Path) -> Path:
    """Get path to state.json."""
    return get_epic_dir(project_root) / "state.json"


def load_state(project_root: Path) -> Optional[EpicState]:
    """Load state from state.json."""
    state_file = get_state_file_path(project_root)
    if not state_file.exists():
        return None
    try:
        with open(state_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        schema_version = data.get("schema_version", 1)
        if schema_version != CURRENT_SCHEMA_VERSION:
            raise StateVersionError(
                f"State schema version {schema_version} does not match current version {CURRENT_SCHEMA_VERSION}. "
                "Cannot resume from incompatible state."
            )

        return EpicState.from_dict(data)
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        raise StateCorruptionError(f"Failed to load state from {state_file}: {e}")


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
