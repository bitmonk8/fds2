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
            f"[b]Elapsed:[/b] {elapsed}"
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
        self, task_id: str, description: str, status: str = "pending"
    ) -> None:
        """Add a subtask under EXECUTE phase."""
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
            if node_data.get("phase") == "EXECUTE":
                desc_short = description[:40]
                if len(description) > 40:
                    desc_short += "..."
                node.add(
                    f"{icon} {desc_short}",
                    data={"task_id": task_id, "status": status},
                )
                node.expand()
                break

    def update_subtask_status(self, task_id: str, status: str) -> None:
        """Update a subtask's status."""
        tree = self.query_one("#task-tree", Tree)
        icons = {
            "pending": "○",
            "running": "▶",
            "completed": "✓",
            "failed": "✗",
        }
        icon = icons.get(status, "○")

        for phase_node in tree.root.children:
            for subtask_node in phase_node.children:
                node_data = subtask_node.data or {}
                if node_data.get("task_id") == task_id:
                    label = str(subtask_node.label)
                    # Remove old icon
                    for old_icon in icons.values():
                        if label.startswith(old_icon):
                            label = label[len(old_icon):].lstrip()
                            break
                    subtask_node.set_label(f"{icon} {label}")
                    node_data["status"] = status
                    return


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
