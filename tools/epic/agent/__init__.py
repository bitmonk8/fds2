"""Agent module - query functions with config factory.

Public API:
    query - Two-query function for queries with tools/side effects
    simple_query - Single-query function for cheap analytical queries
    AgentConfigFactory - Builds AgentConfig with shared defaults
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    AgentEvents - Event delegation
    Tools - Type-safe tool access flags
"""

from .agent import AgentFatalError, query, simple_query
from .config import AgentConfig
from .events import AgentEvents
from .factory import AgentConfigFactory
from .metrics import AgentMetrics
from .tools import Tools

__all__ = [
    "AgentConfig",
    "AgentConfigFactory",
    "AgentEvents",
    "AgentFatalError",
    "AgentMetrics",
    "Tools",
    "query",
    "simple_query",
]
