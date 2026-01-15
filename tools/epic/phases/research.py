"""Phase 2: Research - analyze codebase and gather external information."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..prompts import (
    RESEARCH_CODEBASE,
    RESEARCH_EXTERNAL,
    RESEARCH_APPROACH,
    format_requirements,
)
from ..state import EpicState, Phase


async def run_research(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter",
) -> None:
    """
    Phase 2: Research

    - Analyze existing codebase
    - Conduct external research via Perplexity
    - Document solution approach
    """
    emitter.activity_update("Phase 2: Research")

    requirements_text = format_requirements(state.problem.requirements)

    # Step 1: Codebase analysis
    emitter.activity_update("Analyzing codebase...")
    prompt = RESEARCH_CODEBASE.format(
        problem_description=state.problem.description,
        requirements=requirements_text,
    )
    response = await claude.invoke(prompt, continue_session=False)
    state.research.codebase_analysis = response.result

    # Step 2: External research
    emitter.activity_update("Querying Perplexity...")
    prompt = RESEARCH_EXTERNAL.format(
        problem_description=state.problem.description,
        requirements=requirements_text,
        codebase_analysis=state.research.codebase_analysis,
    )
    response = await claude.invoke(prompt, continue_session=True)
    state.research.external_research = response.result

    # Step 3: Solution approach
    emitter.activity_update("Documenting solution approach...")
    prompt = RESEARCH_APPROACH.format(
        problem_description=state.problem.description,
        requirements=requirements_text,
        codebase_analysis=state.research.codebase_analysis,
        external_research=state.research.external_research,
    )
    response = await claude.invoke(prompt, continue_session=True)
    state.research.solution_approach = response.result

    state.phase = Phase.MAGNITUDE
