"""Base task class for all task types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from ..agent import AgentContext
from ..document_store import DocumentStoreReader, DocumentStoreWriter
from ..event_emitter import EventEmitter
from ..state import EpicState, Task, TaskStatus


def format_context_section(visible_context: str, label: str = "VISIBLE CONTEXT") -> str:
    """Format visible context into a prompt section with label.

    Args:
        visible_context: The context content (may be empty).
        label: Section header (default: "VISIBLE CONTEXT").

    Returns:
        Formatted section with label, or empty string if no context.
    """
    if not visible_context:
        return ""
    return f"\n\n{label}:\n{visible_context}\n"


class DiscoveryCategory(str, Enum):
    """Classification of implementation discoveries."""

    OBSERVATION = "observation"
    NEW_WORK = "new_work"
    DESIGN_INVALIDATED = "design_invalidated"
    KNOWLEDGE_GAP = "knowledge_gap"
    SCOPE_EXCEEDED = "scope_exceeded"


class DiscoveryItem(BaseModel):
    """A single discovery made during implementation."""

    summary: str = Field(description="What was discovered")
    category: DiscoveryCategory = Field(
        description=(
            "observation=informational only (no replan), "
            "new_work=new tasks needed, "
            "design_invalidated=design assumptions broken, "
            "knowledge_gap=critical unknowns found, "
            "scope_exceeded=actual changes exceed planner estimates (immediate replan)"
        )
    )


@dataclass
class TaskExecutionResult:
    """Result of task execution."""

    success: bool
    status: TaskStatus
    documents_produced: bool  # True if information was recorded to DocumentStore
    error_message: str | None = None
    discoveries: list[DiscoveryItem] = field(default_factory=list)


class BaseTask(ABC):
    """Base class for all task types."""

    # Subclasses must define their execution phases for TUI display
    PHASES: ClassVar[list[str]] = ["Executing"]

    def __init__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        context: AgentContext,
        emitter: EventEmitter,
    ):
        self.state = state
        self.task = task
        self.project_root = project_root
        self.context = context
        self.emitter = emitter

    def get_phases(self) -> list[str]:
        """Get the execution phases for this task.

        Override in subclasses that need dynamic phases based on context
        (e.g., ImplementationTask and VerifyTask need phases from verification config).

        Returns:
            List of phase names in execution order.
        """
        return self.PHASES

    @abstractmethod
    async def execute(self) -> TaskExecutionResult:
        """Execute the task.

        Returns TaskExecutionResult with:
        - success: True if task completed successfully
        - status: Final task status (COMPLETED, FAILED)
        - documents_produced: True if findings were recorded to DocumentStore
        - error_message: Optional error description if failed
        """
        pass

    @abstractmethod
    async def verify(self) -> tuple[bool, str | None]:
        """Verify task output.

        Returns (success, error_message).
        """
        pass

    def create_reader(self) -> DocumentStoreReader:
        """Create a read-only document accessor for this task.

        Use when the agent needs to search documents but not record new information.
        """
        return DocumentStoreReader(self.context.document_store)

    def create_writer(self) -> DocumentStoreWriter:
        """Create a read+write document accessor for this task.

        Use when the agent needs to both search and record documents.
        The writer uses this task's ID for changelog attribution.
        """
        return DocumentStoreWriter(self.context.document_store, self.task.id)

    async def get_visible_context(self) -> str:
        """Get project context relevant to this task via DocumentStoreReader."""
        reader = self.create_reader()
        result = await reader.query(
            context=f"Task: {self.task.description}\nType: {self.task.type.value}"
        )
        return result.extract

    def get_requirements(self) -> str:
        """Get requirements document content from .epic/docs/REQUIREMENTS.md."""
        req_path = self.project_root / ".epic" / "docs" / "REQUIREMENTS.md"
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
