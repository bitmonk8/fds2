"""Claude Code subprocess wrapper."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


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

    @classmethod
    def from_json(cls, data: dict) -> ClaudeResponse:
        return cls(
            result=data.get("result", ""),
            is_error=data.get("is_error", False),
            cost_usd=data.get("cost_usd", 0.0),
            duration_ms=data.get("duration_ms", 0),
            session_id=data.get("session_id", ""),
            raw=data,
        )


class ClaudeClient:
    """Wrapper for invoking Claude Code CLI."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self._claude_cmd: str | None = None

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
            raise ClaudeInvocationError(f"Claude Code timed out after 1800 seconds: {e}")
        except FileNotFoundError:
            raise ClaudeInvocationError(f"Claude Code CLI '{claude_cmd}' not executable.")

        if result.returncode != 0 and not result.stdout:
            raise ClaudeInvocationError(
                f"Claude Code failed with exit code {result.returncode}: {result.stderr}"
            )

        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as e:
            raise ClaudeInvocationError(f"Invalid JSON from Claude Code: {e}\nOutput: {result.stdout[:500]}")

        response = ClaudeResponse.from_json(data)

        if response.is_error:
            raise ClaudeInvocationError(f"Claude Code returned error: {response.result}")

        return response


class ClaudeInvocationError(Exception):
    """Raised when Claude Code invocation fails."""
    pass
