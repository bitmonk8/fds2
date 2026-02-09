"""Managed document collection with autonomous Haiku librarian (S4).

Replaces the per-task document system with a single, evolving document
collection at the epic root. A Haiku agent manages document placement,
structure, creation, merging, and restructuring autonomously.

Access patterns:
  - DocumentStoreReader: read-only access via query() and list_documents()
  - DocumentStoreWriter: read+write access, adds record() and maintain()

Create readers/writers by passing the DocumentStore to their constructors:
  reader = DocumentStoreReader(store)
  writer = DocumentStoreWriter(store, task_id)  # task_id required for changelog
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from claude_agent_sdk import (
    PermissionResultAllow,
    PermissionResultDeny,
    create_sdk_mcp_server,
    tool,
)
from pydantic import BaseModel

from .agent.tools import Tools
from .verification import VerificationConfig

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from .agent.context import AgentContext
    from .agent.factory import AgentConfigFactory

DOCS_DIR = ".epic/docs"
META_MD_PATH = Path(__file__).parent / "templates" / "META.md"


# ---------------------------------------------------------------------------
# Output models
# ---------------------------------------------------------------------------


class MutationResult(BaseModel):
    """Output model for record() Haiku call."""

    documents_modified: list[str]
    summary: str


class ChangelogDescription(BaseModel):
    """Output model for changelog generation Haiku call."""

    description: str


class QueryResult(BaseModel):
    """Output model for query() Haiku call."""

    extract: str
    sources: list[str]


class BootstrapResult(BaseModel):
    """Output model for bootstrap() Haiku call."""

    project_md_content: str
    requirements_md_content: str


class MaintenanceResult(BaseModel):
    """Output model for maintain() Haiku call."""

    actions_taken: list[str]
    documents_modified: list[str]
    summary: str


# ---------------------------------------------------------------------------
# DocumentStore
# ---------------------------------------------------------------------------


class DocumentStore:
    """Managed document collection with autonomous Haiku librarian.

    Access document operations through DocumentStoreReader or DocumentStoreWriter:
        reader = DocumentStoreReader(store)
        writer = DocumentStoreWriter(store, task_id)
    """

    def __init__(
        self,
        project_root: Path,
        config_factory: AgentConfigFactory,
        meta_md: str | None = None,
        verification: VerificationConfig | None = None,
    ) -> None:
        self._project_root = project_root
        self._config_factory = config_factory
        self._docs_dir = project_root / DOCS_DIR
        self._meta_md = meta_md if meta_md is not None else META_MD_PATH.read_text(encoding="utf-8")
        self._verification = (
            verification if verification is not None else VerificationConfig(steps=[])
        )
        self._context: AgentContext | None = None

    def _get_context(self) -> AgentContext:
        """Get or create AgentContext for internal queries.

        The context is created lazily with self as the document_store,
        allowing the store to make queries without circular dependency issues.
        """
        if self._context is None:
            from .agent.context import AgentContext

            self._context = AgentContext(
                config_factory=self._config_factory,
                document_store=self,
                verification=self._verification,
            )
        return self._context

    @property
    def docs_dir(self) -> Path:
        return self._docs_dir

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def bootstrap(self, requirements: str) -> None:
        """Initialize the document collection for a new epic.

        Creates PROJECT.md, REQUIREMENTS.md, and CHANGELOG.md.
        """
        from .agent.agent import query as agent_query

        self._docs_dir.mkdir(parents=True, exist_ok=True)

        result = await agent_query(
            self._get_context(),
            self._build_bootstrap_prompt(requirements),
            output_model=BootstrapResult,
            model="haiku",
        )

        (self._docs_dir / "PROJECT.md").write_text(result.project_md_content, encoding="utf-8")
        (self._docs_dir / "REQUIREMENTS.md").write_text(
            result.requirements_md_content, encoding="utf-8"
        )
        (self._docs_dir / "CHANGELOG.md").write_text(
            "# Changelog\n<!-- Append-only. Managed programmatically. Do not edit manually. -->\n",
            encoding="utf-8",
        )

    # ------------------------------------------------------------------
    # Path-scoping callback
    # ------------------------------------------------------------------

    def _make_docs_tool_filter(
        self, allow_write: bool
    ) -> Callable[
        [str, dict[str, Any], Any], Awaitable[PermissionResultAllow | PermissionResultDeny]
    ]:
        """Create a can_use_tool callback restricting access to .epic/docs/."""
        docs_dir = self._docs_dir.resolve()
        events = self._config_factory.events

        def _emit_rejection(
            tool_name: str, tool_input: dict[str, Any], reason: str
        ) -> PermissionResultDeny:
            events.tool_rejected(tool_name, tool_input, reason, "document_scope")
            return PermissionResultDeny(message=reason)

        async def _filter(
            tool_name: str, tool_input: dict[str, Any], _context: Any
        ) -> PermissionResultAllow | PermissionResultDeny:
            if tool_name in ("Read", "Glob", "Grep"):
                path = tool_input.get("file_path", "") or tool_input.get("path", "")
                if not path or not isinstance(path, str):
                    return _emit_rejection(
                        tool_name, tool_input, "Path must be a non-empty string."
                    )
                resolved = Path(path).resolve()
                if not resolved.is_relative_to(docs_dir):
                    return _emit_rejection(
                        tool_name, tool_input, f"Read access restricted to {DOCS_DIR}/"
                    )
                return PermissionResultAllow()

            if tool_name in ("Edit", "Write"):
                if not allow_write:
                    return _emit_rejection(
                        tool_name, tool_input, "Write access not permitted for this operation."
                    )
                path = tool_input.get("file_path", "")
                if not path or not isinstance(path, str):
                    return _emit_rejection(
                        tool_name, tool_input, "Path must be a non-empty string."
                    )
                resolved = Path(path).resolve()
                if not resolved.is_relative_to(docs_dir):
                    return _emit_rejection(
                        tool_name, tool_input, f"Write access restricted to {DOCS_DIR}/"
                    )
                return PermissionResultAllow()

            if tool_name == "Bash":
                return _emit_rejection(
                    tool_name, tool_input, "Bash not available to document librarian."
                )

            return PermissionResultAllow()

        return _filter

    # ------------------------------------------------------------------
    # System prompt builders
    # ------------------------------------------------------------------

    def _build_record_prompt(self, content: str, context: str, task_id: str) -> str:
        return (
            "You are a document librarian managing a project knowledge collection.\n\n"
            f"{self._meta_md}\n\n"
            "## Current Documents\n\n"
            f"Location: {self._docs_dir.resolve()}\n\n"
            f"{self._document_listing()}\n\n"
            "## Your Task\n\n"
            "Record the following information into the document collection. Follow the\n"
            "guidance in the management guide above to decide which document(s) to\n"
            "create or update.\n\n"
            "### Information to Record\n\n"
            f"{content}\n\n"
            "### Context\n\n"
            f"{context}\n\n"
            "### Recording Task ID\n\n"
            f"{task_id}\n\n"
            "After making all modifications, call submit_result with:\n"
            "- documents_modified: list of filenames you created or modified\n"
            "- summary: one-line description of what you changed\n"
        )

    def _build_query_prompt(self, context: str) -> str:
        return (
            "You are a document librarian managing a project knowledge collection.\n\n"
            f"{self._meta_md}\n\n"
            "## Current Documents\n\n"
            f"Location: {self._docs_dir.resolve()}\n\n"
            f"{self._document_listing()}\n\n"
            "## Your Task\n\n"
            "Extract information relevant to the following context. Read the documents\n"
            "you think are relevant (start with PROJECT.md for orientation), then return\n"
            "a filtered extract with source annotations.\n\n"
            "### Context\n\n"
            f"{context}\n\n"
            "Format your extract with source annotations like:\n"
            "[from DESIGN.md > Section] relevant information here.\n"
            "[from FINDINGS.md > Constraints] other relevant information.\n\n"
            "If no relevant information exists, return an empty extract.\n\n"
            "After reading and extracting, call submit_result with:\n"
            "- extract: the filtered information with source annotations\n"
            "- sources: list of document filenames you consulted\n"
        )

    def _build_bootstrap_prompt(self, requirements: str) -> str:
        return (
            "You are a document librarian initializing a new project knowledge collection.\n\n"
            f"{self._meta_md}\n\n"
            "## Your Task\n\n"
            "Create the initial document set for a new project from the requirements below.\n\n"
            "### Requirements\n\n"
            f"{requirements}\n\n"
            "Generate:\n"
            "1. PROJECT.md — follow the Bootstrap section of the management guide\n"
            "2. REQUIREMENTS.md — organize the requirements under typed sections\n\n"
            "Call submit_result with:\n"
            "- project_md_content: the full content of PROJECT.md\n"
            "- requirements_md_content: the full content of REQUIREMENTS.md\n"
        )

    def _build_maintain_prompt(self) -> str:
        return (
            "You are a document librarian performing a maintenance pass on the project\n"
            "knowledge collection.\n\n"
            f"{self._meta_md}\n\n"
            "## Current Documents\n\n"
            f"Location: {self._docs_dir.resolve()}\n\n"
            f"{self._document_listing()}\n\n"
            "## Your Task\n\n"
            "Review the entire document collection and perform any needed restructuring.\n"
            'Follow the "Heavy Restructuring" section of the management guide.\n\n'
            "Read all documents, then make modifications as needed. If the collection is\n"
            "well-organized and no changes are needed, make no modifications.\n\n"
            "After completing your review, call submit_result with:\n"
            "- actions_taken: list of actions performed (empty list if no changes needed)\n"
            "- documents_modified: list of filenames you created or modified (empty if none)\n"
            "- summary: one-line description of maintenance outcome\n"
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _document_listing(self) -> str:
        if not self._docs_dir.exists():
            return "(no documents yet)"
        docs = sorted(self._docs_dir.glob("*.md"))
        if not docs:
            return "(no documents yet)"
        lines: list[str] = []
        for doc in docs:
            with open(doc, encoding="utf-8") as f:
                first_line = f.readline().strip() or "(empty)"
            lines.append(f"- {doc.name}: {first_line}")
        return "\n".join(lines)

    def _append_changelog(self, task_id: str, description: str, files: list[str]) -> None:
        changelog = self._docs_dir / "CHANGELOG.md"
        entry = _format_changelog_entry(task_id, description, files)
        with open(changelog, "a", encoding="utf-8") as f:
            f.write(entry)


def _format_changelog_entry(
    task_id: str,
    description: str,
    files: list[str],
    timestamp: datetime | None = None,
) -> str:
    """Format a changelog entry. Pure function for testability.

    Args:
        task_id: Task identifier (first 8 chars used)
        description: Description of the change
        files: List of modified filenames
        timestamp: Optional timestamp (defaults to current UTC time)

    Returns:
        Formatted changelog entry string
    """
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)
    ts_str = timestamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    files_line = f"\n\nFiles: {', '.join(files)}" if files else ""
    return f"\n## [{ts_str}] Task {task_id[:8]}\n\n{description}{files_line}\n"


# ---------------------------------------------------------------------------
# DocumentStoreReader / DocumentStoreWriter
# ---------------------------------------------------------------------------


class DocumentStoreReader:
    """Read-only access to the document collection.

    Provides query() and list_documents() methods.
    Create by passing a DocumentStore:
        reader = DocumentStoreReader(store)
    """

    def __init__(self, store: DocumentStore) -> None:
        self._store = store

    async def query(self, context: str) -> str:
        """Extract information relevant to the given context.

        Haiku reads the document collection and returns a filtered extract
        with source annotations.
        """
        from .agent.agent import query as agent_query

        docs_dir = self._store._docs_dir
        if not docs_dir.exists() or not any(docs_dir.glob("*.md")):
            return ""

        result = await agent_query(
            self._store._get_context(),
            self._store._build_query_prompt(context),
            output_model=QueryResult,
            model="haiku",
            tools=Tools.READ,
            can_use_tool=self._store._make_docs_tool_filter(allow_write=False),
            block_epic_folder=False,
        )
        return result.extract

    def list_documents(self) -> list[str]:
        """List all documents in the collection. Pure file system read."""
        docs_dir = self._store._docs_dir
        if not docs_dir.exists():
            return []
        return sorted(p.name for p in docs_dir.glob("*.md"))


class DocumentStoreWriter(DocumentStoreReader):
    """Read+write access to the document collection.

    Provides query(), list_documents(), record(), and maintain() methods.
    Requires a task_id for changelog attribution.

    Create by passing a DocumentStore and task_id:
        writer = DocumentStoreWriter(store, task_id)
    """

    def __init__(self, store: DocumentStore, task_id: str) -> None:
        super().__init__(store)
        self.task_id = task_id

    async def record(self, content: str, context: str) -> None:
        """Record information into the document collection.

        Haiku decides which documents to create, update, or restructure.
        Changelog is appended automatically after mutation using self.task_id.
        """
        from .agent.agent import query as agent_query

        mutation = await agent_query(
            self._store._get_context(),
            self._store._build_record_prompt(content, context, self.task_id),
            output_model=MutationResult,
            model="haiku",
            tools=Tools.READ | Tools.WRITE,
            can_use_tool=self._store._make_docs_tool_filter(allow_write=True),
            block_epic_folder=False,
        )

        # NOTE: Two Haiku calls (mutation + changelog description) could be merged
        # by having MutationResult include a changelog-worthy description directly.
        # Current approach is clearer; change if cost becomes an issue.
        if mutation.documents_modified or mutation.summary:
            changelog_desc = await agent_query(
                self._store._get_context(),
                (
                    f"Describe this document change in one sentence for a changelog.\n\n"
                    f"Context: {context}\n"
                    f"Documents modified: {', '.join(mutation.documents_modified)}\n"
                    f"Summary: {mutation.summary}"
                ),
                output_model=ChangelogDescription,
                model="haiku",
            )
            self._store._append_changelog(
                self.task_id, changelog_desc.description, mutation.documents_modified
            )

    async def maintain(self) -> None:
        """Run heavy restructuring pass on the document collection.

        Called by the orchestrator after PLAN tasks complete.
        Uses self.task_id for changelog attribution.
        """
        from .agent.agent import query as agent_query

        result = await agent_query(
            self._store._get_context(),
            self._store._build_maintain_prompt(),
            output_model=MaintenanceResult,
            model="haiku",
            tools=Tools.READ | Tools.WRITE,
            can_use_tool=self._store._make_docs_tool_filter(allow_write=True),
            block_epic_folder=False,
        )

        if result.actions_taken:
            self._store._append_changelog(
                self.task_id,
                f"Maintenance: {result.summary}",
                result.documents_modified,
            )


# Type alias for doc_scope parameter
DocumentScope = DocumentStoreReader | DocumentStoreWriter


# ---------------------------------------------------------------------------
# MCP tool server for agent-facing tools
# ---------------------------------------------------------------------------


def create_document_tool_server(scope: DocumentScope) -> Any:
    """Create MCP server exposing document tools to task agents.

    Args:
        scope: DocumentStoreReader (search only) or DocumentStoreWriter (search + record)
    """

    query_schema = {
        "type": "object",
        "properties": {
            "context": {
                "type": "string",
                "description": (
                    "What you need to know. Describe your task and what information "
                    "would help you complete it."
                ),
            },
        },
        "required": ["context"],
    }

    @tool(
        "search_project_information",
        "Search the project knowledge base for information relevant to your current task.",
        query_schema,
    )
    async def query_tool(args: dict[str, Any]) -> dict[str, Any]:
        extract = await scope.query(args["context"])
        return {"extract": extract}

    tools_list: list[Any] = [query_tool]

    # Add record tool only for writers
    if isinstance(scope, DocumentStoreWriter):
        record_schema = {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": (
                        "The information to record. Summarize findings, decisions, "
                        "constraints — not raw logs or build output."
                    ),
                },
                "context": {
                    "type": "string",
                    "description": (
                        "Why this information is being recorded. Include task description "
                        "and what prompted this recording."
                    ),
                },
            },
            "required": ["content", "context"],
        }

        @tool(
            "record_project_information",
            "Record a finding, decision, or constraint into the project knowledge base. "
            "Information is organized automatically.",
            record_schema,
        )
        async def record_tool(args: dict[str, Any]) -> dict[str, Any]:
            await scope.record(args["content"], args["context"])
            return {"status": "recorded"}

        tools_list.append(record_tool)

    return create_sdk_mcp_server(
        name="documents",
        version="1.0.0",
        tools=tools_list,
    )
