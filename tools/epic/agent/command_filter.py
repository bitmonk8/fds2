"""3-tier command filter for blocking build/test/lint during implementation.

Prevents agents from running build, test, or lint commands — the orchestrator
handles those. Three tiers, evaluated in order:

  Tier 1 — Quick reject: mechanical pattern match on known build/test/lint tokens.
  Tier 2 — Quick allow: mechanical pattern match on common implementation tools.
  Tier 3 — Haiku classification: LLM fallback for unrecognized commands.
"""

from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .factory import AgentConfigFactory

# Tier 1: reject if first token of any pipeline segment matches these.
_REJECT_TOKENS: frozenset[str] = frozenset(
    {
        "please",
        "please.py",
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

# Tier 1 also rejects `python please.py` (build runner disguised as python).
_REJECT_PYTHON_ARGS: frozenset[str] = frozenset(
    {
        "please.py",
        "please",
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


def _is_rejected_by_tier1(segments: list[list[str]]) -> bool:
    """Tier 1: reject known build/test/lint commands."""
    for tokens in segments:
        first = tokens[0].lower()
        if first in _REJECT_TOKENS:
            return True
        # python please.py build / python -m pytest
        if first in ("python", "python3") and len(tokens) > 1:
            arg = tokens[1].lower()
            if arg in _REJECT_PYTHON_ARGS or arg.endswith("please.py"):
                return True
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


async def _classify_with_haiku(config_factory: AgentConfigFactory, command: str) -> bool:
    """Tier 3: ask Haiku whether command is build/test/lint. Returns True if allowed."""
    from .agent import simple_query

    result = await simple_query(
        config_factory,
        f"Is this a build, test, lint, or compilation command? "
        f"Answer YES or NO.\n\nCommand: {command}",
        output_format=get_output_format_for_classification(),
    )
    answer = result.get("is_build_test_lint", "YES")
    return str(answer).strip().upper() != "YES"


def get_output_format_for_classification() -> dict[str, object]:
    """Output format for tier-3 haiku classification."""
    return {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "is_build_test_lint": {
                    "type": "string",
                    "description": "YES if the command is a build/test/lint/compilation command, NO otherwise.",
                }
            },
            "required": ["is_build_test_lint"],
        },
    }


async def filter_command(config_factory: AgentConfigFactory, command: str) -> str | None:
    """Check whether a bash command should be allowed.

    Returns None if allowed, or a rejection message string if blocked.
    """
    segments = _tokenize_segments(command)
    if not segments:
        return None  # empty command — allow

    if _is_rejected_by_tier1(segments):
        return _REJECT_MESSAGE

    if _is_allowed_by_tier2(segments):
        return None

    # Tier 3: haiku classification
    allowed = await _classify_with_haiku(config_factory, command)
    if not allowed:
        return _REJECT_MESSAGE

    return None
