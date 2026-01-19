"""Logging emitter that writes events directly to markdown log file."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

from .event_emitter import EventEmitter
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


def _format_timestamp() -> str:
    """Get current timestamp for log entries."""
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


class LoggingEmitter(EventEmitter):
    """Emitter that writes events directly to markdown log file.

    All writes go directly to the file handler, bypassing Python logging
    to avoid duplicate messages when used with TUIEmitter.
    """

    def phase_started(self, phase: str, index: int, task_id: str | None = None) -> None:
        if task_id:
            _write_to_log(f"- {_format_timestamp()} [{index}] Starting phase: {phase}\n")
        else:
            _write_to_log(f"\n### Phase {index}: {phase}\n\n")

    def phase_completed(self, phase: str, duration_ms: int, task_id: str | None = None) -> None:
        seconds = duration_ms // 1000
        if task_id:
            _write_to_log(f"- {_format_timestamp()} Phase {phase} completed [{seconds}s]\n")
        else:
            _write_to_log(f"- {_format_timestamp()} Phase {phase} completed [{seconds}s]\n")

    def subtask_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        _write_to_log(f"- {_format_timestamp()} [{index}/{total}] \"{description}\" → RUNNING\n")

    def subtask_completed(self, task_id: str, status: str) -> None:
        _write_to_log(f"- {_format_timestamp()} Subtask {task_id[:8]} → {status}\n")

    def task_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        task_type: str,
        description: str,
        index: int,
        total: int,
    ) -> None:
        _write_to_log(f"- {_format_timestamp()} [{task_type}] \"{description}\" → RUNNING\n")

    def task_completed(self, task_id: str, status: str, duration_ms: int = 0) -> None:
        seconds = duration_ms // 1000
        _write_to_log(f"- {_format_timestamp()} Task {task_id[:8]} → {status} [{seconds}s]\n")

    def task_tree_updated(
        self,
        parent_task_id: str,
        children_added: list[tuple[str, str, str]],
        children_removed: list[str] | None = None,
    ) -> None:
        if children_added:
            _write_to_log(f"- {_format_timestamp()} Task tree updated: {len(children_added)} children added\n")
        if children_removed:
            _write_to_log(f"- {_format_timestamp()} Task tree updated: {len(children_removed)} children removed\n")

    def claude_started(self, prompt_preview: str) -> None:
        _write_to_log(f"- `{_format_timestamp()}` Claude invocation starting: {prompt_preview[:50]}...\n")

    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None:
        seconds = duration_ms // 1000
        _write_to_log(f"- `{_format_timestamp()}` Claude completed: ${cost_usd:.4f}, {seconds}s, {input_tokens}in/{output_tokens}out\n")

    def activity_update(self, message: str) -> None:
        _write_to_log(f"- {_format_timestamp()} {message}\n")

    def state_updated(
        self,
        branch: Optional[str],
        problem: Optional[str],
        status: Optional[str],
    ) -> None:
        # State updates are internal, no need to log
        pass

    def stream_text(self, text: str) -> None:
        # Streaming text is for TUI display only
        pass

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        # Tool use streaming is for TUI display only
        pass

    def stream_clear(self) -> None:
        # Stream clear is for TUI display only
        pass

    def execute_sub_phase_started(self, task_id: str, sub_phase: str) -> None:
        _write_to_log(f"- {_format_timestamp()} Execute: {sub_phase}\n")

    def execute_sub_phase_completed(self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True) -> None:
        status = "passed" if success else "failed"
        seconds = duration_ms // 1000
        _write_to_log(f"- {_format_timestamp()} Execute {sub_phase} {status} [{seconds}s]\n")

    def verify_step_started(self, task_id: str, step_name: str) -> None:
        _write_to_log(f"- {_format_timestamp()} {step_name}...\n")

    def verify_step_completed(self, task_id: str, step_name: str, success: bool, duration_ms: int) -> None:
        status = "✓" if success else "✗"
        seconds = duration_ms // 1000
        _write_to_log(f"- {_format_timestamp()} {step_name} {status} [{seconds}s]\n")

    def replan_started(
        self,
        task_id: str,
        failed_subtask: str,
        attempt: int,
        max_attempts: int,
    ) -> None:
        _write_to_log(f"\n**{_format_timestamp()} WARNING**: Replanning ({attempt}/{max_attempts}): {failed_subtask}\n")

    def parent_verify_started(self, task_id: str, attempt: int, max_attempts: int) -> None:
        _write_to_log(f"- {_format_timestamp()} Parent verification ({attempt}/{max_attempts})\n")

    def parent_verify_completed(
        self, task_id: str, result: str, attempt: int, gaps_count: int = 0
    ) -> None:
        if gaps_count > 0:
            _write_to_log(f"- {_format_timestamp()} Parent verification: {result} ({gaps_count} gaps)\n")
        else:
            _write_to_log(f"- {_format_timestamp()} Parent verification: {result}\n")

    def planning_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        _write_to_log(f"- {_format_timestamp()} Planning [{index}/{total}]: {description}\n")

    def subtasks_ready(
        self,
        subtasks: list[tuple[str, str | None, str]],
    ) -> None:
        _write_to_log(f"- {_format_timestamp()} {len(subtasks)} subtasks planned\n")

    def state_hydrate(
        self,
        tasks: dict[str, dict],
    ) -> None:
        # Log hydration for resume tracking
        completed = sum(1 for t in tasks.values() if t.get("status") == "COMPLETED")
        _write_to_log(f"- {_format_timestamp()} State hydrated: {len(tasks)} tasks ({completed} completed)\n")

    def log_message(self, level: str, message: str) -> None:
        ts = _format_timestamp()
        if level == "ERROR":
            _write_to_log(f"\n### {ts} ERROR\n\n{message}\n")
        elif level == "WARNING":
            _write_to_log(f"\n**{ts} WARNING**: {message}\n")
        elif level == "DEBUG":
            _write_to_log(f"- `{ts}` {message}\n")
        else:
            _write_to_log(f"- {ts} {message}\n")

    def subprocess_completed(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        cmd_str = " ".join(cmd)
        _write_to_log(f"\n#### Subprocess: `{cmd_str}`\n\n")
        _write_to_log(f"- **Return code**: {returncode}\n\n")
        if stdout.strip():
            truncated = stdout[:1000] + ('...' if len(stdout) > 1000 else '')
            _write_to_log(f"**stdout**:\n```\n{truncated}\n```\n\n")
        if stderr.strip():
            truncated = stderr[:1000] + ('...' if len(stderr) > 1000 else '')
            _write_to_log(f"**stderr**:\n```\n{truncated}\n```\n\n")

    def exception_logged(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        _write_to_log(f"\n### Exception Details\n\n")
        if context:
            _write_to_log(f"**Context**: {context}\n\n")
        _write_to_log(f"**Type**: `{exc_type}`\n\n")
        _write_to_log(f"**Message**: {message}\n\n")
        _write_to_log(f"**Traceback**:\n\n```\n{traceback}```\n\n")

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
        status = "COMPLETED" if success else "FAILED"
        finalize_log(
            status=status,
            error_message=error,
            total_duration_ms=total_duration_ms,
            total_cost_usd=total_cost_usd,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            session_count=session_count,
            subtask_count=subtask_count,
            branch=branch,
        )
