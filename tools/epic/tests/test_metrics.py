"""Tests for agent metrics tracking."""

from __future__ import annotations

import pytest

from epic.agent.metrics import AgentMetrics, ModelMetrics


class TestModelMetrics:
    """Tests for ModelMetrics."""

    def test_model_metrics_defaults(self) -> None:
        """Fresh ModelMetrics has zero values."""
        metrics = ModelMetrics()

        assert metrics.sessions == 0
        assert metrics.input_tokens == 0
        assert metrics.output_tokens == 0
        assert metrics.cached_tokens == 0
        assert metrics.cost_usd == 0.0

    def test_model_metrics_serialization(self) -> None:
        """ModelMetrics round-trips through dict."""
        metrics = ModelMetrics(
            sessions=5,
            input_tokens=1000,
            output_tokens=500,
            cached_tokens=200,
            cost_usd=0.05,
        )

        restored = ModelMetrics.from_dict(metrics.to_dict())

        assert restored.sessions == 5
        assert restored.input_tokens == 1000
        assert restored.output_tokens == 500
        assert restored.cached_tokens == 200
        assert restored.cost_usd == pytest.approx(0.05)

    def test_model_metrics_from_empty_dict(self) -> None:
        """ModelMetrics from empty dict has defaults."""
        metrics = ModelMetrics.from_dict({})

        assert metrics.sessions == 0
        assert metrics.input_tokens == 0
        assert metrics.output_tokens == 0
        assert metrics.cached_tokens == 0
        assert metrics.cost_usd == 0.0

    def test_model_metrics_from_partial_dict(self) -> None:
        """ModelMetrics from partial dict fills defaults."""
        metrics = ModelMetrics.from_dict({"sessions": 3, "input_tokens": 500})

        assert metrics.sessions == 3
        assert metrics.input_tokens == 500
        assert metrics.output_tokens == 0
        assert metrics.cached_tokens == 0
        assert metrics.cost_usd == 0.0


class TestAgentMetrics:
    """Tests for AgentMetrics."""

    def test_agent_metrics_defaults(self) -> None:
        """Fresh AgentMetrics has zero totals."""
        metrics = AgentMetrics()

        assert metrics.total_sessions == 0
        assert metrics.total_input_tokens == 0
        assert metrics.total_output_tokens == 0
        assert metrics.total_cached_tokens == 0
        assert metrics.total_cost_usd == 0.0

    def test_record_invocation_accumulates(self) -> None:
        """Tokens and costs accumulate correctly."""
        metrics = AgentMetrics()

        metrics.record_invocation("sonnet", 100, 50, 10, 0.001)
        metrics.record_invocation("sonnet", 200, 100, 20, 0.002)

        assert metrics.sonnet.input_tokens == 300
        assert metrics.sonnet.output_tokens == 150
        assert metrics.sonnet.cached_tokens == 30
        assert metrics.sonnet.sessions == 2
        assert metrics.sonnet.cost_usd == pytest.approx(0.003)

    def test_record_invocation_by_model_family(self) -> None:
        """Invocations are tracked by model family."""
        metrics = AgentMetrics()

        metrics.record_invocation("haiku", 100, 50, 0, 0.0001)
        metrics.record_invocation("sonnet", 100, 50, 0, 0.001)
        metrics.record_invocation("opus", 100, 50, 0, 0.01)

        assert metrics.haiku.sessions == 1
        assert metrics.sonnet.sessions == 1
        assert metrics.opus.sessions == 1

    def test_total_cost_aggregates(self) -> None:
        """Cost aggregates across all model families."""
        metrics = AgentMetrics()

        metrics.record_invocation("haiku", 100, 50, 0, 0.0001)
        metrics.record_invocation("sonnet", 100, 50, 0, 0.001)
        metrics.record_invocation("opus", 100, 50, 0, 0.01)

        assert metrics.total_cost_usd == pytest.approx(0.0111)
        assert metrics.total_sessions == 3

    def test_total_tokens(self) -> None:
        """Token totals aggregate across all model families."""
        metrics = AgentMetrics()

        metrics.record_invocation("haiku", 100, 50, 10, 0.0)
        metrics.record_invocation("sonnet", 200, 100, 20, 0.0)
        metrics.record_invocation("opus", 300, 150, 30, 0.0)

        assert metrics.total_input_tokens == 600
        assert metrics.total_output_tokens == 300
        assert metrics.total_cached_tokens == 60

    def test_agent_metrics_serialization(self) -> None:
        """AgentMetrics round-trips through dict."""
        metrics = AgentMetrics()
        metrics.record_invocation("sonnet", 100, 50, 10, 0.001)
        metrics.record_invocation("opus", 200, 100, 20, 0.01)

        restored = AgentMetrics.from_dict(metrics.to_dict())

        assert restored.sonnet.input_tokens == 100
        assert restored.sonnet.sessions == 1
        assert restored.opus.input_tokens == 200
        assert restored.opus.sessions == 1
        assert restored.total_cost_usd == pytest.approx(0.011)

    def test_agent_metrics_from_empty_dict(self) -> None:
        """AgentMetrics from empty dict has zero values."""
        metrics = AgentMetrics.from_dict({})

        assert metrics.total_input_tokens == 0
        assert metrics.total_cost_usd == 0.0
        assert metrics.total_sessions == 0

    def test_get_summary(self) -> None:
        """get_summary returns correct aggregate data."""
        metrics = AgentMetrics()
        metrics.record_invocation("sonnet", 100, 50, 10, 0.001)
        metrics.record_invocation("haiku", 50, 25, 5, 0.0001)

        summary = metrics.get_summary()

        assert summary["input_tokens"] == 150
        assert summary["output_tokens"] == 75
        assert summary["cached_tokens"] == 15
        assert summary["session_count"] == 2
        assert summary["total_cost_usd"] == pytest.approx(0.0011)
