"""Claude Code subprocess wrapper."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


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
        cmd = ["claude"]
        if continue_session:
            cmd.append("-c")
        cmd.extend([
            "-p", prompt,
            "--output-format", "json",
            "--dangerously-skip-permissions",
        ])

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                cwd=self.project_root,
                timeout=600,  # 10 minute timeout
            )
        except subprocess.TimeoutExpired as e:
            raise ClaudeInvocationError(f"Claude Code timed out after 600 seconds: {e}")
        except FileNotFoundError:
            raise ClaudeInvocationError("Claude Code CLI not found. Ensure 'claude' is in PATH.")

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
