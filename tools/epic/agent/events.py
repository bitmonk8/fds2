"""Event delegation for Agent.

AgentEvents wraps EventEmitter (which acts as a receiver/handler).
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter


class AgentEvents:
    """Event delegator for Agent.

    Receives events from Agent and forwards to one or more receivers.
    Wraps the existing EventEmitter (which acts as a receiver).

    Can be constructed with no receiver for silent operation.

    The _last_text attribute tracks the most recent LLM text block seen in
    the streaming loop. PreToolUse hooks read it to populate preceding_text
    on ToolRejectedEvent (Proposal J).
    """

    def __init__(self, receiver: "EventEmitter | None" = None):
        """Initialize with optional event receiver.

        Args:
            receiver: EventEmitter instance to forward events to, or None for silent mode
        """
        self._receiver = receiver
        self._last_text: str = ""

    def set_receiver(self, receiver: "EventEmitter | None") -> None:
        """Update the event receiver.

        Used for deferred binding when the receiver (e.g., TUI emitter)
        isn't available at construction time.

        Args:
            receiver: EventEmitter instance to forward events to, or None for silent mode
        """
        self._receiver = receiver

    def set_last_text(self, text: str) -> None:
        """Update the last LLM text block for use by rejection hooks."""
        self._last_text = text

    def activity_update(self, message: str) -> None:
        """Forward activity update to receiver."""
        if self._receiver:
            self._receiver.activity_update(message)

    def log_message(self, level: str, message: str) -> None:
        """Forward log message to receiver."""
        if self._receiver:
            self._receiver.log_message(level, message)

    def stream_text(self, text: str) -> None:
        """Forward streamed text to receiver."""
        if self._receiver:
            self._receiver.stream_text(text)

    def stream_tool_use(self, tool_name: str, tool_input: dict, status: str) -> None:
        """Forward tool use event to receiver."""
        if self._receiver:
            self._receiver.stream_tool_use(tool_name, tool_input, status)

    def tool_result(self, tool_name: str, tool_input: dict, tool_response: str) -> None:
        """Forward tool result event to receiver."""
        if self._receiver:
            self._receiver.tool_result(tool_name, tool_input, tool_response)

    def tool_rejected(
        self,
        tool_name: str,
        tool_input: dict,
        reason: str,
        filter_name: str,
        preceding_text: str = "",
    ) -> None:
        """Forward tool rejected event to receiver.

        Auto-populates preceding_text from _last_text if not explicitly provided.
        """
        if self._receiver:
            text = preceding_text or self._last_text
            self._receiver.tool_rejected(tool_name, tool_input, reason, filter_name, text)

    def claude_started(self, prompt: str) -> None:
        """Forward claude started event to receiver."""
        if self._receiver:
            self._receiver.claude_started(prompt)

    def claude_completed(
        self,
        model: str,
        cost_usd: float,
        duration_ms: int,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
        metrics: dict[str, dict] | None = None,
    ) -> None:
        """Forward completion event to receiver."""
        if self._receiver:
            self._receiver.claude_completed(
                model, cost_usd, duration_ms, input_tokens, output_tokens, cached_tokens, metrics
            )

    def step_started(self, step: int, name: str, model: str) -> None:
        """Forward step started event to receiver."""
        if self._receiver:
            self._receiver.step_started(step, name, model)

    def step_completed(self, step: int, name: str, duration_ms: int) -> None:
        """Forward step completed event to receiver."""
        if self._receiver:
            self._receiver.step_completed(step, name, duration_ms)
