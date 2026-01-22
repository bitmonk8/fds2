"""Main orchestration loop for epic - task-based model."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .agent import AgentEvents, AgentFactory
from .documents import (
    cleanup_all_documents,
    create_task_document_path,
    ensure_epic_gitignore,
    has_new_findings,
)
from .event_emitter import EventEmitter
from .git_utils import git_stage_and_commit
from .logging_emitter import LoggingEmitter
from .setup import (
    SetupError,
    create_branch,
    has_uncommitted_changes,
    suggest_branch_name,
)
from .state import (
    CURRENT_SCHEMA_VERSION,
    EPIC_DIR,
    REQUIREMENTS_PATH,
    EpicState,
    Task,
    TaskStatus,
    TaskType,
    cleanup_state_file,
    load_state,
    save_state,
)
from .tasks import DesignTask, ExploreTask, ImplementationTask, PlanTask, ResearchTask
from .tasks.base import BaseTask


class TaskFactory(Protocol):
    """Protocol for task creation - enables stub injection for testing."""

    def __call__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        agent_factory: AgentFactory,
        emitter: EventEmitter,
    ) -> BaseTask: ...


def default_task_factory(
    state: EpicState,
    task: Task,
    project_root: Path,
    agent_factory: AgentFactory,
    emitter: EventEmitter,
) -> BaseTask:
    """Default factory - creates real task instances."""
    if task.type == TaskType.EXPLORE:
        return ExploreTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.RESEARCH:
        return ResearchTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.DESIGN:
        return DesignTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.IMPLEMENTATION:
        return ImplementationTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.PLAN:
        return PlanTask(state, task, project_root, agent_factory, emitter)
    else:
        raise OrchestratorError(f"Unknown task type: {task.type}")


class Orchestrator:
    """Main orchestration loop for epic tasks."""

    def __init__(
        self,
        project_root: Path,
        user_input_fn: Callable[[str], str],
        user_output_fn: Callable[[str], None],
        emitter: EventEmitter | None = None,
        task_factory: TaskFactory | None = None,
    ):
        self.project_root = project_root
        self.user_input_fn = user_input_fn
        self.user_output_fn = user_output_fn
        self.emitter = emitter or LoggingEmitter()
        self.agent_events = AgentEvents(self.emitter)
        self.agent_factory: AgentFactory | None = None  # Created when state exists
        self._task_factory = task_factory or default_task_factory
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
        import importlib.util

        if importlib.util.find_spec("claude_agent_sdk") is None:
            errors.append("Claude Agent SDK: not installed")

        if errors:
            raise OSError("Pre-flight check failed:\n" + "\n".join(f"  - {e}" for e in errors))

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

        # Requirements must exist at deterministic path for reproducible state
        requirements_file = self.project_root / REQUIREMENTS_PATH
        if not requirements_file.exists():
            raise OrchestratorError(
                f"Requirements file not found at {REQUIREMENTS_PATH}. "
                "Run interactive capture first."
            )

        # Setup: check clean working directory, create branch
        self.emitter.activity_update("Checking for uncommitted changes...")
        if has_uncommitted_changes(self.project_root, self.emitter):
            raise SetupError(
                "Working directory has uncommitted changes. Commit or stash them first."
            )

        # Create temporary factory for branch name suggestion (metrics not persisted)
        from .agent import AgentMetrics

        temp_factory = AgentFactory(
            project_root=self.project_root,
            metrics=AgentMetrics(),
            events=self.agent_events,
        )

        self.emitter.activity_update("Creating branch...")
        branch_name = await suggest_branch_name(
            problem_description or "epic", temp_factory, self.emitter
        )
        create_branch(branch_name, self.project_root, self.emitter)

        # Ensure .epic/.gitignore exists
        ensure_epic_gitignore(self.project_root)

        # Create initial state with task tree (includes AgentMetrics)
        state = await self._create_initial_state(
            problem_description or "Epic task",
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
        branch: str,
        initial_input_tokens: int = 0,
        initial_output_tokens: int = 0,
        initial_cached_tokens: int = 0,
        initial_session_count: int = 0,
    ) -> EpicState:
        """Create initial state with skeleton task tree.

        Initial metrics from requirements capture (pre-TUI) are applied to state.

        Every epic starts with:
        1. Explore task (gather codebase context)
        2. Research task (gather external information)
        3. Design task (synthesize into approach)
        4. Plan task (determine implementation tasks after discovery)

        Implementation tasks are NEVER in the initial plan - they are created
        by the PLAN task after discovery completes.
        """
        self.emitter.activity_update("Creating initial task tree...")

        # Create root task (container)
        root_task_id = str(uuid.uuid4())
        root_task = Task(
            id=root_task_id,
            type=TaskType.GROUP,  # Container for organizing children (never executes)
            name="root",
            description=problem_description,
            status=TaskStatus.PENDING,
            parent_id=None,
            children=[],
            document_path="root",
            verification_criteria=[],
            documents_produced=False,
        )

        # Create initial explore task
        explore_task_id = str(uuid.uuid4())
        explore_task = Task(
            id=explore_task_id,
            type=TaskType.EXPLORE,
            name="explore-codebase",
            description="Explore codebase structure and identify relevant files",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            document_path="root/explore-codebase",
            verification_criteria=["Relevant files identified", "Existing patterns documented"],
            documents_produced=False,
        )

        # Create initial research task (gather external information)
        research_task_id = str(uuid.uuid4())
        research_task = Task(
            id=research_task_id,
            type=TaskType.RESEARCH,
            name="research-external",
            description="Research external documentation and best practices",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            document_path="root/research-external",
            verification_criteria=["Relevant documentation gathered", "Best practices identified"],
            documents_produced=False,
        )

        # Create initial design task (runs after explore and research complete)
        design_task_id = str(uuid.uuid4())
        design_task = Task(
            id=design_task_id,
            type=TaskType.DESIGN,
            name="design-approach",
            description="Synthesize findings into implementation approach",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            document_path="root/design-approach",
            verification_criteria=["Approach is sound", "Implementation tasks are clear"],
            documents_produced=False,
        )

        # Create initial plan task (after discovery sequence completes)
        plan_task_id = str(uuid.uuid4())
        plan_task = Task(
            id=plan_task_id,
            type=TaskType.PLAN,
            name="plan-initial",
            description="Plan (after discovery)",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            document_path="root/plan-initial",
            verification_criteria=[],
            documents_produced=False,
        )

        # Link tasks
        root_task.children = [explore_task_id, research_task_id, design_task_id, plan_task_id]

        # Create state
        state = EpicState(
            schema_version=CURRENT_SCHEMA_VERSION,
            epic_run_id=str(uuid.uuid4()),
            requirements_path=REQUIREMENTS_PATH,
            tasks={
                root_task_id: root_task,
                explore_task_id: explore_task,
                research_task_id: research_task,
                design_task_id: design_task,
                plan_task_id: plan_task,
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

                # Compute sibling index and total from parent's children
                sibling_index, sibling_total = 0, 1
                if task.parent_id:
                    parent = state.tasks.get(task.parent_id)
                    if parent and task.id in parent.children:
                        sibling_index = parent.children.index(task.id)
                        sibling_total = len(parent.children)

                self.emitter.task_started(
                    task_id=task.id,
                    parent_task_id=task.parent_id,
                    task_type=task.type.value,
                    description=task.description,
                    index=sibling_index,
                    total=sibling_total,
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
                    task.documents_produced = result.documents_produced

                    if not result.success:
                        self.emitter.log_message("ERROR", f"Task failed: {result.error_message}")
                        task.update_timestamp()
                        save_state(state, self.project_root)

                        # Commit state even on failure (preserve findings)
                        await self._commit_task_state(state, task, success=False)

                        # Trigger replanning on failure
                        if result.status == TaskStatus.FAILED:
                            await self._replan_on_failure(
                                state, task, result.error_message or "Unknown error"
                            )

                        continue

                    # Task succeeded
                    task.update_timestamp()
                    save_state(state, self.project_root)

                    # Commit task state (findings preserved)
                    await self._commit_task_state(state, task, success=True)

                    # Complete any GROUP tasks whose children are all done
                    completed_groups = state.complete_finished_group_tasks()
                    for group in completed_groups:
                        self.emitter.log_message(
                            "DEBUG", f"GROUP task completed: {group.description}"
                        )

                    # Check for new findings and trigger replanning if needed
                    if has_new_findings(self.project_root, task):
                        task.documents_produced = True
                        save_state(state, self.project_root)

                        self.emitter.activity_update("New findings detected, replanning...")
                        await self._replan(state, task)

                    # Emit completion
                    duration_ms = int((datetime.now() - task_start).total_seconds() * 1000)
                    self.emitter.task_completed(task.id, task.status.value, duration_ms)
                    self.emitter.log_message("DEBUG", f"Task completed: {task.id}")

                except OrchestratorError:
                    # Don't catch orchestrator errors - let them propagate
                    raise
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

                    # Trigger replanning on failure
                    await self._replan_on_failure(state, task, str(e))

                    # Continue loop to retry task or process other tasks
                    continue

            # All tasks processed - check for failures
            state.current_task_id = None
            save_state(state, self.project_root)

            # Check if any tasks failed (shouldn't happen - failures trigger replan or raise)
            failed_tasks = [t for t in state.tasks.values() if t.status == TaskStatus.FAILED]
            if failed_tasks:
                failed_descriptions = [t.description for t in failed_tasks[:3]]
                raise OrchestratorError(
                    f"Epic completed with {len(failed_tasks)} failed task(s): {failed_descriptions}"
                )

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

    def _create_task_instance(self, state: EpicState, task: Task) -> BaseTask:
        """Create appropriate task instance based on task type."""
        if self.agent_factory is None:
            raise OrchestratorError("agent_factory not initialized - run() or resume() not called")
        return self._task_factory(state, task, self.project_root, self.agent_factory, self.emitter)

    def _create_plan_sibling(
        self, state: EpicState, trigger_task: Task, trigger_reason: str
    ) -> Task | None:
        """Create a PLAN task as sibling immediately after trigger task.

        Args:
            state: Current epic state
            trigger_task: Task that triggered the need for planning
            trigger_reason: Short description of why (e.g., "implementation findings")

        Returns:
            Created PLAN task, or None if trigger task has no parent
        """
        if not trigger_task.parent_id:
            self.emitter.log_message(
                "WARNING", f"Cannot create PLAN sibling for root task {trigger_task.id}"
            )
            return None

        parent = state.tasks[trigger_task.parent_id]
        trigger_index = parent.children.index(trigger_task.id)

        # Generate unique plan name by converting trigger_reason to valid name format
        # e.g., "implementation findings" -> "plan-impl-findings"
        base_name = "plan-" + trigger_reason.replace(" ", "-").lower()
        # Ensure uniqueness by appending a counter if needed
        existing_names = {state.tasks[cid].name for cid in parent.children if cid in state.tasks}
        plan_name = base_name
        counter = 2
        while plan_name in existing_names:
            plan_name = f"{base_name}-{counter}"
            counter += 1

        # Create PLAN task
        plan_task_id = str(uuid.uuid4())
        plan_task = Task(
            id=plan_task_id,
            type=TaskType.PLAN,
            name=plan_name,
            description=f"Plan (after {trigger_reason})",
            status=TaskStatus.PENDING,
            parent_id=trigger_task.parent_id,
            children=[],
            document_path="",  # Will be computed below
            verification_criteria=[],
            documents_produced=False,
        )

        # Add to state and parent's children after trigger task
        state.tasks[plan_task_id] = plan_task
        parent.children.insert(trigger_index + 1, plan_task_id)

        # Compute document path after adding to tree
        plan_task.document_path = create_task_document_path(state, plan_task)

        self.emitter.log_message(
            "DEBUG", f"Created PLAN task {plan_task_id} after {trigger_task.id}"
        )

        return plan_task

    async def _replan(self, state: EpicState, completed_task: Task) -> None:
        """Trigger replanning by creating a PLAN task as sibling.

        Only triggered when IMPLEMENTATION tasks produce NEW_FINDINGS.md.
        Other task types (discovery tasks) don't auto-trigger PLAN - the
        PLAN task that created them is responsible for including a PLAN
        task after discovery sequences.
        """
        # Only auto-create PLAN task for IMPLEMENTATION findings
        if completed_task.type != TaskType.IMPLEMENTATION:
            # Discovery tasks don't auto-trigger PLAN
            # The PLAN task that created them should have included a PLAN sibling
            self.emitter.log_message(
                "DEBUG",
                f"Task {completed_task.id} ({completed_task.type.value}) produced findings "
                "but only IMPLEMENTATION tasks auto-trigger PLAN tasks",
            )
            return

        # Emit replan started event
        self.emitter.replan_started(completed_task.id, "implementation findings")

        # Create PLAN task as sibling (immediately after completed task)
        plan_task = self._create_plan_sibling(state, completed_task, "implementation findings")
        if plan_task:
            self.emitter.activity_update(f"Created PLAN task: {plan_task.description}")
            save_state(state, self.project_root)

            # Emit tree update for TUI
            if completed_task.parent_id:
                self.emitter.task_tree_updated(
                    completed_task.parent_id,
                    [(plan_task.id, plan_task.type.value, plan_task.description)],
                    [],
                )

            # Emit replan completed event
            self.emitter.replan_completed(completed_task.id, True, 1)
        else:
            self.emitter.replan_completed(completed_task.id, False, 0)

    async def _replan_on_failure(
        self, state: EpicState, failed_task: Task, error_message: str
    ) -> None:
        """Trigger replanning by creating a PLAN task after task failure.

        If failed task has no findings, retry it up to MAX_TASK_RETRY times.
        Otherwise, create a PLAN task to reassess the situation.
        """
        MAX_TASK_RETRY = 3

        # Check if task produced any findings to inform replanning
        has_findings = has_new_findings(self.project_root, failed_task)

        if not has_findings:
            # No findings to inform planning - retry the task directly
            failed_task.retry_count += 1
            if failed_task.retry_count < MAX_TASK_RETRY:
                self.emitter.log_message(
                    "WARNING",
                    f"Task {failed_task.id} failed without findings, "
                    f"retry {failed_task.retry_count}/{MAX_TASK_RETRY}",
                )
                # Mark task as PENDING to retry on next loop iteration
                failed_task.status = TaskStatus.PENDING
                failed_task.update_timestamp()
                save_state(state, self.project_root)
                return
            else:
                self.emitter.log_message(
                    "ERROR", f"Task {failed_task.id} failed {MAX_TASK_RETRY} times without recovery"
                )
                raise OrchestratorError(
                    f"Task {failed_task.id} failed {MAX_TASK_RETRY} times: {error_message}"
                )

        # Task failed but produced findings - create PLAN task to reassess
        self.emitter.replan_started(failed_task.id, "task failure")
        plan_task = self._create_plan_sibling(state, failed_task, "task failure")
        if plan_task:
            self.emitter.activity_update(f"Created PLAN task: {plan_task.description}")
            save_state(state, self.project_root)

            # Emit tree update for TUI
            if failed_task.parent_id:
                self.emitter.task_tree_updated(
                    failed_task.parent_id,
                    [(plan_task.id, plan_task.type.value, plan_task.description)],
                    [],
                )

            # Emit replan completed event
            self.emitter.replan_completed(failed_task.id, True, 1)
        else:
            self.emitter.replan_completed(failed_task.id, False, 0)

    async def _commit_task_state(self, state: EpicState, task: Task, success: bool) -> None:
        """Commit task state and findings (even on failure)."""
        try:
            status_str = "completed" if success else "failed"
            commit_message = f"epic: task {status_str} - {task.description}"

            success_commit, _, error = git_stage_and_commit(
                f"{EPIC_DIR}/",
                commit_message,
                self.project_root,
                log_fn=self.emitter.subprocess_completed,
            )

            if not success_commit and error:
                self.emitter.log_message("WARNING", error)
            elif success_commit:
                self.emitter.log_message("DEBUG", "Task state committed")

        except Exception as e:
            self.emitter.log_message("WARNING", f"Failed to commit task state: {e}")

    async def _final_cleanup(self, state: EpicState) -> None:
        """Clean up epic documents on successful completion."""
        self.emitter.activity_update("Cleaning up epic documents...")

        try:
            # Delete all .epic documents except local/
            cleanup_all_documents(self.project_root)

            # Delete state file
            cleanup_state_file(self.project_root)

            # Commit cleanup
            commit_message = "epic: cleanup - remove epic documents"

            success, _, error = git_stage_and_commit(
                "-A",
                commit_message,
                self.project_root,
                log_fn=self.emitter.subprocess_completed,
            )

            if not success and error:
                self.emitter.log_message("WARNING", error)

        except Exception as e:
            self.emitter.log_message("WARNING", f"Final cleanup failed: {e}")

    def _emit_hydration(self, state: EpicState) -> None:
        """Emit hydration event to TUI on resume.

        Builds task state from EpicState and emits so TUI can
        display task tree and metrics correctly.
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

        # Include metrics for TUI display restoration
        metrics = state.agent_metrics.to_dict() if state.agent_metrics else None

        self.emitter.state_hydrate(tasks, metrics)


class OrchestratorError(Exception):
    """Raised when orchestration fails."""

    pass
