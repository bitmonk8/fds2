"""Agent wrapping ClaudeSDKClient for multi-turn conversations."""

import sys
import time
import asyncio
from typing import Any

from claude_agent_sdk import (
    ClaudeSDKClient,
    ClaudeAgentOptions,
    AssistantMessage,
    TextBlock,
    ToolUseBlock,
    ResultMessage,
)

from epic.agent.config import AgentConfig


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
        await self.disconnect()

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
            kwargs["allowed_tools"] = self._config.allowed_tools
        if self._config.max_turns is not None:
            kwargs["max_turns"] = self._config.max_turns

        options = ClaudeAgentOptions(**kwargs)

        # Add output_format if configured (for structured output)
        if self._config.output_format:
            options.output_format = self._config.output_format

        self._client = ClaudeSDKClient(options=options)

        self._config.events.log_message("DEBUG", "Connecting to Claude Code...")
        await self._client.connect()
        self._connected = True

    async def query(self, prompt: str) -> str:
        """Send a query and receive response with retry logic.

        Args:
            prompt: The message to send to Claude

        Returns:
            The complete text response from Claude

        Raises:
            RuntimeError: If not connected (use async with or call connect())
            SystemExit: On fatal errors (non-retryable failures)
        """
        if not self._connected:
            raise RuntimeError("Agent not connected. Use async with or call connect()")

        # Emit start event
        self._config.events.claude_started(prompt)

        start_time = time.time()

        # Send query and receive response with retry
        try:
            full_result, metrics = await self._retry_with_backoff(
                lambda: self._execute_query(prompt),
                "query"
            )
        except Exception as e:
            # Fatal error - record partial metrics before terminating
            duration_ms = int((time.time() - start_time) * 1000)
            self._config.events.log_message("ERROR", f"Fatal agent error: {e}")

            # Record zero-cost invocation to track the failed attempt
            self._config.metrics.record_invocation(
                model=self._config.model,
                input_tokens=0,
                output_tokens=0,
                cached_tokens=0,
                cost_usd=0.0,
            )

            # Persist state before exit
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
            sys.exit(f"Agent fatal error: {e}. See logs for details.")

        duration_ms = int((time.time() - start_time) * 1000)

        # Record metrics
        self._config.metrics.record_invocation(
            model=self._config.model,
            input_tokens=metrics["input_tokens"],
            output_tokens=metrics["output_tokens"],
            cached_tokens=metrics["cached_tokens"],
            cost_usd=metrics["cost_usd"],
        )

        # Notify metrics updated (allows state persistence)
        if self._config.on_metrics_updated:
            self._config.on_metrics_updated()

        # Emit completion event
        self._config.events.claude_completed(
            model=self._config.model,
            cost_usd=metrics["cost_usd"],
            duration_ms=duration_ms,
            input_tokens=metrics["input_tokens"],
            output_tokens=metrics["output_tokens"],
            cached_tokens=metrics["cached_tokens"],
            metrics=self._config.metrics.to_dict(),
        )

        return full_result

    async def query_structured(self, prompt: str) -> dict[str, Any]:
        """Send a query and receive structured JSON response.

        The agent must be created with output_format set.

        Args:
            prompt: The message to send to Claude

        Returns:
            Parsed JSON object matching the configured schema

        Raises:
            RuntimeError: If not connected, no output_format configured, or structured output not provided
            SystemExit: On fatal errors
        """
        if not self._connected:
            raise RuntimeError("Agent not connected. Use async with or call connect()")

        if not self._config.output_format:
            raise RuntimeError(
                "No output_format configured. Create agent with output_format parameter."
            )

        # Emit start event
        self._config.events.claude_started(prompt)

        start_time = time.time()

        # Send query and receive response with retry
        try:
            full_result, structured_output, metrics = await self._retry_with_backoff(
                lambda: self._execute_query_with_structured(prompt),
                "query_structured"
            )
        except Exception as e:
            # Fatal error - record partial metrics before terminating
            duration_ms = int((time.time() - start_time) * 1000)
            self._config.events.log_message("ERROR", f"Fatal agent error: {e}")

            # Record zero-cost invocation to track the failed attempt
            self._config.metrics.record_invocation(
                model=self._config.model,
                input_tokens=0,
                output_tokens=0,
                cached_tokens=0,
                cost_usd=0.0,
            )

            # Persist state before exit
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
            sys.exit(f"Agent fatal error: {e}. See logs for details.")

        duration_ms = int((time.time() - start_time) * 1000)

        # Record metrics
        self._config.metrics.record_invocation(
            model=self._config.model,
            input_tokens=metrics["input_tokens"],
            output_tokens=metrics["output_tokens"],
            cached_tokens=metrics["cached_tokens"],
            cost_usd=metrics["cost_usd"],
        )

        # Notify metrics updated (allows state persistence)
        if self._config.on_metrics_updated:
            self._config.on_metrics_updated()

        # Emit completion event
        self._config.events.claude_completed(
            model=self._config.model,
            cost_usd=metrics["cost_usd"],
            duration_ms=duration_ms,
            input_tokens=metrics["input_tokens"],
            output_tokens=metrics["output_tokens"],
            cached_tokens=metrics["cached_tokens"],
            metrics=self._config.metrics.to_dict(),
        )

        if not structured_output:
            raise RuntimeError("Structured output not provided by SDK")

        return structured_output

    async def _execute_query(self, prompt: str) -> tuple[str, dict]:
        """Execute query and stream response (internal, called by retry logic).

        Returns:
            Tuple of (result_text, metrics_dict)
        """
        full_result = ""
        input_tokens = 0
        output_tokens = 0
        cached_tokens = 0
        cost_usd = 0.0

        # Send query (returns None - must use receive_response())
        await self._client.query(prompt)

        # Stream response
        async for message in self._client.receive_response():
            # Handle different message types
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        full_result += block.text
                        self._config.events.stream_text(block.text)
                    elif isinstance(block, ToolUseBlock):
                        self._config.events.stream_tool_use(
                            block.name,
                            block.input,
                            "running"
                        )

            elif isinstance(message, ResultMessage):
                # Extract metrics from result
                if message.usage:
                    input_tokens = message.usage.get("input_tokens", 0)
                    output_tokens = message.usage.get("output_tokens", 0)
                    cached_tokens = message.usage.get("cache_read_input_tokens", 0)

                if message.total_cost_usd:
                    cost_usd = message.total_cost_usd

        metrics = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cached_tokens": cached_tokens,
            "cost_usd": cost_usd,
        }

        return full_result, metrics

    async def _execute_query_with_structured(self, prompt: str) -> tuple[str, dict[str, Any] | None, dict]:
        """Execute query using main client and extract structured output.

        Requires output_format to be configured at agent creation time.

        Returns:
            Tuple of (result_text, structured_output, metrics_dict)
        """
        full_result = ""
        input_tokens = 0
        output_tokens = 0
        cached_tokens = 0
        cost_usd = 0.0
        structured_output = None

        # Send query (returns None - must use receive_response())
        await self._client.query(prompt)

        # Stream response
        async for message in self._client.receive_response():
            # Handle different message types
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        full_result += block.text
                        self._config.events.stream_text(block.text)
                    elif isinstance(block, ToolUseBlock):
                        self._config.events.stream_tool_use(
                            block.name,
                            block.input,
                            "running"
                        )

            elif isinstance(message, ResultMessage):
                # Extract metrics from result
                if message.usage:
                    input_tokens = message.usage.get("input_tokens", 0)
                    output_tokens = message.usage.get("output_tokens", 0)
                    cached_tokens = message.usage.get("cache_read_input_tokens", 0)

                if message.total_cost_usd:
                    cost_usd = message.total_cost_usd

                # Extract structured output if available
                if hasattr(message, 'structured_output') and message.structured_output:
                    structured_output = message.structured_output

        metrics = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cached_tokens": cached_tokens,
            "cost_usd": cost_usd,
        }

        return full_result, structured_output, metrics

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
                    f"{operation_name} failed (attempt {attempt + 1}), retrying in {delay:.1f}s: {e}"
                )
                await asyncio.sleep(delay)
                delay = min(delay * self._config.retry_multiplier, self._config.max_retry_delay)

        raise last_error  # Should not reach here

    def _is_retryable(self, error: Exception) -> bool:
        """Determine if error is transient and worth retrying."""
        # Retry on connection errors, timeouts, rate limits (529, 503)
        # Do not retry on auth errors (401, 403), bad requests (400)
        error_str = str(error).lower()
        retryable_patterns = ["timeout", "connection", "rate limit", "529", "503", "overloaded"]
        return any(pattern in error_str for pattern in retryable_patterns)

    async def interrupt(self) -> None:
        """Interrupt current Claude execution."""
        if not self._connected:
            raise RuntimeError("Agent not connected")
        await self._client.interrupt()

    async def disconnect(self) -> None:
        """Disconnect from Claude Code."""
        if not self._connected:
            return

        self._config.events.log_message("DEBUG", "Disconnecting from Claude Code...")
        await self._client.disconnect()
        self._connected = False

    @property
    def config(self) -> AgentConfig:
        """Get agent configuration."""
        return self._config
