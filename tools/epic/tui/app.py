"""Main Textual application for epic TUI."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header

from .events import (
    ActivityUpdate,
    ClaudeInvocationCompleted,
    ClaudeInvocationStarted,
    ClaudeStreamClear,
    ClaudeStreamText,
    ClaudeStreamToolUse,
    LogMessage,
    OrchestratorComplete,
    PhaseCompleted,
    PhaseStarted,
    StateUpdated,
    SubtaskCompleted,
    SubtaskStarted,
)
from .log_handler import TUILogHandler
from .widgets import ActivityPanel, LogPanel, StreamPanel, SummaryPanel, TaskTreePanel
from ..state import cleanup_state_file


class EpicApp(App):
    """Textual application for epic task orchestration."""

    CSS = """
    #summary {
        height: 5;
        border: solid green;
        padding: 0 1;
    }

    #main-area {
        height: 1fr;
    }

    #task-tree {
        width: 40;
        border: solid blue;
        padding: 0 1;
    }

    #right-panels {
        width: 1fr;
    }

    #activity {
        height: 4;
        border: solid yellow;
        padding: 0 1;
    }

    #logs {
        height: 1fr;
        border: solid white;
    }

    Tree {
        background: $surface;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("ctrl+c", "quit", "Quit"),
    ]

    TITLE = "epic"

    def __init__(
        self,
        project_root: Path,
        problem_description: Optional[str] = None,
        resume: bool = False,
    ):
        super().__init__()
        self.project_root = project_root
        self.problem_description = problem_description
        self.resume = resume
        self.started_at = datetime.now()
        self._tui_log_handler: Optional[TUILogHandler] = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield SummaryPanel(id="summary")
        yield Horizontal(
            TaskTreePanel(id="task-tree"),
            Vertical(
                ActivityPanel(id="activity"),
                StreamPanel(id="stream"),
                LogPanel(id="logs"),
                id="right-panels",
            ),
            id="main-area",
        )
        yield Footer()

    def on_mount(self) -> None:
        self._setup_logging()

        summary = self.query_one("#summary", SummaryPanel)
        summary.started_at = self.started_at
        if self.problem_description:
            summary.problem = self.problem_description

        self._start_orchestrator()

    def _setup_logging(self) -> None:
        logger = logging.getLogger("epic")

        # Remove console handlers, keep file handler
        handlers_to_remove = []
        for handler in logger.handlers:
            if isinstance(handler, logging.StreamHandler):
                if hasattr(handler, "stream"):
                    stream = getattr(handler.stream, "name", "")
                    if stream in ("<stderr>", "<stdout>"):
                        handlers_to_remove.append(handler)

        for handler in handlers_to_remove:
            logger.removeHandler(handler)

        # Add TUI handler
        self._tui_log_handler = TUILogHandler(self)
        self._tui_log_handler.setLevel(logging.INFO)
        self._tui_log_handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(self._tui_log_handler)

    def _start_orchestrator(self) -> None:
        """Start orchestrator in worker thread."""
        self.run_worker(
            self._run_orchestrator,
            thread=True,
            exclusive=True,
        )

    def _run_orchestrator(self) -> None:
        """Run orchestrator in worker thread."""
        from ..event_emitter import TUIEmitter
        from ..orchestrator import Orchestrator

        emitter = TUIEmitter(self)

        def user_input(prompt: str) -> str:
            # TUI mode doesn't support interactive input
            return ""

        def user_output(message: str) -> None:
            self.post_message(ActivityUpdate(message.strip()))

        orchestrator = Orchestrator(
            self.project_root,
            user_input,
            user_output,
            emitter=emitter,
        )

        try:
            if self.resume:
                orchestrator.resume()
            else:
                orchestrator.run(self.problem_description or "")
            self.post_message(OrchestratorComplete(success=True))
        except Exception as e:
            self.post_message(OrchestratorComplete(success=False, error=str(e)))

    # Event handlers
    def on_phase_started(self, event: PhaseStarted) -> None:
        summary = self.query_one("#summary", SummaryPanel)
        summary.current_phase = event.phase

        tree = self.query_one("#task-tree", TaskTreePanel)
        tree.update_phase_status(event.phase, "running")

        activity = self.query_one("#activity", ActivityPanel)
        activity.activity = f"Phase: {event.phase}"

    def on_phase_completed(self, event: PhaseCompleted) -> None:
        tree = self.query_one("#task-tree", TaskTreePanel)
        tree.update_phase_status(event.phase, "completed", event.duration_ms)

    def on_subtask_started(self, event: SubtaskStarted) -> None:
        tree = self.query_one("#task-tree", TaskTreePanel)
        tree.add_subtask(
            event.task_id,
            event.parent_task_id,
            event.description,
            "running",
        )

        activity = self.query_one("#activity", ActivityPanel)
        desc_short = event.description[:50] + "..." if len(event.description) > 50 else event.description
        activity.activity = f"Subtask [{event.index}/{event.total}]: {desc_short}"

    def on_subtask_completed(self, event: SubtaskCompleted) -> None:
        tree = self.query_one("#task-tree", TaskTreePanel)
        tree.update_subtask_status(event.task_id, event.status)

    def on_claude_invocation_started(self, event: ClaudeInvocationStarted) -> None:
        activity = self.query_one("#activity", ActivityPanel)
        activity.activity = f"Claude: {event.prompt_preview}"

    def on_claude_invocation_completed(self, event: ClaudeInvocationCompleted) -> None:
        """Handle Claude invocation completion with token metrics."""
        summary = self.query_one("#summary", SummaryPanel)
        summary.input_tokens += event.input_tokens
        summary.output_tokens += event.output_tokens
        summary.cached_tokens += event.cached_tokens

        logs = self.query_one("#logs", LogPanel)
        logs.add_log(
            "INFO",
            f"Claude: ${event.cost_usd:.4f}, {event.duration_ms}ms",
            datetime.now().strftime("%H:%M:%S"),
        )

    def on_activity_update(self, event: ActivityUpdate) -> None:
        activity = self.query_one("#activity", ActivityPanel)
        activity.activity = event.message

    def on_log_message(self, event: LogMessage) -> None:
        logs = self.query_one("#logs", LogPanel)
        logs.add_log(event.level, event.message, event.timestamp)

    def on_state_updated(self, event: StateUpdated) -> None:
        summary = self.query_one("#summary", SummaryPanel)
        if event.branch:
            summary.branch = event.branch
        if event.problem:
            summary.problem = event.problem
        if event.phase:
            summary.current_phase = event.phase
        if event.magnitude:
            summary.magnitude = event.magnitude
        if event.status:
            summary.status = event.status

    def on_orchestrator_complete(self, event: OrchestratorComplete) -> None:
        activity = self.query_one("#activity", ActivityPanel)
        summary = self.query_one("#summary", SummaryPanel)

        if event.success:
            activity.activity = "Task completed successfully"
            summary.status = "COMPLETED"
            cleanup_state_file(self.project_root)
        else:
            activity.activity = f"Task failed: {event.error}"
            summary.status = "FAILED"

    def on_claude_stream_text(self, event: ClaudeStreamText) -> None:
        """Handle streamed text from Claude."""
        stream = self.query_one("#stream", StreamPanel)
        stream.append_text(event.text)

    def on_claude_stream_tool_use(self, event: ClaudeStreamToolUse) -> None:
        """Handle tool use from Claude."""
        stream = self.query_one("#stream", StreamPanel)
        stream.append_tool_use(event.tool_name, event.tool_input, event.status)

    def on_claude_stream_clear(self, event: ClaudeStreamClear) -> None:
        """Clear the stream panel."""
        stream = self.query_one("#stream", StreamPanel)
        stream.clear()
