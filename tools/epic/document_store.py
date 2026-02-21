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

import json
import logging
import time as _time
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from claude_agent_sdk import (
    PermissionResultAllow,
    PermissionResultDeny,
    create_sdk_mcp_server,
    tool,
)
from pydantic import BaseModel, Field

from .agent.system_prompts import librarian_system_prompt
from .agent.tools import Tools
from .verification import VerificationConfig

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from .agent.context import AgentContext
    from .agent.factory import AgentConfigFactory

DOCS_DIR = ".epic/docs"
_TEMPLATES_DIR = Path(__file__).parent / "templates"
META_MD_PATH = _TEMPLATES_DIR / "META.md"  # Legacy, kept for tests that inject meta_md
GUIDE_READ_PATH = _TEMPLATES_DIR / "GUIDE_READ.md"
GUIDE_WRITE_PATH = _TEMPLATES_DIR / "GUIDE_WRITE.md"
GUIDE_MAINTAIN_PATH = _TEMPLATES_DIR / "GUIDE_MAINTAIN.md"

# Librarian system prompt is assembled from modular fragments in
# agent/system_prompts.py. Replaces the old _LIBRARIAN_PROMPT_APPEND constant.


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
    document_refs: list[str] = Field(
        default_factory=list,
        description="Section-level references in 'FILENAME > Section' format",
    )


class BootstrapResult(BaseModel):
    """Output model for bootstrap() Haiku call."""

    epic_md_content: str
    requirements_md_content: str


class CodebaseSummaryResult(BaseModel):
    """Output model for codebase summary generation."""

    codebase_md_content: str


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
        # Legacy: meta_md override replaces all three guides (for tests)
        if meta_md is not None:
            self._read_guide = meta_md
            self._write_guide = meta_md
            self._maintain_guide = meta_md
        else:
            self._read_guide = GUIDE_READ_PATH.read_text(encoding="utf-8")
            self._write_guide = GUIDE_WRITE_PATH.read_text(encoding="utf-8")
            self._maintain_guide = GUIDE_MAINTAIN_PATH.read_text(encoding="utf-8")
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
    def project_root(self) -> Path:
        return self._project_root

    @property
    def docs_dir(self) -> Path:
        return self._docs_dir

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def bootstrap(self, requirements: str) -> None:
        """Initialize the document collection for a new epic.

        Creates EPIC.md, REQUIREMENTS.md, CHANGELOG.md, and CODEBASE.md.
        """
        from .agent.agent import query as agent_query

        self._docs_dir.mkdir(parents=True, exist_ok=True)

        result = await agent_query(
            self._get_context(),
            self._build_bootstrap_prompt(requirements),
            output_model=BootstrapResult,
            model="haiku",
        )

        (self._docs_dir / "EPIC.md").write_text(result.epic_md_content, encoding="utf-8")
        (self._docs_dir / "REQUIREMENTS.md").write_text(
            result.requirements_md_content, encoding="utf-8"
        )
        (self._docs_dir / "CHANGELOG.md").write_text(
            "# Changelog\n<!-- Append-only. Managed programmatically. Do not edit manually. -->\n",
            encoding="utf-8",
        )

        await self.generate_codebase_summary()

    async def generate_codebase_summary(self) -> None:
        """Generate CODEBASE.md from current project directory listing.

        Always creates the file. For empty/minimal projects (no source files
        outside .epic/), writes a static minimal summary without an API call.
        """
        from .agent.agent import query as agent_query

        self._docs_dir.mkdir(parents=True, exist_ok=True)

        dir_listing, is_complete = self._get_directory_listing(self._project_root)
        if dir_listing.strip():
            codebase_result = await agent_query(
                self._get_context(),
                self._build_codebase_summary_prompt(dir_listing, is_complete),
                output_model=CodebaseSummaryResult,
                model="haiku",
            )
            (self._docs_dir / "CODEBASE.md").write_text(
                codebase_result.codebase_md_content, encoding="utf-8"
            )
        else:
            (self._docs_dir / "CODEBASE.md").write_text(
                "<!-- scope: codebase structure overview -->\n"
                "## Overview\n\nEmpty or minimal project.\n\n"
                "## Scale\n\nNo source files detected.\n",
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

        def _emit_allow(tool_name: str, path: str) -> PermissionResultAllow:
            events.log_message(
                "debug",
                f"docs_filter ALLOW {tool_name} path={path} docs_dir={docs_dir}",
            )
            return PermissionResultAllow()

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
                return _emit_allow(tool_name, str(resolved))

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
                return _emit_allow(tool_name, str(resolved))

            if tool_name == "Bash":
                return _emit_rejection(
                    tool_name, tool_input, "Bash not available to document librarian."
                )

            events.log_message(
                "debug",
                f"docs_filter ALLOW {tool_name} (not path-scoped)",
            )
            return PermissionResultAllow()

        return _filter

    # ------------------------------------------------------------------
    # System prompt builders
    # ------------------------------------------------------------------

    def _build_record_prompt(self, content: str, context: str, task_id: str) -> str:
        return (
            "You are a document librarian managing a project knowledge collection.\n\n"
            f"{self._write_guide}\n\n"
            "## Current Documents\n\n"
            f"Location: {self._docs_dir.resolve()}\n\n"
            f"{self._document_listing()}\n\n"
            "## Your Task\n\n"
            "Record the following information into the document collection. Follow the\n"
            "write guide above to decide which document(s) to update or create.\n"
            "Only add or update content relevant to the new information.\n\n"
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
            f"{self._read_guide}\n\n"
            "## Current Documents\n\n"
            f"Location: {self._docs_dir.resolve()}\n\n"
            f"{self._document_listing()}\n\n"
            "## Your Task\n\n"
            "Extract information relevant to the following context. Read the documents\n"
            "you think are relevant (start with EPIC.md for orientation), then return\n"
            "a filtered extract with source annotations.\n\n"
            "### Context\n\n"
            f"{context}\n\n"
            "Format your extract with source annotations like:\n"
            "[from docstore://DESIGN.md > Section] relevant information here.\n"
            "[from docstore://FINDINGS.md > Constraints] other relevant information.\n"
            "The docstore:// prefix identifies these as project knowledge base documents.\n\n"
            "If no relevant information exists, return an empty extract.\n\n"
            "After reading and extracting, call submit_result with:\n"
            "- extract: the filtered information with source annotations\n"
            "- sources: list of document filenames you consulted\n"
            "- document_refs: list of section-level references that contributed to\n"
            "  the extract, in 'FILENAME > Section' format (matching the source\n"
            "  annotations in the extract)\n"
        )

    def _build_bootstrap_prompt(self, requirements: str) -> str:
        return (
            "You are a document librarian initializing a new project knowledge collection.\n\n"
            f"{self._maintain_guide}\n\n"
            "## Your Task\n\n"
            "Create the initial document set for a new project from the requirements below.\n\n"
            "### Requirements\n\n"
            f"{requirements}\n\n"
            "Generate:\n"
            "1. EPIC.md — follow the Bootstrap section of the management guide\n"
            "2. REQUIREMENTS.md — organize the requirements under typed sections\n\n"
            "Call submit_result with:\n"
            "- epic_md_content: the full content of EPIC.md\n"
            "- requirements_md_content: the full content of REQUIREMENTS.md\n"
        )

    def _build_maintain_prompt(self) -> str:
        return (
            "You are a document librarian performing a maintenance pass on the project\n"
            "knowledge collection.\n\n"
            f"{self._maintain_guide}\n\n"
            "## Current Documents\n\n"
            f"Location: {self._docs_dir.resolve()}\n\n"
            f"{self._document_listing()}\n\n"
            "## Your Task\n\n"
            "Review the entire document collection and perform any needed restructuring.\n"
            'Follow the "Restructuring Operations" section of the maintenance guide.\n\n'
            "Read all documents, then make modifications as needed. If the collection is\n"
            "well-organized and no changes are needed, make no modifications.\n\n"
            "After completing your review, call submit_result with:\n"
            "- actions_taken: list of actions performed (empty list if no changes needed)\n"
            "- documents_modified: list of filenames you created or modified (empty if none)\n"
            "- summary: one-line description of maintenance outcome\n"
        )

    def _build_codebase_summary_prompt(self, dir_listing: str, is_complete: bool) -> str:
        completeness_label = (
            "COMPLETE — every file is shown"
            if is_complete
            else "PARTIAL — depth-limited or truncated"
        )
        listing_comment = (
            "<!-- listing: complete -->"
            if is_complete
            else "<!-- listing: partial (depth-limited) -->"
        )
        structure_prefix = (
            "If the listing is COMPLETE, start the ## Structure section with: "
            '"Complete listing (N files):" where N is the total file count.\n'
            'If the listing is PARTIAL, start with: "Partial listing (depth-limited):"\n'
        )
        return (
            "Summarize this project's codebase structure in a CODEBASE.md document.\n"
            "The summary must be at most 100 lines.\n\n"
            "## Directory Listing\n\n"
            f"Listing completeness: {completeness_label}\n\n"
            f"```\n{dir_listing}\n```\n\n"
            "## Output Format\n\n"
            "Create a structured Markdown document with:\n"
            "- A one-line scope comment: <!-- scope: codebase structure overview -->\n"
            f"- A one-line listing comment: {listing_comment}\n"
            "- ## Overview: 2-3 sentences about what this project is\n"
            f"- ## Structure: key directories and their purpose.\n  {structure_prefix}"
            "- ## Languages: languages/frameworks detected from file extensions\n"
            "- ## Scale: approximate file counts by type, total lines if estimable\n\n"
            "Be concise. This document helps research agents understand project\n"
            "size and layout before exploring.\n\n"
            "Call submit_result with:\n"
            "- codebase_md_content: the full content of CODEBASE.md\n"
        )

    @staticmethod
    def _get_directory_listing(root: Path, max_depth: int = 3) -> tuple[str, bool]:
        """Get a depth-limited directory listing, excluding common noise dirs.

        Returns:
            (listing_text, is_complete): is_complete is True only when neither
            the depth limit nor the 500-line cap was hit.
        """
        exclude = {
            ".git",
            "node_modules",
            "__pycache__",
            ".mypy_cache",
            ".ruff_cache",
            ".pytest_cache",
            "build",
            "dist",
            ".tox",
            ".venv",
            "venv",
            ".epic",
            ".eggs",
            "*.egg-info",
        }
        lines: list[str] = []
        truncated = False

        def _walk(path: Path, prefix: str, depth: int) -> None:
            nonlocal truncated
            if depth > max_depth:
                truncated = True
                return
            try:
                entries = sorted(path.iterdir(), key=lambda p: (p.is_file(), p.name))
            except PermissionError:
                return
            dirs = [e for e in entries if e.is_dir() and e.name not in exclude]
            files = [e for e in entries if e.is_file()]
            for d in dirs:
                lines.append(f"{prefix}{d.name}/")
                _walk(d, prefix + "  ", depth + 1)
            for f in files:
                lines.append(f"{prefix}{f.name}")

        _walk(root, "", 0)
        if len(lines) > 500:
            truncated = True
        return "\n".join(lines[:500]), not truncated

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def get_codebase_summary(self) -> str:
        """Read CODEBASE.md content.

        Raises RuntimeError if CODEBASE.md is absent — silent degradation
        causes agents to waste 30-50x more time on blind exploration.
        """
        codebase_path = self._docs_dir / "CODEBASE.md"
        if not codebase_path.exists():
            raise RuntimeError(
                "CODEBASE.md not found — call DocumentStore.bootstrap() or "
                "generate_codebase_summary() before running tasks"
            )
        return codebase_path.read_text(encoding="utf-8")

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

    def _needs_maintenance(self) -> bool:
        """Check if any document exceeds size thresholds.

        Returns True if any document has >200 lines or any ## section has >80 lines.
        """
        if not self._docs_dir.exists():
            return False
        for doc in self._docs_dir.glob("*.md"):
            if doc.name == "CHANGELOG.md":
                continue
            try:
                lines = doc.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            if len(lines) > 200:
                return True
            # Check section sizes
            section_start: int | None = None
            for i, line in enumerate(lines):
                if line.startswith("## "):
                    if section_start is not None and (i - section_start) > 80:
                        return True
                    section_start = i
            # Check last section
            if section_start is not None and (len(lines) - section_start) > 80:
                return True
        return False

    def _append_changelog(self, task_id: str, description: str, files: list[str]) -> None:
        changelog = self._docs_dir / "CHANGELOG.md"
        entry = _format_changelog_entry(task_id, description, files)
        with open(changelog, "a", encoding="utf-8") as f:
            f.write(entry)


def _extract_section(content: str, heading: str) -> str | None:
    """Extract a ## section by heading text. Returns None if not found."""
    lines = content.split("\n")
    start = None
    for i, line in enumerate(lines):
        if line.startswith("## ") and heading.lower() in line.lower():
            start = i
        elif start is not None and line.startswith("## "):
            return "\n".join(lines[start:i])
    if start is not None:
        return "\n".join(lines[start:])
    return None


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

    async def query(self, context: str) -> QueryResult:
        """Extract information relevant to the given context.

        Haiku reads the document collection and returns a filtered extract
        with source annotations and section-level provenance refs.
        """
        from .agent.agent import query as agent_query

        docs_dir = self._store._docs_dir
        if not docs_dir.exists() or not any(docs_dir.glob("*.md")):
            return QueryResult(extract="", sources=[], document_refs=[])

        return await agent_query(
            self._store._get_context(),
            self._store._build_query_prompt(context),
            output_model=QueryResult,
            model="haiku",
            tools=Tools.READ,
            can_use_tool=self._store._make_docs_tool_filter(allow_write=False),
            block_epic_folder=False,
            cwd=self._store._docs_dir.resolve(),
            system_prompt_custom=librarian_system_prompt(),
        )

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

        Haiku adds content to the appropriate document(s) without restructuring.
        Changelog is appended automatically after mutation using self.task_id.
        If any document exceeds size thresholds, a maintenance pass is triggered.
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
            cwd=self._store._docs_dir.resolve(),
            system_prompt_custom=librarian_system_prompt(),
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

        # Auto-trigger maintenance if documents exceed size thresholds
        if self._store._needs_maintenance():
            await self.maintain()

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
            cwd=self._store._docs_dir.resolve(),
            system_prompt_custom=librarian_system_prompt(),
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


def _mcp_result(payload: dict[str, Any]) -> dict[str, Any]:
    """Wrap a payload dict in MCP content format."""
    return {"content": [{"type": "text", "text": json.dumps(payload)}]}


def _mcp_error(message: str) -> dict[str, Any]:
    """Wrap an error message in MCP content format."""
    return {
        "content": [{"type": "text", "text": json.dumps({"error": message})}],
        "is_error": True,
    }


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

    _log = logging.getLogger("epic")

    @tool(
        "search_project_information",
        "Search the project knowledge base for information relevant to your current task.",
        query_schema,
    )
    async def query_tool(args: dict[str, Any]) -> dict[str, Any]:
        t0 = _time.time()
        result = await scope.query(args["context"])
        dt_ms = int((_time.time() - t0) * 1000)
        _log.debug("MCP search_project_information: %dms", dt_ms)
        return {"content": [{"type": "text", "text": json.dumps({"extract": result.extract})}]}

    # --- Direct document access tools (available to all scopes) ---

    docs_dir = scope._store._docs_dir

    read_doc_schema = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": (
                    "Document name (e.g. 'DESIGN.md'). "
                    "The docstore:// prefix is accepted and stripped automatically."
                ),
            },
        },
        "required": ["name"],
    }

    @tool(
        "read_project_document",
        "Read a full document from the project knowledge base by name.",
        read_doc_schema,
    )
    async def read_doc_tool(args: dict[str, Any]) -> dict[str, Any]:
        t0 = _time.time()
        name = args["name"].removeprefix("docstore://")
        if not name.endswith(".md"):
            return _mcp_error(f"Invalid document name: {name} (must end with .md)")
        path = docs_dir / name
        if not path.exists():
            return _mcp_error(f"Document not found: {name}")
        content = path.read_text(encoding="utf-8")
        dt_ms = int((_time.time() - t0) * 1000)
        _log.debug("MCP read_project_document: %s %dms", name, dt_ms)
        return _mcp_result({"content": content, "name": name})

    read_section_schema = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": (
                    "Document name (e.g. 'DESIGN.md'). "
                    "The docstore:// prefix is accepted and stripped automatically."
                ),
            },
            "section": {
                "type": "string",
                "description": "The ## section heading text to extract.",
            },
        },
        "required": ["name", "section"],
    }

    @tool(
        "read_project_document_section",
        "Read a specific ## section from a project knowledge base document.",
        read_section_schema,
    )
    async def read_section_tool(args: dict[str, Any]) -> dict[str, Any]:
        t0 = _time.time()
        name = args["name"].removeprefix("docstore://")
        section = args["section"]
        if not name.endswith(".md"):
            return _mcp_error(f"Invalid document name: {name} (must end with .md)")
        path = docs_dir / name
        if not path.exists():
            return _mcp_error(f"Document not found: {name}")
        content = path.read_text(encoding="utf-8")
        extracted = _extract_section(content, section)
        if extracted is None:
            return _mcp_error(f"Section '{section}' not found in {name}")
        dt_ms = int((_time.time() - t0) * 1000)
        _log.debug("MCP read_project_document_section: %s §%s %dms", name, section, dt_ms)
        return _mcp_result({"content": extracted, "name": name, "section": section})

    tools_list: list[Any] = [query_tool, read_doc_tool, read_section_tool]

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
            t0 = _time.time()
            await scope.record(args["content"], args["context"])
            dt_ms = int((_time.time() - t0) * 1000)
            _log.debug("MCP record_project_information: %dms", dt_ms)
            return _mcp_result({"status": "recorded"})

        tools_list.append(record_tool)

    return create_sdk_mcp_server(
        name="documents",
        version="1.0.0",
        tools=tools_list,
    )
