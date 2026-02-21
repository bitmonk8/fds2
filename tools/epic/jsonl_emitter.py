"""JSONL sidecar emitter for structured event logging (Proposal D).

Writes one JSON line per event alongside the markdown log. Enables
pandas/jq analysis without parsing human-readable log formats.
"""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path
from typing import IO, Any

from .event_emitter import EventEmitter
from .events import Event


def _serialize(val: Any) -> Any:
    """Convert non-JSON-native types to serializable form."""
    if isinstance(val, Path):
        return str(val)
    if isinstance(val, dict):
        return {k: _serialize(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_serialize(v) for v in val]
    if isinstance(val, tuple):
        return [_serialize(v) for v in val]
    return val


class JsonlEmitter(EventEmitter):
    """Emitter that writes one JSON line per event to a .jsonl file."""

    def __init__(self, path: Path) -> None:
        self._file: IO[str] = open(path, "a", encoding="utf-8")  # noqa: SIM115

    def emit(self, event: Event) -> None:
        """Serialize event to JSON and write one line."""
        record: dict[str, Any] = {
            "ts": event.timestamp,
            "event": type(event).__name__,
        }
        for f in fields(event):
            if f.name == "timestamp":
                continue
            val = getattr(event, f.name)
            record[f.name] = _serialize(val)
        self._file.write(json.dumps(record, default=str) + "\n")
        self._file.flush()

    def close(self) -> None:
        """Close the underlying file."""
        self._file.close()
