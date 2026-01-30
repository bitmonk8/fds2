"""Main Textual application for epic TUI."""

from __future__ import annotations

import asyncio
import logging
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from textual.app import App, ComposeResult

if TYPE_CHECKING:
    from ..agent import AgentConfigFactory
    from ..logging_emitter import LoggingEmitter
    from ..state import EpicState
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Footer, Header, Tree

from ..logging_setup import get_current_log_path
from ..state import EPIC_DIR, cleanup_state_file
from .events import (
    ActivityUpdate,
    ClaudeInvocationCompleted,
    ClaudeInvocationStarted,
    ClaudeStreamClear,
    ClaudeStreamText,
    ClaudeStreamToolUse,
    ExceptionLogged,
    ExecuteSubPhaseCompleted,
    ExecuteSubPhaseStarted,
    LogMessage,
    OrchestratorComplete,
    ReplanCompleted,
    ReplanStarted,
    StateHydrate,
    StateUpdated,
    StructuredOutput,
    SubprocessCompleted,
    TaskCompleted,
    TaskPhaseUpdated,
    TaskStarted,
    TaskTreeUpdated,
    VerifyStepCompleted,
    VerifyStepStarted,
)
from .widgets import LogPanel, OverviewPanel, PlanPanel


@dataclass
class FatalError:
    """Information about a fatal error that terminated epic."""

    message: str
    log_path: Path | None = None


class EpicApp(App):
    """Textual application for epic task orchestration."""

    CSS = """
    #summary {
        height: auto;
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

    #worklog {
        width: 1fr;
    }

    #task-tree-inner {
        background: $surface;
        border: none;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("ctrl+c", "quit", "Quit"),
        Binding("t", "tail_mode", "Tail"),
        Binding("m", "toggle_metrics", "Toggle metrics"),
    ]

    TITLE = "epic"

    def __init__(
        self,
        project_root: Path,
        task_id: str,
        problem_description: str | None = None,
        is_resume: bool = False,
        state: EpicState | None = None,
        requirements_doc_path: str | None = None,
        config_factory: AgentConfigFactory | None = None,
        log_emitter: LoggingEmitter | None = None,
    ):
        super().__init__()
        self.project_root = project_root
        self.task_id = task_id
        self.problem_description = problem_description
        self._is_resume = is_resume
        self._state = state  # EpicState singleton from main()
        self.requirements_doc_path = requirements_doc_path
        self.started_at = datetime.now()
        # Shared agent factory (singleton from main())
        self._config_factory = config_factory
        # Shared logging emitter (singleton from main())
        self._log_emitter = log_emitter
        # Track orchestrator task
        self._orchestrator_task: asyncio.Task | None = None
        # Screenshot counter for chronological numbering
        self._screenshot_counter: int = 0
        # Track if first meaningful content has appeared
        self._first_content_shown: bool = False
        # Fatal error info (set when epic crashes, read after TUI exits)
        self.fatal_error: FatalError | None = None
        # Screenshot directory name (timestamp + task_id prefix)
        self._screenshots_dirname = f"{self.started_at.strftime('%Y%m%d_%H%M%S')}_{task_id[:8]}"

    def compose(self) -> ComposeResult:
        yield Header()
        yield OverviewPanel(id="summary")
        yield Horizontal(
            PlanPanel(id="task-tree"),
            LogPanel(id="worklog"),
            id="main-area",
        )
        yield Footer()

    def on_mount(self) -> None:
        self._setup_logging()

        summary = self.query_one("#summary", OverviewPanel)
        summary.started_at = self.started_at
        # Don't set full problem_description here - orchestrator will emit
        # a summarized version via state_updated(problem=...) after haiku summarization.
        # Show truncated placeholder until then.
        if self.problem_description:
            summary.problem = (
                self.problem_description[:57] + "..."
                if len(self.problem_description) > 60
                else self.problem_description
            )

        # Connect PlanPanel to EpicState (the authoritative source)
        if self._state:
            tree_panel = self.query_one("#task-tree", PlanPanel)
            tree_panel.set_state(self._state)

        self._start_orchestrator()
        # Note: Initial screenshot is delayed until first PhaseStarted event
        # to ensure UI has meaningful content (fixes empty screenshots)

    def _setup_logging(self) -> None:
        """Remove console handlers when TUI is active.

        Log output goes through the emitter system now, not Python logging.
        We just need to silence console output to avoid interference with TUI.
        """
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

    def _start_orchestrator(self) -> None:
        """Start orchestrator as async task."""
        self._orchestrator_task = asyncio.create_task(self._run_orchestrator())

    def _get_screenshots_dir(self) -> Path:
        """Get the session-specific screenshots directory in .epic/local/screenshots/."""
        screenshots_dir = (
            self.project_root / EPIC_DIR / "local" / "screenshots" / self._screenshots_dirname
        )
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        return screenshots_dir

    def _take_screenshot(self) -> None:
        """Take a screenshot, save as SVG to .epic/local/screenshots/."""
        try:
            self._screenshot_counter += 1
            screenshots_dir = self._get_screenshots_dir()
            svg_path = screenshots_dir / f"screenshot_{self._screenshot_counter:04d}.svg"
            self.save_screenshot(str(svg_path))
        except Exception as e:
            logger = logging.getLogger("epic")
            logger.warning(f"Screenshot failed: {e}")

    async def _run_orchestrator(self) -> None:
        """Run orchestrator asynchronously."""
        from ..event_emitter import CompositeEmitter, TUIEmitter
        from ..orchestrator import Orchestrator

        if self._config_factory is None:
            raise RuntimeError(
                "EpicApp requires config_factory to be provided. "
                "Singletons must be created in main()."
            )
        if self._log_emitter is None:
            raise RuntimeError(
                "EpicApp requires log_emitter to be provided. Singletons must be created in main()."
            )

        # Create composite emitter: both TUI and log file receive all events
        tui_emitter = TUIEmitter(self)
        emitter = CompositeEmitter([tui_emitter, self._log_emitter])

        # Update the factory's agent events to forward to the TUI
        # This connects agent-level events (stream_text, etc.) to the TUI
        self._config_factory._default_config.events.set_receiver(emitter)

        def user_input(prompt: str) -> str:
            """User input callback (unused - requirements captured pre-TUI)."""
            return ""

        def user_output(message: str) -> None:
            self.post_message(ActivityUpdate(message.strip()))

        orchestrator = Orchestrator(
            self.project_root,
            user_input,
            user_output,
            config_factory=self._config_factory,
            emitter=emitter,
        )

        try:
            if self._state is None:
                raise RuntimeError(
                    "EpicApp requires state to be provided. Singletons must be created in main()."
                )
            if self._is_resume:
                await orchestrator.resume(self._state)
            else:
                await orchestrator.run(
                    self._state,
                    self.problem_description or "",
                    requirements_doc_path=self.requirements_doc_path,
                )
            # OrchestratorComplete is now emitted by orchestrator via emitter
        except Exception as e:
            # Fatal error - log with full traceback, then exit TUI
            tb = traceback.format_exception(type(e), e, e.__traceback__)
            error_msg = f"{type(e).__name__}: {e}"

            # Log to file with full traceback
            emitter.exception_logged(
                type(e).__name__,
                str(e),
                "Fatal error in orchestrator",
                "".join(tb),
            )

            # Store fatal error info for printing after TUI exits
            self.fatal_error = FatalError(
                message=error_msg,
                log_path=get_current_log_path(),
            )

            # Exit the TUI immediately
            self.exit()

    # Event handlers
    def on_task_started(self, event: TaskStarted) -> None:
        tree = self.query_one("#task-tree", PlanPanel)
        tree.add_task(
            event.task_id,
            event.parent_task_id,
            event.description,
            event.task_type,
            "RUNNING",
            name=event.name,
        )
        # Track current node for tail mode
        tree.set_current_node(event.task_id)

        # Update overview panel with composite task path
        summary = self.query_one("#summary", OverviewPanel)
        task_path = tree.get_task_path(event.task_id)
        summary.current_task = task_path if task_path else event.name
        summary.current_task_type = event.task_type

        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_anchor(f"task:{event.task_id}")
        worklog.add_activity(
            f"Task [{event.index}/{event.total}]: {event.description} ({event.task_type})"
        )
        self.call_later(self._take_screenshot)

    def on_task_completed(self, event: TaskCompleted) -> None:
        tree = self.query_one("#task-tree", PlanPanel)
        # Clear phases since task is complete
        tree.clear_task_phases()
        tree.update_task_status(event.task_id, event.status)

        worklog = self.query_one("#worklog", LogPanel)
        status_str = event.status.lower()
        if event.duration_ms > 0:
            seconds = event.duration_ms // 1000
            minutes = seconds // 60
            secs = seconds % 60
            worklog.add_activity(f"Task {status_str} [{minutes:02d}:{secs:02d}]")

        self.call_later(self._take_screenshot)

    def on_claude_invocation_started(self, event: ClaudeInvocationStarted) -> None:
        worklog = self.query_one("#worklog", LogPanel)
        # Add separator line before each Claude session for readability
        worklog.add_separator()
        worklog.add_activity(f"Claude: {event.prompt_preview}")

    def on_claude_invocation_completed(self, event: ClaudeInvocationCompleted) -> None:
        """Handle Claude invocation completion with token metrics."""
        summary = self.query_one("#summary", OverviewPanel)

        # Replace metrics from authoritative state snapshot (not accumulate from events)
        if event.metrics:
            if "haiku" in event.metrics:
                h = event.metrics["haiku"]
                summary.haiku_sessions = h.get("sessions", 0)
                summary.haiku_input = h.get("input_tokens", 0)
                summary.haiku_output = h.get("output_tokens", 0)
                summary.haiku_cached = h.get("cached_tokens", 0)
                summary.haiku_cost = h.get("cost_usd", 0.0)
            if "sonnet" in event.metrics:
                s = event.metrics["sonnet"]
                summary.sonnet_sessions = s.get("sessions", 0)
                summary.sonnet_input = s.get("input_tokens", 0)
                summary.sonnet_output = s.get("output_tokens", 0)
                summary.sonnet_cached = s.get("cached_tokens", 0)
                summary.sonnet_cost = s.get("cost_usd", 0.0)
            if "opus" in event.metrics:
                o = event.metrics["opus"]
                summary.opus_sessions = o.get("sessions", 0)
                summary.opus_input = o.get("input_tokens", 0)
                summary.opus_output = o.get("output_tokens", 0)
                summary.opus_cached = o.get("cached_tokens", 0)
                summary.opus_cost = o.get("cost_usd", 0.0)

        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_metrics(
            event.cost_usd, event.duration_ms, event.input_tokens, event.output_tokens
        )
        self.call_later(self._take_screenshot)

    def on_activity_update(self, event: ActivityUpdate) -> None:
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_activity(event.message)

    def on_log_message(self, event: LogMessage) -> None:
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_log(event.level, event.message)

    def on_state_updated(self, event: StateUpdated) -> None:
        summary = self.query_one("#summary", OverviewPanel)
        if event.branch is not None:
            summary.branch = event.branch
        if event.problem is not None:
            summary.problem = event.problem
        if event.status is not None:
            summary.status = event.status
        self.call_later(self._take_screenshot)

    def on_state_hydrate(self, event: StateHydrate) -> None:
        """Handle state hydration on resume."""
        tree_panel = self.query_one("#task-tree", PlanPanel)
        tree_panel.hydrate_from_state(event.tasks)

        # Restore metrics display from persisted state
        if event.metrics:
            summary = self.query_one("#summary", OverviewPanel)
            if "haiku" in event.metrics:
                h = event.metrics["haiku"]
                summary.haiku_sessions = h.get("sessions", 0)
                summary.haiku_input = h.get("input_tokens", 0)
                summary.haiku_output = h.get("output_tokens", 0)
                summary.haiku_cached = h.get("cached_tokens", 0)
                summary.haiku_cost = h.get("cost_usd", 0.0)
            if "sonnet" in event.metrics:
                s = event.metrics["sonnet"]
                summary.sonnet_sessions = s.get("sessions", 0)
                summary.sonnet_input = s.get("input_tokens", 0)
                summary.sonnet_output = s.get("output_tokens", 0)
                summary.sonnet_cached = s.get("cached_tokens", 0)
                summary.sonnet_cost = s.get("cost_usd", 0.0)
            if "opus" in event.metrics:
                o = event.metrics["opus"]
                summary.opus_sessions = o.get("sessions", 0)
                summary.opus_input = o.get("input_tokens", 0)
                summary.opus_output = o.get("output_tokens", 0)
                summary.opus_cached = o.get("cached_tokens", 0)
                summary.opus_cost = o.get("cost_usd", 0.0)

    def on_orchestrator_complete(self, event: OrchestratorComplete) -> None:
        worklog = self.query_one("#worklog", LogPanel)
        summary = self.query_one("#summary", OverviewPanel)

        if event.success:
            summary.status = "COMPLETED"
            cleanup_state_file(self.project_root)
        else:
            summary.status = "FAILED"

        # Add completion summary to worklog
        worklog.add_completion_summary(
            success=event.success,
            total_duration_ms=event.total_duration_ms,
            total_cost_usd=event.total_cost_usd,
            input_tokens=event.input_tokens,
            output_tokens=event.output_tokens,
            cached_tokens=event.cached_tokens,
            session_count=event.session_count,
            subtask_count=event.subtask_count,
            branch=event.branch,
            error=event.error,
        )

        self.call_later(self._take_screenshot)

    def on_claude_stream_text(self, event: ClaudeStreamText) -> None:
        """Handle streamed text from Claude."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_text(event.text)

    def on_claude_stream_tool_use(self, event: ClaudeStreamToolUse) -> None:
        """Handle tool use from Claude."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_tool_use(event.tool_name, event.tool_input, event.status)

    def on_claude_stream_clear(self, event: ClaudeStreamClear) -> None:
        """Clear the work log."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.clear()

    def on_replan_started(self, event: ReplanStarted) -> None:
        """Handle task replanning."""
        summary = self.query_one("#summary", OverviewPanel)
        summary.replan_count += 1

        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_replan(event.reason, event.attempt, event.max_attempts)
        self.call_later(self._take_screenshot)

    def on_replan_completed(self, event: ReplanCompleted) -> None:
        """Handle replan completion."""
        worklog = self.query_one("#worklog", LogPanel)
        if event.success:
            worklog.add_activity(f"Replan completed: {event.tasks_added} new tasks")
        else:
            worklog.add_activity("Replan failed")
        self.call_later(self._take_screenshot)

    def on_task_tree_updated(self, event: TaskTreeUpdated) -> None:
        """Handle task tree structure updates."""
        tree = self.query_one("#task-tree", PlanPanel)
        tree.add_task_children(event.parent_task_id, event.children_added)

        # Remove any removed children
        for task_id in event.children_removed:
            tree.remove_task(task_id)
        self.call_later(self._take_screenshot)

    def on_subprocess_completed(self, event: SubprocessCompleted) -> None:
        """Handle subprocess completion."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_subprocess(event.cmd, event.returncode, event.stdout, event.stderr)

    def on_exception_logged(self, event: ExceptionLogged) -> None:
        """Handle exception logging with prominent display."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_exception(event.exc_type, event.message, event.context)
        self.call_later(self._take_screenshot)

    def on_structured_output(self, event: StructuredOutput) -> None:
        """Handle structured output from agent."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_structured_output(event.output_type, event.data)

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        """Handle tree node click to jump to that section in LogPanel."""
        tree = self.query_one("#task-tree", PlanPanel)

        # Ignore programmatic selections (from tail mode) - only handle user clicks
        if tree.is_programmatic_selection():
            return

        # User clicked - disable tail mode in both panels
        tree.disable_tail_mode()

        node_data = event.node.data or {}
        anchor_key = self._compute_anchor_key(node_data)
        if anchor_key:
            worklog = self.query_one("#worklog", LogPanel)
            worklog.scroll_to_anchor(anchor_key)

    def _compute_anchor_key(self, node_data: dict) -> str | None:
        """Compute anchor key from node data."""
        if "task_id" in node_data:
            return f"task:{node_data['task_id']}"
        return None

    def action_tail_mode(self) -> None:
        """Resume tail-follow mode in LogPanel and TaskTree."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.enable_tail_mode()
        tree = self.query_one("#task-tree", PlanPanel)
        tree.enable_tail_mode()

    def action_toggle_metrics(self) -> None:
        """Toggle expanded metrics view."""
        overview = self.query_one("#summary", OverviewPanel)
        overview.expanded = not overview.expanded

    def on_execute_sub_phase_started(self, event: ExecuteSubPhaseStarted) -> None:
        """Handle execute sub-phase start (analyze, implement, verify, commit)."""
        worklog = self.query_one("#worklog", LogPanel)
        phase_label = event.sub_phase.capitalize()
        worklog.add_activity(f"→ {phase_label}")

    def on_execute_sub_phase_completed(self, event: ExecuteSubPhaseCompleted) -> None:
        """Handle execute sub-phase completion."""
        worklog = self.query_one("#worklog", LogPanel)
        phase_label = event.sub_phase.capitalize()
        status = "✓" if event.success else "✗"
        seconds = event.duration_ms // 1000
        worklog.add_activity(f"  {status} {phase_label} [{seconds}s]")

    def on_verify_step_started(self, event: VerifyStepStarted) -> None:
        """Handle verification step start (Build, Lint, Test)."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_activity(f"  ▸ {event.step_name}...")

    def on_verify_step_completed(self, event: VerifyStepCompleted) -> None:
        """Handle verification step completion."""
        worklog = self.query_one("#worklog", LogPanel)
        status = "✓" if event.success else "✗"
        seconds = event.duration_ms // 1000
        worklog.add_activity(f"    {status} {event.step_name} [{seconds}s]")

    def on_task_phase_updated(self, event: TaskPhaseUpdated) -> None:
        """Handle task phase update - update plan panel to show phases."""
        tree = self.query_one("#task-tree", PlanPanel)
        tree.update_task_phases(event.task_id, event.phases, event.current_phase_index)
