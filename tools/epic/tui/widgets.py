"""Widgets for epic TUI."""

from __future__ import annotations

import contextlib
from datetime import datetime
from typing import TYPE_CHECKING

from rich.markup import escape
from rich.text import Text
from textual.app import ComposeResult
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import RichLog, Static, Tree
from textual.widgets.tree import TreeNode

if TYPE_CHECKING:
    from ..state import EpicState

from ..state import TaskStatus


class OverviewPanel(Static):
    """Top panel showing branch, problem, current task, elapsed."""

    branch: reactive[str] = reactive("")
    problem: reactive[str] = reactive("")
    current_task: reactive[str] = reactive("Initializing")
    current_task_type: reactive[str] = reactive("")
    replan_count: reactive[int] = reactive(0)
    status: reactive[str] = reactive("RUNNING")
    started_at: reactive[datetime | None] = reactive(None)

    # Per-model metrics
    haiku_sessions: reactive[int] = reactive(0)
    haiku_input: reactive[int] = reactive(0)
    haiku_output: reactive[int] = reactive(0)
    haiku_cached: reactive[int] = reactive(0)
    haiku_cost: reactive[float] = reactive(0.0)

    sonnet_sessions: reactive[int] = reactive(0)
    sonnet_input: reactive[int] = reactive(0)
    sonnet_output: reactive[int] = reactive(0)
    sonnet_cached: reactive[int] = reactive(0)
    sonnet_cost: reactive[float] = reactive(0.0)

    opus_sessions: reactive[int] = reactive(0)
    opus_input: reactive[int] = reactive(0)
    opus_output: reactive[int] = reactive(0)
    opus_cached: reactive[int] = reactive(0)
    opus_cost: reactive[float] = reactive(0.0)

    # Display toggle state
    expanded: reactive[bool] = reactive(False)

    def compose(self) -> ComposeResult:
        self.border_title = "Overview"
        yield Static(id="summary-content")

    def on_mount(self) -> None:
        self.set_interval(1, self._update_display)
        self._update_display()

    def watch_branch(self) -> None:
        self._update_display()

    def watch_current_task(self) -> None:
        self._update_display()

    def watch_current_task_type(self) -> None:
        self._update_display()

    def watch_replan_count(self) -> None:
        self._update_display()

    def watch_status(self) -> None:
        self._update_display()

    def watch_expanded(self) -> None:
        self._update_display()

    def watch_haiku_sessions(self) -> None:
        self._update_display()

    def watch_haiku_input(self) -> None:
        self._update_display()

    def watch_haiku_output(self) -> None:
        self._update_display()

    def watch_haiku_cached(self) -> None:
        self._update_display()

    def watch_haiku_cost(self) -> None:
        self._update_display()

    def watch_sonnet_sessions(self) -> None:
        self._update_display()

    def watch_sonnet_input(self) -> None:
        self._update_display()

    def watch_sonnet_output(self) -> None:
        self._update_display()

    def watch_sonnet_cached(self) -> None:
        self._update_display()

    def watch_sonnet_cost(self) -> None:
        self._update_display()

    def watch_opus_sessions(self) -> None:
        self._update_display()

    def watch_opus_input(self) -> None:
        self._update_display()

    def watch_opus_output(self) -> None:
        self._update_display()

    def watch_opus_cached(self) -> None:
        self._update_display()

    def watch_opus_cost(self) -> None:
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

    def _clamp_text(self, text: str, max_width: int) -> str:
        """Clamp text to max_width, preserving rightmost chars (more important).

        Uses visual length (excluding Rich markup) for proper width calculation.
        """
        visual_len = len(Text.from_markup(text).plain)
        if visual_len <= max_width:
            return text
        if max_width <= 3:
            return "..."[:max_width]
        # For truncation, work with plain text since preserving partial markup is complex
        plain = Text.from_markup(text).plain
        return "..." + plain[-(max_width - 3) :]

    def _render_metrics_collapsed(self) -> str:
        """Render single-line metrics with totals."""
        total_sessions = self.haiku_sessions + self.sonnet_sessions + self.opus_sessions
        total_input = self.haiku_input + self.sonnet_input + self.opus_input
        total_output = self.haiku_output + self.sonnet_output + self.opus_output
        total_cached = self.haiku_cached + self.sonnet_cached + self.opus_cached
        total_cost = self.haiku_cost + self.sonnet_cost + self.opus_cost

        return (
            f"[b]Sessions:[/b] {total_sessions} | "
            f"[b]In:[/b] {self._format_tokens(total_input)} | "
            f"[b]Out:[/b] {self._format_tokens(total_output)} | "
            f"[b]Cache:[/b] {self._format_tokens(total_cached)} | "
            f"[b]Cost:[/b] ${total_cost:.2f}  "
            f"[dim](m: breakdown)[/dim]"
        )

    def _render_metrics_expanded(self) -> str:
        """Render per-model metrics table."""
        from rich.console import Console
        from rich.table import Table

        table = Table(show_header=True, box=None, padding=(0, 2))
        table.add_column("", style="bold")
        table.add_column("Sessions", justify="right")
        table.add_column("Input", justify="right")
        table.add_column("Output", justify="right")
        table.add_column("Cached", justify="right")
        table.add_column("Cost", justify="right")

        table.add_row(
            "Haiku",
            str(self.haiku_sessions),
            self._format_tokens(self.haiku_input),
            self._format_tokens(self.haiku_output),
            self._format_tokens(self.haiku_cached),
            f"${self.haiku_cost:.2f}",
        )
        table.add_row(
            "Sonnet",
            str(self.sonnet_sessions),
            self._format_tokens(self.sonnet_input),
            self._format_tokens(self.sonnet_output),
            self._format_tokens(self.sonnet_cached),
            f"${self.sonnet_cost:.2f}",
        )
        table.add_row(
            "Opus",
            str(self.opus_sessions),
            self._format_tokens(self.opus_input),
            self._format_tokens(self.opus_output),
            self._format_tokens(self.opus_cached),
            f"${self.opus_cost:.2f}",
        )

        # Render table to string
        console = Console()
        with console.capture() as capture:
            console.print(table)
        return capture.get()

    def _update_display(self) -> None:
        elapsed = "--:--"
        if self.started_at:
            delta = datetime.now() - self.started_at
            total_seconds = int(delta.total_seconds())
            elapsed = self._format_duration(total_seconds)

        status_color = {
            "RUNNING": "green",
            "COMPLETED": "blue",
            "FAILED": "red",
            "PENDING": "yellow",
        }.get(self.status, "white")

        # Calculate available widths based on actual panel width (fallback to 80 if not yet mounted)
        # Line 1: "EPIC: " (6) + branch + " " (1) + "[STATUS]" (~10) = branch gets ~63
        # Problem line wraps naturally - no clamping needed since panel has height: auto
        panel_width = self.size.width if self.size.width > 0 else 80
        branch_max = panel_width - 6 - 1 - len(self.status) - 2  # "[" and "]"

        branch_display = self._clamp_text(self.branch or "--", branch_max)
        problem_display = self.problem

        # Format current task with type icon
        task_icon = TASK_TYPE_ICONS.get(self.current_task_type, "")
        task_name_display = format_task_name_for_display(self.current_task)
        task_display = f"{task_icon} {task_name_display}" if task_icon else task_name_display

        # Build metrics section based on expanded state
        if self.expanded:
            metrics_section = self._render_metrics_expanded()
        else:
            metrics_section = self._render_metrics_collapsed()

        content = (
            f"[b]Epic:[/b] {branch_display} "
            f"[{status_color}][{self.status}][/{status_color}]\n"
            f"[b]Problem:[/b] {problem_display}\n"
            f"[b]Task:[/b] {task_display}  "
            f"[b]Replans:[/b] {self.replan_count}  "
            f"[b]Elapsed:[/b] {elapsed}\n"
            f"{metrics_section}"
        )

        with contextlib.suppress(Exception):
            self.query_one("#summary-content", Static).update(content)


TASK_TYPE_ICONS = {
    "EXPLORE": "🔍",
    "RESEARCH": "📚",
    "DESIGN": "📐",
    "IMPLEMENTATION": "⚙️",
    "PLAN": "📋",
    "VERIFY": "✅",
}


def format_task_name_for_display(name: str) -> str:
    """Convert internal task name to display format.

    Converts 'foo-bar' to 'Foo Bar'.
    """
    return name.replace("-", " ").title()


class PlanPanel(Widget):
    """Tree view of tasks with status icons and type indicators.

    Reads directly from EpicState - no shadow copy. On any state change,
    call refresh() to rebuild the tree from the authoritative source.
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._task_nodes: dict[str, TreeNode] = {}
        self._tail_mode: bool = True  # Start in tail mode
        self._current_node_key: str | None = None  # Key of current/active node
        self._programmatic_selection: bool = (
            False  # Flag to distinguish programmatic vs user selection
        )
        # Reference to authoritative state (set via set_state())
        self._state: EpicState | None = None
        # Current task phases for TUI display
        self._current_task_phases: dict | None = (
            None  # {"task_id", "phases", "current_phase_index"}
        )

    def set_state(self, state: EpicState) -> None:
        """Set the EpicState reference. Must be called before refresh()."""
        self._state = state

    def compose(self) -> ComposeResult:
        self.border_title = "Plan"
        tree: Tree[dict] = Tree("Task Tree", id="task-tree-inner")
        tree.show_root = False
        tree.root.expand()
        yield tree

    def _format_status_label(self, name: str, status: str, duration_str: str = "") -> str:
        """Format a label with color based on status."""
        colors = {
            "pending": "dim",
            "planning": "cyan",
            "running": "yellow",
            "completed": "green",
            "failed": "red",
        }
        color = colors.get(status.lower(), "white")
        return f"[{color}]{name}{duration_str}[/{color}]"

    def _get_node_depth(self, node: TreeNode) -> int:
        """Calculate depth of a node from root."""
        depth = 0
        current = node
        while current.parent is not None:
            depth += 1
            current = current.parent
        return depth

    def _truncate_for_tree(
        self, text: str, parent_node: TreeNode, extra_prefix_len: int = 0
    ) -> str:
        """Truncate text based on available width at this tree depth.

        Uses actual widget width, each level uses ~4 chars for indent.
        extra_prefix_len accounts for prefixes like "[1/10] " added to the label.
        """
        # Get actual panel width (fallback to 40 if not yet mounted)
        panel_width = self.size.width if self.size.width > 0 else 40
        # Calculate available width: panel - 2 (border) - 4*(depth+1) for indent
        parent_depth = self._get_node_depth(parent_node)
        child_depth = parent_depth + 1
        available = panel_width - 2 - (4 * child_depth) - extra_prefix_len
        # Minimum 12 chars to show something useful
        available = max(12, available)

        # Measure visual width excluding Rich markup
        visual_len = len(Text.from_markup(text).plain)
        if visual_len > available:
            # Truncate the plain text, preserving markup structure is complex,
            # so strip markup for truncation
            plain = Text.from_markup(text).plain
            return plain[: available - 3] + "..."
        return text

    def refresh_from_state(self) -> None:
        """Rebuild entire tree from EpicState (the authoritative source).

        Called on any plan change to ensure tree stays in sync.
        Shows task hierarchy with type icons and status indicators.
        """
        tree = self.query_one("#task-tree-inner", Tree)

        # Clear all nodes except root
        tree.root.remove_children()
        self._task_nodes.clear()

        if self._state is None or not self._state.tasks:
            return

        # Build tree recursively from root
        self._build_task_subtree(tree.root, self._state.root_task_id)

        # Auto-scroll to current node if in tail mode
        if self._tail_mode and self._current_node_key:
            self._select_and_reveal_current()

    def _has_running_descendant(self, task_id: str) -> bool:
        """Check if any descendant of the given task is RUNNING.

        Used for parent GROUP highlighting - if any child is running,
        the GROUP parent should also appear highlighted.
        """
        if self._state is None:
            return False

        task = self._state.tasks.get(task_id)
        if not task:
            return False

        for child_id in task.children:
            child = self._state.tasks.get(child_id)
            if not child:
                continue
            if child.status == TaskStatus.RUNNING:
                return True
            if self._has_running_descendant(child_id):
                return True
        return False

    def _add_phase_nodes(self, parent_node: TreeNode, phases: list[dict]) -> None:
        """Add phase nodes as children of the task node.

        Args:
            parent_node: The task node to add phases to
            phases: List of {"name": str, "status": str} phase dicts
        """
        for phase in phases:
            phase_name = phase["name"]
            phase_status = phase["status"]

            # Phase status icons
            status_icon = {
                "pending": "[ ]",
                "in_progress": "[→]",
                "completed": "[✓]",
                "failed": "[✗]",
            }.get(phase_status, "[ ]")

            # Color based on status
            if phase_status == "completed":
                label = f"[green]{status_icon} {phase_name}[/green]"
            elif phase_status == "failed":
                label = f"[red]{status_icon} {phase_name}[/red]"
            elif phase_status == "in_progress":
                label = f"[yellow]{status_icon} {phase_name}[/yellow]"
            else:  # pending
                label = f"[dim]{status_icon} {phase_name}[/dim]"

            # Add as leaf node (no data, not expandable)
            parent_node.add_leaf(label)

    def _build_task_subtree(self, parent_node: TreeNode, task_id: str) -> None:
        """Recursively build task subtree."""
        if self._state is None:
            return

        task = self._state.tasks.get(task_id)
        if not task:
            return

        # Use name for tree display, fall back to description
        raw_name = task.name if task.name else task.description
        display_name = format_task_name_for_display(raw_name)
        task_type = task.type.value
        status = task.status.value
        children = task.children
        description = task.description

        # Format label with type icon
        type_icon = TASK_TYPE_ICONS.get(task_type, "")

        # Truncate name for tree width (use name, not description)
        desc_short = self._truncate_for_tree(display_name, parent_node)

        # Status icons
        status_icon = {
            "PENDING": "[ ]",
            "RUNNING": "[→]",
            "COMPLETED": "[✓]",
            "FAILED": "[✗]",
        }.get(status, "[ ]")

        # Color based on status
        # GROUP tasks with running descendants should also appear yellow
        has_running_child = task_type == "GROUP" and self._has_running_descendant(task_id)
        if status == "COMPLETED":
            label = f"[green]{status_icon} {type_icon} {desc_short}[/green]"
        elif status == "FAILED":
            label = f"[red]{status_icon} {type_icon} {desc_short}[/red]"
        elif status == "RUNNING" or has_running_child:
            label = f"[yellow]{status_icon} {type_icon} {desc_short}[/yellow]"
        else:  # PENDING
            label = f"[dim]{status_icon} {type_icon} {desc_short}[/dim]"

        node = parent_node.add(
            label,
            data={
                "task_id": task_id,
                "status": status,
                "type": task_type,
                "description": description,
            },
            allow_expand=len(children) > 0,
        )

        self._task_nodes[task_id] = node

        # If this is the current running task with phases, add phase nodes
        if (
            self._current_task_phases
            and self._current_task_phases["task_id"] == task_id
            and status == "RUNNING"
        ):
            self._add_phase_nodes(node, self._current_task_phases["phases"])
            node.expand()
        # Expand node if it has children and:
        # - It's a GROUP (containers should always show children), OR
        # - It's running or completed
        elif children and (task_type == "GROUP" or status in ("RUNNING", "COMPLETED")):
            node.expand()

        # Recursively build children
        for child_id in children:
            self._build_task_subtree(node, child_id)

    def hydrate_from_state(
        self,
        _tasks: dict[
            str, dict
        ],  # task_id -> {"parent": str|None, "desc": str, "type": str, "status": str, "children": list[str]}
    ) -> None:
        """Hydrate panel state on resume from existing EpicState.

        Called once at the start of a resume session to restore the view
        to match the persisted state. The _tasks dict is ignored - we read
        directly from EpicState which must already be set via set_state().

        Args:
            _tasks: Ignored. Kept for API compatibility during transition.
        """
        self.refresh_from_state()

    def add_task(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        task_type: str,
        status: str = "PENDING",
        name: str = "",
    ) -> None:
        """Refresh tree after a task was added to EpicState.

        Note: The task must already exist in EpicState - this method just
        triggers a tree refresh. Parameters are kept for API compatibility.
        """
        self.refresh_from_state()

    def update_task_status(self, task_id: str, status: str) -> None:
        """Refresh tree after a task status was updated in EpicState.

        Note: The status must already be updated in EpicState - this method
        just triggers a tree refresh. Parameters are kept for API compatibility.
        """
        self.refresh_from_state()

    def add_task_children(
        self,
        parent_task_id: str,
        children: list[tuple[str, str, str, str]],  # (task_id, task_type, name, description)
    ) -> None:
        """Refresh tree after children were added to EpicState.

        Note: Children must already exist in EpicState - this method just
        triggers a tree refresh. Parameters are kept for API compatibility.
        """
        self.refresh_from_state()

    def remove_task(self, task_id: str) -> None:
        """Refresh tree after a task was removed from EpicState.

        Note: The task must already be removed from EpicState - this method
        just triggers a tree refresh. Parameters are kept for API compatibility.
        """
        self.refresh_from_state()

    def get_task_path(self, task_id: str) -> str:
        """Get composite path for a task (e.g., 'root/explore-codebase')."""
        if self._state is None or task_id not in self._state.tasks:
            return ""

        # Build path from task to root
        path_parts = []
        current_id: str | None = task_id
        while current_id:
            task = self._state.tasks.get(current_id)
            if not task:
                break
            name = task.name if task.name else task.description
            path_parts.append(name)
            current_id = task.parent_id

        # Reverse to get root-first order
        path_parts.reverse()
        return "/".join(path_parts)

    def enable_tail_mode(self) -> None:
        """Enable tail mode - follow current task in tree."""
        self._tail_mode = True
        self._select_and_reveal_current()

    def disable_tail_mode(self) -> None:
        """Disable tail mode - stop following current task."""
        self._tail_mode = False

    def set_current_node(self, key: str) -> None:
        """Set the current/active node and select it if in tail mode."""
        self._current_node_key = key
        if self._tail_mode:
            self._select_and_reveal_current()

    def _select_and_reveal_current(self) -> None:
        """Select and scroll to the current node."""
        if not self._current_node_key:
            return
        if self._current_node_key not in self._task_nodes:
            return
        node = self._task_nodes[self._current_node_key]
        tree = self.query_one("#task-tree-inner", Tree)
        # Set flag to indicate this is programmatic selection (not user click)
        self._programmatic_selection = True
        tree.select_node(node)
        tree.scroll_to_node(node)
        self._programmatic_selection = False

    def is_programmatic_selection(self) -> bool:
        """Check if the current selection was triggered programmatically."""
        return self._programmatic_selection

    def update_task_phases(
        self,
        task_id: str,
        phases: list[dict],
        current_phase_index: int,
    ) -> None:
        """Update phases for the current task and refresh display.

        Args:
            task_id: The task whose phases are being updated
            phases: List of {"name": str, "status": str} dicts
            current_phase_index: Index of the current phase
        """
        self._current_task_phases = {
            "task_id": task_id,
            "phases": phases,
            "current_phase_index": current_phase_index,
        }
        self.refresh_from_state()

    def clear_task_phases(self) -> None:
        """Clear phase tracking (called when task completes)."""
        self._current_task_phases = None
        self.refresh_from_state()


class LogPanel(Widget):
    """Unified timeline panel combining activity, stream, and log views."""

    DEFAULT_CSS = """
    LogPanel {
        height: 1fr;
        border: solid cyan;
        padding: 0 1;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._phase_start_time: datetime | None = None
        self._anchors: dict[str, float] = {}  # anchor_key -> scroll_y position
        self._auto_scroll: bool = True

    def compose(self) -> ComposeResult:
        self.border_title = "Log"
        # auto_scroll=False - we manage scrolling manually for click-to-jump support
        yield RichLog(id="worklog", highlight=True, markup=True, auto_scroll=False, wrap=True)

    def _get_log(self) -> RichLog:
        return self.query_one("#worklog", RichLog)

    def _format_duration(self, start: datetime) -> str:
        """Format duration as MM:SS."""
        delta = datetime.now() - start
        total_seconds = int(delta.total_seconds())
        minutes = total_seconds // 60
        seconds = total_seconds % 60
        return f"{minutes:02d}:{seconds:02d}"

    def _maybe_auto_scroll(self) -> None:
        """Scroll to bottom if auto-scroll is enabled, or re-enable if user is at bottom."""
        log = self._get_log()
        if not self._auto_scroll:
            # Re-engage tail mode if user has scrolled back to bottom
            # Use small tolerance (5 lines) to handle edge cases
            at_bottom = log.scroll_y >= log.max_scroll_y - 5
            if at_bottom:
                self._auto_scroll = True
        if self._auto_scroll:
            log.scroll_end(animate=False)

    def add_anchor(self, key: str) -> None:
        """Record current scroll position as an anchor for click-to-jump."""
        log = self._get_log()
        self._anchors[key] = log.max_scroll_y

    def scroll_to_anchor(self, key: str) -> None:
        """Scroll to a previously recorded anchor position."""
        if key in self._anchors:
            self._auto_scroll = False
            log = self._get_log()
            log.scroll_to(y=self._anchors[key], animate=False)

    def enable_tail_mode(self) -> None:
        """Re-enable auto-scroll and scroll to end."""
        self._auto_scroll = True
        log = self._get_log()
        log.scroll_end(animate=False)

    def add_text(self, text: str) -> None:
        """Add streamed Claude output text."""
        self._get_log().write(text)
        self._maybe_auto_scroll()

    def add_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        """Add tool invocation with status icon."""
        icon = {"running": "▶", "completed": "✓", "failed": "✗"}.get(status, "?")
        color = {"running": "yellow", "completed": "green", "failed": "red"}.get(status, "white")
        detail = self._format_tool_detail(tool_name, tool_input)
        self._get_log().write(f"[{color}]{icon}[/{color}] [cyan]{detail}[/cyan]")
        self._maybe_auto_scroll()

    def _format_tool_detail(self, tool_name: str, tool_input: dict) -> str:
        """Format tool invocation for display."""
        if tool_name == "Read":
            path = tool_input.get("file_path", "?")
            return f"Read {path}"
        elif tool_name == "Edit":
            path = tool_input.get("file_path", "?")
            return f"Edit {path}"
        elif tool_name == "Write":
            path = tool_input.get("file_path", "?")
            return f"Write {path}"
        elif tool_name == "Bash":
            cmd = tool_input.get("command", "?")
            return f"Bash: {cmd}"
        elif tool_name == "Glob":
            pattern = tool_input.get("pattern", "?")
            return f"Glob: {pattern}"
        elif tool_name == "Grep":
            pattern = tool_input.get("pattern", "?")
            return f"Grep: {pattern}"
        else:
            return tool_name

    def add_metrics(
        self, cost_usd: float, duration_ms: int, input_tokens: int, output_tokens: int
    ) -> None:
        """Add task completion metrics."""
        seconds = duration_ms // 1000
        in_fmt = f"{input_tokens / 1000:.1f}K" if input_tokens >= 1000 else str(input_tokens)
        out_fmt = f"{output_tokens / 1000:.1f}K" if output_tokens >= 1000 else str(output_tokens)
        self._get_log().write(
            f"[dim]Cost: ${cost_usd:.4f} · {seconds}s · In: {in_fmt} · Out: {out_fmt}[/dim]"
        )
        self._maybe_auto_scroll()

    def add_log(self, level: str, message: str) -> None:
        """Add log entry (INFO/WARNING/ERROR only, no DEBUG)."""
        if level == "DEBUG":
            return
        level_colors = {"ERROR": "red", "WARNING": "yellow", "INFO": "green"}
        color = level_colors.get(level, "white")
        self._get_log().write(f"[{color}]{level}:[/{color}] {escape(message)}")
        self._maybe_auto_scroll()

    def add_activity(self, message: str) -> None:
        """Add activity status update."""
        self._get_log().write(f"[bold]▶[/bold] {escape(message)}")
        self._maybe_auto_scroll()

    def add_separator(self) -> None:
        """Add a visual separator line."""
        self._get_log().write("[dim]────────────────────────────────────────[/dim]")
        self._maybe_auto_scroll()

    def add_replan(self, failed_subtask: str, attempt: int, max_attempts: int) -> None:
        """Add prominent replan notification after subtask failure."""
        log = self._get_log()
        log.write("")
        log.write("[bold yellow]════════════════════════════════════════[/bold yellow]")
        log.write(f"[bold yellow]  ⟳ REPLANNING ({attempt}/{max_attempts})[/bold yellow]")
        log.write(f"[yellow]  Failed: {escape(failed_subtask)}[/yellow]")
        log.write("[bold yellow]════════════════════════════════════════[/bold yellow]")
        self._maybe_auto_scroll()

    def add_subprocess(self, cmd: list[str], returncode: int, stdout: str, stderr: str) -> None:
        """Add subprocess execution result."""
        cmd_str = " ".join(cmd[:3])
        if len(cmd) > 3:
            cmd_str += "..."
        if returncode == 0:
            self._get_log().write(f"[dim]$ {escape(cmd_str)} [green]✓[/green][/dim]")
        else:
            self._get_log().write(
                f"[yellow]$ {escape(cmd_str)} [red]exit {returncode}[/red][/yellow]"
            )
            if stderr.strip():
                # Show first line of stderr
                first_line = stderr.strip().split("\n")[0][:80]
                self._get_log().write(f"[red]  {escape(first_line)}[/red]")
        self._maybe_auto_scroll()

    def add_exception(self, exc_type: str, message: str, context: str) -> None:
        """Add prominent exception notification."""
        log = self._get_log()
        log.write("")
        log.write("[bold red]════════════════════════════════════════[/bold red]")
        log.write("[bold red]  ✗ EXCEPTION[/bold red]")
        if context:
            log.write(f"[red]  Context: {escape(context)}[/red]")
        log.write(f"[red]  {escape(exc_type)}: {escape(message[:200])}[/red]")
        log.write("[bold red]════════════════════════════════════════[/bold red]")
        self._maybe_auto_scroll()

    def add_completion_summary(
        self,
        success: bool,
        total_duration_ms: int,
        total_cost_usd: float,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        session_count: int,
        subtask_count: int,
        branch: str,
        error: str | None = None,
    ) -> None:
        """Add prominent completion summary block."""
        log = self._get_log()
        log.write("")

        if success:
            log.write("[bold green]════════════════════════════════════════[/bold green]")
            log.write("[bold green]  ✓ EPIC COMPLETED[/bold green]")
            log.write("[bold green]════════════════════════════════════════[/bold green]")
        else:
            log.write("[bold red]════════════════════════════════════════[/bold red]")
            log.write("[bold red]  ✗ EPIC FAILED[/bold red]")
            log.write("[bold red]════════════════════════════════════════[/bold red]")

        log.write("")

        # Format duration
        seconds = total_duration_ms // 1000
        minutes = seconds // 60
        hours = minutes // 60
        if hours > 0:
            duration_str = f"{hours}h {minutes % 60}m {seconds % 60}s"
        elif minutes > 0:
            duration_str = f"{minutes}m {seconds % 60}s"
        else:
            duration_str = f"{seconds}s"

        # Format tokens
        def fmt_tokens(count: int) -> str:
            if count >= 1_000_000:
                return f"{count / 1_000_000:.1f}M"
            elif count >= 1000:
                return f"{count / 1000:.1f}K"
            return str(count)

        if branch:
            log.write(f"[bold]Branch:[/bold] {branch}")
        log.write(f"[bold]Duration:[/bold] {duration_str}")
        log.write(f"[bold]Sessions:[/bold] {session_count}")
        log.write(f"[bold]Subtasks:[/bold] {subtask_count}")
        log.write(
            f"[bold]Tokens:[/bold] {fmt_tokens(input_tokens)} in / {fmt_tokens(output_tokens)} out / {fmt_tokens(cached_tokens)} cached"
        )
        log.write(f"[bold]Est. Cost:[/bold] ${total_cost_usd:.4f}")

        if error:
            log.write("")
            log.write(f"[red]Error: {escape(error[:200])}[/red]")

        log.write("")
        if success:
            log.write("[dim]Press 'q' to exit[/dim]")
        else:
            log.write("[dim]Press 'q' to exit, check logs for details[/dim]")

        self._maybe_auto_scroll()

    def add_structured_output(self, output_type: str, data: dict) -> None:
        """Add formatted structured output from agent response.

        Formats the raw dict data using Rich markup for TUI display.
        """
        log = self._get_log()

        # Header
        log.write(f"\n[bold cyan]━━━ {output_type.title()} Output ━━━[/bold cyan]")

        if output_type == "findings":
            if data.get("summary"):
                log.write(f"[bold]Summary:[/bold] {escape(data['summary'])}")
            if data.get("details"):
                log.write(f"\n[bold]Details:[/bold]\n{escape(data['details'])}")
            if data.get("implications"):
                log.write(f"\n[bold]Implications:[/bold]\n{escape(data['implications'])}")

        elif output_type == "design":
            if data.get("approach"):
                log.write(f"[bold]Approach:[/bold]\n{escape(data['approach'])}")
            if data.get("rationale"):
                log.write(f"\n[bold]Rationale:[/bold]\n{escape(data['rationale'])}")
            if data.get("tasks"):
                log.write(f"\n[bold]Tasks:[/bold]\n{escape(data['tasks'])}")
            if data.get("risks"):
                log.write(f"\n[bold]Risks:[/bold]\n{escape(data['risks'])}")

        elif output_type == "analysis":
            if data.get("files_to_modify"):
                log.write("[bold]Files to Modify:[/bold]")
                for f in data["files_to_modify"]:
                    log.write(f"  [cyan]•[/cyan] {escape(f)}")
            if data.get("changes"):
                log.write("\n[bold]Changes:[/bold]")
                for c in data["changes"]:
                    log.write(f"  [cyan]•[/cyan] {escape(c)}")
            if data.get("order_of_operations"):
                log.write("\n[bold]Order of Operations:[/bold]")
                for i, step in enumerate(data["order_of_operations"], 1):
                    log.write(f"  [cyan]{i}.[/cyan] {escape(step)}")
            if data.get("edge_cases"):
                log.write("\n[bold]Edge Cases:[/bold]")
                for e in data["edge_cases"]:
                    log.write(f"  [cyan]•[/cyan] {escape(e)}")
            if data.get("requirement_mapping"):
                log.write(
                    f"\n[bold]Requirement Mapping:[/bold]\n{escape(data['requirement_mapping'])}"
                )
            if data.get("scope_findings"):
                log.write(
                    f"\n[bold yellow]Scope Findings:[/bold yellow]\n{escape(data['scope_findings'])}"
                )

        else:
            # Fallback: format as key-value pairs
            for key, value in data.items():
                if isinstance(value, list):
                    log.write(f"\n[bold]{key.replace('_', ' ').title()}:[/bold]")
                    for item in value:
                        log.write(f"  [cyan]•[/cyan] {escape(str(item))}")
                else:
                    log.write(f"[bold]{key.replace('_', ' ').title()}:[/bold] {escape(str(value))}")

        log.write("[dim cyan]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/dim cyan]\n")
        self._maybe_auto_scroll()

    def clear(self) -> None:
        """Clear the work log."""
        self._get_log().clear()
        self._anchors.clear()
