"""Recording emitter for test assertions."""

from __future__ import annotations

from typing import TypeVar

from epic.event_emitter import EventEmitter
from epic.events import Event

T = TypeVar("T", bound=Event)


class RecordingEmitter(EventEmitter):
    """Captures all events for test assertions."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    def emit(self, event: Event) -> None:
        self.events.append(event)

    def get_events_of_type(self, event_type: type[T]) -> list[T]:
        """Get all events of a specific type."""
        return [e for e in self.events if isinstance(e, event_type)]

    def clear(self) -> None:
        """Clear recorded events."""
        self.events.clear()

    def has_event(self, event_type: type[Event]) -> bool:
        """Check if any event of the given type was emitted."""
        return any(isinstance(e, event_type) for e in self.events)

    def count_events(self, event_type: type[Event]) -> int:
        """Count events of a specific type."""
        return sum(1 for e in self.events if isinstance(e, event_type))
