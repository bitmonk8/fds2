"""Example usage of the Replanner module.

This demonstrates how the replanner would be integrated into the orchestrator
in the new task-based execution model.
"""

from pathlib import Path
from tools.epic.replanner import Replanner
from tools.epic.state import EpicState, Task
from tools.epic.claude_client import ClaudeClient
from tools.epic.event_emitter import EventEmitter
from tools.epic.documents import has_new_findings


async def example_task_execution_loop(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: EventEmitter,
) -> None:
    """Example of how replanner integrates into task execution loop.

    This is a simplified version showing the pattern. The actual orchestrator
    will have more complexity around task selection, verification, etc.
    """
    replanner = Replanner(state, project_root, claude, emitter)

    while True:
        # Get next pending task (depth-first traversal)
        task = get_next_pending_task(state)
        if not task:
            break  # All tasks complete

        # Execute the task
        emitter.activity_update(f"Executing task: {task.description}")
        await execute_task(task, state, project_root, claude, emitter)

        # Check if task produced new findings
        if has_new_findings(project_root, task):
            task.findings_produced = True

            # Trigger replanning
            try:
                await replanner.replan(task)
            except Exception as e:
                emitter.log_message("ERROR", f"Replanning failed: {e}")
                raise

        # Mark task as completed
        task.status = TaskStatus.COMPLETED
        save_state(state, project_root)


def get_next_pending_task(state: EpicState) -> Task | None:
    """Get next pending task in depth-first order."""
    # Simplified version - actual implementation in state.py
    return state.get_next_pending_task()


async def execute_task(
    task: Task,
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: EventEmitter,
) -> None:
    """Execute a task based on its type."""
    # This would dispatch to task-specific implementations
    # (explore.py, research.py, design.py, implementation.py)
    pass
