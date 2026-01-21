"""Git utilities for epic orchestration."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Callable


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


def run_command(
    cmd: list[str],
    cwd: Path,
    timeout: Optional[int] = None,
    log_fn: Optional[Callable[[list[str], int, str, str], None]] = None,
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


def git_add(
    path: str,
    cwd: Path,
    log_fn: Optional[Callable[[list[str], int, str, str], None]] = None,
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
    log_fn: Optional[Callable[[list[str], int, str, str], None]] = None,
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


def git_get_head_hash(cwd: Path) -> Optional[str]:
    """Get current HEAD commit hash."""
    result = run_command(["git", "rev-parse", "HEAD"], cwd)
    if result.success:
        return result.stdout.strip()
    return None


def git_stage_and_commit(
    path: str,
    message: str,
    cwd: Path,
    log_fn: Optional[Callable[[list[str], int, str, str], None]] = None,
) -> tuple[bool, Optional[str], Optional[str]]:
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
    log_fn: Optional[Callable[[list[str], int, str, str], None]] = None,
) -> tuple[bool, Optional[str]]:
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
