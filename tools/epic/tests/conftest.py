"""Shared fixtures for epic tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from epic.agent.events import AgentEvents
from epic.agent.metrics import AgentMetrics
from epic.document_store import DocumentStore
from epic.state import REQUIREMENTS_PATH, EpicState, Task, TaskStatus, TaskType
from epic.validation import validate_task_name

from .stubs import RecordingEmitter, StubTaskFactory


class MockConfigFactory:
    """Mock AgentConfigFactory for testing DocumentStore instantiation."""

    def __init__(self) -> None:
        # Create AgentEvents with no receiver (silent mode)
        self._events = AgentEvents(receiver=None)

    @property
    def events(self) -> AgentEvents:
        """Get the mock events instance."""
        return self._events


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


@pytest.fixture
def document_store(tmp_path: Path) -> DocumentStore:
    """Create DocumentStore with mock config factory and docs directory."""
    store = DocumentStore(tmp_path, MockConfigFactory(), meta_md="# Test Meta")  # type: ignore[arg-type]
    store.docs_dir.mkdir(parents=True, exist_ok=True)
    return store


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
        requirements_path=REQUIREMENTS_PATH,
        tasks=tasks,
        root_task_id=root_task_id,
        current_task_id=None,
        replan_count=0,
        branch=branch,
        agent_metrics=AgentMetrics(),
    )
