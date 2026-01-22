"""Tests for state management and persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from epic.agent.metrics import AgentMetrics
from epic.state import (
    CURRENT_SCHEMA_VERSION,
    EpicState,
    StateCorruptionError,
    StateVersionError,
    Task,
    TaskStatus,
    TaskType,
    _reset_running_tasks,
    load_state,
    save_state,
)

from .conftest import make_state, make_task


class TestTaskSerialization:
    """Tests for Task.to_dict() and Task.from_dict()."""

    def test_task_serialization_roundtrip(self) -> None:
        """Task.to_dict() -> Task.from_dict() preserves all fields."""
        task = Task(
            id="task_001",
            type=TaskType.EXPLORE,
            name="explore-codebase",
            description="Explore codebase",
            status=TaskStatus.PENDING,
            parent_id=None,
            children=["child_1", "child_2"],
            document_path=".epic/explore",
            verification_criteria=["Relevant files identified"],
            documents_produced=True,
            retry_count=2,
            verification_attempts=1,
            replan_history=[{"reason": "test"}],
            last_rejected_plan={"tasks": []},
            last_rejection_reason="Invalid structure",
        )

        restored = Task.from_dict(task.to_dict())

        assert restored.id == task.id
        assert restored.type == task.type
        assert restored.name == task.name
        assert restored.description == task.description
        assert restored.status == task.status
        assert restored.parent_id == task.parent_id
        assert restored.children == task.children
        assert restored.document_path == task.document_path
        assert restored.verification_criteria == task.verification_criteria
        assert restored.documents_produced == task.documents_produced
        assert restored.retry_count == task.retry_count
        assert restored.verification_attempts == task.verification_attempts
        assert restored.replan_history == task.replan_history
        assert restored.last_rejected_plan == task.last_rejected_plan
        assert restored.last_rejection_reason == task.last_rejection_reason

    def test_task_from_dict_backward_compatibility(self) -> None:
        """State files without optional fields load with defaults."""
        old_dict: dict[str, object] = {
            "id": "task_001",
            "type": "EXPLORE",
            "name": "explore-test",
            "description": "test",
            "status": "PENDING",
            "parent_id": None,
            "children": [],
            "document_path": ".epic/test",
            # Missing: documents_produced, retry_count, verification_attempts, replan_history
        }

        task = Task.from_dict(old_dict)  # type: ignore[arg-type]

        assert task.name == "explore-test"
        assert task.documents_produced is False
        assert task.retry_count == 0
        assert task.verification_attempts == 0
        assert task.replan_history == []
        assert task.last_rejected_plan is None
        assert task.last_rejection_reason is None

    def test_task_from_dict_findings_produced_backward_compat(self) -> None:
        """Old state files with findings_produced field are migrated."""
        old_dict: dict[str, object] = {
            "id": "task_001",
            "type": "EXPLORE",
            "name": "explore-test",
            "description": "test",
            "status": "COMPLETED",
            "parent_id": None,
            "children": [],
            "document_path": ".epic/test",
            "findings_produced": True,  # Old field name
        }

        task = Task.from_dict(old_dict)  # type: ignore[arg-type]

        assert task.documents_produced is True

    def test_task_to_dict_excludes_default_plan_context(self) -> None:
        """PLAN retry context only serialized if non-default (saves space)."""
        task = Task(
            id="task_001",
            type=TaskType.PLAN,
            name="plan-initial",
            description="Plan",
            status=TaskStatus.PENDING,
            parent_id=None,
            children=[],
            document_path=".epic/plan",
            verification_criteria=[],
            documents_produced=False,
            # All defaults
            verification_attempts=0,
            replan_history=[],
            last_rejected_plan=None,
            last_rejection_reason=None,
        )

        d = task.to_dict()

        assert d["name"] == "plan-initial"
        assert "verification_attempts" not in d
        assert "replan_history" not in d
        assert "last_rejected_plan" not in d
        assert "last_rejection_reason" not in d

    def test_task_to_dict_includes_nondefault_plan_context(self) -> None:
        """PLAN retry context serialized when non-default."""
        task = Task(
            id="task_001",
            type=TaskType.PLAN,
            name="plan-retry",
            description="Plan",
            status=TaskStatus.PENDING,
            parent_id=None,
            children=[],
            document_path=".epic/plan",
            verification_criteria=[],
            documents_produced=False,
            verification_attempts=5,
            replan_history=[{"attempt": 1}],
            last_rejected_plan={"tasks": []},
            last_rejection_reason="Invalid",
        )

        d = task.to_dict()

        assert d["name"] == "plan-retry"
        assert d["verification_attempts"] == 5
        assert d["replan_history"] == [{"attempt": 1}]
        assert d["last_rejected_plan"] == {"tasks": []}
        assert d["last_rejection_reason"] == "Invalid"


class TestEpicStateSerialization:
    """Tests for EpicState serialization."""

    def test_epic_state_roundtrip(self) -> None:
        """EpicState.to_dict() -> EpicState.from_dict() preserves all fields."""
        root = make_task("root", TaskType.GROUP, None, ["child"])
        child = make_task("child", TaskType.EXPLORE, "root")

        state = EpicState(
            schema_version=CURRENT_SCHEMA_VERSION,
            epic_run_id="test_run_123",
            requirements_path=".epic/REQUIREMENTS.md",
            tasks={"root": root, "child": child},
            root_task_id="root",
            current_task_id="child",
            replan_count=2,
            branch="epic/test",
            agent_metrics=AgentMetrics(),
        )
        state.agent_metrics.sonnet.sessions = 5
        state.agent_metrics.sonnet.input_tokens = 1000

        restored = EpicState.from_dict(state.to_dict())

        assert restored.schema_version == state.schema_version
        assert restored.epic_run_id == state.epic_run_id
        assert restored.requirements_path == state.requirements_path
        assert restored.root_task_id == state.root_task_id
        assert restored.current_task_id == state.current_task_id
        assert restored.replan_count == state.replan_count
        assert restored.branch == state.branch
        assert len(restored.tasks) == 2
        assert restored.agent_metrics.sonnet.sessions == 5
        assert restored.agent_metrics.sonnet.input_tokens == 1000


class TestDepthFirstTraversal:
    """Tests for depth-first task traversal."""

    def test_get_next_pending_task_simple(self) -> None:
        """First pending child is returned."""
        root = make_task("root", TaskType.GROUP, None, ["a", "b"])
        a = make_task("a", TaskType.EXPLORE, "root")
        b = make_task("b", TaskType.RESEARCH, "root")

        state = make_state({"root": root, "a": a, "b": b}, "root")

        assert state.get_next_pending_task() == a

    def test_get_next_pending_task_depth_first(self) -> None:
        """Tasks execute in depth-first order."""
        # Tree: root -> [a -> [a1, a2], b]
        root = make_task("root", TaskType.GROUP, None, ["a", "b"])
        a = make_task("a", TaskType.EXPLORE, "root", ["a1", "a2"])
        a1 = make_task("a1", TaskType.RESEARCH, "a")
        a2 = make_task("a2", TaskType.DESIGN, "a")
        b = make_task("b", TaskType.PLAN, "root")

        state = make_state({"root": root, "a": a, "a1": a1, "a2": a2, "b": b}, "root")

        # First should be 'a'
        assert state.get_next_pending_task() == a

        # Mark 'a' completed
        a.status = TaskStatus.COMPLETED

        # Next should be 'a1'
        assert state.get_next_pending_task() == a1

        # Mark 'a1' completed
        a1.status = TaskStatus.COMPLETED

        # Next should be 'a2'
        assert state.get_next_pending_task() == a2

        # Mark 'a2' completed
        a2.status = TaskStatus.COMPLETED

        # Next should be 'b'
        assert state.get_next_pending_task() == b

    def test_get_next_pending_task_skips_group(self) -> None:
        """GROUP tasks are skipped (they complete via children)."""
        root = make_task("root", TaskType.GROUP, None, ["group1"])
        group1 = make_task("group1", TaskType.GROUP, "root", ["task1"])
        task1 = make_task("task1", TaskType.EXPLORE, "group1")

        state = make_state({"root": root, "group1": group1, "task1": task1}, "root")

        # Should skip GROUP tasks and return task1
        assert state.get_next_pending_task() == task1

    def test_get_next_pending_task_none_when_complete(self) -> None:
        """Returns None when all tasks are completed."""
        root = make_task("root", TaskType.GROUP, None, ["a"], TaskStatus.COMPLETED)
        a = make_task("a", TaskType.EXPLORE, "root", status=TaskStatus.COMPLETED)

        state = make_state({"root": root, "a": a}, "root")

        assert state.get_next_pending_task() is None


class TestGroupCompletion:
    """Tests for GROUP task auto-completion."""

    def test_complete_finished_group_tasks_simple(self) -> None:
        """GROUP tasks complete when all children complete."""
        root = make_task("root", TaskType.GROUP, None, ["c1", "c2"], TaskStatus.PENDING)
        c1 = make_task("c1", TaskType.EXPLORE, "root", status=TaskStatus.COMPLETED)
        c2 = make_task("c2", TaskType.RESEARCH, "root", status=TaskStatus.COMPLETED)

        state = make_state({"root": root, "c1": c1, "c2": c2}, "root")

        completed = state.complete_finished_group_tasks()

        assert len(completed) == 1
        assert completed[0] == root
        assert root.status == TaskStatus.COMPLETED

    def test_complete_finished_group_tasks_nested(self) -> None:
        """Nested GROUP tasks complete bottom-up."""
        root = make_task("root", TaskType.GROUP, None, ["group1"], TaskStatus.PENDING)
        group1 = make_task("group1", TaskType.GROUP, "root", ["task1"], TaskStatus.PENDING)
        task1 = make_task("task1", TaskType.EXPLORE, "group1", status=TaskStatus.COMPLETED)

        state = make_state({"root": root, "group1": group1, "task1": task1}, "root")

        completed = state.complete_finished_group_tasks()

        # Both groups should be completed
        assert len(completed) == 2
        assert group1.status == TaskStatus.COMPLETED
        assert root.status == TaskStatus.COMPLETED

    def test_complete_finished_group_tasks_partial(self) -> None:
        """GROUP tasks don't complete with pending children."""
        root = make_task("root", TaskType.GROUP, None, ["c1", "c2"], TaskStatus.PENDING)
        c1 = make_task("c1", TaskType.EXPLORE, "root", status=TaskStatus.COMPLETED)
        c2 = make_task("c2", TaskType.RESEARCH, "root", status=TaskStatus.PENDING)

        state = make_state({"root": root, "c1": c1, "c2": c2}, "root")

        completed = state.complete_finished_group_tasks()

        assert len(completed) == 0
        assert root.status == TaskStatus.PENDING


class TestResetRunningTasks:
    """Tests for crash recovery - resetting RUNNING tasks."""

    def test_reset_running_tasks(self) -> None:
        """RUNNING tasks become PENDING on load (crash recovery)."""
        root = make_task("root", TaskType.GROUP, None, ["t1"], TaskStatus.RUNNING)
        t1 = make_task("t1", TaskType.EXPLORE, "root", status=TaskStatus.RUNNING)

        state = make_state({"root": root, "t1": t1}, "root")
        state.current_task_id = "t1"

        reset_count = _reset_running_tasks(state)

        assert reset_count == 2
        assert root.status == TaskStatus.PENDING
        assert t1.status == TaskStatus.PENDING

    def test_reset_running_tasks_preserves_completed(self) -> None:
        """COMPLETED and FAILED tasks are not reset."""
        root = make_task("root", TaskType.GROUP, None, ["t1", "t2"], TaskStatus.RUNNING)
        t1 = make_task("t1", TaskType.EXPLORE, "root", status=TaskStatus.COMPLETED)
        t2 = make_task("t2", TaskType.RESEARCH, "root", status=TaskStatus.FAILED)

        state = make_state({"root": root, "t1": t1, "t2": t2}, "root")

        _reset_running_tasks(state)

        assert root.status == TaskStatus.PENDING
        assert t1.status == TaskStatus.COMPLETED
        assert t2.status == TaskStatus.FAILED


class TestStatePersistence:
    """Tests for state file persistence."""

    def test_save_and_load_state(self, tmp_path: Path) -> None:
        """State round-trips through save and load."""
        epic_dir = tmp_path / ".epic"
        epic_dir.mkdir()

        root = make_task("root", TaskType.GROUP, None, ["child"])
        child = make_task("child", TaskType.EXPLORE, "root")
        state = make_state({"root": root, "child": child}, "root")

        save_state(state, tmp_path)
        loaded = load_state(tmp_path)

        assert loaded is not None
        assert loaded.root_task_id == state.root_task_id
        assert len(loaded.tasks) == 2

    def test_load_state_nonexistent(self, tmp_path: Path) -> None:
        """load_state returns None for nonexistent state file."""
        epic_dir = tmp_path / ".epic"
        epic_dir.mkdir()

        assert load_state(tmp_path) is None

    def test_load_state_version_mismatch(self, tmp_path: Path) -> None:
        """StateVersionError raised for incompatible schema."""
        epic_dir = tmp_path / ".epic"
        epic_dir.mkdir()
        state_file = epic_dir / "state.json"
        state_file.write_text('{"schema_version": 1}')

        with pytest.raises(StateVersionError):
            load_state(tmp_path)

    def test_load_state_corrupted(self, tmp_path: Path) -> None:
        """StateCorruptionError raised for invalid JSON."""
        epic_dir = tmp_path / ".epic"
        epic_dir.mkdir()
        state_file = epic_dir / "state.json"
        state_file.write_text("not valid json")

        with pytest.raises(StateCorruptionError):
            load_state(tmp_path)


class TestAncestorRetrieval:
    """Tests for ancestor chain retrieval."""

    def test_get_ancestors(self) -> None:
        """get_ancestors returns parent chain to root."""
        root = make_task("root", TaskType.GROUP, None, ["l1"])
        l1 = make_task("l1", TaskType.GROUP, "root", ["l2"])
        l2 = make_task("l2", TaskType.GROUP, "l1", ["leaf"])
        leaf = make_task("leaf", TaskType.EXPLORE, "l2")

        state = make_state({"root": root, "l1": l1, "l2": l2, "leaf": leaf}, "root")

        ancestors = state.get_ancestors(leaf)

        assert len(ancestors) == 3
        assert ancestors[0] == l2
        assert ancestors[1] == l1
        assert ancestors[2] == root

    def test_get_ancestors_root_task(self) -> None:
        """Root task has no ancestors."""
        root = make_task("root", TaskType.GROUP, None)
        state = make_state({"root": root}, "root")

        ancestors = state.get_ancestors(root)

        assert ancestors == []
