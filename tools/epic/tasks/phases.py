"""Phase tracking utilities for task execution.

Provides utilities for creating phase tracking during task execution.
Phase definitions are co-located with each task class (see PHASES class attribute).
"""

from __future__ import annotations

from ..state import CurrentExecution, PhaseInfo


def create_execution_for_task(task_id: str, phases: list[str]) -> CurrentExecution:
    """Create a CurrentExecution instance for a task.

    Args:
        task_id: The task ID
        phases: List of phase names in execution order (from task class PHASES attribute)

    Returns:
        CurrentExecution with phases initialized to pending
    """
    phase_infos = [PhaseInfo(name=name) for name in phases]
    return CurrentExecution(task_id=task_id, phases=phase_infos, current_phase_index=0)
