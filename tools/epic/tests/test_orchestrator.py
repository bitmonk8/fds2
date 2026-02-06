"""Tests for orchestrator coordination logic."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from epic.events import ReplanStartedEvent, TaskCompletedEvent, TaskStartedEvent
from epic.orchestrator import Orchestrator
from epic.state import TaskStatus, TaskType

from .conftest import make_state, make_task
from .stubs import RecordingEmitter, StubTask, StubTaskFactory


def _create_mock_document_store() -> MagicMock:
    """Create a mock DocumentStore with async methods.

    Note: DocumentStore no longer has record/query/maintain/list_documents directly.
    These are now on DocumentStoreReader/DocumentStoreWriter.
    """
    mock_store = MagicMock()
    mock_store.bootstrap = AsyncMock(return_value=None)
    mock_store._docs_dir = Path("/mock/docs")
    return mock_store


def _create_mock_writer() -> MagicMock:
    """Create a mock DocumentStoreWriter."""
    mock_writer = MagicMock()
    mock_writer.record = AsyncMock(return_value=None)
    mock_writer.maintain = AsyncMock(return_value=None)
    mock_writer.query = AsyncMock(return_value="")
    mock_writer.list_documents = MagicMock(return_value=[])
    mock_writer.task_id = "test_task"
    return mock_writer


def _create_mock_reader() -> MagicMock:
    """Create a mock DocumentStoreReader."""
    mock_reader = MagicMock()
    mock_reader.query = AsyncMock(return_value="")
    mock_reader.list_documents = MagicMock(return_value=[])
    return mock_reader


@pytest.fixture
def orchestrator_setup(
    project_root: Path, recording_emitter: RecordingEmitter, stub_factory: StubTaskFactory
) -> tuple[Orchestrator, RecordingEmitter, StubTaskFactory]:
    """Create orchestrator with stub factory and recording emitter."""
    # Create mock context with mock config_factory and DocumentStore
    mock_config_factory = MagicMock()
    mock_context = MagicMock()
    mock_context.config_factory = mock_config_factory
    mock_context.document_store = _create_mock_document_store()
    orchestrator = Orchestrator(
        project_root=project_root,
        user_input_fn=lambda _: "",
        user_output_fn=lambda _: None,
        context=mock_context,
        emitter=recording_emitter,
        task_factory=stub_factory,
    )
    # Skip environment verification for tests
    orchestrator._environment_verified = True
    return orchestrator, recording_emitter, stub_factory


@pytest.fixture(autouse=True)
def mock_document_store_classes() -> Iterator[None]:
    """Patch DocumentStoreWriter and DocumentStoreReader to avoid real AI calls.

    This fixture is autouse=True so it applies to all tests in this module.
    The classes are patched at their source (epic.document_store) so any imports
    of them will get the mocked versions.
    """
    with (
        patch(
            "epic.document_store.DocumentStoreWriter",
            side_effect=lambda store, task_id: _create_mock_writer(),
        ),
        patch(
            "epic.document_store.DocumentStoreReader",
            side_effect=lambda store: _create_mock_reader(),
        ),
    ):
        yield


class TestDepthFirstExecution:
    """Tests for depth-first task execution order."""

    @pytest.mark.asyncio
    async def test_simple_sequential_execution(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Tasks execute in order within a parent."""
        orchestrator, _emitter, factory = orchestrator_setup

        # Tree: root -> [a, b, c]
        root = make_task("root", TaskType.GROUP, None, ["a", "b", "c"], TaskStatus.RUNNING)
        a = make_task("a", TaskType.RESEARCH, "root")
        b = make_task("b", TaskType.RESEARCH, "root")
        c = make_task("c", TaskType.DESIGN, "root")

        state = make_state({"root": root, "a": a, "b": b, "c": c}, "root")

        await orchestrator._run_from_state(state)

        assert factory.execution_order == ["a", "b", "c"]

    @pytest.mark.asyncio
    async def test_depth_first_with_nested_children(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Tasks execute depth-first: a, a1, a2, b."""
        orchestrator, _emitter, factory = orchestrator_setup

        # Tree: root -> [a -> [a1, a2], b]
        root = make_task("root", TaskType.GROUP, None, ["a", "b"], TaskStatus.RUNNING)
        a = make_task("a", TaskType.RESEARCH, "root", ["a1", "a2"])
        a1 = make_task("a1", TaskType.RESEARCH, "a")
        a2 = make_task("a2", TaskType.DESIGN, "a")
        b = make_task("b", TaskType.PLAN, "root")

        state = make_state({"root": root, "a": a, "a1": a1, "a2": a2, "b": b}, "root")

        await orchestrator._run_from_state(state)

        assert factory.execution_order == ["a", "a1", "a2", "b"]


class TestGroupTaskCompletion:
    """Tests for GROUP task auto-completion."""

    @pytest.mark.asyncio
    async def test_group_completes_when_children_complete(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """GROUP tasks complete when all children complete."""
        orchestrator, _emitter, factory = orchestrator_setup

        # Tree: root -> [child1, child2]
        root = make_task("root", TaskType.GROUP, None, ["child1", "child2"], TaskStatus.PENDING)
        child1 = make_task("child1", TaskType.RESEARCH, "root")
        child2 = make_task("child2", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "child1": child1, "child2": child2}, "root")

        await orchestrator._run_from_state(state)

        # Both children should have executed
        assert factory.was_executed("child1")
        assert factory.was_executed("child2")

        # GROUP task should be completed
        assert root.status == TaskStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_nested_group_completion(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Nested GROUP tasks complete bottom-up."""
        orchestrator, _emitter, _factory = orchestrator_setup

        # Tree: root -> [group1 -> [task1]]
        root = make_task("root", TaskType.GROUP, None, ["group1"], TaskStatus.PENDING)
        group1 = make_task("group1", TaskType.GROUP, "root", ["task1"], TaskStatus.PENDING)
        task1 = make_task("task1", TaskType.RESEARCH, "group1")

        state = make_state({"root": root, "group1": group1, "task1": task1}, "root")

        await orchestrator._run_from_state(state)

        # Inner group and root should both be completed
        assert group1.status == TaskStatus.COMPLETED
        assert root.status == TaskStatus.COMPLETED


class TestReplanTriggering:
    """Tests for replan behavior when findings are produced."""

    @pytest.mark.asyncio
    async def test_implementation_with_findings_triggers_replan(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """IMPLEMENTATION task with actionable discoveries triggers PLAN sibling creation."""
        orchestrator, emitter, factory = orchestrator_setup

        # Configure implementation to produce actionable findings (new_work category)
        factory.set_type_result(TaskType.IMPLEMENTATION, StubTask.success_with_findings())

        # Tree: root -> [impl]
        root = make_task("root", TaskType.GROUP, None, ["impl"], TaskStatus.RUNNING)
        impl = make_task("impl", TaskType.IMPLEMENTATION, "root")

        state = make_state({"root": root, "impl": impl}, "root")

        await orchestrator._run_from_state(state)

        # Verify replan event was emitted with structured trigger reason
        replan_events = emitter.get_events_of_type(ReplanStartedEvent)
        assert len(replan_events) >= 1
        assert "implementation findings:" in replan_events[0].reason
        assert "Found additional work needed" in replan_events[0].reason

    @pytest.mark.asyncio
    async def test_implementation_with_observations_no_replan(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """IMPLEMENTATION task with observation-only discoveries does NOT trigger replan."""
        orchestrator, emitter, factory = orchestrator_setup

        # Configure implementation to produce observation-only findings
        factory.set_type_result(TaskType.IMPLEMENTATION, StubTask.success_with_observations())

        # Tree: root -> [impl]
        root = make_task("root", TaskType.GROUP, None, ["impl"], TaskStatus.RUNNING)
        impl = make_task("impl", TaskType.IMPLEMENTATION, "root")

        state = make_state({"root": root, "impl": impl}, "root")

        await orchestrator._run_from_state(state)

        # Verify NO replan event was emitted (observations don't trigger replan)
        replan_events = emitter.get_events_of_type(ReplanStartedEvent)
        assert len(replan_events) == 0

    @pytest.mark.asyncio
    async def test_non_implementation_findings_no_auto_replan(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Non-IMPLEMENTATION tasks don't auto-trigger PLAN tasks."""
        orchestrator, emitter, factory = orchestrator_setup

        # Configure research to produce findings
        factory.set_type_result(TaskType.RESEARCH, StubTask.success_with_findings())

        # Tree: root -> [research]
        root = make_task("root", TaskType.GROUP, None, ["research"], TaskStatus.RUNNING)
        research = make_task("research", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "research": research}, "root")

        await orchestrator._run_from_state(state)

        # Verify NO replan event was emitted (only IMPLEMENTATION triggers auto-replan)
        replan_events = emitter.get_events_of_type(ReplanStartedEvent)
        assert len(replan_events) == 0


class TestFailureHandling:
    """Tests for task failure handling."""

    @pytest.mark.asyncio
    async def test_task_failure_without_findings_retries(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Failed task without findings gets retried, then creates PLAN task for recovery."""
        orchestrator, _emitter, factory = orchestrator_setup

        # Configure research to fail
        factory.set_type_result(TaskType.RESEARCH, StubTask.failure("Test failure"))

        # Tree: root -> [targeted-research] (not named "research" to avoid initial-discovery fatal path)
        root = make_task("root", TaskType.GROUP, None, ["targeted-research"], TaskStatus.RUNNING)
        targeted = make_task("targeted-research", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "targeted-research": targeted}, "root")

        # After MAX_TASK_RETRY, creates a PLAN task (default stub succeeds)
        await orchestrator._run_from_state(state)

        # Should have been attempted 3 times
        assert factory.execution_order.count("targeted-research") == 3

        # A PLAN task should have been created and executed
        plan_tasks = [t for t in state.tasks.values() if t.type == TaskType.PLAN]
        assert len(plan_tasks) == 1
        assert plan_tasks[0].status == TaskStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_task_failure_with_findings_triggers_replan(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Failed task WITH findings triggers replan instead of retry."""
        orchestrator, emitter, factory = orchestrator_setup

        # Configure research to fail with findings
        factory.set_type_result(TaskType.RESEARCH, StubTask.failure_with_findings("Test failure"))

        # Tree: root -> [targeted-research] (not named "research" to avoid initial-discovery fatal path)
        root = make_task("root", TaskType.GROUP, None, ["targeted-research"], TaskStatus.RUNNING)
        targeted = make_task("targeted-research", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "targeted-research": targeted}, "root")

        # Run orchestrator - it should complete without raising an error
        # (failed tasks are normal, replan handles recovery)
        await orchestrator._run_from_state(state)

        # Verify task is marked as failed
        assert targeted.status == TaskStatus.FAILED

        # Verify replan was triggered
        replan_events = emitter.get_events_of_type(ReplanStartedEvent)
        assert len(replan_events) >= 1
        assert replan_events[0].reason == "task failure"


class TestEventEmission:
    """Tests for proper event emission."""

    @pytest.mark.asyncio
    async def test_task_started_event_emitted(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """TaskStartedEvent emitted for each task."""
        orchestrator, emitter, _factory = orchestrator_setup

        root = make_task("root", TaskType.GROUP, None, ["task1"], TaskStatus.RUNNING)
        task1 = make_task("task1", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "task1": task1}, "root")

        await orchestrator._run_from_state(state)

        started_events = emitter.get_events_of_type(TaskStartedEvent)
        assert len(started_events) == 1
        assert started_events[0].task_id == "task1"
        assert started_events[0].task_type == "RESEARCH"

    @pytest.mark.asyncio
    async def test_task_completed_event_emitted(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """TaskCompletedEvent emitted after successful task."""
        orchestrator, emitter, _factory = orchestrator_setup

        root = make_task("root", TaskType.GROUP, None, ["task1"], TaskStatus.RUNNING)
        task1 = make_task("task1", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "task1": task1}, "root")

        await orchestrator._run_from_state(state)

        completed_events = emitter.get_events_of_type(TaskCompletedEvent)
        assert len(completed_events) == 1
        assert completed_events[0].task_id == "task1"
        assert completed_events[0].status == "COMPLETED"


class TestStateTransitions:
    """Tests for correct state transitions."""

    @pytest.mark.asyncio
    async def test_pending_to_running_to_completed(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Task transitions PENDING -> RUNNING -> COMPLETED."""
        orchestrator, _emitter, _factory = orchestrator_setup

        root = make_task("root", TaskType.GROUP, None, ["task1"], TaskStatus.RUNNING)
        task1 = make_task("task1", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "task1": task1}, "root")

        # Initial state
        assert task1.status == TaskStatus.PENDING

        await orchestrator._run_from_state(state)

        # Final state
        assert task1.status == TaskStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_pending_to_running_to_failed(
        self, project_root: Path, orchestrator_setup: tuple
    ) -> None:
        """Task transitions PENDING -> RUNNING -> FAILED on failure."""
        orchestrator, _emitter, factory = orchestrator_setup

        # Configure to fail with findings (so it doesn't retry)
        factory.set_type_result(TaskType.RESEARCH, StubTask.failure_with_findings())

        root = make_task("root", TaskType.GROUP, None, ["task1"], TaskStatus.RUNNING)
        task1 = make_task("task1", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "task1": task1}, "root")

        # Initial state
        assert task1.status == TaskStatus.PENDING

        # Run orchestrator - it should complete without raising an error
        # (failed tasks are normal, replan handles recovery)
        await orchestrator._run_from_state(state)

        # Task should be marked as failed
        assert task1.status == TaskStatus.FAILED


class TestConvergenceLimits:
    """Tests for convergence control limits.

    NOTE: Full functional testing of convergence limits (MAX_REPLAN_PER_EPIC,
    OSCILLATION_WINDOW) requires PlanTask-level testing with agent mocks, which
    is outside the scope of stub-based orchestrator testing.

    These limits are enforced in tasks/plan.py:
    - MAX_REPLAN_PER_EPIC: Checked at start of PlanTask.execute()
    - OSCILLATION_WINDOW: Checked after plan verification, before modification

    The tests below verify the constants exist and have expected values.
    For full coverage, see future PlanTask unit tests.
    """

    def test_convergence_constants_exist(self) -> None:
        """Convergence limit constants are defined with expected values."""
        from epic.tasks.plan import (
            MAX_REPLAN_PER_EPIC,
            MAX_VERIFICATION_ATTEMPTS,
            OSCILLATION_WINDOW,
        )

        # Per README.md documentation
        assert MAX_VERIFICATION_ATTEMPTS == 10
        assert MAX_REPLAN_PER_EPIC == 50
        assert OSCILLATION_WINDOW == 3

    def test_task_retry_limit_enforced(self) -> None:
        """Task retry limit (MAX_TASK_RETRY=3) is enforced by orchestrator.

        See test_task_failure_without_findings_retries for functional test.
        This constant is defined inline in orchestrator._replan_on_failure().
        """
        # The functional test is in TestFailureHandling
        # This test documents that MAX_TASK_RETRY=3 is the expected value
        pass
