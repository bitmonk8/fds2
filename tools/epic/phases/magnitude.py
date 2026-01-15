"""Phase 3: Magnitude analysis - classify task as SMALL or LARGE."""

from __future__ import annotations

from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..prompts import MAGNITUDE_ANALYSIS, EPIC_EXECUTION_CONTEXT, format_requirements
from ..state import EpicState, Phase, Magnitude

# JSON schema for magnitude classification response
MAGNITUDE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "magnitude": {
            "type": "string",
            "enum": ["SMALL", "LARGE"],
            "description": "Task magnitude classification",
        },
        "reason": {
            "type": "string",
            "description": "Brief explanation for the classification",
        },
        "subtask_count": {
            "type": "integer",
            "minimum": 2,
            "maximum": 10,
            "description": "Suggested number of subtasks (only for LARGE tasks)",
        },
    },
    "required": ["magnitude", "reason"],
    "additionalProperties": False,
}


async def run_magnitude(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter",
) -> None:
    """
    Phase 3: Magnitude Analysis

    Classify task as SMALL or LARGE based on scope and complexity.
    """
    emitter.activity_update("Phase 3: Magnitude Analysis")

    # Build context section for subtasks
    subtask_context = ""
    if state.is_subtask():
        subtask_context = f"""
NOTE: This is a SUBTASK of a larger task.
Parent task: {state.parent_problem_description}
Sibling tasks: {', '.join(state.sibling_descriptions) if state.sibling_descriptions else '(none)'}

Evaluate whether THIS subtask still needs further decomposition.
"""

    prompt = MAGNITUDE_ANALYSIS.format(
        epic_context=EPIC_EXECUTION_CONTEXT,
        problem_description=state.problem.description,
        requirements=format_requirements(state.problem.requirements),
        solution_approach=state.research.solution_approach,
    )

    # Prepend subtask context if applicable
    if subtask_context:
        prompt = subtask_context + "\n" + prompt

    emitter.activity_update("Analyzing magnitude...")
    response = await claude.invoke(
        prompt,
        continue_session=False,  # Fresh session - all context is in prompt
        output_schema=MAGNITUDE_SCHEMA,
    )

    magnitude, subtask_count = parse_magnitude_response(response.structured_output, emitter)

    state.magnitude = magnitude
    emitter.activity_update(f"Magnitude: {magnitude.value}")

    if magnitude == Magnitude.LARGE:
        state.phase = Phase.DECOMPOSE
        # Store subtask count hint in execution state temporarily
        state.execution.max_verification_attempts = subtask_count  # Reusing field as hint
    else:
        state.phase = Phase.EXECUTE


class MagnitudeError(Exception):
    """Raised when magnitude analysis fails."""
    pass


def parse_magnitude_response(
    data: dict[str, Any] | None,
    emitter: "EventEmitter",
) -> tuple[Magnitude, int]:
    """Parse magnitude classification from structured JSON response."""
    if data is None:
        raise MagnitudeError(
            "No structured output received from Claude. "
            "Claude must use the StructuredOutput tool to respond."
        )

    magnitude_str = data.get("magnitude", "").upper()
    if magnitude_str not in ("SMALL", "LARGE"):
        raise MagnitudeError(
            f"Invalid magnitude '{magnitude_str}' in structured output. "
            f"Expected 'SMALL' or 'LARGE'. Got: {data}"
        )

    magnitude = Magnitude(magnitude_str)

    # For LARGE tasks, extract subtask count
    subtask_count = 5  # Default
    if magnitude == Magnitude.LARGE:
        count = data.get("subtask_count")
        if count is not None:
            # Clamp to 2-10 range
            subtask_count = max(2, min(10, int(count)))

    reason = data.get("reason", "")
    if reason:
        emitter.activity_update(f"Reason: {reason}")

    return magnitude, subtask_count
