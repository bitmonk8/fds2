"""State management for epic orchestrator."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional


class Phase(Enum):
    REQUIREMENTS_CAPTURE = "REQUIREMENTS_CAPTURE"
    SETUP = "SETUP"
    REQUIREMENTS = "REQUIREMENTS"
    RESEARCH = "RESEARCH"
    MAGNITUDE = "MAGNITUDE"
    DECOMPOSE = "DECOMPOSE"
    EXECUTE = "EXECUTE"


class Status(Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Magnitude(Enum):
    SMALL = "SMALL"
    LARGE = "LARGE"


@dataclass
class TokenMetrics:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0

    def add(self, input_t: int, output_t: int, cached_t: int) -> None:
        self.input_tokens += input_t
        self.output_tokens += output_t
        self.cached_tokens += cached_t


@dataclass
class ProblemState:
    description: str = ""
    requirements: list[str] = field(default_factory=list)
    user_approved: bool = False
    requirements_document_path: str = ""
    # Intent preservation fields - prevent semantic drift
    why_intent: str = ""  # The core motivation and intent behind the task
    negative_cases: list[str] = field(default_factory=list)  # Outcomes that mean failure
    anti_patterns: list[str] = field(default_factory=list)  # Technically correct but wrong approaches
    removal_verification: list[str] = field(default_factory=list)  # What must NOT exist after completion


@dataclass
class ResearchState:
    codebase_analysis: str = ""
    external_research: str = ""
    solution_approach: str = ""


@dataclass
class SubtaskState:
    task_id: str = ""
    description: str = ""
    status: Status = Status.PENDING
    embedded_state: Optional[EpicState] = None
    verification_criteria: str = ""  # Explicit criteria that must be met
    failure_reason: str = ""  # Why the task failed (for re-planning)

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "description": self.description,
            "status": self.status.value,
            "embedded_state": self.embedded_state.to_dict() if self.embedded_state else None,
            "verification_criteria": self.verification_criteria,
            "failure_reason": self.failure_reason,
        }

    @classmethod
    def from_dict(cls, data: dict) -> SubtaskState:
        embedded_data = data.get("embedded_state")
        return cls(
            task_id=data.get("task_id", ""),
            description=data.get("description", ""),
            status=Status(data.get("status", "PENDING")),
            embedded_state=EpicState.from_dict(embedded_data) if embedded_data else None,
            verification_criteria=data.get("verification_criteria", ""),
            failure_reason=data.get("failure_reason", ""),
        )


@dataclass
class ExecutionState:
    solution_document: str = ""
    verification_attempts: int = 0
    max_verification_attempts: int = 3
    commit_hash: Optional[str] = None


@dataclass
class ErrorState:
    message: Optional[str] = None
    phase: Optional[str] = None
    recoverable: Optional[bool] = None


@dataclass
class EpicState:
    version: int = 1
    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    parent_task_id: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    phase: Phase = Phase.REQUIREMENTS_CAPTURE
    branch: str = ""
    status: Status = Status.RUNNING

    problem: ProblemState = field(default_factory=ProblemState)
    research: ResearchState = field(default_factory=ResearchState)
    magnitude: Optional[Magnitude] = None
    subtasks: list[SubtaskState] = field(default_factory=list)
    execution: ExecutionState = field(default_factory=ExecutionState)
    error: ErrorState = field(default_factory=ErrorState)
    token_metrics: TokenMetrics = field(default_factory=TokenMetrics)

    # Parent verification (after subtasks complete)
    parent_verify_attempts: int = 0

    # Inherited context for subtasks
    parent_problem_description: str = ""
    parent_research_summary: str = ""
    sibling_descriptions: list[str] = field(default_factory=list)
    verification_criteria: str = ""  # Explicit criteria for verifying task completion
    # Inherited intent for subtasks - prevents semantic drift through decomposition
    parent_why_intent: str = ""
    parent_negative_cases: list[str] = field(default_factory=list)
    parent_anti_patterns: list[str] = field(default_factory=list)
    parent_removal_verification: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "task_id": self.task_id,
            "parent_task_id": self.parent_task_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "phase": self.phase.value,
            "branch": self.branch,
            "status": self.status.value,
            "problem": asdict(self.problem),
            "research": asdict(self.research),
            "magnitude": self.magnitude.value if self.magnitude else None,
            "subtasks": [s.to_dict() for s in self.subtasks],
            "execution": asdict(self.execution),
            "error": asdict(self.error),
            "parent_verify_attempts": self.parent_verify_attempts,
            "parent_problem_description": self.parent_problem_description,
            "parent_research_summary": self.parent_research_summary,
            "sibling_descriptions": self.sibling_descriptions,
            "verification_criteria": self.verification_criteria,
            "parent_why_intent": self.parent_why_intent,
            "parent_negative_cases": self.parent_negative_cases,
            "parent_anti_patterns": self.parent_anti_patterns,
            "parent_removal_verification": self.parent_removal_verification,
        }

    @classmethod
    def from_dict(cls, data: dict) -> EpicState:
        state = cls()
        state.version = data.get("version", 1)
        state.task_id = data.get("task_id", str(uuid.uuid4()))
        state.parent_task_id = data.get("parent_task_id")
        state.created_at = data.get("created_at", datetime.now().isoformat())
        state.updated_at = data.get("updated_at", datetime.now().isoformat())
        state.phase = Phase(data.get("phase", "REQUIREMENTS_CAPTURE"))
        state.branch = data.get("branch", "")
        state.status = Status(data.get("status", "RUNNING"))

        problem_data = data.get("problem", {})
        state.problem = ProblemState(
            description=problem_data.get("description", ""),
            requirements=problem_data.get("requirements", []),
            user_approved=problem_data.get("user_approved", False),
            requirements_document_path=problem_data.get("requirements_document_path", ""),
            why_intent=problem_data.get("why_intent", ""),
            negative_cases=problem_data.get("negative_cases", []),
            anti_patterns=problem_data.get("anti_patterns", []),
            removal_verification=problem_data.get("removal_verification", []),
        )

        research_data = data.get("research", {})
        state.research = ResearchState(
            codebase_analysis=research_data.get("codebase_analysis", ""),
            external_research=research_data.get("external_research", ""),
            solution_approach=research_data.get("solution_approach", ""),
        )

        magnitude = data.get("magnitude")
        state.magnitude = Magnitude(magnitude) if magnitude else None

        state.subtasks = [
            SubtaskState.from_dict(s) for s in data.get("subtasks", [])
        ]

        execution_data = data.get("execution", {})
        state.execution = ExecutionState(
            solution_document=execution_data.get("solution_document", ""),
            verification_attempts=execution_data.get("verification_attempts", 0),
            max_verification_attempts=execution_data.get("max_verification_attempts", 3),
            commit_hash=execution_data.get("commit_hash"),
        )

        error_data = data.get("error", {})
        state.error = ErrorState(
            message=error_data.get("message"),
            phase=error_data.get("phase"),
            recoverable=error_data.get("recoverable"),
        )

        state.parent_verify_attempts = data.get("parent_verify_attempts", 0)
        state.parent_problem_description = data.get("parent_problem_description", "")
        state.parent_research_summary = data.get("parent_research_summary", "")
        state.sibling_descriptions = data.get("sibling_descriptions", [])
        state.verification_criteria = data.get("verification_criteria", "")
        state.parent_why_intent = data.get("parent_why_intent", "")
        state.parent_negative_cases = data.get("parent_negative_cases", [])
        state.parent_anti_patterns = data.get("parent_anti_patterns", [])
        state.parent_removal_verification = data.get("parent_removal_verification", [])

        return state

    def update_timestamp(self) -> None:
        self.updated_at = datetime.now().isoformat()

    def is_subtask(self) -> bool:
        return self.parent_task_id is not None


def get_epic_dir(project_root: Path) -> Path:
    """Get the .epic directory, creating it if needed."""
    epic_dir = project_root / ".epic"
    epic_dir.mkdir(parents=True, exist_ok=True)
    return epic_dir


def get_state_file_path(project_root: Path) -> Path:
    """Get path to the single state file."""
    return get_epic_dir(project_root) / "epic_state.json"


def load_state(project_root: Path, task_id: Optional[str] = None) -> Optional[EpicState]:
    """
    Load state from single file.
    If task_id is None, returns root state.
    If task_id is provided, searches for embedded subtask state.
    """
    state_file = get_state_file_path(project_root)
    if not state_file.exists():
        return None
    try:
        with open(state_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        root_state = EpicState.from_dict(data)

        if task_id is None:
            return root_state

        return _find_subtask_state(root_state, task_id)
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        raise StateCorruptionError(f"Failed to load state from {state_file}: {e}")


def _find_subtask_state(parent: EpicState, task_id: str) -> Optional[EpicState]:
    """Recursively search embedded subtask states by task_id."""
    for subtask in parent.subtasks:
        if subtask.task_id == task_id:
            return subtask.embedded_state
        if subtask.embedded_state:
            found = _find_subtask_state(subtask.embedded_state, task_id)
            if found:
                return found
    return None


def save_state(state: EpicState, project_root: Path) -> None:
    """
    Save state to single file.
    If state is a subtask, updates the embedded state in root file.
    """
    state.update_timestamp()
    state_file = get_state_file_path(project_root)

    if not state.is_subtask():
        # Root state: save directly
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state.to_dict(), f, indent=2)
    else:
        # Subtask: load root, update embedded state, save root
        root_state = load_state(project_root)
        if root_state is None:
            raise StateCorruptionError("Cannot save subtask: root state not found")

        if not _update_embedded_state(root_state, state.task_id, state):
            raise StateCorruptionError(f"Cannot save subtask: task_id {state.task_id} not found in tree")

        root_state.update_timestamp()
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(root_state.to_dict(), f, indent=2)


def _update_embedded_state(parent: EpicState, task_id: str, new_state: EpicState) -> bool:
    """Recursively find and update embedded subtask state. Returns True if found."""
    for subtask in parent.subtasks:
        if subtask.task_id == task_id:
            subtask.embedded_state = new_state
            return True
        if subtask.embedded_state:
            if _update_embedded_state(subtask.embedded_state, task_id, new_state):
                return True
    return False


def create_subtask_state(
    parent: EpicState,
    description: str,
    sibling_descriptions: list[str],
    verification_criteria: str = "",
) -> EpicState:
    """Create a new state for a subtask, inheriting context from parent.

    Subtasks start at MAGNITUDE phase to determine if they need further
    decomposition. This allows recursive breakdown of complex subtasks.
    """
    state = EpicState()
    state.parent_task_id = parent.task_id
    state.branch = parent.branch
    state.parent_problem_description = parent.problem.description
    state.parent_research_summary = parent.research.solution_approach
    state.sibling_descriptions = sibling_descriptions
    state.problem.description = description
    state.verification_criteria = verification_criteria
    # Subtasks skip requirements capture, setup, requirements, research phases
    # but still go through MAGNITUDE to allow recursive decomposition
    state.phase = Phase.MAGNITUDE
    # Do NOT preset magnitude - let MAGNITUDE phase determine it
    state.magnitude = None
    # Copy parent's research for context
    state.research.solution_approach = parent.research.solution_approach
    # Inherit intent fields from parent - prevents semantic drift through decomposition
    state.parent_why_intent = parent.problem.why_intent
    state.parent_negative_cases = parent.problem.negative_cases.copy()
    state.parent_anti_patterns = parent.problem.anti_patterns.copy()
    state.parent_removal_verification = parent.problem.removal_verification.copy()
    return state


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
