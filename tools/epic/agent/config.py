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
    permission_mode: str = "default"
    tools: Tools = Tools.NONE

    # Override working directory for the agent session.
    # When set, the SDK cwd is this path instead of project_root.
    # Used by docstore librarians to scope to .epic/docs/.
    cwd: Path | None = None

    # Text appended to the preset system prompt via the SDK's "append" key.
    # Used to override specific preset behaviors (e.g., absolute path instructions).
    # Ignored when system_prompt_custom is set.
    system_prompt_append: str | None = None

    # Full custom system prompt replacing the claude_code preset entirely.
    # Avoids gitStatus injection that exposes .epic/ paths to agents.
    # When set, system_prompt_append is ignored.
    system_prompt_custom: str | None = None

    # Document access scope. Controls which document tools are added.
    # DocumentStoreReader: search only. DocumentStoreWriter: search + record.
    doc_scope: DocumentScope | None = None

    # Pydantic model class for structured output validation, or None for text output
    output_model: type[BaseModel] | None = None

    # SDK can_use_tool callback for command filtering (set by query() when EXECUTE flag is on)
    can_use_tool: Callable[[str, dict[str, Any], Any], Awaitable[Any]] | None = None

    # DocumentStore instance for document tool MCP server (set via factory)
    document_store: DocumentStore | None = field(default=None, repr=False)

    # Base config directory for per-session isolation. Each _connect() creates
    # a unique subdirectory under base/sessions/ and sets CLAUDE_CONFIG_DIR there.
    config_dir_base: Path | None = None

    # Environment variables to pass to Claude SDK (excluding CLAUDE_CONFIG_DIR,
    # which is set per-session in _connect())
    env: dict[str, str] = field(default_factory=dict)

    # Built-in tool names to exclude from the resolved tools list.
    # Used to remove individual tools from a Tools flag group (e.g., Glob from READ).
    exclude_builtins: frozenset[str] = field(default_factory=frozenset)

    # Retry configuration
    max_retries: int = 3
    initial_retry_delay: float = 1.0  # seconds
    max_retry_delay: float = 30.0  # seconds
    retry_multiplier: float = 2.0

    def with_overrides(self, **overrides: Any) -> AgentConfig:
        """Create new config with overrides applied."""
        return replace(self, **overrides)
