"""Base task class for all task types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from ..agent import AgentFactory
from ..event_emitter import EventEmitter
from ..state import EpicState, Task, TaskStatus


@dataclass
class TaskExecutionResult:
    """Result of task execution."""

    success: bool
    status: TaskStatus
    documents_produced: bool  # True if NEW_FINDINGS.md or NEW_DESIGN.md was created
    error_message: str | None = None


class BaseTask(ABC):
    """Base class for all task types."""

    # Subclasses must define their execution phases for TUI display
    PHASES: ClassVar[list[str]] = ["Executing"]

    def __init__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        agent_factory: AgentFactory,
        emitter: EventEmitter,
    ):
        self.state = state
        self.task = task
        self.project_root = project_root
        self.agent_factory = agent_factory
        self.emitter = emitter

    @abstractmethod
    async def execute(self) -> TaskExecutionResult:
        """Execute the task.

        Returns TaskExecutionResult with:
        - success: True if task completed successfully
        - status: Final task status (COMPLETED, FAILED)
        - documents_produced: True if NEW_*.md files were created
        - error_message: Optional error description if failed
        """
        pass

    @abstractmethod
    async def verify(self) -> tuple[bool, str | None]:
        """Verify task output.

        Returns (success, error_message).
        """
        pass

    def get_visible_context(self) -> dict[str, str]:
        """Get visible context for this task (self + ancestors)."""
        from ..documents import get_visible_documents

        return get_visible_documents(self.state, self.task, self.project_root)

    def get_requirements(self) -> str:
        """Get requirements document content."""
        req_path = self.project_root / self.state.requirements_path
        if req_path.exists():
            return req_path.read_text(encoding="utf-8")
        return ""

    def _start_phase(self, phase_index: int) -> None:
        """Mark a phase as in_progress and emit event.

        Args:
            phase_index: Index of the phase to start (0-based)
        """
        if self.state.current_execution is None:
            return
        self.state.current_execution.start_phase(phase_index)
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=phase_index,
        )

    def _complete_phase(self, phase_index: int, success: bool = True) -> None:
        """Mark a phase as completed/failed and emit event.

        Args:
            phase_index: Index of the phase to complete (0-based)
            success: True if phase completed successfully
        """
        if self.state.current_execution is None:
            return
        self.state.current_execution.complete_phase(phase_index, success)
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )
