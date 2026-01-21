"""Document management for epic task hierarchy."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .state import EpicState, Task, TaskType, EPIC_DIR, EPIC_LOCAL_DIR


class DocumentType:
    """Document types for tasks."""
    FINDINGS = "FINDINGS.md"
    DESIGN = "DESIGN.md"
    NEW_FINDINGS = "NEW_FINDINGS.md"
    NEW_DESIGN = "NEW_DESIGN.md"


def get_local_dir(project_root: Path) -> Path:
    """Get .epic/local directory for gitignored files."""
    local_dir = project_root / EPIC_LOCAL_DIR
    local_dir.mkdir(parents=True, exist_ok=True)
    return local_dir


def ensure_epic_gitignore(project_root: Path) -> None:
    """Ensure .epic/.gitignore exists with local/ ignored."""
    epic_dir = project_root / EPIC_DIR
    epic_dir.mkdir(parents=True, exist_ok=True)

    gitignore_path = epic_dir / ".gitignore"
    if not gitignore_path.exists():
        gitignore_path.write_text("local/\n", encoding="utf-8")


def get_task_document_dir(project_root: Path, task: Task) -> Path:
    """Get document directory for a task."""
    doc_path = project_root / EPIC_DIR / task.document_path
    doc_path.mkdir(parents=True, exist_ok=True)
    return doc_path


def get_document_path(project_root: Path, task: Task, doc_type: str) -> Path:
    """Get path to a specific document for a task."""
    task_dir = get_task_document_dir(project_root, task)
    return task_dir / doc_type


def read_document(project_root: Path, task: Task, doc_type: str) -> Optional[str]:
    """Read a document for a task. Returns None if doesn't exist."""
    doc_path = get_document_path(project_root, task, doc_type)
    if not doc_path.exists():
        return None
    return doc_path.read_text(encoding="utf-8")


def write_document(project_root: Path, task: Task, doc_type: str, content: str) -> None:
    """Write a document for a task."""
    doc_path = get_document_path(project_root, task, doc_type)
    doc_path.write_text(content, encoding="utf-8")


def delete_document(project_root: Path, task: Task, doc_type: str) -> bool:
    """Delete a document for a task. Returns True if deleted."""
    doc_path = get_document_path(project_root, task, doc_type)
    if doc_path.exists():
        doc_path.unlink()
        return True
    return False


def has_new_findings(project_root: Path, task: Task) -> bool:
    """Check if task has NEW_FINDINGS.md or NEW_DESIGN.md."""
    return (
        get_document_path(project_root, task, DocumentType.NEW_FINDINGS).exists()
        or get_document_path(project_root, task, DocumentType.NEW_DESIGN).exists()
    )


def get_visible_documents(state: EpicState, task: Task, project_root: Path) -> dict[str, str]:
    """Get all visible documents for a task (self + ancestors).

    Returns dict with keys: findings_{task_id}, design_{task_id}
    Only includes documents that exist.
    """
    documents = {}

    # Get ancestors (parent chain to root)
    visible_tasks = [task] + state.get_ancestors(task)

    for visible_task in visible_tasks:
        # Read FINDINGS.md if exists
        findings = read_document(project_root, visible_task, DocumentType.FINDINGS)
        if findings:
            documents[f"findings_{visible_task.id}"] = findings

        # Read DESIGN.md if exists
        design = read_document(project_root, visible_task, DocumentType.DESIGN)
        if design:
            documents[f"design_{visible_task.id}"] = design

    return documents


def get_global_documents(state: EpicState, project_root: Path) -> dict[str, str]:
    """Get all documents from anywhere in .epic/ (global visibility for PLAN tasks).

    Unlike get_visible_documents which only returns ancestor docs, this returns
    ALL documents in the epic, enabling PLAN tasks to reason about the entire plan.

    Returns dict with keys: findings_{task_id}, design_{task_id}, new_findings_{task_id}, new_design_{task_id}
    Only includes documents that exist.
    """
    documents = {}

    for task in state.tasks.values():
        # Read FINDINGS.md if exists
        findings = read_document(project_root, task, DocumentType.FINDINGS)
        if findings:
            documents[f"findings_{task.id}"] = findings

        # Read DESIGN.md if exists
        design = read_document(project_root, task, DocumentType.DESIGN)
        if design:
            documents[f"design_{task.id}"] = design

        # Read NEW_FINDINGS.md if exists (not yet integrated)
        new_findings = read_document(project_root, task, DocumentType.NEW_FINDINGS)
        if new_findings:
            documents[f"new_findings_{task.id}"] = new_findings

        # Read NEW_DESIGN.md if exists (not yet integrated)
        new_design = read_document(project_root, task, DocumentType.NEW_DESIGN)
        if new_design:
            documents[f"new_design_{task.id}"] = new_design

    return documents


def integrate_new_findings(state: EpicState, task: Task, project_root: Path) -> bool:
    """Integrate NEW_*.md files into permanent documents for a single task.

    Returns True if any NEW_*.md files were found and integrated.
    """
    integrated = False

    # Integrate NEW_FINDINGS.md
    new_findings = read_document(project_root, task, DocumentType.NEW_FINDINGS)
    if new_findings:
        existing_findings = read_document(project_root, task, DocumentType.FINDINGS) or ""

        if existing_findings:
            # Append to existing
            combined = f"{existing_findings}\n\n---\n\n{new_findings}"
            write_document(project_root, task, DocumentType.FINDINGS, combined)
        else:
            # Create new
            write_document(project_root, task, DocumentType.FINDINGS, new_findings)

        delete_document(project_root, task, DocumentType.NEW_FINDINGS)
        integrated = True

    # Integrate NEW_DESIGN.md
    new_design = read_document(project_root, task, DocumentType.NEW_DESIGN)
    if new_design:
        existing_design = read_document(project_root, task, DocumentType.DESIGN) or ""

        if existing_design:
            # Append to existing
            combined = f"{existing_design}\n\n---\n\n{new_design}"
            write_document(project_root, task, DocumentType.DESIGN, combined)
        else:
            # Create new
            write_document(project_root, task, DocumentType.DESIGN, new_design)

        delete_document(project_root, task, DocumentType.NEW_DESIGN)
        integrated = True

    return integrated


def integrate_all_new_findings(state: EpicState, project_root: Path) -> list[str]:
    """Integrate all pending NEW_*.md files across all tasks.

    Scans entire task tree and integrates any NEW_FINDINGS.md or NEW_DESIGN.md
    files into their permanent counterparts. Used by PLAN tasks to ensure
    all findings are integrated before verification.

    Returns list of task IDs that had findings integrated.
    """
    integrated_task_ids = []

    for task in state.tasks.values():
        if integrate_new_findings(state, task, project_root):
            integrated_task_ids.append(task.id)

    return integrated_task_ids


def cleanup_task_documents(project_root: Path, task: Task) -> None:
    """Delete all documents for a task."""
    task_dir = get_task_document_dir(project_root, task)
    if task_dir.exists():
        for file in task_dir.iterdir():
            if file.is_file():
                file.unlink()
        task_dir.rmdir()


def cleanup_all_documents(project_root: Path) -> None:
    """Delete all epic documents except .epic/local."""
    epic_dir = project_root / EPIC_DIR
    if not epic_dir.exists():
        return

    for item in epic_dir.iterdir():
        if item.name == "local":
            continue
        if item.name == "state.json":
            continue

        if item.is_file():
            item.unlink()
        elif item.is_dir():
            # Recursively delete directory
            _delete_dir_recursive(item)


def _delete_dir_recursive(path: Path) -> None:
    """Recursively delete a directory."""
    for item in path.iterdir():
        if item.is_file():
            item.unlink()
        elif item.is_dir():
            _delete_dir_recursive(item)
    path.rmdir()


def create_task_document_path(state: EpicState, task: Task) -> str:
    """Generate document path for a task based on hierarchy.

    Returns relative path like "root" or "root/subtask-1" or "root/subtask-1/subtask-1-1"
    """
    if task.parent_id is None:
        return "root"

    # Build path from ancestors
    ancestors = state.get_ancestors(task)
    ancestors.reverse()  # Root first

    # Get sibling index
    parent = state.get_parent(task)
    if parent:
        sibling_index = parent.children.index(task.id) + 1
        path_parts = [ancestor.document_path for ancestor in ancestors]
        path_parts.append(f"subtask-{sibling_index}")
        return "/".join(path_parts)

    return "root"


def format_findings_template(task_description: str) -> str:
    """Generate FINDINGS.md template."""
    return f"""# Findings: {task_description}

## Summary
[1-2 sentence summary of key findings]

## Details
[Structured findings from investigation]

## Implications
[How these findings affect the plan or implementation]
"""


def format_design_template(task_description: str) -> str:
    """Generate DESIGN.md template."""
    return f"""# Design: {task_description}

## Approach
[High-level approach and strategy]

## Rationale
[Why this approach was chosen, trade-offs considered]

## Tasks
[Implementation tasks required by this design]
"""
