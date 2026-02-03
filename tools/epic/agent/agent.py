"""One-shot query functions for Claude Agent SDK.

Cost optimization is more important than wall-clock optimization.

Two entry points:

  query() — For queries that may use tools or have side effects.
    Uses tool capture: the primary model receives a custom submit_result
    tool whose input schema matches the required output format. The model
    calls this tool directly as part of its response, providing structured
    data without a separate extraction step (S3). This replaces the
    previous two-query design where a Haiku extraction client converted
    prose to JSON via StructuredOutput — which was unreliable (~10%
    failure rate, see EPIC_SESSION_ANALYSIS4.md N3).

  simple_query() — For cheap, side-effect-free analytical queries.
    Uses haiku with single-query mode (output_format on the primary
    client). No tool support. Appropriate when the query has no side
    effects, so retrying the primary query on StructuredOutput failure
    is safe and cheaper than a two-query round-trip.
"""

import asyncio
import json
import time
import traceback
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NoReturn

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    tool,
)

from ..cleanup import async_cleanup_artifacts
from .command_filter import filter_command
from .config import AgentConfig
from .tools import Tools, resolve_mcp_servers, resolve_tools

if TYPE_CHECKING:
    from .factory import AgentConfigFactory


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


# Custom tool names for structured output capture (S3: replaces two-query extraction)
_SUBMIT_SERVER_NAME = "output"
_SUBMIT_TOOL_NAME = "submit_result"
_SUBMIT_TOOL_QUALIFIED = f"mcp__{_SUBMIT_SERVER_NAME}__{_SUBMIT_TOOL_NAME}"


async def query(
    config_factory: "AgentConfigFactory",
    prompt: str,
    *,
    output_format: dict[str, Any],
    model: str | None = None,
    permission_mode: str | None = None,
    tools: Tools = Tools.NONE,
) -> dict[str, Any]:
    """Send a one-shot query and receive structured JSON response.

    Uses tool capture: the primary model receives a submit_result tool
    whose input schema matches the output format. The model calls this
    tool directly, providing structured data without a separate extraction
    step (S3).

    For cheap, side-effect-free queries, use simple_query() instead.

    Args:
        config_factory: Factory holding shared defaults (project root, metrics, events)
        prompt: The message to send to Claude
        output_format: Structured output format (required).
                       Use get_output_format(SomeModel) from schemas.py.
        model: Override default model. Accepts shorthand ("sonnet", "opus", "haiku")
               or full model ID.
        permission_mode: Override permission mode
        tools: Tool access flags (default: NONE — no tools).
               MCP servers are auto-configured based on flags (e.g., WEB adds Perplexity).

    Returns:
        Parsed JSON object matching the configured schema

    Raises:
        ValueError: If no output_format configured
        RuntimeError: If extraction fails
        AgentFatalError: On fatal errors
    """
    config = config_factory.create_config(
        output_format=output_format,
        model=model,
        permission_mode=permission_mode,
        tools=tools,
    )
    if config.tools & Tools.EXECUTE:
        config = config.with_overrides(can_use_tool=_make_command_filter(config_factory))
    return await _query_two_query(config, prompt)


async def simple_query(
    config_factory: "AgentConfigFactory",
    prompt: str,
    *,
    output_format: dict[str, Any],
) -> dict[str, Any]:
    """Send a cheap, side-effect-free query and receive structured JSON response.

    Uses haiku with single-query mode (output_format on the primary client).
    No tool support. Appropriate for analytical/extraction queries where
    retrying the primary query on StructuredOutput failure is safe.

    For queries with tools or side effects, use query() instead.

    Args:
        config_factory: Factory holding shared defaults (project root, metrics, events)
        prompt: The message to send to Claude
        output_format: Structured output format (required).
                       Use get_output_format(SomeModel) from schemas.py.

    Returns:
        Parsed JSON object matching the configured schema

    Raises:
        ValueError: If no output_format configured
        RuntimeError: If structured output extraction fails
        AgentFatalError: On fatal errors
    """
    config = config_factory.create_config(
        output_format=output_format,
        model="haiku",
        tools=Tools.NONE,
        two_query=False,
    )
    return await _query_single_query(config, prompt)


async def _query_two_query(config: AgentConfig, prompt: str) -> dict[str, Any]:
    """Execute a query using tool capture: primary model calls submit_result directly.

    The primary model receives a custom submit_result tool whose input schema
    matches the required output format. The model calls this tool as part of
    its response, eliminating the separate Haiku extraction step (S3).
    """
    if not config.output_format:
        raise ValueError("Agent requires output_format. All agents use structured output.")

    client = await _connect(config)
    try:
        augmented = (
            prompt + "\n\nIMPORTANT: After your analysis, you MUST call the "
            f"`{_SUBMIT_TOOL_QUALIFIED}` tool with your result. "
            "Include ALL required fields. Do NOT skip the tool call."
        )
        result_text, captured, _ = await _execute_with_metrics_tool_capture(
            client, config, augmented, _SUBMIT_TOOL_QUALIFIED
        )
        if captured:
            return captured
        # Fallback: try parsing prose as JSON
        parsed = _try_parse_json_fallback(config, result_text)
        if parsed:
            return parsed
        raise RuntimeError(
            f"Tool capture failed: model did not call {_SUBMIT_TOOL_QUALIFIED}. "
            f"Fallback parse also failed. "
            f"Raw text ({len(result_text)} chars): {result_text[:200]!r}"
        )
    finally:
        try:
            await _disconnect(config, client)
        except BaseException as e:
            config.events.log_message(
                "WARNING", f"Exception during agent disconnect: {type(e).__name__}: {e}"
            )
        if config.tools & (Tools.EXECUTE | Tools.WRITE):
            try:
                await async_cleanup_artifacts(config.project_root)
            except BaseException as e:
                config.events.log_message(
                    "ERROR",
                    f"Artifact cleanup failed: {type(e).__name__}: {e}\n{traceback.format_exc()}",
                )


async def _query_single_query(config: AgentConfig, prompt: str) -> dict[str, Any]:
    """Execute a query using single-query mode: output_format on primary client."""
    if not config.output_format:
        raise ValueError("Agent requires output_format. All agents use structured output.")

    client = await _connect(config)
    try:
        result_text, structured, _ = await _execute_with_metrics_structured(client, config, prompt)
        if structured:
            return structured
        parsed = _try_parse_json_fallback(config, result_text)
        if parsed:
            return parsed
        raise RuntimeError(
            f"Single-query structured output failed. "
            f"No structured_output on ResultMessage, fallback parse failed. "
            f"Raw text ({len(result_text)} chars): {result_text[:200]!r}"
        )
    finally:
        try:
            await _disconnect(config, client)
        except BaseException as e:
            config.events.log_message(
                "WARNING", f"Exception during agent disconnect: {type(e).__name__}: {e}"
            )
        if config.tools & (Tools.EXECUTE | Tools.WRITE):
            try:
                await async_cleanup_artifacts(config.project_root)
            except BaseException as e:
                config.events.log_message(
                    "ERROR",
                    f"Artifact cleanup failed: {type(e).__name__}: {e}\n{traceback.format_exc()}",
                )


def _make_command_filter(config_factory: "AgentConfigFactory") -> Any:
    """Create a can_use_tool callback that blocks build/test/lint bash commands."""

    async def _can_use_tool(
        tool_name: str, tool_input: dict[str, Any], _context: Any
    ) -> PermissionResultAllow | PermissionResultDeny:
        if tool_name != "Bash":
            return PermissionResultAllow()
        command = tool_input.get("command", "")
        rejection = await filter_command(config_factory, command)
        if rejection:
            return PermissionResultDeny(message=rejection)
        return PermissionResultAllow()

    return _can_use_tool


async def _connect(config: AgentConfig) -> ClaudeSDKClient:
    """Create and connect a ClaudeSDKClient from config."""
    config.events.log_message("DEBUG", "Creating Claude SDK client...")

    kwargs: dict[str, Any] = {
        "cwd": str(config.project_root),
        "permission_mode": config.permission_mode,
        # Use preset so the SDK omits --system-prompt, letting the CLI
        # use its built-in default system prompt with tool awareness.
        # (system_prompt=None would pass --system-prompt "" which clears it.)
        "system_prompt": {"type": "preset", "preset": "claude_code"},
    }

    if config.model is not None:
        kwargs["model"] = config.model

    # Resolve Tools flags to SDK parameters
    resolved_tools = resolve_tools(config.tools)
    mcp_servers = resolve_mcp_servers(config.tools) or {}

    # In two-query mode, add submit_result tool for structured output capture (S3)
    if config.two_query and config.output_format:
        submit_server = _create_submit_tool_server(config.output_format)
        mcp_servers[_SUBMIT_SERVER_NAME] = submit_server

        # Ensure submit tool is in allowed tools list
        if resolved_tools is not None:
            resolved_tools.append(_SUBMIT_TOOL_QUALIFIED)
            kwargs["allowed_tools"] = resolved_tools
        # When resolved_tools is None (ALL), all tools including MCP tools are allowed
    else:
        if resolved_tools is not None:
            if len(resolved_tools) == 0:
                kwargs["tools"] = []  # Passes --tools "" to disable all tools
            else:
                kwargs["allowed_tools"] = resolved_tools

    if mcp_servers:
        kwargs["mcp_servers"] = mcp_servers

    if config.can_use_tool is not None:
        kwargs["can_use_tool"] = config.can_use_tool

    # In single-query mode, output_format goes on the primary client
    if not config.two_query and config.output_format:
        kwargs["output_format"] = config.output_format

    options = ClaudeAgentOptions(**kwargs)
    client = ClaudeSDKClient(options=options)

    config.events.log_message("DEBUG", "Connecting to Claude Code...")
    await client.connect()
    return client


async def _disconnect(config: AgentConfig, client: ClaudeSDKClient) -> None:
    """Disconnect a ClaudeSDKClient."""
    config.events.log_message("DEBUG", "Disconnecting from Claude Code...")
    await client.disconnect()


def _create_submit_tool_server(output_format: dict[str, Any]) -> Any:
    """Create an in-process MCP server with a submit_result tool.

    The tool's input schema matches the output_format's JSON schema, so
    the primary model calls it directly with structured data. This replaces
    the two-query Haiku extraction mechanism (S3).
    """
    schema = output_format["schema"]

    @tool(
        _SUBMIT_TOOL_NAME,
        "Submit your structured analysis result. You MUST call this tool with your findings.",
        schema,
    )
    async def submit_result(args: dict[str, Any]) -> dict[str, Any]:
        # Handler is a no-op; we capture the input from ToolUseBlock in the stream.
        return {"content": [{"type": "text", "text": "Result recorded."}]}

    return create_sdk_mcp_server(
        name=_SUBMIT_SERVER_NAME,
        version="1.0.0",
        tools=[submit_result],
    )


async def _execute_with_metrics_structured(
    client: ClaudeSDKClient,
    config: AgentConfig,
    prompt: str,
) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
    """Execute query with metrics, capturing structured_output from ResultMessage.

    Used in single-query mode where output_format is set on the primary client.
    """
    config.events.claude_started(prompt)
    start_time = time.time()

    try:
        result_text, structured_output, metrics = await _retry_with_backoff(
            lambda: _stream_response_structured(client, config, prompt),
            "query",
            config,
        )
    except (ClaudeSDKError, OSError, RuntimeError) as e:
        _handle_fatal_error(config, e, start_time)

    duration_ms = int((time.time() - start_time) * 1000)

    if config.model is None:
        raise RuntimeError("Cannot record metrics: model not specified in agent config")
    _record_metrics(config, config.model, metrics)

    config.events.log_message(
        "INFO",
        f"Session metrics: model={config.model}, "
        f"input={metrics.input_tokens}, output={metrics.output_tokens}, "
        f"cached={metrics.cached_tokens}, cost=${metrics.cost_usd:.4f}",
    )

    config.events.claude_completed(
        model=config.model,
        cost_usd=metrics.cost_usd,
        duration_ms=duration_ms,
        input_tokens=metrics.input_tokens,
        output_tokens=metrics.output_tokens,
        cached_tokens=metrics.cached_tokens,
        metrics=config.metrics.to_dict(),
    )

    return result_text, structured_output, metrics


async def _execute_with_metrics_tool_capture(
    client: ClaudeSDKClient,
    config: AgentConfig,
    prompt: str,
    tool_name: str,
) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
    """Execute query with metrics, capturing a named tool's input as structured output.

    When the model calls the specified tool, its input dict is captured and
    returned as structured output. Used for the submit_result tool (S3).
    """
    config.events.claude_started(prompt)
    start_time = time.time()

    try:
        result_text, captured, metrics = await _retry_with_backoff(
            lambda: _stream_response_tool_capture(client, config, prompt, tool_name),
            "query",
            config,
        )
    except (ClaudeSDKError, OSError, RuntimeError) as e:
        _handle_fatal_error(config, e, start_time)

    duration_ms = int((time.time() - start_time) * 1000)

    if config.model is None:
        raise RuntimeError("Cannot record metrics: model not specified in agent config")
    _record_metrics(config, config.model, metrics)

    config.events.log_message(
        "INFO",
        f"Session metrics: model={config.model}, "
        f"input={metrics.input_tokens}, output={metrics.output_tokens}, "
        f"cached={metrics.cached_tokens}, cost=${metrics.cost_usd:.4f}",
    )

    config.events.claude_completed(
        model=config.model,
        cost_usd=metrics.cost_usd,
        duration_ms=duration_ms,
        input_tokens=metrics.input_tokens,
        output_tokens=metrics.output_tokens,
        cached_tokens=metrics.cached_tokens,
        metrics=config.metrics.to_dict(),
    )

    return result_text, captured, metrics


def _handle_fatal_error(config: AgentConfig, error: Exception, start_time: float) -> NoReturn:
    """Handle fatal error by recording metrics and raising AgentFatalError."""
    duration_ms = int((time.time() - start_time) * 1000)
    config.events.log_message("ERROR", f"Fatal agent error: {error}")

    if config.model is None:
        raise RuntimeError("Cannot record metrics: model not specified in agent config")

    config.metrics.record_invocation(
        model=config.model,
        input_tokens=0,
        output_tokens=0,
        cached_tokens=0,
        cost_usd=0.0,
    )

    if config.on_metrics_updated:
        config.on_metrics_updated()

    config.events.claude_completed(
        model=config.model,
        cost_usd=0.0,
        duration_ms=duration_ms,
        input_tokens=0,
        output_tokens=0,
        cached_tokens=0,
        metrics=config.metrics.to_dict(),
    )

    raise AgentFatalError(f"Agent fatal error: {error}") from error


def _accumulate_metrics(message: ResultMessage, metrics: QueryMetrics) -> None:
    """Accumulate token usage and cost from a ResultMessage into metrics."""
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


def _record_metrics(config: AgentConfig, model: str, metrics: QueryMetrics) -> None:
    """Record metrics for a completed invocation and notify listeners."""
    config.metrics.record_invocation(
        model=model,
        input_tokens=metrics.input_tokens,
        output_tokens=metrics.output_tokens,
        cached_tokens=metrics.cached_tokens,
        cost_usd=metrics.cost_usd,
    )
    if config.on_metrics_updated:
        config.on_metrics_updated()


async def _stream_response_structured(
    client: ClaudeSDKClient,
    config: AgentConfig,
    prompt: str,
) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
    """Stream response from Claude, capturing structured_output from ResultMessage.

    Used in single-query mode where output_format is on the primary client.
    """
    full_result = ""
    structured_output: dict[str, Any] | None = None
    metrics = QueryMetrics()

    await client.query(prompt)

    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    full_result += block.text
                    config.events.stream_text(block.text)
                elif isinstance(block, ToolUseBlock):
                    config.events.stream_tool_use(block.name, block.input, "running")

        elif isinstance(message, ResultMessage):
            _accumulate_metrics(message, metrics)

            if message.structured_output and not structured_output:
                structured_output = message.structured_output

    return full_result, structured_output, metrics


async def _stream_response_tool_capture(
    client: ClaudeSDKClient,
    config: AgentConfig,
    prompt: str,
    tool_name: str,
) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
    """Stream response, capturing the input of a named tool call as structured output.

    When the model calls the tool matching tool_name, its input dict is
    captured. Only the first invocation is captured (subsequent calls ignored).
    """
    full_result = ""
    captured: dict[str, Any] | None = None
    metrics = QueryMetrics()

    await client.query(prompt)

    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    full_result += block.text
                    config.events.stream_text(block.text)
                elif isinstance(block, ToolUseBlock):
                    config.events.stream_tool_use(block.name, block.input, "running")
                    if block.name == tool_name and captured is None:
                        captured = block.input

        elif isinstance(message, ResultMessage):
            _accumulate_metrics(message, metrics)

    return full_result, captured, metrics


def _try_parse_json_fallback(config: AgentConfig, text: str) -> dict[str, Any] | None:
    """Attempt to parse response text as JSON when SDK structured_output is None."""
    text = text.strip()

    # Try direct parse first (text is pure JSON)
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            config.events.log_message(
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
                    config.events.log_message(
                        "WARNING",
                        "SDK structured_output was None; extracted JSON from code block",
                    )
                    return result
            except json.JSONDecodeError:
                pass

    # Log failure for debugging
    preview = text[:200] + "..." if len(text) > 200 else text
    config.events.log_message(
        "WARNING",
        f"Fallback JSON parsing failed. Response preview: {preview}",
    )
    return None


async def _retry_with_backoff(operation: Any, operation_name: str, config: AgentConfig) -> Any:
    """Execute operation with exponential backoff retry.

    Retries on transient failures (connection errors, rate limits).
    Does not retry on permanent failures (invalid request, auth errors).
    """
    delay = config.initial_retry_delay
    last_error = None

    for attempt in range(config.max_retries + 1):
        try:
            return await operation()
        except (ClaudeSDKError, OSError, RuntimeError) as e:
            last_error = e
            if not _is_retryable(e) or attempt == config.max_retries:
                raise
            config.events.log_message(
                "WARNING",
                f"{operation_name} failed (attempt {attempt + 1}), retrying in {delay:.1f}s: {e}",
            )
            await asyncio.sleep(delay)
            delay = min(delay * config.retry_multiplier, config.max_retry_delay)

    # Should not reach here - loop always returns or raises
    if last_error is not None:
        raise last_error
    raise AssertionError("Retry loop completed without success or error - logic error")


def _is_retryable(error: Exception) -> bool:
    """Determine if error is transient and worth retrying."""
    error_str = str(error).lower()
    retryable_patterns = ["timeout", "connection", "rate limit", "529", "503", "overloaded"]
    return any(pattern in error_str for pattern in retryable_patterns)
