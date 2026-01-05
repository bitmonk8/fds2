"""Main orchestration loop for epic."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from .claude_client import ClaudeClient
from .state import (
    EpicState,
    Phase,
    Status,
    Magnitude,
    load_state,
    save_state,
)
from .phases import (
    run_setup,
    run_requirements,
    run_research,
    run_magnitude,
    run_decompose,
    run_execute,
)

logger = logging.getLogger("epic")


class Orchestrator:
    """Main orchestration loop for epic tasks."""

    def __init__(
        self,
        project_root: Path,
        user_input_fn: Callable[[str], str],
        user_output_fn: Callable[[str], None],
    ):
        self.project_root = project_root
        self.user_input_fn = user_input_fn
        self.user_output_fn = user_output_fn
        self.claude = ClaudeClient(project_root)

    def run(self, problem_description: str) -> None:
        """Run a new task from scratch."""
        state = EpicState()
        state.problem.description = problem_description
        save_state(state, self.project_root)

        self._run_from_state(state)

    def resume(self) -> None:
        """Resume an existing task from state file."""
        state = load_state(self.project_root)
        if state is None:
            raise OrchestratorError("No state file found. Start a new task instead.")

        # Reset status if resuming from recoverable failure
        if state.status == Status.FAILED and state.error.recoverable:
            state.status = Status.RUNNING
            state.error.message = None
            state.error.phase = None
            state.error.recoverable = None

        logger.info(f"Resuming from phase: {state.phase.value}")
        self._run_from_state(state)

    def run_subtask(self, task_id: str) -> None:
        """Run a subtask by its task ID."""
        state = load_state(self.project_root, task_id)
        if state is None:
            raise OrchestratorError(f"Subtask state not found: {task_id}")

        self._run_from_state(state)

    def _run_from_state(self, state: EpicState) -> None:
        """Execute phases starting from current state."""
        try:
            while state.status == Status.RUNNING:
                save_state(state, self.project_root)

                if state.phase == Phase.SETUP:
                    run_setup(state, self.project_root)

                elif state.phase == Phase.REQUIREMENTS:
                    run_requirements(
                        state,
                        self.project_root,
                        self.claude,
                        self.user_input_fn,
                        self.user_output_fn,
                    )

                elif state.phase == Phase.RESEARCH:
                    run_research(state, self.project_root, self.claude)

                elif state.phase == Phase.MAGNITUDE:
                    run_magnitude(state, self.project_root, self.claude)

                elif state.phase == Phase.DECOMPOSE:
                    run_decompose(
                        state,
                        self.project_root,
                        self.claude,
                        self._run_subtask_wrapper,
                    )

                elif state.phase == Phase.EXECUTE:
                    run_execute(state, self.project_root, self.claude)

                save_state(state, self.project_root)

            # Task completed
            if state.status == Status.COMPLETED:
                logger.info("Task completed successfully")
                if not state.is_subtask():
                    self.user_output_fn(f"\nTask completed. Branch: {state.branch}\n")

        except Exception as e:
            state.status = Status.FAILED
            state.error.message = str(e)
            state.error.phase = state.phase.value
            state.error.recoverable = True
            save_state(state, self.project_root)
            raise

    def _run_subtask_wrapper(self, task_id: str, project_root: Path) -> None:
        """Wrapper to run subtask with a fresh orchestrator."""
        sub_orchestrator = Orchestrator(
            project_root,
            self.user_input_fn,
            self.user_output_fn,
        )
        sub_orchestrator.run_subtask(task_id)


class OrchestratorError(Exception):
    """Raised when orchestration fails."""
    pass
