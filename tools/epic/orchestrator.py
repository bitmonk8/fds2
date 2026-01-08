"""Main orchestration loop for epic."""

from __future__ import annotations

import logging
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .claude_client import ClaudeClient, ClaudeInvocationError, ErrorCategory
from .event_emitter import EventEmitter, NullEmitter
from .logging_setup import log_section, log_subsection, log_exception
from .state import (
    EpicState,
    Phase,
    Status,
    Magnitude,
    load_state,
    save_state,
)
from .phases import (
    run_requirements_capture,
    run_setup,
    run_requirements,
    run_research,
    run_magnitude,
    run_decompose,
    run_execute,
)

logger = logging.getLogger("epic")

PHASE_ORDER = [
    Phase.REQUIREMENTS_CAPTURE,
    Phase.SETUP,
    Phase.REQUIREMENTS,
    Phase.RESEARCH,
    Phase.MAGNITUDE,
    Phase.DECOMPOSE,
    Phase.EXECUTE,
]


class Orchestrator:
    """Main orchestration loop for epic tasks."""

    def __init__(
        self,
        project_root: Path,
        user_input_fn: Callable[[str], str],
        user_output_fn: Callable[[str], None],
        emitter: Optional[EventEmitter] = None,
    ):
        self.project_root = project_root
        self.user_input_fn = user_input_fn
        self.user_output_fn = user_output_fn
        self.emitter = emitter or NullEmitter()
        self.claude = ClaudeClient(project_root, self.emitter)
        self._environment_verified = False

    def _verify_environment(self) -> None:
        """Verify required dependencies are available before execution."""
        if self._environment_verified:
            return

        errors = []

        # Check git
        if not shutil.which("git"):
            errors.append("git: not found in PATH")
        else:
            try:
                result = subprocess.run(
                    ["git", "rev-parse", "--git-dir"],
                    cwd=self.project_root,
                    capture_output=True,
                    text=True,
                )
                if result.returncode != 0:
                    errors.append(f"git: not a git repository at {self.project_root}")
            except subprocess.SubprocessError as e:
                errors.append(f"git: failed to check repository: {e}")

        # Check Claude SDK is importable
        try:
            from claude_agent_sdk import query, ClaudeAgentOptions
        except ImportError as e:
            errors.append(f"Claude Agent SDK: not installed ({e})")

        if errors:
            raise EnvironmentError(
                "Pre-flight check failed:\n" + "\n".join(f"  - {e}" for e in errors)
            )

        self._environment_verified = True
        logger.debug("Pre-flight environment check passed")

    async def run(
        self,
        problem_description: str | None = None,
        requirements_doc_path: str | None = None,
    ) -> None:
        """Run a new task from scratch.

        If requirements_doc_path is provided, the requirements capture phase
        was already completed in the pre-TUI interactive session.
        """
        state = EpicState()
        state.problem.description = problem_description or ""

        # If requirements were already captured in pre-TUI session, skip phase 0
        if requirements_doc_path:
            state.problem.requirements_document_path = requirements_doc_path
            state.phase = Phase.SETUP  # Skip REQUIREMENTS_CAPTURE
            logger.info(f"Requirements pre-captured: {requirements_doc_path}")

        save_state(state, self.project_root)
        await self._run_from_state(state)

    async def resume(self) -> None:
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
        await self._run_from_state(state)

    async def run_subtask(self, task_id: str) -> None:
        """Run a subtask by its task ID."""
        state = load_state(self.project_root, task_id)
        if state is None:
            raise OrchestratorError(f"Subtask state not found: {task_id}")

        await self._run_from_state(state)

    async def _run_from_state(self, state: EpicState) -> None:
        """Execute phases starting from current state."""
        # Verify environment before starting (cached after first check)
        self._verify_environment()

        try:
            while state.status == Status.RUNNING:
                save_state(state, self.project_root)
                logger.debug(f"Entering phase: {state.phase.value}")

                phase_index = (
                    PHASE_ORDER.index(state.phase)
                    if state.phase in PHASE_ORDER
                    else 0
                )
                phase_start = datetime.now()
                # Capture current phase BEFORE running (phase may change during execution)
                current_phase = state.phase
                # Pass task_id only for subtasks (when parent_task_id exists)
                task_id = state.task_id if state.is_subtask() else None
                self.emitter.phase_started(current_phase.value, phase_index, task_id)
                self._emit_state_update(state)

                if state.phase == Phase.REQUIREMENTS_CAPTURE:
                    log_subsection("Phase 0: Requirements Capture")
                    await run_requirements_capture(
                        state,
                        self.project_root,
                        self.claude,
                        self.user_input_fn,
                        self.user_output_fn,
                    )

                elif state.phase == Phase.SETUP:
                    log_subsection("Phase 1: Setup")
                    await run_setup(state, self.project_root, self.claude)

                elif state.phase == Phase.REQUIREMENTS:
                    log_subsection("Phase 2: Requirements")
                    await run_requirements(
                        state,
                        self.project_root,
                        self.claude,
                        self.user_input_fn,
                        self.user_output_fn,
                    )

                elif state.phase == Phase.RESEARCH:
                    log_subsection("Phase 3: Research")
                    await run_research(state, self.project_root, self.claude)

                elif state.phase == Phase.MAGNITUDE:
                    log_subsection("Phase 4: Magnitude")
                    await run_magnitude(state, self.project_root, self.claude)

                elif state.phase == Phase.DECOMPOSE:
                    log_subsection("Phase 5: Decompose")
                    await run_decompose(
                        state,
                        self.project_root,
                        self.claude,
                        self._run_subtask_wrapper,
                        self.emitter,
                    )

                elif state.phase == Phase.EXECUTE:
                    log_subsection("Phase 6: Execute")
                    await run_execute(state, self.project_root, self.claude, self.emitter)

                duration_ms = int(
                    (datetime.now() - phase_start).total_seconds() * 1000
                )
                # Use current_phase (captured before execution) not state.phase (may have changed)
                self.emitter.phase_completed(current_phase.value, duration_ms, task_id)
                logger.debug(f"Completed phase: {current_phase.value}, status: {state.status.value}")
                save_state(state, self.project_root)

            # Task completed
            if state.status == Status.COMPLETED:
                logger.info("Task completed successfully")
                logger.debug(f"Final state: branch={state.branch}, commit={state.execution.commit_hash}")
                self._emit_state_update(state)
                if not state.is_subtask():
                    self.user_output_fn(f"\nTask completed. Branch: {state.branch}\n")

        except Exception as e:
            log_exception(e, f"Error in phase {state.phase.value}")
            state.status = Status.FAILED
            state.error.phase = state.phase.value

            # Categorize error and determine recoverability
            if isinstance(e, ClaudeInvocationError):
                category = getattr(e, 'category', ErrorCategory.LOGIC)
                hint = getattr(e, 'recovery_hint', '')
                # Environment errors are not recoverable without manual intervention
                state.error.recoverable = category not in (
                    ErrorCategory.ENVIRONMENT,
                    ErrorCategory.FATAL,
                )
                state.error.message = f"{e}\n\nRecovery hint: {hint}" if hint else str(e)
            elif isinstance(e, EnvironmentError):
                state.error.recoverable = False
                state.error.message = str(e)
            else:
                # Default: assume recoverable for unknown errors
                state.error.recoverable = True
                state.error.message = str(e)

            save_state(state, self.project_root)
            self._emit_state_update(state)
            raise

    def _emit_state_update(self, state: EpicState) -> None:
        """Emit current state to TUI."""
        magnitude = state.magnitude.value if state.magnitude else None
        self.emitter.state_updated(
            branch=state.branch,
            problem=state.problem.description,
            phase=state.phase.value,
            magnitude=magnitude,
            status=state.status.value,
        )

    async def _run_subtask_wrapper(self, task_id: str, project_root: Path) -> None:
        """Wrapper to run subtask with a fresh orchestrator."""
        sub_orchestrator = Orchestrator(
            project_root,
            self.user_input_fn,
            self.user_output_fn,
            emitter=self.emitter,
        )
        await sub_orchestrator.run_subtask(task_id)


class OrchestratorError(Exception):
    """Raised when orchestration fails."""
    pass
