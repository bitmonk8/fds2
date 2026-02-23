"""One-shot query function for Claude Agent SDK.

Cost optimization is more important than wall-clock optimization.

Single entry point:

  query() — Send a one-shot query and receive a validated Pydantic model.
    Uses tool capture: the primary model receives a custom submit_result
    tool whose input schema matches the output model. The model calls
    this tool directly as part of its response, providing structured data
    without a separate extraction step (S3).
"""

import asyncio
import contextlib
import json
import time
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn, TypeVar

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    HookCallback,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    tool,
)
from pydantic import BaseModel

from ..cleanup import async_cleanup_artifacts
from ..document_store import DocumentScope, DocumentStoreWriter
from .command_filter import filter_command
from .config import AgentConfig
from .config_dir import cleanup_session_config_dir, create_session_config_dir
from .context import AgentContext
from .pool import AgentPool
from .rate_limit import query_with_rate_limit_handling
from .tools import (
    DOCUMENT_READ_SECTION_TOOL,
    DOCUMENT_READ_TOOL,
    DOCUMENT_RECORD_TOOL,
    DOCUMENT_SEARCH_TOOL,
    Tools,
    resolve_mcp_servers,
    resolve_tools,
)

T = TypeVar("T", bound=BaseModel)


@dataclass
class PermissionResultAllowModified:
    """Allow the tool call, but modify the input via updatedInput.

    Used by PreToolUse hooks to transparently rewrite tool parameters
    (e.g., injecting glob exclusion patterns into Grep calls).
    """

    updated_input: dict[str, Any]


# Union of all filter results: allow, deny, or allow-with-modified-input
_FilterResult = PermissionResultAllow | PermissionResultDeny | PermissionResultAllowModified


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


# Type alias for can_use_tool callbacks
_ToolFilterCallback = Callable[
    [str, dict[str, Any], Any],
    Awaitable[_FilterResult],
]

# Custom tool names for structured output capture
_SUBMIT_SERVER_NAME = "output"
_SUBMIT_TOOL_NAME = "submit_result"
_SUBMIT_TOOL_QUALIFIED = f"mcp__{_SUBMIT_SERVER_NAME}__{_SUBMIT_TOOL_NAME}"


def build_ready_config(
    context: AgentContext,
    *,
    output_model: type[BaseModel],
    model: str,
    permission_mode: str | None = None,
    tools: Tools = Tools.NONE,
    doc_scope: DocumentScope | None = None,
    can_use_tool: _ToolFilterCallback | None = None,
    block_epic_folder: bool = True,
    exclude_builtins: frozenset[str] | None = None,
    cwd: Path | None = None,
    system_prompt_append: str | None = None,
    system_prompt_custom: str | None = None,
) -> AgentConfig:
    """Build a fully-configured AgentConfig ready for _connect().

    Same config-building logic as query() — creates the config via the
    factory, composes tool filters into can_use_tool, and applies overrides.
    Used by query() and by pool warmup (which needs configs before prompts
    are available).
    """
    # Auto-apply codebase summary scoping to READ queries.
    # When the codebase listing is complete, agents don't need Glob (the summary
    # lists every file) and root-scoped Greps are denied (agents must target
    # specific files or subdirectories).  The codebase summary is injected via
    # system_prompt_append so agents know the project structure.
    # Callers using system_prompt_custom (e.g. research explorers) already handle
    # their own summary injection and are unaffected.
    _listing_complete = False
    if tools & Tools.READ:
        _cs = context.document_store.get_codebase_summary()
        if _cs:
            _listing_complete = "<!-- listing: complete -->" in _cs
            # Inject codebase summary when no custom system prompt overrides it
            if not system_prompt_custom:
                _cs_section = f"\nCODEBASE OVERVIEW:\n{_cs}\n"
                if system_prompt_append:
                    system_prompt_append = system_prompt_append + _cs_section
                else:
                    system_prompt_append = _cs_section
            if _listing_complete:
                exclude_builtins = (exclude_builtins or frozenset()) | frozenset({"Glob"})

    config = context.config_factory.create_config(
        output_model=output_model,
        model=model,
        permission_mode=permission_mode,
        tools=tools,
        doc_scope=doc_scope,
        document_store=context.document_store,
        cwd=cwd,
        system_prompt_append=system_prompt_append,
        system_prompt_custom=system_prompt_custom,
    )

    filters: list[_ToolFilterCallback] = []

    if block_epic_folder:
        # Block Read/Write/Edit/Glob/Grep on .epic/ (except .epic/local/)
        epic_dir = str((config.project_root / ".epic").resolve())
        local_dir = str((config.project_root / ".epic" / "local").resolve())

        async def _epic_dir_filter(
            tool_name: str, tool_input: dict[str, Any], _context: Any
        ) -> PermissionResultAllow | PermissionResultDeny:
            if tool_name not in ("Read", "Write", "Edit", "Glob", "Grep"):
                return PermissionResultAllow()
            path = tool_input.get("file_path", "") or tool_input.get("path", "")
            if not path:
                return PermissionResultAllow()
            resolved = str(Path(path).resolve())
            if resolved.startswith(epic_dir) and not resolved.startswith(local_dir):
                reason = (
                    "Use record_project_information or search_project_information tools instead."
                )
                config.events.tool_rejected(tool_name, tool_input, reason, "epic_folder")
                return PermissionResultDeny(message=reason)
            return PermissionResultAllow()

        filters.append(_epic_dir_filter)

    if can_use_tool is not None:
        filters.append(can_use_tool)

    if config.tools & Tools.BASH:
        filters.append(_make_command_filter(context))

    # Deny root-scoped Greps when the codebase listing is complete.
    # Agents should target specific files/subdirectories, not scan the whole project.
    if _listing_complete:
        root_str = str(config.project_root.resolve())

        async def _grep_root_backstop(
            tool_name: str, tool_input: dict[str, Any], _context: Any
        ) -> PermissionResultAllow | PermissionResultDeny:
            if tool_name != "Grep":
                return PermissionResultAllow()
            path = tool_input.get("path", "")
            is_root_scoped = not path or str(Path(path).resolve()) == root_str
            if is_root_scoped:
                reason = (
                    "The codebase listing is complete — "
                    "Grep must target a specific file or subdirectory, "
                    "not the project root."
                )
                config.events.tool_rejected(tool_name, tool_input, reason, "grep_scope")
                return PermissionResultDeny(message=reason)
            return PermissionResultAllow()

        filters.append(_grep_root_backstop)

    overrides: dict[str, Any] = {}
    if filters:
        overrides["can_use_tool"] = _compose_filters(*filters)
    if exclude_builtins:
        overrides["exclude_builtins"] = exclude_builtins
    if overrides:
        config = config.with_overrides(**overrides)

    return config


async def query(
    context: AgentContext,
    prompt: str,
    *,
    output_model: type[T],
    model: str,
    permission_mode: str | None = None,
    tools: Tools = Tools.NONE,
    doc_scope: DocumentScope | None = None,
    can_use_tool: _ToolFilterCallback | None = None,
    block_epic_folder: bool = True,
    exclude_builtins: frozenset[str] | None = None,
    cwd: Path | None = None,
    system_prompt_append: str | None = None,
    system_prompt_custom: str | None = None,
    pool_tag: str | None = None,
) -> T:
    """Send a one-shot query and receive a validated Pydantic model instance.

    Uses tool capture: the primary model receives a submit_result tool
    whose input schema matches the output model. The model calls this
    tool directly, providing structured data without a separate extraction
    step (S3). The raw response is validated against the Pydantic model
    before returning.

    Args:
        context: Agent context with config_factory and document_store
        prompt: The message to send to Claude
        output_model: Pydantic model class for structured output (required).
        model: Model to use. Accepts shorthand ("sonnet", "opus", "haiku")
               or full model ID.
        permission_mode: Override permission mode
        tools: Tool access flags (default: NONE — no tools).
               MCP servers are auto-configured based on flags (e.g., WEB adds Perplexity).
        doc_scope: Document access scope from context manager. DocumentStoreReader
               adds search tool only. DocumentStoreWriter adds both search and record.
        can_use_tool: Custom tool filter callback. Composed with other filters.
        block_epic_folder: When True (default), deny Read/Write/Edit on .epic/
               paths (except .epic/local/). DocumentStore passes False and provides
               its own scoped filter.
        exclude_builtins: Built-in tool names to remove from the resolved tools list.
               Used to exclude individual tools from a Tools flag group (e.g.,
               frozenset({"Glob"}) removes Glob from READ).
        cwd: Override working directory (defaults to project_root).
        system_prompt_append: Text appended to the preset system prompt.
        system_prompt_custom: Full custom system prompt replacing the preset.
               Avoids gitStatus injection. When set, system_prompt_append is ignored.
        pool_tag: Tag to acquire pre-warmed client from context.pool.
               Only needed for research pipeline steps with pre-warmed pools.

    Returns:
        Validated Pydantic model instance

    Raises:
        ValueError: If no output_model configured
        ValidationError: If response doesn't match the model schema
        RuntimeError: If tool capture and fallback both fail
        AgentFatalError: On fatal errors
    """
    config = build_ready_config(
        context,
        output_model=output_model,
        model=model,
        permission_mode=permission_mode,
        tools=tools,
        doc_scope=doc_scope,
        can_use_tool=can_use_tool,
        block_epic_folder=block_epic_folder,
        exclude_builtins=exclude_builtins,
        cwd=cwd,
        system_prompt_append=system_prompt_append,
        system_prompt_custom=system_prompt_custom,
    )

    raw = await _query_impl(config, prompt, pool=context.pool, pool_tag=pool_tag)
    return output_model.model_validate(raw)


async def _query_impl(
    config: AgentConfig,
    prompt: str,
    *,
    pool: AgentPool,
    pool_tag: str | None = None,
) -> dict[str, Any]:
    """Execute a query using tool capture: primary model calls submit_result directly.

    The primary model receives a custom submit_result tool whose input schema
    matches the required output format. The model calls this tool as part of
    its response, eliminating a separate extraction step.

    When pool_tag is set, acquires a pre-spawned client from the pool.
    Falls back to _connect() on pool miss. When pool_tag is None, connects
    directly (bypasses pool).
    """
    if not config.output_model:
        raise ValueError("Agent requires output_model. All agents use structured output.")

    if pool_tag is not None:
        client, session_dir = await pool.acquire(pool_tag, fallback_config=config)
    else:
        client, session_dir = await _connect(config)
    try:
        augmented = (
            prompt + "\n\nIMPORTANT: After your analysis, you MUST call the "
            f"`{_SUBMIT_TOOL_QUALIFIED}` tool with your result. "
            "Include ALL required fields. Do NOT skip the tool call. "
            "This tool call ends the session. Do not write anything after calling it."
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
        if session_dir is not None:
            cleanup_session_config_dir(session_dir)
        if config.tools & (Tools.BASH | Tools.WRITE):
            try:
                await async_cleanup_artifacts(config.project_root)
            except BaseException as e:
                config.events.log_message(
                    "ERROR",
                    f"Artifact cleanup failed: {type(e).__name__}: {e}\n{traceback.format_exc()}",
                )


def _make_command_filter(context: AgentContext) -> Any:
    """Create a can_use_tool callback that blocks build/test/lint bash commands."""
    events = context.config_factory.events

    async def _can_use_tool(
        tool_name: str, tool_input: dict[str, Any], _ctx: Any
    ) -> PermissionResultAllow | PermissionResultDeny:
        if tool_name != "Bash":
            return PermissionResultAllow()
        command = tool_input.get("command", "")
        rejection = await filter_command(context, command)
        if rejection:
            events.tool_rejected(tool_name, tool_input, rejection, "command")
            return PermissionResultDeny(message=rejection)
        return PermissionResultAllow()

    return _can_use_tool


def _compose_filters(*filters: _ToolFilterCallback) -> _ToolFilterCallback:
    """Compose multiple can_use_tool filters. All must allow for the tool to proceed.

    If any filter returns PermissionResultAllowModified, subsequent filters
    see the updated input and the final result carries the accumulated changes.
    """

    async def _composed(tool_name: str, tool_input: dict[str, Any], context: Any) -> _FilterResult:
        current_input = tool_input
        has_modifications = False
        for f in filters:
            result = await f(tool_name, current_input, context)
            if isinstance(result, PermissionResultDeny):
                return result
            if isinstance(result, PermissionResultAllowModified):
                current_input = result.updated_input
                has_modifications = True
        if has_modifications:
            return PermissionResultAllowModified(updated_input=current_input)
        return PermissionResultAllow()

    return _composed


def _build_tool_filter_hooks(
    filter_cb: _ToolFilterCallback,
    events: Any = None,
) -> dict[str, list[HookMatcher]]:
    """Convert a can_use_tool filter callback into a PreToolUse hook.

    Hooks run before the permission mode check in the SDK evaluation chain,
    so they can intercept tools that permission_mode="default" would
    auto-approve (e.g. Read, Glob, Grep).
    """

    async def _hook(
        hook_input: HookInput,
        _tool_use_id: str | None,
        _context: HookContext,
    ) -> HookJSONOutput:
        t0 = time.time()
        tool_name: str = hook_input["tool_name"]  # type: ignore[typeddict-item]
        tool_input: dict[str, Any] = hook_input["tool_input"]  # type: ignore[typeddict-item]
        result = await filter_cb(tool_name, tool_input, None)
        dt_ms = int((time.time() - t0) * 1000)
        if isinstance(result, PermissionResultDeny):
            if events and dt_ms > 0:
                events.log_message(
                    "DEBUG", f"PreToolUse: {tool_name} filter={dt_ms}ms decision=deny"
                )
            deny: HookJSONOutput = {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": result.message,
                },
            }
            return deny
        if isinstance(result, PermissionResultAllowModified):
            if events and dt_ms > 0:
                events.log_message(
                    "DEBUG",
                    f"PreToolUse: {tool_name} filter={dt_ms}ms decision=allow_modified",
                )
            allow_modified: HookJSONOutput = {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "allow",
                    "updatedInput": result.updated_input,
                },
            }
            return allow_modified
        if events and dt_ms > 0:
            events.log_message("DEBUG", f"PreToolUse: {tool_name} filter={dt_ms}ms decision=allow")
        allow: HookJSONOutput = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
            },
        }
        return allow

    hook_cb: HookCallback = _hook
    return {"PreToolUse": [HookMatcher(matcher=None, hooks=[hook_cb])]}


def _build_post_tool_use_hook(
    events: Any,
) -> dict[str, list[HookMatcher]]:
    """Build a PostToolUse hook that emits tool results to the event system.

    Enables selftest logging of tool output for root cause analysis.
    The hook is observation-only — it never blocks or modifies tool results.
    """

    async def _hook(
        hook_input: HookInput,
        _tool_use_id: str | None,
        _context: HookContext,
    ) -> HookJSONOutput:
        t0 = time.time()
        tool_name: str = hook_input["tool_name"]  # type: ignore[typeddict-item]
        tool_input: dict[str, Any] = hook_input["tool_input"]  # type: ignore[typeddict-item]
        tool_response: Any = hook_input["tool_response"]  # type: ignore[typeddict-item]
        # Stringify the response for logging
        if isinstance(tool_response, str):
            response_str = tool_response
        else:
            try:
                response_str = json.dumps(tool_response, default=str)
            except (TypeError, ValueError):
                response_str = str(tool_response)
        events.tool_result(tool_name, tool_input, response_str)
        dt_ms = int((time.time() - t0) * 1000)
        if dt_ms > 0:
            events.log_message("DEBUG", f"PostToolUse: {tool_name} hook={dt_ms}ms")
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse"}}

    hook_cb: HookCallback = _hook
    return {"PostToolUse": [HookMatcher(matcher=None, hooks=[hook_cb])]}


class ManagedClient:
    """Wraps ClaudeSDKClient so connect/disconnect run in one owner task.

    The SDK's anyio cancel scopes bind to the task that calls connect().
    If disconnect() runs in a different task, anyio raises RuntimeError.
    This wrapper spawns a dedicated owner task that holds the cancel scope
    open for the client's entire lifetime. Other tasks interact with the
    client normally (query, streaming) — only connect/disconnect are
    task-sensitive.

    C++ analogy: shared_ptr where the destructor is guaranteed to run on
    the thread that called the constructor.
    """

    def __init__(self, client: ClaudeSDKClient) -> None:
        self._client = client
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self._error: BaseException | None = None

    async def connect(self) -> None:
        """Spawn owner task that calls real connect(). Returns when ready."""
        self._task = asyncio.create_task(self._owner())
        await self._ready.wait()
        if self._error:
            raise self._error

    async def _owner(self) -> None:
        """Single task that owns the entire cancel scope lifetime."""
        try:
            await self._client.connect()
            self._ready.set()
            await self._stop.wait()
        except BaseException as e:
            self._error = e
            self._ready.set()
        finally:
            # Best-effort disconnect; timeout avoids hang (SDK issue #378)
            with contextlib.suppress(asyncio.TimeoutError, BaseException):
                await asyncio.wait_for(self._client.disconnect(), timeout=10.0)

    async def disconnect(self) -> None:
        """Signal owner task to exit, wait for it to finish."""
        self._stop.set()
        if self._task:
            await self._task

    def __getattr__(self, name: str) -> Any:
        """Proxy all other attributes to the underlying SDK client."""
        return getattr(self._client, name)


async def _connect(config: AgentConfig) -> tuple[ManagedClient, Path | None]:
    """Create and connect a ClaudeSDKClient from config.

    Returns:
        (client, session_dir) — session_dir is the per-session config directory
        if config.config_dir_base is set, else None. Caller must clean up
        session_dir after disconnect via cleanup_session_config_dir().
    """
    config.events.log_message("DEBUG", "Creating Claude SDK client...")

    kwargs: dict[str, Any] = {
        "cwd": str(config.cwd or config.project_root),
        "permission_mode": config.permission_mode,
    }

    # System prompt selection:
    # 1. system_prompt_custom: full replacement — avoids gitStatus injection
    #    that exposes .epic/ paths. Used by explorer and librarian sessions.
    # 2. system_prompt_append: preset + appended text — keeps full preset
    #    but adds overrides (e.g., "use relative paths").
    # 3. Default: claude_code preset with gitStatus, CLAUDE.md, tool guidance.
    system_prompt: dict[str, str] | str
    if config.system_prompt_custom:
        system_prompt = config.system_prompt_custom
    else:
        system_prompt = {"type": "preset", "preset": "claude_code"}
        if config.system_prompt_append:
            system_prompt["append"] = config.system_prompt_append
    kwargs["system_prompt"] = system_prompt

    if config.model is not None:
        kwargs["model"] = config.model

    # --- Claude Agent SDK: tool permission model ---
    #
    # The SDK has three parameters that control tool access. They interact
    # in non-obvious ways and have caused multiple bugs (see BUG-1, BUG-2
    # in EPIC_RESEARCH_SELFTEST_ANALYSIS.md).
    #
    # 1. `tools` (list[str] | None)
    #    Controls which built-in tools EXIST for the agent.
    #    - None or omitted: all built-in tools available (Read, Write, Bash, ...)
    #    - []:              NO built-in tools available — this is the only way
    #                       to fully disable built-ins
    #    - ["Read", "Glob"]: only these built-ins available
    #
    # 2. `allowed_tools` (list[str] | None)
    #    Controls which tools are PRE-APPROVED (no permission prompt needed).
    #    Does NOT restrict which tools exist. An unlisted tool is still
    #    available — it just requires a permission prompt before use.
    #    Accepts both built-in names and qualified MCP tool names
    #    (e.g. "mcp__server__tool").
    #
    # 3. `permission_mode`
    #    - "default":           reads auto-approved, others prompt
    #    - "acceptEdits":       reads + edits auto-approved, others prompt
    #    - "bypassPermissions": ALL tools auto-approved, no prompts ever
    #
    # CRITICAL INTERACTION: `allowed_tools` + `bypassPermissions`
    #   When permission_mode="bypassPermissions", ALL tools are auto-approved
    #   regardless of allowed_tools. The allowed_tools list becomes meaningless.
    #   To actually restrict tool access, you MUST use `tools` (parameter 1).
    #
    # `can_use_tool` CALLBACK — DO NOT USE FOR PATH FILTERING:
    #   Under permission_mode="default", reads are auto-approved at the mode
    #   level BEFORE can_use_tool is consulted. Under "bypassPermissions",
    #   the callback is skipped entirely. Neither mode allows can_use_tool
    #   to filter reads.
    #
    # PRETOOLUSE HOOKS (what we use instead):
    #   Hooks run FIRST in the SDK permission chain — before deny rules,
    #   allow rules, permission mode, and can_use_tool. A PreToolUse hook
    #   can deny any tool call regardless of permission mode. Epic's
    #   can_use_tool filters are converted to hooks in _build_tool_filter_hooks().
    #
    # EMPTY LIST NOTE: resolve_tools(Tools.NONE) returns [] (empty list).
    #   MCP tool names are tracked separately (mcp_tool_names) to avoid
    #   mutating the resolved list. When resolved_tools is [], kwargs["tools"]
    #   is set to [] which disables all built-ins.
    #
    # MCP SERVERS:
    #   Tools from registered MCP servers are always available to the agent
    #   if the server is in `mcp_servers`. The `allowed_tools` list can
    #   pre-approve MCP tool names, but omitting them does not block access
    #   — they are still available (subject to permission_mode).
    #
    # RULE OF THUMB:
    #   To disable built-in tools: set tools=[]
    #   To restrict to specific built-ins: set tools=["Read", "Glob"]
    #   To grant MCP-only access: set tools=[] + mcp_servers={...}
    #   Path-level filtering uses PreToolUse hooks (see _build_tool_filter_hooks).
    # ---

    # Resolve Tools flags to SDK parameters.
    # resolved_tools contains only built-in tool names (Read, Glob, etc.)
    # MCP tool names are tracked separately to avoid conflating the two.
    resolved_tools = resolve_tools(config.tools)
    if config.exclude_builtins:
        resolved_tools = [t for t in resolved_tools if t not in config.exclude_builtins]
    mcp_servers = resolve_mcp_servers(config.tools) or {}
    mcp_tool_names: list[str] = []

    # Add document tools based on doc_scope (DocumentStoreReader or DocumentStoreWriter)
    if config.doc_scope is not None:
        from ..document_store import create_document_tool_server

        mcp_servers["documents"] = create_document_tool_server(config.doc_scope)
        mcp_tool_names.append(DOCUMENT_SEARCH_TOOL)
        mcp_tool_names.append(DOCUMENT_READ_TOOL)
        mcp_tool_names.append(DOCUMENT_READ_SECTION_TOOL)
        if isinstance(config.doc_scope, DocumentStoreWriter):
            mcp_tool_names.append(DOCUMENT_RECORD_TOOL)

    # Add submit_result tool for structured output capture (S3)
    if config.output_model:
        submit_server = _create_submit_tool_server(config.output_model)
        mcp_servers[_SUBMIT_SERVER_NAME] = submit_server
        mcp_tool_names.append(_SUBMIT_TOOL_QUALIFIED)

    # Set SDK tool parameters:
    # - kwargs["tools"] controls which built-in tools EXIST ([] = none)
    # - kwargs["allowed_tools"] pre-approves tools (no permission prompt)
    #
    # SDK convention: omitting "tools" (or None) means all built-ins available.
    # We confine that convention to this call site — resolve_tools() always
    # returns a concrete list (never None).
    #
    # When can_use_tool is set, we install it as a PreToolUse hook
    # instead of as a can_use_tool callback. Hooks run BEFORE the
    # permission mode check in the SDK evaluation chain:
    #   hooks → deny rules → allow rules → ask rules → mode → can_use_tool
    # Under permission_mode="default", reads are auto-approved at the mode
    # level, so can_use_tool is never invoked for Read/Glob/Grep. Hooks
    # are the only mechanism that can intercept reads before auto-approval.
    is_all_tools = config.tools == Tools.ALL
    if is_all_tools:
        # Omit kwargs["tools"] — SDK default grants all built-ins
        if mcp_tool_names:
            kwargs["allowed_tools"] = mcp_tool_names
    else:
        kwargs["tools"] = resolved_tools  # [] disables all built-ins
        kwargs["allowed_tools"] = resolved_tools + mcp_tool_names

    if mcp_servers:
        kwargs["mcp_servers"] = mcp_servers

    hooks: dict[str, list[HookMatcher]] = {}
    if config.can_use_tool is not None:
        hooks.update(_build_tool_filter_hooks(config.can_use_tool, config.events))
    hooks.update(_build_post_tool_use_hook(config.events))
    kwargs["hooks"] = hooks

    # Per-session config dir isolation: each session gets its own CLAUDE_CONFIG_DIR
    session_dir: Path | None = None
    env = dict(config.env) if config.env else {}
    if config.config_dir_base is not None:
        session_dir = create_session_config_dir(config.config_dir_base)
        env["CLAUDE_CONFIG_DIR"] = str(session_dir)
    if env:
        kwargs["env"] = env

    options = ClaudeAgentOptions(**kwargs)
    raw = ClaudeSDKClient(options=options)
    client = ManagedClient(raw)

    config.events.log_message("DEBUG", "Connecting to Claude Code...")
    connect_start = time.time()
    await client.connect()
    connect_ms = int((time.time() - connect_start) * 1000)
    config.events.log_message("DEBUG", f"Connected to Claude Code ({connect_ms}ms)")
    return client, session_dir


async def _disconnect(config: AgentConfig, client: ManagedClient) -> None:
    """Disconnect a ManagedClient (signals owner task to exit)."""
    config.events.log_message("DEBUG", "Disconnecting from Claude Code...")
    await client.disconnect()


def _create_submit_tool_server(model_cls: type[BaseModel]) -> Any:
    """Create an in-process MCP server with a submit_result tool.

    The tool's input schema matches the Pydantic model's JSON schema, so
    the primary model calls it directly with structured data.
    """
    schema = model_cls.model_json_schema()

    @tool(
        _SUBMIT_TOOL_NAME,
        "Submit your structured analysis result. You MUST call this tool with your findings.",
        schema,
    )
    async def submit_result(args: dict[str, Any]) -> dict[str, Any]:
        # Handler is a no-op; we capture the input from ToolUseBlock in the stream.
        return {}

    return create_sdk_mcp_server(
        name=_SUBMIT_SERVER_NAME,
        version="1.0.0",
        tools=[submit_result],
    )


async def _execute_with_metrics_tool_capture(
    client: ManagedClient,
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
            lambda: query_with_rate_limit_handling(client, config, prompt, tool_name),
            "query",
            config,
        )
    except (ClaudeSDKError, OSError, RuntimeError) as e:
        _handle_fatal_error(config, e, start_time)

    duration_ms = int((time.time() - start_time) * 1000)

    assert config.model is not None, "model must be set (query() requires it)"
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

    assert config.model is not None, "model must be set (query() requires it)"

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


@dataclass
class _SessionTiming:
    """Tracks per-turn timing state during a streaming session.

    Used by _stream_response_tool_capture to produce per-turn summaries (F),
    parallel batch logs (H), post-tool text metrics (I), and preceding text
    for rejection events (J).
    """

    turns: list[dict[str, Any]] = field(default_factory=list)
    last_event_time: float = 0.0
    # Parallel batch tracking (H)
    current_batch_tools: list[str] = field(default_factory=list)
    batch_start: float = 0.0
    # Post-tool text tracking (I)
    last_tool_time: float = 0.0
    post_tool_text_len: int = 0
    post_tool_start: float = 0.0
    has_seen_tool: bool = False


async def _stream_response_tool_capture(
    client: ManagedClient,
    config: AgentConfig,
    prompt: str,
    tool_name: str,
) -> tuple[str, dict[str, Any] | None, QueryMetrics]:
    """Stream response, capturing the input of a named tool call as structured output.

    When the model calls the tool matching tool_name, its input dict is
    captured. Only the first invocation is captured (subsequent calls ignored).

    Also tracks per-turn timing (F), parallel batch info (H), post-tool text (I),
    and preceding text for rejected tool calls (J).
    """
    full_result = ""
    captured: dict[str, Any] | None = None
    metrics = QueryMetrics()
    timing = _SessionTiming(last_event_time=time.time())

    await client.query(prompt)

    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            now = time.time()

            # Finalize previous batch if there was one (H)
            if timing.current_batch_tools:
                batch_wall_ms = int((now - timing.batch_start) * 1000)
                if len(timing.current_batch_tools) > 1:
                    config.events.log_message(
                        "INFO",
                        f"Parallel batch: {len(timing.current_batch_tools)} tools "
                        f"[{', '.join(timing.current_batch_tools)}] wall={batch_wall_ms}ms",
                    )
                timing.current_batch_tools = []

            # Compute think time since last event (F)
            think_ms = int((now - timing.last_event_time) * 1000)

            # Count tool blocks in this message for batch detection (H)
            tool_blocks_in_msg: list[str] = []

            for block in message.content:
                if isinstance(block, TextBlock):
                    full_result += block.text
                    config.events.stream_text(block.text)
                    # Track text for rejection context (J)
                    config.events.set_last_text(block.text)
                    # Track post-tool text (I)
                    if timing.has_seen_tool:
                        timing.post_tool_text_len += len(block.text)
                        if timing.post_tool_start == 0.0:
                            timing.post_tool_start = time.time()
                elif isinstance(block, ToolUseBlock):
                    config.events.stream_tool_use(block.name, block.input, "running")
                    # Reset post-tool text tracking (I) — new tool seen
                    timing.post_tool_text_len = 0
                    timing.post_tool_start = 0.0
                    timing.has_seen_tool = True
                    timing.last_tool_time = time.time()
                    # Clear preceding text after tool use processed (J)
                    config.events.set_last_text("")
                    # Batch tracking (H)
                    tool_blocks_in_msg.append(block.name)

                    if block.name == tool_name and captured is None:
                        # Unwrap {"input": {...}} or {"parameter": {...}} envelope if present
                        raw_input = block.input
                        if isinstance(raw_input, dict) and len(raw_input) == 1:
                            for envelope_key in ("input", "parameter"):
                                if envelope_key in raw_input and isinstance(
                                    raw_input[envelope_key], dict
                                ):
                                    captured = raw_input[envelope_key]
                                    break
                            else:
                                captured = raw_input
                        else:
                            captured = raw_input

            # Record turn timing (F)
            if tool_blocks_in_msg:
                timing.turns.append(
                    {
                        "think_ms": think_ms,
                        "tools": tool_blocks_in_msg,
                    }
                )
                # Start batch timer (H)
                timing.current_batch_tools = tool_blocks_in_msg
                timing.batch_start = time.time()

            timing.last_event_time = time.time()

        elif isinstance(message, ResultMessage):
            _accumulate_metrics(message, metrics)

    # Emit per-turn summary (F)
    if timing.turns:
        parts = []
        for t in timing.turns:
            tools_str = "+".join(t["tools"])
            parts.append(f"{tools_str}(think={t['think_ms']}ms)")
        config.events.log_message("INFO", f"Turn timing: {', '.join(parts)}")

    # Emit post-tool text metric (I)
    if timing.post_tool_text_len > 0 and timing.post_tool_start > 0:
        post_ms = int((time.time() - timing.post_tool_start) * 1000)
        est_tokens = timing.post_tool_text_len // 4
        config.events.log_message("INFO", f"Post-tool text: ~{est_tokens} tokens in {post_ms}ms")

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

    Retries on transient connection failures (timeouts, 503s, overloaded).
    Does not retry on permanent failures (invalid request, auth errors).
    Rate limits are handled separately by query_with_rate_limit_handling().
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
