"""Agent wrapping ClaudeSDKClient for multi-turn conversations."""

import asyncio
import contextlib
import json
import time
from dataclasses import dataclass
from typing import Any, NoReturn

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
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

    Cost optimization is more important than wall-clock optimization.

    Structured output uses a two-query split: the primary query runs the
    expensive model (sonnet/opus) for prose and tool use, then a cheap haiku
    extraction query converts prose to structured JSON. This matters because
    StructuredOutput fails ~10% of the time. With single-query, a failure
    means re-running the entire expensive query — paying double for the model
    AND re-executing mutating tool calls (file writes, git operations), which
    is fragile and potentially incorrect. With two-query, a failure only
    re-runs the cheap haiku extraction, with no side effects repeated. This is
    both cheaper and more correct.

    Example:
        async with agent_factory.create_agent() as agent:
            response1 = await agent.query("First question")
            response2 = await agent.query("Follow-up question")
    """

    EXTRACTION_MAX_RETRIES = 3

    def __init__(self, config: AgentConfig):
        """Initialize agent (use AgentFactory.create_agent() instead)."""
        if not config.output_format:
            raise ValueError("Agent requires output_format. All agents use structured output.")
        self._config = config
        self._client: ClaudeSDKClient | None = None
        self._extraction_model: str | None = None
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
            # Use preset so the SDK omits --system-prompt, letting the CLI
            # use its built-in default system prompt with tool awareness.
            # (system_prompt=None would pass --system-prompt "" which clears it.)
            "system_prompt": {"type": "preset", "preset": "claude_code"},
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
        if self._config.mcp_servers is not None:
            kwargs["mcp_servers"] = self._config.mcp_servers

        # In single-query mode, output_format goes on the primary client
        if not self._config.two_query and self._config.output_format:
            kwargs["output_format"] = self._config.output_format

        options = ClaudeAgentOptions(**kwargs)

        self._client = ClaudeSDKClient(options=options)

        # Resolve extraction model once (used by _create_extraction_client in two-query mode)
        from ..model_config import resolve_model

        self._extraction_model = resolve_model("haiku")

        self._config.events.log_message("DEBUG", "Connecting to Claude Code...")
        await self._client.connect()
        self._connected = True

    async def _create_extraction_client(self) -> ClaudeSDKClient:
        """Create a fresh Haiku extraction client for structured output.

        Each call creates a new client with clean conversation state,
        avoiding history accumulation across retries or queries.
        """
        # Extraction client is configured for minimal cost:
        # - cwd=tempdir: avoids CLAUDE.md context injection
        # - Custom system_prompt: replaces 18K-token claude_code preset
        # - tools=["StructuredOutput"]: strips all built-in tool descriptions
        #   from context (~30K → ~1.5K tokens), only StructuredOutput remains
        # - permission_mode="default": "plan" is more restrictive but injects
        #   ~2K tokens of planning instructions, increasing cost for no benefit
        # - max_turns=3: safe bound (tool call + result + completion)
        # - No mcp_servers: extraction doesn't need MCP tools
        import tempfile

        extraction_cwd = tempfile.gettempdir()
        extraction_kwargs: dict[str, Any] = {
            "cwd": extraction_cwd,
            "permission_mode": "default",
            "system_prompt": (
                "You are an extraction assistant. "
                "Extract data from the user's text and immediately call the StructuredOutput tool. "
                "Do not generate prose or explanations."
            ),
            "model": self._extraction_model,
            "output_format": self._config.output_format,
            "max_turns": 3,
            "tools": ["StructuredOutput"],
        }
        # mcp_servers intentionally omitted — extraction doesn't need MCP tools.
        extraction_options = ClaudeAgentOptions(**extraction_kwargs)
        client = ClaudeSDKClient(options=extraction_options)
        await client.connect()
        return client

    async def query(self, prompt: str) -> dict[str, Any]:
        """Send a query and receive structured JSON response.

        Two modes controlled by config.two_query:
        - True: two-query split (primary prose, then extraction via Haiku)
        - False: single query with output_format on the primary client

        Args:
            prompt: The message to send to Claude

        Returns:
            Parsed JSON object matching the configured schema

        Raises:
            RuntimeError: If not connected, no output_format configured, or extraction fails
            AgentFatalError: On fatal errors
        """
        if not self._connected:
            raise RuntimeError("Agent not connected. Use async with or call connect()")

        if self._config.two_query:
            # Two-query split: primary query for prose, extraction for structured output
            result_text, _ = await self._execute_with_metrics(prompt, operation_name="query")
            return await self._extract_structured_output(result_text)
        else:
            # Single query: output_format set on primary client
            result_text, structured, _ = await self._execute_with_metrics_structured(
                prompt, operation_name="query"
            )
            if structured:
                return structured
            # Fallback: try parsing the text as JSON
            parsed = self._try_parse_json_fallback(result_text)
            if parsed:
                return parsed
            raise RuntimeError(
                f"Single-query structured output failed. "
                f"No structured_output on ResultMessage, fallback parse failed. "
                f"Raw text ({len(result_text)} chars): {result_text[:200]!r}"
            )

    async def _extract_structured_output(self, prose_text: str) -> dict[str, Any]:
        """Extract structured JSON from prose using a fresh Haiku extraction client.

        Creates a per-attempt Haiku client (no tools, output_format set).
        Retries up to EXTRACTION_MAX_RETRIES times on failure.
        The primary query's work is preserved across retries.

        Args:
            prose_text: The prose text to convert to structured JSON

        Returns:
            Parsed JSON object matching the configured schema

        Raises:
            RuntimeError: If all extraction attempts fail or extraction client unavailable
        """
        extraction_prompt = (
            "Extract information from the text below and return it as StructuredOutput "
            "matching the required output format.\n"
            "Populate each field with concrete values from the text. "
            "If a field's value is not in the text, use a sensible default value.\n"
            "Do NOT return the schema definition — return actual data.\n"
            "\n---\n"
            f"{prose_text}"
        )

        last_error: Exception | None = None

        extraction_client = None
        backoff_delay = 1.0  # Initial delay: 1s, then 2s, 4s, ...

        for attempt in range(1, self.EXTRACTION_MAX_RETRIES + 1):
            if attempt > 1:
                self._config.events.log_message(
                    "DEBUG",
                    f"Extraction retry backoff: sleeping {backoff_delay:.1f}s before attempt {attempt}",
                )
                await asyncio.sleep(backoff_delay)
                backoff_delay *= 2.0

            try:
                # Create a fresh extraction client per attempt to avoid history accumulation.
                # Each attempt gets a clean conversation context.
                extraction_client = await self._create_extraction_client()

                full_result = ""
                structured_output = None
                metrics = QueryMetrics()

                await extraction_client.query(extraction_prompt)

                async for message in extraction_client.receive_response():
                    if isinstance(message, AssistantMessage):
                        for block in message.content:
                            if isinstance(block, TextBlock):
                                full_result += block.text

                    elif isinstance(message, ResultMessage):
                        self._accumulate_metrics(message, metrics)

                        if hasattr(message, "structured_output") and message.structured_output:
                            structured_output = message.structured_output

                # Fallback JSON parsing
                if not structured_output and full_result.strip():
                    structured_output = self._try_parse_json_fallback(full_result)

                # Record extraction metrics under extraction model
                assert self._extraction_model is not None
                self._record_metrics(self._extraction_model, metrics)

                if structured_output:
                    return structured_output

                last_error = RuntimeError(
                    f"Extraction attempt {attempt}: no structured output returned"
                )

            except (ClaudeSDKError, RuntimeError) as e:
                last_error = e
                self._config.events.log_message(
                    "WARNING",
                    f"Extraction attempt {attempt}/{self.EXTRACTION_MAX_RETRIES} failed: {e}",
                )
            finally:
                if extraction_client is not None:
                    with contextlib.suppress(Exception):
                        await extraction_client.disconnect()
                    extraction_client = None

        raise RuntimeError(
            f"Structured extraction failed after {self.EXTRACTION_MAX_RETRIES} attempts. "
            f"Last error: {last_error}"
        )

    async def _execute_with_metrics(
        self,
        prompt: str,
        operation_name: str,
    ) -> tuple[str, QueryMetrics]:
        """Execute query with metrics recording and event emission.

        Args:
            prompt: The message to send to Claude
            operation_name: Name for logging (e.g., "query")

        Returns:
            Tuple of (result_text, metrics)

        Raises:
            AgentFatalError: On non-retryable failures
        """
        self._config.events.claude_started(prompt)
        start_time = time.time()

        try:
            result_text, metrics = await self._retry_with_backoff(
                lambda: self._stream_response(prompt),
                operation_name,
            )
        except (ClaudeSDKError, OSError, RuntimeError) as e:
            # Fatal error - record partial metrics and raise
            self._handle_fatal_error(e, start_time)

        duration_ms = int((time.time() - start_time) * 1000)

        # Record metrics - model must be known for accurate tracking
        if self._config.model is None:
            raise RuntimeError("Cannot record metrics: model not specified in agent config")
        self._record_metrics(self._config.model, metrics)

        # Log per-session metrics for audit trail
        self._config.events.log_message(
            "INFO",
            f"Session metrics: model={self._config.model}, "
            f"input={metrics.input_tokens}, output={metrics.output_tokens}, "
            f"cached={metrics.cached_tokens}, cost=${metrics.cost_usd:.4f}",
        )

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

        return result_text, metrics

    async def _execute_with_metrics_structured(
        self,
        prompt: str,
        operation_name: str,
    ) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
        """Execute query with metrics, capturing structured_output from ResultMessage.

        Used in single-query mode where output_format is set on the primary client.

        Args:
            prompt: The message to send to Claude
            operation_name: Name for logging

        Returns:
            Tuple of (result_text, structured_output_or_none, metrics)

        Raises:
            AgentFatalError: On non-retryable failures
        """
        self._config.events.claude_started(prompt)
        start_time = time.time()

        try:
            result_text, structured_output, metrics = await self._retry_with_backoff(
                lambda: self._stream_response_structured(prompt),
                operation_name,
            )
        except (ClaudeSDKError, OSError, RuntimeError) as e:
            self._handle_fatal_error(e, start_time)

        duration_ms = int((time.time() - start_time) * 1000)

        if self._config.model is None:
            raise RuntimeError("Cannot record metrics: model not specified in agent config")
        self._record_metrics(self._config.model, metrics)

        self._config.events.log_message(
            "INFO",
            f"Session metrics: model={self._config.model}, "
            f"input={metrics.input_tokens}, output={metrics.output_tokens}, "
            f"cached={metrics.cached_tokens}, cost=${metrics.cost_usd:.4f}",
        )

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

    def _handle_fatal_error(self, error: Exception, start_time: float) -> NoReturn:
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

    @staticmethod
    def _accumulate_metrics(message: ResultMessage, metrics: QueryMetrics) -> None:
        """Accumulate token usage and cost from a ResultMessage into metrics.

        Args:
            message: The ResultMessage containing usage data
            metrics: The QueryMetrics to update in-place
        """
        if message.usage:
            # input_tokens = uncached new tokens
            # cache_creation_input_tokens = new tokens also written to cache
            # Both are "new" input (not read from cache), so sum them
            metrics.input_tokens += message.usage.get("input_tokens", 0)
            metrics.input_tokens += message.usage.get("cache_creation_input_tokens", 0)
            metrics.output_tokens += message.usage.get("output_tokens", 0)
            metrics.cached_tokens += message.usage.get("cache_read_input_tokens", 0)

        if message.total_cost_usd:
            metrics.cost_usd += message.total_cost_usd

    def _record_metrics(self, model: str, metrics: QueryMetrics) -> None:
        """Record metrics for a completed invocation and notify listeners.

        Args:
            model: The model identifier used for the invocation
            metrics: The collected query metrics
        """
        self._config.metrics.record_invocation(
            model=model,
            input_tokens=metrics.input_tokens,
            output_tokens=metrics.output_tokens,
            cached_tokens=metrics.cached_tokens,
            cost_usd=metrics.cost_usd,
        )
        if self._config.on_metrics_updated:
            self._config.on_metrics_updated()

    async def _stream_response(
        self,
        prompt: str,
    ) -> tuple[str, QueryMetrics]:
        """Stream response from Claude and collect prose result.

        Structured output extraction is handled separately by the Haiku
        extraction client (two-query split), not by the primary client.

        Args:
            prompt: The message to send

        Returns:
            Tuple of (result_text, metrics)
        """
        full_result = ""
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
                # Accumulate - SDK may yield multiple ResultMessages per session
                self._accumulate_metrics(message, metrics)

        return full_result, metrics

    async def _stream_response_structured(
        self,
        prompt: str,
    ) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
        """Stream response from Claude, capturing structured_output from ResultMessage.

        Used in single-query mode where output_format is on the primary client.

        Returns:
            Tuple of (result_text, structured_output_or_none, metrics)
        """
        full_result = ""
        structured_output: dict[str, Any] | None = None
        metrics = QueryMetrics()

        if self._client is None:
            raise RuntimeError("Agent not connected - _client is None")

        await self._client.query(prompt)

        async for message in self._client.receive_response():
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        full_result += block.text
                        self._config.events.stream_text(block.text)
                    elif isinstance(block, ToolUseBlock):
                        self._config.events.stream_tool_use(block.name, block.input, "running")

            elif isinstance(message, ResultMessage):
                self._accumulate_metrics(message, metrics)

                if message.structured_output and not structured_output:
                    structured_output = message.structured_output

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
            except (ClaudeSDKError, OSError, RuntimeError) as e:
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
        if not self._connected:
            return

        self._config.events.log_message("DEBUG", "Disconnecting from Claude Code...")
        if self._client is not None:
            await self._client.disconnect()
            self._client = None
        self._connected = False

    @property
    def config(self) -> AgentConfig:
        """Get agent configuration."""
        return self._config
