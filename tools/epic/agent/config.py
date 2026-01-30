"""Configuration for agent instances."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from .events import AgentEvents
from .metrics import AgentMetrics


@dataclass
class AgentConfig:
    """Configuration for agent instances."""

    project_root: Path
    metrics: AgentMetrics
    events: AgentEvents
    model: str | None = None
    on_metrics_updated: Callable[[], None] | None = None

    # Additional configuration options
    permission_mode: str = "bypassPermissions"
    allowed_tools: list[str] | None = None
    mcp_servers: dict[str, dict] | None = None
    two_query: bool = True  # True: separate extraction query, False: output_format on primary

    # Structured output configuration
    # Format: {"type": "json_schema", "schema": {...}} or None for text output
    output_format: dict | None = None

    # Retry configuration
    max_retries: int = 3
    initial_retry_delay: float = 1.0  # seconds
    max_retry_delay: float = 30.0  # seconds
    retry_multiplier: float = 2.0

    def with_overrides(self, **overrides) -> "AgentConfig":
        """Create new config with overrides applied."""
        return replace(self, **overrides)
