"""AgentContext - bundles shared dependencies for agent operations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..document_store import DocumentStore
    from ..verification import VerificationConfig
    from .factory import AgentConfigFactory
    from .pool import AgentPool


@dataclass
class AgentContext:
    """Bundles shared dependencies for agent operations.

    Separates concerns:
    - config_factory: Creates AgentConfig instances for queries
    - document_store: Provides document storage operations
    - verification: Configuration for build/lint/test commands
    - pool: Pre-spawned SDK client pool (auto-created)

    This is instantiated once in main() and passed to components that need it.
    """

    config_factory: AgentConfigFactory
    document_store: DocumentStore
    verification: VerificationConfig
    pool: AgentPool = field(init=False)

    def __post_init__(self) -> None:
        from .pool import AgentPool

        self.pool = AgentPool(self.config_factory.events)
