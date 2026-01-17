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


class OverviewPanel(Static):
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
        self.border_title = "Overview"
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

    def _clamp_text(self, text: str, max_width: int) -> str:
        """Clamp text to max_width, preserving rightmost chars (more important)."""
        if len(text) <= max_width:
            return text
        if max_width <= 3:
            return "..."[:max_width]
        return "..." + text[-(max_width - 3):]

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

        # Calculate available widths based on panel width (default ~80 chars minus border/padding)
        # Line 1: "EPIC: " (6) + branch + " " (1) + "[STATUS]" (~10) = branch gets ~63
        # Line 2: "Problem: " (9) = problem gets ~71
        panel_width = 80  # approximate, conservative
        branch_max = panel_width - 6 - 1 - len(self.status) - 2  # "[" and "]"
        problem_max = panel_width - 9

        branch_display = self._clamp_text(self.branch or '--', branch_max)
        problem_display = self._clamp_text(self.problem, problem_max)

        # input_tokens from API is total context; cached_tokens shown separately
        total_input = self.input_tokens
        content = (
            f"[b]EPIC:[/b] {branch_display} "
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


class PlanPanel(Widget):
    """Tree view of phases and subtasks with status icons."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._task_nodes: dict[str, "TreeNode"] = {}
        self._tail_mode: bool = True  # Start in tail mode
        self._current_node_key: str | None = None  # Key of current/active node
        self._active_task_id: str | None = None  # Currently active SMALL task
        # Cached plan state for full re-render
        self._plan_state: dict = {
            "phases": {},  # phase -> {"status": str, "duration_ms": int|None}
            "subtasks": {},  # task_id -> {"parent": str|None, "desc": str, "status": str}
            "active_activity": None,  # (task_id, activity_name) for currently active task
        }

    def compose(self) -> ComposeResult:
        self.border_title = "Plan"
        tree: Tree[dict] = Tree("Task Progress", id="task-tree-inner")
        tree.root.expand()
        for phase in PHASE_NAMES:
            display_name = PHASE_DISPLAY.get(phase, phase)
            label = f"[dim]{display_name}[/dim]"
            # Only EXECUTE and DECOMPOSE can have children (subtasks)
            allow_expand = phase in ("EXECUTE", "DECOMPOSE")
            node = tree.root.add(label, data={"phase": phase, "status": "pending"}, allow_expand=allow_expand)
            # Track root phase nodes for tail mode selection
            self._task_nodes[f"phase:{phase}"] = node
            # Initialize phase state
            self._plan_state["phases"][phase] = {"status": "pending", "duration_ms": None}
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

    def _get_node_depth(self, node: "TreeNode") -> int:
        """Calculate depth of a node from root."""
        depth = 0
        current = node
        while current.parent is not None:
            depth += 1
            current = current.parent
        return depth

    def _truncate_for_tree(
        self, text: str, parent_node: "TreeNode", extra_prefix_len: int = 0
    ) -> str:
        """Truncate text based on available width at this tree depth.

        Tree panel is 40 chars wide, each level uses ~4 chars for indent.
        extra_prefix_len accounts for prefixes like "[1/10] " added to the label.
        """
        # Calculate available width: 40 - 2 (border) - 4*(depth+1) for indent
        parent_depth = self._get_node_depth(parent_node)
        child_depth = parent_depth + 1
        available = 40 - 2 - (4 * child_depth) - extra_prefix_len
        # Minimum 12 chars to show something useful
        available = max(12, available)

        if len(text) > available:
            return text[:available - 3] + "..."
        return text

    def _rebuild_tree(self) -> None:
        """Rebuild entire tree from cached plan state.

        Called on any plan change to ensure tree stays in sync.
        Implements collapsed non-active tasks: only active task shows detail.
        """
        tree = self.query_one("#task-tree-inner", Tree)

        # Clear all nodes except root
        tree.root.remove_children()
        self._task_nodes.clear()

        # Rebuild phase nodes
        for phase in PHASE_NAMES:
            display_name = PHASE_DISPLAY.get(phase, phase)
            phase_state = self._plan_state["phases"].get(phase, {})
            status = phase_state.get("status", "pending")
            duration_ms = phase_state.get("duration_ms")

            duration_str = ""
            if duration_ms is not None:
                seconds = duration_ms // 1000
                minutes = seconds // 60
                secs = seconds % 60
                duration_str = f" [{minutes:02d}:{secs:02d}]"

            label = self._format_status_label(display_name, status, duration_str)
            allow_expand = phase in ("EXECUTE", "DECOMPOSE")
            node = tree.root.add(label, data={"phase": phase, "status": status}, allow_expand=allow_expand)
            self._task_nodes[f"phase:{phase}"] = node

        # Rebuild subtasks under their parent phases
        subtasks = self._plan_state.get("subtasks", {})
        active_activity = self._plan_state.get("active_activity")  # (task_id, activity_name)

        # Build subtasks in order (root-level first, then nested)
        for task_id, task_state in subtasks.items():
            parent_id = task_state.get("parent")
            description = task_state.get("desc", "")
            status = task_state.get("status", "pending")
            under_phase = task_state.get("under_phase", "EXECUTE")

            # Find parent node
            if parent_id and parent_id in self._task_nodes:
                parent_node = self._task_nodes[parent_id]
            else:
                phase_key = f"phase:{under_phase}"
                parent_node = self._task_nodes.get(phase_key)
                if parent_node is None:
                    continue

            # Truncate description for tree width
            desc_short = self._truncate_for_tree(description, parent_node)

            # Add mode prefix for LARGE subtasks (D=decomposing, E=executing)
            mode = task_state.get("mode", "")
            mode_prefix = ""
            if mode == "decomposing":
                mode_prefix = "D:"
            elif mode == "executing":
                mode_prefix = "E:"

            # Format label based on status (collapsed view)
            if status == "completed":
                label = f"[green][✓] {mode_prefix}{desc_short}[/green]"
            elif status == "failed":
                label = f"[red][✗] {mode_prefix}{desc_short}[/red]"
            elif status == "running":
                label = f"[yellow][→] {mode_prefix}{desc_short}[/yellow]"
            else:  # pending
                label = f"[dim][ ] {mode_prefix}{desc_short}[/dim]"

            # Active task can expand, others are leaf nodes
            is_active = (self._active_task_id == task_id)
            node = parent_node.add(label, data={
                "task_id": task_id,
                "status": status,
                "description": description,
            }, allow_expand=is_active)

            self._task_nodes[task_id] = node
            parent_node.expand()

            # Only show activity child for active task
            if is_active and active_activity and active_activity[0] == task_id:
                activity_name = active_activity[1]
                activity_label = f"[yellow][→] {activity_name}...[/yellow]"
                node.add(activity_label, data={"activity": activity_name}, allow_expand=False)
                node.expand()

        # Auto-scroll to current node if in tail mode
        if self._tail_mode and self._current_node_key:
            self._select_and_reveal_current()

    def update_phase_status(
        self, phase: str, status: str, duration_ms: Optional[int] = None
    ) -> None:
        """Update a phase node's status with color coding."""
        # Update cached state
        if phase not in self._plan_state["phases"]:
            self._plan_state["phases"][phase] = {}
        self._plan_state["phases"][phase]["status"] = status
        if duration_ms is not None:
            self._plan_state["phases"][phase]["duration_ms"] = duration_ms

        # Full re-render
        self._rebuild_tree()

    def add_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        status: str = "pending",
    ) -> None:
        """Add a subtask, nesting under parent if provided."""
        # If task already exists, just update its status
        if task_id in self._plan_state["subtasks"]:
            self.update_subtask_status(task_id, status)
            return

        # Store in plan state
        self._plan_state["subtasks"][task_id] = {
            "parent": parent_task_id,
            "desc": description,
            "status": status,
            "under_phase": "EXECUTE",
        }

        # Set as active task if running
        if status == "running":
            self._active_task_id = task_id

        # Full re-render
        self._rebuild_tree()

    def add_planning_subtask(
        self,
        task_id: str,
        parent_task_id: str | None,
        description: str,
        index: int,
        total: int,
    ) -> None:
        """Add a subtask node in planning state (before execution)."""
        # Store in plan state under DECOMPOSE phase
        self._plan_state["subtasks"][task_id] = {
            "parent": parent_task_id,
            "desc": f"[{index + 1}/{total}] {description}",
            "status": "planning",
            "under_phase": "DECOMPOSE",
        }

        # Full re-render
        self._rebuild_tree()

    def populate_execute_subtasks(
        self,
        subtasks: list[tuple[str, str | None, str]],  # (task_id, parent_task_id, description)
    ) -> None:
        """Populate EXECUTE phase with all planned subtasks in pending state.

        Moves tasks from DECOMPOSE to EXECUTE phase if they were added during planning.
        """
        # Add each subtask to plan state under EXECUTE
        for task_id, parent_task_id, description in subtasks:
            if task_id in self._plan_state["subtasks"]:
                # Move from DECOMPOSE to EXECUTE (task was added during planning)
                self._plan_state["subtasks"][task_id]["under_phase"] = "EXECUTE"
                self._plan_state["subtasks"][task_id]["status"] = "pending"
            else:
                self._plan_state["subtasks"][task_id] = {
                    "parent": parent_task_id,
                    "desc": description,
                    "status": "pending",
                    "under_phase": "EXECUTE",
                }

        # Full re-render
        self._rebuild_tree()

    def update_subtask_status(self, task_id: str, status: str) -> None:
        """Update a subtask's status with color coding."""
        if task_id not in self._plan_state["subtasks"]:
            return

        # Update state
        self._plan_state["subtasks"][task_id]["status"] = status

        # Track active task
        if status == "running":
            self._active_task_id = task_id
        elif self._active_task_id == task_id and status in ("completed", "failed"):
            self._active_task_id = None
            self._plan_state["active_activity"] = None

        # Full re-render
        self._rebuild_tree()

    def update_subtask_mode(self, task_id: str, mode: str) -> None:
        """Update a LARGE subtask's current mode (decomposing/executing).

        Args:
            task_id: The subtask ID
            mode: "decomposing" or "executing"
        """
        if task_id not in self._plan_state["subtasks"]:
            return
        self._plan_state["subtasks"][task_id]["mode"] = mode
        self._rebuild_tree()

    def add_parent_verify_node(
        self,
        task_id: str,
        attempt: int,
        max_attempts: int,
    ) -> None:
        """Add a parent verification node under DECOMPOSE phase."""
        tree = self.query_one("#task-tree-inner", Tree)

        # Find DECOMPOSE phase node
        decompose_node = None
        for node in tree.root.children:
            node_data = node.data or {}
            if node_data.get("phase") == "DECOMPOSE":
                decompose_node = node
                break

        if decompose_node is None:
            return

        # Create unique key for this verification attempt
        verify_key = f"parent_verify:{task_id}:{attempt}"

        # Remove previous verify node if exists (for re-attempts)
        if verify_key in self._task_nodes:
            return  # Already exists

        label_text = f"Parent Verify ({attempt}/{max_attempts})"
        label = self._format_status_label(label_text, "running")
        node = decompose_node.add(label, data={
            "verify_key": verify_key,
            "status": "running",
            "attempt": attempt,
            "max_attempts": max_attempts,
        })
        decompose_node.expand()

        self._task_nodes[verify_key] = node
        tree.scroll_to_node(node)

    def update_parent_verify_status(
        self,
        task_id: str,
        attempt: int,
        status: str,
        result: str = "",
    ) -> None:
        """Update a parent verification node's status."""
        verify_key = f"parent_verify:{task_id}:{attempt}"

        if verify_key not in self._task_nodes:
            return

        node = self._task_nodes[verify_key]
        data = node.data or {}

        # Format label based on result
        if result == "OBJECTIVES_MET":
            label_text = f"Parent Verify ({data.get('attempt', attempt)}/{data.get('max_attempts', 2)}) ✓"
        elif result == "GAPS_ADDRESSABLE":
            label_text = f"Parent Verify ({data.get('attempt', attempt)}/{data.get('max_attempts', 2)}) +gaps"
        elif result == "GAPS_UNADDRESSABLE":
            label_text = f"Parent Verify ({data.get('attempt', attempt)}/{data.get('max_attempts', 2)}) ✗"
        else:
            label_text = f"Parent Verify ({data.get('attempt', attempt)}/{data.get('max_attempts', 2)})"

        node.set_label(self._format_status_label(label_text, status))
        if node.data:
            node.data["status"] = status
            node.data["result"] = result

    def update_subtask_phase(
        self,
        task_id: str,
        phase: str,
        status: str,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Update subtask phase - tracks activity for collapsed view.

        EXECUTE phase is skipped since its sub-phases are shown directly.
        """
        if task_id not in self._plan_state["subtasks"]:
            return

        # Skip EXECUTE phase node - its sub-phases are flattened directly under subtask
        if phase == "EXECUTE":
            return

        display_name = PHASE_DISPLAY.get(phase, phase)

        # Track active activity for collapsed view
        if status == "running":
            self._plan_state["active_activity"] = (task_id, display_name)
        elif status in ("completed", "failed"):
            if self._plan_state["active_activity"] == (task_id, display_name):
                self._plan_state["active_activity"] = None

        # Full re-render
        self._rebuild_tree()

    def update_execute_sub_phase(
        self,
        task_id: str,
        sub_phase: str,
        status: str,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Update execute sub-phase (Analyze, Implement, Verify, Commit).

        Updates activity tracking for collapsed view.
        """
        if task_id not in self._plan_state["subtasks"]:
            return

        # Rename "Verify" to "Review" for display
        display_name = "Review" if sub_phase == "Verify" else sub_phase

        # Track active activity for collapsed view
        if status == "running":
            self._plan_state["active_activity"] = (task_id, f"{display_name}ing")
        elif status in ("completed", "failed"):
            current = self._plan_state.get("active_activity")
            if current and current[0] == task_id:
                self._plan_state["active_activity"] = None

        # Full re-render
        self._rebuild_tree()

    def update_verify_step(
        self,
        task_id: str,
        step_name: str,
        status: str,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Update verification step (Build, Lint, Test).

        Updates activity tracking for collapsed view.
        """
        if task_id not in self._plan_state["subtasks"]:
            return

        # Track active activity for collapsed view
        if status == "running":
            self._plan_state["active_activity"] = (task_id, step_name)
        elif status in ("completed", "failed"):
            current = self._plan_state.get("active_activity")
            if current and current[0] == task_id:
                self._plan_state["active_activity"] = None

        # Full re-render
        self._rebuild_tree()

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
        tree.select_node(node)
        tree.scroll_to_node(node)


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
        self._phase_start_time: Optional[datetime] = None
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
        """Scroll to bottom if auto-scroll is enabled."""
        if self._auto_scroll:
            log = self._get_log()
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

    def add_phase_start(self, phase: str) -> None:
        """Add phase transition marker with prominent visual styling."""
        self._phase_start_time = datetime.now()
        display_name = PHASE_DISPLAY.get(phase, phase)
        # Phase-specific colors for visual differentiation
        phase_colors = {
            "REQUIREMENTS_CAPTURE": "cyan",
            "SETUP": "blue",
            "REQUIREMENTS": "green",
            "RESEARCH": "yellow",
            "MAGNITUDE": "magenta",
            "DECOMPOSE": "cyan",
            "EXECUTE": "red",
        }
        color = phase_colors.get(phase, "white")
        separator = "═" * 40
        log = self._get_log()
        log.write("")  # Blank line before
        log.write(f"[bold {color}]{separator}[/bold {color}]")
        log.write(f"[bold {color}]  ▶ {display_name}[/bold {color}]")
        log.write(f"[bold {color}]{separator}[/bold {color}]")
        self._maybe_auto_scroll()

    def add_phase_end(self, phase: str, duration_ms: int) -> None:
        """Add phase completion marker with duration."""
        display_name = PHASE_DISPLAY.get(phase, phase)
        seconds = duration_ms // 1000
        minutes = seconds // 60
        secs = seconds % 60
        self._get_log().write(f"[dim]── {display_name} completed [{minutes:02d}:{secs:02d}] ──[/dim]")
        self._maybe_auto_scroll()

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

    def add_metrics(self, cost_usd: float, duration_ms: int, input_tokens: int, output_tokens: int) -> None:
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
            self._get_log().write(f"[yellow]$ {escape(cmd_str)} [red]exit {returncode}[/red][/yellow]")
            if stderr.strip():
                # Show first line of stderr
                first_line = stderr.strip().split('\n')[0][:80]
                self._get_log().write(f"[red]  {escape(first_line)}[/red]")
        self._maybe_auto_scroll()

    def add_exception(self, exc_type: str, message: str, context: str) -> None:
        """Add prominent exception notification."""
        log = self._get_log()
        log.write("")
        log.write("[bold red]════════════════════════════════════════[/bold red]")
        log.write(f"[bold red]  ✗ EXCEPTION[/bold red]")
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
        log.write(f"[bold]Tokens:[/bold] {fmt_tokens(input_tokens)} in / {fmt_tokens(output_tokens)} out / {fmt_tokens(cached_tokens)} cached")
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

    def clear(self) -> None:
        """Clear the work log."""
        self._get_log().clear()
        self._anchors.clear()


