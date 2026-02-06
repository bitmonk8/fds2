"""Configuration for agent instances."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from .events import AgentEvents
from .metrics import AgentMetrics
from .tools import Tools

if TYPE_CHECKING:
    from ..document_store import DocumentScope, DocumentStore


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

    # Document access scope. Controls which document tools are added.
    # DocumentStoreReader: search only. DocumentStoreWriter: search + record.
    doc_scope: DocumentScope | None = None

    # Pydantic model class for structured output validation, or None for text output
    output_model: type[BaseModel] | None = None

    # SDK can_use_tool callback for command filtering (set by query() when EXECUTE flag is on)
    can_use_tool: Callable[[str, dict[str, Any], Any], Awaitable[Any]] | None = None

    # DocumentStore instance for document tool MCP server (set via factory)
    document_store: DocumentStore | None = field(default=None, repr=False)

    # Environment variables to pass to Claude SDK (e.g., CLAUDE_CONFIG_DIR for session isolation)
    env: dict[str, str] = field(default_factory=dict)

    # Retry configuration
    max_retries: int = 3
    initial_retry_delay: float = 1.0  # seconds
    max_retry_delay: float = 30.0  # seconds
    retry_multiplier: float = 2.0

    def with_overrides(self, **overrides: Any) -> AgentConfig:
        """Create new config with overrides applied."""
        return replace(self, **overrides)
