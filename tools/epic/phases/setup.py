"""Phase 0: Git setup - verify clean state and create branch."""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

from ..claude_client import ClaudeClient
from ..logging_setup import log_subprocess, log_exception
from ..prompts import BRANCH_NAME
from ..state import EpicState, Phase

logger = logging.getLogger("epic")


async def run_setup(state: EpicState, project_root: Path, claude: ClaudeClient) -> None:
    """
    Phase 0: Setup

    - Verify no uncommitted changes (root tasks only)
    - For root tasks: create and switch to epic/<slug> branch
    - For subtasks: skip entirely (use parent's branch, no clean check)
    """
    logger.info("Phase 0: Setup")

    # Subtasks skip setup entirely - they run within parent's context
    if state.is_subtask():
        logger.info("  → Subtask: using parent branch")
        state.phase = Phase.REQUIREMENTS
        return

    # Root task: verify clean working directory
    logger.info("  → Checking for uncommitted changes...")
    if has_uncommitted_changes(project_root):
        raise SetupError("Working directory has uncommitted changes. Commit or stash them first.")

    # Root task: create branch using Claude-suggested name
    logger.info("  → Asking Claude for branch name...")
    branch_name = await suggest_branch_name(state.problem.description, claude)
    logger.info(f"  → Creating branch: {branch_name}")

    create_branch(branch_name, project_root)
    state.branch = branch_name
    state.phase = Phase.REQUIREMENTS


def has_uncommitted_changes(project_root: Path) -> bool:
    """Check if git working directory has uncommitted changes (ignores untracked files)."""
    result = subprocess.run(
        ["git", "status", "--porcelain", "-uno"],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    log_subprocess(["git", "status", "--porcelain", "-uno"], result.returncode, result.stdout, result.stderr)
    has_changes = bool(result.stdout.strip())
    logger.debug(f"Has uncommitted changes: {has_changes}")
    return has_changes


async def suggest_branch_name(description: str, claude: ClaudeClient) -> str:
    """Ask Claude to suggest a concise branch name."""
    prompt = BRANCH_NAME.format(problem_description=description)
    response = await claude.invoke(prompt, continue_session=False)

    branch_name = parse_branch_name(response.result)
    if branch_name:
        return branch_name

    # Fallback to simple slugification if Claude response parsing fails
    logger.warning("  → Claude response parsing failed, using fallback")
    return fallback_branch_name(description)


def parse_branch_name(response: str) -> str | None:
    """Extract branch name from BRANCH: format."""
    match = re.search(r"BRANCH:\s*(epic/[a-z0-9-]+)", response, re.IGNORECASE)
    if match:
        return match.group(1).lower()
    return None


def fallback_branch_name(description: str) -> str:
    """Generate branch name from description: epic/<slugified-description>."""
    slug = description.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    slug = slug.strip("-")

    if len(slug) > 50:
        slug = slug[:50].rstrip("-")

    return f"epic/{slug}"


def create_branch(branch_name: str, project_root: Path) -> None:
    """Create and switch to a new git branch."""
    # Check if branch already exists
    logger.debug(f"Checking if branch exists: {branch_name}")
    result = subprocess.run(
        ["git", "branch", "--list", branch_name],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    log_subprocess(["git", "branch", "--list", branch_name], result.returncode, result.stdout, result.stderr)
    if result.stdout.strip():
        err = SetupError(f"Branch '{branch_name}' already exists")
        log_exception(err, "Branch already exists")
        raise err

    # Create and checkout branch
    logger.debug(f"Creating branch: {branch_name}")
    result = subprocess.run(
        ["git", "checkout", "-b", branch_name],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    log_subprocess(["git", "checkout", "-b", branch_name], result.returncode, result.stdout, result.stderr)
    if result.returncode != 0:
        err = SetupError(f"Failed to create branch: {result.stderr}")
        log_exception(err, "Branch creation failed")
        raise err
    logger.debug(f"Branch created successfully: {branch_name}")


class SetupError(Exception):
    """Raised when setup phase fails."""
    pass
