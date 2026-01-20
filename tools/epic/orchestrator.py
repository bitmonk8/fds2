"""Main orchestration loop for epic - task-based model."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .agent import AgentFactory, AgentEvents
from .event_emitter import EventEmitter
from .logging_emitter import LoggingEmitter
from .state import (
    EpicState,
    Task,
    TaskType,
    TaskStatus,
    load_state,
    save_state,
    cleanup_state_file,
    CURRENT_SCHEMA_VERSION,
)
from .documents import (
    has_new_findings,
    cleanup_all_documents,
    create_task_document_path,
    ensure_epic_gitignore,
)
from .replanner import Replanner
from .tasks import ExploreTask, ResearchTask, DesignTask, ImplementationTask
from .phases.setup import (
    has_uncommitted_changes,
    suggest_branch_name,
    create_branch,
    SetupError,
)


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
        self.agent_events = AgentEvents(self.emitter)
        self.agent_factory: AgentFactory | None = None  # Created when state exists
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
        initial_input_tokens: int = 0,
        initial_output_tokens: int = 0,
        initial_cached_tokens: int = 0,
        initial_session_count: int = 0,
    ) -> None:
        """Run a new epic from scratch.

        Requirements have already been captured in pre-TUI interactive session.
        Initial token metrics from that session are passed here for persistence.
        """
        # Verify environment before starting
        self._verify_environment()

        if not requirements_doc_path:
            raise OrchestratorError("requirements_doc_path is required for new epic")

        # Setup: check clean working directory, create branch
        self.emitter.activity_update("Checking for uncommitted changes...")
        if has_uncommitted_changes(self.project_root, self.emitter):
            raise SetupError("Working directory has uncommitted changes. Commit or stash them first.")

        # Create temporary factory for branch name suggestion (metrics not persisted)
        from .agent import AgentMetrics
        temp_factory = AgentFactory(
            project_root=self.project_root,
            metrics=AgentMetrics(),
            events=self.agent_events,
        )

        self.emitter.activity_update("Creating branch...")
        branch_name = await suggest_branch_name(problem_description or "epic", temp_factory, self.emitter)
        create_branch(branch_name, self.project_root, self.emitter)

        # Ensure .epic/.gitignore exists
        ensure_epic_gitignore(self.project_root)

        # Create initial state with task tree (includes AgentMetrics)
        state = await self._create_initial_state(
            problem_description or "Epic task",
            requirements_doc_path,
            branch_name,
            initial_input_tokens,
            initial_output_tokens,
            initial_cached_tokens,
            initial_session_count,
        )

        # Create factory backed by state's metrics (persisted across resume)
        # Callback saves state after each agent query for real-time metric persistence
        self.agent_factory = AgentFactory(
            project_root=self.project_root,
            metrics=state.agent_metrics,
            events=self.agent_events,
            on_metrics_updated=lambda: save_state(state, self.project_root),
        )

        # Hydrate TUI with initial task tree
        self._emit_hydration(state)

        save_state(state, self.project_root)
        await self._run_from_state(state)

    async def resume(self) -> None:
        """Resume an existing epic from state file."""
        state = load_state(self.project_root)
        if state is None:
            raise OrchestratorError("No state file found. Start a new epic instead.")

        # Create factory backed by state's metrics (restored from persistence)
        # Callback saves state after each agent query for real-time metric persistence
        self.agent_factory = AgentFactory(
            project_root=self.project_root,
            metrics=state.agent_metrics,
            events=self.agent_events,
            on_metrics_updated=lambda: save_state(state, self.project_root),
        )

        # Hydrate TUI with existing state before resuming
        self._emit_hydration(state)

        self.emitter.activity_update(f"Resuming epic: {len(state.tasks)} tasks")
        await self._run_from_state(state)

    async def _create_initial_state(
        self,
        problem_description: str,
        requirements_path: str,
        branch: str,
        initial_input_tokens: int = 0,
        initial_output_tokens: int = 0,
        initial_cached_tokens: int = 0,
        initial_session_count: int = 0,
    ) -> EpicState:
        """Create initial state with skeleton task tree.

        Initial metrics from requirements capture (pre-TUI) are applied to state.

        Every epic starts with:
        1. Explore tasks (gather codebase context)
        2. Research tasks (gather external information)
        3. Root Design task (synthesize into approach)

        Implementation tasks are NEVER in the initial plan.
        """
        self.emitter.activity_update("Creating initial task tree...")

        # Create root task (container)
        root_task_id = str(uuid.uuid4())
        root_task = Task(
            id=root_task_id,
            type=TaskType.DESIGN,  # Root is conceptually a design task
            description=problem_description,
            status=TaskStatus.PENDING,
            parent_id=None,
            children=[],
            document_path="root",
            verification_criteria=[],
            findings_produced=False,
            replan_count=0,
        )

        # Create initial explore task
        explore_task_id = str(uuid.uuid4())
        explore_task = Task(
            id=explore_task_id,
            type=TaskType.EXPLORE,
            description="Explore codebase structure and identify relevant files",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            document_path="root/subtask-1",
            verification_criteria=["Relevant files identified", "Existing patterns documented"],
            findings_produced=False,
            replan_count=0,
        )

        # Create initial research task (gather external information)
        research_task_id = str(uuid.uuid4())
        research_task = Task(
            id=research_task_id,
            type=TaskType.RESEARCH,
            description="Research external documentation and best practices",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            document_path="root/subtask-2",
            verification_criteria=["Relevant documentation gathered", "Best practices identified"],
            findings_produced=False,
            replan_count=0,
        )

        # Create initial design task (runs after explore and research complete)
        design_task_id = str(uuid.uuid4())
        design_task = Task(
            id=design_task_id,
            type=TaskType.DESIGN,
            description="Synthesize findings into implementation approach",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            document_path="root/subtask-3",
            verification_criteria=["Approach is sound", "Implementation tasks are clear"],
            findings_produced=False,
            replan_count=0,
        )

        # Link tasks
        root_task.children = [explore_task_id, research_task_id, design_task_id]

        # Create state
        state = EpicState(
            schema_version=CURRENT_SCHEMA_VERSION,
            task_id=str(uuid.uuid4()),
            requirements_path=requirements_path,
            tasks={
                root_task_id: root_task,
                explore_task_id: explore_task,
                research_task_id: research_task,
                design_task_id: design_task,
            },
            root_task_id=root_task_id,
            current_task_id=None,
            replan_count=0,
            branch=branch,
        )

        # Apply initial metrics from requirements capture (uses Sonnet)
        state.agent_metrics.sonnet.sessions = initial_session_count
        state.agent_metrics.sonnet.input_tokens = initial_input_tokens
        state.agent_metrics.sonnet.output_tokens = initial_output_tokens
        state.agent_metrics.sonnet.cached_tokens = initial_cached_tokens

        return state

    async def _run_from_state(self, state: EpicState) -> None:
        """Execute tasks starting from current state."""
        # Verify environment before starting (cached after first check)
        self._verify_environment()

        try:
            # Task execution loop
            while True:
                # Get next pending task (depth-first)
                task = state.get_next_pending_task()
                if task is None:
                    # No more pending tasks - epic completed
                    break

                # Update current task
                state.current_task_id = task.id
                save_state(state, self.project_root)

                # Execute task
                task_start = datetime.now()
                self.emitter.task_started(
                    task_id=task.id,
                    parent_task_id=task.parent_id,
                    task_type=task.type.value,
                    description=task.description,
                    index=0,  # Index within siblings (could compute from parent.children)
                    total=1,  # Total siblings (could compute from parent.children)
                )
                self.emitter.activity_update(f"Executing: {task.description}")
                self.emitter.log_message("DEBUG", f"Starting task {task.id}: {task.description}")

                task.status = TaskStatus.RUNNING
                save_state(state, self.project_root)

                try:
                    # Create appropriate task instance
                    task_instance = self._create_task_instance(state, task)

                    # Execute task (metrics tracked automatically via shared AgentMetrics)
                    result = await task_instance.execute()

                    # Update task status
                    task.status = result.status
                    task.findings_produced = result.findings_produced

                    if not result.success:
                        self.emitter.log_message("ERROR", f"Task failed: {result.error_message}")
                        task.update_timestamp()
                        save_state(state, self.project_root)

                        # Commit state even on failure (preserve findings)
                        await self._commit_task_state(state, task, success=False)

                        # Trigger replanner on failure
                        if result.status == TaskStatus.FAILED:
                            await self._replan_on_failure(state, task, result.error_message)

                        continue

                    # Task succeeded
                    task.update_timestamp()
                    save_state(state, self.project_root)

                    # Commit task state (findings preserved)
                    await self._commit_task_state(state, task, success=True)

                    # Check for new findings and trigger replanner if needed
                    if has_new_findings(self.project_root, task):
                        task.findings_produced = True
                        save_state(state, self.project_root)

                        self.emitter.activity_update("New findings detected, replanning...")
                        await self._replan(state, task)

                    # Emit completion
                    duration_ms = int((datetime.now() - task_start).total_seconds() * 1000)
                    self.emitter.task_completed(task.id, task.status.value, duration_ms)
                    self.emitter.log_message("DEBUG", f"Task completed: {task.id}")

                except Exception as e:
                    # Task execution exception
                    import traceback
                    tb = traceback.format_exception(type(e), e, e.__traceback__)
                    self.emitter.exception_logged(
                        type(e).__name__,
                        str(e),
                        f"Error executing task {task.id}",
                        "".join(tb),
                    )

                    task.status = TaskStatus.FAILED
                    task.update_timestamp()
                    save_state(state, self.project_root)

                    # Commit state even on failure
                    await self._commit_task_state(state, task, success=False)

                    # Trigger replanner on failure
                    await self._replan_on_failure(state, task, str(e))

                    # BUG-001: Continue loop to retry task or process other tasks
                    continue

            # All tasks completed
            state.current_task_id = None
            save_state(state, self.project_root)

            # Final cleanup commit
            await self._final_cleanup(state)

            # Emit completion (metrics from state, persisted across resume)
            duration_ms = int(
                (datetime.now() - datetime.fromisoformat(state.created_at)).total_seconds() * 1000
            )
            self.emitter.orchestrator_completed(
                success=True,
                error=None,
                total_duration_ms=duration_ms,
                total_cost_usd=state.agent_metrics.total_cost_usd,
                input_tokens=state.agent_metrics.total_input_tokens,
                output_tokens=state.agent_metrics.total_output_tokens,
                cached_tokens=state.agent_metrics.total_cached_tokens,
                session_count=state.agent_metrics.total_sessions,
                subtask_count=len(state.tasks) - 1,  # Exclude root
                branch=state.branch,
            )
            self.user_output_fn(f"\nEpic completed. Branch: {state.branch}\n")

        except Exception as e:
            # Epic-level failure
            import traceback
            tb = traceback.format_exception(type(e), e, e.__traceback__)
            self.emitter.exception_logged(
                type(e).__name__,
                str(e),
                "Epic execution failed",
                "".join(tb),
            )

            save_state(state, self.project_root)

            # Emit failure completion (metrics from state, persisted across resume)
            duration_ms = int(
                (datetime.now() - datetime.fromisoformat(state.created_at)).total_seconds() * 1000
            )
            self.emitter.orchestrator_completed(
                success=False,
                error=str(e),
                total_duration_ms=duration_ms,
                total_cost_usd=state.agent_metrics.total_cost_usd,
                input_tokens=state.agent_metrics.total_input_tokens,
                output_tokens=state.agent_metrics.total_output_tokens,
                cached_tokens=state.agent_metrics.total_cached_tokens,
                session_count=state.agent_metrics.total_sessions,
                subtask_count=len(state.tasks) - 1,
                branch=state.branch,
            )
            raise

    def _create_task_instance(self, state: EpicState, task: Task):
        """Create appropriate task instance based on task type."""
        if task.type == TaskType.EXPLORE:
            return ExploreTask(state, task, self.project_root, self.agent_factory, self.emitter)
        elif task.type == TaskType.RESEARCH:
            return ResearchTask(state, task, self.project_root, self.agent_factory, self.emitter)
        elif task.type == TaskType.DESIGN:
            return DesignTask(state, task, self.project_root, self.agent_factory, self.emitter)
        elif task.type == TaskType.IMPLEMENTATION:
            return ImplementationTask(state, task, self.project_root, self.agent_factory, self.emitter)
        else:
            raise OrchestratorError(f"Unknown task type: {task.type}")

    async def _replan(self, state: EpicState, completed_task: Task) -> None:
        """Trigger replanner after task produces findings."""
        try:
            replanner = Replanner(state, self.project_root, self.agent_factory, self.emitter)
            await replanner.replan(completed_task)
            save_state(state, self.project_root)

            # Commit replanned state
            await self._commit_replan_state(state, completed_task)

        except Exception as e:
            self.emitter.log_message("ERROR", f"Replanning failed: {e}")
            # Don't fail the entire epic on replan failure
            # Mark task as needing manual intervention
            completed_task.status = TaskStatus.NEEDS_REPLAN
            save_state(state, self.project_root)
            raise

    async def _replan_on_failure(self, state: EpicState, failed_task: Task, error_message: str) -> None:
        """Trigger replanner after task failure.

        BUG-001 fix: If replanner returns no modifications, retry the task
        up to MAX_TASK_RETRY times before stopping the epic.
        """
        MAX_TASK_RETRY = 3

        self.emitter.activity_update("Task failed, replanning...")
        try:
            replanner = Replanner(state, self.project_root, self.agent_factory, self.emitter)
            # Replanner will assess failure and determine appropriate changes
            modified = await replanner.replan(failed_task)
            save_state(state, self.project_root)

            if modified:
                # Replanner made changes, commit them
                await self._commit_replan_state(state, failed_task)
            else:
                # BUG-001: No modifications made (no NEW_*.md found)
                # Retry the task if under limit, otherwise stop
                failed_task.retry_count += 1
                if failed_task.retry_count < MAX_TASK_RETRY:
                    self.emitter.log_message(
                        "WARNING",
                        f"Task {failed_task.id} failed without findings, "
                        f"retry {failed_task.retry_count}/{MAX_TASK_RETRY}"
                    )
                    # Mark task as PENDING to retry on next loop iteration
                    failed_task.status = TaskStatus.PENDING
                    failed_task.update_timestamp()
                    save_state(state, self.project_root)
                else:
                    self.emitter.log_message(
                        "ERROR",
                        f"Task {failed_task.id} failed {MAX_TASK_RETRY} times without recovery"
                    )
                    raise OrchestratorError(
                        f"Task {failed_task.id} failed {MAX_TASK_RETRY} times: {error_message}"
                    )

        except OrchestratorError:
            raise
        except Exception as e:
            self.emitter.log_message("ERROR", f"Replanning after failure failed: {e}")
            # Epic cannot proceed if replanning fails after task failure
            raise OrchestratorError(f"Replanning failed after task failure: {e}")

    async def _commit_task_state(self, state: EpicState, task: Task, success: bool) -> None:
        """Commit task state and findings (even on failure)."""
        try:
            # Stage .epic directory (state + documents)
            result = subprocess.run(
                ["git", "add", ".epic/"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            self.emitter.subprocess_completed(
                ["git", "add", ".epic/"],
                result.returncode,
                result.stdout,
                result.stderr,
            )

            if result.returncode != 0:
                self.emitter.log_message("WARNING", f"git add failed: {result.stderr}")
                return

            # Check if there are changes to commit
            result = subprocess.run(
                ["git", "diff", "--cached", "--quiet"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            if result.returncode == 0:
                # No changes
                self.emitter.log_message("DEBUG", "No state changes to commit")
                return

            # Commit
            status_str = "completed" if success else "failed"
            commit_message = f"epic: task {status_str} - {task.description}"

            result = subprocess.run(
                ["git", "commit", "-m", commit_message],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            self.emitter.subprocess_completed(
                ["git", "commit", "-m", "..."],
                result.returncode,
                result.stdout,
                result.stderr,
            )

            if result.returncode != 0:
                self.emitter.log_message("WARNING", f"git commit failed: {result.stderr}")

        except Exception as e:
            self.emitter.log_message("WARNING", f"Failed to commit task state: {e}")

    async def _commit_replan_state(self, state: EpicState, trigger_task: Task) -> None:
        """Commit replanned state."""
        try:
            # Stage .epic directory
            result = subprocess.run(
                ["git", "add", ".epic/"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            if result.returncode != 0:
                self.emitter.log_message("WARNING", f"git add failed: {result.stderr}")
                return

            # Check if there are changes
            result = subprocess.run(
                ["git", "diff", "--cached", "--quiet"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            if result.returncode == 0:
                self.emitter.log_message("DEBUG", "No replan changes to commit")
                return

            # Commit
            commit_message = f"epic: replanned after {trigger_task.description}"

            result = subprocess.run(
                ["git", "commit", "-m", commit_message],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            if result.returncode != 0:
                self.emitter.log_message("WARNING", f"git commit failed: {result.stderr}")

        except Exception as e:
            self.emitter.log_message("WARNING", f"Failed to commit replan state: {e}")

    async def _final_cleanup(self, state: EpicState) -> None:
        """Clean up epic documents on successful completion."""
        self.emitter.activity_update("Cleaning up epic documents...")

        try:
            # Delete all .epic documents except local/
            cleanup_all_documents(self.project_root)

            # Delete state file
            cleanup_state_file(self.project_root)

            # Commit cleanup
            result = subprocess.run(
                ["git", "add", "-A"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            if result.returncode != 0:
                self.emitter.log_message("WARNING", f"git add failed: {result.stderr}")
                return

            # Check if there are changes
            result = subprocess.run(
                ["git", "diff", "--cached", "--quiet"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            if result.returncode == 0:
                self.emitter.log_message("DEBUG", "No cleanup changes to commit")
                return

            # Commit
            commit_message = "epic: cleanup - remove epic documents"

            result = subprocess.run(
                ["git", "commit", "-m", commit_message],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            if result.returncode != 0:
                self.emitter.log_message("WARNING", f"git commit failed: {result.stderr}")

        except Exception as e:
            self.emitter.log_message("WARNING", f"Final cleanup failed: {e}")

    def _emit_hydration(self, state: EpicState) -> None:
        """Emit hydration event to TUI on resume.

        Builds task state from EpicState and emits so TUI can
        display task tree correctly.
        """
        # Build task dict: task_id -> {"parent": str|None, "desc": str, "type": str, "status": str, "children": list[str]}
        tasks: dict[str, dict] = {}

        for task_id, task in state.tasks.items():
            tasks[task_id] = {
                "parent": task.parent_id,
                "desc": task.description,
                "type": task.type.value,
                "status": task.status.value,
                "children": task.children,
            }

        self.emitter.state_hydrate(tasks)


class OrchestratorError(Exception):
    """Raised when orchestration fails."""
    pass
