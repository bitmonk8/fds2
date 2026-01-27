"""Tests for task model selection.

Verifies that each task type is configured to use the correct Claude model
as documented in the README.md model selection strategy.
"""

from __future__ import annotations


class TestDiscoveryTaskModels:
    """Tests for discovery task model configuration."""

    def test_explore_task_uses_sonnet(self) -> None:
        """EXPLORE tasks use Sonnet for efficient codebase navigation."""
        from epic.tasks.explore import ExploreTask

        assert ExploreTask.execute_model == "sonnet"
        assert ExploreTask.verification_model == "sonnet"

    def test_research_task_uses_sonnet(self) -> None:
        """RESEARCH tasks use Sonnet for quality external research, Haiku for verification."""
        from epic.tasks.research import ResearchTask

        assert ResearchTask.execute_model == "sonnet"
        assert ResearchTask.verification_model == "haiku"

    def test_design_task_uses_opus(self) -> None:
        """DESIGN tasks use Opus for strongest reasoning on architecture."""
        from epic.tasks.design import DesignTask

        assert DesignTask.execute_model == "opus"
        assert DesignTask.verification_model == "opus"


class TestPlanTaskModels:
    """Tests for plan task model configuration.

    PLAN tasks require Opus for critical planning decisions.
    Model configuration is hardcoded in plan.py rather than as class attributes.
    """

    def test_plan_task_model_documented(self) -> None:
        """PLAN tasks are documented to use Opus.

        NOTE: PlanTask doesn't use class attributes for model selection;
        it hardcodes "opus" in the execute() method. This test documents
        the expected behavior per README.md.
        """
        # The model is hardcoded in plan.py:
        # - Line 337: planner agent uses "opus"
        # - Line 204: verification uses "opus"
        # This test serves as documentation that Opus is expected.
        pass


class TestImplementationTaskModels:
    """Tests for implementation task model escalation.

    Implementation tasks use a multi-phase approach with model escalation:
    - Analysis: Sonnet
    - Implementation: Sonnet
    - Verification: Opus (for rigorous review)
    - Fix attempts: Sonnet (attempt 1), then Opus (attempts 2+)
    - Commit message: Haiku
    """

    def test_implementation_model_escalation_documented(self) -> None:
        """Implementation task model escalation is documented.

        NOTE: ImplementationTask uses inline model strings rather than class
        attributes due to its complex multi-phase escalation strategy.
        Models are selected per-phase in the execute() method.

        This test documents the expected escalation pattern per README.md:
        - Analysis phase: Sonnet
        - Implementation phase: Sonnet
        - Verification phase: Opus
        - Fix attempt 1: Sonnet
        - Fix attempts 2+: Opus
        - Commit message: Haiku
        """
        # The escalation logic is in implementation.py:
        # - Line 248: analysis uses "sonnet"
        # - Line 288: implementation uses "sonnet"
        # - Line 382: verification uses "opus"
        # - Line 432: fix uses "opus" if attempt > 1 else "sonnet"
        # - Line 490: commit uses "haiku"
        pass
