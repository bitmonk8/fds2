"""Tests for DocumentStore (S4 implementation)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

from epic.document_store import (
    DocumentStore,
    DocumentStoreReader,
    DocumentStoreWriter,
    _format_changelog_entry,
)

from .conftest import MockConfigFactory


def make_store(tmp_path: Path, meta_md: str = "# Test Meta") -> DocumentStore:
    """Create DocumentStore with custom meta_md (no docs_dir created)."""
    return DocumentStore(tmp_path, MockConfigFactory(), meta_md=meta_md)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# TestMakeDocsToolFilter - Security-critical path filtering tests
# ---------------------------------------------------------------------------


class TestMakeDocsToolFilter:
    """Security-critical path filtering tests."""

    @pytest.mark.asyncio
    async def test_read_inside_docs_allowed(self, document_store: DocumentStore) -> None:
        """Read tool with path inside .epic/docs/ → PermissionResultAllow."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        path = str(document_store.docs_dir / "PROJECT.md")

        result = await filter_fn("Read", {"file_path": path}, None)

        assert isinstance(result, PermissionResultAllow)

    @pytest.mark.asyncio
    async def test_read_outside_docs_denied(self, document_store: DocumentStore) -> None:
        """Read tool with path outside .epic/docs/ → PermissionResultDeny."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        path = str(document_store.docs_dir.parent / "secrets.txt")

        result = await filter_fn("Read", {"file_path": path}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_read_parent_traversal_denied(self, document_store: DocumentStore) -> None:
        """Read with '.epic/docs/../secrets' → PermissionResultDeny."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        # Path that tries to escape via parent traversal
        path = str(document_store.docs_dir / ".." / "secrets.txt")

        result = await filter_fn("Read", {"file_path": path}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_write_inside_docs_allowed_when_permitted(
        self, document_store: DocumentStore
    ) -> None:
        """Write tool, allow_write=True, inside docs → Allow."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=True)
        path = str(document_store.docs_dir / "NEW.md")

        result = await filter_fn("Write", {"file_path": path}, None)

        assert isinstance(result, PermissionResultAllow)

    @pytest.mark.asyncio
    async def test_write_inside_docs_denied_when_not_permitted(
        self, document_store: DocumentStore
    ) -> None:
        """Write tool, allow_write=False, inside docs → Deny."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        path = str(document_store.docs_dir / "NEW.md")

        result = await filter_fn("Write", {"file_path": path}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_write_outside_docs_denied(self, document_store: DocumentStore) -> None:
        """Write tool, allow_write=True, outside docs → Deny."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=True)
        path = str(document_store.docs_dir.parent / "malicious.txt")

        result = await filter_fn("Write", {"file_path": path}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_edit_inside_docs_allowed_when_permitted(
        self, document_store: DocumentStore
    ) -> None:
        """Edit tool, allow_write=True, inside docs → Allow."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=True)
        path = str(document_store.docs_dir / "PROJECT.md")

        result = await filter_fn("Edit", {"file_path": path}, None)

        assert isinstance(result, PermissionResultAllow)

    @pytest.mark.asyncio
    async def test_edit_outside_docs_denied(self, document_store: DocumentStore) -> None:
        """Edit tool, allow_write=True, outside docs → Deny."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=True)
        path = str(document_store.docs_dir.parent / "config.json")

        result = await filter_fn("Edit", {"file_path": path}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_bash_always_denied(self, document_store: DocumentStore) -> None:
        """Bash tool → Deny regardless of path."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=True)

        result = await filter_fn("Bash", {"command": "ls"}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_glob_inside_docs_allowed(self, document_store: DocumentStore) -> None:
        """Glob tool with path inside docs → Allow."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        path = str(document_store.docs_dir)

        result = await filter_fn("Glob", {"path": path}, None)

        assert isinstance(result, PermissionResultAllow)

    @pytest.mark.asyncio
    async def test_glob_outside_docs_denied(self, document_store: DocumentStore) -> None:
        """Glob tool with path outside docs → Deny."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        path = str(document_store.docs_dir.parent)

        result = await filter_fn("Glob", {"path": path}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_grep_inside_docs_allowed(self, document_store: DocumentStore) -> None:
        """Grep tool with path inside docs → Allow."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        path = str(document_store.docs_dir)

        result = await filter_fn("Grep", {"path": path}, None)

        assert isinstance(result, PermissionResultAllow)

    @pytest.mark.asyncio
    async def test_grep_outside_docs_denied(self, document_store: DocumentStore) -> None:
        """Grep tool with path outside docs → Deny."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)
        path = str(document_store.docs_dir.parent.parent)

        result = await filter_fn("Grep", {"path": path}, None)

        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_unknown_tool_allowed(self, document_store: DocumentStore) -> None:
        """Unknown tools are allowed (permissive for non-file tools)."""
        filter_fn = document_store._make_docs_tool_filter(allow_write=False)

        result = await filter_fn("SomeOtherTool", {}, None)

        assert isinstance(result, PermissionResultAllow)


# ---------------------------------------------------------------------------
# TestFormatChangelogEntry - Pure formatting function tests
# ---------------------------------------------------------------------------


class TestFormatChangelogEntry:
    """Pure formatting function tests (no I/O)."""

    def test_formats_with_provided_timestamp(self) -> None:
        """Fixed timestamp → predictable output."""
        ts = datetime(2026, 2, 5, 12, 30, 45, tzinfo=timezone.utc)

        result = _format_changelog_entry(
            task_id="abc12345xyz",
            description="Added feature X",
            files=["A.md", "B.md"],
            timestamp=ts,
        )

        assert "[2026-02-05T12:30:45Z]" in result

    def test_truncates_task_id_to_8_chars(self) -> None:
        """Long task ID → first 8 chars only."""
        result = _format_changelog_entry(
            task_id="abcd1234efgh5678",
            description="Test",
            files=[],
            timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

        assert "Task abcd1234" in result
        assert "efgh5678" not in result

    def test_includes_description_and_files(self) -> None:
        """Verify description and 'Files: x, y' line present."""
        result = _format_changelog_entry(
            task_id="test1234",
            description="Updated documentation",
            files=["README.md", "DESIGN.md"],
            timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

        assert "Updated documentation" in result
        assert "Files: README.md, DESIGN.md" in result

    def test_empty_files_list(self) -> None:
        """files=[] → 'Files: ' with empty list."""
        result = _format_changelog_entry(
            task_id="test1234",
            description="No files changed",
            files=[],
            timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

        assert "Files: " in result
        # After "Files: " there should be nothing (empty join)
        assert "Files: \n" in result

    def test_default_timestamp_is_utc_now(self) -> None:
        """Without timestamp, uses current UTC time."""
        before = datetime.now(timezone.utc)
        result = _format_changelog_entry(
            task_id="test1234",
            description="Test",
            files=[],
        )
        after = datetime.now(timezone.utc)

        # Extract timestamp from result: format is [YYYY-MM-DDTHH:MM:SSZ]
        # The timestamp should be between before and after
        assert before.strftime("%Y-%m-%d") in result or after.strftime("%Y-%m-%d") in result


# ---------------------------------------------------------------------------
# TestAppendChangelog - Changelog I/O wrapper tests
# ---------------------------------------------------------------------------


class TestAppendChangelog:
    """Changelog I/O wrapper tests."""

    def test_appends_to_existing_file(self, tmp_path: Path) -> None:
        """Multiple appends accumulate, don't overwrite."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)

        # Create initial changelog
        changelog = store.docs_dir / "CHANGELOG.md"
        changelog.write_text("# Changelog\n")

        # Append twice
        store._append_changelog("task0001", "First change", ["A.md"])
        store._append_changelog("task0002", "Second change", ["B.md"])

        content = changelog.read_text()

        assert "# Changelog" in content
        assert "First change" in content
        assert "Second change" in content
        assert "task0001" in content
        assert "task0002" in content

    def test_creates_file_content(self, tmp_path: Path) -> None:
        """Verify file contains formatted entry."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)

        # Create minimal changelog
        changelog = store.docs_dir / "CHANGELOG.md"
        changelog.write_text("")

        store._append_changelog("mytest12", "Added new feature", ["FEATURE.md"])

        content = changelog.read_text()

        assert "Task mytest12" in content
        assert "Added new feature" in content
        assert "Files: FEATURE.md" in content


# ---------------------------------------------------------------------------
# TestListDocuments - Document listing tests (via DocumentStoreReader)
# ---------------------------------------------------------------------------


class TestListDocuments:
    """Document listing tests via DocumentStoreReader."""

    def test_empty_dir_returns_empty_list(self, tmp_path: Path) -> None:
        """Empty docs directory returns empty list."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)
        reader = DocumentStoreReader(store)

        result = reader.list_documents()

        assert result == []

    def test_lists_md_files_only(self, tmp_path: Path) -> None:
        """Only .md files are listed."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)
        reader = DocumentStoreReader(store)

        # Create mixed files
        (store.docs_dir / "PROJECT.md").write_text("# Project")
        (store.docs_dir / "README.txt").write_text("readme")
        (store.docs_dir / "data.json").write_text("{}")
        (store.docs_dir / "DESIGN.md").write_text("# Design")

        result = reader.list_documents()

        assert "PROJECT.md" in result
        assert "DESIGN.md" in result
        assert "README.txt" not in result
        assert "data.json" not in result

    def test_sorted_alphabetically(self, tmp_path: Path) -> None:
        """Documents are sorted alphabetically."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)
        reader = DocumentStoreReader(store)

        # Create files in non-alphabetical order
        (store.docs_dir / "ZEBRA.md").write_text("# Z")
        (store.docs_dir / "ALPHA.md").write_text("# A")
        (store.docs_dir / "BETA.md").write_text("# B")

        result = reader.list_documents()

        assert result == ["ALPHA.md", "BETA.md", "ZEBRA.md"]

    def test_nonexistent_dir_returns_empty_list(self, tmp_path: Path) -> None:
        """Nonexistent docs directory returns empty list."""
        store = make_store(tmp_path)
        reader = DocumentStoreReader(store)
        # Don't create docs_dir

        result = reader.list_documents()

        assert result == []


# ---------------------------------------------------------------------------
# TestDocumentListing - Formatted document listing tests
# ---------------------------------------------------------------------------


class TestDocumentListing:
    """Formatted document listing tests."""

    def test_empty_returns_no_documents_message(self, tmp_path: Path) -> None:
        """Empty or nonexistent dir returns '(no documents yet)'."""
        store = make_store(tmp_path)

        result = store._document_listing()

        assert result == "(no documents yet)"

    def test_empty_dir_returns_no_documents_message(self, tmp_path: Path) -> None:
        """Empty docs directory returns '(no documents yet)'."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)

        result = store._document_listing()

        assert result == "(no documents yet)"

    def test_includes_first_line_of_each_doc(self, tmp_path: Path) -> None:
        """Listing includes first line of each document."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)

        (store.docs_dir / "PROJECT.md").write_text("# My Project\n\nMore content here.")
        (store.docs_dir / "DESIGN.md").write_text("# Design Document\n\nDesign details.")

        result = store._document_listing()

        assert "- PROJECT.md: # My Project" in result
        assert "- DESIGN.md: # Design Document" in result

    def test_handles_empty_files(self, tmp_path: Path) -> None:
        """Empty files show '(empty)' as first line."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)

        (store.docs_dir / "EMPTY.md").write_text("")

        result = store._document_listing()

        assert "- EMPTY.md: (empty)" in result


# ---------------------------------------------------------------------------
# TestBuildRecordPrompt - Record prompt builder tests
# ---------------------------------------------------------------------------


class TestBuildRecordPrompt:
    """Tests for _build_record_prompt() method."""

    def test_contains_role_statement(self, tmp_path: Path) -> None:
        """Prompt starts with document librarian role."""
        store = make_store(tmp_path)

        result = store._build_record_prompt("info", "ctx", "task123")

        assert "document librarian managing a project knowledge collection" in result

    def test_contains_meta_md(self, tmp_path: Path) -> None:
        """Prompt includes the full meta_md content."""
        store = make_store(tmp_path, meta_md="# META GUIDE CONTENT HERE")

        result = store._build_record_prompt("info", "ctx", "task123")

        assert "# META GUIDE CONTENT HERE" in result

    def test_contains_current_documents_section(self, tmp_path: Path) -> None:
        """Prompt includes Current Documents section with location."""
        store = make_store(tmp_path)

        result = store._build_record_prompt("info", "ctx", "task123")

        assert "## Current Documents" in result
        assert "Location:" in result

    def test_contains_document_listing(self, tmp_path: Path) -> None:
        """Prompt includes document listing from _document_listing()."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)
        (store.docs_dir / "PROJECT.md").write_text("# Project Title")

        result = store._build_record_prompt("info", "ctx", "task123")

        assert "- PROJECT.md: # Project Title" in result

    def test_interpolates_content_parameter(self, tmp_path: Path) -> None:
        """Content parameter is interpolated, no literal placeholder."""
        store = make_store(tmp_path)

        result = store._build_record_prompt("UNIQUE_CONTENT_12345", "ctx", "task")

        assert "UNIQUE_CONTENT_12345" in result
        assert "{content}" not in result

    def test_interpolates_context_parameter(self, tmp_path: Path) -> None:
        """Context parameter is interpolated, no literal placeholder."""
        store = make_store(tmp_path)

        result = store._build_record_prompt("info", "UNIQUE_CONTEXT_67890", "task")

        assert "UNIQUE_CONTEXT_67890" in result
        assert "{context}" not in result

    def test_interpolates_task_id_parameter(self, tmp_path: Path) -> None:
        """Task ID parameter is interpolated, no literal placeholder."""
        store = make_store(tmp_path)

        result = store._build_record_prompt("info", "ctx", "UNIQUE_TASK_ABCDE")

        assert "UNIQUE_TASK_ABCDE" in result
        assert "{task_id}" not in result

    def test_contains_submit_result_instructions(self, tmp_path: Path) -> None:
        """Prompt includes submit_result instructions with required fields."""
        store = make_store(tmp_path)

        result = store._build_record_prompt("info", "ctx", "task123")

        assert "submit_result" in result
        assert "documents_modified" in result
        assert "summary" in result


# ---------------------------------------------------------------------------
# TestBuildQueryPrompt - Query prompt builder tests
# ---------------------------------------------------------------------------


class TestBuildQueryPrompt:
    """Tests for _build_query_prompt() method."""

    def test_contains_role_statement(self, tmp_path: Path) -> None:
        """Prompt starts with document librarian role."""
        store = make_store(tmp_path)

        result = store._build_query_prompt("ctx")

        assert "document librarian managing a project knowledge collection" in result

    def test_contains_meta_md(self, tmp_path: Path) -> None:
        """Prompt includes the full meta_md content."""
        store = make_store(tmp_path, meta_md="# QUERY META CONTENT")

        result = store._build_query_prompt("ctx")

        assert "# QUERY META CONTENT" in result

    def test_contains_current_documents_section(self, tmp_path: Path) -> None:
        """Prompt includes Current Documents section."""
        store = make_store(tmp_path)

        result = store._build_query_prompt("ctx")

        assert "## Current Documents" in result
        assert "Location:" in result

    def test_interpolates_context_parameter(self, tmp_path: Path) -> None:
        """Context parameter is interpolated, no literal placeholder."""
        store = make_store(tmp_path)

        result = store._build_query_prompt("QUERY_CONTEXT_XYZ")

        assert "QUERY_CONTEXT_XYZ" in result
        assert "{context}" not in result

    def test_contains_source_annotation_format(self, tmp_path: Path) -> None:
        """Prompt includes source annotation format instructions."""
        store = make_store(tmp_path)

        result = store._build_query_prompt("ctx")

        assert "[from" in result
        assert "source annotations" in result

    def test_contains_submit_result_instructions(self, tmp_path: Path) -> None:
        """Prompt includes submit_result instructions with required fields."""
        store = make_store(tmp_path)

        result = store._build_query_prompt("ctx")

        assert "submit_result" in result
        assert "extract" in result
        assert "sources" in result


# ---------------------------------------------------------------------------
# TestBuildBootstrapPrompt - Bootstrap prompt builder tests
# ---------------------------------------------------------------------------


class TestBuildBootstrapPrompt:
    """Tests for _build_bootstrap_prompt() method."""

    def test_contains_role_statement(self, tmp_path: Path) -> None:
        """Prompt starts with initializing librarian role."""
        store = make_store(tmp_path)

        result = store._build_bootstrap_prompt("reqs")

        assert "document librarian initializing a new project" in result

    def test_contains_meta_md(self, tmp_path: Path) -> None:
        """Prompt includes the full meta_md content."""
        store = make_store(tmp_path, meta_md="# BOOTSTRAP META")

        result = store._build_bootstrap_prompt("reqs")

        assert "# BOOTSTRAP META" in result

    def test_does_not_contain_current_documents_section(self, tmp_path: Path) -> None:
        """Bootstrap prompt omits Current Documents (collection is new)."""
        store = make_store(tmp_path)

        result = store._build_bootstrap_prompt("reqs")

        assert "## Current Documents" not in result

    def test_interpolates_requirements_parameter(self, tmp_path: Path) -> None:
        """Requirements parameter is interpolated, no literal placeholder."""
        store = make_store(tmp_path)

        result = store._build_bootstrap_prompt("BOOTSTRAP_REQS_999")

        assert "BOOTSTRAP_REQS_999" in result
        assert "{requirements}" not in result

    def test_contains_generation_instructions(self, tmp_path: Path) -> None:
        """Prompt specifies PROJECT.md and REQUIREMENTS.md generation."""
        store = make_store(tmp_path)

        result = store._build_bootstrap_prompt("reqs")

        assert "PROJECT.md" in result
        assert "REQUIREMENTS.md" in result

    def test_contains_submit_result_instructions(self, tmp_path: Path) -> None:
        """Prompt includes submit_result instructions with required fields."""
        store = make_store(tmp_path)

        result = store._build_bootstrap_prompt("reqs")

        assert "submit_result" in result
        assert "project_md_content" in result
        assert "requirements_md_content" in result


# ---------------------------------------------------------------------------
# TestBuildMaintainPrompt - Maintain prompt builder tests
# ---------------------------------------------------------------------------


class TestBuildMaintainPrompt:
    """Tests for _build_maintain_prompt() method."""

    def test_contains_role_statement(self, tmp_path: Path) -> None:
        """Prompt starts with maintenance pass librarian role."""
        store = make_store(tmp_path)

        result = store._build_maintain_prompt()

        assert "document librarian performing a maintenance pass" in result

    def test_contains_meta_md(self, tmp_path: Path) -> None:
        """Prompt includes the full meta_md content."""
        store = make_store(tmp_path, meta_md="# MAINTAIN META")

        result = store._build_maintain_prompt()

        assert "# MAINTAIN META" in result

    def test_contains_current_documents_section(self, tmp_path: Path) -> None:
        """Prompt includes Current Documents section."""
        store = make_store(tmp_path)

        result = store._build_maintain_prompt()

        assert "## Current Documents" in result
        assert "Location:" in result

    def test_contains_document_listing(self, tmp_path: Path) -> None:
        """Prompt includes document listing."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)
        (store.docs_dir / "DESIGN.md").write_text("# Design")

        result = store._build_maintain_prompt()

        assert "- DESIGN.md: # Design" in result

    def test_references_heavy_restructuring(self, tmp_path: Path) -> None:
        """Prompt references Heavy Restructuring section of management guide."""
        store = make_store(tmp_path)

        result = store._build_maintain_prompt()

        assert "Heavy Restructuring" in result

    def test_contains_submit_result_instructions(self, tmp_path: Path) -> None:
        """Prompt includes submit_result instructions with required fields."""
        store = make_store(tmp_path)

        result = store._build_maintain_prompt()

        assert "submit_result" in result
        assert "actions_taken" in result
        assert "documents_modified" in result
        assert "summary" in result


# ---------------------------------------------------------------------------
# TestDocumentStoreWriter - Writer tests with mocked agent_query
# ---------------------------------------------------------------------------


class TestDocumentStoreWriter:
    """DocumentStoreWriter tests using mocked agent_query.

    Mocks dispatch on output_model type only - not fragile to prompt/tool/model changes.
    """

    @pytest.fixture
    def writer_setup(self, tmp_path: Path) -> tuple[DocumentStore, DocumentStoreWriter, Path]:
        """Create store, writer, and docs_dir with CHANGELOG.md."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)
        (store.docs_dir / "CHANGELOG.md").write_text("# Changelog\n")
        writer = DocumentStoreWriter(store, "task_abc123xyz")
        return store, writer, store.docs_dir

    @pytest.mark.asyncio
    async def test_record_appends_changelog_with_task_id(
        self,
        writer_setup: tuple[DocumentStore, DocumentStoreWriter, Path],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """record() with modifications → changelog entry with task_id."""
        from epic.document_store import ChangelogDescription, MutationResult

        _store, writer, docs_dir = writer_setup

        async def fake_query(
            ctx: Any, prompt: str, output_model: type, **kwargs: Any
        ) -> MutationResult | ChangelogDescription:
            if output_model == MutationResult:
                return MutationResult(documents_modified=["PROJECT.md"], summary="Updated project")
            if output_model == ChangelogDescription:
                return ChangelogDescription(description="Recorded a project update")
            raise ValueError(f"Unexpected output_model: {output_model}")

        monkeypatch.setattr("epic.agent.agent.query", fake_query)

        await writer.record("test content", "test context")

        changelog = (docs_dir / "CHANGELOG.md").read_text()
        assert "task_abc" in changelog  # first 8 chars
        assert "Recorded a project update" in changelog
        assert "PROJECT.md" in changelog

    @pytest.mark.asyncio
    async def test_record_no_changelog_when_no_modifications(
        self,
        writer_setup: tuple[DocumentStore, DocumentStoreWriter, Path],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """record() with no modifications → no changelog entry."""
        from epic.document_store import ChangelogDescription, MutationResult

        _store, writer, docs_dir = writer_setup

        async def fake_query(
            ctx: Any, prompt: str, output_model: type, **kwargs: Any
        ) -> MutationResult | ChangelogDescription:
            if output_model == MutationResult:
                return MutationResult(documents_modified=[], summary="")
            raise ValueError(f"Unexpected output_model: {output_model}")

        monkeypatch.setattr("epic.agent.agent.query", fake_query)

        await writer.record("test content", "test context")

        changelog = (docs_dir / "CHANGELOG.md").read_text()
        assert changelog == "# Changelog\n"  # unchanged

    @pytest.mark.asyncio
    async def test_maintain_appends_changelog_when_actions_taken(
        self,
        writer_setup: tuple[DocumentStore, DocumentStoreWriter, Path],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """maintain() with actions → changelog entry with task_id."""
        from epic.document_store import MaintenanceResult

        _store, writer, docs_dir = writer_setup

        async def fake_query(
            ctx: Any, prompt: str, output_model: type, **kwargs: Any
        ) -> MaintenanceResult:
            if output_model == MaintenanceResult:
                return MaintenanceResult(
                    actions_taken=["Merged duplicate sections"],
                    documents_modified=["DESIGN.md"],
                    summary="Consolidated design docs",
                )
            raise ValueError(f"Unexpected output_model: {output_model}")

        monkeypatch.setattr("epic.agent.agent.query", fake_query)

        await writer.maintain()

        changelog = (docs_dir / "CHANGELOG.md").read_text()
        assert "task_abc" in changelog  # first 8 chars
        assert "Maintenance:" in changelog
        assert "Consolidated design docs" in changelog
        assert "DESIGN.md" in changelog

    @pytest.mark.asyncio
    async def test_maintain_no_changelog_when_no_actions(
        self,
        writer_setup: tuple[DocumentStore, DocumentStoreWriter, Path],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """maintain() with no actions → no changelog entry."""
        from epic.document_store import MaintenanceResult

        _store, writer, docs_dir = writer_setup

        async def fake_query(
            ctx: Any, prompt: str, output_model: type, **kwargs: Any
        ) -> MaintenanceResult:
            if output_model == MaintenanceResult:
                return MaintenanceResult(
                    actions_taken=[],
                    documents_modified=[],
                    summary="No changes needed",
                )
            raise ValueError(f"Unexpected output_model: {output_model}")

        monkeypatch.setattr("epic.agent.agent.query", fake_query)

        await writer.maintain()

        changelog = (docs_dir / "CHANGELOG.md").read_text()
        assert changelog == "# Changelog\n"  # unchanged

    def test_writer_stores_task_id(self, tmp_path: Path) -> None:
        """Writer stores task_id for changelog attribution."""
        store = make_store(tmp_path)
        writer = DocumentStoreWriter(store, "my_task_id_here")

        assert writer.task_id == "my_task_id_here"

    def test_writer_inherits_list_documents(self, tmp_path: Path) -> None:
        """Writer inherits list_documents() from Reader."""
        store = make_store(tmp_path)
        store.docs_dir.mkdir(parents=True, exist_ok=True)
        (store.docs_dir / "TEST.md").write_text("# Test")

        writer = DocumentStoreWriter(store, "task123")

        assert writer.list_documents() == ["TEST.md"]
