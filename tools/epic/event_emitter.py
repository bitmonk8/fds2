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
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        """Emit when a subtask begins."""

    @abstractmethod
    def subtask_completed(self, task_id: str, status: str) -> None:
        """Emit when a subtask completes."""

    @abstractmethod
    def claude_started(self, prompt_preview: str) -> None:
        """Emit when a Claude invocation begins."""

    @abstractmethod
    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None:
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

    @abstractmethod
    def stream_text(self, text: str) -> None:
        """Emit streamed text chunk."""

    @abstractmethod
    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        """Emit tool use event."""

    @abstractmethod
    def stream_clear(self) -> None:
        """Clear stream panel."""


class NullEmitter(EventEmitter):
    """No-op emitter for CLI mode."""

    def phase_started(self, phase: str, index: int) -> None:
        pass

    def phase_completed(self, phase: str, duration_ms: int) -> None:
        pass

    def subtask_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        pass

    def subtask_completed(self, task_id: str, status: str) -> None:
        pass

    def claude_started(self, prompt_preview: str) -> None:
        pass

    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None:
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

    def stream_text(self, text: str) -> None:
        pass

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        pass

    def stream_clear(self) -> None:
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
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        from .tui.events import SubtaskStarted

        self.app.post_message(SubtaskStarted(
            task_id, parent_task_id, description, index, total
        ))

    def subtask_completed(self, task_id: str, status: str) -> None:
        from .tui.events import SubtaskCompleted

        self.app.post_message(SubtaskCompleted(task_id, status))

    def claude_started(self, prompt_preview: str) -> None:
        from .tui.events import ClaudeInvocationStarted

        self.app.post_message(ClaudeInvocationStarted(prompt_preview))

    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None:
        from .tui.events import ClaudeInvocationCompleted

        self.app.post_message(ClaudeInvocationCompleted(
            cost_usd, duration_ms, input_tokens, output_tokens, cached_tokens
        ))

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

    def stream_text(self, text: str) -> None:
        import logging
        logger = logging.getLogger("epic")
        logger.info(f"Emitter.stream_text called, text length={len(text)}")
        from .tui.events import ClaudeStreamText
        try:
            # Use call_from_thread to ensure message is processed on main thread
            self.app.call_from_thread(self.app.post_message, ClaudeStreamText(text))
            logger.info("Emitter.stream_text: message posted successfully")
        except Exception as e:
            logger.error(f"Emitter.stream_text failed: {e}")

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        from .tui.events import ClaudeStreamToolUse
        self.app.post_message(ClaudeStreamToolUse(tool_name, tool_input, status))

    def stream_clear(self) -> None:
        import logging
        logger = logging.getLogger("epic")
        logger.info("Emitter.stream_clear called")
        from .tui.events import ClaudeStreamClear
        try:
            # Use call_from_thread to ensure message is processed on main thread
            self.app.call_from_thread(self.app.post_message, ClaudeStreamClear())
            logger.info("Emitter.stream_clear: message posted successfully")
        except Exception as e:
            logger.error(f"Emitter.stream_clear failed: {e}")
