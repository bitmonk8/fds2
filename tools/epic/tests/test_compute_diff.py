"""Tests for plan parsing in plan.py."""

from __future__ import annotations

from typing import Any

from epic.tasks.plan import (
    TaskSpec,
    parse_planned_children,
)


class TestParsePlannedChildren:
    """Tests for parse_planned_children function."""

    def test_empty_list(self) -> None:
        """Empty input produces empty output."""
        result = parse_planned_children([])
        assert result == []

    def test_single_task(self) -> None:
        """Single task is parsed correctly."""
        raw: list[dict[str, Any]] = [
            {
                "name": "research-code",
                "type": "RESEARCH",
                "description": "Research the codebase",
                "verification_criteria": ["Files found"],
            }
        ]

        result = parse_planned_children(raw)

        assert len(result) == 1
        assert result[0].name == "research-code"
        assert result[0].type == "RESEARCH"
        assert result[0].description == "Research the codebase"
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
        raw: list[dict[str, Any]] = [{"name": "task", "type": "RESEARCH", "description": "Test"}]

        result = parse_planned_children(raw)

        assert result[0].verification_criteria == []
        assert result[0].children == []


class TestTaskSpec:
    """Tests for TaskSpec dataclass."""

    def test_task_spec_defaults(self) -> None:
        """TaskSpec has correct defaults."""
        spec = TaskSpec("test", "RESEARCH", "Test description")
        assert spec.name == "test"
        assert spec.type == "RESEARCH"
        assert spec.description == "Test description"
        assert spec.verification_criteria == []
        assert spec.children == []

    def test_task_spec_with_children(self) -> None:
        """TaskSpec can have children."""
        child = TaskSpec("child", "IMPLEMENTATION", "Child task")
        parent = TaskSpec(
            "parent",
            "GROUP",
            "Parent group",
            verification_criteria=["Criteria 1"],
            children=[child],
        )

        assert parent.name == "parent"
        assert len(parent.children) == 1
        assert parent.children[0].name == "child"
        assert parent.verification_criteria == ["Criteria 1"]
