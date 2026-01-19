"""Base task class for all task types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..state import EpicState, Task, TaskStatus
from ..claude_client import ClaudeClient
from ..event_emitter import EventEmitter


@dataclass
class TaskExecutionResult:
    """Result of task execution."""
    success: bool
    status: TaskStatus
    findings_produced: bool
    error_message: Optional[str] = None


class BaseTask(ABC):
    """Base class for all task types."""

    def __init__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        claude_client: ClaudeClient,
        emitter: EventEmitter,
    ):
        self.state = state
        self.task = task
        self.project_root = project_root
        self.claude_client = claude_client
        self.emitter = emitter

    @abstractmethod
    async def execute(self) -> TaskExecutionResult:
        """Execute the task.

        Returns TaskExecutionResult with:
        - success: True if task completed successfully
        - status: Final task status (COMPLETED, FAILED, NEEDS_REPLAN)
        - findings_produced: True if NEW_*.md files were created
        - error_message: Optional error description if failed
        """
        pass

    @abstractmethod
    async def verify(self) -> tuple[bool, Optional[str]]:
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

    def track_tokens(self, response) -> None:
        """Track token usage from ClaudeResponse.

        Updates task.token_metrics with tokens from the response.
        Orchestrator will aggregate these into state.token_metrics.
        """
        self.task.token_metrics.add(
            response.input_tokens,
            response.output_tokens,
            response.cached_tokens,
        )
