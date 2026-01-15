"""Decomposition review - validate subtask atomicity before execution."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..state import EpicState, SubtaskState

DECOMPOSE_REVIEW_PROMPT = """Review this task decomposition for atomicity violations.

PARENT TASK:
{problem_description}

PROPOSED SUBTASKS (in execution order):
{subtask_list}

ATOMICITY DEFINITION:
- A task is ATOMIC if: the project is left in a workable state AND all task requirements are met
- SMALL tasks: atomic + single commit
- LARGE tasks: atomic overall, composed of multiple commits (each commit leaves project workable)

REVIEW CRITERIA:
1. For SMALL subtasks: Can this be completed in a single commit that leaves the project buildable?
2. For LARGE subtasks: Can this be decomposed into multiple commits where each leaves the project buildable?

IMPORTANT: Do NOT reject a subtask just because it spans multiple files or requires multiple commits.
LARGE subtasks will be further decomposed. Only reject if there is NO way to decompose the subtask
into a sequence of buildable commits.

SPECIFIC CHECKS (apply to the FINAL executed changes, not intermediate decomposition):
- Header changes: Can header + implementation changes be grouped into buildable commits?
- Type renames: Can the rename be done atomically OR staged through compatibility aliases?
- Namespace wrapping: Can declarations AND definitions be wrapped in buildable increments?
- New dependencies: Can dependencies be introduced before they are referenced?

RESPONSE FORMAT:

If the decomposition is valid (subtasks can be executed or further decomposed atomically):
REVIEW_RESULT: APPROVED
CONFIDENCE: HIGH|MEDIUM|LOW
NOTES: <any observations>

If a subtask CANNOT be made atomic even with further decomposition:
REVIEW_RESULT: REJECTED
VIOLATIONS:
- Subtask {{n}}: {{description}} - VIOLATION: {{why this cannot be decomposed into buildable commits}}
RESTRUCTURE_SUGGESTION:
{{how to fix the decomposition}}
"""

MAX_REVIEW_ITERATIONS = 5


async def review_decomposition(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter | None" = None,
) -> Tuple[bool, str]:
    """
    Review decomposition for atomicity violations.

    Returns:
        Tuple of (approved: bool, feedback: str)
        - If approved: (True, "")
        - If rejected: (False, restructure_suggestion)
    """
    subtask_list = _format_subtask_list(state.subtasks)

    prompt = DECOMPOSE_REVIEW_PROMPT.format(
        problem_description=state.problem.description,
        subtask_list=subtask_list,
    )

    if emitter:
        emitter.activity_update("Reviewing decomposition for atomicity...")
    response = await claude.invoke(prompt, continue_session=False)

    return _parse_review_response(response.result, emitter)


def _format_subtask_list(subtasks: List[SubtaskState]) -> str:
    """Format subtasks for review prompt."""
    lines = []
    for i, sub in enumerate(subtasks, 1):
        verification = sub.verification_criteria or "(none)"
        lines.append(f"{i}. {sub.description}")
        lines.append(f"   VERIFY: {verification}")
    return "\n".join(lines)


def _parse_review_response(response: str, emitter: "EventEmitter | None" = None) -> Tuple[bool, str]:
    """Parse review response to extract approval status and feedback."""
    # Check for APPROVED
    if re.search(r"REVIEW_RESULT:\s*APPROVED", response, re.IGNORECASE):
        if emitter:
            emitter.activity_update("Decomposition approved")
        return (True, "")

    # Check for REJECTED
    if re.search(r"REVIEW_RESULT:\s*REJECTED", response, re.IGNORECASE):
        # Extract restructure suggestion
        match = re.search(
            r"RESTRUCTURE_SUGGESTION:\s*\n(.+?)(?:\n\n|\Z)",
            response,
            re.DOTALL | re.IGNORECASE
        )
        suggestion = match.group(1).strip() if match else response
        if emitter:
            emitter.log_message("WARNING", f"Decomposition rejected: {suggestion[:100]}...")
        return (False, suggestion)

    # Ambiguous response - default to approved with warning
    if emitter:
        emitter.log_message("WARNING", "Could not parse review response, defaulting to approved")
    return (True, "")


class DecomposeReviewError(Exception):
    """Raised when decomposition review fails repeatedly."""
    pass
