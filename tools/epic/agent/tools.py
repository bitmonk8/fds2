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

    Granular execution flags:
        BASH = 4   — shell commands only
        TASK = 16  — sub-agent delegation only
        EXECUTE = BASH | TASK  — backward-compatible composite

    Convenience combinations:
        EXPLORE = READ | EXECUTE | WEB
        MODIFY = READ | WRITE
        ALL = READ | WRITE | EXECUTE | WEB

    Document access is controlled via doc_scope parameter on query(), not flags.
    """

    NONE = 0
    READ = 1  # Read, Glob, Grep, LSP
    WRITE = 2  # Edit, Write (implies READ at resolution time)
    BASH = 4  # Bash
    WEB = 8  # WebSearch, WebFetch, Perplexity MCP
    TASK = 16  # Task

    # Composite flags
    EXECUTE = BASH | TASK  # Backward-compatible: Bash + Task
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
    Tools.BASH: ["Bash"],
    Tools.TASK: ["Task"],
    Tools.WEB: ["WebSearch", "WebFetch", "mcp__perplexity-ask__perplexity_ask"],
}

# Document tool names (added via doc_scope, not Tools flags)
DOCUMENT_SEARCH_TOOL = "mcp__documents__search_project_information"
DOCUMENT_RECORD_TOOL = "mcp__documents__record_project_information"
DOCUMENT_READ_TOOL = "mcp__documents__read_project_document"
DOCUMENT_READ_SECTION_TOOL = "mcp__documents__read_project_document_section"


def resolve_tools(flags: Tools) -> list[str]:
    """Convert Tools flags to an explicit tool name list.

    Always returns a concrete list — never None. The None-means-all SDK
    convention is confined to the SDK call site in agent.py:_connect().

    Returns:
        List of tool names. Empty list for NONE, full list for ALL.
    """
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
