"""Widgets for epic TUI."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static, Tree, RichLog


class SummaryPanel(Static):
    """Top panel showing branch, problem, phase, magnitude, elapsed."""

    branch: reactive[str] = reactive("")
    problem: reactive[str] = reactive("")
    current_phase: reactive[str] = reactive("SETUP")
    magnitude: reactive[str] = reactive("--")
    status: reactive[str] = reactive("RUNNING")
    started_at: reactive[Optional[datetime]] = reactive(None)
    input_tokens: reactive[int] = reactive(0)
    output_tokens: reactive[int] = reactive(0)
    cached_tokens: reactive[int] = reactive(0)

    def compose(self) -> ComposeResult:
        yield Static(id="summary-content")

    def on_mount(self) -> None:
        self.set_interval(1, self._update_display)
        self._update_display()

    def watch_branch(self) -> None:
        self._update_display()

    def watch_current_phase(self) -> None:
        self._update_display()

    def watch_magnitude(self) -> None:
        self._update_display()

    def watch_status(self) -> None:
        self._update_display()

    def _format_tokens(self, count: int) -> str:
        """Format token count for display (e.g., 125K)."""
        if count >= 1000:
            return f"{count / 1000:.1f}K"
        return str(count)

    def _update_display(self) -> None:
        elapsed = "--:--"
        if self.started_at:
            delta = datetime.now() - self.started_at
            total_seconds = int(delta.total_seconds())
            minutes = total_seconds // 60
            seconds = total_seconds % 60
            elapsed = f"{minutes:02d}:{seconds:02d}"

        problem_display = self.problem[:60]
        if len(self.problem) > 60:
            problem_display += "..."

        status_color = {
            "RUNNING": "green",
            "COMPLETED": "blue",
            "FAILED": "red",
            "PENDING": "yellow",
        }.get(self.status, "white")

        content = (
            f"[b]EPIC:[/b] {self.branch or '--'} "
            f"[{status_color}][{self.status}][/{status_color}]\n"
            f"[b]Problem:[/b] {problem_display}\n"
            f"[b]Phase:[/b] {self.current_phase}  "
            f"[b]Magnitude:[/b] {self.magnitude}  "
            f"[b]Elapsed:[/b] {elapsed} | "
            f"[b]In:[/b] {self._format_tokens(self.input_tokens)} | "
            f"[b]Out:[/b] {self._format_tokens(self.output_tokens)} | "
            f"[b]Cache:[/b] {self._format_tokens(self.cached_tokens)}"
        )

        try:
            self.query_one("#summary-content", Static).update(content)
        except Exception:
            pass


PHASE_NAMES = ["SETUP", "REQUIREMENTS", "RESEARCH", "MAGNITUDE", "DECOMPOSE", "EXECUTE"]
PHASE_DISPLAY = {
    "SETUP": "Setup",
    "REQUIREMENTS": "Requirements",
    "RESEARCH": "Research",
    "MAGNITUDE": "Magnitude",
    "DECOMPOSE": "Decompose",
    "EXECUTE": "Execute",
}


class TaskTreePanel(Widget):
    """Tree view of phases and subtasks with status icons."""

    def __init__(self) -> None:
        super().__init__()
        self._task_nodes: dict[str, "TreeNode"] = {}

    def compose(self) -> ComposeResult:
        tree: Tree[dict] = Tree("Task Progress", id="task-tree")
        tree.root.expand()
        for phase in PHASE_NAMES:
            display_name = PHASE_DISPLAY.get(phase, phase)
            tree.root.add(f"○ {display_name}", data={"phase": phase, "status": "pending"})
        yield tree

    def update_phase_status(
        self, phase: str, status: str, duration_ms: Optional[int] = None
    ) -> None:
        """Update a phase node's status icon and optional duration."""
        tree = self.query_one("#task-tree", Tree)
        icons = {
            "pending": "○",
            "running": "▶",
            "completed": "✓",
            "failed": "✗",
        }
        icon = icons.get(status, "○")

        for node in tree.root.children:
            node_data = node.data or {}
            if node_data.get("phase") == phase:
                display_name = PHASE_DISPLAY.get(phase, phase)
                duration_str = ""
                if duration_ms is not None:
                    seconds = duration_ms // 1000
                    minutes = seconds // 60
                    secs = seconds % 60
                    duration_str = f" [{minutes:02d}:{secs:02d}]"
                node.set_label(f"{icon} {display_name}{duration_str}")
                node_data["status"] = status
                if duration_ms is not None:
                    node_data["duration_ms"] = duration_ms
                break

    def add_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        status: str = "pending",
    ) -> None:
        """Add a subtask, nesting under parent if provided."""
        tree = self.query_one("#task-tree", Tree)

        # Find parent node
        if parent_task_id and parent_task_id in self._task_nodes:
            parent_node = self._task_nodes[parent_task_id]
        else:
            # Default to EXECUTE phase for root task's subtasks
            parent_node = None
            for node in tree.root.children:
                node_data = node.data or {}
                if node_data.get("phase") == "EXECUTE":
                    parent_node = node
                    break
            if parent_node is None:
                parent_node = tree.root

        icon = {"pending": "○", "running": "▶", "completed": "✓", "failed": "✗"}.get(status, "○")
        desc_short = description[:40] + "..." if len(description) > 40 else description
        node = parent_node.add(f"{icon} {desc_short}", data={
            "task_id": task_id,
            "status": status,
            "description": description,
        })
        parent_node.expand()

        # Track for future nesting
        self._task_nodes[task_id] = node

        # Auto-scroll to node
        tree.scroll_to_node(node)

    def update_subtask_status(self, task_id: str, status: str) -> None:
        """Update a subtask's status icon."""
        if task_id not in self._task_nodes:
            return

        node = self._task_nodes[task_id]
        data = node.data or {}
        icon = {"pending": "○", "running": "▶", "completed": "✓", "failed": "✗", "COMPLETED": "✓", "FAILED": "✗"}.get(status, "○")
        desc = data.get("description", "")
        desc_short = desc[:40] + "..." if len(desc) > 40 else desc

        node.set_label(f"{icon} {desc_short}")
        if node.data:
            node.data["status"] = status


class ActivityPanel(Static):
    """Shows current activity and duration."""

    activity: reactive[str] = reactive("Initializing...")
    activity_started: reactive[Optional[datetime]] = reactive(None)

    def compose(self) -> ComposeResult:
        yield Static(id="activity-content")

    def on_mount(self) -> None:
        self.set_interval(1, self._update_display)
        self._update_display()

    def watch_activity(self) -> None:
        self.activity_started = datetime.now()
        self._update_display()

    def _update_display(self) -> None:
        duration = ""
        if self.activity_started:
            delta = datetime.now() - self.activity_started
            total_seconds = int(delta.total_seconds())
            minutes = total_seconds // 60
            seconds = total_seconds % 60
            duration = f" [{minutes:02d}:{seconds:02d}]"

        try:
            self.query_one("#activity-content", Static).update(
                f"[b]▶[/b] {self.activity}{duration}"
            )
        except Exception:
            pass


class LogPanel(VerticalScroll):
    """Scrollable log panel."""

    def compose(self) -> ComposeResult:
        yield RichLog(id="log-output", highlight=True, markup=True, auto_scroll=True)

    def add_log(self, level: str, message: str, timestamp: str) -> None:
        try:
            log_widget = self.query_one("#log-output", RichLog)
        except Exception:
            return

        level_colors = {
            "ERROR": "red",
            "WARNING": "yellow",
            "INFO": "green",
            "DEBUG": "dim",
        }
        color = level_colors.get(level, "white")

        log_widget.write(f"[dim]{timestamp}[/dim] [{color}]{level:7}[/{color}] {escape(message)}")


class StreamPanel(Widget):
    """Panel for displaying live Claude output."""

    DEFAULT_CSS = """
    StreamPanel {
        height: 1fr;
        border: solid cyan;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield RichLog(id="stream-log", highlight=True, markup=True)

    def append_text(self, text: str) -> None:
        """Append streamed text."""
        log = self.query_one("#stream-log", RichLog)
        log.write(text)

    def append_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        """Append tool use indicator."""
        log = self.query_one("#stream-log", RichLog)

        icon = {"running": "▶", "completed": "✓", "failed": "✗"}.get(status, "?")
        color = {"running": "yellow", "completed": "green", "failed": "red"}.get(status, "white")

        # Format tool display
        detail = self._format_tool_detail(tool_name, tool_input)
        log.write(f"[{color}]{icon}[/{color}] {detail}")

    def _format_tool_detail(self, tool_name: str, tool_input: dict) -> str:
        """Format tool invocation for display."""
        if tool_name == "Read":
            path = tool_input.get("file_path", "?")
            return f"Reading {path}"
        elif tool_name == "Edit":
            path = tool_input.get("file_path", "?")
            return f"Editing {path}"
        elif tool_name == "Write":
            path = tool_input.get("file_path", "?")
            return f"Writing {path}"
        elif tool_name == "Bash":
            cmd = tool_input.get("command", "?")[:50]
            return f"Running: {cmd}"
        elif tool_name == "Glob":
            pattern = tool_input.get("pattern", "?")
            return f"Searching: {pattern}"
        elif tool_name == "Grep":
            pattern = tool_input.get("pattern", "?")
            return f"Grep: {pattern}"
        else:
            return f"{tool_name}"

    def clear(self) -> None:
        """Clear the stream panel."""
        log = self.query_one("#stream-log", RichLog)
        log.clear()
