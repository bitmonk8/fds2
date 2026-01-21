"""Agent module - replaces ClaudeClient with modular architecture.

Public API:
    Agent - Conversation wrapper around ClaudeSDKClient
    AgentFactory - Creates agents with configuration
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    AgentEvents - Event delegation
"""

from epic.agent.metrics import AgentMetrics
from epic.agent.events import AgentEvents
from epic.agent.config import AgentConfig
from epic.agent.agent import Agent, AgentFatalError
from epic.agent.factory import AgentFactory

__all__ = [
    "Agent",
    "AgentFatalError",
    "AgentFactory",
    "AgentConfig",
    "AgentMetrics",
    "AgentEvents",
]
