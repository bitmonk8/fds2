"""Git utilities for epic orchestration."""

from __future__ import annotations

import asyncio
import os
import platform
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CommandResult:
    """Result from running a command."""

    success: bool
    stdout: str
    stderr: str
    returncode: int

    @property
    def output(self) -> str:
        """Combined stdout and stderr."""
        return f"{self.stdout}\n{self.stderr}".strip()


def truncate_output(
    text: str,
    max_lines: int = 150,
    head_lines: int = 30,
    tail_lines: int = 100,
) -> str:
    """Truncate output, keeping head and tail for error context.

    Compilation errors are typically at the end, but header info (command, paths)
    is at the start. Keep both ends, drop the middle.

    Args:
        text: The text to truncate
        max_lines: Don't truncate if fewer than this many lines
        head_lines: Number of lines to keep from start
        tail_lines: Number of lines to keep from end

    Returns:
        Truncated text with indicator if lines were removed
    """
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text

    removed = len(lines) - head_lines - tail_lines
    head = lines[:head_lines]
    tail = lines[-tail_lines:]
    return "\n".join([*head, f"\n... [{removed} lines omitted] ...\n", *tail])


def run_command(
    cmd: list[str],
    cwd: Path,
    timeout: int | None = None,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> CommandResult:
    """Run a command and return result.

    Args:
        cmd: Command and arguments
        cwd: Working directory
        timeout: Optional timeout in seconds
        log_fn: Optional callback for logging (cmd, returncode, stdout, stderr)

    Returns:
        CommandResult with success, stdout, stderr, returncode
    """
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout,
        )

        if log_fn:
            log_fn(cmd, result.returncode, result.stdout, result.stderr)

        return CommandResult(
            success=result.returncode == 0,
            stdout=result.stdout,
            stderr=result.stderr,
            returncode=result.returncode,
        )

    except subprocess.TimeoutExpired:
        error_msg = f"Command timed out after {timeout} seconds"
        if log_fn:
            log_fn(cmd, -1, "", error_msg)
        return CommandResult(
            success=False,
            stdout="",
            stderr=error_msg,
            returncode=-1,
        )

    except Exception as e:
        error_msg = f"Command failed: {e}"
        if log_fn:
            log_fn(cmd, -1, "", error_msg)
        return CommandResult(
            success=False,
            stdout="",
            stderr=error_msg,
            returncode=-1,
        )


async def async_run_command(
    cmd: list[str],
    cwd: Path,
    timeout: int | None = None,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> CommandResult:
    """Run a command asynchronously without blocking the event loop.

    Uses asyncio.create_subprocess_exec for non-blocking execution.
    Equivalent to run_command() but async-safe.

    Args:
        cmd: Command and arguments
        cwd: Working directory
        timeout: Optional timeout in seconds
        log_fn: Optional callback for logging

    Returns:
        CommandResult with success, stdout, stderr, returncode
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd),
        )

        try:
            if timeout:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(), timeout=timeout
                )
            else:
                stdout_bytes, stderr_bytes = await proc.communicate()
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            error_msg = f"Command timed out after {timeout} seconds"
            if log_fn:
                log_fn(cmd, -1, "", error_msg)
            return CommandResult(
                success=False,
                stdout="",
                stderr=error_msg,
                returncode=-1,
            )

        stdout = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
        stderr = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""
        returncode = proc.returncode if proc.returncode is not None else -1

        if log_fn:
            log_fn(cmd, returncode, stdout, stderr)

        return CommandResult(
            success=returncode == 0,
            stdout=stdout,
            stderr=stderr,
            returncode=returncode,
        )

    except Exception as e:
        error_msg = f"Command failed: {e}"
        if log_fn:
            log_fn(cmd, -1, "", error_msg)
        return CommandResult(
            success=False,
            stdout="",
            stderr=error_msg,
            returncode=-1,
        )


def git_add(
    path: str,
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> CommandResult:
    """Stage files for commit.

    Args:
        path: Path to add (e.g., ".", "-A", "specific/file.py")
        cwd: Working directory
        log_fn: Optional logging callback

    Returns:
        CommandResult
    """
    cmd = ["git", "add", path] if path != "-A" else ["git", "add", "-A"]
    return run_command(cmd, cwd, log_fn=log_fn)


def git_has_staged_changes(cwd: Path) -> bool:
    """Check if there are staged changes to commit."""
    result = run_command(["git", "diff", "--cached", "--quiet"], cwd)
    return result.returncode != 0  # Non-zero means there are changes


def git_commit(
    message: str,
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> CommandResult:
    """Create a commit with the given message.

    Args:
        message: Commit message
        cwd: Working directory
        log_fn: Optional logging callback

    Returns:
        CommandResult
    """
    return run_command(["git", "commit", "-m", message], cwd, log_fn=log_fn)


def git_get_head_hash(cwd: Path) -> str | None:
    """Get current HEAD commit hash."""
    result = run_command(["git", "rev-parse", "HEAD"], cwd)
    if result.success:
        return result.stdout.strip()
    return None


def git_stage_and_commit(
    path: str,
    message: str,
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> tuple[bool, str | None, str | None]:
    """Stage and commit changes.

    Args:
        path: Path to stage (e.g., ".", "-A", "specific/path")
        message: Commit message
        cwd: Working directory
        log_fn: Optional logging callback

    Returns:
        Tuple of (success, commit_hash, error_message)
        If no changes to commit, returns (True, current_head_hash, None)
    """
    # Stage changes
    add_result = git_add(path, cwd, log_fn=log_fn)
    if not add_result.success:
        return False, None, f"git add failed: {add_result.stderr}"

    # Check if there are changes to commit
    if not git_has_staged_changes(cwd):
        # No changes - return current HEAD
        head = git_get_head_hash(cwd)
        return True, head, None

    # Commit
    commit_result = git_commit(message, cwd, log_fn=log_fn)
    if not commit_result.success:
        return False, None, f"git commit failed: {commit_result.stderr}"

    # Get commit hash
    head = git_get_head_hash(cwd)
    return True, head, None


def git_rollback(
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> tuple[bool, str | None]:
    """Rollback uncommitted changes.

    Discards all changes to tracked files and removes untracked files.

    Args:
        cwd: Working directory
        log_fn: Optional logging callback

    Returns:
        Tuple of (success, error_message)
    """
    # Discard changes to tracked files
    checkout_result = run_command(["git", "checkout", "."], cwd, log_fn=log_fn)

    # Remove untracked files
    clean_result = run_command(["git", "clean", "-fd"], cwd, log_fn=log_fn)

    if not checkout_result.success:
        return False, f"git checkout failed: {checkout_result.stderr}"
    if not clean_result.success:
        return False, f"git clean failed: {clean_result.stderr}"

    return True, None


def deduplicate_errors(error_text: str, max_per_pattern: int = 3, max_total_lines: int = 50) -> str:
    """Deduplicate build errors by pattern.

    Groups errors by message (stripping file paths and line numbers),
    keeps first max_per_pattern occurrences of each unique error,
    caps total at max_total_lines.
    """
    lines = error_text.splitlines()
    # Strip file paths and line numbers: "src/foo.cpp:42:10: error: ..." -> "error: ..."
    path_pattern = re.compile(r"^[^\s:]+:\d+[:\d]*:\s*")

    error_groups: dict[str, list[str]] = {}
    non_error_lines: list[str] = []

    for line in lines:
        stripped = path_pattern.sub("", line.strip())
        if stripped.startswith(("error:", "warning:", "note:")):
            key = stripped[:100]  # Group by first 100 chars of stripped error
            if key not in error_groups:
                error_groups[key] = []
            error_groups[key].append(line)
        else:
            non_error_lines.append(line)

    # Build deduplicated output
    result_lines: list[str] = []

    for _key, occurrences in error_groups.items():
        kept = occurrences[:max_per_pattern]
        result_lines.extend(kept)
        remaining = len(occurrences) - max_per_pattern
        if remaining > 0:
            result_lines.append(f"  ... ({remaining} more occurrences of similar error)")

    # Add some non-error context
    result_lines.extend(non_error_lines[:10])

    # Cap total
    if len(result_lines) > max_total_lines:
        result_lines = result_lines[:max_total_lines]
        result_lines.append(f"... (output truncated to {max_total_lines} lines)")

    return "\n".join(result_lines)


async def async_git_stage_and_commit(
    path: str,
    message: str,
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> tuple[bool, str | None, str | None]:
    """Stage and commit changes without blocking the event loop.

    Async equivalent of git_stage_and_commit().

    Args:
        path: Path to stage (e.g., ".", "-A", "specific/path")
        message: Commit message
        cwd: Working directory
        log_fn: Optional logging callback

    Returns:
        Tuple of (success, commit_hash, error_message)
        If no changes to commit, returns (True, current_head_hash, None)
    """
    # Stage changes
    cmd = ["git", "add", path] if path != "-A" else ["git", "add", "-A"]
    add_result = await async_run_command(cmd, cwd, log_fn=log_fn)
    if not add_result.success:
        return False, None, f"git add failed: {add_result.stderr}"

    # Check if there are staged changes
    diff_result = await async_run_command(["git", "diff", "--cached", "--quiet"], cwd)
    if diff_result.returncode == 0:
        # No changes - return current HEAD
        head_result = await async_run_command(["git", "rev-parse", "HEAD"], cwd)
        head = head_result.stdout.strip() if head_result.success else None
        return True, head, None

    # Commit
    commit_result = await async_run_command(["git", "commit", "-m", message], cwd, log_fn=log_fn)
    if not commit_result.success:
        return False, None, f"git commit failed: {commit_result.stderr}"

    # Get commit hash
    head_result = await async_run_command(["git", "rev-parse", "HEAD"], cwd)
    head = head_result.stdout.strip() if head_result.success else None
    return True, head, None


async def async_git_rollback(
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> tuple[bool, str | None]:
    """Rollback uncommitted changes without blocking the event loop.

    Async equivalent of git_rollback().

    Args:
        cwd: Working directory
        log_fn: Optional logging callback

    Returns:
        Tuple of (success, error_message)
    """
    # Discard changes to tracked files
    checkout_result = await async_run_command(["git", "checkout", "."], cwd, log_fn=log_fn)

    # Remove untracked files
    clean_result = await async_run_command(["git", "clean", "-fd"], cwd, log_fn=log_fn)

    if not checkout_result.success:
        return False, f"git checkout failed: {checkout_result.stderr}"
    if not clean_result.success:
        return False, f"git clean failed: {clean_result.stderr}"

    return True, None


_ARTIFACT_PATTERNS = [
    re.compile(r"^__diff_tmp"),
    re.compile(r"^__temp"),
    re.compile(r"\.tmp$"),
]


def _is_artifact(basename: str) -> bool:
    """Check if a filename matches known artifact patterns."""
    return any(pat.search(basename) for pat in _ARTIFACT_PATTERNS)


def _remove_file(filepath: Path, *, reserved: bool = False) -> None:
    """Remove a file, handling Windows reserved names."""
    if reserved and platform.system() == "Windows":
        extended = f"\\\\?\\{filepath.resolve()}"
        os.remove(extended)
    else:
        filepath.unlink(missing_ok=True)


async def async_cleanup_artifacts(
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> list[str]:
    """Remove artifact files (Windows reserved names, temp files) from git status.

    Uses async_run_command() to avoid blocking the event loop.

    Returns list of removed file paths.
    """
    from .validation import WINDOWS_RESERVED_NAMES

    result = await async_run_command(["git", "status", "--porcelain"], cwd, timeout=30)
    if not result.success:
        return []

    removed: list[str] = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        # Status is first 2 chars, then space, then filename
        filename = line[3:].strip()
        if not filename:
            continue
        basename = Path(filename).name.lower()
        filepath = cwd / filename

        is_reserved = basename in WINDOWS_RESERVED_NAMES
        is_temp_artifact = _is_artifact(basename)

        if not (is_reserved or is_temp_artifact):
            continue

        try:
            _remove_file(filepath, reserved=is_reserved)
            removed.append(filename)
            if log_fn:
                log_fn(["cleanup"], 0, f"Removed artifact: {filename}", "")
        except OSError as e:
            if log_fn:
                log_fn(["cleanup"], 1, "", f"Failed to remove {filename}: {e}")

    return removed
