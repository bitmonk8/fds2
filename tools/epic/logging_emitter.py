"""Logging emitter that writes events to markdown log file."""

from __future__ import annotations

import logging
from typing import Optional

from .event_emitter import EventEmitter
from .logging_setup import (
    log_subsection,
    log_code_block,
    log_subprocess,
    log_exception as _log_exception_to_file,
    MarkdownFileHandler,
)

logger = logging.getLogger("epic")


class LoggingEmitter(EventEmitter):
    """Emitter that writes events to markdown log file and Python logger."""

    def phase_started(self, phase: str, index: int, task_id: str | None = None) -> None:
        if task_id:
            logger.info(f"  → [{index}] Starting phase: {phase}")
        else:
            log_subsection(f"Phase {index}: {phase}")

    def phase_completed(self, phase: str, duration_ms: int, task_id: str | None = None) -> None:
        seconds = duration_ms // 1000
        if task_id:
            logger.info(f"  → Phase {phase} completed [{seconds}s]")
        else:
            logger.info(f"Phase {phase} completed [{seconds}s]")

    def subtask_started(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        logger.info(f"  [{index}/{total}] \"{description}\" → RUNNING")

    def subtask_completed(self, task_id: str, status: str) -> None:
        logger.info(f"  → Subtask {task_id[:8]} → {status}")

    def claude_started(self, prompt_preview: str) -> None:
        logger.debug(f"Claude invocation starting: {prompt_preview[:50]}...")

    def claude_completed(
        self,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> None:
        seconds = duration_ms // 1000
        logger.debug(f"Claude completed: ${cost_usd:.4f}, {seconds}s, {input_tokens}in/{output_tokens}out")

    def activity_update(self, message: str) -> None:
        logger.info(message)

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

    def execute_sub_phase_started(self, task_id: str, sub_phase: str) -> None:
        logger.info(f"  → Execute: {sub_phase}")

    def execute_sub_phase_completed(self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True) -> None:
        status = "passed" if success else "failed"
        seconds = duration_ms // 1000
        logger.info(f"  → Execute {sub_phase} {status} [{seconds}s]")

    def verify_step_started(self, task_id: str, step_name: str) -> None:
        logger.info(f"    → {step_name}...")

    def verify_step_completed(self, task_id: str, step_name: str, success: bool, duration_ms: int) -> None:
        status = "✓" if success else "✗"
        seconds = duration_ms // 1000
        logger.info(f"    → {step_name} {status} [{seconds}s]")

    def replan_started(
        self,
        task_id: str,
        failed_subtask: str,
        attempt: int,
        max_attempts: int,
    ) -> None:
        logger.warning(f"Replanning ({attempt}/{max_attempts}): {failed_subtask}")

    def parent_verify_started(self, task_id: str, attempt: int, max_attempts: int) -> None:
        logger.info(f"  → Parent verification ({attempt}/{max_attempts})")

    def parent_verify_completed(self, task_id: str, result: str, gaps_count: int = 0) -> None:
        if gaps_count > 0:
            logger.info(f"  → Parent verification: {result} ({gaps_count} gaps)")
        else:
            logger.info(f"  → Parent verification: {result}")

    def planning_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        logger.info(f"  → Planning [{index}/{total}]: {description}")

    def subtasks_ready(
        self,
        subtasks: list[tuple[str, str | None, str]],
    ) -> None:
        logger.info(f"  → {len(subtasks)} subtasks planned")

    def log_message(self, level: str, message: str) -> None:
        level_map = {
            "DEBUG": logging.DEBUG,
            "INFO": logging.INFO,
            "WARNING": logging.WARNING,
            "ERROR": logging.ERROR,
        }
        log_level = level_map.get(level, logging.INFO)
        logger.log(log_level, message)

    def subprocess_completed(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        log_subprocess(cmd, returncode, stdout, stderr)
        cmd_str = " ".join(cmd[:3])
        if len(cmd) > 3:
            cmd_str += "..."
        status = "ok" if returncode == 0 else f"exit {returncode}"
        logger.debug(f"  → Subprocess: {cmd_str} [{status}]")

    def exception_logged(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        for handler in logger.handlers:
            if isinstance(handler, MarkdownFileHandler):
                handler.stream.write(f"\n### Exception Details\n\n")
                if context:
                    handler.stream.write(f"**Context**: {context}\n\n")
                handler.stream.write(f"**Type**: `{exc_type}`\n\n")
                handler.stream.write(f"**Message**: {message}\n\n")
                handler.stream.write(f"**Traceback**:\n\n```\n{traceback}```\n\n")
                handler.stream.flush()
        logger.error(f"{context}: {exc_type}: {message}")
