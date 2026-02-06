"""Main orchestration loop for epic - task-based model."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .document_store import DocumentStore

from .agent import AgentContext
from .documents import cleanup_all_documents
from .event_emitter import EventEmitter
from .git_utils import async_git_stage_and_commit
from .logging_emitter import LoggingEmitter
from .setup import (
    SetupError,
    create_branch,
    has_uncommitted_changes,
    suggest_branch_name,
    summarize_problem_for_display,
)
from .state import (
    EPIC_DIR,
    REQUIREMENTS_PATH,
    EpicState,
    Task,
    TaskStatus,
    TaskType,
    cleanup_state_file,
    save_state,
)
from .tasks import (
    DesignTask,
    ImplementationTask,
    PlanTask,
    ResearchTask,
    VerifyTask,
)
from .tasks.base import BaseTask, DiscoveryCategory
from .tasks.phases import create_execution_for_task
from .validation import generate_plan_name

# Mapping from TaskType to task class for phase lookup
TASK_TYPE_TO_CLASS: dict[TaskType, type[BaseTask]] = {
    TaskType.RESEARCH: ResearchTask,
    TaskType.DESIGN: DesignTask,
    TaskType.IMPLEMENTATION: ImplementationTask,
    TaskType.PLAN: PlanTask,
    TaskType.VERIFY: VerifyTask,
}

# Verification criteria for the final verification task
# This task verifies all requirements are satisfied and no unnecessary changes exist
FINAL_VERIFICATION_CRITERIA = [
    "All success criteria from REQUIREMENTS.md are satisfied",
    "No unnecessary code changes beyond what requirements specify",
    "All tests pass",
    "Build succeeds",
    "Lint passes",
]

# Name prefix for final verification tasks (used for preservation logic)
FINAL_VERIFICATION_NAME_PREFIX = "final-verification"


class TaskFactory(Protocol):
    """Protocol for task creation - enables stub injection for testing."""

    def __call__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        context: AgentContext,
        emitter: EventEmitter,
    ) -> BaseTask: ...


def default_task_factory(
    state: EpicState,
    task: Task,
    project_root: Path,
    context: AgentContext,
    emitter: EventEmitter,
) -> BaseTask:
    """Default factory - creates real task instances."""
    if task.type == TaskType.RESEARCH:
        return ResearchTask(state, task, project_root, context, emitter)
    elif task.type == TaskType.DESIGN:
        return DesignTask(state, task, project_root, context, emitter)
    elif task.type == TaskType.IMPLEMENTATION:
        return ImplementationTask(state, task, project_root, context, emitter)
    elif task.type == TaskType.PLAN:
        return PlanTask(state, task, project_root, context, emitter)
    elif task.type == TaskType.VERIFY:
        return VerifyTask(state, task, project_root, context, emitter)
    else:
        raise OrchestratorError(f"Unknown task type: {task.type}")


class Orchestrator:
    """Main orchestration loop for epic tasks."""

    def __init__(
        self,
        project_root: Path,
        user_input_fn: Callable[[str], str],
        user_output_fn: Callable[[str], None],
        context: AgentContext,
        emitter: EventEmitter | None = None,
        task_factory: TaskFactory | None = None,
    ):
        """Initialize orchestrator.

        Args:
            project_root: Project working directory
            user_input_fn: Callback for getting user input
            user_output_fn: Callback for showing output to user
            context: Agent context with config_factory and document_store
            emitter: Event emitter for TUI/logging
            task_factory: Optional custom task factory (for testing)
        """
        self.project_root = project_root
        self.user_input_fn = user_input_fn
        self.user_output_fn = user_output_fn
        self.context = context
        self.emitter = emitter or LoggingEmitter()
        self._task_factory = task_factory or default_task_factory
        self._environment_verified = False

    @property
    def _document_store(self) -> DocumentStore:
        """Get DocumentStore from the context."""
        return self.context.document_store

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
        state: EpicState,
        problem_description: str | None = None,
        requirements_doc_path: str | None = None,
    ) -> None:
        """Run a new epic from scratch.

        Args:
            state: EpicState singleton from main() (with placeholder values)
            problem_description: Problem description for the epic
            requirements_doc_path: Path to requirements document

        Requirements have already been captured in pre-TUI interactive session.
        Metrics from that session are already accumulated in the shared AgentMetrics
        via the factory passed to the constructor.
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

        # Bootstrap document collection from requirements
        store = self._document_store
        requirements_content = requirements_file.read_text(encoding="utf-8")
        await store.bootstrap(requirements_content)

        # Setup: check clean working directory, create branch
        self.emitter.activity_update("Checking for uncommitted changes...")
        if has_uncommitted_changes(self.project_root, self.emitter):
            raise SetupError(
                "Working directory has uncommitted changes. Commit or stash them first."
            )

        # Branch naming uses the shared factory (metrics accumulate automatically)
        self.emitter.activity_update("Creating branch...")
        branch_name = await suggest_branch_name(
            problem_description or "epic", self.context, self.emitter
        )
        create_branch(branch_name, self.project_root, self.emitter)
        # Emit branch immediately so TUI shows it while problem summary generates
        self.emitter.state_updated(branch=branch_name)

        # Generate short problem summary for TUI display
        self.emitter.activity_update("Summarizing problem...")
        problem_summary = await summarize_problem_for_display(
            problem_description or "Epic task", self.context, self.emitter
        )

        # Initialize the state with task tree and branch
        # (.epic/ structure already initialized by ensure_epic_structure in epic.py)
        # State was created in main() with placeholders, now we populate it
        self._initialize_state(state, problem_description or "Epic task", branch_name)

        # Configure factory for state persistence
        # state.agent_metrics IS factory.metrics (same object), so no data is lost
        # The callback enables real-time persistence after each agent query
        self.context.config_factory.configure_for_state(
            state.agent_metrics,
            on_metrics_updated=lambda: save_state(state, self.project_root),
        )

        # Hydrate TUI with initial task tree (branch was emitted earlier)
        self._emit_hydration(state)
        self.emitter.state_updated(problem=problem_summary)

        save_state(state, self.project_root)
        await self._run_from_state(state)

    async def resume(self, state: EpicState) -> None:
        """Resume an existing epic from loaded state.

        Args:
            state: EpicState loaded in main() - singleton requirement
        """

        # Configure factory to use state's persisted metrics
        # This replaces the fresh metrics from main() with the restored metrics
        # Callback enables real-time persistence after each agent query
        self.context.config_factory.configure_for_state(
            state.agent_metrics,
            on_metrics_updated=lambda: save_state(state, self.project_root),
        )

        # Get root task description for problem summary
        root_task = state.tasks.get(state.root_task_id)
        problem_desc = root_task.description if root_task else "Epic task"

        # Generate short problem summary for TUI display
        self.emitter.activity_update("Resuming...")
        problem_summary = await summarize_problem_for_display(
            problem_desc, self.context, self.emitter
        )

        # Hydrate TUI with existing state before resuming
        self._emit_hydration(state)
        self.emitter.state_updated(branch=state.branch, problem=problem_summary)

        self.emitter.activity_update(f"Resuming epic: {len(state.tasks)} tasks")
        await self._run_from_state(state)

    def _initialize_state(
        self,
        state: EpicState,
        problem_description: str,
        branch: str,
    ) -> None:
        """Initialize state with skeleton task tree.

        Populates the state (created in main() with placeholders) with the initial
        task tree and branch name.

        Every epic starts with:
        1. Research task (gather codebase + external information)
        2. Design task (synthesize into approach)
        3. Plan task (determine implementation tasks after discovery)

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
            verification_criteria=[],
            documents_produced=False,
        )

        # Create initial research task (unified codebase + external discovery)
        research_task_id = str(uuid.uuid4())
        research_task = Task(
            id=research_task_id,
            type=TaskType.RESEARCH,
            name="research",
            description="Gather information from codebase and external sources",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            verification_criteria=[
                "Relevant files and patterns identified",
                "External documentation gathered where needed",
            ],
            documents_produced=False,
            discovery_scope="Explore the project for information relevant to the requirements document.",
        )

        # Create initial design task (runs after research completes)
        design_task_id = str(uuid.uuid4())
        design_task = Task(
            id=design_task_id,
            type=TaskType.DESIGN,
            name="design",
            description="Synthesize findings into implementation approach",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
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
            verification_criteria=[],
            documents_produced=False,
        )

        # Create final verification task (always last, must be preserved by PLAN tasks)
        final_verify_task_id = str(uuid.uuid4())
        final_verify_task = Task(
            id=final_verify_task_id,
            type=TaskType.VERIFY,
            name="final-verification",
            description="Final verification: confirm all requirements satisfied and no unnecessary changes",
            status=TaskStatus.PENDING,
            parent_id=root_task_id,
            children=[],
            verification_criteria=FINAL_VERIFICATION_CRITERIA,
            documents_produced=False,
        )

        # Link tasks
        root_task.children = [
            research_task_id,
            design_task_id,
            plan_task_id,
            final_verify_task_id,
        ]

        # Populate the state (created in main() with placeholders)
        state.tasks = {
            root_task_id: root_task,
            research_task_id: research_task,
            design_task_id: design_task,
            plan_task_id: plan_task,
            final_verify_task_id: final_verify_task,
        }
        state.root_task_id = root_task_id
        state.branch = branch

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
                    name=task.name,
                    description=task.description,
                    index=sibling_index,
                    total=sibling_total,
                )
                self.emitter.activity_update(f"Executing: {task.description}")
                self.emitter.log_message("DEBUG", f"Starting task {task.id}: {task.description}")

                # Create appropriate task instance first so we can get dynamic phases
                task_instance = self._create_task_instance(state, task)

                # Initialize phase tracking for TUI display
                # Get phases from task instance (allows dynamic phases based on context)
                phases = task_instance.get_phases()
                state.current_execution = create_execution_for_task(task.id, phases)
                # Emit initial phase state
                self.emitter.task_phase_updated(
                    task_id=task.id,
                    phases=state.current_execution.get_phases_for_event(),
                    current_phase_index=0,
                )

                task.status = TaskStatus.RUNNING
                save_state(state, self.project_root)

                try:
                    # Execute task (metrics tracked automatically via shared AgentMetrics)
                    # task_instance was already created above for phase lookup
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

                        # Check for scope_exceeded: immediate replan, skip retry loop
                        scope_exceeded = any(
                            d.category == DiscoveryCategory.SCOPE_EXCEEDED
                            for d in result.discoveries
                        )
                        if scope_exceeded:
                            task.actionable_discoveries = [
                                d.model_dump() for d in result.discoveries
                            ]
                            # Write scope-exceeded details as findings for the planner
                            scope_items = [
                                d
                                for d in result.discoveries
                                if d.category == DiscoveryCategory.SCOPE_EXCEEDED
                            ]
                            findings_content = (
                                f"# Scope Exceeded: {task.description}\n\n"
                                + "\n".join(f"- {d.summary}" for d in scope_items)
                                + "\n\nThe planner must re-scope this task: "
                                "split it, add prerequisites, or redesign the approach. "
                                "Do not re-emit the same task unchanged.\n"
                            )
                            from .document_store import DocumentStoreWriter

                            writer = DocumentStoreWriter(self._document_store, task.id)
                            await writer.record(
                                content=findings_content,
                                context=f"Task {task.id} exceeded planner scope estimates: {task.description}",
                            )
                            task.documents_produced = True
                            save_state(state, self.project_root)
                            self.emitter.activity_update(
                                "Scope exceeded planner estimates, replanning..."
                            )
                            await self._replan(state, task, trigger_reason="scope exceeded")
                        elif result.status == TaskStatus.FAILED:
                            await self._replan_on_failure(
                                state, task, result.error_message or "Unknown error"
                            )

                        continue

                    # Task succeeded
                    task.update_timestamp()
                    save_state(state, self.project_root)

                    # Run document maintenance (PLAN tasks only)
                    if task.type == TaskType.PLAN:
                        from .document_store import DocumentStoreWriter

                        writer = DocumentStoreWriter(self._document_store, task.id)
                        await writer.maintain()

                    # Complete any GROUP tasks whose children are all done
                    completed_groups = state.complete_finished_group_tasks()
                    for group in completed_groups:
                        self.emitter.log_message(
                            "DEBUG", f"GROUP task completed: {group.description}"
                        )

                    # Check for actionable discoveries and trigger replanning if needed
                    if result.discoveries:
                        actionable = [
                            d
                            for d in result.discoveries
                            if d.category != DiscoveryCategory.OBSERVATION
                        ]
                        if actionable:
                            task.actionable_discoveries = [d.model_dump() for d in actionable]
                            save_state(state, self.project_root)

                            summaries = "; ".join(d.summary for d in actionable)
                            trigger_reason = f"implementation findings: {summaries}"
                            self.emitter.activity_update(
                                "Actionable findings detected, replanning..."
                            )
                            await self._replan(state, task, trigger_reason=trigger_reason)
                        else:
                            # Observation-only discoveries don't trigger replan
                            self.emitter.log_message(
                                "DEBUG",
                                f"Task {task.id} produced observation-only discoveries, "
                                "replan suppressed",
                            )

                    # Commit task state and documents (after maintain and replan)
                    await self._commit_task_state(state, task, success=True)

                    # Clear phase tracking
                    state.current_execution = None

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

            # All tasks processed (including final verification task)
            state.current_task_id = None
            save_state(state, self.project_root)

            # Final cleanup commit
            await self._final_cleanup(state)

            # Update status and emit completion (metrics from state, persisted across resume)
            self.emitter.state_updated(status="COMPLETED")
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

            # Update status and emit failure completion (metrics from state, persisted across resume)
            self.emitter.state_updated(status="FAILED")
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
        return self._task_factory(state, task, self.project_root, self.context, self.emitter)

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

        # Generate unique plan name
        existing_names = {state.tasks[cid].name for cid in parent.children if cid in state.tasks}
        plan_name = generate_plan_name(trigger_reason, existing_names)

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
            verification_criteria=[],
            documents_produced=False,
        )

        # Add to state and parent's children after trigger task
        state.tasks[plan_task_id] = plan_task
        parent.children.insert(trigger_index + 1, plan_task_id)

        self.emitter.log_message(
            "DEBUG", f"Created PLAN task {plan_task_id} after {trigger_task.id}"
        )

        return plan_task

    def _create_new_final_verification_task(
        self, state: EpicState, failed_verify_task: Task
    ) -> Task | None:
        """Create a new final verification task after the previous one failed.

        The new task has the same verification criteria but a unique name
        (e.g., "final-verification-2", "final-verification-3", etc.).

        Args:
            state: Current epic state
            failed_verify_task: The final verification task that failed

        Returns:
            Created final verification task, or None if failed task has no parent
        """
        if not failed_verify_task.parent_id:
            self.emitter.log_message(
                "WARNING",
                f"Cannot create new final verification task: {failed_verify_task.id} has no parent",
            )
            return None

        parent = state.tasks[failed_verify_task.parent_id]

        # Generate unique name (final-verification-2, final-verification-3, etc.)
        existing_names = {state.tasks[cid].name for cid in parent.children if cid in state.tasks}
        counter = 2
        while f"{FINAL_VERIFICATION_NAME_PREFIX}-{counter}" in existing_names:
            counter += 1
        new_name = f"{FINAL_VERIFICATION_NAME_PREFIX}-{counter}"

        # Create new final verification task with same criteria
        task_id = str(uuid.uuid4())
        new_task = Task(
            id=task_id,
            type=TaskType.VERIFY,
            name=new_name,
            description=failed_verify_task.description,  # Same description
            status=TaskStatus.PENDING,
            parent_id=failed_verify_task.parent_id,
            children=[],
            verification_criteria=FINAL_VERIFICATION_CRITERIA,  # Use constant
            documents_produced=False,
        )

        # Add to state and parent's children at the end
        state.tasks[task_id] = new_task
        parent.children.append(task_id)

        self.emitter.log_message(
            "DEBUG",
            f"Created new final verification task {task_id} ({new_name}) after {failed_verify_task.id}",
        )

        return new_task

    async def _replan(
        self,
        state: EpicState,
        completed_task: Task,
        trigger_reason: str = "implementation findings",
    ) -> None:
        """Trigger replanning by creating a PLAN task as sibling.

        Only triggered when IMPLEMENTATION tasks produce actionable discoveries.
        Other task types (discovery tasks) don't auto-trigger PLAN - the
        PLAN task that created them is responsible for including a PLAN
        task after discovery sequences.

        Args:
            state: Current epic state
            completed_task: Task that triggered the replan
            trigger_reason: Structured reason including discovery summaries
        """
        # Only auto-create PLAN task for IMPLEMENTATION findings
        if completed_task.type != TaskType.IMPLEMENTATION:
            self.emitter.log_message(
                "DEBUG",
                f"Task {completed_task.id} ({completed_task.type.value}) produced findings "
                "but only IMPLEMENTATION tasks auto-trigger PLAN tasks",
            )
            return

        # Emit replan started event
        self.emitter.replan_started(completed_task.id, trigger_reason)

        # Create PLAN task as sibling (immediately after completed task)
        plan_task = self._create_plan_sibling(state, completed_task, trigger_reason)
        if plan_task:
            self.emitter.activity_update(f"Created PLAN task: {plan_task.description}")
            save_state(state, self.project_root)

            # Emit tree update for TUI
            if completed_task.parent_id:
                self.emitter.task_tree_updated(
                    completed_task.parent_id,
                    [(plan_task.id, plan_task.type.value, plan_task.name, plan_task.description)],
                    [],
                )

            # Emit replan completed event
            self.emitter.replan_completed(completed_task.id, True, 1)
        else:
            self.emitter.replan_completed(completed_task.id, False, 0)

    async def _replan_on_failure(
        self, state: EpicState, failed_task: Task, error_message: str
    ) -> None:
        """Trigger replanning after task failure.

        Always creates a PLAN task. The planner receives failure context and
        decides recovery strategy:
        - Simple fix: planner creates focused IMPLEMENTATION task
        - Investigation needed: planner creates RESEARCH tasks first
        - Any combination based on the failure details

        EXCEPTION: Initial discovery task (research) at root level is foundational.
        Its failure is fatal - cannot proceed without it.
        """
        MAX_TASK_RETRY = 3

        # Initial discovery task at root level is fatal on failure
        is_root_child = failed_task.parent_id == state.root_task_id
        is_initial_discovery = failed_task.name == "research"
        if is_root_child and is_initial_discovery:
            raise OrchestratorError(
                f"Initial discovery task '{failed_task.name}' failed: {error_message}. "
                f"Cannot proceed without foundational context."
            )

        # Retry without findings first (transient failures)
        has_findings = failed_task.documents_produced
        if not has_findings:
            failed_task.retry_count += 1
            if failed_task.retry_count < MAX_TASK_RETRY:
                self.emitter.log_message(
                    "WARNING",
                    f"Task {failed_task.id} failed without findings, "
                    f"retry {failed_task.retry_count}/{MAX_TASK_RETRY}",
                )
                failed_task.status = TaskStatus.PENDING
                failed_task.verification_attempts = 0
                failed_task.update_timestamp()
                save_state(state, self.project_root)
                return
            # After max retries without findings, still create PLAN task
            # Store the error as findings so the planner has context
            self.emitter.log_message(
                "WARNING",
                f"Task {failed_task.id} failed {MAX_TASK_RETRY} times. "
                f"Creating PLAN task for recovery.",
            )

        # Always create PLAN task for recovery (planner decides strategy)
        self.emitter.replan_started(failed_task.id, "task failure")

        # Write failure details as findings so they're queryable by the PLAN task
        from .document_store import DocumentStoreWriter

        if not has_findings:
            failure_content = f"""# Task Failure Report

## Failed Task
- Name: {failed_task.name}
- Type: {failed_task.type.value}
- Description: {failed_task.description}

## Error
{error_message}

## Retry History
Failed {failed_task.retry_count} time(s) without producing findings.
"""
            writer = DocumentStoreWriter(self._document_store, failed_task.id)
            await writer.record(
                content=failure_content,
                context=f"Task {failed_task.id} ({failed_task.name}) failed: {error_message}",
            )
            failed_task.documents_produced = True
        else:
            # Append failure context to existing findings
            failure_context = f"""

## Failure Context
- Error: {error_message}
- Retry count: {failed_task.retry_count}
"""
            writer = DocumentStoreWriter(self._document_store, failed_task.id)
            await writer.record(
                content=failure_context,
                context=f"Task {failed_task.id} ({failed_task.name}) failed: {error_message}",
            )

        plan_task = self._create_plan_sibling(state, failed_task, "task failure")

        # If the failed task was a final verification task, create a new one at the end
        new_final_verify_task: Task | None = None
        if failed_task.name.startswith(FINAL_VERIFICATION_NAME_PREFIX):
            new_final_verify_task = self._create_new_final_verification_task(state, failed_task)
            if new_final_verify_task:
                self.emitter.activity_update(
                    f"Created new final verification task: {new_final_verify_task.name}"
                )

        if plan_task:
            self.emitter.activity_update(f"Created PLAN task: {plan_task.description}")
            save_state(state, self.project_root)

            if failed_task.parent_id:
                added_tasks = [
                    (plan_task.id, plan_task.type.value, plan_task.name, plan_task.description)
                ]
                if new_final_verify_task:
                    added_tasks.append(
                        (
                            new_final_verify_task.id,
                            new_final_verify_task.type.value,
                            new_final_verify_task.name,
                            new_final_verify_task.description,
                        )
                    )
                self.emitter.task_tree_updated(failed_task.parent_id, added_tasks, [])

            tasks_added = 1 + (1 if new_final_verify_task else 0)
            self.emitter.replan_completed(failed_task.id, True, tasks_added)
        else:
            self.emitter.replan_completed(failed_task.id, False, 0)

    async def _commit_task_state(self, state: EpicState, task: Task, success: bool) -> None:
        """Commit task state and findings (even on failure)."""
        try:
            status_str = "completed" if success else "failed"
            commit_message = f"epic: task {status_str} - {task.description}"

            success_commit, _, error = await async_git_stage_and_commit(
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

            success, _, error = await async_git_stage_and_commit(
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
                "name": task.name,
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
