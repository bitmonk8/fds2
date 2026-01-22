"""Shared fixtures for epic tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from epic.agent.metrics import AgentMetrics
from epic.documents import DocumentType
from epic.state import EpicState, Task, TaskStatus, TaskType
from epic.validation import validate_task_name

from .stubs import RecordingEmitter, StubTaskFactory


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    """Create minimal project structure with git repo."""
    epic_dir = tmp_path / ".epic"
    epic_dir.mkdir()
    (epic_dir / "REQUIREMENTS.md").write_text("Test requirements")

    # Initialize git repo (orchestrator checks this)
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )
    # Create initial commit
    (tmp_path / "README.md").write_text("Test project")
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )

    return tmp_path


@pytest.fixture
def recording_emitter() -> RecordingEmitter:
    """Create a fresh recording emitter."""
    return RecordingEmitter()


@pytest.fixture
def stub_factory() -> StubTaskFactory:
    """Create a fresh stub task factory configured for success."""
    return StubTaskFactory().all_succeed()


def make_task(
    task_id: str,
    task_type: TaskType,
    parent_id: str | None,
    children: list[str] | None = None,
    status: TaskStatus = TaskStatus.PENDING,
    description: str | None = None,
    name: str | None = None,
) -> Task:
    """Helper to create Task with defaults.

    When name is provided, it is validated against naming constraints.
    When name is not provided, task_id is used (not validated, allows test flexibility).
    """
    task_name = name or task_id
    if name is not None:
        valid, error = validate_task_name(name)
        if not valid:
            raise ValueError(f"Invalid task name '{name}': {error}")
    return Task(
        id=task_id,
        type=task_type,
        name=task_name,
        description=description or f"Task {task_id}",
        status=status,
        parent_id=parent_id,
        children=children or [],
        verification_criteria=[],
        documents_produced=False,
    )


def make_state(
    tasks: dict[str, Task],
    root_task_id: str,
    branch: str = "epic/test",
) -> EpicState:
    """Helper to create EpicState with defaults."""
    return EpicState(
        schema_version=7,
        epic_run_id="test_run",
        requirements_path=".epic/REQUIREMENTS.md",
        tasks=tasks,
        root_task_id=root_task_id,
        current_task_id=None,
        replan_count=0,
        branch=branch,
        agent_metrics=AgentMetrics(),
    )


def create_findings_file(
    project_root: Path,
    state: EpicState,
    task: Task,
    content: str = "Found something",
    doc_type: str = DocumentType.NEW_FINDINGS,
) -> Path:
    """Create a findings file for a task in the .epic directory.

    Helper to simplify test setup when tasks need NEW_FINDINGS.md or NEW_DESIGN.md.
    Creates the directory structure if needed.

    Args:
        project_root: The project root path (typically tmp_path fixture)
        state: The epic state (needed to compute document path)
        task: The task to create findings for
        content: Content to write to the file
        doc_type: Document type (NEW_FINDINGS or NEW_DESIGN)

    Returns:
        Path to the created file
    """
    task_dir = project_root / ".epic" / state.get_document_path(task)
    task_dir.mkdir(parents=True, exist_ok=True)
    file_path = task_dir / doc_type
    file_path.write_text(content)
    return file_path
