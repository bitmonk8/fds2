"""Agent module - replaces ClaudeClient with modular architecture.

Public API:
    Agent - Conversation wrapper around ClaudeSDKClient
    AgentFactory - Creates agents with configuration
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    AgentEvents - Event delegation
"""

from .metrics import AgentMetrics
from .events import AgentEvents
from .config import AgentConfig
from .agent import Agent, AgentFatalError
from .factory import AgentFactory

__all__ = [
    "Agent",
    "AgentFatalError",
    "AgentFactory",
    "AgentConfig",
    "AgentMetrics",
    "AgentEvents",
]
