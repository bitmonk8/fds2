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
from .constants import (
    get_branch_name_output_format,
    get_problem_summary_output_format,
    parse_branch_name_result,
    parse_problem_summary,
)
from .prompts import BRANCH_NAME, PROBLEM_SUMMARY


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


async def summarize_problem_for_display(
    description: str,
    agent_factory: AgentFactory,
    emitter: EventEmitter,
) -> str:
    """Generate a short headline summary of the problem for TUI display.

    Uses haiku model for fast, low-cost summarization.

    Args:
        description: Full problem description (may be long)
        agent_factory: Factory for creating agents
        emitter: Event emitter for logging

    Returns:
        Short summary (max 60 chars) suitable for TUI display
    """
    # Skip summarization for already-short descriptions
    if len(description) <= 60:
        return description

    prompt = PROBLEM_SUMMARY.format(problem_description=description)

    async with agent_factory.create_agent(
        model="haiku",
        output_format=get_problem_summary_output_format(),
    ) as agent:
        result = await agent.query_structured(prompt)

    summary = parse_problem_summary(result)
    if summary:
        # Enforce max length
        if len(summary) > 60:
            summary = summary[:57] + "..."
        return summary

    # Fallback: truncate original description
    emitter.log_message("WARNING", "Problem summary failed, using truncation fallback")
    return description[:57] + "..."


async def suggest_branch_name(
    description: str,
    agent_factory: AgentFactory,
    emitter: EventEmitter,
) -> str:
    """Ask Claude to suggest a concise branch name."""
    prompt = BRANCH_NAME.format(problem_description=description)

    async with agent_factory.create_agent(
        model="haiku",
        output_format=get_branch_name_output_format(),
    ) as agent:
        result = await agent.query_structured(prompt)

    branch_name = parse_branch_name_result(result)
    if branch_name:
        return branch_name

    # Fallback to simple slugification if structured response validation fails
    emitter.log_message("WARNING", "Structured response parsing failed, using fallback")
    return fallback_branch_name(description)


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
