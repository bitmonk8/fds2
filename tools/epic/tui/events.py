"""Custom Textual messages for epic TUI."""

from __future__ import annotations

from typing import Optional

from textual.message import Message


class PhaseStarted(Message):
    """Emitted when a phase begins."""

    def __init__(self, phase: str, phase_index: int) -> None:
        self.phase = phase
        self.phase_index = phase_index
        super().__init__()


class PhaseCompleted(Message):
    """Emitted when a phase completes."""

    def __init__(self, phase: str, duration_ms: int) -> None:
        self.phase = phase
        self.duration_ms = duration_ms
        super().__init__()


class SubtaskStarted(Message):
    """Emitted when a subtask begins."""

    def __init__(
        self, task_id: str, description: str, index: int, total: int
    ) -> None:
        self.task_id = task_id
        self.description = description
        self.index = index
        self.total = total
        super().__init__()


class SubtaskCompleted(Message):
    """Emitted when a subtask completes."""

    def __init__(self, task_id: str, status: str) -> None:
        self.task_id = task_id
        self.status = status
        super().__init__()


class ClaudeInvocationStarted(Message):
    """Emitted when a Claude invocation begins."""

    def __init__(self, prompt_preview: str) -> None:
        self.prompt_preview = prompt_preview
        super().__init__()


class ClaudeInvocationCompleted(Message):
    """Emitted when a Claude invocation completes."""

    def __init__(self, cost_usd: float, duration_ms: int) -> None:
        self.cost_usd = cost_usd
        self.duration_ms = duration_ms
        super().__init__()


class ActivityUpdate(Message):
    """Emitted for general activity updates."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__()


class LogMessage(Message):
    """Emitted for log entries."""

    def __init__(self, level: str, message: str, timestamp: str) -> None:
        self.level = level
        self.message = message
        self.timestamp = timestamp
        super().__init__()


class StateUpdated(Message):
    """Emitted when orchestrator state changes."""

    def __init__(
        self,
        branch: Optional[str],
        problem: Optional[str],
        phase: Optional[str],
        magnitude: Optional[str],
        status: Optional[str],
    ) -> None:
        self.branch = branch
        self.problem = problem
        self.phase = phase
        self.magnitude = magnitude
        self.status = status
        super().__init__()


class OrchestratorComplete(Message):
    """Emitted when the orchestrator finishes."""

    def __init__(self, success: bool, error: Optional[str] = None) -> None:
        self.success = success
        self.error = error
        super().__init__()
