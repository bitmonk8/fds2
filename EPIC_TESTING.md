# Epic Testing Strategy

Investigation findings for testing the epic orchestration tool without TUI/AI-specific tests.

## Executive Summary

Epic's orchestrator IS testable with **stub tasks** that return predetermined `TaskExecutionResult` values. One code change required: inject a task factory into `Orchestrator.__init__()`.

**Testing philosophy:** Stubs > Fakes > Mocks (per Thea's guide)

**Testable areas (priority order):**
1. **Orchestrator coordination** - depth-first execution, state transitions, GROUP completion, replan triggers, failure handling
2. State management and persistence
3. Metrics tracking
4. Event system
5. Document hierarchy

**Code change required:** Add `task_factory` parameter to `Orchestrator` (~20 lines).

Estimated: ~500-600 lines of test code (within 33% budget).

---

## 1. Orchestrator Testing with Stub Tasks (Primary Focus)

### Testing Philosophy: Stubs > Fakes > Mocks

Per [Thea's testing guide](https://blog.thea.codes/my-python-testing-style-guide/):
- **Stub**: Returns canned responses, no real behavior
- **Fake**: Working implementation with shortcuts (e.g., in-memory DB)
- **Mock**: Records calls, verifies interactions

For orchestrator testing, **stubs are ideal** - we control exactly what each task returns and verify the orchestrator's coordination logic.

### What We Can Test

The orchestrator's main loop consumes `TaskExecutionResult`:

| Result Field | Orchestrator Behavior |
|--------------|----------------------|
| `success` | Determines success vs failure path |
| `status` | Assigned to `task.status` |
| `documents_produced` | Triggers replan check via `has_new_findings()` |
| `error_message` | Logged, passed to replan handlers |

With stub tasks, we can test:
- Depth-first task execution order
- State transitions (PENDING → RUNNING → COMPLETED/FAILED)
- GROUP task auto-completion when children complete
- Replan triggering when `documents_produced=True`
- Failure handling and retry logic
- Resume from saved state

### Required Code Change: Task Factory Injection

Current `_create_task_instance()` hardcodes task classes. Add a factory parameter:

```python
# orchestrator.py - Modified
from typing import Callable, Protocol

class TaskFactory(Protocol):
    """Protocol for task creation - enables stub injection."""
    def __call__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        agent_factory: AgentFactory,
        emitter: EventEmitter,
    ) -> BaseTask: ...

def default_task_factory(
    state: EpicState,
    task: Task,
    project_root: Path,
    agent_factory: AgentFactory,
    emitter: EventEmitter,
) -> BaseTask:
    """Default factory - creates real task instances."""
    if task.type == TaskType.EXPLORE:
        return ExploreTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.RESEARCH:
        return ResearchTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.DESIGN:
        return DesignTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.IMPLEMENTATION:
        return ImplementationTask(state, task, project_root, agent_factory, emitter)
    elif task.type == TaskType.PLAN:
        return PlanTask(state, task, project_root, agent_factory, emitter)
    else:
        raise OrchestratorError(f"Unknown task type: {task.type}")

class Orchestrator:
    def __init__(
        self,
        project_root: Path,
        requirements: str,
        emitter: EventEmitter,
        branch: str | None = None,
        task_factory: TaskFactory | None = None,  # NEW
    ):
        ...
        self._task_factory = task_factory or default_task_factory

    def _create_task_instance(self, state: EpicState, task: Task) -> BaseTask:
        return self._task_factory(
            state, task, self.project_root, self.agent_factory, self.emitter
        )
```

### Stub Task Implementation

```python
# tests/stubs/stub_task.py
from tasks.base import BaseTask, TaskExecutionResult
from state import TaskStatus, TaskType

class StubTask(BaseTask):
    """Stub task that returns predetermined results."""

    def __init__(
        self,
        state,
        task,
        project_root,
        agent_factory,
        emitter,
        result: TaskExecutionResult,
    ):
        super().__init__(state, task, project_root, agent_factory, emitter)
        self._result = result
        self.execute_called = False

    async def execute(self) -> TaskExecutionResult:
        self.execute_called = True
        return self._result

    async def verify(self) -> tuple[bool, str | None]:
        return (self._result.success, self._result.error_message)

    # --- Factory methods for common scenarios ---

    @staticmethod
    def success() -> TaskExecutionResult:
        """Task completes successfully, no findings."""
        return TaskExecutionResult(
            success=True,
            status=TaskStatus.COMPLETED,
            documents_produced=False,
            error_message=None,
        )

    @staticmethod
    def success_with_findings() -> TaskExecutionResult:
        """Task completes successfully WITH findings (triggers replan)."""
        return TaskExecutionResult(
            success=True,
            status=TaskStatus.COMPLETED,
            documents_produced=True,
            error_message=None,
        )

    @staticmethod
    def failure(error: str = "Task failed") -> TaskExecutionResult:
        """Task fails without findings."""
        return TaskExecutionResult(
            success=False,
            status=TaskStatus.FAILED,
            documents_produced=False,
            error_message=error,
        )

    @staticmethod
    def failure_with_findings(error: str = "Task failed") -> TaskExecutionResult:
        """Task fails WITH findings (replan with context)."""
        return TaskExecutionResult(
            success=False,
            status=TaskStatus.FAILED,
            documents_produced=True,
            error_message=error,
        )

    @staticmethod
    def needs_retry(error: str = "Transient error") -> TaskExecutionResult:
        """Task fails but should be retried (not FAILED status)."""
        return TaskExecutionResult(
            success=False,
            status=TaskStatus.PENDING,  # Will be retried
            documents_produced=False,
            error_message=error,
        )
```

### Stub Task Factory

```python
# tests/stubs/stub_task.py (continued)
from state import Task, TaskType, EpicState

class StubTaskFactory:
    """Factory that creates StubTasks with configurable results."""

    def __init__(self):
        self._results_by_id: dict[str, TaskExecutionResult] = {}
        self._results_by_type: dict[TaskType, TaskExecutionResult] = {}
        self._default_result = StubTask.success()
        self._created_tasks: list[StubTask] = []
        self._execution_order: list[str] = []

    # --- Configuration methods ---

    def set_result(self, task_id: str, result: TaskExecutionResult) -> "StubTaskFactory":
        """Configure result for a specific task ID."""
        self._results_by_id[task_id] = result
        return self  # Fluent API

    def set_type_result(self, task_type: TaskType, result: TaskExecutionResult) -> "StubTaskFactory":
        """Configure default result for all tasks of a type."""
        self._results_by_type[task_type] = result
        return self

    def set_default(self, result: TaskExecutionResult) -> "StubTaskFactory":
        """Set default result for unconfigured tasks."""
        self._default_result = result
        return self

    # --- Convenience configuration ---

    def all_succeed(self) -> "StubTaskFactory":
        """All tasks succeed without findings."""
        self._default_result = StubTask.success()
        return self

    def all_succeed_with_findings(self) -> "StubTaskFactory":
        """All tasks succeed with findings (triggers replans)."""
        self._default_result = StubTask.success_with_findings()
        return self

    def implementation_fails(self, error: str = "Build failed") -> "StubTaskFactory":
        """All IMPLEMENTATION tasks fail."""
        self._results_by_type[TaskType.IMPLEMENTATION] = StubTask.failure(error)
        return self

    def implementation_finds_issues(self) -> "StubTaskFactory":
        """IMPLEMENTATION tasks succeed but produce findings."""
        self._results_by_type[TaskType.IMPLEMENTATION] = StubTask.success_with_findings()
        return self

    # --- Factory method ---

    def __call__(
        self,
        state: EpicState,
        task: Task,
        project_root,
        agent_factory,
        emitter,
    ) -> StubTask:
        # Priority: task ID > task type > default
        result = (
            self._results_by_id.get(task.id)
            or self._results_by_type.get(task.type)
            or self._default_result
        )
        stub = StubTask(state, task, project_root, agent_factory, emitter, result)

        # Track for assertions
        self._created_tasks.append(stub)
        original_execute = stub.execute

        async def tracked_execute():
            self._execution_order.append(task.id)
            return await original_execute()

        stub.execute = tracked_execute
        return stub

    # --- Assertion helpers ---

    @property
    def execution_order(self) -> list[str]:
        """Task IDs in execution order."""
        return self._execution_order

    @property
    def created_tasks(self) -> list[StubTask]:
        return self._created_tasks

    def was_executed(self, task_id: str) -> bool:
        return task_id in self._execution_order
```

### Usage Examples

```python
# All tasks succeed (simple happy path)
factory = StubTaskFactory().all_succeed()

# Implementation tasks fail, others succeed
factory = StubTaskFactory().all_succeed().implementation_fails("Syntax error on line 42")

# Specific task produces findings
factory = (
    StubTaskFactory()
    .all_succeed()
    .set_result("impl_003", StubTask.success_with_findings())
)

# Complex scenario: first impl fails, second succeeds
factory = (
    StubTaskFactory()
    .all_succeed()
    .set_result("impl_001", StubTask.failure("Build failed"))
    .set_result("impl_002", StubTask.success())
)
```

### Recording Emitter

```python
# tests/stubs.py (continued)
from events import Event
from event_emitter import EventEmitter

class RecordingEmitter(EventEmitter):
    """Captures all events for test assertions."""

    def __init__(self):
        self.events: list[Event] = []

    def emit(self, event: Event) -> None:
        self.events.append(event)

    def get_events_of_type(self, event_type: type) -> list[Event]:
        return [e for e in self.events if isinstance(e, event_type)]

    def clear(self) -> None:
        self.events.clear()
```

### Test: Depth-First Execution Order

```python
# tests/test_orchestrator.py
import pytest
from pathlib import Path
from state import Task, TaskType, TaskStatus, EpicState
from agent.metrics import AgentMetrics
from orchestrator import Orchestrator
from tests.stubs import StubTaskFactory, RecordingEmitter

@pytest.fixture
def project_root(tmp_path):
    """Minimal project structure."""
    epic_dir = tmp_path / ".epic"
    epic_dir.mkdir()
    (epic_dir / "requirements.md").write_text("Test requirements")
    # Initialize git repo (orchestrator checks this)
    import subprocess
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path)
    return tmp_path

def make_task(id: str, type: TaskType, parent_id: str | None, children: list[str]) -> Task:
    """Helper to create Task with defaults."""
    return Task(
        id=id,
        type=type,
        description=f"Task {id}",
        status=TaskStatus.PENDING,
        parent_id=parent_id,
        children=children,
        document_path=f".epic/{id}",
    )

@pytest.mark.asyncio
async def test_orchestrator_depth_first_execution(project_root):
    """Tasks execute in depth-first order."""
    # Tree: root -> [a -> [a1, a2], b]
    # Expected order: a, a1, a2, b
    root = make_task("root", TaskType.GROUP, None, ["a", "b"])
    root.status = TaskStatus.RUNNING
    a = make_task("a", TaskType.EXPLORE, "root", ["a1", "a2"])
    a1 = make_task("a1", TaskType.RESEARCH, "a", [])
    a2 = make_task("a2", TaskType.DESIGN, "a", [])
    b = make_task("b", TaskType.PLAN, "root", [])

    state = EpicState(
        tasks={t.id: t for t in [root, a, a1, a2, b]},
        root_task_id="root",
        current_task_id=None,
        agent_metrics=AgentMetrics(),
        branch="epic/test",
        replan_count=0,
        created_at="2025-01-01T00:00:00",
        updated_at="2025-01-01T00:00:00",
        epic_run_id="test_run",
    )

    # Setup stubs
    stub_factory = StubTaskFactory()
    stub_factory.set_all_success()
    emitter = RecordingEmitter()

    orchestrator = Orchestrator(
        project_root=project_root,
        requirements="Test",
        emitter=emitter,
        branch="epic/test",
        task_factory=stub_factory,
    )
    # Inject pre-built state (bypass normal initialization)
    orchestrator._state = state
    orchestrator.agent_factory = ...  # Minimal stub

    await orchestrator._run_from_state()

    # Verify execution order
    assert stub_factory.execution_order == ["a", "a1", "a2", "b"]

@pytest.mark.asyncio
async def test_orchestrator_group_auto_completion(project_root):
    """GROUP tasks complete when all children complete."""
    root = make_task("root", TaskType.GROUP, None, ["child1", "child2"])
    root.status = TaskStatus.RUNNING
    child1 = make_task("child1", TaskType.EXPLORE, "root", [])
    child2 = make_task("child2", TaskType.RESEARCH, "root", [])

    state = EpicState(
        tasks={"root": root, "child1": child1, "child2": child2},
        root_task_id="root",
        ...
    )

    stub_factory = StubTaskFactory()
    stub_factory.set_all_success()
    emitter = RecordingEmitter()

    orchestrator = Orchestrator(
        project_root=project_root,
        requirements="Test",
        emitter=emitter,
        task_factory=stub_factory,
    )
    orchestrator._state = state

    await orchestrator._run_from_state()

    # Verify GROUP completed
    assert state.get_task("root").status == TaskStatus.COMPLETED

@pytest.mark.asyncio
async def test_orchestrator_replan_on_new_findings(project_root):
    """Replan triggered when task produces documents."""
    root = make_task("root", TaskType.GROUP, None, ["impl"])
    root.status = TaskStatus.RUNNING
    impl = make_task("impl", TaskType.IMPLEMENTATION, "root", [])

    state = EpicState(
        tasks={"root": root, "impl": impl},
        root_task_id="root",
        ...
    )

    stub_factory = StubTaskFactory()
    # Implementation succeeds WITH findings
    stub_factory.set_result("impl", TaskExecutionResult(
        success=True,
        status=TaskStatus.COMPLETED,
        documents_produced=True,  # Triggers replan!
        error_message=None,
    ))
    emitter = RecordingEmitter()

    orchestrator = Orchestrator(
        project_root=project_root,
        requirements="Test",
        emitter=emitter,
        task_factory=stub_factory,
    )
    orchestrator._state = state

    await orchestrator._run_from_state()

    # Verify replan was triggered (new PLAN task created)
    from events import ReplanStartedEvent
    replan_events = emitter.get_events_of_type(ReplanStartedEvent)
    assert len(replan_events) >= 1

@pytest.mark.asyncio
async def test_orchestrator_failure_handling(project_root):
    """Failed tasks trigger replan with error context."""
    root = make_task("root", TaskType.GROUP, None, ["impl"])
    root.status = TaskStatus.RUNNING
    impl = make_task("impl", TaskType.IMPLEMENTATION, "root", [])

    state = EpicState(
        tasks={"root": root, "impl": impl},
        root_task_id="root",
        ...
    )

    stub_factory = StubTaskFactory()
    stub_factory.set_result("impl", TaskExecutionResult(
        success=False,
        status=TaskStatus.FAILED,
        documents_produced=False,
        error_message="Build failed: syntax error",
    ))
    emitter = RecordingEmitter()

    orchestrator = Orchestrator(...)
    orchestrator._state = state

    await orchestrator._run_from_state()

    # Verify task marked failed
    assert state.get_task("impl").status == TaskStatus.FAILED
    # Verify replan triggered
    from events import ReplanStartedEvent
    assert len(emitter.get_events_of_type(ReplanStartedEvent)) >= 1

---

## 2. State Management Tests

### Highly Testable (Pure Functions)

```python
# tests/test_state.py
def test_task_serialization_roundtrip():
    """Task.to_dict() -> Task.from_dict() preserves all fields."""
    task = Task(
        id="task_001",
        type=TaskType.EXPLORE,
        description="Explore codebase",
        status=TaskStatus.PENDING,
        parent_id=None,
        children=["child_1", "child_2"],
        document_path=".epic/explore",
        documents_produced=True,
        retry_count=2,
        verification_attempts=1,
        replan_history=[{"reason": "test"}],
    )
    restored = Task.from_dict(task.to_dict())
    assert restored == task

def test_task_from_dict_backward_compatibility():
    """Old state files without new fields load with defaults."""
    old_dict = {
        "id": "task_001",
        "type": "EXPLORE",
        "description": "test",
        "status": "PENDING",
        "parent_id": None,
        "children": [],
        "document_path": ".epic/test",
        # Missing: documents_produced, retry_count, verification_attempts, replan_history
    }
    task = Task.from_dict(old_dict)
    assert task.documents_produced is False
    assert task.retry_count == 0
    assert task.verification_attempts == 0
    assert task.replan_history == []

def test_epic_state_get_next_pending_task_depth_first():
    """Tasks execute in depth-first order."""
    # Build tree: root -> [a -> [a1, a2], b]
    # Expected order: a, a1, a2, b
    root = Task(id="root", type=TaskType.GROUP, ...)
    a = Task(id="a", type=TaskType.EXPLORE, parent_id="root", children=["a1", "a2"], ...)
    a1 = Task(id="a1", type=TaskType.RESEARCH, parent_id="a", ...)
    a2 = Task(id="a2", type=TaskType.DESIGN, parent_id="a", ...)
    b = Task(id="b", type=TaskType.PLAN, parent_id="root", ...)

    state = EpicState(tasks={t.id: t for t in [root, a, a1, a2, b]}, ...)

    # First pending should be 'a' (first child of root)
    assert state.get_next_pending_task().id == "a"

def test_epic_state_complete_finished_group_tasks():
    """GROUP tasks auto-complete when all children complete."""
    group = Task(id="group", type=TaskType.GROUP, status=TaskStatus.RUNNING,
                 children=["c1", "c2"], ...)
    c1 = Task(id="c1", status=TaskStatus.COMPLETED, parent_id="group", ...)
    c2 = Task(id="c2", status=TaskStatus.COMPLETED, parent_id="group", ...)

    state = EpicState(tasks={"group": group, "c1": c1, "c2": c2}, ...)
    state.complete_finished_group_tasks()

    assert state.get_task("group").status == TaskStatus.COMPLETED

def test_reset_running_tasks():
    """RUNNING tasks become PENDING on load (crash recovery)."""
    task = Task(id="t1", status=TaskStatus.RUNNING, ...)
    state = EpicState(tasks={"t1": task}, current_task_id="t1", ...)

    # Simulate load behavior
    from state import _reset_running_tasks
    _reset_running_tasks(state)

    assert state.get_task("t1").status == TaskStatus.PENDING

def test_load_state_version_mismatch(tmp_path):
    """StateVersionError raised for incompatible schema."""
    state_file = tmp_path / ".epic" / "state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text('{"schema_version": 1}')  # Old version

    from state import load_state, StateVersionError
    with pytest.raises(StateVersionError):
        load_state(tmp_path)
```

---

## 3. Metrics Tests

```python
# tests/test_metrics.py
from agent.metrics import ModelMetrics, AgentMetrics

def test_model_metrics_serialization():
    """ModelMetrics round-trips through dict."""
    metrics = ModelMetrics(
        input_tokens=1000, output_tokens=500, cached_tokens=200,
        sessions=5, cost_usd=0.05
    )
    restored = ModelMetrics.from_dict(metrics.to_dict())
    assert restored == metrics

def test_agent_metrics_record_invocation():
    """Tokens and costs accumulate correctly."""
    metrics = AgentMetrics()
    metrics.record_invocation("sonnet", 100, 50, 10, 0.001)
    metrics.record_invocation("sonnet", 200, 100, 20, 0.002)

    assert metrics.sonnet.input_tokens == 300
    assert metrics.sonnet.output_tokens == 150
    assert metrics.sonnet.cached_tokens == 30
    assert metrics.sonnet.sessions == 2
    assert metrics.sonnet.cost_usd == pytest.approx(0.003)

def test_agent_metrics_total_cost():
    """Cost aggregates across all model families."""
    metrics = AgentMetrics()
    metrics.record_invocation("haiku", 100, 50, 0, 0.0001)
    metrics.record_invocation("sonnet", 100, 50, 0, 0.001)
    metrics.record_invocation("opus", 100, 50, 0, 0.01)

    assert metrics.total_cost_usd == pytest.approx(0.0111)
    assert metrics.total_sessions == 3

def test_agent_metrics_from_empty_dict():
    """Fresh metrics have zero values."""
    metrics = AgentMetrics.from_dict({})
    assert metrics.total_input_tokens == 0
    assert metrics.total_cost_usd == 0.0
```

---

## 4. Event System Tests

```python
# tests/test_events.py
from events import (
    Event, TaskStartedEvent, TaskCompletedEvent, TaskTreeUpdatedEvent
)
from event_emitter import NullEmitter, CompositeEmitter
from tests.fakes.recording_emitter import RecordingEmitter

def test_event_has_timestamp():
    """Events auto-generate ISO timestamp."""
    event = TaskStartedEvent(task_id="t1", task_type="EXPLORE", description="test")
    assert event.timestamp is not None
    assert "T" in event.timestamp  # ISO format

def test_task_started_event_fields():
    """TaskStartedEvent captures task identity."""
    event = TaskStartedEvent(
        task_id="task_001",
        task_type="IMPLEMENTATION",
        description="Implement feature X",
    )
    assert event.task_id == "task_001"
    assert event.task_type == "IMPLEMENTATION"

def test_null_emitter_no_side_effects():
    """NullEmitter.emit() does nothing (no exceptions)."""
    emitter = NullEmitter()
    emitter.emit(TaskStartedEvent(task_id="t1", task_type="X", description="Y"))
    # No assertion needed - just verify no exception

def test_composite_emitter_forwards_to_all():
    """CompositeEmitter broadcasts to multiple emitters."""
    r1 = RecordingEmitter()
    r2 = RecordingEmitter()
    composite = CompositeEmitter([r1, r2])

    event = TaskStartedEvent(task_id="t1", task_type="X", description="Y")
    composite.emit(event)

    assert len(r1.events) == 1
    assert len(r2.events) == 1
    assert r1.events[0] is event
    assert r2.events[0] is event

def test_convenience_methods_emit_correct_types():
    """Emitter convenience methods create correct event types."""
    emitter = RecordingEmitter()
    emitter.task_started("t1", "EXPLORE", "desc")
    emitter.task_completed("t1", "EXPLORE", "desc", True, None)

    assert isinstance(emitter.events[0], TaskStartedEvent)
    assert isinstance(emitter.events[1], TaskCompletedEvent)
```

---

## 5. Document Hierarchy Tests

```python
# tests/test_documents.py
from documents import (
    create_task_document_path, get_visible_documents,
    has_new_findings, read_document, write_document
)

def test_create_task_document_path():
    """Path reflects task hierarchy."""
    # Task at root/explore/research
    state = create_nested_state()  # Helper
    task = state.get_task("research_001")

    path = create_task_document_path(state, task)
    assert "explore" in str(path)
    assert "research" in str(path)

def test_get_visible_documents_ancestor_chain(tmp_path):
    """Child task sees parent and grandparent documents."""
    # Setup: grandparent has FINDINGS.md, parent has DESIGN.md
    epic_dir = tmp_path / ".epic"
    (epic_dir / "explore").mkdir(parents=True)
    (epic_dir / "explore" / "FINDINGS.md").write_text("Explore findings")
    (epic_dir / "explore" / "design").mkdir()
    (epic_dir / "explore" / "design" / "DESIGN.md").write_text("Design doc")
    (epic_dir / "explore" / "design" / "impl").mkdir()

    state = create_three_level_state()  # explore -> design -> impl
    impl_task = state.get_task("impl_001")

    docs = get_visible_documents(state, impl_task, tmp_path)

    assert "findings_explore" in docs or any("findings" in k.lower() for k in docs)
    assert "design_design" in docs or any("design" in k.lower() for k in docs)

def test_has_new_findings(tmp_path):
    """Detects NEW_FINDINGS.md existence."""
    task_dir = tmp_path / ".epic" / "task"
    task_dir.mkdir(parents=True)

    assert not has_new_findings(task_dir)

    (task_dir / "NEW_FINDINGS.md").write_text("Found something")
    assert has_new_findings(task_dir)

def test_write_and_read_document(tmp_path):
    """Documents round-trip through write/read."""
    doc_path = tmp_path / "test.md"
    content = "# Test\n\nContent here"

    write_document(doc_path, content)
    assert read_document(doc_path) == content
```

---

## 6. Test Code Ratio Enforcement

### Tool: `pygount`

```bash
pip install pygount
```

### Check Script: `tools/epic/scripts/check_test_ratio.py`

```python
#!/usr/bin/env python3
"""Fail build if test code exceeds 33% of production code."""
import subprocess
import json
import sys
from pathlib import Path

THRESHOLD = 33

def count_loc(path: str) -> int:
    result = subprocess.run(
        ["pygount", "--format=json", path],
        capture_output=True, text=True
    )
    data = json.loads(result.stdout)
    return sum(item.get("sourceCount", 0) for item in data)

def main():
    epic_root = Path(__file__).parent.parent
    prod_loc = count_loc(str(epic_root))
    test_loc = count_loc(str(epic_root / "tests"))
    prod_loc = prod_loc - test_loc

    ratio = (test_loc / prod_loc * 100) if prod_loc > 0 else 0

    print(f"Production LOC: {prod_loc}")
    print(f"Test LOC: {test_loc}")
    print(f"Ratio: {ratio:.1f}%")

    if ratio > THRESHOLD:
        print(f"FAIL: Test code ({ratio:.1f}%) exceeds {THRESHOLD}% threshold")
        sys.exit(1)
    print(f"OK: Test code within {THRESHOLD}% limit")

if __name__ == "__main__":
    main()
```

---

## 7. Recommended Test File Structure

```
tools/epic/tests/
├── __init__.py
├── conftest.py                    # Shared fixtures (make_task, project_root, etc.)
├── stubs/
│   ├── __init__.py
│   ├── stub_task.py               # StubTask, StubTaskFactory (~80 lines)
│   └── recording_emitter.py       # RecordingEmitter (~30 lines)
├── test_orchestrator.py           # ~150 lines - coordination logic
├── test_state.py                  # ~100 lines - state management
├── test_metrics.py                # ~60 lines - token/cost tracking
├── test_events.py                 # ~80 lines - event system
└── test_documents.py              # ~60 lines - document hierarchy
                                   # Total: ~450 lines + ~110 stubs
```

---

## 8. Bug Handling During Test Implementation

**Goal: Improve codebase quality, not accumulate passing tests.**

When tests reveal bugs:

### Easy Fixes
Fix immediately. The test that found the bug becomes the regression test.

### Complex Bugs
1. Document the bug (create issue or add to `KNOWN_BUGS.md`)
2. Reference the test that exposes it: `"See test_orchestrator.py::test_replan_on_nested_failure"`
3. Skip the test with reason:
   ```python
   @pytest.mark.skip(reason="BUG: Replan fails on nested GROUP tasks. See KNOWN_BUGS.md#3")
   async def test_replan_on_nested_failure():
       ...
   ```
4. Optionally use `xfail` if the test should run but is expected to fail:
   ```python
   @pytest.mark.xfail(reason="BUG#3: Nested GROUP replan", strict=True)
   async def test_replan_on_nested_failure():
       ...
   ```

### Bug Documentation Format

```markdown
<!-- KNOWN_BUGS.md -->
## BUG#3: Replan fails on nested GROUP tasks

**Test:** `test_orchestrator.py::test_replan_on_nested_failure`

**Symptom:** When an IMPLEMENTATION task inside a nested GROUP produces findings,
the replan creates a PLAN task at the wrong level.

**Root cause:** `_replan()` doesn't account for GROUP nesting depth.

**Severity:** Medium - workaround is to avoid deep GROUP nesting.
```

---

## 9. Implementation Priority

1. **Phase 1**: Set up test/production code ratio check (`please test-ratio`) - guardrail before writing tests
2. **Phase 2**: Code change - Add `task_factory` parameter to `Orchestrator`
3. **Phase 3**: Create stubs (`StubTask`, `StubTaskFactory`, `RecordingEmitter`)
4. **Phase 4**: `test_orchestrator.py` - Coordination logic (depth-first, GROUP completion, replan)
5. **Phase 5**: `test_state.py` - Pure state manipulation
6. **Phase 6**: `test_metrics.py`, `test_events.py` - Supporting modules
7. **Phase 7**: `test_documents.py` - Document hierarchy

---

## 10. What NOT to Test

- `tui/` - Textual framework rendering
- `agent/agent.py` - Thin wrapper around Claude SDK
- `interactive.py` - User input/output
- `git_utils.py` - Side-effectful subprocess calls
- `ImplementationTask` - Heavy subprocess/tool usage (integration test candidate)

---

## 11. Code Changes Required

### Required: Task Factory Injection (orchestrator.py)

One change enables full orchestrator testing:

```python
# Add to orchestrator.py

class TaskFactory(Protocol):
    def __call__(
        self, state: EpicState, task: Task, project_root: Path,
        agent_factory: AgentFactory, emitter: EventEmitter,
    ) -> BaseTask: ...

def default_task_factory(state, task, project_root, agent_factory, emitter) -> BaseTask:
    """Extract existing _create_task_instance logic here."""
    ...

class Orchestrator:
    def __init__(
        self,
        ...
        task_factory: TaskFactory | None = None,  # ADD THIS
    ):
        self._task_factory = task_factory or default_task_factory

    def _create_task_instance(self, state, task) -> BaseTask:
        return self._task_factory(state, task, self.project_root, self.agent_factory, self.emitter)
```

**Impact:** ~20 lines changed, no behavior change for production code.

### Optional Improvements

- Add explicit timestamp parameter to events for deterministic tests
- Extract `has_new_findings()` check to be injectable (for testing replan without file I/O)

---

## References

- [My Python Testing Style Guide](https://blog.thea.codes/my-python-testing-style-guide/) - Fakes over mocks
- [HN: Testing Without Mocks](https://news.ycombinator.com/item?id=40705464) - Functional core patterns
