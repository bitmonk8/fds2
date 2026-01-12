"""Phase 4: Decomposition - break LARGE tasks into subtasks."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING, Tuple, List, Callable, Coroutine, Any

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..logging_setup import log_exception
from ..prompts import DECOMPOSE_TASK, REPLAN_SUBTASKS, format_requirements
from ..state import EpicState, SubtaskState, Status, create_subtask_state, save_state

logger = logging.getLogger("epic")

MAX_REPLAN_ATTEMPTS = 2  # How many times to try re-planning after failures


async def run_decompose(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    run_subtask_fn,
    emitter: "EventEmitter",
) -> None:
    """
    Phase 4: LARGE Problem Decomposition

    Break down into 2-10 subtasks and recursively execute each.
    Includes re-planning capability if subtasks fail.
    """
    logger.info("Phase 4: Decomposing task")

    replan_attempts = 0

    # If subtasks already exist (resuming), skip decomposition
    if not state.subtasks:
        await _create_initial_subtasks(state, project_root, claude)
    else:
        logger.info(f"  → Resuming with {len(state.subtasks)} existing subtasks")

    # Execute subtasks sequentially (skip already completed ones)
    while True:
        all_done = True
        failed_subtask = None

        for i, subtask_entry in enumerate(state.subtasks):
            if subtask_entry.status == Status.COMPLETED:
                logger.info(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description[:50]}...\" → SKIPPED (completed)")
                continue

            all_done = False

            if subtask_entry.status == Status.FAILED:
                # Don't auto-retry failed subtasks - trigger re-planning
                failed_subtask = subtask_entry
                break

            logger.info(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → RUNNING")
            logger.debug(f"Subtask ID: {subtask_entry.task_id}")
            subtask_entry.status = Status.RUNNING
            save_state(state, project_root)
            emitter.subtask_started(
                subtask_entry.task_id,
                state.task_id,  # Current task is parent of its subtasks
                subtask_entry.description,
                i,
                len(state.subtasks),
            )

            try:
                await run_subtask_fn(subtask_entry.task_id, project_root)
                subtask_entry.status = Status.COMPLETED
                subtask_entry.failure_reason = ""
                logger.info(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → COMPLETED")
                emitter.subtask_completed(subtask_entry.task_id, "COMPLETED")
            except Exception as e:
                log_exception(e, f"Subtask failed: {subtask_entry.description}")
                subtask_entry.status = Status.FAILED
                subtask_entry.failure_reason = str(e)
                logger.error(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → FAILED: {e}")
                emitter.subtask_completed(subtask_entry.task_id, "FAILED")
                save_state(state, project_root)
                failed_subtask = subtask_entry
                break

            save_state(state, project_root)

        if all_done:
            break

        if failed_subtask:
            replan_attempts += 1
            if replan_attempts > MAX_REPLAN_ATTEMPTS:
                raise DecomposeError(
                    f"Subtask failed after {MAX_REPLAN_ATTEMPTS} re-planning attempts: "
                    f"{failed_subtask.description}\nReason: {failed_subtask.failure_reason}"
                )

            logger.info(f"  → Re-planning attempt {replan_attempts}/{MAX_REPLAN_ATTEMPTS}...")
            emitter.replan_started(
                state.task_id,
                failed_subtask.description,
                replan_attempts,
                MAX_REPLAN_ATTEMPTS,
            )
            await _replan_subtasks(state, project_root, claude, failed_subtask)

    state.status = Status.COMPLETED


async def _create_initial_subtasks(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
) -> None:
    """Create initial subtask decomposition."""
    # Get subtask count hint (stored in max_verification_attempts during magnitude phase)
    subtask_count = state.execution.max_verification_attempts
    if subtask_count < 2 or subtask_count > 10:
        subtask_count = 5
    # Reset the field to its proper default
    state.execution.max_verification_attempts = 3

    prompt = DECOMPOSE_TASK.format(
        problem_description=state.problem.description,
        requirements=format_requirements(state.problem.requirements),
        solution_approach=state.research.solution_approach,
        subtask_count=subtask_count,
    )

    logger.info(f"  → Breaking into {subtask_count} subtasks...")
    response = await claude.invoke(prompt, continue_session=True)

    subtask_data = parse_subtasks(response.result)
    if not subtask_data:
        raise DecomposeError("Failed to parse subtasks from Claude response")

    logger.info(f"  → Created {len(subtask_data)} subtasks")

    # Create subtask states (embedded in parent)
    descriptions = [d for d, _ in subtask_data]
    for i, (description, verification) in enumerate(subtask_data):
        siblings = [d for j, d in enumerate(descriptions) if j != i]
        subtask_state = create_subtask_state(state, description, siblings, verification)

        subtask_entry = SubtaskState(
            task_id=subtask_state.task_id,
            description=description,
            status=Status.PENDING,
            embedded_state=subtask_state,
            verification_criteria=verification,
        )
        state.subtasks.append(subtask_entry)

    # Save parent state (includes all embedded subtasks)
    save_state(state, project_root)


async def _replan_subtasks(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    failed_subtask: SubtaskState,
) -> None:
    """Re-plan subtasks after a failure."""
    completed = [s.description for s in state.subtasks if s.status == Status.COMPLETED]
    remaining = [s.description for s in state.subtasks
                 if s.status not in (Status.COMPLETED, Status.FAILED)]

    prompt = REPLAN_SUBTASKS.format(
        problem_description=state.problem.description,
        solution_approach=state.research.solution_approach,
        failed_subtask_description=failed_subtask.description,
        failure_reason=failed_subtask.failure_reason,
        completed_subtasks="\n".join(f"- {d}" for d in completed) if completed else "(none)",
        remaining_subtasks="\n".join(f"- {d}" for d in remaining) if remaining else "(none)",
    )

    response = await claude.invoke(prompt, continue_session=True)

    new_subtask_data = parse_subtasks(response.result, section_marker="REVISED_SUBTASKS:")
    if not new_subtask_data:
        raise DecomposeError("Failed to parse revised subtasks from Claude response")

    logger.info(f"  → Re-planned: {len(new_subtask_data)} new subtasks")

    # Remove failed and pending subtasks, keep completed ones
    state.subtasks = [s for s in state.subtasks if s.status == Status.COMPLETED]

    # Add new subtasks (embedded in parent)
    descriptions = [d for d, _ in new_subtask_data]
    for i, (description, verification) in enumerate(new_subtask_data):
        siblings = [d for j, d in enumerate(descriptions) if j != i]
        subtask_state = create_subtask_state(state, description, siblings, verification)

        subtask_entry = SubtaskState(
            task_id=subtask_state.task_id,
            description=description,
            status=Status.PENDING,
            embedded_state=subtask_state,
            verification_criteria=verification,
        )
        state.subtasks.append(subtask_entry)

    # Save parent state (includes all embedded subtasks)
    save_state(state, project_root)


def _truncate_title(description: str, max_length: int = 50) -> str:
    """Truncate verbose subtask titles for narrow UI display."""
    if len(description) <= max_length:
        return description
    # Truncate at word boundary
    truncated = description[:max_length].rsplit(" ", 1)[0]
    return truncated + "..." if truncated else description[:max_length] + "..."


def parse_subtasks(
    response: str,
    section_marker: str = "SUBTASKS:",
) -> List[Tuple[str, str]]:
    """
    Parse subtask list from SUBTASKS: format.

    Returns list of (description, verification_criteria) tuples.
    Format: "1. description | VERIFY: criteria" or just "1. description"
    """
    subtasks = []
    in_subtasks = False

    for line in response.split("\n"):
        line = line.strip()
        if line.upper().startswith(section_marker.upper()):
            in_subtasks = True
            continue
        if in_subtasks:
            # Match numbered items: "1. description" or "- description"
            match = re.match(r"^\d+\.\s*(.+)$", line)
            if not match and line.startswith("-"):
                content = line[1:].strip()
            elif match:
                content = match.group(1).strip()
            else:
                continue

            # Parse verification criteria if present
            if " | VERIFY:" in content.upper():
                # Case-insensitive split
                idx = content.upper().find(" | VERIFY:")
                description = content[:idx].strip()
                verification = content[idx + len(" | VERIFY:"):].strip()
            elif "|VERIFY:" in content.upper():
                idx = content.upper().find("|VERIFY:")
                description = content[:idx].strip()
                verification = content[idx + len("|VERIFY:"):].strip()
            else:
                description = content
                verification = ""

            subtasks.append((_truncate_title(description), verification))

    return subtasks


class DecomposeError(Exception):
    """Raised when decomposition fails."""
    pass
