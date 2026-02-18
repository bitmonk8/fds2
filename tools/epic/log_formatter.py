"""Shared log formatting functions for emitters.

Provides consistent formatting of tool inputs and structured outputs
for both SelfTestEmitter (plain text) and LoggingEmitter (markdown).
"""

from __future__ import annotations

import json
from typing import Any


def format_tool_input(tool_name: str, tool_input: dict[str, Any]) -> str:
    """Format tool invocation details for logging.

    Returns a human-readable string showing tool name and relevant inputs.
    For file operations, shows the path. For commands, shows the command.
    For other tools, shows a JSON representation of inputs.
    """
    if tool_name == "Read":
        path = tool_input.get("file_path", "?")
        offset = tool_input.get("offset")
        limit = tool_input.get("limit")
        extras = []
        if offset:
            extras.append(f"offset={offset}")
        if limit:
            extras.append(f"limit={limit}")
        suffix = f" ({', '.join(extras)})" if extras else ""
        return f"Read {path}{suffix}"

    elif tool_name == "Edit":
        path = tool_input.get("file_path", "?")
        old_str = tool_input.get("old_string", "")
        new_str = tool_input.get("new_string", "")
        old_preview = _truncate(old_str, 50)
        new_preview = _truncate(new_str, 50)
        return f"Edit {path}: {old_preview!r} → {new_preview!r}"

    elif tool_name == "Write":
        path = tool_input.get("file_path", "?")
        content = tool_input.get("content", "")
        content_len = len(content)
        return f"Write {path} ({content_len} chars)"

    elif tool_name == "Bash":
        cmd = tool_input.get("command", "?")
        return f"Bash: {cmd}"

    elif tool_name == "Glob":
        pattern = tool_input.get("pattern", "?")
        path = tool_input.get("path", "")
        if path:
            return f"Glob: {pattern} in {path}"
        return f"Glob: {pattern}"

    elif tool_name == "Grep":
        pattern = tool_input.get("pattern", "?")
        path = tool_input.get("path", "")
        glob = tool_input.get("glob", "")
        extras = []
        if path:
            extras.append(f"in {path}")
        if glob:
            extras.append(f"glob={glob}")
        suffix = f" ({', '.join(extras)})" if extras else ""
        return f"Grep: {pattern}{suffix}"

    elif tool_name == "StructuredOutput":
        try:
            json_str = json.dumps(tool_input)
            preview = _truncate(json_str, 200)
        except Exception:
            preview = _truncate(str(tool_input), 200)
        return f"StructuredOutput: {preview}"

    elif tool_name.startswith("mcp__"):
        # MCP tool - show tool name and condensed input
        try:
            json_str = json.dumps(tool_input)
            preview = _truncate(json_str, 100)
        except Exception:
            preview = _truncate(str(tool_input), 100)
        return f"{tool_name}: {preview}"

    else:
        # Unknown tool - show name and JSON input
        try:
            json_str = json.dumps(tool_input)
            preview = _truncate(json_str, 100)
        except Exception:
            preview = _truncate(str(tool_input), 100)
        return f"{tool_name}: {preview}"


def format_structured_output_text(output_type: str, data: dict[str, Any]) -> str:
    """Format structured output as plain text for SelfTestEmitter.

    Returns a multi-line string with key-value pairs.
    """
    lines = [f"Type: {output_type}"]

    if output_type == "findings":
        if "summary" in data:
            lines.append(f"Summary: {data['summary']}")
        if "details" in data:
            lines.append(f"Details: {_truncate(str(data['details']), 500)}")
        if "implications" in data:
            lines.append(f"Implications: {_truncate(str(data['implications']), 300)}")

    elif output_type == "design":
        if "approach" in data:
            lines.append(f"Approach: {_truncate(str(data['approach']), 500)}")
        if "rationale" in data:
            lines.append(f"Rationale: {_truncate(str(data['rationale']), 300)}")

    elif output_type == "analysis":
        if "files_to_modify" in data:
            files = data["files_to_modify"]
            lines.append(f"Files to modify: {files}")
        if "changes" in data:
            changes = data["changes"]
            lines.append(f"Changes: {changes}")
        if "approach_strategy" in data:
            strategy = data["approach_strategy"]
            lines.append(f"Approach strategy: {strategy}")

    else:
        # Generic fallback - show all keys with truncated values
        for key, value in data.items():
            if isinstance(value, list):
                lines.append(f"{key}: {value}")
            elif isinstance(value, dict):
                lines.append(f"{key}: {_truncate(json.dumps(value), 200)}")
            else:
                lines.append(f"{key}: {_truncate(str(value), 200)}")

    return "\n".join(lines)


def format_structured_output_markdown(output_type: str, data: dict[str, Any]) -> str:
    """Format structured output as markdown for LoggingEmitter.

    Each output type has its own formatting logic to produce readable markdown.
    """
    if output_type == "findings":
        summary = data.get("summary", "")
        details = data.get("details", "")
        implications = data.get("implications", "")
        return (
            f"## Summary\n{summary}\n\n## Details\n{details}\n\n## Implications\n{implications}\n"
        )

    elif output_type == "design":
        approach = data.get("approach", "")
        rationale = data.get("rationale", "")
        tasks = data.get("tasks")
        risks = data.get("risks")
        parts = [f"## Approach\n{approach}", f"\n## Rationale\n{rationale}"]
        if tasks:
            parts.append(f"\n## Tasks\n{tasks}")
        if risks:
            parts.append(f"\n## Risks\n{risks}")
        return "\n".join(parts) + "\n"

    elif output_type == "analysis":
        files = data.get("files_to_modify", [])
        changes = data.get("changes", [])
        order = data.get("order_of_operations", [])
        edge_cases = data.get("edge_cases", [])
        req_mapping = data.get("requirement_mapping", "")
        scope_findings = data.get("scope_findings")

        sections = [
            "## Files to Modify",
            "\n".join(f"- {f}" for f in files),
            "\n## Changes",
            "\n".join(f"- {c}" for c in changes),
            "\n## Order of Operations",
            "\n".join(f"{i + 1}. {step}" for i, step in enumerate(order)),
            "\n## Edge Cases",
            "\n".join(f"- {e}" for e in edge_cases),
            "\n## Requirement Mapping",
            req_mapping,
        ]
        if scope_findings:
            sections.extend(["\n## Scope Findings", scope_findings])
        return "\n".join(sections) + "\n"

    else:
        # Fallback: format as key-value pairs
        lines = [f"## {output_type.title()} Output"]
        for key, value in data.items():
            if isinstance(value, list):
                lines.append(f"\n### {key.replace('_', ' ').title()}")
                for item in value:
                    lines.append(f"- {item}")
            else:
                lines.append(f"\n**{key.replace('_', ' ').title()}**: {value}")
        return "\n".join(lines) + "\n"


def format_tool_result(tool_name: str, tool_response: str) -> str:
    """Format tool result for logging.

    Truncates large results to keep logs manageable. File content and
    grep results can be very large — limit to first 2000 chars.
    """
    max_len = 2000
    if not tool_response:
        return f"{tool_name} → (empty)"
    truncated = _truncate(tool_response, max_len)
    return f"{tool_name} →\n{truncated}"


def _truncate(text: str, max_len: int) -> str:
    """Truncate text with ellipsis if over max length."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."
