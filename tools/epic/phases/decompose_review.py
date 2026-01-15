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

REVIEW CRITERIA:
For each subtask, determine if it can compile independently:
1. Assume all PRIOR subtasks have completed successfully
2. Assume NO LATER subtasks have executed
3. Would `please build` succeed after this subtask?

SPECIFIC CHECKS:
- Header changes: Does the subtask also update corresponding implementations?
- Type renames: Does the subtask update ALL usages, not just declarations?
- Namespace wrapping: Are declarations AND definitions wrapped together?
- New dependencies: Does the dependency target exist before it's referenced?

RESPONSE FORMAT:

If all subtasks can compile independently:
REVIEW_RESULT: APPROVED
CONFIDENCE: HIGH|MEDIUM|LOW
NOTES: <any observations>

If any subtask cannot compile independently:
REVIEW_RESULT: REJECTED
VIOLATIONS:
- Subtask {{n}}: {{description}} - VIOLATION: {{why it cannot compile independently}}
- Subtask {{m}}: {{description}} - VIOLATION: {{reason}}
RESTRUCTURE_SUGGESTION:
{{how to fix the decomposition - which subtasks to merge or reorder}}
"""

MAX_REVIEW_ITERATIONS = 2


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
