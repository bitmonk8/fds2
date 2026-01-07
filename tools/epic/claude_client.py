"""Claude Agent SDK wrapper with real-time streaming."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, TYPE_CHECKING

from .logging_setup import log_claude_invocation, log_exception

if TYPE_CHECKING:
    from .event_emitter import EventEmitter

logger = logging.getLogger("epic")


@dataclass
class ClaudeResponse:
    """Parsed response from Claude Agent SDK."""
    result: str
    is_error: bool
    cost_usd: float
    duration_ms: int
    session_id: str
    raw: dict
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    structured_output: dict[str, Any] | None = None

    @classmethod
    def from_json(cls, data: dict) -> ClaudeResponse:
        usage = data.get("usage", {})
        return cls(
            result=data.get("result", ""),
            is_error=data.get("is_error", False),
            cost_usd=data.get("cost_usd", 0.0),
            duration_ms=data.get("duration_ms", 0),
            session_id=data.get("session_id", ""),
            raw=data,
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            cached_tokens=usage.get("cache_read_input_tokens", 0),
        )


class ClaudeClient:
    """Wrapper for invoking Claude Agent SDK with real-time streaming."""

    def __init__(
        self, project_root: Path, emitter: Optional["EventEmitter"] = None
    ):
        self.project_root = project_root
        self._emitter = emitter
        self._session_id: str | None = None

    async def invoke(
        self,
        prompt: str,
        continue_session: bool = False,
        output_schema: dict[str, Any] | None = None,
    ) -> ClaudeResponse:
        """
        Invoke Claude with a prompt using SDK streaming.

        Args:
            prompt: The prompt to send to Claude
            continue_session: If True, continues the most recent session
            output_schema: Optional JSON schema for structured output

        Returns:
            ClaudeResponse with parsed output (includes structured_output if schema provided)

        Raises:
            ClaudeInvocationError: If Claude fails to execute
        """
        from claude_agent_sdk import query, ClaudeAgentOptions

        logger.debug(f"Invoking Claude Agent SDK (continue={continue_session}, structured={output_schema is not None})")

        # Clear stream panel and emit start event
        if self._emitter:
            self._emitter.stream_clear()
            preview = prompt[:100] + "..." if len(prompt) > 100 else prompt
            self._emitter.claude_started(preview)

        start_time = time.time()

        # Configure SDK options
        options = ClaudeAgentOptions(
            cwd=str(self.project_root),
            permission_mode='bypassPermissions',
            resume=self._session_id if continue_session and self._session_id else None,
        )

        # Add structured output format if schema provided
        if output_schema is not None:
            options.output_format = {
                "type": "json_schema",
                "schema": output_schema,
            }

        full_result = ""
        structured_output: dict[str, Any] | None = None
        input_tokens = 0
        output_tokens = 0
        cached_tokens = 0
        is_error = False
        cost_usd = 0.0

        try:
            # Stream responses in real-time
            async for message in query(prompt=prompt, options=options):
                # Capture session ID
                if hasattr(message, 'session_id') and message.session_id:
                    self._session_id = message.session_id

                # Stream text blocks in real-time
                if hasattr(message, 'content'):
                    for block in message.content:
                        if hasattr(block, 'text'):
                            full_result += block.text
                            if self._emitter:
                                self._emitter.stream_text(block.text)
                        elif hasattr(block, 'name'):
                            # Tool use block
                            tool_name = block.name
                            tool_input = getattr(block, 'input', {})
                            if self._emitter:
                                self._emitter.stream_tool_use(tool_name, tool_input, "running")

                # Capture usage on completion message
                if hasattr(message, 'usage') and message.usage:
                    input_tokens = getattr(message.usage, 'input_tokens', 0)
                    output_tokens = getattr(message.usage, 'output_tokens', 0)
                    cached_tokens = getattr(message.usage, 'cache_read_input_tokens', 0)

                # Check for error flag
                if hasattr(message, 'is_error') and message.is_error:
                    is_error = True

                # Capture cost if available
                if hasattr(message, 'cost_usd') and message.cost_usd:
                    cost_usd = message.cost_usd

                # Capture structured output if available
                if hasattr(message, 'structured_output') and message.structured_output:
                    structured_output = message.structured_output

        except Exception as e:
            err = ClaudeInvocationError(f"Claude SDK error: {e}")
            log_exception(err, "Claude SDK invocation failed")
            raise err

        duration_ms = int((time.time() - start_time) * 1000)

        # Build response object
        response = ClaudeResponse(
            result=full_result,
            is_error=is_error,
            cost_usd=cost_usd,
            duration_ms=duration_ms,
            session_id=self._session_id or "",
            raw={},
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            structured_output=structured_output,
        )

        # Log the full invocation details
        log_claude_invocation(
            prompt=prompt,
            response_result=response.result,
            cost_usd=response.cost_usd,
            duration_ms=response.duration_ms,
            session_id=response.session_id,
            continue_session=continue_session,
        )

        logger.debug(f"Claude response: ${response.cost_usd:.4f}, {response.duration_ms}ms")

        # Emit completion event for TUI
        if self._emitter:
            self._emitter.claude_completed(
                response.cost_usd,
                response.duration_ms,
                response.input_tokens,
                response.output_tokens,
                response.cached_tokens,
            )

        if response.is_error:
            err = ClaudeInvocationError(f"Claude Code returned error: {response.result}")
            log_exception(err, "Claude Code returned error flag")
            raise err

        return response


class ClaudeInvocationError(Exception):
    """Raised when Claude Code invocation fails."""
    pass
