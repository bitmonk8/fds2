"""Logging handler that redirects to TUI."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import EpicApp


class TUILogHandler(logging.Handler):
    """Handler that posts log records to TUI as messages."""

    def __init__(self, app: "EpicApp"):
        super().__init__()
        self.app = app

    def emit(self, record: logging.LogRecord) -> None:
        from .events import LogMessage

        try:
            msg = LogMessage(
                level=record.levelname,
                message=self.format(record),
                timestamp=datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
            )
            self.app.post_message(msg)
        except Exception:
            self.handleError(record)
