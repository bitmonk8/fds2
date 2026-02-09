"""Custom Textual messages for epic TUI."""

from __future__ import annotations

from textual.message import Message


class ClaudeInvocationStarted(Message):
    """Emitted when a Claude invocation begins."""

    def __init__(self, prompt_preview: str) -> None:
        self.prompt_preview = prompt_preview
        super().__init__()


class ClaudeInvocationCompleted(Message):
    """Emitted when a Claude invocation completes."""

    def __init__(
        self,
        model: str,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        metrics: dict[str, dict] | None = None,
    ) -> None:
        self.model = model
        self.cost_usd = cost_usd
        self.duration_ms = duration_ms
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cached_tokens = cached_tokens
        self.metrics = (
            metrics  # Full metrics snapshot: {"haiku": {...}, "sonnet": {...}, "opus": {...}}
        )
        super().__init__()


class ActivityUpdate(Message):
    """Emitted for general activity updates."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__()


class LogMessage(Message):
    """Emitted for log entries."""

    def __init__(self, level: str, message: str, timestamp: str) -> None:
        self.level = level
        self.message = message
        self.timestamp = timestamp
        super().__init__()


class StateUpdated(Message):
    """Emitted when orchestrator state changes."""

    def __init__(
        self,
        branch: str | None = None,
        problem: str | None = None,
        status: str | None = None,
    ) -> None:
        self.branch = branch
        self.problem = problem
        self.status = status
        super().__init__()


class OrchestratorComplete(Message):
    """Emitted when the orchestrator finishes."""

    def __init__(
        self,
        success: bool,
        error: str | None = None,
        total_duration_ms: int = 0,
        total_cost_usd: float = 0.0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_tokens: int = 0,
        session_count: int = 0,
        subtask_count: int = 0,
        branch: str = "",
    ) -> None:
        self.success = success
        self.error = error
        self.total_duration_ms = total_duration_ms
        self.total_cost_usd = total_cost_usd
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cached_tokens = cached_tokens
        self.session_count = session_count
        self.subtask_count = subtask_count
        self.branch = branch
        super().__init__()


class ClaudeStreamText(Message):
    """Streamed text chunk from Claude."""

    def __init__(self, text: str) -> None:
        self.text = text
        super().__init__()


class ClaudeStreamToolUse(Message):
    """Tool invocation from Claude."""

    def __init__(self, tool_name: str, tool_input: dict, status: str = "running") -> None:
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.status = status  # "running", "completed", "failed"
        super().__init__()


class ToolRejected(Message):
    """Emitted when a tool call is rejected by a permission filter."""

    def __init__(self, tool_name: str, tool_input: dict, reason: str, filter_name: str) -> None:
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.reason = reason
        self.filter_name = filter_name
        super().__init__()


class ClaudeStreamClear(Message):
    """Clear the stream panel."""

    def __init__(self) -> None:
        super().__init__()


class ExecuteSubPhaseStarted(Message):
    """Emitted when an execute sub-phase begins (analyze, implement, verify, commit)."""

    def __init__(self, task_id: str, sub_phase: str) -> None:
        self.task_id = task_id
        self.sub_phase = sub_phase  # "analyze", "implement", "verify", "fix", "commit"
        super().__init__()


class ExecuteSubPhaseCompleted(Message):
    """Emitted when an execute sub-phase completes."""

    def __init__(
        self, task_id: str, sub_phase: str, duration_ms: int, success: bool = True
    ) -> None:
        self.task_id = task_id
        self.sub_phase = sub_phase
        self.duration_ms = duration_ms
        self.success = success
        super().__init__()


class VerifyStepStarted(Message):
    """Emitted when a verification step (build/lint/test) starts."""

    def __init__(self, task_id: str, step_name: str) -> None:
        self.task_id = task_id
        self.step_name = step_name  # "Build", "Lint", "Test"
        super().__init__()


class VerifyStepCompleted(Message):
    """Emitted when a verification step completes."""

    def __init__(self, task_id: str, step_name: str, success: bool, duration_ms: int) -> None:
        self.task_id = task_id
        self.step_name = step_name
        self.success = success
        self.duration_ms = duration_ms
        super().__init__()


class ReplanStarted(Message):
    """Emitted when replanning begins."""

    def __init__(
        self,
        task_id: str,
        reason: str,
        attempt: int = 1,
        max_attempts: int = 1,
    ) -> None:
        self.task_id = task_id
        self.reason = reason
        self.attempt = attempt
        self.max_attempts = max_attempts
        super().__init__()


class ReplanCompleted(Message):
    """Emitted when replanning completes."""

    def __init__(
        self,
        task_id: str,
        success: bool,
        tasks_added: int = 0,
    ) -> None:
        self.task_id = task_id
        self.success = success
        self.tasks_added = tasks_added
        super().__init__()


class TaskStarted(Message):
    """Emitted when a task begins execution."""

    def __init__(
        self,
        task_id: str,
        parent_task_id: str | None,
        task_type: str,
        name: str,
        description: str,
        index: int,
        total: int,
    ) -> None:
        self.task_id = task_id
        self.parent_task_id = parent_task_id
        self.task_type = task_type  # RESEARCH, DESIGN, IMPLEMENTATION, PLAN, VERIFY
        self.name = name  # Short kebab-case identifier
        self.description = description
        self.index = index
        self.total = total
        super().__init__()


class TaskCompleted(Message):
    """Emitted when a task completes."""

    def __init__(
        self,
        task_id: str,
        status: str,  # COMPLETED, FAILED
        duration_ms: int = 0,
    ) -> None:
        self.task_id = task_id
        self.status = status
        self.duration_ms = duration_ms
        super().__init__()


class TaskTreeUpdated(Message):
    """Emitted when task tree structure changes (children added/removed)."""

    def __init__(
        self,
        parent_task_id: str,
        children_added: list[tuple[str, str, str, str]],  # (task_id, task_type, name, description)
        children_removed: list[str] | None = None,
    ) -> None:
        self.parent_task_id = parent_task_id
        self.children_added = children_added
        self.children_removed = children_removed or []
        super().__init__()


class StateHydrate(Message):
    """Emitted on resume to hydrate TUI with existing state."""

    def __init__(
        self,
        tasks: dict[
            str, dict
        ],  # task_id -> {"parent": str|None, "desc": str, "type": str, "status": str, "children": list[str]}
        metrics: dict[str, dict]
        | None = None,  # per-model metrics: {"haiku": {...}, "sonnet": {...}, "opus": {...}}
    ) -> None:
        self.tasks = tasks
        self.metrics = metrics
        super().__init__()


class SubprocessCompleted(Message):
    """Emitted when a subprocess completes."""

    def __init__(
        self,
        cmd: list[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        self.cmd = cmd
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        super().__init__()


class ExceptionLogged(Message):
    """Emitted when an exception is logged."""

    def __init__(
        self,
        exc_type: str,
        message: str,
        context: str,
        traceback: str,
    ) -> None:
        self.exc_type = exc_type
        self.message = message
        self.context = context
        self.traceback = traceback
        super().__init__()


class StructuredOutput(Message):
    """Emitted when an agent produces structured output."""

    def __init__(self, output_type: str, data: dict) -> None:
        self.output_type = output_type  # "findings", "design", "analysis"
        self.data = data  # Raw structured output from agent
        super().__init__()


class TaskPhaseUpdated(Message):
    """Emitted when task execution phases change."""

    def __init__(
        self,
        task_id: str,
        phases: list[dict],  # [{"name": str, "status": str}, ...]
        current_phase_index: int,
    ) -> None:
        self.task_id = task_id
        self.phases = phases
        self.current_phase_index = current_phase_index
        super().__init__()
