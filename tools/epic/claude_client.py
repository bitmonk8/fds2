"""Claude Code subprocess wrapper."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, TYPE_CHECKING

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


class ClaudeClient:
    """Wrapper for invoking Claude Code CLI."""

    def __init__(
        self, project_root: Path, emitter: Optional["EventEmitter"] = None
    ):
        self.project_root = project_root
        self._claude_cmd: str | None = None
        self._emitter = emitter
        self._session_id: str | None = None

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

    async def invoke(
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
            logger.debug("Creating subprocess...")
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.project_root,
                env=env,
            )
            logger.debug(f"Subprocess created, PID={process.pid}, waiting for response...")

            stdout, stderr = await asyncio.wait_for(
                process.communicate(input=prompt.encode()),
                timeout=1800,  # 30 minute timeout
            )
            logger.debug(f"Subprocess completed, stdout={len(stdout)} bytes")

            stdout_text = stdout.decode()
            stderr_text = stderr.decode()
            returncode = process.returncode

        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            err = ClaudeInvocationError("Claude Code timed out after 1800 seconds")
            log_exception(err, "Claude Code invocation timeout")
            raise err
        except FileNotFoundError:
            err = ClaudeInvocationError(f"Claude Code CLI '{claude_cmd}' not executable.")
            log_exception(err, "Claude Code CLI not found")
            raise err

        if returncode != 0 and not stdout_text:
            err = ClaudeInvocationError(
                f"Claude Code failed with exit code {returncode}: {stderr_text}"
            )
            log_exception(err, f"Claude Code exit code {returncode}")
            raise err

        try:
            data = json.loads(stdout_text)
        except json.JSONDecodeError as e:
            err = ClaudeInvocationError(f"Invalid JSON from Claude Code: {e}\nOutput: {stdout_text[:500]}")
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


class ClaudeInvocationError(Exception):
    """Raised when Claude Code invocation fails."""
    pass
