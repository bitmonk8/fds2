"""Logging setup for epic orchestrator.

Writes comprehensive markdown logs to <project>/.epic/logs/<task_id>.md
Console gets brief human-readable messages.
"""

from __future__ import annotations

import logging
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

# Global reference to current log file path
_current_log_path: Optional[Path] = None


def get_log_dir(project_root: Path) -> Path:
    """Get the log directory in the project's .epic folder, creating it if needed."""
    log_dir = project_root / ".epic" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def get_current_log_path() -> Optional[Path]:
    """Get the path to the current log file."""
    return _current_log_path


class MarkdownFileHandler(logging.FileHandler):
    """File handler that formats logs as markdown."""

    def __init__(self, filename: str, task_id: str):
        super().__init__(filename, mode="a", encoding="utf-8")
        self.task_id = task_id
        self._write_header()

    def _write_header(self) -> None:
        """Write markdown header to new log file."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        header = f"""# Epic Task Log

- **Task ID**: `{self.task_id}`
- **Started**: {timestamp}
- **Platform**: {sys.platform}

---

"""
        self.stream.write(header)
        self.stream.flush()

    def emit(self, record: logging.LogRecord) -> None:
        """Emit a log record formatted as markdown."""
        try:
            timestamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:-3]
            level = record.levelname
            msg = self.format(record)

            # Format based on level
            if level == "ERROR":
                line = f"\n### {timestamp} ERROR\n\n{msg}\n"
            elif level == "WARNING":
                line = f"\n**{timestamp} WARNING**: {msg}\n"
            elif level == "DEBUG":
                line = f"- `{timestamp}` {msg}\n"
            else:
                line = f"- {timestamp} {msg}\n"

            self.stream.write(line)
            self.stream.flush()
        except Exception:
            self.handleError(record)


class BriefConsoleFormatter(logging.Formatter):
    """Console formatter that outputs brief, human-friendly messages."""

    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        if record.levelno >= logging.ERROR:
            return f"[epic] ERROR: {msg}"
        elif record.levelno >= logging.WARNING:
            return f"[epic] WARN: {msg}"
        return f"[epic] {msg}"


def setup_logging(task_id: str, project_root: Path) -> Path:
    """
    Configure logging with markdown file output and brief console output.

    Args:
        task_id: Unique identifier for this task run
        project_root: Path to the project root directory

    Returns:
        Path to the log file
    """
    global _current_log_path

    logger = logging.getLogger("epic")
    logger.setLevel(logging.DEBUG)

    # Remove existing handlers
    logger.handlers.clear()

    # Create log file with timestamp and task_id
    log_dir = get_log_dir(project_root)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_filename = f"{timestamp}_{task_id[:8]}.md"
    log_path = log_dir / log_filename
    _current_log_path = log_path

    # File handler - detailed markdown format
    file_handler = MarkdownFileHandler(str(log_path), task_id)
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(file_handler)

    # Console handler - brief format
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(BriefConsoleFormatter())
    logger.addHandler(console_handler)

    logger.debug(f"Log file initialized: {log_path}")

    return log_path


def log_section(title: str) -> None:
    """Log a section header (markdown h2)."""
    logger = logging.getLogger("epic")
    # Write directly to file handlers
    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            handler.stream.write(f"\n## {title}\n\n")
            handler.stream.flush()


def log_subsection(title: str) -> None:
    """Log a subsection header (markdown h3)."""
    logger = logging.getLogger("epic")
    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            handler.stream.write(f"\n### {title}\n\n")
            handler.stream.flush()


def log_code_block(content: str, language: str = "") -> None:
    """Log a code block to the file."""
    logger = logging.getLogger("epic")
    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            handler.stream.write(f"\n```{language}\n{content}\n```\n\n")
            handler.stream.flush()


def log_exception(exc: Exception, context: str = "") -> None:
    """
    Log detailed exception information to file.

    Args:
        exc: The exception to log
        context: Additional context about what was happening
    """
    logger = logging.getLogger("epic")

    # Get full traceback
    tb = traceback.format_exception(type(exc), exc, exc.__traceback__)
    tb_str = "".join(tb)

    # Write detailed info to file
    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            handler.stream.write(f"\n### Exception Details\n\n")
            if context:
                handler.stream.write(f"**Context**: {context}\n\n")
            handler.stream.write(f"**Type**: `{type(exc).__name__}`\n\n")
            handler.stream.write(f"**Message**: {exc}\n\n")
            handler.stream.write(f"**Traceback**:\n\n```\n{tb_str}```\n\n")
            handler.stream.flush()


def log_claude_invocation(
    prompt: str,
    response_result: str,
    cost_usd: float,
    duration_ms: int,
    session_id: str,
    continue_session: bool,
) -> None:
    """Log a Claude Code invocation with full details."""
    logger = logging.getLogger("epic")

    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            handler.stream.write(f"\n#### Claude Invocation\n\n")
            handler.stream.write(f"- **Session**: `{session_id}`\n")
            handler.stream.write(f"- **Continue**: {continue_session}\n")
            handler.stream.write(f"- **Cost**: ${cost_usd:.4f}\n")
            handler.stream.write(f"- **Duration**: {duration_ms}ms\n\n")
            handler.stream.write(f"**Prompt**:\n\n```\n{prompt[:2000]}{'...' if len(prompt) > 2000 else ''}\n```\n\n")
            handler.stream.write(f"**Response** ({len(response_result)} chars):\n\n```\n{response_result[:2000]}{'...' if len(response_result) > 2000 else ''}\n```\n\n")
            handler.stream.flush()


def log_subprocess(cmd: list[str], returncode: int, stdout: str, stderr: str) -> None:
    """Log a subprocess execution with output."""
    logger = logging.getLogger("epic")

    cmd_str = " ".join(cmd)
    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            handler.stream.write(f"\n#### Subprocess: `{cmd_str}`\n\n")
            handler.stream.write(f"- **Return code**: {returncode}\n\n")
            if stdout.strip():
                handler.stream.write(f"**stdout**:\n```\n{stdout[:1000]}{'...' if len(stdout) > 1000 else ''}\n```\n\n")
            if stderr.strip():
                handler.stream.write(f"**stderr**:\n```\n{stderr[:1000]}{'...' if len(stderr) > 1000 else ''}\n```\n\n")
            handler.stream.flush()


def finalize_log(
    status: str,
    error_message: Optional[str] = None,
    total_duration_ms: int = 0,
    total_cost_usd: float = 0.0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    session_count: int = 0,
    subtask_count: int = 0,
    branch: str = "",
) -> None:
    """Write final summary to log file."""
    logger = logging.getLogger("epic")
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for handler in logger.handlers:
        if isinstance(handler, MarkdownFileHandler):
            handler.stream.write(f"\n---\n\n## Final Summary\n\n")
            handler.stream.write(f"- **Status**: {status}\n")
            handler.stream.write(f"- **Completed**: {timestamp}\n")
            if branch:
                handler.stream.write(f"- **Branch**: `{branch}`\n")
            if error_message:
                handler.stream.write(f"- **Error**: {error_message}\n")

            # Duration formatting
            if total_duration_ms > 0:
                seconds = total_duration_ms // 1000
                minutes = seconds // 60
                hours = minutes // 60
                if hours > 0:
                    duration_str = f"{hours}h {minutes % 60}m {seconds % 60}s"
                elif minutes > 0:
                    duration_str = f"{minutes}m {seconds % 60}s"
                else:
                    duration_str = f"{seconds}s"
                handler.stream.write(f"- **Duration**: {duration_str}\n")

            handler.stream.write(f"\n### Metrics\n\n")
            handler.stream.write(f"| Metric | Value |\n")
            handler.stream.write(f"|--------|-------|\n")
            handler.stream.write(f"| Sessions | {session_count} |\n")
            handler.stream.write(f"| Subtasks | {subtask_count} |\n")
            handler.stream.write(f"| Input Tokens | {input_tokens:,} |\n")
            handler.stream.write(f"| Output Tokens | {output_tokens:,} |\n")
            handler.stream.write(f"| Cached Tokens | {cached_tokens:,} |\n")
            handler.stream.write(f"| Estimated Cost | ${total_cost_usd:.4f} |\n")
            handler.stream.flush()
