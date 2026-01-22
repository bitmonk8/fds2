"""Tests for compute_diff function in plan.py."""

from __future__ import annotations

from typing import Any

import pytest

from epic.state import TaskStatus, TaskType
from epic.tasks.plan import (
    PlanTaskError,
    TaskSpec,
    compute_diff,
    parse_planned_children,
)

from .conftest import make_state, make_task


class TestParseBlannedChildren:
    """Tests for parse_planned_children function."""

    def test_empty_list(self) -> None:
        """Empty input produces empty output."""
        result = parse_planned_children([])
        assert result == []

    def test_single_task(self) -> None:
        """Single task is parsed correctly."""
        raw: list[dict[str, Any]] = [
            {
                "name": "explore-code",
                "type": "EXPLORE",
                "description": "Explore the codebase",
                "verification_criteria": ["Files found"],
            }
        ]

        result = parse_planned_children(raw)

        assert len(result) == 1
        assert result[0].name == "explore-code"
        assert result[0].type == "EXPLORE"
        assert result[0].description == "Explore the codebase"
        assert result[0].verification_criteria == ["Files found"]
        assert result[0].children == []

    def test_nested_children(self) -> None:
        """Nested children are parsed recursively."""
        raw: list[dict[str, Any]] = [
            {
                "name": "parent-group",
                "type": "GROUP",
                "description": "Parent group",
                "children": [
                    {
                        "name": "child-task",
                        "type": "IMPLEMENTATION",
                        "description": "Child task",
                    }
                ],
            }
        ]

        result = parse_planned_children(raw)

        assert len(result) == 1
        assert result[0].name == "parent-group"
        assert len(result[0].children) == 1
        assert result[0].children[0].name == "child-task"
        assert result[0].children[0].type == "IMPLEMENTATION"

    def test_missing_optional_fields(self) -> None:
        """Missing optional fields get defaults."""
        raw: list[dict[str, Any]] = [{"name": "task", "type": "EXPLORE", "description": "Test"}]

        result = parse_planned_children(raw)

        assert result[0].verification_criteria == []
        assert result[0].children == []


class TestComputeDiff:
    """Tests for compute_diff function."""

    def test_empty_planned_no_current(self) -> None:
        """Empty planned children with no current children produces empty diff."""
        root = make_task("root", TaskType.GROUP, None, children=[], name="root-task")
        state = make_state({"root": root}, "root")

        diff = compute_diff(state, "root", [])

        assert diff.add_tasks == []
        assert diff.remove_tasks == []
        assert diff.modify_tasks == []

    def test_add_new_task(self) -> None:
        """New task in planned children creates add entry."""
        root = make_task("root", TaskType.GROUP, None, children=[], name="root-task")
        state = make_state({"root": root}, "root")

        planned = [TaskSpec("new-task", "EXPLORE", "New exploration task")]

        diff = compute_diff(state, "root", planned)

        assert len(diff.add_tasks) == 1
        assert diff.add_tasks[0][0] == "root"  # parent_id
        assert diff.add_tasks[0][1].name == "new-task"
        assert diff.remove_tasks == []
        assert diff.modify_tasks == []

    def test_remove_pending_task(self) -> None:
        """Pending task not in planned children creates remove entry."""
        child = make_task(
            "child", TaskType.EXPLORE, "root", name="old-task", status=TaskStatus.PENDING
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        planned: list[TaskSpec] = []  # Empty - removes the child

        diff = compute_diff(state, "root", planned)

        assert diff.add_tasks == []
        assert diff.remove_tasks == ["child"]
        assert diff.modify_tasks == []

    def test_completed_task_must_be_preserved(self) -> None:
        """Omitting a COMPLETED task raises error."""
        child = make_task(
            "child", TaskType.EXPLORE, "root", name="done-task", status=TaskStatus.COMPLETED
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        planned: list[TaskSpec] = []  # Empty - tries to remove completed

        with pytest.raises(PlanTaskError, match=r"COMPLETED.*must be preserved"):
            compute_diff(state, "root", planned)

    def test_failed_task_must_be_preserved(self) -> None:
        """Omitting a FAILED task raises error."""
        child = make_task(
            "child", TaskType.EXPLORE, "root", name="failed-task", status=TaskStatus.FAILED
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        planned: list[TaskSpec] = []

        with pytest.raises(PlanTaskError, match=r"FAILED.*must be preserved"):
            compute_diff(state, "root", planned)

    def test_running_task_cannot_be_removed(self) -> None:
        """Omitting a RUNNING task raises error."""
        child = make_task(
            "child", TaskType.EXPLORE, "root", name="running-task", status=TaskStatus.RUNNING
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        planned: list[TaskSpec] = []

        with pytest.raises(PlanTaskError, match="Cannot remove RUNNING"):
            compute_diff(state, "root", planned)

    def test_modify_description(self) -> None:
        """Changed description creates modify entry."""
        child = make_task(
            "child",
            TaskType.EXPLORE,
            "root",
            name="my-task",
            description="Old description",
            status=TaskStatus.PENDING,
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        planned = [TaskSpec("my-task", "EXPLORE", "New description")]

        diff = compute_diff(state, "root", planned)

        assert diff.add_tasks == []
        assert diff.remove_tasks == []
        assert len(diff.modify_tasks) == 1
        assert diff.modify_tasks[0][0] == "child"  # task_id
        assert diff.modify_tasks[0][1]["description"] == "New description"

    def test_no_change_produces_empty_diff(self) -> None:
        """Matching task produces no diff entries."""
        child = make_task(
            "child",
            TaskType.EXPLORE,
            "root",
            name="my-task",
            description="Same description",
            status=TaskStatus.PENDING,
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        planned = [TaskSpec("my-task", "EXPLORE", "Same description")]

        diff = compute_diff(state, "root", planned)

        assert diff.add_tasks == []
        assert diff.remove_tasks == []
        assert diff.modify_tasks == []

    def test_type_change_pending_allowed(self) -> None:
        """Type change on PENDING task is allowed."""
        child = make_task(
            "child",
            TaskType.EXPLORE,
            "root",
            name="my-task",
            status=TaskStatus.PENDING,
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        planned = [TaskSpec("my-task", "DESIGN", "Same description")]

        diff = compute_diff(state, "root", planned)

        assert len(diff.modify_tasks) == 1
        assert diff.modify_tasks[0][1]["type"] == "DESIGN"

    def test_type_change_non_pending_rejected(self) -> None:
        """Type change on non-PENDING task raises error."""
        child = make_task(
            "child",
            TaskType.EXPLORE,
            "root",
            name="my-task",
            status=TaskStatus.COMPLETED,
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child}, "root")

        # Include in planned (so it's not a removal error) but change type
        planned = [TaskSpec("my-task", "DESIGN", "Task child")]

        with pytest.raises(PlanTaskError, match="Cannot change type of non-PENDING"):
            compute_diff(state, "root", planned)

    def test_recursive_diff_for_nested_children(self) -> None:
        """Diff is computed recursively for nested children."""
        grandchild = make_task(
            "grandchild",
            TaskType.EXPLORE,
            "child",
            name="old-grandchild",
            status=TaskStatus.PENDING,
        )
        child = make_task(
            "child",
            TaskType.GROUP,
            "root",
            name="parent-group",
            children=["grandchild"],
            status=TaskStatus.PENDING,
        )
        root = make_task("root", TaskType.GROUP, None, children=["child"], name="root-task")
        state = make_state({"root": root, "child": child, "grandchild": grandchild}, "root")

        # Keep parent but add a new grandchild (old one will be removed)
        planned = [
            TaskSpec(
                "parent-group",
                "GROUP",
                "Parent group",
                children=[TaskSpec("new-grandchild", "IMPLEMENTATION", "New impl")],
            )
        ]

        diff = compute_diff(state, "root", planned)

        # Old grandchild removed, new one added
        assert diff.remove_tasks == ["grandchild"]
        assert len(diff.add_tasks) == 1
        assert diff.add_tasks[0][0] == "child"  # added under child
        assert diff.add_tasks[0][1].name == "new-grandchild"

    def test_scope_task_not_found(self) -> None:
        """Non-existent scope task raises error."""
        root = make_task("root", TaskType.GROUP, None, children=[], name="root-task")
        state = make_state({"root": root}, "root")

        with pytest.raises(PlanTaskError, match="Scope task not found"):
            compute_diff(state, "nonexistent", [])

    def test_mixed_operations(self) -> None:
        """Diff correctly handles add, remove, and modify together."""
        keep = make_task(
            "keep", TaskType.EXPLORE, "root", name="keep-task", status=TaskStatus.PENDING
        )
        remove = make_task(
            "remove", TaskType.EXPLORE, "root", name="remove-task", status=TaskStatus.PENDING
        )
        modify = make_task(
            "modify",
            TaskType.EXPLORE,
            "root",
            name="modify-task",
            description="Old",
            status=TaskStatus.PENDING,
        )
        root = make_task(
            "root",
            TaskType.GROUP,
            None,
            children=["keep", "remove", "modify"],
            name="root-task",
        )
        state = make_state({"root": root, "keep": keep, "remove": remove, "modify": modify}, "root")

        planned = [
            TaskSpec("keep-task", "EXPLORE", "Task keep"),  # unchanged
            TaskSpec("modify-task", "EXPLORE", "New description"),  # modified
            TaskSpec("new-task", "DESIGN", "Brand new"),  # added
            # remove-task omitted -> removed
        ]

        diff = compute_diff(state, "root", planned)

        assert diff.remove_tasks == ["remove"]
        assert len(diff.add_tasks) == 1
        assert diff.add_tasks[0][1].name == "new-task"
        assert len(diff.modify_tasks) == 1
        assert diff.modify_tasks[0][0] == "modify"
