"""Agent module - query function with config factory.

Public API:
    query - Send a one-shot query and receive a validated Pydantic model
    AgentContext - Bundles shared dependencies (config_factory, document_store)
    AgentConfigFactory - Builds AgentConfig with shared defaults
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    AgentEvents - Event delegation
    Tools - Type-safe tool access flags
"""

from .agent import AgentFatalError, PermissionResultAllowModified, query
from .config import AgentConfig
from .context import AgentContext
from .events import AgentEvents
from .factory import AgentConfigFactory
from .metrics import AgentMetrics
from .tools import Tools

__all__ = [
    "AgentConfig",
    "AgentConfigFactory",
    "AgentContext",
    "AgentEvents",
    "AgentFatalError",
    "AgentMetrics",
    "PermissionResultAllowModified",
    "Tools",
    "query",
]
