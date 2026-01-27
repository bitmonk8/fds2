"""Phase definitions for task types.

Defines the internal execution phases for each task type.
These phases are displayed in the TUI plan view for the current task.
"""

from __future__ import annotations

from ..state import CurrentExecution, PhaseInfo, TaskType


def get_phases_for_task_type(task_type: TaskType) -> list[str]:
    """Get the phase names for a given task type.

    Args:
        task_type: The type of task

    Returns:
        List of phase names in execution order
    """
    if task_type == TaskType.EXPLORE:
        return ["Exploring", "Verifying"]
    elif task_type == TaskType.RESEARCH:
        return ["Researching", "Verifying"]
    elif task_type == TaskType.DESIGN:
        return ["Designing", "Verifying"]
    elif task_type == TaskType.IMPLEMENTATION:
        return [
            "Analyzing",
            "Implementing",
            "Quick Build",
            "Review",
            "Build",
            "Lint",
            "Test",
            "Committing",
        ]
    elif task_type == TaskType.PLAN:
        return ["Planning", "Verifying"]
    elif task_type == TaskType.VERIFY:
        return ["Verifying"]
    else:
        # GROUP tasks don't execute, other unknown types get a single phase
        return ["Executing"]


def create_execution_for_task(task_id: str, task_type: TaskType) -> CurrentExecution:
    """Create a CurrentExecution instance for a task.

    Args:
        task_id: The task ID
        task_type: The type of task

    Returns:
        CurrentExecution with phases initialized to pending
    """
    phase_names = get_phases_for_task_type(task_type)
    phases = [PhaseInfo(name=name) for name in phase_names]
    return CurrentExecution(task_id=task_id, phases=phases, current_phase_index=0)
