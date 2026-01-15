"""Phase 2: Requirements extraction from document."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..prompts import REQUIREMENTS_EXTRACT
from ..state import EpicState, Phase


async def run_requirements(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    user_input_fn,
    user_output_fn,
    emitter: "EventEmitter",
) -> None:
    """
    Phase 2: Requirements Extraction

    Extract requirements from the requirements document created in Phase 0.
    """
    emitter.activity_update("Phase 2: Requirements Extraction")

    # Check if we have a requirements document
    if state.problem.requirements_document_path:
        doc_path = project_root / state.problem.requirements_document_path
        if doc_path.exists():
            emitter.activity_update(f"Reading requirements from {state.problem.requirements_document_path}")
            doc_content = doc_path.read_text(encoding="utf-8")

            # Use Claude to extract structured requirements
            prompt = REQUIREMENTS_EXTRACT.format(
                document_content=doc_content,
                problem_description=state.problem.description,
            )
            response = await claude.invoke(prompt, continue_session=False)
            result = response.result.strip()

            requirements = parse_requirements(result)
            if requirements:
                state.problem.requirements = requirements
                state.problem.user_approved = True
                state.phase = Phase.RESEARCH
                emitter.activity_update(f"Extracted {len(requirements)} requirements")
                return
            else:
                emitter.log_message("WARNING", "Failed to extract requirements, using document as single requirement")
                state.problem.requirements = [f"Implement as specified in {state.problem.requirements_document_path}"]
                state.problem.user_approved = True
                state.phase = Phase.RESEARCH
                return
        else:
            emitter.log_message("WARNING", f"Requirements document not found: {doc_path}")

    # Fallback: no document, use problem description directly
    emitter.activity_update("No requirements document, using problem description")
    state.problem.requirements = [state.problem.description]
    state.problem.user_approved = True
    state.phase = Phase.RESEARCH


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
