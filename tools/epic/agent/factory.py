"""Factory for creating Agent instances."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..model_config import MODEL_MAP, resolve_model
from .agent import Agent
from .config import AgentConfig
from .events import AgentEvents
from .metrics import AgentMetrics


class AgentFactory:
    """Factory for creating Agent instances with dependency injection.

    Example:
        # Setup factory with defaults
        metrics = AgentMetrics()
        events = LoggingEmitter()
        factory = AgentFactory(
            project_root=Path("/project"),
            metrics=metrics,
            events=events,
            default_model="claude-sonnet-4-5-20250929",
        )

        # Create agents with output_format for structured responses
        from epic.schemas import FindingsOutput, get_output_format

        async with factory.create_agent(
            output_format=get_output_format(FindingsOutput),
        ) as agent:
            result = await agent.query("Analyze the codebase")
            # result is dict matching FindingsOutput schema
    """

    def __init__(
        self,
        project_root: Path,
        metrics: AgentMetrics,
        events: AgentEvents,
        default_model: str | None = None,
        default_permission_mode: str = "bypassPermissions",
        default_allowed_tools: list[str] | None = None,
        on_metrics_updated: "Callable[[], None] | None" = None,
    ):
        """Initialize factory with default configuration.

        Args:
            project_root: Project working directory
            metrics: Shared metrics instance for all agents
            events: Shared event emitter for all agents
            default_model: Default Claude model to use
            default_permission_mode: Default permission mode
            default_allowed_tools: Default allowed tools list
            on_metrics_updated: Callback invoked after each agent query completes
        """
        self._default_config = AgentConfig(
            project_root=project_root,
            metrics=metrics,
            events=events,
            model=default_model,
            permission_mode=default_permission_mode,
            allowed_tools=default_allowed_tools,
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
            allowed_tools=self._default_config.allowed_tools,
            on_metrics_updated=on_metrics_updated,
        )

    def create_agent(
        self,
        model: str | None = None,
        permission_mode: str | None = None,
        allowed_tools: list[str] | None = None,
        mcp_servers: dict[str, dict] | None = None,
        max_turns: int | None = None,
        system_prompt: str | None = None,
        output_format: dict | None = None,
    ) -> Agent:
        """Create a new Agent instance with optional config overrides.

        Args:
            model: Override default model. Accepts shorthand ("sonnet", "opus", "haiku")
                   or full model ID.
            permission_mode: Override permission mode
            allowed_tools: Override allowed tools
            mcp_servers: MCP server configurations (e.g., {"server-name": {"command": "...", "args": [...]}})
            max_turns: Override max turns
            system_prompt: Override system prompt
            output_format: Structured output format (e.g., {"type": "json_schema", "schema": {...}})

        Returns:
            Agent instance ready for use with async context manager
        """
        # Build config with overrides
        overrides: dict[str, Any] = {}
        if model is not None:
            # Resolve shorthand model names to full model IDs
            resolved_model = resolve_model(model) if model in MODEL_MAP else model
            overrides["model"] = resolved_model
        if permission_mode is not None:
            overrides["permission_mode"] = permission_mode
        if allowed_tools is not None:
            overrides["allowed_tools"] = allowed_tools
        if mcp_servers is not None:
            overrides["mcp_servers"] = mcp_servers
        if max_turns is not None:
            overrides["max_turns"] = max_turns
        if system_prompt is not None:
            overrides["system_prompt"] = system_prompt
        if output_format is not None:
            overrides["output_format"] = output_format

        config = self._default_config.with_overrides(**overrides)

        return Agent(config)
