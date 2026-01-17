"""Main orchestration loop for epic."""

from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .claude_client import ClaudeClient, ClaudeInvocationError, ErrorCategory
from .event_emitter import EventEmitter
from .logging_emitter import LoggingEmitter
from .state import (
    EpicState,
    Phase,
    Status,
    Magnitude,
    TokenMetrics,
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
        self.emitter = emitter or LoggingEmitter()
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
        self.emitter.log_message("DEBUG", "Pre-flight environment check passed")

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
            self.emitter.activity_update(f"Requirements pre-captured: {requirements_doc_path}")
            # Emit completion for skipped phase so TUI shows it as completed
            self.emitter.phase_completed("REQUIREMENTS_CAPTURE", 0, None)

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

        # Hydrate TUI with existing state before resuming
        self._emit_hydration(state)

        self.emitter.activity_update(f"Resuming from phase: {state.phase.value}")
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
                self.emitter.log_message("DEBUG", f"Entering phase: {state.phase.value}")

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
                    await run_requirements_capture(
                        state,
                        self.project_root,
                        self.claude,
                        self.user_input_fn,
                        self.user_output_fn,
                        self.emitter,
                    )

                elif state.phase == Phase.SETUP:
                    await run_setup(state, self.project_root, self.claude, self.emitter)

                elif state.phase == Phase.REQUIREMENTS:
                    await run_requirements(
                        state,
                        self.project_root,
                        self.claude,
                        self.user_input_fn,
                        self.user_output_fn,
                        self.emitter,
                    )

                elif state.phase == Phase.RESEARCH:
                    await run_research(state, self.project_root, self.claude, self.emitter)

                elif state.phase == Phase.MAGNITUDE:
                    await run_magnitude(state, self.project_root, self.claude, self.emitter)

                elif state.phase == Phase.DECOMPOSE:
                    await run_decompose(
                        state,
                        self.project_root,
                        self.claude,
                        self._run_subtask_wrapper,
                        self.emitter,
                    )

                elif state.phase == Phase.EXECUTE:
                    await run_execute(state, self.project_root, self.claude, self.emitter)

                duration_ms = int(
                    (datetime.now() - phase_start).total_seconds() * 1000
                )
                # Use current_phase (captured before execution) not state.phase (may have changed)
                self.emitter.phase_completed(current_phase.value, duration_ms, task_id)
                self.emitter.log_message("DEBUG", f"Completed phase: {current_phase.value}, status: {state.status.value}")
                save_state(state, self.project_root)

            # Task completed
            if state.status == Status.COMPLETED:
                self.emitter.activity_update("Task completed successfully")
                self.emitter.log_message("DEBUG", f"Final state: branch={state.branch}, commit={state.execution.commit_hash}")
                self._emit_state_update(state)
                if not state.is_subtask():
                    # Emit completion with stats for root task
                    duration_ms = int(
                        (datetime.now() - datetime.fromisoformat(state.created_at)).total_seconds() * 1000
                    )
                    self.emitter.orchestrator_completed(
                        success=True,
                        error=None,
                        total_duration_ms=duration_ms,
                        total_cost_usd=self._estimate_cost(state.token_metrics),
                        input_tokens=state.token_metrics.input_tokens,
                        output_tokens=state.token_metrics.output_tokens,
                        cached_tokens=state.token_metrics.cached_tokens,
                        session_count=self.claude.session_count,
                        subtask_count=len(state.subtasks),
                        branch=state.branch,
                    )
                    self.user_output_fn(f"\nTask completed. Branch: {state.branch}\n")

        except Exception as e:
            import traceback
            tb = traceback.format_exception(type(e), e, e.__traceback__)
            self.emitter.exception_logged(
                type(e).__name__,
                str(e),
                f"Error in phase {state.phase.value}",
                "".join(tb),
            )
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

            # Emit failure completion with stats for root task
            if not state.is_subtask():
                duration_ms = int(
                    (datetime.now() - datetime.fromisoformat(state.created_at)).total_seconds() * 1000
                )
                self.emitter.orchestrator_completed(
                    success=False,
                    error=state.error.message,
                    total_duration_ms=duration_ms,
                    total_cost_usd=self._estimate_cost(state.token_metrics),
                    input_tokens=state.token_metrics.input_tokens,
                    output_tokens=state.token_metrics.output_tokens,
                    cached_tokens=state.token_metrics.cached_tokens,
                    session_count=self.claude.session_count,
                    subtask_count=len(state.subtasks),
                    branch=state.branch,
                )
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

    def _emit_hydration(self, state: EpicState) -> None:
        """Emit hydration event to TUI on resume.

        Builds phase/subtask state from EpicState and emits so TUI can
        display completed phases correctly.
        """
        # Build phase status dict - all phases before current are completed
        current_idx = (
            PHASE_ORDER.index(state.phase)
            if state.phase in PHASE_ORDER
            else len(PHASE_ORDER)
        )

        phases: dict[str, dict] = {}
        for i, phase in enumerate(PHASE_ORDER):
            if i < current_idx:
                phases[phase.value] = {"status": "completed", "duration_ms": None}
            elif i == current_idx:
                phases[phase.value] = {"status": "running", "duration_ms": None}
            else:
                phases[phase.value] = {"status": "pending", "duration_ms": None}

        # Build subtasks list: (task_id, parent_id, description, status)
        subtasks: list[tuple[str, str | None, str, str]] = []
        for subtask in state.subtasks:
            subtasks.append((
                subtask.task_id,
                None,  # Root subtasks have no parent
                subtask.description,
                subtask.status.value.lower(),
            ))

        self.emitter.state_hydrate(phases, subtasks)

    def _estimate_cost(self, metrics: TokenMetrics) -> float:
        """Estimate cost based on token usage (Claude Sonnet pricing approximation)."""
        # Rough pricing: $3/1M input, $15/1M output
        input_cost = (metrics.input_tokens / 1_000_000) * 3.0
        output_cost = (metrics.output_tokens / 1_000_000) * 15.0
        return input_cost + output_cost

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
