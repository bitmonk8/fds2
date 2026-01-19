"""Claude Agent SDK wrapper with real-time streaming."""

from __future__ import annotations

import os
import re

# Disable Claude Code auto-updater to prevent mid-session update interference
os.environ['DISABLE_AUTOUPDATER'] = '1'

import asyncio
import time
import traceback
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .event_emitter import EventEmitter

# Retry configuration
MAX_RETRIES = 3
RETRY_BASE_DELAY_S = 2.0
RETRY_MAX_DELAY_S = 30.0

# Pattern to extract exe path from "not found" errors
EXE_PATH_PATTERN = re.compile(r'not found at[:\s]+([^\s\'"]+\.exe)', re.IGNORECASE)


def extract_exe_path_from_error(error_msg: str) -> Path | None:
    """Extract executable path from 'not found' error messages."""
    match = EXE_PATH_PATTERN.search(error_msg)
    if match:
        return Path(match.group(1))
    return None


def check_exe_exists(error_msg: str) -> tuple[bool, Path | None]:
    """Check if the exe mentioned in error message actually exists."""
    exe_path = extract_exe_path_from_error(error_msg)
    if exe_path and exe_path.exists():
        return True, exe_path
    return False, exe_path


class ErrorCategory(Enum):
    """Categories for error handling and recovery."""
    ENVIRONMENT = "environment"  # Missing executable, bad config
    TRANSIENT = "transient"      # Network, timeout, temp file lock
    LOGIC = "logic"              # Bad state, code issue
    FATAL = "fatal"              # Cannot recover


def categorize_error(error: Exception) -> tuple[ErrorCategory, bool, str]:
    """
    Analyze exception and return (category, is_retryable, recovery_hint).
    """
    msg = str(error)
    msg_lower = msg.lower()

    # Check for "exe not found" errors - but verify if file actually exists
    if "not found" in msg_lower and ("exe" in msg_lower or "executable" in msg_lower or "claude" in msg_lower):
        exe_exists, exe_path = check_exe_exists(msg)
        if exe_exists:
            # File exists but SDK can't find it - likely transient (file lock, AV scan, etc.)
            return (
                ErrorCategory.TRANSIENT,
                True,
                f"SDK reports exe missing but file exists at {exe_path}. Retrying (possible file lock/AV scan).",
            )
        return (
            ErrorCategory.ENVIRONMENT,
            False,
            "Claude SDK executable not found. Reinstall with: pip install --force-reinstall claude-agent-sdk",
        )
    if "permission denied" in msg_lower:
        return (
            ErrorCategory.ENVIRONMENT,
            False,
            "Permission denied. Check file/directory permissions.",
        )

    # Transient errors - retryable
    if any(x in msg_lower for x in ["timeout", "timed out", "connection", "network"]):
        return (
            ErrorCategory.TRANSIENT,
            True,
            "Network or timeout error. Will retry.",
        )
    if "rate limit" in msg_lower or "429" in msg_lower:
        return (
            ErrorCategory.TRANSIENT,
            True,
            "Rate limited. Will retry with backoff.",
        )
    if "temporary" in msg_lower or "try again" in msg_lower:
        return (
            ErrorCategory.TRANSIENT,
            True,
            "Temporary error. Will retry.",
        )

    # Default: assume transient and retryable for SDK errors
    if "sdk error" in msg_lower:
        return (
            ErrorCategory.TRANSIENT,
            True,
            "SDK error. Will retry.",
        )

    # Unknown errors - not retryable by default
    return (
        ErrorCategory.LOGIC,
        False,
        "Unexpected error. Manual investigation required.",
    )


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
        self, project_root: Path, emitter: Optional["EventEmitter"] = None, model: str | None = None
    ):
        self.project_root = project_root
        self._emitter = emitter
        self._session_id: str | None = None
        self.session_count: int = 0
        self._model = model

    async def invoke(
        self,
        prompt: str,
        continue_session: bool = False,
        output_schema: dict[str, Any] | None = None,
        model: str | None = None,
    ) -> ClaudeResponse:
        """
        Invoke Claude with a prompt using SDK streaming.

        Args:
            prompt: The prompt to send to Claude
            continue_session: If True, continues the most recent session
            output_schema: Optional JSON schema for structured output
            model: Optional model override (full version string). If None, uses instance default.

        Returns:
            ClaudeResponse with parsed output (includes structured_output if schema provided)

        Raises:
            ClaudeInvocationError: If Claude fails to execute after all retries
        """
        last_error: Exception | None = None
        last_category: ErrorCategory = ErrorCategory.LOGIC

        for attempt in range(MAX_RETRIES):
            try:
                result = await self._invoke_once(
                    prompt=prompt,
                    continue_session=continue_session,
                    output_schema=output_schema,
                    model=model,
                    attempt=attempt,
                )
                self.session_count += 1
                return result
            except ClaudeInvocationError as e:
                last_error = e
                category, is_retryable, hint = categorize_error(e)
                last_category = category

                if not is_retryable or attempt >= MAX_RETRIES - 1:
                    # No more retries - add context and re-raise
                    e.category = category
                    e.recovery_hint = hint
                    # Special case: exe exists but SDK still can't use it
                    exe_exists, exe_path = check_exe_exists(str(e))
                    if exe_exists:
                        if self._emitter:
                            self._emitter.log_message(
                                "ERROR",
                                f"SDK reports Claude Code not found, but exe EXISTS at: {exe_path}\n"
                                f"This may be a file permission, antivirus, or SDK bug issue.\n"
                                f"Try: pip install --force-reinstall claude-agent-sdk"
                            )
                        e.recovery_hint = (
                            f"Exe exists at {exe_path} but SDK cannot access it. "
                            f"Possible causes: file lock, antivirus, permissions, or SDK bug."
                        )
                    raise

                # Calculate backoff delay
                delay = min(
                    RETRY_BASE_DELAY_S * (2 ** attempt),
                    RETRY_MAX_DELAY_S,
                )
                if self._emitter:
                    self._emitter.log_message(
                        "WARNING",
                        f"Attempt {attempt + 1}/{MAX_RETRIES} failed ({category.value}): {e}. "
                        f"Retrying in {delay:.1f}s..."
                    )
                await asyncio.sleep(delay)

        # Should not reach here, but just in case
        err = ClaudeInvocationError(f"Failed after {MAX_RETRIES} attempts: {last_error}")
        err.category = last_category
        raise err

    async def _invoke_once(
        self,
        prompt: str,
        continue_session: bool,
        output_schema: dict[str, Any] | None,
        model: str | None,
        attempt: int,
    ) -> ClaudeResponse:
        """Single invocation attempt (no retry logic)."""
        from claude_agent_sdk import query, ClaudeAgentOptions

        if self._emitter:
            self._emitter.log_message(
                "DEBUG",
                f"Invoking Claude Agent SDK (attempt={attempt + 1}, "
                f"continue={continue_session}, structured={output_schema is not None})"
            )

        # Emit start event (no longer clearing - keep continuous log)
        if self._emitter:
            preview = prompt[:100] + "..." if len(prompt) > 100 else prompt
            self._emitter.claude_started(preview)

        start_time = time.time()

        # Configure SDK options
        effective_model = model or self._model
        options = ClaudeAgentOptions(
            cwd=str(self.project_root),
            permission_mode='bypassPermissions',
            resume=self._session_id if continue_session and self._session_id else None,
        )
        if effective_model:
            options.model = effective_model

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

                # Capture usage on completion message (usage is dict, not object)
                if hasattr(message, 'usage') and message.usage:
                    input_tokens = message.usage.get('input_tokens', 0)
                    output_tokens = message.usage.get('output_tokens', 0)
                    cached_tokens = message.usage.get('cache_read_input_tokens', 0)

                # Check for error flag
                if hasattr(message, 'is_error') and message.is_error:
                    is_error = True

                # Capture cost if available (field is total_cost_usd in ResultMessage)
                if hasattr(message, 'total_cost_usd') and message.total_cost_usd:
                    cost_usd = message.total_cost_usd

                # Capture structured output if available
                if hasattr(message, 'structured_output') and message.structured_output:
                    structured_output = message.structured_output

        except Exception as e:
            err = ClaudeInvocationError(f"Claude SDK error: {e}")
            if self._emitter:
                tb = traceback.format_exception(type(err), err, err.__traceback__)
                self._emitter.exception_logged(type(err).__name__, str(err), "Claude SDK invocation failed", "".join(tb))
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
        if self._emitter:
            self._emitter.log_message(
                "INFO",
                f"Claude invocation: ${response.cost_usd:.4f}, {response.duration_ms}ms, "
                f"session={response.session_id[:8] if response.session_id else 'new'}..."
            )

        if self._emitter:
            self._emitter.log_message("DEBUG", f"Claude response: ${response.cost_usd:.4f}, {response.duration_ms}ms")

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
            if self._emitter:
                tb = traceback.format_exception(type(err), err, err.__traceback__)
                self._emitter.exception_logged(type(err).__name__, str(err), "Claude Code returned error flag", "".join(tb))
            raise err

        return response


class ClaudeInvocationError(Exception):
    """Raised when Claude Code invocation fails."""

    def __init__(self, message: str):
        super().__init__(message)
        self.category: ErrorCategory = ErrorCategory.LOGIC
        self.recovery_hint: str = ""
