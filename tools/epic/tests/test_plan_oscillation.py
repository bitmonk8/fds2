"""Tests for plan task oscillation detection.

Tests the pure-logic oscillation detection functions without running actual AI agents.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from epic.constants import OSCILLATION_WINDOW
from epic.state import Task, TaskStatus, TaskType
from epic.tasks.plan import PlanTask

from .conftest import make_state, make_task


def create_plan_task_for_testing(
    replan_history: list[dict[str, Any]] | None = None,
) -> PlanTask:
    """Create a minimal PlanTask for testing oscillation detection.

    Uses mocked dependencies since we only need the pure-logic methods.
    """
    # Create minimal state and task
    root = make_task("root", TaskType.GROUP, None, ["plan"], name="root")
    plan = Task(
        id="plan-task",
        type=TaskType.PLAN,
        name="plan-test",
        description="Test plan",
        status=TaskStatus.PENDING,
        parent_id="root",
        children=[],
        verification_criteria=[],
        documents_produced=False,
        replan_history=replan_history or [],
    )
    state = make_state({"root": root, "plan-task": plan}, "root")

    # Create mock dependencies
    mock_agent_factory = MagicMock()
    mock_emitter = MagicMock()

    return PlanTask(
        state=state,
        task=plan,
        project_root=Path("/tmp"),
        agent_factory=mock_agent_factory,
        emitter=mock_emitter,
    )


class TestPlanSignature:
    """Tests for _plan_signature method."""

    def test_empty_planned_children(self) -> None:
        """Empty planned_children produce consistent signature."""
        plan_task = create_plan_task_for_testing()
        output: dict[str, Any] = {"planned_children": []}

        sig = plan_task._plan_signature(output)

        assert sig == "plan:[]"

    def test_planned_children_signature(self) -> None:
        """planned_children are included in signature."""
        plan_task = create_plan_task_for_testing()
        output: dict[str, Any] = {
            "planned_children": [
                {
                    "name": "impl-feature",
                    "type": "IMPLEMENTATION",
                    "description": "Implement feature X",
                },
                {"name": "explore-code", "type": "EXPLORE", "description": "Explore codebase"},
            ]
        }

        sig = plan_task._plan_signature(output)

        assert "impl-feature" in sig
        assert "explore-code" in sig
        assert "IMPLEMENTATION" in sig
        assert "EXPLORE" in sig

    def test_nested_children_in_signature(self) -> None:
        """Nested children are included in signature."""
        plan_task = create_plan_task_for_testing()
        output: dict[str, Any] = {
            "planned_children": [
                {
                    "name": "group-task",
                    "type": "GROUP",
                    "description": "A group",
                    "children": [
                        {
                            "name": "child-task",
                            "type": "IMPLEMENTATION",
                            "description": "Child task",
                        },
                    ],
                },
            ]
        }

        sig = plan_task._plan_signature(output)

        assert "group-task" in sig
        assert "child-task" in sig

    def test_signature_sorted_for_consistency(self) -> None:
        """Signature is sorted for consistent comparison."""
        plan_task = create_plan_task_for_testing()

        # Order 1
        output1: dict[str, Any] = {
            "planned_children": [
                {"name": "task-b", "type": "EXPLORE", "description": "B"},
                {"name": "task-a", "type": "DESIGN", "description": "A"},
            ]
        }

        # Order 2 (reversed)
        output2: dict[str, Any] = {
            "planned_children": [
                {"name": "task-a", "type": "DESIGN", "description": "A"},
                {"name": "task-b", "type": "EXPLORE", "description": "B"},
            ]
        }

        sig1 = plan_task._plan_signature(output1)
        sig2 = plan_task._plan_signature(output2)

        assert sig1 == sig2

    def test_long_description_truncated(self) -> None:
        """Long descriptions are truncated in signature."""
        plan_task = create_plan_task_for_testing()
        long_desc = "x" * 100
        output: dict[str, Any] = {
            "planned_children": [{"name": "test-task", "type": "TEST", "description": long_desc}]
        }

        sig = plan_task._plan_signature(output)

        # Should contain first 50 chars only
        assert "x" * 50 in sig
        assert "x" * 51 not in sig


class TestOutputsSimilar:
    """Tests for _outputs_similar method."""

    def test_identical_outputs_are_similar(self) -> None:
        """Identical outputs are detected as similar."""
        plan_task = create_plan_task_for_testing()
        output: dict[str, Any] = {
            "planned_children": [{"name": "test-task", "type": "IMPL", "description": "Test"}]
        }

        assert plan_task._outputs_similar(output, output) is True

    def test_different_outputs_are_not_similar(self) -> None:
        """Different outputs are not similar."""
        plan_task = create_plan_task_for_testing()
        output1: dict[str, Any] = {
            "planned_children": [{"name": "test-task", "type": "IMPL", "description": "Test"}]
        }
        output2: dict[str, Any] = {
            "planned_children": [{"name": "test-task", "type": "IMPL", "description": "Different"}]
        }

        assert plan_task._outputs_similar(output1, output2) is False

    def test_same_content_different_order_similar(self) -> None:
        """Same content in different order is detected as similar."""
        plan_task = create_plan_task_for_testing()
        output1: dict[str, Any] = {
            "planned_children": [
                {"name": "task-a", "type": "IMPL", "description": "A"},
                {"name": "task-b", "type": "IMPL", "description": "B"},
                {"name": "task-c", "type": "IMPL", "description": "C"},
            ]
        }
        output2: dict[str, Any] = {
            "planned_children": [
                {"name": "task-c", "type": "IMPL", "description": "C"},
                {"name": "task-a", "type": "IMPL", "description": "A"},
                {"name": "task-b", "type": "IMPL", "description": "B"},
            ]
        }

        assert plan_task._outputs_similar(output1, output2) is True


class TestIsOscillating:
    """Tests for _is_oscillating method."""

    def test_no_history_not_oscillating(self) -> None:
        """Empty history doesn't trigger oscillation."""
        plan_task = create_plan_task_for_testing(replan_history=[])
        current: dict[str, Any] = {"planned_children": []}

        assert plan_task._is_oscillating(current) is False

    def test_insufficient_history_not_oscillating(self) -> None:
        """Less than OSCILLATION_WINDOW history doesn't trigger."""
        # Need OSCILLATION_WINDOW - 1 history items (less than required)
        history: list[dict[str, Any]] = [
            {"planned_children": []} for _ in range(OSCILLATION_WINDOW - 1)
        ]
        plan_task = create_plan_task_for_testing(replan_history=history)
        current: dict[str, Any] = {"planned_children": []}

        assert plan_task._is_oscillating(current) is False

    def test_identical_plans_triggers_oscillation(self) -> None:
        """OSCILLATION_WINDOW identical plans triggers oscillation."""
        same_output: dict[str, Any] = {
            "planned_children": [{"name": "same-task", "type": "IMPL", "description": "Same task"}]
        }
        history = [same_output for _ in range(OSCILLATION_WINDOW)]
        plan_task = create_plan_task_for_testing(replan_history=history)

        assert plan_task._is_oscillating(same_output) is True

    def test_different_recent_plan_no_oscillation(self) -> None:
        """Different plan in recent history prevents oscillation."""
        same_output: dict[str, Any] = {
            "planned_children": [{"name": "same-task", "type": "IMPL", "description": "Same"}]
        }
        different_output: dict[str, Any] = {
            "planned_children": [{"name": "diff-task", "type": "IMPL", "description": "Different"}]
        }

        # History: [same, different, same] - middle one breaks the sequence
        history = [same_output, different_output, same_output]
        plan_task = create_plan_task_for_testing(replan_history=history)

        # Current matches some but not all recent
        assert plan_task._is_oscillating(same_output) is False

    def test_only_checks_recent_window(self) -> None:
        """Only the most recent OSCILLATION_WINDOW plans are checked."""
        old_output: dict[str, Any] = {
            "planned_children": [{"name": "old-task", "type": "OLD", "description": "Old task"}]
        }
        current_output: dict[str, Any] = {
            "planned_children": [{"name": "new-task", "type": "NEW", "description": "New task"}]
        }

        # Long history with old patterns, but recent ones match current
        history = [old_output] * 5 + [current_output] * OSCILLATION_WINDOW
        plan_task = create_plan_task_for_testing(replan_history=history)

        # Should oscillate because recent OSCILLATION_WINDOW all match
        assert plan_task._is_oscillating(current_output) is True

    def test_oscillation_window_constant(self) -> None:
        """OSCILLATION_WINDOW constant is documented value."""
        # This test ensures the constant matches expected value (documented as 3)
        assert OSCILLATION_WINDOW == 3
