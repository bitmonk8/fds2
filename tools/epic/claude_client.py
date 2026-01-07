"""Claude Code subprocess wrapper."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Optional, TYPE_CHECKING

from .logging_setup import log_claude_invocation, log_exception

if TYPE_CHECKING:
    from .event_emitter import EventEmitter

logger = logging.getLogger("epic")


def find_claude_command() -> str | None:
    """Find the claude CLI command, trying multiple variants on Windows."""
    candidates = ["claude"]
    if sys.platform == "win32":
        candidates.extend(["claude.exe", "claude.cmd", "claude.bat"])

    for candidate in candidates:
        path = shutil.which(candidate)
        if path:
            return path
    return None


@dataclass
class ClaudeResponse:
    """Parsed response from Claude Code CLI."""
    result: str
    is_error: bool
    cost_usd: float
    duration_ms: int
    session_id: str
    raw: dict
    input_tokens: int
    output_tokens: int
    cached_tokens: int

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


@dataclass
class StreamText:
    """Streamed text chunk."""
    text: str


@dataclass
class StreamToolUse:
    """Tool use event."""
    tool_name: str
    tool_input: dict
    status: str = "running"


@dataclass
class StreamUsage:
    """Token usage from streaming."""
    input_tokens: int
    output_tokens: int
    cached_tokens: int


@dataclass
class StreamComplete:
    """Streaming complete with full response."""
    response: ClaudeResponse


class ClaudeClient:
    """Wrapper for invoking Claude Code CLI."""

    def __init__(
        self, project_root: Path, emitter: Optional["EventEmitter"] = None, use_sdk: bool = True
    ):
        self.project_root = project_root
        self._claude_cmd: str | None = None
        self._emitter = emitter
        self._session_id: str | None = None
        self._use_sdk = use_sdk and self._sdk_available()

    def _sdk_available(self) -> bool:
        """Check if claude-agent-sdk is installed."""
        try:
            import claude_agent_sdk
            return True
        except ImportError:
            return False

    def _get_claude_command(self) -> str:
        """Get the claude command, caching the result."""
        if self._claude_cmd is None:
            self._claude_cmd = find_claude_command()
            if self._claude_cmd is None:
                raise ClaudeInvocationError(
                    "Claude Code CLI not found.\n"
                    "Install: npm install -g @anthropic-ai/claude-code\n"
                    "Then ensure 'claude' is in your PATH."
                )
        return self._claude_cmd

    def invoke(
        self,
        prompt: str,
        continue_session: bool = False,
    ) -> ClaudeResponse:
        """
        Invoke Claude Code with a prompt.

        Args:
            prompt: The prompt to send to Claude Code
            continue_session: If True, continues the most recent session (-c flag)

        Returns:
            ClaudeResponse with parsed output

        Raises:
            ClaudeInvocationError: If Claude Code fails to execute or returns invalid JSON
        """
        claude_cmd = self._get_claude_command()
        cmd = [claude_cmd]
        if continue_session:
            cmd.append("-c")
        cmd.extend([
            "-p", "-",  # Read prompt from stdin
            "--output-format", "json",
            "--dangerously-skip-permissions",
        ])

        logger.debug(f"Invoking Claude Code (continue={continue_session})")

        # Emit event for TUI
        if self._emitter:
            preview = prompt[:100] + "..." if len(prompt) > 100 else prompt
            self._emitter.claude_started(preview)

        # Clear CLAUDECODE env var to avoid nested session detection
        env = os.environ.copy()
        env.pop("CLAUDECODE", None)
        env.pop("CLAUDE_CODE_ENTRYPOINT", None)

        try:
            result = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                cwd=self.project_root,
                timeout=1800,  # 30 minute timeout
                env=env,
            )
        except subprocess.TimeoutExpired as e:
            err = ClaudeInvocationError(f"Claude Code timed out after 1800 seconds: {e}")
            log_exception(err, "Claude Code invocation timeout")
            raise err
        except FileNotFoundError:
            err = ClaudeInvocationError(f"Claude Code CLI '{claude_cmd}' not executable.")
            log_exception(err, "Claude Code CLI not found")
            raise err

        if result.returncode != 0 and not result.stdout:
            err = ClaudeInvocationError(
                f"Claude Code failed with exit code {result.returncode}: {result.stderr}"
            )
            log_exception(err, f"Claude Code exit code {result.returncode}")
            raise err

        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as e:
            err = ClaudeInvocationError(f"Invalid JSON from Claude Code: {e}\nOutput: {result.stdout[:500]}")
            log_exception(err, "JSON parse error from Claude Code")
            raise err

        response = ClaudeResponse.from_json(data)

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

        # Emit result text to stream panel for visibility
        if self._emitter and response.result:
            self._emitter.stream_clear()
            self._emitter.stream_text(response.result)

        if response.is_error:
            err = ClaudeInvocationError(f"Claude Code returned error: {response.result}")
            log_exception(err, "Claude Code returned error flag")
            raise err

        return response


    async def stream(
        self,
        prompt: str,
        continue_session: bool = False,
    ) -> AsyncIterator:
        """Stream Claude response with text and tool events.

        Falls back to blocking invoke if SDK unavailable.
        """
        if self._use_sdk:
            async for event in self._stream_sdk(prompt, continue_session):
                yield event
        else:
            # Fallback: blocking call, yield single complete response
            response = self.invoke(prompt, continue_session)
            yield StreamComplete(response)

    async def _stream_sdk(
        self,
        prompt: str,
        continue_session: bool,
    ) -> AsyncIterator:
        """Stream using claude-agent-sdk."""
        from claude_agent_sdk import query, ClaudeAgentOptions

        options = ClaudeAgentOptions(
            allowed_tools=["Read", "Edit", "Write", "Glob", "Grep", "Bash"],
            cwd=str(self.project_root),
        )

        if continue_session and self._session_id:
            options.resume = self._session_id

        async for message in query(prompt=prompt, options=options):
            # Extract session ID if available
            if hasattr(message, 'session_id'):
                self._session_id = message.session_id

            # Yield text blocks
            if hasattr(message, 'content'):
                for block in message.content:
                    if hasattr(block, 'text'):
                        yield StreamText(block.text)
                    elif hasattr(block, 'name'):  # Tool use
                        yield StreamToolUse(
                            block.name,
                            getattr(block, 'input', {}),
                        )

            # Yield usage stats on completion
            if hasattr(message, 'usage'):
                yield StreamUsage(
                    message.usage.input_tokens,
                    message.usage.output_tokens,
                    getattr(message.usage, 'cache_read_input_tokens', 0),
                )


class ClaudeInvocationError(Exception):
    """Raised when Claude Code invocation fails."""
    pass
