"""Configuration for agent instances."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .events import AgentEvents
from .metrics import AgentMetrics
from .tools import Tools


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
    tools: Tools = Tools.NONE

    # Pydantic model class for structured output validation, or None for text output
    output_model: type[BaseModel] | None = None

    # SDK can_use_tool callback for command filtering (set by query() when EXECUTE flag is on)
    can_use_tool: Callable[[str, dict[str, Any], Any], Awaitable[Any]] | None = None

    # Retry configuration
    max_retries: int = 3
    initial_retry_delay: float = 1.0  # seconds
    max_retry_delay: float = 30.0  # seconds
    retry_multiplier: float = 2.0

    def with_overrides(self, **overrides) -> "AgentConfig":
        """Create new config with overrides applied."""
        return replace(self, **overrides)
