"""Tests for document management and hierarchy."""

from __future__ import annotations

from pathlib import Path

from epic.documents import (
    DocumentType,
    delete_document,
    get_global_documents,
    get_task_document_dir,
    get_visible_documents,
    has_documents,
    read_document,
    write_document,
)
from epic.state import TaskType

from .conftest import make_state, make_task


class TestDocumentPath:
    """Tests for document path generation using task names."""

    def test_get_document_path_root(self) -> None:
        """Root task has its name as document path."""
        root = make_task("root-id", TaskType.GROUP, None, name="root")
        state = make_state({"root-id": root}, "root-id")

        path = state.get_document_path(root)

        assert path == "root"

    def test_get_document_path_first_child(self) -> None:
        """First child has 'root/child-name' path."""
        root = make_task("root-id", TaskType.GROUP, None, ["child1"], name="root")
        child1 = make_task("child1", TaskType.RESEARCH, "root-id", name="research")

        state = make_state({"root-id": root, "child1": child1}, "root-id")

        path = state.get_document_path(child1)

        assert path == "root/research"

    def test_get_document_path_nested(self) -> None:
        """Nested tasks have correct hierarchical paths using task names.

        Path is derived from the hierarchy of task names:
        root -> level-one -> level-two
        Results in: "root/level-one/level-two"
        """
        root = make_task("root-id", TaskType.GROUP, None, ["l1"], name="root")
        l1 = make_task("l1", TaskType.GROUP, "root-id", ["l2"], name="level-one")
        l2 = make_task("l2", TaskType.RESEARCH, "l1", name="level-two")

        state = make_state({"root-id": root, "l1": l1, "l2": l2}, "root-id")

        path = state.get_document_path(l2)

        # Path is derived from task names in hierarchy
        assert path == "root/level-one/level-two"

    def test_get_document_path_sibling_names(self) -> None:
        """Sibling tasks have their own unique names in paths."""
        root = make_task("root-id", TaskType.GROUP, None, ["c1", "c2", "c3"], name="root")
        c1 = make_task("c1", TaskType.RESEARCH, "root-id", name="research")
        c2 = make_task("c2", TaskType.RESEARCH, "root-id", name="research-docs")
        c3 = make_task("c3", TaskType.DESIGN, "root-id", name="design-approach")

        state = make_state({"root-id": root, "c1": c1, "c2": c2, "c3": c3}, "root-id")

        assert state.get_document_path(c1) == "root/research"
        assert state.get_document_path(c2) == "root/research-docs"
        assert state.get_document_path(c3) == "root/design-approach"


class TestDocumentReadWrite:
    """Tests for reading and writing documents."""

    def test_write_and_read_document(self, tmp_path: Path) -> None:
        """Documents round-trip through write/read."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task = make_task("task1", TaskType.RESEARCH, "root", name="task-one")
        state = make_state({"root": root, "task1": task}, "root")

        content = "# Test\n\nContent here"

        write_document(tmp_path, state, task, DocumentType.FINDINGS, content)
        result = read_document(tmp_path, state, task, DocumentType.FINDINGS)

        assert result == content

    def test_read_document_nonexistent(self, tmp_path: Path) -> None:
        """read_document returns None for nonexistent file."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task = make_task("task1", TaskType.RESEARCH, "root", name="task-one")
        state = make_state({"root": root, "task1": task}, "root")

        result = read_document(tmp_path, state, task, DocumentType.FINDINGS)

        assert result is None

    def test_delete_document(self, tmp_path: Path) -> None:
        """delete_document removes file and returns True."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task = make_task("task1", TaskType.RESEARCH, "root", name="task-one")
        state = make_state({"root": root, "task1": task}, "root")

        write_document(tmp_path, state, task, DocumentType.FINDINGS, "content")
        assert read_document(tmp_path, state, task, DocumentType.FINDINGS) is not None

        deleted = delete_document(tmp_path, state, task, DocumentType.FINDINGS)

        assert deleted is True
        assert read_document(tmp_path, state, task, DocumentType.FINDINGS) is None

    def test_delete_document_nonexistent(self, tmp_path: Path) -> None:
        """delete_document returns False for nonexistent file."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task = make_task("task1", TaskType.RESEARCH, "root", name="task-one")
        state = make_state({"root": root, "task1": task}, "root")

        deleted = delete_document(tmp_path, state, task, DocumentType.FINDINGS)

        assert deleted is False

    def test_get_task_document_dir_creates_dir(self, tmp_path: Path) -> None:
        """get_task_document_dir creates directory if needed."""
        root = make_task("root", TaskType.GROUP, None, ["l1"], name="root")
        l1 = make_task("l1", TaskType.GROUP, "root", ["task1"], name="level-one")
        task = make_task("task1", TaskType.RESEARCH, "l1", name="nested-task")
        state = make_state({"root": root, "l1": l1, "task1": task}, "root")

        doc_dir = get_task_document_dir(tmp_path, state, task)

        assert doc_dir.exists()
        assert doc_dir.is_dir()


class TestHasDocuments:
    """Tests for FINDINGS/DESIGN detection."""

    def test_has_documents_false_when_none(self, tmp_path: Path) -> None:
        """has_documents returns False when no documents exist."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task = make_task("task1", TaskType.RESEARCH, "root", name="task-one")
        state = make_state({"root": root, "task1": task}, "root")

        get_task_document_dir(tmp_path, state, task)

        assert has_documents(tmp_path, state, task) is False

    def test_has_documents_true_for_findings(self, tmp_path: Path) -> None:
        """has_documents returns True when FINDINGS.md exists."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task = make_task("task1", TaskType.RESEARCH, "root", name="task-one")
        state = make_state({"root": root, "task1": task}, "root")

        write_document(tmp_path, state, task, DocumentType.FINDINGS, "Found something")

        assert has_documents(tmp_path, state, task) is True

    def test_has_documents_true_for_design(self, tmp_path: Path) -> None:
        """has_documents returns True when DESIGN.md exists."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task = make_task("task1", TaskType.DESIGN, "root", name="task-one")
        state = make_state({"root": root, "task1": task}, "root")

        write_document(tmp_path, state, task, DocumentType.DESIGN, "Design doc")

        assert has_documents(tmp_path, state, task) is True


class TestVisibleDocuments:
    """Tests for document visibility (self + ancestors)."""

    def test_get_visible_documents_self_only(self, tmp_path: Path) -> None:
        """Task sees its own documents."""
        root = make_task("root", TaskType.GROUP, None, ["task1"], name="root")
        task1 = make_task("task1", TaskType.RESEARCH, "root", name="subtask-one")
        state = make_state({"root": root, "task1": task1}, "root")

        write_document(tmp_path, state, task1, DocumentType.FINDINGS, "Task1 findings")

        docs = get_visible_documents(state, task1, tmp_path)

        assert f"findings_{task1.id}" in docs
        assert docs[f"findings_{task1.id}"] == "Task1 findings"

    def test_get_visible_documents_ancestor_chain(self, tmp_path: Path) -> None:
        """Child task sees parent and grandparent documents."""
        root = make_task("root", TaskType.GROUP, None, ["l1"], name="root")
        l1 = make_task("l1", TaskType.GROUP, "root", ["leaf"], name="level-one")
        leaf = make_task("leaf", TaskType.RESEARCH, "l1", name="leaf-task")
        state = make_state({"root": root, "l1": l1, "leaf": leaf}, "root")

        write_document(tmp_path, state, root, DocumentType.FINDINGS, "Root findings")
        write_document(tmp_path, state, l1, DocumentType.DESIGN, "L1 design")
        write_document(tmp_path, state, leaf, DocumentType.FINDINGS, "Leaf findings")

        docs = get_visible_documents(state, leaf, tmp_path)

        assert f"findings_{root.id}" in docs
        assert f"design_{l1.id}" in docs
        assert f"findings_{leaf.id}" in docs

    def test_get_visible_documents_excludes_siblings(self, tmp_path: Path) -> None:
        """Task does NOT see sibling documents."""
        root = make_task("root", TaskType.GROUP, None, ["t1", "t2"], name="root")
        t1 = make_task("t1", TaskType.RESEARCH, "root", name="task-one")
        t2 = make_task("t2", TaskType.RESEARCH, "root", name="task-two")
        state = make_state({"root": root, "t1": t1, "t2": t2}, "root")

        write_document(tmp_path, state, t1, DocumentType.FINDINGS, "T1 findings")
        write_document(tmp_path, state, t2, DocumentType.FINDINGS, "T2 findings")

        docs = get_visible_documents(state, t1, tmp_path)

        # T1 sees own findings but NOT T2's
        assert f"findings_{t1.id}" in docs
        assert f"findings_{t2.id}" not in docs


class TestGlobalDocuments:
    """Tests for global document visibility (PLAN tasks)."""

    def test_get_global_documents_sees_all(self, tmp_path: Path) -> None:
        """PLAN tasks see all documents in epic."""
        root = make_task("root", TaskType.GROUP, None, ["t1", "t2"], name="root")
        t1 = make_task("t1", TaskType.RESEARCH, "root", name="task-one")
        t2 = make_task("t2", TaskType.RESEARCH, "root", name="task-two")
        state = make_state({"root": root, "t1": t1, "t2": t2}, "root")

        write_document(tmp_path, state, t1, DocumentType.FINDINGS, "T1 findings")
        write_document(tmp_path, state, t2, DocumentType.FINDINGS, "T2 findings")

        docs = get_global_documents(state, tmp_path)

        assert f"findings_{t1.id}" in docs
        assert f"findings_{t2.id}" in docs
