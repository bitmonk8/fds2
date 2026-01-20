"""Metrics tracking for agent invocations."""

from dataclasses import dataclass
from typing import Any


@dataclass
class TokenMetrics:
    """Token usage statistics."""

    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0

    def add(self, input_t: int, output_t: int, cached_t: int) -> None:
        """Add tokens from a response."""
        self.input_tokens += input_t
        self.output_tokens += output_t
        self.cached_tokens += cached_t

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TokenMetrics":
        """Deserialize from dict."""
        return cls(
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            cached_tokens=data.get("cached_tokens", 0),
        )


class AgentMetrics:
    """Metrics aggregation for agent invocations."""

    def __init__(
        self,
        tokens: TokenMetrics | None = None,
        session_count: int = 0,
        total_cost_usd: float = 0.0,
    ):
        self.tokens = tokens or TokenMetrics()
        self.session_count = session_count
        self.total_cost_usd = total_cost_usd

    def record_invocation(
        self,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        cost_usd: float,
    ) -> None:
        """Record metrics from a single invocation."""
        self.tokens.add(input_tokens, output_tokens, cached_tokens)
        self.session_count += 1
        self.total_cost_usd += cost_usd

    def get_summary(self) -> dict[str, Any]:
        """Get metrics summary for reporting."""
        return {
            "input_tokens": self.tokens.input_tokens,
            "output_tokens": self.tokens.output_tokens,
            "cached_tokens": self.tokens.cached_tokens,
            "session_count": self.session_count,
            "total_cost_usd": self.total_cost_usd,
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict for persistence."""
        return {
            "tokens": self.tokens.to_dict(),
            "session_count": self.session_count,
            "total_cost_usd": self.total_cost_usd,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentMetrics":
        """Deserialize from dict."""
        tokens_data = data.get("tokens", {})
        return cls(
            tokens=TokenMetrics.from_dict(tokens_data),
            session_count=data.get("session_count", 0),
            total_cost_usd=data.get("total_cost_usd", 0.0),
        )
