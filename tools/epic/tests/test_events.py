"""Tests for event system."""

from __future__ import annotations

from epic.event_emitter import CompositeEmitter, NullEmitter
from epic.events import (
    Event,
    TaskCompletedEvent,
    TaskStartedEvent,
    TaskTreeUpdatedEvent,
)

from .stubs import RecordingEmitter


class TestEventBasics:
    """Tests for basic event functionality."""

    def test_event_has_timestamp(self) -> None:
        """Events auto-generate timestamp."""
        event = Event()

        assert event.timestamp is not None
        assert isinstance(event.timestamp, str)
        # Format: HH:MM:SS.mmm
        assert ":" in event.timestamp

    def test_task_started_event_fields(self) -> None:
        """TaskStartedEvent captures task identity."""
        event = TaskStartedEvent(
            task_id="task_001",
            parent_task_id="parent_001",
            task_type="IMPLEMENTATION",
            description="Implement feature X",
            index=0,
            total=3,
        )

        assert event.task_id == "task_001"
        assert event.parent_task_id == "parent_001"
        assert event.task_type == "IMPLEMENTATION"
        assert event.description == "Implement feature X"
        assert event.index == 0
        assert event.total == 3

    def test_task_completed_event_fields(self) -> None:
        """TaskCompletedEvent captures completion status."""
        event = TaskCompletedEvent(
            task_id="task_001",
            status="COMPLETED",
            duration_ms=5000,
        )

        assert event.task_id == "task_001"
        assert event.status == "COMPLETED"
        assert event.duration_ms == 5000

    def test_task_tree_updated_event_fields(self) -> None:
        """TaskTreeUpdatedEvent captures tree changes."""
        event = TaskTreeUpdatedEvent(
            parent_task_id="parent_001",
            children_added=[("child_001", "IMPLEMENTATION", "do-something", "Do something")],
            children_removed=["old_child"],
        )

        assert event.parent_task_id == "parent_001"
        assert len(event.children_added) == 1
        assert event.children_added[0] == (
            "child_001",
            "IMPLEMENTATION",
            "do-something",
            "Do something",
        )
        assert event.children_removed == ["old_child"]


class TestNullEmitter:
    """Tests for NullEmitter."""

    def test_null_emitter_no_side_effects(self) -> None:
        """NullEmitter.emit() does nothing (no exceptions)."""
        emitter = NullEmitter()

        # Should not raise
        emitter.emit(TaskStartedEvent(task_id="t1", task_type="X", name="y-task", description="Y"))
        emitter.task_started("t1", None, "X", "y-task", "Y", 0, 1)
        emitter.task_completed("t1", "COMPLETED", 0)


class TestRecordingEmitter:
    """Tests for RecordingEmitter."""

    def test_recording_emitter_captures_events(self) -> None:
        """RecordingEmitter stores all emitted events."""
        emitter = RecordingEmitter()

        event1 = TaskStartedEvent(task_id="t1", task_type="X", description="Y")
        event2 = TaskCompletedEvent(task_id="t1", status="COMPLETED")

        emitter.emit(event1)
        emitter.emit(event2)

        assert len(emitter.events) == 2
        assert emitter.events[0] is event1
        assert emitter.events[1] is event2

    def test_recording_emitter_get_events_of_type(self) -> None:
        """get_events_of_type filters by event type."""
        emitter = RecordingEmitter()

        emitter.emit(TaskStartedEvent(task_id="t1", task_type="X", description="Y"))
        emitter.emit(TaskCompletedEvent(task_id="t1", status="COMPLETED"))
        emitter.emit(TaskStartedEvent(task_id="t2", task_type="Z", description="W"))

        started = emitter.get_events_of_type(TaskStartedEvent)
        completed = emitter.get_events_of_type(TaskCompletedEvent)

        assert len(started) == 2
        assert len(completed) == 1

    def test_recording_emitter_clear(self) -> None:
        """clear() removes all recorded events."""
        emitter = RecordingEmitter()

        emitter.emit(TaskStartedEvent(task_id="t1", task_type="X", description="Y"))
        assert len(emitter.events) == 1

        emitter.clear()
        assert len(emitter.events) == 0

    def test_recording_emitter_has_event(self) -> None:
        """has_event checks for event type presence."""
        emitter = RecordingEmitter()

        assert not emitter.has_event(TaskStartedEvent)

        emitter.emit(TaskStartedEvent(task_id="t1", task_type="X", description="Y"))

        assert emitter.has_event(TaskStartedEvent)
        assert not emitter.has_event(TaskCompletedEvent)

    def test_recording_emitter_count_events(self) -> None:
        """count_events returns correct count."""
        emitter = RecordingEmitter()

        emitter.emit(TaskStartedEvent(task_id="t1", task_type="X", description="Y"))
        emitter.emit(TaskStartedEvent(task_id="t2", task_type="Z", description="W"))
        emitter.emit(TaskCompletedEvent(task_id="t1", status="COMPLETED"))

        assert emitter.count_events(TaskStartedEvent) == 2
        assert emitter.count_events(TaskCompletedEvent) == 1
        assert emitter.count_events(TaskTreeUpdatedEvent) == 0


class TestCompositeEmitter:
    """Tests for CompositeEmitter."""

    def test_composite_emitter_forwards_to_all(self) -> None:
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

    def test_composite_emitter_empty_list(self) -> None:
        """CompositeEmitter with empty list doesn't error."""
        composite = CompositeEmitter([])

        # Should not raise
        composite.emit(TaskStartedEvent(task_id="t1", task_type="X", description="Y"))


class TestConvenienceMethods:
    """Tests for EventEmitter convenience methods."""

    def test_task_started_convenience(self) -> None:
        """task_started() creates correct event type."""
        emitter = RecordingEmitter()

        emitter.task_started("t1", "parent", "RESEARCH", "research-task", "desc", 0, 1)

        assert len(emitter.events) == 1
        assert isinstance(emitter.events[0], TaskStartedEvent)
        event = emitter.events[0]
        assert event.task_id == "t1"
        assert event.parent_task_id == "parent"
        assert event.task_type == "RESEARCH"
        assert event.name == "research-task"
        assert event.description == "desc"

    def test_task_completed_convenience(self) -> None:
        """task_completed() creates correct event type."""
        emitter = RecordingEmitter()

        emitter.task_completed("t1", "COMPLETED", 5000)

        assert len(emitter.events) == 1
        assert isinstance(emitter.events[0], TaskCompletedEvent)
        event = emitter.events[0]
        assert event.task_id == "t1"
        assert event.status == "COMPLETED"
        assert event.duration_ms == 5000

    def test_task_tree_updated_convenience(self) -> None:
        """task_tree_updated() creates correct event type."""
        emitter = RecordingEmitter()

        emitter.task_tree_updated(
            "parent",
            [("c1", "IMPLEMENTATION", "task-1", "Task 1")],
            ["old_child"],
        )

        assert len(emitter.events) == 1
        assert isinstance(emitter.events[0], TaskTreeUpdatedEvent)
        event = emitter.events[0]
        assert event.parent_task_id == "parent"
        assert event.children_added == [("c1", "IMPLEMENTATION", "task-1", "Task 1")]
        assert event.children_removed == ["old_child"]
