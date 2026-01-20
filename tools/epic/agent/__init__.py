"""Agent module - replaces ClaudeClient with modular architecture.

Public API:
    Agent - Conversation wrapper around ClaudeSDKClient
    AgentFactory - Creates agents with configuration
    AgentConfig - Configuration dataclass
    AgentMetrics - Token/cost tracking
    TokenMetrics - Token usage statistics
    AgentEvents - Event delegation
"""

from tools.epic.agent.metrics import AgentMetrics, TokenMetrics
from tools.epic.agent.events import AgentEvents
from tools.epic.agent.config import AgentConfig
from tools.epic.agent.agent import Agent
from tools.epic.agent.factory import AgentFactory

__all__ = [
    "Agent",
    "AgentFactory",
    "AgentConfig",
    "AgentMetrics",
    "TokenMetrics",
    "AgentEvents",
]
