"""Logging emitter that writes events directly to markdown log file."""

from __future__ import annotations

import logging
from typing import Any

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
    StreamTextEvent,
    StreamToolUseEvent,
    StructuredOutputEvent,
    SubPhaseCompletedEvent,
    SubPhaseStartedEvent,
    SubprocessCompletedEvent,
    TaskCompletedEvent,
    TaskStartedEvent,
    TaskTreeUpdatedEvent,
    VerifyStepCompletedEvent,
    VerifyStepStartedEvent,
)
from .logging_setup import MarkdownFileHandler, finalize_log


def _format_structured_output_markdown(output_type: str, data: dict[str, Any]) -> str:
    """Format structured output as markdown for log file.

    Each output type has its own formatting logic to produce readable markdown.
    """
    if output_type == "findings":
        summary = data.get("summary", "")
        details = data.get("details", "")
        implications = data.get("implications", "")
        return (
            f"## Summary\n{summary}\n\n## Details\n{details}\n\n## Implications\n{implications}\n"
        )

    elif output_type == "design":
        approach = data.get("approach", "")
        rationale = data.get("rationale", "")
        tasks = data.get("tasks")
        risks = data.get("risks")
        parts = [f"## Approach\n{approach}", f"\n## Rationale\n{rationale}"]
        if tasks:
            parts.append(f"\n## Tasks\n{tasks}")
        if risks:
            parts.append(f"\n## Risks\n{risks}")
        return "\n".join(parts) + "\n"

    elif output_type == "analysis":
        files = data.get("files_to_modify", [])
        changes = data.get("changes", [])
        order = data.get("order_of_operations", [])
        edge_cases = data.get("edge_cases", [])
        req_mapping = data.get("requirement_mapping", "")
        scope_findings = data.get("scope_findings")

        sections = [
            "## Files to Modify",
            "\n".join(f"- {f}" for f in files),
            "\n## Changes",
            "\n".join(f"- {c}" for c in changes),
            "\n## Order of Operations",
            "\n".join(f"{i + 1}. {step}" for i, step in enumerate(order)),
            "\n## Edge Cases",
            "\n".join(f"- {e}" for e in edge_cases),
            "\n## Requirement Mapping",
            req_mapping,
        ]
        if scope_findings:
            sections.extend(["\n## Scope Findings", scope_findings])
        return "\n".join(sections) + "\n"

    else:
        # Fallback: format as key-value pairs
        lines = [f"## {output_type.title()} Output"]
        for key, value in data.items():
            if isinstance(value, list):
                lines.append(f"\n### {key.replace('_', ' ').title()}")
                for item in value:
                    lines.append(f"- {item}")
            else:
                lines.append(f"\n**{key.replace('_', ' ').title()}**: {value}")
        return "\n".join(lines) + "\n"


def _format_tool_detail(tool_name: str, tool_input: dict[str, Any]) -> str:
    """Format tool invocation for log file."""
    if tool_name == "Read":
        path = tool_input.get("file_path", "?")
        return f"Read {path}"
    elif tool_name == "Edit":
        path = tool_input.get("file_path", "?")
        return f"Edit {path}"
    elif tool_name == "Write":
        path = tool_input.get("file_path", "?")
        return f"Write {path}"
    elif tool_name == "Bash":
        cmd = tool_input.get("command", "?")
        return f"Bash: {cmd}"
    elif tool_name == "Glob":
        pattern = tool_input.get("pattern", "?")
        return f"Glob: {pattern}"
    elif tool_name == "Grep":
        pattern = tool_input.get("pattern", "?")
        return f"Grep: {pattern}"
    elif tool_name == "StructuredOutput":
        # Log first 200 chars of JSON input to help debug structured output issues
        import json

        try:
            json_str = json.dumps(tool_input)
            preview = json_str[:200] + "..." if len(json_str) > 200 else json_str
        except Exception:
            preview = str(tool_input)[:200]
        return f"StructuredOutput: {preview}"
    else:
        return tool_name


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
            _write_to_log(
                f"\n#### `{ts}` Claude invocation starting\n\n```\n{event.prompt}\n```\n\n"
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
            formatted = _format_structured_output_markdown(event.output_type, event.data)
            _write_to_log(f"\n#### {event.output_type.title()} Output\n\n{formatted}\n")

        elif isinstance(event, StreamToolUseEvent):
            # Only log on "running" status to avoid duplicate entries (running + completed)
            if event.status == "running":
                detail = _format_tool_detail(event.tool_name, event.tool_input)
                _write_to_log(f"- `{ts}` Tool: {detail}\n")

        elif isinstance(event, StreamTextEvent):
            # Accumulate streamed text - written inline without timestamp
            _write_to_log(event.text)

        # Events that don't need logging:
        # - StreamClearEvent (TUI-only visual state)
        # - StateUpdatedEvent (internal state)
