"""Event types for epic orchestration.

Single source of truth for all events emitted by the orchestrator.
These are simple dataclasses, not Textual Messages - the TUIEmitter
converts them to Textual Messages for the TUI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Event:
    """Base class for all events."""

    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S.%f")[:-3])


# Task lifecycle events


@dataclass
class TaskStartedEvent(Event):
    """Emitted when a task begins execution."""

    task_id: str = ""
    parent_task_id: str | None = None
    task_type: str = ""  # RESEARCH, DESIGN, IMPLEMENTATION, PLAN, VERIFY
    name: str = ""  # Short kebab-case identifier
    description: str = ""
    index: int = 0
    total: int = 0


@dataclass
class TaskCompletedEvent(Event):
    """Emitted when a task completes."""

    task_id: str = ""
    status: str = ""  # COMPLETED, FAILED
    duration_ms: int = 0


@dataclass
class TaskTreeUpdatedEvent(Event):
    """Emitted when task tree structure changes."""

    parent_task_id: str = ""
    children_added: list[tuple[str, str, str, str]] = field(
        default_factory=list
    )  # (task_id, task_type, name, description)
    children_removed: list[str] = field(default_factory=list)


# Claude invocation events


@dataclass
class ClaudeStartedEvent(Event):
    """Emitted when a Claude invocation begins."""

    prompt: str = ""
    prompt_chars: int = 0


@dataclass
class ClaudeCompletedEvent(Event):
    """Emitted when a Claude invocation completes."""

    model: str = ""
    cost_usd: float = 0.0
    duration_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    metrics: dict[str, dict] | None = None  # Full metrics snapshot


@dataclass
class StreamTextEvent(Event):
    """Streamed text chunk from Claude."""

    text: str = ""


@dataclass
class StreamToolUseEvent(Event):
    """Tool invocation from Claude."""

    tool_name: str = ""
    tool_input: dict = field(default_factory=dict)
    status: str = "running"  # running, completed, failed


@dataclass
class ToolRejectedEvent(Event):
    """Emitted when a tool call is rejected by a permission filter."""

    tool_name: str = ""
    tool_input: dict = field(default_factory=dict)
    reason: str = ""
    filter_name: str = ""  # epic_folder, command, document_scope
    preceding_text: str = ""  # LLM text before the rejected tool call


@dataclass
class ToolResultEvent(Event):
    """Emitted when a tool call completes with its result."""

    tool_name: str = ""
    tool_input: dict = field(default_factory=dict)
    tool_response: str = ""  # Stringified tool output


@dataclass
class StreamClearEvent(Event):
    """Clear the stream panel."""

    pass


# Implementation task sub-phase events


@dataclass
class SubPhaseStartedEvent(Event):
    """Emitted when an implementation sub-phase begins."""

    task_id: str = ""
    sub_phase: str = ""  # analyze, implement, verify, fix, commit


@dataclass
class SubPhaseCompletedEvent(Event):
    """Emitted when an implementation sub-phase completes."""

    task_id: str = ""
    sub_phase: str = ""
    duration_ms: int = 0
    success: bool = True


@dataclass
class VerifyStepStartedEvent(Event):
    """Emitted when a verification step begins."""

    task_id: str = ""
    step_name: str = ""  # Build, Lint, Test


@dataclass
class VerifyStepCompletedEvent(Event):
    """Emitted when a verification step completes."""

    task_id: str = ""
    step_name: str = ""
    success: bool = True
    duration_ms: int = 0


# Replan events


@dataclass
class ReplanStartedEvent(Event):
    """Emitted when replanning begins."""

    task_id: str = ""
    reason: str = ""  # e.g., "implementation findings", "task failure"


@dataclass
class ReplanCompletedEvent(Event):
    """Emitted when replanning completes."""

    task_id: str = ""
    success: bool = True
    tasks_added: int = 0


# General events


@dataclass
class ActivityEvent(Event):
    """General activity update."""

    message: str = ""


@dataclass
class LogEvent(Event):
    """Log message."""

    level: str = "INFO"  # DEBUG, INFO, WARNING, ERROR
    message: str = ""


@dataclass
class StateUpdatedEvent(Event):
    """Emitted when orchestrator state changes."""

    branch: str | None = None
    problem: str | None = None
    status: str | None = None


@dataclass
class StateHydrateEvent(Event):
    """Emitted on resume to hydrate TUI with existing state."""

    tasks: dict[str, dict] = field(default_factory=dict)
    metrics: dict[str, dict] | None = None


@dataclass
class SubprocessCompletedEvent(Event):
    """Emitted when a subprocess completes."""

    cmd: list[str] = field(default_factory=list)
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


@dataclass
class ExceptionEvent(Event):
    """Emitted when an exception is logged."""

    exc_type: str = ""
    message: str = ""
    context: str = ""
    traceback: str = ""


@dataclass
class OrchestratorCompletedEvent(Event):
    """Emitted when orchestrator finishes."""

    success: bool = True
    error: str | None = None
    total_duration_ms: int = 0
    total_cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    session_count: int = 0
    subtask_count: int = 0
    branch: str = ""


@dataclass
class StructuredOutputEvent(Event):
    """Emitted when an agent produces structured output.

    Carries raw data from agent response. Emitters format for their medium.
    """

    output_type: str = ""  # "findings", "design", "analysis"
    data: dict = field(default_factory=dict)  # Raw structured output from agent


@dataclass
class TaskPhaseUpdatedEvent(Event):
    """Emitted when task execution phases change.

    Tracks internal phases of the currently executing task for TUI display.
    Only applies to the current task - not pending/completed/failed tasks.
    """

    task_id: str = ""
    phases: list[dict] = field(default_factory=list)  # [{"name": str, "status": str}, ...]
    current_phase_index: int = 0


# Research pipeline step events


@dataclass
class StepStartedEvent(Event):
    """Emitted when a research pipeline step begins."""

    step: int = 0
    name: str = ""
    model: str = ""


@dataclass
class StepCompletedEvent(Event):
    """Emitted when a research pipeline step completes."""

    step: int = 0
    name: str = ""
    duration_ms: int = 0
