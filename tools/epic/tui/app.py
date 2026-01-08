"""Main Textual application for epic TUI."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult

from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Input

from .events import (
    ActivityUpdate,
    ClaudeInvocationCompleted,
    ClaudeInvocationStarted,
    ClaudeStreamClear,
    ClaudeStreamText,
    ClaudeStreamToolUse,
    ExecuteSubPhaseCompleted,
    ExecuteSubPhaseStarted,
    LogMessage,
    OrchestratorComplete,
    PhaseCompleted,
    PhaseStarted,
    StateUpdated,
    SubtaskCompleted,
    SubtaskStarted,
    UserInputRequested,
    UserInputProvided,
)
from .log_handler import TUILogHandler
from .widgets import ActivityPanel, ConversationPanel, LogPanel, StreamPanel, SummaryPanel, TaskTreePanel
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

    #stream {
        height: 1fr;
        border: solid cyan;
    }

    #logs {
        height: 1fr;
        border: solid white;
    }

    #task-tree-inner {
        background: $surface;
        border: none;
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
        requirements_doc_path: Optional[str] = None,
        initial_input_tokens: int = 0,
        initial_output_tokens: int = 0,
        initial_cached_tokens: int = 0,
        initial_session_count: int = 0,
    ):
        super().__init__()
        self.project_root = project_root
        self.problem_description = problem_description
        self.resume = resume
        self.requirements_doc_path = requirements_doc_path
        self.started_at = datetime.now()
        self._tui_log_handler: Optional[TUILogHandler] = None
        # Initial token counts from interactive capture
        self._initial_input_tokens = initial_input_tokens
        self._initial_output_tokens = initial_output_tokens
        self._initial_cached_tokens = initial_cached_tokens
        self._initial_session_count = initial_session_count
        # Async input synchronization
        self._input_event: asyncio.Event = asyncio.Event()
        self._input_response: str = ""
        # Multiline input accumulator (backslash continuation)
        self._input_lines: list[str] = []
        # Track orchestrator task
        self._orchestrator_task: Optional[asyncio.Task] = None
        # Screenshot counter for chronological numbering
        self._screenshot_counter: int = 0
        # Track if first meaningful content has appeared
        self._first_content_shown: bool = False

    def compose(self) -> ComposeResult:
        yield Header()
        yield SummaryPanel(id="summary")
        yield Horizontal(
            TaskTreePanel(id="task-tree"),
            Vertical(
                ActivityPanel(id="activity"),
                ConversationPanel(id="conversation"),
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
        # Initialize with tokens from interactive capture
        summary.input_tokens = self._initial_input_tokens
        summary.output_tokens = self._initial_output_tokens
        summary.cached_tokens = self._initial_cached_tokens
        summary.session_count = self._initial_session_count

        self._start_orchestrator()
        # Note: Initial screenshot is delayed until first PhaseStarted event
        # to ensure UI has meaningful content (fixes empty screenshots)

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
        """Start orchestrator as async task."""
        self._orchestrator_task = asyncio.create_task(self._run_orchestrator())

    def _get_screenshots_dir(self) -> Path:
        """Get the screenshots directory in the project's .epic folder."""
        screenshots_dir = self.project_root / ".epic" / "screenshots"
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        return screenshots_dir

    def _take_screenshot(self) -> None:
        """Take a screenshot, save as SVG to .epic/screenshots/."""
        try:
            self._screenshot_counter += 1
            screenshots_dir = self._get_screenshots_dir()
            svg_path = screenshots_dir / f"screenshot_{self._screenshot_counter:04d}.svg"
            self.save_screenshot(str(svg_path))
        except Exception as e:
            logger = logging.getLogger("epic")
            logger.debug(f"Screenshot failed: {e}")

    async def _run_orchestrator(self) -> None:
        """Run orchestrator asynchronously."""
        from ..event_emitter import TUIEmitter
        from ..orchestrator import Orchestrator

        emitter = TUIEmitter(self)

        async def user_input(prompt: str) -> str:
            """Await user input via TUI."""
            self._input_event.clear()
            self._input_response = ""

            # Request input from TUI
            self.post_message(UserInputRequested(prompt))

            # Wait for user to provide input
            try:
                await asyncio.wait_for(self._input_event.wait(), timeout=3600)  # 1 hour timeout
            except asyncio.TimeoutError:
                return ""

            return self._input_response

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
                await orchestrator.resume()
            else:
                await orchestrator.run(
                    self.problem_description or "",
                    requirements_doc_path=self.requirements_doc_path,
                )
            self.post_message(OrchestratorComplete(success=True))
        except Exception as e:
            self.post_message(OrchestratorComplete(success=False, error=str(e)))

    # Event handlers
    def on_phase_completed(self, event: PhaseCompleted) -> None:
        tree = self.query_one("#task-tree", TaskTreePanel)
        if event.task_id:
            # Subtask phase completed
            tree.update_subtask_phase(event.task_id, event.phase, "completed", event.duration_ms)
        else:
            # Root task phase completed
            tree.update_phase_status(event.phase, "completed", event.duration_ms)
        self.call_later(self._take_screenshot)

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
        self.call_later(self._take_screenshot)

    def on_subtask_completed(self, event: SubtaskCompleted) -> None:
        tree = self.query_one("#task-tree", TaskTreePanel)
        tree.update_subtask_status(event.task_id, event.status)
        self.call_later(self._take_screenshot)

    def on_claude_invocation_started(self, event: ClaudeInvocationStarted) -> None:
        activity = self.query_one("#activity", ActivityPanel)
        activity.activity = f"Claude: {event.prompt_preview}"

    def on_claude_invocation_completed(self, event: ClaudeInvocationCompleted) -> None:
        """Handle Claude invocation completion with token metrics."""
        summary = self.query_one("#summary", SummaryPanel)
        summary.input_tokens += event.input_tokens
        summary.output_tokens += event.output_tokens
        summary.cached_tokens += event.cached_tokens
        summary.session_count += 1

        logs = self.query_one("#logs", LogPanel)
        logs.add_log(
            "INFO",
            f"Claude: ${event.cost_usd:.4f}, {event.duration_ms}ms",
            datetime.now().strftime("%H:%M:%S"),
        )
        self.call_later(self._take_screenshot)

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
        self.call_later(self._take_screenshot)

    def on_claude_stream_text(self, event: ClaudeStreamText) -> None:
        """Handle streamed text from Claude."""
        stream = self.query_one("#stream", StreamPanel)
        stream.append_text(event.text)
        # Debug: log that we received stream text
        logs = self.query_one("#logs", LogPanel)
        preview = event.text[:50].replace('\n', ' ') + "..." if len(event.text) > 50 else event.text.replace('\n', ' ')
        logs.add_log("DEBUG", f"Stream: {preview}", datetime.now().strftime("%H:%M:%S"))

    def on_claude_stream_tool_use(self, event: ClaudeStreamToolUse) -> None:
        """Handle tool use from Claude."""
        stream = self.query_one("#stream", StreamPanel)
        stream.append_tool_use(event.tool_name, event.tool_input, event.status)

    def on_claude_stream_clear(self, event: ClaudeStreamClear) -> None:
        """Clear the stream panel."""
        stream = self.query_one("#stream", StreamPanel)
        stream.clear()

    def on_user_input_requested(self, event: UserInputRequested) -> None:
        """Handle request for user input from orchestrator."""
        conversation = self.query_one("#conversation", ConversationPanel)
        conversation.add_class("active")
        conversation.show_prompt(event.prompt)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle user input submission."""
        if event.input.id == "conversation-input":
            line = event.value
            conversation = self.query_one("#conversation", ConversationPanel)

            # Check for backslash continuation
            if line.endswith("\\"):
                # Accumulate line (strip trailing backslash)
                self._input_lines.append(line[:-1])
                conversation.clear_input()
                # Update placeholder to show continuation mode
                try:
                    inp = conversation.query_one("#conversation-input", Input)
                    inp.placeholder = "... (continue, or press Enter to submit)"
                except Exception:
                    pass
                return

            # Final line - combine with accumulated lines
            self._input_lines.append(line)
            user_text = "\n".join(self._input_lines).strip()
            self._input_lines.clear()

            # Show user's response in conversation
            if user_text:
                conversation.add_message("user", user_text)
            conversation.clear_input()
            conversation.input_enabled = False

            # Reset placeholder
            try:
                inp = conversation.query_one("#conversation-input", Input)
                inp.placeholder = "Type your response..."
            except Exception:
                pass

            # Signal the async orchestrator
            self._input_response = user_text
            self._input_event.set()

    def on_phase_started(self, event: PhaseStarted) -> None:
        """Handle phase start - show/hide conversation panel."""
        tree = self.query_one("#task-tree", TaskTreePanel)
        activity = self.query_one("#activity", ActivityPanel)

        # Take first screenshot when meaningful content appears
        if not self._first_content_shown:
            self._first_content_shown = True
            self.call_later(self._take_screenshot)

        if event.task_id:
            # Subtask phase - update subtask's phase node
            tree.update_subtask_phase(event.task_id, event.phase, "running")
            activity.activity = f"Subtask Phase: {event.phase}"
        else:
            # Root task phase
            summary = self.query_one("#summary", SummaryPanel)
            summary.current_phase = event.phase
            tree.update_phase_status(event.phase, "running")
            activity.activity = f"Phase: {event.phase}"

            # Show conversation panel only during REQUIREMENTS_CAPTURE
            conversation = self.query_one("#conversation", ConversationPanel)
            if event.phase == "REQUIREMENTS_CAPTURE":
                conversation.add_class("active")
            else:
                conversation.remove_class("active")

    def on_execute_sub_phase_started(self, event: ExecuteSubPhaseStarted) -> None:
        """Handle execute sub-phase start (Analyze, Implement, Verify, Commit)."""
        tree = self.query_one("#task-tree", TaskTreePanel)
        tree.update_execute_sub_phase(event.task_id, event.sub_phase, "running")

        activity = self.query_one("#activity", ActivityPanel)
        activity.activity = f"Execute: {event.sub_phase}"

    def on_execute_sub_phase_completed(self, event: ExecuteSubPhaseCompleted) -> None:
        """Handle execute sub-phase completion."""
        tree = self.query_one("#task-tree", TaskTreePanel)
        tree.update_execute_sub_phase(event.task_id, event.sub_phase, "completed", event.duration_ms)
        self.call_later(self._take_screenshot)
