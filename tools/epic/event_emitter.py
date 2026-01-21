"""Event emission for TUI integration."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from textual.app import App


class EventEmitter(ABC):
    """Abstract base for emitting orchestrator events to TUI."""

    @abstractmethod
    def phase_started(self, phase: str, index: int, task_id: str | None = None) -> None:
        """Emit when a phase begins."""

    @abstractmethod
    def phase_completed(self, phase: str, duration_ms: int, task_id: str | None = None) -> None:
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
    def task_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        task_type: str,
        description: str,
        index: int,
        total: int,
    ) -> None:
        """Emit when a task begins (new task-based model)."""

    @abstractmethod
    def task_completed(self, task_id: str, status: str, duration_ms: int = 0) -> None:
        """Emit when a task completes (new task-based model)."""

    @abstractmethod
    def task_tree_updated(
        self,
        parent_task_id: str,
        children_added: list[tuple[str, str, str]],  # (task_id, task_type, description)
        children_removed: list[str] | None = None,
    ) -> None:
        """Emit when task tree structure changes (children added/removed)."""

    @abstractmethod
    def claude_started(self, prompt: str) -> None:
        """Emit when a Claude invocation begins.

        Args:
            prompt: The full prompt being sent to Claude. Emitters may truncate for display.
        """

    @abstractmethod
    def claude_completed(
        self,
        model: str,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        metrics: dict[str, dict] | None = None,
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

    @abstractmethod
    def execute_sub_phase_started(self, task_id: str, sub_phase: str) -> None:
        """Emit when an execute sub-phase begins."""

    @abstractmethod
    def execute_sub_phase_completed(self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True) -> None:
        """Emit when an execute sub-phase completes."""

    @abstractmethod
    def verify_step_started(self, task_id: str, step_name: str) -> None:
        """Emit when a verification step (build/lint/test) begins."""

    @abstractmethod
    def verify_step_completed(self, task_id: str, step_name: str, success: bool, duration_ms: int) -> None:
        """Emit when a verification step completes."""

    @abstractmethod
    def replan_started(
        self,
        task_id: str,
        failed_subtask: str,
        attempt: int,
        max_attempts: int,
    ) -> None:
        """Emit when subtask replanning begins after a failure."""

    @abstractmethod
    def parent_verify_started(self, task_id: str, attempt: int, max_attempts: int) -> None:
        """Emit when parent task verification begins after all subtasks complete."""

    @abstractmethod
    def parent_verify_completed(
        self, task_id: str, result: str, attempt: int, gaps_count: int = 0
    ) -> None:
        """Emit when parent task verification completes."""

    @abstractmethod
    def planning_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        """Emit when planning (magnitude + decompose) a subtask before execution."""

    @abstractmethod
    def subtasks_ready(
        self,
        subtasks: list[tuple[str, str | None, str]],  # (task_id, parent_task_id, description)
    ) -> None:
        """Emit when all subtasks are planned and ready for execution."""

    @abstractmethod
    def state_hydrate(
        self,
        tasks: dict[str, dict],  # task_id -> {"parent": str|None, "desc": str, "type": str, "status": str, "children": list[str]}
        metrics: dict[str, dict] | None = None,  # per-model metrics: {"haiku": {...}, "sonnet": {...}, "opus": {...}}
    ) -> None:
        """Emit on resume to hydrate TUI with existing state."""

    @abstractmethod
    def log_message(self, level: str, message: str) -> None:
        """Emit a log message (INFO/WARNING/ERROR). Unified logging to both file and TUI."""

    @abstractmethod
    def subprocess_completed(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        """Emit when a subprocess completes."""

    @abstractmethod
    def exception_logged(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        """Emit when an exception is logged."""

    @abstractmethod
    def orchestrator_completed(
        self,
        success: bool,
        error: Optional[str],
        total_duration_ms: int,
        total_cost_usd: float,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        session_count: int,
        subtask_count: int,
        branch: str,
    ) -> None:
        """Emit when orchestrator completes (success or failure)."""


class NullEmitter(EventEmitter):
    """No-op emitter for CLI mode."""

    def phase_started(self, phase: str, index: int, task_id: str | None = None) -> None:
        pass

    def phase_completed(self, phase: str, duration_ms: int, task_id: str | None = None) -> None:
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

    def task_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        task_type: str,
        description: str,
        index: int,
        total: int,
    ) -> None:
        pass

    def task_completed(self, task_id: str, status: str, duration_ms: int = 0) -> None:
        pass

    def task_tree_updated(
        self,
        parent_task_id: str,
        children_added: list[tuple[str, str, str]],
        children_removed: list[str] | None = None,
    ) -> None:
        pass

    def claude_started(self, prompt: str) -> None:
        pass

    def claude_completed(
        self,
        model: str,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        metrics: dict[str, dict] | None = None,
    ) -> None:
        pass

    def activity_update(self, message: str) -> None:
        pass

    def state_updated(
        self,
        branch: Optional[str],
        problem: Optional[str],
        status: Optional[str],
    ) -> None:
        pass

    def stream_text(self, text: str) -> None:
        pass

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        pass

    def stream_clear(self) -> None:
        pass

    def execute_sub_phase_started(self, task_id: str, sub_phase: str) -> None:
        pass

    def execute_sub_phase_completed(self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True) -> None:
        pass

    def verify_step_started(self, task_id: str, step_name: str) -> None:
        pass

    def verify_step_completed(self, task_id: str, step_name: str, success: bool, duration_ms: int) -> None:
        pass

    def replan_started(
        self,
        task_id: str,
        failed_subtask: str,
        attempt: int,
        max_attempts: int,
    ) -> None:
        pass

    def parent_verify_started(self, task_id: str, attempt: int, max_attempts: int) -> None:
        pass

    def parent_verify_completed(
        self, task_id: str, result: str, attempt: int, gaps_count: int = 0
    ) -> None:
        pass

    def planning_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        pass

    def subtasks_ready(
        self,
        subtasks: list[tuple[str, str | None, str]],
    ) -> None:
        pass

    def state_hydrate(
        self,
        tasks: dict[str, dict],
        metrics: dict[str, dict] | None = None,
    ) -> None:
        pass

    def log_message(self, level: str, message: str) -> None:
        pass

    def subprocess_completed(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        pass

    def exception_logged(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        pass

    def orchestrator_completed(
        self,
        success: bool,
        error: Optional[str],
        total_duration_ms: int,
        total_cost_usd: float,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        session_count: int,
        subtask_count: int,
        branch: str,
    ) -> None:
        pass


class TUIEmitter(EventEmitter):
    """Emitter that posts messages to Textual app."""

    def __init__(self, app: "App"):
        self.app = app

    def phase_started(self, phase: str, index: int, task_id: str | None = None) -> None:
        from .tui.events import PhaseStarted

        self.app.post_message(PhaseStarted(phase, index, task_id))

    def phase_completed(self, phase: str, duration_ms: int, task_id: str | None = None) -> None:
        from .tui.events import PhaseCompleted

        self.app.post_message(PhaseCompleted(phase, duration_ms, task_id))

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

    def task_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        task_type: str,
        description: str,
        index: int,
        total: int,
    ) -> None:
        from .tui.events import TaskStarted

        self.app.post_message(TaskStarted(
            task_id, parent_task_id, task_type, description, index, total
        ))

    def task_completed(self, task_id: str, status: str, duration_ms: int = 0) -> None:
        from .tui.events import TaskCompleted

        self.app.post_message(TaskCompleted(task_id, status, duration_ms))

    def task_tree_updated(
        self,
        parent_task_id: str,
        children_added: list[tuple[str, str, str]],
        children_removed: list[str] | None = None,
    ) -> None:
        from .tui.events import TaskTreeUpdated

        self.app.post_message(TaskTreeUpdated(
            parent_task_id, children_added, children_removed
        ))

    def claude_started(self, prompt: str) -> None:
        from .tui.events import ClaudeInvocationStarted

        self.app.post_message(ClaudeInvocationStarted(prompt))

    def claude_completed(
        self,
        model: str,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        metrics: dict[str, dict] | None = None,
    ) -> None:
        from .tui.events import ClaudeInvocationCompleted

        self.app.post_message(ClaudeInvocationCompleted(
            model, cost_usd, duration_ms, input_tokens, output_tokens, cached_tokens, metrics
        ))

    def activity_update(self, message: str) -> None:
        from .tui.events import ActivityUpdate

        self.app.post_message(ActivityUpdate(message))

    def state_updated(
        self,
        branch: Optional[str],
        problem: Optional[str],
        status: Optional[str],
    ) -> None:
        from .tui.events import StateUpdated

        self.app.post_message(StateUpdated(branch, problem, status))

    def stream_text(self, text: str) -> None:
        from .tui.events import ClaudeStreamText

        self.app.post_message(ClaudeStreamText(text))

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        from .tui.events import ClaudeStreamToolUse

        self.app.post_message(ClaudeStreamToolUse(tool_name, tool_input, status))

    def stream_clear(self) -> None:
        from .tui.events import ClaudeStreamClear

        self.app.post_message(ClaudeStreamClear())

    def execute_sub_phase_started(self, task_id: str, sub_phase: str) -> None:
        from .tui.events import ExecuteSubPhaseStarted

        self.app.post_message(ExecuteSubPhaseStarted(task_id, sub_phase))

    def execute_sub_phase_completed(self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True) -> None:
        from .tui.events import ExecuteSubPhaseCompleted

        self.app.post_message(ExecuteSubPhaseCompleted(task_id, sub_phase, duration_ms, success))

    def verify_step_started(self, task_id: str, step_name: str) -> None:
        from .tui.events import VerifyStepStarted

        self.app.post_message(VerifyStepStarted(task_id, step_name))

    def verify_step_completed(self, task_id: str, step_name: str, success: bool, duration_ms: int) -> None:
        from .tui.events import VerifyStepCompleted

        self.app.post_message(VerifyStepCompleted(task_id, step_name, success, duration_ms))

    def replan_started(
        self,
        task_id: str,
        failed_subtask: str,
        attempt: int,
        max_attempts: int,
    ) -> None:
        from .tui.events import ReplanStarted

        self.app.post_message(ReplanStarted(task_id, failed_subtask, attempt, max_attempts))

    def parent_verify_started(self, task_id: str, attempt: int, max_attempts: int) -> None:
        from .tui.events import ParentVerifyStarted

        self.app.post_message(ParentVerifyStarted(task_id, attempt, max_attempts))

    def parent_verify_completed(
        self, task_id: str, result: str, attempt: int, gaps_count: int = 0
    ) -> None:
        from .tui.events import ParentVerifyCompleted

        self.app.post_message(ParentVerifyCompleted(task_id, result, attempt, gaps_count))

    def planning_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        from .tui.events import PlanningSubtask

        self.app.post_message(PlanningSubtask(
            task_id, parent_task_id, description, index, total
        ))

    def subtasks_ready(
        self,
        subtasks: list[tuple[str, str | None, str]],
    ) -> None:
        from .tui.events import SubtasksReady

        self.app.post_message(SubtasksReady(subtasks))

    def state_hydrate(
        self,
        tasks: dict[str, dict],
        metrics: dict[str, dict] | None = None,
    ) -> None:
        from .tui.events import StateHydrate

        self.app.post_message(StateHydrate(tasks, metrics))

    def log_message(self, level: str, message: str) -> None:
        from .tui.events import LogMessage
        from datetime import datetime

        timestamp = datetime.now().strftime("%H:%M:%S")
        self.app.post_message(LogMessage(level, message, timestamp))

    def subprocess_completed(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        from .tui.events import SubprocessCompleted

        self.app.post_message(SubprocessCompleted(cmd, returncode, stdout, stderr))

    def exception_logged(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        from .tui.events import ExceptionLogged

        self.app.post_message(ExceptionLogged(exc_type, message, context, traceback))

    def orchestrator_completed(
        self,
        success: bool,
        error: Optional[str],
        total_duration_ms: int,
        total_cost_usd: float,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        session_count: int,
        subtask_count: int,
        branch: str,
    ) -> None:
        from .tui.events import OrchestratorComplete

        self.app.post_message(OrchestratorComplete(
            success=success,
            error=error,
            total_duration_ms=total_duration_ms,
            total_cost_usd=total_cost_usd,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            session_count=session_count,
            subtask_count=subtask_count,
            branch=branch,
        ))


class CompositeEmitter(EventEmitter):
    """Emitter that forwards events to multiple emitters."""

    def __init__(self, emitters: list[EventEmitter]):
        self.emitters = emitters

    def phase_started(self, phase: str, index: int, task_id: str | None = None) -> None:
        for e in self.emitters:
            e.phase_started(phase, index, task_id)

    def phase_completed(self, phase: str, duration_ms: int, task_id: str | None = None) -> None:
        for e in self.emitters:
            e.phase_completed(phase, duration_ms, task_id)

    def subtask_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        for e in self.emitters:
            e.subtask_started(task_id, parent_task_id, description, index, total)

    def subtask_completed(self, task_id: str, status: str) -> None:
        for e in self.emitters:
            e.subtask_completed(task_id, status)

    def task_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        task_type: str,
        description: str,
        index: int,
        total: int,
    ) -> None:
        for e in self.emitters:
            e.task_started(task_id, parent_task_id, task_type, description, index, total)

    def task_completed(self, task_id: str, status: str, duration_ms: int = 0) -> None:
        for e in self.emitters:
            e.task_completed(task_id, status, duration_ms)

    def task_tree_updated(
        self,
        parent_task_id: str,
        children_added: list[tuple[str, str, str]],
        children_removed: list[str] | None = None,
    ) -> None:
        for e in self.emitters:
            e.task_tree_updated(parent_task_id, children_added, children_removed)

    def claude_started(self, prompt: str) -> None:
        for e in self.emitters:
            e.claude_started(prompt)

    def claude_completed(
        self,
        model: str,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        metrics: dict[str, dict] | None = None,
    ) -> None:
        for e in self.emitters:
            e.claude_completed(model, cost_usd, duration_ms, input_tokens, output_tokens, cached_tokens, metrics)

    def activity_update(self, message: str) -> None:
        for e in self.emitters:
            e.activity_update(message)

    def state_updated(
        self,
        branch: Optional[str],
        problem: Optional[str],
        status: Optional[str],
    ) -> None:
        for e in self.emitters:
            e.state_updated(branch, problem, status)

    def stream_text(self, text: str) -> None:
        for e in self.emitters:
            e.stream_text(text)

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        for e in self.emitters:
            e.stream_tool_use(tool_name, tool_input, status)

    def stream_clear(self) -> None:
        for e in self.emitters:
            e.stream_clear()

    def execute_sub_phase_started(self, task_id: str, sub_phase: str) -> None:
        for e in self.emitters:
            e.execute_sub_phase_started(task_id, sub_phase)

    def execute_sub_phase_completed(self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True) -> None:
        for e in self.emitters:
            e.execute_sub_phase_completed(task_id, sub_phase, duration_ms, success)

    def verify_step_started(self, task_id: str, step_name: str) -> None:
        for e in self.emitters:
            e.verify_step_started(task_id, step_name)

    def verify_step_completed(self, task_id: str, step_name: str, success: bool, duration_ms: int) -> None:
        for e in self.emitters:
            e.verify_step_completed(task_id, step_name, success, duration_ms)

    def replan_started(
        self,
        task_id: str,
        failed_subtask: str,
        attempt: int,
        max_attempts: int,
    ) -> None:
        for e in self.emitters:
            e.replan_started(task_id, failed_subtask, attempt, max_attempts)

    def parent_verify_started(self, task_id: str, attempt: int, max_attempts: int) -> None:
        for e in self.emitters:
            e.parent_verify_started(task_id, attempt, max_attempts)

    def parent_verify_completed(
        self, task_id: str, result: str, attempt: int, gaps_count: int = 0
    ) -> None:
        for e in self.emitters:
            e.parent_verify_completed(task_id, result, attempt, gaps_count)

    def planning_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        for e in self.emitters:
            e.planning_subtask(task_id, parent_task_id, description, index, total)

    def subtasks_ready(
        self,
        subtasks: list[tuple[str, str | None, str]],
    ) -> None:
        for e in self.emitters:
            e.subtasks_ready(subtasks)

    def state_hydrate(
        self,
        tasks: dict[str, dict],
        metrics: dict[str, dict] | None = None,
    ) -> None:
        for e in self.emitters:
            e.state_hydrate(tasks, metrics)

    def log_message(self, level: str, message: str) -> None:
        for e in self.emitters:
            e.log_message(level, message)

    def subprocess_completed(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        for e in self.emitters:
            e.subprocess_completed(cmd, returncode, stdout, stderr)

    def exception_logged(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        for e in self.emitters:
            e.exception_logged(exc_type, message, context, traceback)

    def orchestrator_completed(
        self,
        success: bool,
        error: Optional[str],
        total_duration_ms: int,
        total_cost_usd: float,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        session_count: int,
        subtask_count: int,
        branch: str,
    ) -> None:
        for e in self.emitters:
            e.orchestrator_completed(
                success, error, total_duration_ms, total_cost_usd,
                input_tokens, output_tokens, cached_tokens,
                session_count, subtask_count, branch
            )
