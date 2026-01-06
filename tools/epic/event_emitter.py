"""Event emission for TUI integration."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from textual.app import App


class EventEmitter(ABC):
    """Abstract base for emitting orchestrator events to TUI."""

    @abstractmethod
    def phase_started(self, phase: str, index: int) -> None:
        """Emit when a phase begins."""

    @abstractmethod
    def phase_completed(self, phase: str, duration_ms: int) -> None:
        """Emit when a phase completes."""

    @abstractmethod
    def subtask_started(
        self, task_id: str, description: str, index: int, total: int
    ) -> None:
        """Emit when a subtask begins."""

    @abstractmethod
    def subtask_completed(self, task_id: str, status: str) -> None:
        """Emit when a subtask completes."""

    @abstractmethod
    def claude_started(self, prompt_preview: str) -> None:
        """Emit when a Claude invocation begins."""

    @abstractmethod
    def claude_completed(self, cost_usd: float, duration_ms: int) -> None:
        """Emit when a Claude invocation completes."""

    @abstractmethod
    def activity_update(self, message: str) -> None:
        """Emit a general activity update."""

    @abstractmethod
    def state_updated(
        self,
        branch: Optional[str],
        problem: Optional[str],
        phase: Optional[str],
        magnitude: Optional[str],
        status: Optional[str],
    ) -> None:
        """Emit when state is updated."""


class NullEmitter(EventEmitter):
    """No-op emitter for CLI mode."""

    def phase_started(self, phase: str, index: int) -> None:
        pass

    def phase_completed(self, phase: str, duration_ms: int) -> None:
        pass

    def subtask_started(
        self, task_id: str, description: str, index: int, total: int
    ) -> None:
        pass

    def subtask_completed(self, task_id: str, status: str) -> None:
        pass

    def claude_started(self, prompt_preview: str) -> None:
        pass

    def claude_completed(self, cost_usd: float, duration_ms: int) -> None:
        pass

    def activity_update(self, message: str) -> None:
        pass

    def state_updated(
        self,
        branch: Optional[str],
        problem: Optional[str],
        phase: Optional[str],
        magnitude: Optional[str],
        status: Optional[str],
    ) -> None:
        pass


class TUIEmitter(EventEmitter):
    """Emitter that posts messages to Textual app."""

    def __init__(self, app: "App"):
        self.app = app

    def phase_started(self, phase: str, index: int) -> None:
        from .tui.events import PhaseStarted

        self.app.post_message(PhaseStarted(phase, index))

    def phase_completed(self, phase: str, duration_ms: int) -> None:
        from .tui.events import PhaseCompleted

        self.app.post_message(PhaseCompleted(phase, duration_ms))

    def subtask_started(
        self, task_id: str, description: str, index: int, total: int
    ) -> None:
        from .tui.events import SubtaskStarted

        self.app.post_message(SubtaskStarted(task_id, description, index, total))

    def subtask_completed(self, task_id: str, status: str) -> None:
        from .tui.events import SubtaskCompleted

        self.app.post_message(SubtaskCompleted(task_id, status))

    def claude_started(self, prompt_preview: str) -> None:
        from .tui.events import ClaudeInvocationStarted

        self.app.post_message(ClaudeInvocationStarted(prompt_preview))

    def claude_completed(self, cost_usd: float, duration_ms: int) -> None:
        from .tui.events import ClaudeInvocationCompleted

        self.app.post_message(ClaudeInvocationCompleted(cost_usd, duration_ms))

    def activity_update(self, message: str) -> None:
        from .tui.events import ActivityUpdate

        self.app.post_message(ActivityUpdate(message))

    def state_updated(
        self,
        branch: Optional[str],
        problem: Optional[str],
        phase: Optional[str],
        magnitude: Optional[str],
        status: Optional[str],
    ) -> None:
        from .tui.events import StateUpdated

        self.app.post_message(StateUpdated(branch, problem, phase, magnitude, status))
