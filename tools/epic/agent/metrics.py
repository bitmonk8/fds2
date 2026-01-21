"""Metrics tracking for agent invocations."""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModelMetrics:
    """Per-model token and session metrics."""

    sessions: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict."""
        return {
            "sessions": self.sessions,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
            "cost_usd": self.cost_usd,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModelMetrics":
        """Deserialize from dict."""
        return cls(
            sessions=data.get("sessions", 0),
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            cached_tokens=data.get("cached_tokens", 0),
            cost_usd=data.get("cost_usd", 0.0),
        )


@dataclass
class AgentMetrics:
    """Metrics aggregation for agent invocations."""

    haiku: ModelMetrics = field(default_factory=ModelMetrics)
    sonnet: ModelMetrics = field(default_factory=ModelMetrics)
    opus: ModelMetrics = field(default_factory=ModelMetrics)

    # Known model IDs mapped to model family
    _MODEL_FAMILIES: dict[str, str] = {
        "claude-opus-4-5-20251101": "opus",
        "claude-sonnet-4-5-20250929": "sonnet",
        "claude-3-5-haiku-20241022": "haiku",
    }

    def _get_model_metrics(self, model: str) -> ModelMetrics:
        """Get metrics for model by explicit ID matching, with substring fallback."""
        # Exact match against known model IDs
        family = self._MODEL_FAMILIES.get(model)
        if family == "haiku":
            return self.haiku
        elif family == "opus":
            return self.opus
        elif family == "sonnet":
            return self.sonnet

        # Fallback: substring matching for unknown models
        model_lower = model.lower()
        if "haiku" in model_lower:
            return self.haiku
        elif "opus" in model_lower:
            return self.opus
        else:
            return self.sonnet

    def record_invocation(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        cost_usd: float,
    ) -> None:
        """Record invocation for specific model."""
        m = self._get_model_metrics(model)
        m.sessions += 1
        m.input_tokens += input_tokens
        m.output_tokens += output_tokens
        m.cached_tokens += cached_tokens
        m.cost_usd += cost_usd

    @property
    def total_sessions(self) -> int:
        """Total sessions across all models."""
        return self.haiku.sessions + self.sonnet.sessions + self.opus.sessions

    @property
    def total_input_tokens(self) -> int:
        """Total input tokens across all models."""
        return self.haiku.input_tokens + self.sonnet.input_tokens + self.opus.input_tokens

    @property
    def total_output_tokens(self) -> int:
        """Total output tokens across all models."""
        return self.haiku.output_tokens + self.sonnet.output_tokens + self.opus.output_tokens

    @property
    def total_cached_tokens(self) -> int:
        """Total cached tokens across all models."""
        return self.haiku.cached_tokens + self.sonnet.cached_tokens + self.opus.cached_tokens

    @property
    def total_cost_usd(self) -> float:
        """Total cost across all models."""
        return self.haiku.cost_usd + self.sonnet.cost_usd + self.opus.cost_usd

    def get_summary(self) -> dict[str, Any]:
        """Get metrics summary for reporting."""
        return {
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "cached_tokens": self.total_cached_tokens,
            "session_count": self.total_sessions,
            "total_cost_usd": self.total_cost_usd,
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict for persistence."""
        return {
            "haiku": self.haiku.to_dict(),
            "sonnet": self.sonnet.to_dict(),
            "opus": self.opus.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentMetrics":
        """Deserialize from dict."""
        return cls(
            haiku=ModelMetrics.from_dict(data.get("haiku", {})),
            sonnet=ModelMetrics.from_dict(data.get("sonnet", {})),
            opus=ModelMetrics.from_dict(data.get("opus", {})),
        )
