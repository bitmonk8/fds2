"""3-tier command filter for blocking build/test/lint during implementation.

Prevents agents from running build, test, or lint commands — the orchestrator
handles those. Three tiers, evaluated in order:

  Tier 0 — Config match: exact match against verification config commands.
  Tier 1 — Quick reject: mechanical pattern match on known build/test/lint tokens.
  Tier 2 — Quick allow: mechanical pattern match on common implementation tools.
  Tier 3 — Haiku classification: LLM fallback for unrecognized commands.
"""

from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from .context import AgentContext


class CommandClassification(BaseModel):
    """Classification result for tier-3 haiku command filter."""

    is_build_test_lint: str = Field(
        description="YES if the command is a build/test/lint/compilation command, NO otherwise."
    )


# Tier 1: reject if first token of any pipeline segment matches these.
# These are common build/test/lint tools that should be blocked even if
# not in the project's verification config.
_REJECT_TOKENS: frozenset[str] = frozenset(
    {
        "ninja",
        "meson",
        "cmake",
        "make",
        "ctest",
        "pytest",
        "doctest",
        "clang-tidy",
        "clang-format",
        "mtest",
        "doctest_runner",
    }
)

# Modules rejected after `python -m <module>`.
_REJECT_PYTHON_MODULES: frozenset[str] = frozenset(
    {
        "pytest",
    }
)

# Tier 2: allow if first token matches these (safe implementation tools).
_ALLOW_TOKENS: frozenset[str] = frozenset(
    {
        "git",
        "grep",
        "rg",
        "find",
        "ls",
        "dir",
        "cat",
        "head",
        "tail",
        "sed",
        "awk",
        "wc",
        "diff",
        "sort",
        "uniq",
        "mkdir",
        "cp",
        "mv",
        "rm",
        "touch",
        "echo",
        "printf",
        "cd",
        "pwd",
        "which",
        "where",
        "env",
        "set",
        "type",
        "python",
        "python3",
    }
)

_REJECT_MESSAGE = (
    "Command blocked: the orchestrator handles builds, tests, and linting. "
    "Do not run build/test/lint commands directly."
)


_SEGMENT_SPLIT = re.compile(r"\|{1,2}|&&|;")


def _tokenize_segments(command: str) -> list[list[str]]:
    """Split a command string into segments separated by |, ||, &&, or ;.

    Returns a list of token-lists. Best-effort: falls back to simple
    split on shlex failure (e.g., unbalanced quotes).
    """
    segments: list[list[str]] = []
    for segment in _SEGMENT_SPLIT.split(command):
        segment = segment.strip()
        if not segment:
            continue
        try:
            tokens = shlex.split(segment)
        except ValueError:
            tokens = segment.split()
        if tokens:
            segments.append(tokens)
    return segments


def _is_rejected_by_config(
    segments: list[list[str]], config_commands: set[tuple[str, ...]]
) -> bool:
    """Tier 0: reject if any segment matches a verification config command.

    Checks for exact command match (e.g., ["python", "please.py", "build"]).
    """
    for tokens in segments:
        token_tuple = tuple(tokens)
        if token_tuple in config_commands:
            return True
        # Also check for prefix match (e.g., "python please.py build --verbose" matches
        # config command "python please.py build")
        for config_cmd in config_commands:
            if len(tokens) >= len(config_cmd) and tuple(tokens[: len(config_cmd)]) == config_cmd:
                return True
    return False


def _is_rejected_by_tier1(segments: list[list[str]]) -> bool:
    """Tier 1: reject known build/test/lint commands."""
    for tokens in segments:
        first = tokens[0].lower()
        if first in _REJECT_TOKENS:
            return True
        # python -m pytest / python3 -m pytest
        if first in ("python", "python3") and len(tokens) > 1:
            arg = tokens[1].lower()
            # python -m pytest / python3 -m pytest
            if arg == "-m" and len(tokens) > 2 and tokens[2].lower() in _REJECT_PYTHON_MODULES:
                return True
    return False


def _is_allowed_by_tier2(segments: list[list[str]]) -> bool:
    """Tier 2: allow if ALL segments start with known safe tokens."""
    for tokens in segments:
        first = tokens[0].lower()
        if first not in _ALLOW_TOKENS:
            return False
    return True


async def _classify_with_haiku(context: AgentContext, command: str) -> bool:
    """Tier 3: ask Haiku whether command is build/test/lint. Returns True if allowed."""
    from .agent import query

    result = await query(
        context,
        f"Is this a build, test, lint, or compilation command? "
        f"Answer YES or NO.\n\nCommand: {command}",
        output_model=CommandClassification,
        model="haiku",
    )
    return str(result.is_build_test_lint).strip().upper() != "YES"


async def filter_command(context: AgentContext, command: str) -> str | None:
    """Check whether a bash command should be allowed.

    Returns None if allowed, or a rejection message string if blocked.

    Tiers are evaluated in order:
    - Tier 0: Reject if matches verification config commands
    - Tier 1: Reject if matches known build/test/lint tokens
    - Tier 2: Allow if all segments are known safe tools
    - Tier 3: Ask Haiku to classify unrecognized commands
    """
    segments = _tokenize_segments(command)
    if not segments:
        return None  # empty command — allow

    # Tier 0: Check against verification config commands
    config_commands = context.verification.get_command_tuples()
    if _is_rejected_by_config(segments, config_commands):
        return _REJECT_MESSAGE

    # Tier 1: Quick reject known build/test/lint tools
    if _is_rejected_by_tier1(segments):
        return _REJECT_MESSAGE

    # Tier 2: Quick allow known safe tools
    if _is_allowed_by_tier2(segments):
        return None

    # Tier 3: haiku classification
    allowed = await _classify_with_haiku(context, command)
    if not allowed:
        return _REJECT_MESSAGE

    return None
