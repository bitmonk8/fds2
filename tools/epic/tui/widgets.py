"""Widgets for epic TUI."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static, Tree, RichLog, Input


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
    session_count: reactive[int] = reactive(0)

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

    def _format_duration(self, total_seconds: int) -> str:
        """Format duration as 'Xd Xh Xm Xs' showing only relevant units."""
        days, remainder = divmod(total_seconds, 86400)
        hours, remainder = divmod(remainder, 3600)
        minutes, seconds = divmod(remainder, 60)

        parts = []
        if days > 0:
            parts.append(f"{days}d")
        if hours > 0 or days > 0:
            parts.append(f"{hours}h")
        if minutes > 0 or hours > 0 or days > 0:
            parts.append(f"{minutes}m")
        parts.append(f"{seconds}s")

        return " ".join(parts)

    def _update_display(self) -> None:
        elapsed = "--:--"
        if self.started_at:
            delta = datetime.now() - self.started_at
            total_seconds = int(delta.total_seconds())
            elapsed = self._format_duration(total_seconds)

        problem_display = self.problem[:60]
        if len(self.problem) > 60:
            problem_display += "..."

        status_color = {
            "RUNNING": "green",
            "COMPLETED": "blue",
            "FAILED": "red",
            "PENDING": "yellow",
        }.get(self.status, "white")

        # Total input = new input + cached input (for accurate context size)
        total_input = self.input_tokens + self.cached_tokens
        content = (
            f"[b]EPIC:[/b] {self.branch or '--'} "
            f"[{status_color}][{self.status}][/{status_color}]\n"
            f"[b]Problem:[/b] {problem_display}\n"
            f"[b]Phase:[/b] {self.current_phase}  "
            f"[b]Magnitude:[/b] {self.magnitude}  "
            f"[b]Elapsed:[/b] {elapsed} | "
            f"[b]Sessions:[/b] {self.session_count} | "
            f"[b]In:[/b] {self._format_tokens(total_input)} | "
            f"[b]Out:[/b] {self._format_tokens(self.output_tokens)} | "
            f"[b]Cache hits:[/b] {self._format_tokens(self.cached_tokens)}"
        )

        try:
            self.query_one("#summary-content", Static).update(content)
        except Exception:
            pass


PHASE_NAMES = ["REQUIREMENTS_CAPTURE", "SETUP", "REQUIREMENTS", "RESEARCH", "MAGNITUDE", "DECOMPOSE", "EXECUTE"]
PHASE_DISPLAY = {
    "REQUIREMENTS_CAPTURE": "Capture",
    "SETUP": "Setup",
    "REQUIREMENTS": "Requirements",
    "RESEARCH": "Research",
    "MAGNITUDE": "Magnitude",
    "DECOMPOSE": "Decompose",
    "EXECUTE": "Execute",
}


class TaskTreePanel(Widget):
    """Tree view of phases and subtasks with status icons."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._task_nodes: dict[str, "TreeNode"] = {}

    def compose(self) -> ComposeResult:
        tree: Tree[dict] = Tree("Task Progress", id="task-tree-inner")
        tree.root.expand()
        for phase in PHASE_NAMES:
            display_name = PHASE_DISPLAY.get(phase, phase)
            label = f"[dim]{display_name}[/dim]"
            # Only EXECUTE and DECOMPOSE can have children (subtasks)
            allow_expand = phase in ("EXECUTE", "DECOMPOSE")
            tree.root.add(label, data={"phase": phase, "status": "pending"}, allow_expand=allow_expand)
        yield tree

    def _format_status_label(self, name: str, status: str, duration_str: str = "") -> str:
        """Format a label with color based on status."""
        colors = {
            "pending": "dim",
            "running": "yellow",
            "completed": "green",
            "failed": "red",
        }
        color = colors.get(status.lower(), "white")
        return f"[{color}]{name}{duration_str}[/{color}]"

    def update_phase_status(
        self, phase: str, status: str, duration_ms: Optional[int] = None
    ) -> None:
        """Update a phase node's status with color coding."""
        tree = self.query_one("#task-tree-inner", Tree)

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
                node.set_label(self._format_status_label(display_name, status, duration_str))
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
        tree = self.query_one("#task-tree-inner", Tree)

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

        desc_short = description[:40] + "..." if len(description) > 40 else description
        label = self._format_status_label(desc_short, status)
        node = parent_node.add(label, data={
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
        """Update a subtask's status with color coding."""
        if task_id not in self._task_nodes:
            return

        node = self._task_nodes[task_id]
        data = node.data or {}
        desc = data.get("description", "")
        desc_short = desc[:40] + "..." if len(desc) > 40 else desc

        node.set_label(self._format_status_label(desc_short, status))
        if node.data:
            node.data["status"] = status

    def update_subtask_phase(
        self,
        task_id: str,
        phase: str,
        status: str,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Update or create a phase node under a subtask."""
        if task_id not in self._task_nodes:
            return

        subtask_node = self._task_nodes[task_id]
        phase_key = f"{task_id}:{phase}"
        display_name = PHASE_DISPLAY.get(phase, phase)

        duration_str = ""
        if duration_ms is not None:
            seconds = duration_ms // 1000
            minutes = seconds // 60
            secs = seconds % 60
            duration_str = f" [{minutes:02d}:{secs:02d}]"

        label = self._format_status_label(display_name, status, duration_str)

        if phase_key in self._task_nodes:
            # Update existing phase node
            phase_node = self._task_nodes[phase_key]
            phase_node.set_label(label)
            if phase_node.data:
                phase_node.data["status"] = status
        else:
            # Create new phase node under subtask (leaf node, no expand arrow)
            phase_node = subtask_node.add(label, data={
                "phase": phase,
                "task_id": task_id,
                "status": status,
            }, allow_expand=False)
            subtask_node.expand()
            self._task_nodes[phase_key] = phase_node

            # Auto-scroll to new node
            tree = self.query_one("#task-tree-inner", Tree)
            tree.scroll_to_node(phase_node)

    def update_execute_sub_phase(
        self,
        task_id: str,
        sub_phase: str,
        status: str,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Update or create an execute sub-phase node (Analyze, Implement, Verify, Commit)."""
        # Find the EXECUTE phase node for this task
        execute_key = f"{task_id}:EXECUTE"
        if execute_key not in self._task_nodes:
            # If no EXECUTE phase node, add under subtask directly
            if task_id not in self._task_nodes:
                return
            parent_node = self._task_nodes[task_id]
        else:
            parent_node = self._task_nodes[execute_key]

        sub_phase_key = f"{task_id}:EXECUTE:{sub_phase}"

        duration_str = ""
        if duration_ms is not None:
            seconds = duration_ms // 1000
            minutes = seconds // 60
            secs = seconds % 60
            duration_str = f" [{minutes:02d}:{secs:02d}]"

        label = self._format_status_label(sub_phase, status, duration_str)

        if sub_phase_key in self._task_nodes:
            # Update existing sub-phase node
            sub_phase_node = self._task_nodes[sub_phase_key]
            sub_phase_node.set_label(label)
            if sub_phase_node.data:
                sub_phase_node.data["status"] = status
        else:
            # Create new sub-phase node (leaf node, no expand arrow)
            sub_phase_node = parent_node.add(label, data={
                "sub_phase": sub_phase,
                "task_id": task_id,
                "status": status,
            }, allow_expand=False)
            parent_node.expand()
            self._task_nodes[sub_phase_key] = sub_phase_node

            # Auto-scroll to new node
            tree = self.query_one("#task-tree-inner", Tree)
            tree.scroll_to_node(sub_phase_node)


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


class ConversationPanel(Widget):
    """Panel for conversation with user during requirements capture."""

    DEFAULT_CSS = """
    ConversationPanel {
        height: 1fr;
        border: solid magenta;
        padding: 0 1;
        display: none;
    }

    ConversationPanel.active {
        display: block;
    }

    ConversationPanel #conversation-log {
        height: 1fr;
        margin-bottom: 1;
    }

    ConversationPanel #conversation-input {
        dock: bottom;
        height: 3;
    }
    """

    input_enabled: reactive[bool] = reactive(False)

    def compose(self) -> ComposeResult:
        yield RichLog(id="conversation-log", highlight=True, markup=True, auto_scroll=True)
        yield Input(id="conversation-input", placeholder="Type your response...")

    def on_mount(self) -> None:
        self._update_input_state()

    def watch_input_enabled(self) -> None:
        self._update_input_state()

    def _update_input_state(self) -> None:
        try:
            inp = self.query_one("#conversation-input", Input)
            inp.disabled = not self.input_enabled
            if self.input_enabled:
                inp.focus()
        except Exception:
            pass

    def add_message(self, role: str, text: str) -> None:
        """Add a message to the conversation."""
        try:
            log = self.query_one("#conversation-log", RichLog)
        except Exception:
            return

        if role == "assistant":
            log.write(f"\n[cyan bold]Agent:[/cyan bold]")
            log.write(escape(text))
        elif role == "user":
            log.write(f"\n[green bold]You:[/green bold] {escape(text)}")
        else:
            log.write(escape(text))

    def show_prompt(self, prompt: str) -> None:
        """Show a prompt and enable input."""
        if prompt:
            self.add_message("assistant", prompt)
        self.input_enabled = True

    def clear_input(self) -> None:
        """Clear the input field."""
        try:
            inp = self.query_one("#conversation-input", Input)
            inp.value = ""
        except Exception:
            pass

    def get_input_value(self) -> str:
        """Get current input value."""
        try:
            inp = self.query_one("#conversation-input", Input)
            return inp.value
        except Exception:
            return ""
