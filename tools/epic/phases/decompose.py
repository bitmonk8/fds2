"""Phase 4: Decomposition - break LARGE tasks into subtasks."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ..claude_client import ClaudeClient
from ..prompts import DECOMPOSE_TASK, format_requirements
from ..state import EpicState, SubtaskState, Status, create_subtask_state, save_state

logger = logging.getLogger("epic")


def run_decompose(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    run_subtask_fn,
) -> None:
    """
    Phase 4: LARGE Problem Decomposition

    Break down into 2-10 subtasks and recursively execute each.
    """
    logger.info("Phase 4: Decomposing task")

    # If subtasks already exist (resuming), skip decomposition
    if not state.subtasks:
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
        response = claude.invoke(prompt, continue_session=True)

        subtask_descriptions = parse_subtasks(response.result)
        if not subtask_descriptions:
            raise DecomposeError("Failed to parse subtasks from Claude response")

        logger.info(f"  → Created {len(subtask_descriptions)} subtasks")

        # Create subtask states
        for i, description in enumerate(subtask_descriptions):
            siblings = [d for j, d in enumerate(subtask_descriptions) if j != i]
            subtask_state = create_subtask_state(state, description, siblings)

            subtask_entry = SubtaskState(
                task_id=subtask_state.task_id,
                description=description,
                status=Status.PENDING,
                state_file=f"epic_state_{subtask_state.task_id}.json",
            )
            state.subtasks.append(subtask_entry)

            # Save subtask state
            save_state(subtask_state, project_root)
    else:
        logger.info(f"  → Resuming with {len(state.subtasks)} existing subtasks")

    # Execute subtasks sequentially (skip already completed ones)
    for i, subtask_entry in enumerate(state.subtasks):
        if subtask_entry.status == Status.COMPLETED:
            logger.info(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description[:50]}...\" → SKIPPED (completed)")
            continue
        if subtask_entry.status == Status.FAILED:
            # Reset failed subtask to retry
            subtask_entry.status = Status.PENDING
        logger.info(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → RUNNING")
        subtask_entry.status = Status.RUNNING
        save_state(state, project_root)

        try:
            run_subtask_fn(subtask_entry.task_id, project_root)
            subtask_entry.status = Status.COMPLETED
            logger.info(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → COMPLETED")
        except Exception as e:
            subtask_entry.status = Status.FAILED
            logger.error(f"  [{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → FAILED: {e}")
            save_state(state, project_root)
            raise DecomposeError(f"Subtask failed: {subtask_entry.description}") from e

        save_state(state, project_root)

    state.status = Status.COMPLETED


def parse_subtasks(response: str) -> list[str]:
    """Parse subtask list from SUBTASKS: format."""
    subtasks = []
    in_subtasks = False

    for line in response.split("\n"):
        line = line.strip()
        if line.upper().startswith("SUBTASKS:"):
            in_subtasks = True
            continue
        if in_subtasks:
            # Match numbered items: "1. description" or "- description"
            match = re.match(r"^\d+\.\s*(.+)$", line)
            if match:
                subtasks.append(match.group(1).strip())
            elif line.startswith("-"):
                subtasks.append(line[1:].strip())

    return subtasks


class DecomposeError(Exception):
    """Raised when decomposition fails."""
    pass
