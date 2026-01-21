"""Git setup - verify clean state and create branch."""

from __future__ import annotations

import re
import subprocess
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .event_emitter import EventEmitter

from .agent import AgentFactory
from .prompts import BRANCH_NAME


def has_uncommitted_changes(project_root: Path, emitter: EventEmitter) -> bool:
    """Check if git working directory has uncommitted changes (ignores untracked files)."""
    result = subprocess.run(
        ["git", "status", "--porcelain", "-uno"],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    emitter.subprocess_completed(
        ["git", "status", "--porcelain", "-uno"],
        result.returncode,
        result.stdout,
        result.stderr,
    )
    has_changes = bool(result.stdout.strip())
    emitter.log_message("DEBUG", f"Has uncommitted changes: {has_changes}")
    return has_changes


async def suggest_branch_name(
    description: str,
    agent_factory: AgentFactory,
    emitter: EventEmitter,
) -> str:
    """Ask Claude to suggest a concise branch name."""
    prompt = BRANCH_NAME.format(problem_description=description)

    async with agent_factory.create_agent(model="haiku") as agent:
        result = await agent.query(prompt)

    branch_name = parse_branch_name(result)
    if branch_name:
        return branch_name

    # Fallback to simple slugification if Claude response parsing fails
    emitter.log_message("WARNING", "Claude response parsing failed, using fallback")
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


def create_branch(branch_name: str, project_root: Path, emitter: EventEmitter) -> None:
    """Create and switch to a new git branch."""
    # Check if branch already exists
    emitter.log_message("DEBUG", f"Checking if branch exists: {branch_name}")
    result = subprocess.run(
        ["git", "branch", "--list", branch_name],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    emitter.subprocess_completed(
        ["git", "branch", "--list", branch_name],
        result.returncode,
        result.stdout,
        result.stderr,
    )
    if result.stdout.strip():
        err = SetupError(f"Branch '{branch_name}' already exists")
        tb = traceback.format_exception(type(err), err, err.__traceback__)
        emitter.exception_logged(type(err).__name__, str(err), "Branch already exists", "".join(tb))
        raise err

    # Create and checkout branch
    emitter.log_message("DEBUG", f"Creating branch: {branch_name}")
    result = subprocess.run(
        ["git", "checkout", "-b", branch_name],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    emitter.subprocess_completed(
        ["git", "checkout", "-b", branch_name],
        result.returncode,
        result.stdout,
        result.stderr,
    )
    if result.returncode != 0:
        err = SetupError(f"Failed to create branch: {result.stderr}")
        tb = traceback.format_exception(type(err), err, err.__traceback__)
        emitter.exception_logged(
            type(err).__name__, str(err), "Branch creation failed", "".join(tb)
        )
        raise err
    emitter.log_message("DEBUG", f"Branch created successfully: {branch_name}")


class SetupError(Exception):
    """Raised when setup fails."""

    pass
