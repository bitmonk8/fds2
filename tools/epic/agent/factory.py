"""Factory for building AgentConfig instances with shared defaults."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from .config import AgentConfig
from .events import AgentEvents
from .metrics import AgentMetrics
from .tools import Tools

if TYPE_CHECKING:
    from ..document_store import DocumentScope, DocumentStore


class AgentConfigFactory:
    """Builds AgentConfig instances with shared defaults.

    Holds project-wide configuration (project root, metrics, events) and
    produces per-call AgentConfig instances with optional overrides.

    Example:
        from epic.agent import AgentConfigFactory, AgentContext, query
        from epic.schemas import FindingsOutput

        factory = AgentConfigFactory(
            project_root=Path("/project"),
            metrics=AgentMetrics(),
            events=AgentEvents(),
        )
        context = AgentContext(config_factory=factory, document_store=store)

        findings = await query(
            context,
            "Analyze the codebase",
            output_model=FindingsOutput,
        )
    """

    def __init__(
        self,
        project_root: Path,
        metrics: AgentMetrics,
        events: AgentEvents,
        default_model: str | None = None,
        default_permission_mode: str = "default",
        on_metrics_updated: Callable[[], None] | None = None,
        config_dir: Path | None = None,
    ):
        """Initialize factory with default configuration.

        Args:
            project_root: Project working directory
            metrics: Shared metrics instance for all agents
            events: Shared event emitter for all agents
            default_model: Default Claude model to use
            default_permission_mode: Default permission mode
            on_metrics_updated: Callback invoked after each agent query completes
            config_dir: Isolated Claude config directory for session logs.
                       If provided, sets CLAUDE_CONFIG_DIR env var for all agents.
        """
        env: dict[str, str] = {}
        if config_dir is not None:
            env["CLAUDE_CONFIG_DIR"] = str(config_dir)

        self._default_config = AgentConfig(
            project_root=project_root,
            metrics=metrics,
            events=events,
            model=default_model,
            permission_mode=default_permission_mode,
            on_metrics_updated=on_metrics_updated,
            env=env,
        )

    @property
    def metrics(self) -> AgentMetrics:
        """Get the shared metrics instance."""
        return self._default_config.metrics

    @property
    def events(self) -> AgentEvents:
        """Get the shared events instance."""
        return self._default_config.events

    def configure_for_state(
        self,
        metrics: AgentMetrics,
        on_metrics_updated: Callable[[], None] | None = None,
    ) -> None:
        """Configure factory for a specific state.

        Used after loading/creating state to bind the factory to state's metrics
        and set up the persistence callback.

        Args:
            metrics: The state's AgentMetrics instance
            on_metrics_updated: Callback invoked after each agent query (typically saves state)
        """
        self._default_config = AgentConfig(
            project_root=self._default_config.project_root,
            metrics=metrics,
            events=self._default_config.events,
            model=self._default_config.model,
            permission_mode=self._default_config.permission_mode,
            on_metrics_updated=on_metrics_updated,
            env=self._default_config.env,
        )

    def create_config(
        self,
        *,
        output_model: type[BaseModel],
        model: str | None = None,
        permission_mode: str | None = None,
        tools: Tools = Tools.NONE,
        doc_scope: DocumentScope | None = None,
        document_store: DocumentStore | None = None,
        cwd: Path | None = None,
        system_prompt_append: str | None = None,
        system_prompt_custom: str | None = None,
    ) -> AgentConfig:
        """Build an AgentConfig with optional overrides applied to defaults.

        Args:
            output_model: Pydantic model class for structured output (required).
            model: Override default model. Accepts shorthand ("sonnet", "opus", "haiku")
                   or full model ID.
            permission_mode: Override permission mode
            tools: Tool access flags (default: NONE — no tools)
            doc_scope: Document access scope from context manager
            document_store: Document store for document MCP server
            cwd: Override working directory (defaults to project_root)
            system_prompt_append: Text appended to the preset system prompt
            system_prompt_custom: Full custom system prompt replacing the preset

        Returns:
            Configured AgentConfig ready for query()
        """
        overrides: dict[str, Any] = {"output_model": output_model, "tools": tools}
        if model is not None:
            overrides["model"] = model
        if permission_mode is not None:
            overrides["permission_mode"] = permission_mode
        if doc_scope is not None:
            overrides["doc_scope"] = doc_scope
        if document_store is not None:
            overrides["document_store"] = document_store
        if cwd is not None:
            overrides["cwd"] = cwd
        if system_prompt_append is not None:
            overrides["system_prompt_append"] = system_prompt_append
        if system_prompt_custom is not None:
            overrides["system_prompt_custom"] = system_prompt_custom

        return self._default_config.with_overrides(**overrides)
