"""Type-safe tool access flags for agent queries.

Replaces the error-prone `allowed_tools: list[str] | None` pattern where
None means "all tools" — a dangerous default that silently grants full
tool access when the parameter is omitted.

The Tools IntFlag defaults to NONE, making omission safe by default.
"""

from __future__ import annotations

from enum import IntFlag
from typing import Any


class Tools(IntFlag):
    """Tool access flags for agent queries.

    Combine with | for multiple capabilities:
        tools=Tools.READ | Tools.WEB

    Convenience combinations (module-level constants):
        EXPLORE = READ | EXECUTE | WEB
        MODIFY = READ | WRITE
        ALL = READ | WRITE | EXECUTE | WEB

    Document access is controlled via doc_scope parameter on query(), not flags.
    """

    NONE = 0
    READ = 1  # Read, Glob, Grep, LSP
    WRITE = 2  # Edit, Write (implies READ at resolution time)
    EXECUTE = 4  # Bash, Task
    WEB = 8  # WebSearch, WebFetch, Perplexity MCP

    EXPLORE = READ | EXECUTE | WEB
    MODIFY = READ | WRITE
    ALL = READ | WRITE | EXECUTE | WEB


# Perplexity MCP server configuration — auto-added when WEB flag is set
PERPLEXITY_MCP: dict[str, dict[str, object]] = {
    "perplexity-ask": {
        "command": "npx",
        "args": ["-y", "@perplexity-ai/mcp-server"],
    }
}

# Map from Tools flags to tool name lists
_TOOL_MAP: dict[Tools, list[str]] = {
    Tools.READ: ["Read", "Glob", "Grep", "LSP"],
    Tools.WRITE: ["Edit", "Write"],
    Tools.EXECUTE: ["Bash", "Task"],
    Tools.WEB: ["WebSearch", "WebFetch", "mcp__perplexity-ask__perplexity_ask"],
}

# Document tool names (added via doc_scope, not Tools flags)
DOCUMENT_SEARCH_TOOL = "mcp__documents__search_project_information"
DOCUMENT_RECORD_TOOL = "mcp__documents__record_project_information"


def resolve_tools(flags: Tools) -> list[str] | None:
    """Convert Tools flags to a tool name list for the SDK.

    Returns:
        List of tool names, or None if ALL flags are set (all tools).
        Empty list if NONE.
    """
    if flags == Tools.ALL:
        return None  # SDK interprets None as "all tools"

    # WRITE implies READ
    if flags & Tools.WRITE:
        flags = flags | Tools.READ

    names: list[str] = []
    for flag, tool_names in _TOOL_MAP.items():
        if flags & flag:
            names.extend(tool_names)
    return names


def resolve_mcp_servers(flags: Tools) -> dict[str, Any] | None:
    """Return MCP server configs based on tool flags.

    WEB flag adds Perplexity. Document tools are added via doc_scope parameter.
    """
    servers: dict[str, Any] = {}
    if flags & Tools.WEB:
        servers.update(PERPLEXITY_MCP)
    return servers or None
