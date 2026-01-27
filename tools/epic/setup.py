"""Git setup - verify clean state and create branch."""

from __future__ import annotations

import re
import subprocess
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from .event_emitter import EventEmitter

from .agent import AgentFactory
from .schemas import get_output_format

# --- Schemas (single-use, co-located) ---


class BranchName(BaseModel):
    """Suggested branch name for an epic."""

    branch: str = Field(description="Branch name in format epic/<slug>")

    def get_normalized(self) -> str | None:
        return self.branch.lower() if self.branch.startswith("epic/") else None


class ProblemSummary(BaseModel):
    """Short headline summary for TUI display."""

    summary: str = Field(description="Short headline summary (max 60 chars)")


# --- Prompts (single-use, co-located) ---

PROBLEM_SUMMARY = """Create a short headline summary of this problem for display in a status panel.

PROBLEM DESCRIPTION:
{problem_description}

Requirements:
1. Maximum 60 characters
2. Capture the essence of the task in a few words
3. Use sentence case (capitalize first word only)
4. No trailing punctuation
5. Be specific, not generic

Good examples:
- "Add dark mode toggle to settings"
- "Fix login timeout on slow connections"
- "Refactor database connection pooling"
- "Migrate user auth to OAuth2"

Bad examples (too generic or long):
- "Implement new feature"
- "Fix bug"
- "Add the ability for users to customize their dashboard settings and preferences"
"""

BRANCH_NAME = """Suggest a git branch name for this task.

PROBLEM DESCRIPTION:
{problem_description}

Requirements for the branch name:
1. Format: epic/<short-slug>
2. The slug should be 2-5 words, hyphen-separated
3. Capture the essence of the task, not every detail
4. Use lowercase letters, numbers, and hyphens only
5. Maximum 30 characters for the slug portion

Good examples:
- epic/add-dark-mode
- epic/fix-login-timeout
- epic/refactor-db-layer
- epic/update-api-auth

Bad examples (too long/verbose):
- epic/implement-new-feature-that-allows-users-to-export-data
- epic/fix-the-bug-where-login-fails-after-timeout"""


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
        output_format=get_output_format(ProblemSummary),
    ) as agent:
        result = await agent.query(prompt)

    summary = ProblemSummary.model_validate(result)
    if summary.summary:
        # Enforce max length
        if len(summary.summary) > 60:
            return summary.summary[:57] + "..."
        return summary.summary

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
        output_format=get_output_format(BranchName),
    ) as agent:
        result = await agent.query(prompt)

    branch = BranchName.model_validate(result)
    normalized = branch.get_normalized()
    if normalized:
        return normalized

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
