"""Logging emitter that writes events directly to markdown log file."""

from __future__ import annotations

import logging

from .event_emitter import EventEmitter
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
    StepCompletedEvent,
    StepStartedEvent,
    StreamTextEvent,
    StreamToolUseEvent,
    StructuredOutputEvent,
    SubPhaseCompletedEvent,
    SubPhaseStartedEvent,
    SubprocessCompletedEvent,
    TaskCompletedEvent,
    TaskStartedEvent,
    TaskTreeUpdatedEvent,
    ToolRejectedEvent,
    VerifyStepCompletedEvent,
    VerifyStepStartedEvent,
)
from .log_formatter import format_structured_output_markdown, format_tool_input
from .logging_setup import MarkdownFileHandler, finalize_log


def _get_file_handler() -> MarkdownFileHandler | None:
    """Get the MarkdownFileHandler from the epic logger."""
    logger = logging.getLogger("epic")
    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            return handler
    return None


def _write_to_log(text: str) -> None:
    """Write text directly to the markdown log file."""
    handler = _get_file_handler()
    if handler:
        handler.stream.write(text)
        handler.stream.flush()


class LoggingEmitter(EventEmitter):
    """Emitter that writes events directly to markdown log file.

    All writes go directly to the file handler, bypassing Python logging
    to avoid duplicate messages when used with TUIEmitter.
    """

    def emit(self, event: Event) -> None:
        """Handle event by writing to log file."""
        ts = event.timestamp

        if isinstance(event, TaskStartedEvent):
            _write_to_log(f'- {ts} [{event.task_type}] "{event.description}" → RUNNING\n')

        elif isinstance(event, TaskCompletedEvent):
            seconds = event.duration_ms // 1000
            _write_to_log(f"- {ts} Task {event.task_id[:8]} → {event.status} [{seconds}s]\n")

        elif isinstance(event, TaskTreeUpdatedEvent):
            if event.children_added:
                _write_to_log(
                    f"- {ts} Task tree updated: {len(event.children_added)} children added\n"
                )
            if event.children_removed:
                _write_to_log(
                    f"- {ts} Task tree updated: {len(event.children_removed)} children removed\n"
                )

        elif isinstance(event, ClaudeStartedEvent):
            est_tokens = event.prompt_chars // 4
            _write_to_log(
                f"\n#### `{ts}` Claude invocation starting (~{est_tokens} est tokens)"
                f"\n\n```\n{event.prompt}\n```\n\n"
            )

        elif isinstance(event, ClaudeCompletedEvent):
            seconds = event.duration_ms // 1000
            _write_to_log(
                f"- `{ts}` Claude completed ({event.model}): "
                f"${event.cost_usd:.4f}, {seconds}s, "
                f"{event.input_tokens}in/{event.output_tokens}out/{event.cached_tokens}cached\n"
            )

        elif isinstance(event, SubPhaseStartedEvent):
            _write_to_log(f"- {ts} → {event.sub_phase.capitalize()}\n")

        elif isinstance(event, SubPhaseCompletedEvent):
            status = "✓" if event.success else "✗"
            seconds = event.duration_ms // 1000
            _write_to_log(f"- {ts}   {status} {event.sub_phase.capitalize()} [{seconds}s]\n")

        elif isinstance(event, VerifyStepStartedEvent):
            _write_to_log(f"- {ts}   ▸ {event.step_name}...\n")

        elif isinstance(event, VerifyStepCompletedEvent):
            status = "✓" if event.success else "✗"
            seconds = event.duration_ms // 1000
            _write_to_log(f"- {ts}     {status} {event.step_name} [{seconds}s]\n")

        elif isinstance(event, ReplanStartedEvent):
            _write_to_log(f"\n**{ts} REPLAN**: {event.reason}\n")

        elif isinstance(event, ReplanCompletedEvent):
            if event.success:
                _write_to_log(f"- {ts} Replan completed: {event.tasks_added} tasks added\n")
            else:
                _write_to_log(f"- {ts} Replan failed\n")

        elif isinstance(event, ActivityEvent):
            _write_to_log(f"- {ts} {event.message}\n")

        elif isinstance(event, LogEvent):
            if event.level == "ERROR":
                _write_to_log(f"\n### {ts} ERROR\n\n{event.message}\n")
            elif event.level == "WARNING":
                _write_to_log(f"\n**{ts} WARNING**: {event.message}\n")
            elif event.level == "DEBUG":
                _write_to_log(f"- `{ts}` {event.message}\n")
            else:
                _write_to_log(f"- {ts} {event.message}\n")

        elif isinstance(event, StateHydrateEvent):
            completed = sum(1 for t in event.tasks.values() if t.get("status") == "COMPLETED")
            _write_to_log(
                f"- {ts} State hydrated: {len(event.tasks)} tasks ({completed} completed)\n"
            )

        elif isinstance(event, SubprocessCompletedEvent):
            cmd_str = " ".join(event.cmd)
            _write_to_log(f"\n#### Subprocess: `{cmd_str}`\n\n")
            _write_to_log(f"- **Return code**: {event.returncode}\n\n")
            if event.stdout.strip():
                _write_to_log(f"**stdout**:\n```\n{event.stdout}\n```\n\n")
            if event.stderr.strip():
                _write_to_log(f"**stderr**:\n```\n{event.stderr}\n```\n\n")

        elif isinstance(event, ExceptionEvent):
            _write_to_log("\n### Exception Details\n\n")
            if event.context:
                _write_to_log(f"**Context**: {event.context}\n\n")
            _write_to_log(f"**Type**: `{event.exc_type}`\n\n")
            _write_to_log(f"**Message**: {event.message}\n\n")
            _write_to_log(f"**Traceback**:\n\n```\n{event.traceback}```\n\n")

        elif isinstance(event, OrchestratorCompletedEvent):
            status = "COMPLETED" if event.success else "FAILED"
            finalize_log(
                status=status,
                error_message=event.error,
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
            formatted = format_structured_output_markdown(event.output_type, event.data)
            _write_to_log(f"\n#### {event.output_type.title()} Output\n\n{formatted}\n")

        elif isinstance(event, StepStartedEvent):
            _write_to_log(
                f"\n**STEP_START**: step={event.step} name={event.name!r} model={event.model}\n"
            )

        elif isinstance(event, StepCompletedEvent):
            _write_to_log(
                f"**STEP_END**: step={event.step} name={event.name!r} "
                f"duration={event.duration_ms}ms\n\n"
            )

        elif isinstance(event, StreamToolUseEvent):
            # Only log on "running" status to avoid duplicate entries (running + completed)
            if event.status == "running":
                detail = format_tool_input(event.tool_name, event.tool_input)
                _write_to_log(f"- `{ts}` Tool: {detail}\n")

        elif isinstance(event, ToolRejectedEvent):
            detail = format_tool_input(event.tool_name, event.tool_input)
            _write_to_log(
                f"\n**{ts} TOOL REJECTED**: {detail}\n"
                f"- **Filter**: {event.filter_name}\n"
                f"- **Reason**: {event.reason}\n"
            )
            if event.preceding_text:
                preview = event.preceding_text[:200]
                if len(event.preceding_text) > 200:
                    preview += "..."
                _write_to_log(f"- **LLM reasoning**: {preview}\n")
            _write_to_log("\n")

        elif isinstance(event, StreamTextEvent):
            # Accumulate streamed text - written inline without timestamp
            _write_to_log(event.text)

        # Events that don't need logging:
        # - StreamClearEvent (TUI-only visual state)
        # - StateUpdatedEvent (internal state)
