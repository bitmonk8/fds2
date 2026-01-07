"""Phase 3: Magnitude analysis - classify task as SMALL or LARGE."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ..claude_client import ClaudeClient
from ..prompts import MAGNITUDE_ANALYSIS, format_requirements
from ..state import EpicState, Phase, Magnitude

logger = logging.getLogger("epic")


async def run_magnitude(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
) -> None:
    """
    Phase 3: Magnitude Analysis

    Classify task as SMALL or LARGE based on scope and complexity.
    """
    logger.info("Phase 3: Magnitude Analysis")

    prompt = MAGNITUDE_ANALYSIS.format(
        problem_description=state.problem.description,
        requirements=format_requirements(state.problem.requirements),
        solution_approach=state.research.solution_approach,
    )

    logger.info("  → Analyzing magnitude...")
    response = await claude.invoke(prompt, continue_session=True)

    magnitude, subtask_count = parse_magnitude_response(response.result)

    state.magnitude = magnitude
    logger.info(f"  → Magnitude: {magnitude.value}")

    if magnitude == Magnitude.LARGE:
        state.phase = Phase.DECOMPOSE
        # Store subtask count hint in execution state temporarily
        state.execution.max_verification_attempts = subtask_count  # Reusing field as hint
    else:
        state.phase = Phase.EXECUTE


def parse_magnitude_response(response: str) -> tuple[Magnitude, int]:
    """Parse magnitude classification from response."""
    # Try multiple patterns for robustness
    patterns = [
        r"MAGNITUDE:\s*(SMALL|LARGE)",  # Standard format
        r"^(SMALL|LARGE)\b",  # Just the word at start
        r"\b(LARGE|SMALL)\s+task\b",  # "LARGE task" or "SMALL task"
    ]

    magnitude_str = None
    for pattern in patterns:
        match = re.search(pattern, response, re.IGNORECASE | re.MULTILINE)
        if match:
            magnitude_str = match.group(1).upper()
            break

    if not magnitude_str:
        # Default to LARGE if parsing fails - safer to over-estimate than under-estimate
        logger.warning("  → Could not parse magnitude, defaulting to LARGE (safe fallback)")
        return Magnitude.LARGE, 5

    magnitude = Magnitude(magnitude_str)

    # For LARGE tasks, extract subtask count
    subtask_count = 5  # Default
    if magnitude == Magnitude.LARGE:
        count_match = re.search(r"SUBTASK_COUNT:\s*(\d+)", response)
        if count_match:
            subtask_count = int(count_match.group(1))
            # Clamp to 2-10 range
            subtask_count = max(2, min(10, subtask_count))

    return magnitude, subtask_count
