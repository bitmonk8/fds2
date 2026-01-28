"""Agent wrapping ClaudeSDKClient for multi-turn conversations."""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
)

from .config import AgentConfig


class AgentFatalError(Exception):
    """Raised when agent encounters a non-retryable fatal error."""

    pass


@dataclass
class QueryMetrics:
    """Metrics from a single query execution."""

    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
            "cost_usd": self.cost_usd,
        }


class Agent:
    """Agent wrapping ClaudeSDKClient for multi-turn conversations.

    Each Agent instance represents one conversation session.
    Use async context manager for automatic resource cleanup.

    Example:
        async with agent_factory.create_agent() as agent:
            response1 = await agent.query("First question")
            response2 = await agent.query("Follow-up question")
    """

    def __init__(self, config: AgentConfig):
        """Initialize agent (use AgentFactory.create_agent() instead)."""
        self._config = config
        self._client: ClaudeSDKClient | None = None
        self._connected = False

    async def __aenter__(self) -> "Agent":
        """Enter async context - connect to Claude."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Exit async context - disconnect from Claude."""
        try:
            await self.disconnect()
        except BaseException as e:
            # Use BaseException to catch CancelledError (inherits from BaseException, not Exception)
            self._config.events.log_message(
                "WARNING", f"Exception during agent disconnect: {type(e).__name__}: {e}"
            )

    async def connect(self) -> None:
        """Connect to Claude Code.

        Creates the ClaudeSDKClient and establishes connection.
        """
        if self._connected:
            return

        self._config.events.log_message("DEBUG", "Creating Claude SDK client...")

        # Build SDK options from config
        kwargs: dict[str, Any] = {
            "cwd": str(self._config.project_root),
            "permission_mode": self._config.permission_mode,
            # Use preset to let CLI use its default system prompt (with tool awareness)
            # If system_prompt is None, use preset; SDK would otherwise pass --system-prompt ""
            # which clears the default system prompt and tool capabilities
            "system_prompt": self._config.system_prompt
            if self._config.system_prompt is not None
            else {"type": "preset", "preset": "claude_code"},
        }

        # Only add optional parameters if explicitly set
        if self._config.model is not None:
            kwargs["model"] = self._config.model
        if self._config.allowed_tools is not None:
            # To disable tools, use `tools=[]` which passes `--tools ""` to CLI.
            # `allowed_tools` only filters from the base tool set, it doesn't disable them.
            # `--allowedTools ""` doesn't work because the base tools remain available.
            if len(self._config.allowed_tools) == 0:
                kwargs["tools"] = []  # Passes --tools "" to disable all tools
            else:
                kwargs["allowed_tools"] = self._config.allowed_tools
        if self._config.max_turns is not None:
            kwargs["max_turns"] = self._config.max_turns
        if self._config.mcp_servers is not None:
            kwargs["mcp_servers"] = self._config.mcp_servers

        options = ClaudeAgentOptions(**kwargs)

        # Add output_format if configured (for structured output)
        if self._config.output_format:
            options.output_format = self._config.output_format

        self._client = ClaudeSDKClient(options=options)

        self._config.events.log_message("DEBUG", "Connecting to Claude Code...")
        await self._client.connect()
        self._connected = True

    async def query(self, prompt: str) -> dict[str, Any]:
        """Send a query and receive structured JSON response.

        The agent must be created with output_format set.

        Args:
            prompt: The message to send to Claude

        Returns:
            Parsed JSON object matching the configured schema

        Raises:
            RuntimeError: If not connected, no output_format configured, or structured output not provided
            AgentFatalError: On fatal errors
        """
        if not self._connected:
            raise RuntimeError("Agent not connected. Use async with or call connect()")

        if not self._config.output_format:
            raise RuntimeError(
                "No output_format configured. Create agent with output_format parameter."
            )

        result_text, structured_output, _ = await self._execute_with_metrics(
            prompt,
            operation_name="query",
            extract_structured=True,
        )

        if not structured_output:
            # Provide diagnostic context for debugging
            preview = result_text[:500] if result_text else "(empty)"
            raise RuntimeError(
                f"Structured output not provided by SDK (fallback parsing also failed). "
                f"Response preview: {preview}"
            )

        return structured_output

    async def _execute_with_metrics(
        self,
        prompt: str,
        operation_name: str,
        extract_structured: bool,
    ) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
        """Execute query with metrics recording and event emission.

        Args:
            prompt: The message to send to Claude
            operation_name: Name for logging (e.g., "query")
            extract_structured: Whether to extract structured output from response

        Returns:
            Tuple of (result_text, structured_output, metrics)

        Raises:
            AgentFatalError: On non-retryable failures
        """
        self._config.events.claude_started(prompt)
        start_time = time.time()

        try:
            result_text, structured_output, metrics = await self._retry_with_backoff(
                lambda: self._stream_response(prompt, extract_structured),
                operation_name,
            )
        except Exception as e:
            # Fatal error - record partial metrics and raise
            self._handle_fatal_error(e, start_time)

        duration_ms = int((time.time() - start_time) * 1000)

        # Record metrics - model must be known for accurate tracking
        if self._config.model is None:
            raise RuntimeError("Cannot record metrics: model not specified in agent config")
        self._config.metrics.record_invocation(
            model=self._config.model,
            input_tokens=metrics.input_tokens,
            output_tokens=metrics.output_tokens,
            cached_tokens=metrics.cached_tokens,
            cost_usd=metrics.cost_usd,
        )

        # Log per-session metrics for audit trail
        self._config.events.log_message(
            "INFO",
            f"Session metrics: model={self._config.model}, "
            f"input={metrics.input_tokens}, output={metrics.output_tokens}, "
            f"cached={metrics.cached_tokens}, cost=${metrics.cost_usd:.4f}",
        )

        # Notify metrics updated (allows state persistence)
        if self._config.on_metrics_updated:
            self._config.on_metrics_updated()

        # Emit completion event
        self._config.events.claude_completed(
            model=self._config.model,
            cost_usd=metrics.cost_usd,
            duration_ms=duration_ms,
            input_tokens=metrics.input_tokens,
            output_tokens=metrics.output_tokens,
            cached_tokens=metrics.cached_tokens,
            metrics=self._config.metrics.to_dict(),
        )

        return result_text, structured_output, metrics

    def _handle_fatal_error(self, error: Exception, start_time: float) -> None:
        """Handle fatal error by recording metrics and raising AgentFatalError.

        Args:
            error: The original exception
            start_time: Query start time for duration calculation

        Raises:
            AgentFatalError: Always raised with error details
        """
        duration_ms = int((time.time() - start_time) * 1000)
        self._config.events.log_message("ERROR", f"Fatal agent error: {error}")

        # Model must be known for metrics tracking
        if self._config.model is None:
            raise RuntimeError("Cannot record metrics: model not specified in agent config")

        # Record zero-cost invocation to track the failed attempt
        self._config.metrics.record_invocation(
            model=self._config.model,
            input_tokens=0,
            output_tokens=0,
            cached_tokens=0,
            cost_usd=0.0,
        )

        # Persist state before raising
        if self._config.on_metrics_updated:
            self._config.on_metrics_updated()

        self._config.events.claude_completed(
            model=self._config.model,
            cost_usd=0.0,
            duration_ms=duration_ms,
            input_tokens=0,
            output_tokens=0,
            cached_tokens=0,
            metrics=self._config.metrics.to_dict(),
        )

        raise AgentFatalError(f"Agent fatal error: {error}") from error

    async def _stream_response(
        self,
        prompt: str,
        extract_structured: bool,
    ) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
        """Stream response from Claude and collect results.

        Args:
            prompt: The message to send
            extract_structured: Whether to extract structured output

        Returns:
            Tuple of (result_text, structured_output, metrics)
        """
        full_result = ""
        structured_output = None
        metrics = QueryMetrics()

        # Client must be connected (checked by caller)
        if self._client is None:
            raise RuntimeError("Agent not connected - _client is None")

        # Send query (returns None - must use receive_response())
        await self._client.query(prompt)

        # Stream response
        async for message in self._client.receive_response():
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        full_result += block.text
                        self._config.events.stream_text(block.text)
                    elif isinstance(block, ToolUseBlock):
                        self._config.events.stream_tool_use(block.name, block.input, "running")

            elif isinstance(message, ResultMessage):
                # Extract metrics from result (accumulate - SDK may yield multiple ResultMessages per session)
                if message.usage:
                    # input_tokens = uncached new tokens
                    # cache_creation_input_tokens = new tokens also written to cache
                    # Both are "new" input (not read from cache), so sum them
                    metrics.input_tokens += message.usage.get("input_tokens", 0)
                    metrics.input_tokens += message.usage.get("cache_creation_input_tokens", 0)
                    metrics.output_tokens += message.usage.get("output_tokens", 0)
                    metrics.cached_tokens += message.usage.get("cache_read_input_tokens", 0)

                if message.total_cost_usd:
                    metrics.cost_usd = message.total_cost_usd

                # Extract structured output if requested
                if (
                    extract_structured
                    and hasattr(message, "structured_output")
                    and message.structured_output
                ):
                    structured_output = message.structured_output

        # Fallback: if SDK didn't populate structured_output but we have response text,
        # try to parse it as JSON. This handles SDK edge cases where json_schema mode
        # returns valid JSON but doesn't populate structured_output.
        if extract_structured and not structured_output and full_result.strip():
            structured_output = self._try_parse_json_fallback(full_result)

        return full_result, structured_output, metrics

    def _try_parse_json_fallback(self, text: str) -> dict[str, Any] | None:
        """Attempt to parse response text as JSON when SDK structured_output is None.

        Args:
            text: Response text to parse

        Returns:
            Parsed JSON dict if successful, None otherwise
        """
        text = text.strip()

        # Try direct parse first (text is pure JSON)
        try:
            result = json.loads(text)
            if isinstance(result, dict):
                self._config.events.log_message(
                    "WARNING",
                    "SDK structured_output was None; used fallback JSON parsing",
                )
                return result
        except json.JSONDecodeError:
            pass

        # Try extracting JSON from markdown code block (case-insensitive)
        text_lower = text.lower()
        if "```json" in text_lower:
            start = text_lower.find("```json") + 7
            end = text_lower.find("```", start)
            if end > start:
                try:
                    result = json.loads(text[start:end].strip())
                    if isinstance(result, dict):
                        self._config.events.log_message(
                            "WARNING",
                            "SDK structured_output was None; extracted JSON from code block",
                        )
                        return result
                except json.JSONDecodeError:
                    pass

        # Log failure for debugging
        preview = text[:200] + "..." if len(text) > 200 else text
        self._config.events.log_message(
            "WARNING",
            f"Fallback JSON parsing failed. Response preview: {preview}",
        )
        return None

    async def _retry_with_backoff(self, operation, operation_name: str) -> Any:
        """Execute operation with exponential backoff retry.

        Retries on transient failures (connection errors, rate limits).
        Does not retry on permanent failures (invalid request, auth errors).
        """
        delay = self._config.initial_retry_delay
        last_error = None

        for attempt in range(self._config.max_retries + 1):
            try:
                return await operation()
            except Exception as e:
                last_error = e
                if not self._is_retryable(e) or attempt == self._config.max_retries:
                    raise
                self._config.events.log_message(
                    "WARNING",
                    f"{operation_name} failed (attempt {attempt + 1}), retrying in {delay:.1f}s: {e}",
                )
                await asyncio.sleep(delay)
                delay = min(delay * self._config.retry_multiplier, self._config.max_retry_delay)

        # Should not reach here - loop always returns or raises
        if last_error is not None:
            raise last_error
        raise AssertionError("Retry loop completed without success or error - logic error")

    def _is_retryable(self, error: Exception) -> bool:
        """Determine if error is transient and worth retrying."""
        # Retry on connection errors, timeouts, rate limits (529, 503)
        # Do not retry on auth errors (401, 403), bad requests (400)
        error_str = str(error).lower()
        retryable_patterns = ["timeout", "connection", "rate limit", "529", "503", "overloaded"]
        return any(pattern in error_str for pattern in retryable_patterns)

    async def interrupt(self) -> None:
        """Interrupt current Claude execution."""
        if not self._connected or self._client is None:
            raise RuntimeError("Agent not connected")
        await self._client.interrupt()

    async def disconnect(self) -> None:
        """Disconnect from Claude Code."""
        if not self._connected or self._client is None:
            return

        self._config.events.log_message("DEBUG", "Disconnecting from Claude Code...")
        await self._client.disconnect()
        self._connected = False

    @property
    def config(self) -> AgentConfig:
        """Get agent configuration."""
        return self._config
