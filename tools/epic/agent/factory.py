"""Factory for building AgentConfig instances with shared defaults."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .config import AgentConfig
from .events import AgentEvents
from .metrics import AgentMetrics
from .tools import Tools


class AgentConfigFactory:
    """Builds AgentConfig instances with shared defaults.

    Holds project-wide configuration (project root, metrics, events) and
    produces per-call AgentConfig instances with optional overrides.

    Example:
        from epic.agent import AgentConfigFactory, query
        from epic.schemas import FindingsOutput

        factory = AgentConfigFactory(
            project_root=Path("/project"),
            metrics=AgentMetrics(),
            events=AgentEvents(),
        )

        findings = await query(
            factory,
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
        default_permission_mode: str = "bypassPermissions",
        on_metrics_updated: "Callable[[], None] | None" = None,
    ):
        """Initialize factory with default configuration.

        Args:
            project_root: Project working directory
            metrics: Shared metrics instance for all agents
            events: Shared event emitter for all agents
            default_model: Default Claude model to use
            default_permission_mode: Default permission mode
            on_metrics_updated: Callback invoked after each agent query completes
        """
        self._default_config = AgentConfig(
            project_root=project_root,
            metrics=metrics,
            events=events,
            model=default_model,
            permission_mode=default_permission_mode,
            on_metrics_updated=on_metrics_updated,
        )

    @property
    def metrics(self) -> AgentMetrics:
        """Get the shared metrics instance."""
        return self._default_config.metrics

    def configure_for_state(
        self,
        metrics: AgentMetrics,
        on_metrics_updated: "Callable[[], None] | None" = None,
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
        )

    def create_config(
        self,
        *,
        output_model: type[BaseModel],
        model: str | None = None,
        permission_mode: str | None = None,
        tools: Tools = Tools.NONE,
    ) -> AgentConfig:
        """Build an AgentConfig with optional overrides applied to defaults.

        Args:
            output_model: Pydantic model class for structured output (required).
            model: Override default model. Accepts shorthand ("sonnet", "opus", "haiku")
                   or full model ID.
            permission_mode: Override permission mode
            tools: Tool access flags (default: NONE — no tools)

        Returns:
            Configured AgentConfig ready for query()
        """
        overrides: dict[str, Any] = {"output_model": output_model, "tools": tools}
        if model is not None:
            overrides["model"] = model
        if permission_mode is not None:
            overrides["permission_mode"] = permission_mode

        return self._default_config.with_overrides(**overrides)
