"""Phase 2: Research - analyze codebase and gather external information."""

from __future__ import annotations

import logging
from pathlib import Path

from ..claude_client import ClaudeClient
from ..prompts import (
    RESEARCH_CODEBASE,
    RESEARCH_EXTERNAL,
    RESEARCH_APPROACH,
    format_requirements,
)
from ..state import EpicState, Phase

logger = logging.getLogger("epic")


async def run_research(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
) -> None:
    """
    Phase 2: Research

    - Analyze existing codebase
    - Conduct external research via Perplexity
    - Document solution approach
    """
    logger.info("Phase 2: Research")

    requirements_text = format_requirements(state.problem.requirements)

    # Step 1: Codebase analysis
    logger.info("  → Analyzing codebase...")
    prompt = RESEARCH_CODEBASE.format(
        problem_description=state.problem.description,
        requirements=requirements_text,
    )
    response = await claude.invoke(prompt, continue_session=False)
    state.research.codebase_analysis = response.result

    # Step 2: External research
    logger.info("  → Querying Perplexity...")
    prompt = RESEARCH_EXTERNAL.format(
        problem_description=state.problem.description,
        requirements=requirements_text,
        codebase_analysis=state.research.codebase_analysis,
    )
    response = await claude.invoke(prompt, continue_session=True)
    state.research.external_research = response.result

    # Step 3: Solution approach
    logger.info("  → Documenting solution approach...")
    prompt = RESEARCH_APPROACH.format(
        problem_description=state.problem.description,
        requirements=requirements_text,
        codebase_analysis=state.research.codebase_analysis,
        external_research=state.research.external_research,
    )
    response = await claude.invoke(prompt, continue_session=True)
    state.research.solution_approach = response.result

    state.phase = Phase.MAGNITUDE
