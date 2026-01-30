"""Agent module - one-shot query function with config factory.

Public API:
    query - One-shot query function (connect, query, extract, disconnect)
    AgentConfigFactory - Builds AgentConfig with shared defaults
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    AgentEvents - Event delegation
"""

from .agent import AgentFatalError, query
from .config import AgentConfig
from .events import AgentEvents
from .factory import AgentConfigFactory
from .metrics import AgentMetrics

__all__ = [
    "AgentConfig",
    "AgentConfigFactory",
    "AgentEvents",
    "AgentFatalError",
    "AgentMetrics",
    "query",
]
