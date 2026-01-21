"""Agent module - replaces ClaudeClient with modular architecture.

Public API:
    Agent - Conversation wrapper around ClaudeSDKClient
    AgentFactory - Creates agents with configuration
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    AgentEvents - Event delegation
"""

from .agent import Agent, AgentFatalError
from .config import AgentConfig
from .events import AgentEvents
from .factory import AgentFactory
from .metrics import AgentMetrics

__all__ = [
    "Agent",
    "AgentConfig",
    "AgentEvents",
    "AgentFactory",
    "AgentFatalError",
    "AgentMetrics",
]
