"""Agent module - query functions with config factory.

Public API:
    query - Two-query function for queries with tools/side effects
    simple_query - Single-query function for cheap analytical queries
    AgentConfigFactory - Builds AgentConfig with shared defaults
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    AgentEvents - Event delegation
"""

from .agent import AgentFatalError, query, simple_query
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
    "simple_query",
]
