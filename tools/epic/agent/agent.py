"""One-shot query functions for Claude Agent SDK.

Cost optimization is more important than wall-clock optimization.

Two entry points:

  query() — For queries that may use tools or have side effects.
    Uses a two-query split: the primary query runs the expensive model
    (sonnet/opus) for prose and tool use, then a cheap haiku extraction
    query converts prose to structured JSON. This matters because
    StructuredOutput fails ~10% of the time. With a single query, a
    failure means re-running the entire expensive query — paying double
    for the model AND re-executing mutating tool calls (file writes, git
    operations), which is fragile and potentially incorrect. With
    two-query, a failure only re-runs the cheap haiku extraction, with
    no side effects repeated. This is both cheaper and more correct.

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
)

from ..cleanup import async_cleanup_artifacts
from ..schemas import schema_to_prose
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


_EXTRACTION_MAX_RETRIES = 3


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

    Always uses two-query mode: the primary model generates prose (with
    schema-aware prompt augmentation), then a cheap haiku extraction query
    converts the prose to structured JSON. This is safer for queries with
    side effects because extraction retries don't re-run the primary query.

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
    """Execute a query using two-query mode: primary prose + haiku extraction."""
    if not config.output_format:
        raise ValueError("Agent requires output_format. All agents use structured output.")

    client = await _connect(config)
    try:
        augmented = prompt + "\n\n" + schema_to_prose(config.output_format)
        result_text, _ = await _execute_with_metrics(client, config, augmented)
        return await _extract_structured_output(config, result_text)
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
    if resolved_tools is not None:
        if len(resolved_tools) == 0:
            kwargs["tools"] = []  # Passes --tools "" to disable all tools
        else:
            kwargs["allowed_tools"] = resolved_tools

    # Auto-add MCP servers based on tool flags (e.g., WEB adds Perplexity)
    mcp_servers = resolve_mcp_servers(config.tools)
    if mcp_servers is not None:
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


async def _create_extraction_client(config: AgentConfig) -> ClaudeSDKClient:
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
            "Copy field values verbatim from the source text. Never paraphrase, interpret, or generate your own content. "
            "Do not generate prose or explanations."
        ),
        "model": "haiku",
        "output_format": config.output_format,
        "max_turns": 3,
        "tools": ["StructuredOutput"],
    }
    # mcp_servers intentionally omitted — extraction doesn't need MCP tools.
    extraction_options = ClaudeAgentOptions(**extraction_kwargs)
    client = ClaudeSDKClient(options=extraction_options)
    await client.connect()
    return client


async def _extract_structured_output(config: AgentConfig, prose_text: str) -> dict[str, Any]:
    """Extract structured JSON from prose using a fresh Haiku extraction client.

    Creates a per-attempt Haiku client (no tools, output_format set).
    Retries up to _EXTRACTION_MAX_RETRIES times on failure.
    The primary query's work is preserved across retries.
    """
    extraction_prompt = (
        "Extract information from the text below and return it as StructuredOutput "
        "matching the required output format.\n"
        "IMPORTANT: Copy field values word-for-word from the source text. "
        "Do NOT paraphrase, summarize, or generate new content.\n"
        "Fields are labeled in the text as '**field_name:** value'. "
        "For text fields, include the COMPLETE value — do not truncate.\n"
        "Do NOT return the schema definition — return actual data.\n"
        "\n=== TEXT START ===\n"
        f"{prose_text}\n"
        "=== TEXT END ==="
    )

    last_error: Exception | None = None
    extraction_client = None
    backoff_delay = 1.0  # Initial delay: 1s, then 2s, 4s, ...
    extraction_model = "haiku"

    for attempt in range(1, _EXTRACTION_MAX_RETRIES + 1):
        if attempt > 1:
            config.events.log_message(
                "DEBUG",
                f"Extraction retry backoff: sleeping {backoff_delay:.1f}s before attempt {attempt}",
            )
            await asyncio.sleep(backoff_delay)
            backoff_delay *= 2.0

        try:
            extraction_client = await _create_extraction_client(config)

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
                    _accumulate_metrics(message, metrics)

                    if hasattr(message, "structured_output") and message.structured_output:
                        structured_output = message.structured_output

            # Fallback JSON parsing
            if not structured_output and full_result.strip():
                structured_output = _try_parse_json_fallback(config, full_result)

            # Record extraction metrics under extraction model
            _record_metrics(config, extraction_model, metrics)

            if structured_output:
                return structured_output

            last_error = RuntimeError(
                f"Extraction attempt {attempt}: no structured output returned"
            )

        except (ClaudeSDKError, RuntimeError) as e:
            last_error = e
            config.events.log_message(
                "WARNING",
                f"Extraction attempt {attempt}/{_EXTRACTION_MAX_RETRIES} failed: {e}",
            )
        finally:
            if extraction_client is not None:
                try:
                    await extraction_client.disconnect()
                except Exception as e:
                    config.events.log_message(
                        "ERROR",
                        f"Extraction client disconnect failed: {type(e).__name__}: {e}\n"
                        f"{traceback.format_exc()}",
                    )
                extraction_client = None

    raise RuntimeError(
        f"Structured extraction failed after {_EXTRACTION_MAX_RETRIES} attempts. "
        f"Last error: {last_error}"
    )


async def _execute_with_metrics(
    client: ClaudeSDKClient,
    config: AgentConfig,
    prompt: str,
) -> tuple[str, QueryMetrics]:
    """Execute query with metrics recording and event emission."""
    config.events.claude_started(prompt)
    start_time = time.time()

    try:
        result_text, metrics = await _retry_with_backoff(
            lambda: _stream_response(client, config, prompt),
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

    return result_text, metrics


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


async def _stream_response(
    client: ClaudeSDKClient,
    config: AgentConfig,
    prompt: str,
) -> tuple[str, QueryMetrics]:
    """Stream response from Claude and collect prose result.

    Structured output extraction is handled separately by the Haiku
    extraction client (two-query split), not by the primary client.
    """
    full_result = ""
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

    return full_result, metrics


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
