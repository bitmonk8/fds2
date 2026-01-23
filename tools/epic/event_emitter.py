"""Event emission for TUI integration.

Simplified single-method emitter pattern. All events are dataclasses
from events.py. Emitters implement emit() to handle each event type.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from .events import (
    ActivityEvent,
    ClaudeCompletedEvent,
    ClaudeStartedEvent,
    Event,
    ExceptionEvent,
    LogEvent,
    OrchestratorCompletedEvent,
    ReplanCompletedEvent,
    ReplanStartedEvent,
    StateHydrateEvent,
    StateUpdatedEvent,
    StreamClearEvent,
    StreamTextEvent,
    StreamToolUseEvent,
    StructuredOutputEvent,
    SubPhaseCompletedEvent,
    SubPhaseStartedEvent,
    SubprocessCompletedEvent,
    TaskCompletedEvent,
    TaskPhaseUpdatedEvent,
    TaskStartedEvent,
    TaskTreeUpdatedEvent,
    VerifyStepCompletedEvent,
    VerifyStepStartedEvent,
)

if TYPE_CHECKING:
    from textual.app import App


class EventEmitter(ABC):
    """Abstract base for emitting orchestrator events."""

    @abstractmethod
    def emit(self, event: Event) -> None:
        """Emit an event to listeners."""
        pass

    # Convenience methods that create and emit events
    def task_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        task_type: str,
        name: str,
        description: str,
        index: int,
        total: int,
    ) -> None:
        self.emit(
            TaskStartedEvent(
                task_id=task_id,
                parent_task_id=parent_task_id,
                task_type=task_type,
                name=name,
                description=description,
                index=index,
                total=total,
            )
        )

    def task_completed(self, task_id: str, status: str, duration_ms: int = 0) -> None:
        self.emit(TaskCompletedEvent(task_id=task_id, status=status, duration_ms=duration_ms))

    def task_tree_updated(
        self,
        parent_task_id: str,
        children_added: list[tuple[str, str, str, str]],
        children_removed: list[str] | None = None,
    ) -> None:
        self.emit(
            TaskTreeUpdatedEvent(
                parent_task_id=parent_task_id,
                children_added=children_added,
                children_removed=children_removed or [],
            )
        )

    def claude_started(self, prompt: str) -> None:
        self.emit(ClaudeStartedEvent(prompt=prompt))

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
        self.emit(
            ClaudeCompletedEvent(
                model=model,
                cost_usd=cost_usd,
                duration_ms=duration_ms,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cached_tokens,
                metrics=metrics,
            )
        )

    def stream_text(self, text: str) -> None:
        self.emit(StreamTextEvent(text=text))

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        self.emit(StreamToolUseEvent(tool_name=tool_name, tool_input=tool_input, status=status))

    def stream_clear(self) -> None:
        self.emit(StreamClearEvent())

    def sub_phase_started(self, task_id: str, sub_phase: str) -> None:
        self.emit(SubPhaseStartedEvent(task_id=task_id, sub_phase=sub_phase))

    def sub_phase_completed(
        self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True
    ) -> None:
        self.emit(
            SubPhaseCompletedEvent(
                task_id=task_id,
                sub_phase=sub_phase,
                duration_ms=duration_ms,
                success=success,
            )
        )

    def verify_step_started(self, task_id: str, step_name: str) -> None:
        self.emit(VerifyStepStartedEvent(task_id=task_id, step_name=step_name))

    def verify_step_completed(
        self, task_id: str, step_name: str, success: bool, duration_ms: int
    ) -> None:
        self.emit(
            VerifyStepCompletedEvent(
                task_id=task_id,
                step_name=step_name,
                success=success,
                duration_ms=duration_ms,
            )
        )

    def replan_started(self, task_id: str, reason: str) -> None:
        self.emit(ReplanStartedEvent(task_id=task_id, reason=reason))

    def replan_completed(self, task_id: str, success: bool, tasks_added: int = 0) -> None:
        self.emit(ReplanCompletedEvent(task_id=task_id, success=success, tasks_added=tasks_added))

    def activity_update(self, message: str) -> None:
        self.emit(ActivityEvent(message=message))

    def log_message(self, level: str, message: str) -> None:
        self.emit(LogEvent(level=level, message=message))

    def state_updated(
        self,
        branch: str | None = None,
        problem: str | None = None,
        status: str | None = None,
    ) -> None:
        self.emit(StateUpdatedEvent(branch=branch, problem=problem, status=status))

    def state_hydrate(
        self,
        tasks: dict[str, dict],
        metrics: dict[str, dict] | None = None,
    ) -> None:
        self.emit(StateHydrateEvent(tasks=tasks, metrics=metrics))

    def subprocess_completed(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        self.emit(
            SubprocessCompletedEvent(
                cmd=cmd,
                returncode=returncode,
                stdout=stdout,
                stderr=stderr,
            )
        )

    def exception_logged(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        self.emit(
            ExceptionEvent(
                exc_type=exc_type,
                message=message,
                context=context,
                traceback=traceback,
            )
        )

    def orchestrator_completed(
        self,
        success: bool,
        error: str | None,
        total_duration_ms: int,
        total_cost_usd: float,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        session_count: int,
        subtask_count: int,
        branch: str,
    ) -> None:
        self.emit(
            OrchestratorCompletedEvent(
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
            )
        )

    def structured_output(self, output_type: str, data: dict) -> None:
        self.emit(StructuredOutputEvent(output_type=output_type, data=data))

    def task_phase_updated(
        self,
        task_id: str,
        phases: list[dict],
        current_phase_index: int,
    ) -> None:
        self.emit(
            TaskPhaseUpdatedEvent(
                task_id=task_id,
                phases=phases,
                current_phase_index=current_phase_index,
            )
        )


class NullEmitter(EventEmitter):
    """No-op emitter for CLI mode or testing."""

    def emit(self, event: Event) -> None:
        pass


class TUIEmitter(EventEmitter):
    """Emitter that posts messages to Textual app."""

    def __init__(self, app: App):
        self.app = app

    def emit(self, event: Event) -> None:
        """Convert event to Textual Message and post to app."""
        from textual.message import Message

        from .tui import events as tui_events

        msg: Message | None = None

        if isinstance(event, TaskStartedEvent):
            msg = tui_events.TaskStarted(
                event.task_id,
                event.parent_task_id,
                event.task_type,
                event.name,
                event.description,
                event.index,
                event.total,
            )
        elif isinstance(event, TaskCompletedEvent):
            msg = tui_events.TaskCompleted(event.task_id, event.status, event.duration_ms)
        elif isinstance(event, TaskTreeUpdatedEvent):
            msg = tui_events.TaskTreeUpdated(
                event.parent_task_id,
                event.children_added,
                event.children_removed,
            )
        elif isinstance(event, ClaudeStartedEvent):
            msg = tui_events.ClaudeInvocationStarted(event.prompt)
        elif isinstance(event, ClaudeCompletedEvent):
            msg = tui_events.ClaudeInvocationCompleted(
                event.model,
                event.cost_usd,
                event.duration_ms,
                event.input_tokens,
                event.output_tokens,
                event.cached_tokens,
                event.metrics,
            )
        elif isinstance(event, StreamTextEvent):
            msg = tui_events.ClaudeStreamText(event.text)
        elif isinstance(event, StreamToolUseEvent):
            msg = tui_events.ClaudeStreamToolUse(event.tool_name, event.tool_input, event.status)
        elif isinstance(event, StreamClearEvent):
            msg = tui_events.ClaudeStreamClear()
        elif isinstance(event, SubPhaseStartedEvent):
            msg = tui_events.ExecuteSubPhaseStarted(event.task_id, event.sub_phase)
        elif isinstance(event, SubPhaseCompletedEvent):
            msg = tui_events.ExecuteSubPhaseCompleted(
                event.task_id, event.sub_phase, event.duration_ms, event.success
            )
        elif isinstance(event, VerifyStepStartedEvent):
            msg = tui_events.VerifyStepStarted(event.task_id, event.step_name)
        elif isinstance(event, VerifyStepCompletedEvent):
            msg = tui_events.VerifyStepCompleted(
                event.task_id, event.step_name, event.success, event.duration_ms
            )
        elif isinstance(event, ReplanStartedEvent):
            # TUI expects different signature - adapt
            msg = tui_events.ReplanStarted(event.task_id, event.reason, 1, 1)
        elif isinstance(event, ReplanCompletedEvent):
            msg = tui_events.ReplanCompleted(event.task_id, event.success, event.tasks_added)
        elif isinstance(event, ActivityEvent):
            msg = tui_events.ActivityUpdate(event.message)
        elif isinstance(event, LogEvent):
            msg = tui_events.LogMessage(event.level, event.message, event.timestamp)
        elif isinstance(event, StateUpdatedEvent):
            msg = tui_events.StateUpdated(event.branch, event.problem, event.status)
        elif isinstance(event, StateHydrateEvent):
            msg = tui_events.StateHydrate(event.tasks, event.metrics)
        elif isinstance(event, SubprocessCompletedEvent):
            msg = tui_events.SubprocessCompleted(
                event.cmd, event.returncode, event.stdout, event.stderr
            )
        elif isinstance(event, ExceptionEvent):
            msg = tui_events.ExceptionLogged(
                event.exc_type, event.message, event.context, event.traceback
            )
        elif isinstance(event, OrchestratorCompletedEvent):
            msg = tui_events.OrchestratorComplete(
                success=event.success,
                error=event.error,
                total_duration_ms=event.total_duration_ms,
                total_cost_usd=event.total_cost_usd,
                input_tokens=event.input_tokens,
                output_tokens=event.output_tokens,
                cached_tokens=event.cached_tokens,
                session_count=event.session_count,
                subtask_count=event.subtask_count,
                branch=event.branch,
            )
        elif isinstance(event, StructuredOutputEvent):
            msg = tui_events.StructuredOutput(event.output_type, event.data)
        elif isinstance(event, TaskPhaseUpdatedEvent):
            msg = tui_events.TaskPhaseUpdated(
                event.task_id, event.phases, event.current_phase_index
            )

        if msg:
            self.app.post_message(msg)


class CompositeEmitter(EventEmitter):
    """Emitter that forwards events to multiple emitters."""

    def __init__(self, emitters: list[EventEmitter]):
        self.emitters = emitters

    def emit(self, event: Event) -> None:
        for emitter in self.emitters:
            emitter.emit(event)
