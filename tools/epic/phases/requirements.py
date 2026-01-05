"""Phase 1: Requirements gathering - iterative problem documentation."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ..claude_client import ClaudeClient
from ..prompts import REQUIREMENTS_INITIAL, REQUIREMENTS_FOLLOWUP
from ..state import EpicState, Phase

logger = logging.getLogger("epic")


def run_requirements(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    user_input_fn,
    user_output_fn,
) -> None:
    """
    Phase 1: Requirements Gathering

    Iteratively document problem and requirements until user approves.
    """
    logger.info("Phase 1: Requirements Gathering")

    # First invocation with initial problem
    prompt = REQUIREMENTS_INITIAL.format(problem_description=state.problem.description)
    continue_session = False

    while True:
        logger.info("  → Invoking Claude Code...")
        response = claude.invoke(prompt, continue_session=continue_session)
        continue_session = True

        result = response.result.strip()

        # Check if approved
        if result.startswith("APPROVED"):
            requirements = parse_requirements(result)
            if requirements:
                state.problem.requirements = requirements
                state.problem.user_approved = True
                state.phase = Phase.RESEARCH
                logger.info("  → Requirements approved")
                return
            else:
                logger.warning("  → APPROVED but no requirements parsed, continuing...")

        # Extract question
        question = parse_question(result)
        if question:
            logger.info("  → Awaiting user confirmation")
            user_output_fn(f"\n{question}\n")
            user_response = user_input_fn("> ")
            prompt = REQUIREMENTS_FOLLOWUP.format(user_response=user_response)
        else:
            # Unexpected response format, treat as needing user input
            logger.warning("  → Unexpected response format")
            user_output_fn(f"\nClaude's response:\n{result}\n")
            user_output_fn("\nPlease provide additional input or type 'approve' to accept:\n")
            user_response = user_input_fn("> ")

            if user_response.lower().strip() == "approve":
                # User forcing approval
                state.problem.user_approved = True
                state.phase = Phase.RESEARCH
                logger.info("  → Requirements approved (user override)")
                return

            prompt = REQUIREMENTS_FOLLOWUP.format(user_response=user_response)


def parse_question(response: str) -> str | None:
    """Extract question from QUESTION: format."""
    match = re.search(r"QUESTION:\s*(.+?)(?:\n|$)", response, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None


def parse_requirements(response: str) -> list[str]:
    """Extract requirements list from APPROVED response."""
    requirements = []
    in_requirements = False

    for line in response.split("\n"):
        line = line.strip()
        if line.upper().startswith("REQUIREMENTS:"):
            in_requirements = True
            continue
        if in_requirements and line.startswith("-"):
            req = line[1:].strip()
            if req:
                requirements.append(req)

    return requirements
