"""Main Textual application for epic TUI."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult

from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Footer, Header, Tree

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
    ParentVerifyCompleted,
    ParentVerifyStarted,
    PhaseCompleted,
    PhaseStarted,
    PlanningSubtask,
    ReplanStarted,
    StateUpdated,
    SubprocessCompleted,
    SubtaskCompleted,
    SubtaskStarted,
    SubtasksReady,
    VerifyStepCompleted,
    VerifyStepStarted,
)
from .widgets import OverviewPanel, PlanPanel, LogPanel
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
        # Initial token counts from interactive capture
        self._initial_input_tokens = initial_input_tokens
        self._initial_output_tokens = initial_output_tokens
        self._initial_cached_tokens = initial_cached_tokens
        self._initial_session_count = initial_session_count
        # Track orchestrator task
        self._orchestrator_task: Optional[asyncio.Task] = None
        # Screenshot counter for chronological numbering
        self._screenshot_counter: int = 0
        # Track if first meaningful content has appeared
        self._first_content_shown: bool = False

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
        from ..event_emitter import TUIEmitter, CompositeEmitter
        from ..logging_emitter import LoggingEmitter
        from ..orchestrator import Orchestrator

        # Create composite emitter: both TUI and log file receive all events
        tui_emitter = TUIEmitter(self)
        log_emitter = LoggingEmitter()
        emitter = CompositeEmitter([tui_emitter, log_emitter])

        async def user_input(prompt: str) -> str:
            """User input callback (unused - requirements captured pre-TUI)."""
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
                await orchestrator.resume()
            else:
                await orchestrator.run(
                    self.problem_description or "",
                    requirements_doc_path=self.requirements_doc_path,
                )
            # OrchestratorComplete is now emitted by orchestrator via emitter
        except Exception as e:
            # Orchestrator emits completion on handled failures, but catch unexpected
            # crashes that happen before orchestrator can emit (e.g., import errors)
            self.post_message(OrchestratorComplete(
                success=False,
                error=f"Unexpected crash: {e}"
            ))

    # Event handlers
    def on_phase_completed(self, event: PhaseCompleted) -> None:
        tree = self.query_one("#task-tree", PlanPanel)
        worklog = self.query_one("#worklog", LogPanel)
        if event.task_id:
            # Subtask phase completed
            tree.update_subtask_phase(event.task_id, event.phase, "completed", event.duration_ms)
        else:
            # Root task phase completed
            tree.update_phase_status(event.phase, "completed", event.duration_ms)
            worklog.add_phase_end(event.phase, event.duration_ms)
        self.call_later(self._take_screenshot)

    def on_subtask_started(self, event: SubtaskStarted) -> None:
        tree = self.query_one("#task-tree", PlanPanel)
        tree.add_subtask(
            event.task_id,
            event.parent_task_id,
            event.description,
            "running",
        )
        # Track current node for tail mode
        tree.set_current_node(event.task_id)

        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_anchor(f"subtask:{event.task_id}")
        worklog.add_activity(f"Subtask [{event.index}/{event.total}]: {event.description}")
        self.call_later(self._take_screenshot)

    def on_subtask_completed(self, event: SubtaskCompleted) -> None:
        tree = self.query_one("#task-tree", PlanPanel)
        tree.update_subtask_status(event.task_id, event.status)
        self.call_later(self._take_screenshot)

    def on_claude_invocation_started(self, event: ClaudeInvocationStarted) -> None:
        worklog = self.query_one("#worklog", LogPanel)
        # Add separator line before each Claude session for readability
        worklog.add_separator()
        worklog.add_activity(f"Claude: {event.prompt_preview}")

    def on_claude_invocation_completed(self, event: ClaudeInvocationCompleted) -> None:
        """Handle Claude invocation completion with token metrics."""
        summary = self.query_one("#summary", OverviewPanel)
        summary.input_tokens += event.input_tokens
        summary.output_tokens += event.output_tokens
        summary.cached_tokens += event.cached_tokens
        summary.session_count += 1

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

    def on_phase_started(self, event: PhaseStarted) -> None:
        """Handle phase start."""
        tree = self.query_one("#task-tree", PlanPanel)
        worklog = self.query_one("#worklog", LogPanel)

        # Take first screenshot when meaningful content appears
        if not self._first_content_shown:
            self._first_content_shown = True
            self.call_later(self._take_screenshot)

        if event.task_id:
            # Subtask phase - update subtask's phase node
            tree.update_subtask_phase(event.task_id, event.phase, "running")
            worklog.add_anchor(f"taskphase:{event.task_id}:{event.phase}")
            # Track current node for tail mode (skip EXECUTE - its sub-phases are tracked)
            if event.phase != "EXECUTE":
                tree.set_current_node(f"{event.task_id}:{event.phase}")
        else:
            # Root task phase
            summary = self.query_one("#summary", OverviewPanel)
            summary.current_phase = event.phase
            tree.update_phase_status(event.phase, "running")
            worklog.add_anchor(f"phase:{event.phase}")
            worklog.add_phase_start(event.phase)
            # Track current node for tail mode
            tree.set_current_node(f"phase:{event.phase}")

    def on_execute_sub_phase_started(self, event: ExecuteSubPhaseStarted) -> None:
        """Handle execute sub-phase start (Analyze, Implement, Verify, Commit)."""
        tree = self.query_one("#task-tree", PlanPanel)
        tree.update_execute_sub_phase(event.task_id, event.sub_phase, "running")
        # Track current node for tail mode
        tree.set_current_node(f"{event.task_id}:EXECUTE:{event.sub_phase}")

        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_anchor(f"subphase:{event.task_id}:{event.sub_phase}")
        worklog.add_activity(f"Execute: {event.sub_phase}")

    def on_execute_sub_phase_completed(self, event: ExecuteSubPhaseCompleted) -> None:
        """Handle execute sub-phase completion."""
        tree = self.query_one("#task-tree", PlanPanel)
        tree.update_execute_sub_phase(event.task_id, event.sub_phase, "completed", event.duration_ms)
        self.call_later(self._take_screenshot)

    def on_verify_step_started(self, event: VerifyStepStarted) -> None:
        """Handle verification step start (Build/Lint/Test)."""
        tree = self.query_one("#task-tree", PlanPanel)
        tree.update_verify_step(event.task_id, event.step_name, "running")
        # Track current node for tail mode
        tree.set_current_node(f"{event.task_id}:EXECUTE:Verify:{event.step_name}")

        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_anchor(f"step:{event.task_id}:{event.step_name}")
        worklog.add_activity(f"Running {event.step_name}...")

    def on_verify_step_completed(self, event: VerifyStepCompleted) -> None:
        """Handle verification step completion."""
        tree = self.query_one("#task-tree", PlanPanel)
        status = "completed" if event.success else "failed"
        tree.update_verify_step(event.task_id, event.step_name, status, event.duration_ms)

        worklog = self.query_one("#worklog", LogPanel)
        result = "passed" if event.success else "FAILED"
        worklog.add_activity(f"{event.step_name} {result}")
        self.call_later(self._take_screenshot)

    def on_replan_started(self, event: ReplanStarted) -> None:
        """Handle subtask replanning after failure."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_replan(event.failed_subtask, event.attempt, event.max_attempts)
        self.call_later(self._take_screenshot)

    def on_parent_verify_started(self, event: ParentVerifyStarted) -> None:
        """Handle parent task verification start."""
        worklog = self.query_one("#worklog", LogPanel)
        tree_panel = self.query_one("#task-tree", PlanPanel)

        # Add parent verify node to task tree (left panel)
        tree_panel.add_parent_verify_node(
            event.task_id,
            event.attempt,
            event.max_attempts,
        )

        # Add anchor for navigation and activity message
        anchor_key = f"parent_verify:{event.task_id}:{event.attempt}"
        worklog.add_anchor(anchor_key)
        worklog.add_activity(
            f"Verifying parent objectives (attempt {event.attempt}/{event.max_attempts})..."
        )

        # Take screenshot to capture verification start
        self.call_later(self._take_screenshot)

    def on_parent_verify_completed(self, event: ParentVerifyCompleted) -> None:
        """Handle parent task verification completion."""
        worklog = self.query_one("#worklog", LogPanel)
        tree_panel = self.query_one("#task-tree", PlanPanel)

        # Determine status based on result
        if event.result == "OBJECTIVES_MET":
            status = "completed"
            worklog.add_activity("Parent objectives verified ✓")
        elif event.result == "GAPS_ADDRESSABLE":
            status = "completed"  # Verification succeeded, gaps found
            worklog.add_activity(f"Gaps found, adding {event.gaps_count} subtasks")
        else:  # GAPS_UNADDRESSABLE
            status = "failed"
            worklog.add_activity("Parent objectives unaddressable ✗")

        # Update parent verify node status in task tree (left panel)
        tree_panel.update_parent_verify_status(
            event.task_id,
            event.attempt,
            status,
            event.result,
        )

        self.call_later(self._take_screenshot)

    def on_planning_subtask(self, event: PlanningSubtask) -> None:
        """Handle subtask planning (magnitude + decompose) before execution."""
        worklog = self.query_one("#worklog", LogPanel)
        tree_panel = self.query_one("#task-tree", PlanPanel)

        # Add planning node to tree (similar to subtask but marked as planning)
        tree_panel.add_planning_subtask(
            event.task_id,
            event.parent_task_id,
            event.description,
            event.index,
            event.total,
        )
        # Track current node for tail mode
        tree_panel.set_current_node(event.task_id)

        # Log planning activity
        worklog.add_activity(
            f"Planning [{event.index + 1}/{event.total}]: {event.description}"
        )

        # Create anchor for navigation
        anchor_key = f"planning:{event.task_id}"
        worklog.add_anchor(anchor_key)

    def on_subtasks_ready(self, event: SubtasksReady) -> None:
        """Handle all subtasks planned and ready for execution."""
        tree_panel = self.query_one("#task-tree", PlanPanel)
        tree_panel.populate_execute_subtasks(event.subtasks)

    def on_subtask_mode_changed(self, event: "SubtaskModeChanged") -> None:
        """Handle LARGE subtask entering decompose or execute mode."""
        from .events import SubtaskModeChanged  # type: ignore
        tree_panel = self.query_one("#task-tree", PlanPanel)
        tree_panel.update_subtask_mode(event.task_id, event.mode)

    def on_subprocess_completed(self, event: SubprocessCompleted) -> None:
        """Handle subprocess completion."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_subprocess(event.cmd, event.returncode, event.stdout, event.stderr)

    def on_exception_logged(self, event: ExceptionLogged) -> None:
        """Handle exception logging with prominent display."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.add_exception(event.exc_type, event.message, event.context)
        self.call_later(self._take_screenshot)

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        """Handle tree node click to jump to that section in LogPanel."""
        # User clicked - disable tail mode in both panels
        tree = self.query_one("#task-tree", PlanPanel)
        tree.disable_tail_mode()

        node_data = event.node.data or {}
        anchor_key = self._compute_anchor_key(node_data)
        if anchor_key:
            worklog = self.query_one("#worklog", LogPanel)
            worklog.scroll_to_anchor(anchor_key)

    def _compute_anchor_key(self, node_data: dict) -> str | None:
        """Compute anchor key from node data."""
        # Root phase node (no task_id)
        if "phase" in node_data and "task_id" not in node_data:
            return f"phase:{node_data['phase']}"
        # Subtask or sub-node with task_id
        if "task_id" in node_data:
            task_id = node_data["task_id"]
            if "sub_phase" in node_data:
                return f"subphase:{task_id}:{node_data['sub_phase']}"
            if "step_name" in node_data:
                return f"step:{task_id}:{node_data['step_name']}"
            if "phase" in node_data:
                return f"taskphase:{task_id}:{node_data['phase']}"
            return f"subtask:{task_id}"
        return None

    def action_tail_mode(self) -> None:
        """Resume tail-follow mode in LogPanel and TaskTree."""
        worklog = self.query_one("#worklog", LogPanel)
        worklog.enable_tail_mode()
        tree = self.query_one("#task-tree", PlanPanel)
        tree.enable_tail_mode()
