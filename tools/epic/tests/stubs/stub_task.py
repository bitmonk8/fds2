"""Stub task for testing orchestrator without real AI calls."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from epic.state import EpicState, Task, TaskStatus, TaskType
from epic.tasks.base import BaseTask, DiscoveryCategory, DiscoveryItem, TaskExecutionResult

if TYPE_CHECKING:
    from epic.agent import AgentContext
    from epic.event_emitter import EventEmitter


class StubTask(BaseTask):
    """Stub task that returns predetermined results."""

    def __init__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        context: AgentContext,
        emitter: EventEmitter,
        result: TaskExecutionResult,
    ):
        super().__init__(state, task, project_root, context, emitter)
        self._result = result
        self.execute_called = False

    async def execute(self) -> TaskExecutionResult:
        self.execute_called = True
        return self._result

    async def verify(self) -> tuple[bool, str | None]:
        return (self._result.success, self._result.error_message)

    # --- Factory methods for common scenarios ---

    @staticmethod
    def success() -> TaskExecutionResult:
        """Task completes successfully, no findings."""
        return TaskExecutionResult(
            success=True,
            status=TaskStatus.COMPLETED,
            documents_produced=False,
            error_message=None,
        )

    @staticmethod
    def success_with_findings() -> TaskExecutionResult:
        """Task completes successfully WITH actionable findings (triggers replan)."""
        return TaskExecutionResult(
            success=True,
            status=TaskStatus.COMPLETED,
            documents_produced=True,
            error_message=None,
            discoveries=[
                DiscoveryItem(
                    summary="Found additional work needed",
                    category=DiscoveryCategory.NEW_WORK,
                )
            ],
        )

    @staticmethod
    def success_with_observations() -> TaskExecutionResult:
        """Task completes successfully with observation-only findings (no replan)."""
        return TaskExecutionResult(
            success=True,
            status=TaskStatus.COMPLETED,
            documents_produced=False,
            error_message=None,
            discoveries=[
                DiscoveryItem(
                    summary="Noticed existing pattern",
                    category=DiscoveryCategory.OBSERVATION,
                )
            ],
        )

    @staticmethod
    def failure(error: str = "Task failed") -> TaskExecutionResult:
        """Task fails without findings."""
        return TaskExecutionResult(
            success=False,
            status=TaskStatus.FAILED,
            documents_produced=False,
            error_message=error,
        )

    @staticmethod
    def failure_with_findings(error: str = "Task failed") -> TaskExecutionResult:
        """Task fails WITH findings (replan with context)."""
        return TaskExecutionResult(
            success=False,
            status=TaskStatus.FAILED,
            documents_produced=True,
            error_message=error,
        )

    @staticmethod
    def needs_retry(error: str = "Transient error") -> TaskExecutionResult:
        """Task fails but should be retried (not FAILED status)."""
        return TaskExecutionResult(
            success=False,
            status=TaskStatus.PENDING,
            documents_produced=False,
            error_message=error,
        )


class StubTaskFactory:
    """Factory that creates StubTasks with configurable results."""

    def __init__(self) -> None:
        self._results_by_id: dict[str, TaskExecutionResult] = {}
        self._results_by_type: dict[TaskType, TaskExecutionResult] = {}
        self._default_result = StubTask.success()
        self._created_tasks: list[StubTask] = []
        self._execution_order: list[str] = []

    # --- Configuration methods ---

    def set_result(self, task_id: str, result: TaskExecutionResult) -> StubTaskFactory:
        """Configure result for a specific task ID."""
        self._results_by_id[task_id] = result
        return self  # Fluent API

    def set_type_result(self, task_type: TaskType, result: TaskExecutionResult) -> StubTaskFactory:
        """Configure default result for all tasks of a type."""
        self._results_by_type[task_type] = result
        return self

    def set_default(self, result: TaskExecutionResult) -> StubTaskFactory:
        """Set default result for unconfigured tasks."""
        self._default_result = result
        return self

    # --- Convenience configuration ---

    def all_succeed(self) -> StubTaskFactory:
        """All tasks succeed without findings."""
        self._default_result = StubTask.success()
        return self

    def all_succeed_with_findings(self) -> StubTaskFactory:
        """All tasks succeed with findings (triggers replans)."""
        self._default_result = StubTask.success_with_findings()
        return self

    # --- Factory method ---

    def __call__(
        self,
        state: EpicState,
        task: Task,
        project_root: Any,
        context: Any,
        emitter: Any,
    ) -> StubTask:
        # Priority: task ID > task type > default
        result = (
            self._results_by_id.get(task.id)
            or self._results_by_type.get(task.type)
            or self._default_result
        )
        stub = StubTask(state, task, project_root, context, emitter, result)

        # Track for assertions
        self._created_tasks.append(stub)
        original_execute = stub.execute

        async def tracked_execute() -> TaskExecutionResult:
            self._execution_order.append(task.id)
            return await original_execute()

        stub.execute = tracked_execute  # type: ignore[method-assign]
        return stub

    # --- Assertion helpers ---

    @property
    def execution_order(self) -> list[str]:
        """Task IDs in execution order."""
        return self._execution_order

    @property
    def created_tasks(self) -> list[StubTask]:
        return self._created_tasks

    def was_executed(self, task_id: str) -> bool:
        return task_id in self._execution_order

    def reset(self) -> None:
        """Reset tracking state for reuse."""
        self._created_tasks.clear()
        self._execution_order.clear()
