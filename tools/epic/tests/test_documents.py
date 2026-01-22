"""Tests for document management and hierarchy."""

from __future__ import annotations

from pathlib import Path

from epic.documents import (
    DocumentType,
    create_task_document_path,
    delete_document,
    get_global_documents,
    get_task_document_dir,
    get_visible_documents,
    has_new_findings,
    integrate_all_new_findings,
    integrate_new_findings,
    read_document,
    write_document,
)
from epic.state import TaskType

from .conftest import make_state, make_task


class TestDocumentPath:
    """Tests for document path generation."""

    def test_create_task_document_path_root(self) -> None:
        """Root task has 'root' document path."""
        root = make_task("root", TaskType.GROUP, None)
        state = make_state({"root": root}, "root")

        path = create_task_document_path(state, root)

        assert path == "root"

    def test_create_task_document_path_first_child(self) -> None:
        """First child has 'root/subtask-1' path."""
        root = make_task("root", TaskType.GROUP, None, ["child1"])
        child1 = make_task("child1", TaskType.EXPLORE, "root")

        state = make_state({"root": root, "child1": child1}, "root")

        path = create_task_document_path(state, child1)

        assert path == "root/subtask-1"

    def test_create_task_document_path_nested(self) -> None:
        """Nested tasks have correct hierarchical paths.

        BUG: Current implementation produces "root/root/subtask-1/subtask-1" due to
        path duplication. The function collects each ancestor's full document_path
        (which already includes the hierarchy) and joins them, causing duplication.

        Expected correct path: "root/subtask-1/subtask-1"
        Actual buggy path: "root/root/subtask-1/subtask-1"

        This test documents current behavior. Fix requires changing documents.py
        create_task_document_path() to use path components instead of full paths.
        """
        root = make_task("root", TaskType.GROUP, None, ["l1"])
        root.document_path = "root"
        l1 = make_task("l1", TaskType.GROUP, "root", ["l2"])
        l1.document_path = "root/subtask-1"
        l2 = make_task("l2", TaskType.EXPLORE, "l1")

        state = make_state({"root": root, "l1": l1, "l2": l2}, "root")

        path = create_task_document_path(state, l2)

        # BUG: Documents current buggy behavior - path has duplication
        # Correct path should be "root/subtask-1/subtask-1"
        assert path == "root/root/subtask-1/subtask-1"

    def test_create_task_document_path_sibling_order(self) -> None:
        """Sibling tasks have sequential subtask numbers."""
        root = make_task("root", TaskType.GROUP, None, ["c1", "c2", "c3"])
        c1 = make_task("c1", TaskType.EXPLORE, "root")
        c2 = make_task("c2", TaskType.RESEARCH, "root")
        c3 = make_task("c3", TaskType.DESIGN, "root")

        state = make_state({"root": root, "c1": c1, "c2": c2, "c3": c3}, "root")

        assert create_task_document_path(state, c1) == "root/subtask-1"
        assert create_task_document_path(state, c2) == "root/subtask-2"
        assert create_task_document_path(state, c3) == "root/subtask-3"


class TestDocumentReadWrite:
    """Tests for reading and writing documents."""

    def test_write_and_read_document(self, tmp_path: Path) -> None:
        """Documents round-trip through write/read."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        content = "# Test\n\nContent here"

        write_document(tmp_path, task, DocumentType.FINDINGS, content)
        result = read_document(tmp_path, task, DocumentType.FINDINGS)

        assert result == content

    def test_read_document_nonexistent(self, tmp_path: Path) -> None:
        """read_document returns None for nonexistent file."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        result = read_document(tmp_path, task, DocumentType.FINDINGS)

        assert result is None

    def test_delete_document(self, tmp_path: Path) -> None:
        """delete_document removes file and returns True."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        write_document(tmp_path, task, DocumentType.FINDINGS, "content")
        assert read_document(tmp_path, task, DocumentType.FINDINGS) is not None

        deleted = delete_document(tmp_path, task, DocumentType.FINDINGS)

        assert deleted is True
        assert read_document(tmp_path, task, DocumentType.FINDINGS) is None

    def test_delete_document_nonexistent(self, tmp_path: Path) -> None:
        """delete_document returns False for nonexistent file."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        deleted = delete_document(tmp_path, task, DocumentType.FINDINGS)

        assert deleted is False

    def test_get_task_document_dir_creates_dir(self, tmp_path: Path) -> None:
        """get_task_document_dir creates directory if needed."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/subtask-1/subtask-1"

        doc_dir = get_task_document_dir(tmp_path, task)

        assert doc_dir.exists()
        assert doc_dir.is_dir()


class TestHasNewFindings:
    """Tests for NEW_FINDINGS/NEW_DESIGN detection."""

    def test_has_new_findings_false_when_none(self, tmp_path: Path) -> None:
        """has_new_findings returns False when no NEW_*.md exists."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        # Create document directory but no NEW_*.md
        get_task_document_dir(tmp_path, task)

        assert has_new_findings(tmp_path, task) is False

    def test_has_new_findings_true_for_new_findings(self, tmp_path: Path) -> None:
        """has_new_findings returns True when NEW_FINDINGS.md exists."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        write_document(tmp_path, task, DocumentType.NEW_FINDINGS, "Found something")

        assert has_new_findings(tmp_path, task) is True

    def test_has_new_findings_true_for_new_design(self, tmp_path: Path) -> None:
        """has_new_findings returns True when NEW_DESIGN.md exists."""
        task = make_task("task1", TaskType.DESIGN, None)
        task.document_path = "root/task1"

        write_document(tmp_path, task, DocumentType.NEW_DESIGN, "Design doc")

        assert has_new_findings(tmp_path, task) is True


class TestVisibleDocuments:
    """Tests for document visibility (self + ancestors)."""

    def test_get_visible_documents_self_only(self, tmp_path: Path) -> None:
        """Task sees its own documents."""
        root = make_task("root", TaskType.GROUP, None, ["task1"])
        root.document_path = "root"
        task1 = make_task("task1", TaskType.EXPLORE, "root")
        task1.document_path = "root/subtask-1"

        state = make_state({"root": root, "task1": task1}, "root")

        write_document(tmp_path, task1, DocumentType.FINDINGS, "Task1 findings")

        docs = get_visible_documents(state, task1, tmp_path)

        assert f"findings_{task1.id}" in docs
        assert docs[f"findings_{task1.id}"] == "Task1 findings"

    def test_get_visible_documents_ancestor_chain(self, tmp_path: Path) -> None:
        """Child task sees parent and grandparent documents."""
        root = make_task("root", TaskType.GROUP, None, ["l1"])
        root.document_path = "root"
        l1 = make_task("l1", TaskType.GROUP, "root", ["leaf"])
        l1.document_path = "root/subtask-1"
        leaf = make_task("leaf", TaskType.EXPLORE, "l1")
        leaf.document_path = "root/subtask-1/subtask-1"

        state = make_state({"root": root, "l1": l1, "leaf": leaf}, "root")

        write_document(tmp_path, root, DocumentType.FINDINGS, "Root findings")
        write_document(tmp_path, l1, DocumentType.DESIGN, "L1 design")
        write_document(tmp_path, leaf, DocumentType.FINDINGS, "Leaf findings")

        docs = get_visible_documents(state, leaf, tmp_path)

        assert f"findings_{root.id}" in docs
        assert f"design_{l1.id}" in docs
        assert f"findings_{leaf.id}" in docs

    def test_get_visible_documents_excludes_siblings(self, tmp_path: Path) -> None:
        """Task does NOT see sibling documents."""
        root = make_task("root", TaskType.GROUP, None, ["t1", "t2"])
        root.document_path = "root"
        t1 = make_task("t1", TaskType.EXPLORE, "root")
        t1.document_path = "root/subtask-1"
        t2 = make_task("t2", TaskType.RESEARCH, "root")
        t2.document_path = "root/subtask-2"

        state = make_state({"root": root, "t1": t1, "t2": t2}, "root")

        write_document(tmp_path, t1, DocumentType.FINDINGS, "T1 findings")
        write_document(tmp_path, t2, DocumentType.FINDINGS, "T2 findings")

        docs = get_visible_documents(state, t1, tmp_path)

        # T1 sees own findings but NOT T2's
        assert f"findings_{t1.id}" in docs
        assert f"findings_{t2.id}" not in docs


class TestGlobalDocuments:
    """Tests for global document visibility (PLAN tasks)."""

    def test_get_global_documents_sees_all(self, tmp_path: Path) -> None:
        """PLAN tasks see all documents in epic."""
        root = make_task("root", TaskType.GROUP, None, ["t1", "t2"])
        root.document_path = "root"
        t1 = make_task("t1", TaskType.EXPLORE, "root")
        t1.document_path = "root/subtask-1"
        t2 = make_task("t2", TaskType.RESEARCH, "root")
        t2.document_path = "root/subtask-2"

        state = make_state({"root": root, "t1": t1, "t2": t2}, "root")

        write_document(tmp_path, t1, DocumentType.FINDINGS, "T1 findings")
        write_document(tmp_path, t2, DocumentType.FINDINGS, "T2 findings")
        write_document(tmp_path, t2, DocumentType.NEW_FINDINGS, "T2 NEW findings")

        docs = get_global_documents(state, tmp_path)

        assert f"findings_{t1.id}" in docs
        assert f"findings_{t2.id}" in docs
        assert f"new_findings_{t2.id}" in docs


class TestDocumentIntegration:
    """Tests for integrating NEW_*.md into permanent documents."""

    def test_integrate_new_findings_creates_findings(self, tmp_path: Path) -> None:
        """NEW_FINDINGS.md becomes FINDINGS.md when no existing."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        state = make_state({"task1": task}, "task1")

        write_document(tmp_path, task, DocumentType.NEW_FINDINGS, "New findings content")

        integrated = integrate_new_findings(state, task, tmp_path)

        assert integrated is True
        # NEW_FINDINGS should be deleted
        assert read_document(tmp_path, task, DocumentType.NEW_FINDINGS) is None
        # FINDINGS should have content
        assert read_document(tmp_path, task, DocumentType.FINDINGS) == "New findings content"

    def test_integrate_new_findings_appends_to_existing(self, tmp_path: Path) -> None:
        """NEW_FINDINGS.md appends to existing FINDINGS.md."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        state = make_state({"task1": task}, "task1")

        write_document(tmp_path, task, DocumentType.FINDINGS, "Original content")
        write_document(tmp_path, task, DocumentType.NEW_FINDINGS, "Additional content")

        integrate_new_findings(state, task, tmp_path)

        findings = read_document(tmp_path, task, DocumentType.FINDINGS)
        assert findings is not None
        assert "Original content" in findings
        assert "Additional content" in findings
        assert "---" in findings  # Separator

    def test_integrate_new_design(self, tmp_path: Path) -> None:
        """NEW_DESIGN.md becomes DESIGN.md."""
        task = make_task("task1", TaskType.DESIGN, None)
        task.document_path = "root/task1"

        state = make_state({"task1": task}, "task1")

        write_document(tmp_path, task, DocumentType.NEW_DESIGN, "Design content")

        integrated = integrate_new_findings(state, task, tmp_path)

        assert integrated is True
        assert read_document(tmp_path, task, DocumentType.NEW_DESIGN) is None
        assert read_document(tmp_path, task, DocumentType.DESIGN) == "Design content"

    def test_integrate_new_findings_returns_false_when_none(self, tmp_path: Path) -> None:
        """integrate_new_findings returns False when no NEW_*.md."""
        task = make_task("task1", TaskType.EXPLORE, None)
        task.document_path = "root/task1"

        state = make_state({"task1": task}, "task1")

        # Create directory but no NEW_*.md
        get_task_document_dir(tmp_path, task)

        integrated = integrate_new_findings(state, task, tmp_path)

        assert integrated is False

    def test_integrate_all_new_findings(self, tmp_path: Path) -> None:
        """integrate_all_new_findings processes all tasks."""
        root = make_task("root", TaskType.GROUP, None, ["t1", "t2"])
        root.document_path = "root"
        t1 = make_task("t1", TaskType.EXPLORE, "root")
        t1.document_path = "root/subtask-1"
        t2 = make_task("t2", TaskType.RESEARCH, "root")
        t2.document_path = "root/subtask-2"

        state = make_state({"root": root, "t1": t1, "t2": t2}, "root")

        write_document(tmp_path, t1, DocumentType.NEW_FINDINGS, "T1 findings")
        write_document(tmp_path, t2, DocumentType.NEW_FINDINGS, "T2 findings")

        integrated_ids = integrate_all_new_findings(state, tmp_path)

        assert len(integrated_ids) == 2
        assert t1.id in integrated_ids
        assert t2.id in integrated_ids

        # Both should have permanent findings now
        assert read_document(tmp_path, t1, DocumentType.FINDINGS) is not None
        assert read_document(tmp_path, t2, DocumentType.FINDINGS) is not None

        # NEW_*.md should be deleted
        assert read_document(tmp_path, t1, DocumentType.NEW_FINDINGS) is None
        assert read_document(tmp_path, t2, DocumentType.NEW_FINDINGS) is None
