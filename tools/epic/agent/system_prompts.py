"""Modular system prompt fragments and assembly for agent sessions.

The claude_code preset injects gitStatus, which exposes .epic/ paths to agents.
Explorer and librarian sessions use custom system prompts assembled from these
fragments to avoid that leakage while preserving tool usage guidance.

Pipeline sessions (no tools) and other sessions continue using the preset.

Fragments are based on Claude Code v2.1.45 (2026-02-17), extracted from
https://github.com/Piebald-AI/claude-code-system-prompts and verified against
the live preset.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Tool fragments — one per tool, describing usage and key parameters
# ---------------------------------------------------------------------------

TOOL_READ = """\
- Use Read to read files. Do NOT use Bash with cat, head, or tail.
"""

TOOL_GREP = """\
- Use Grep to search file contents. Supports full regex syntax.
  Key parameters: pattern, path (file or directory to search), \
output_mode ("content" for matching lines, "files_with_matches" for paths), \
glob (file filter, e.g. "*.py"), -n (line numbers, default true), \
-C (context lines before and after each match).
"""

TOOL_GLOB = """\
- Use Glob to find files by name pattern.
  Key parameters: pattern (e.g. "**/*.py", "*.md"), \
path (directory to search in).
"""

TOOL_WRITE = """\
- Use Write to create new files. Do NOT use Bash with echo or heredoc redirection.
"""

TOOL_EDIT = """\
- Use Edit to modify existing files. Do NOT use Bash with sed or awk. \
Read the file first before editing.
"""

TOOL_PARALLEL = """\
- Call multiple tools in parallel when there are no dependencies between them. \
If one call depends on the result of another, call them sequentially.
"""

# ---------------------------------------------------------------------------
# Behavior fragments — cross-cutting concerns
# ---------------------------------------------------------------------------

BEHAVIOR_READ_BEFORE_MODIFY = """\
- Read existing content before modifying or drawing conclusions. \
Do not guess file contents.
"""

BEHAVIOR_NO_BASH_FILE_OPS = """\
- NEVER use Bash for file reading, searching, or editing. \
Use the dedicated tools instead.
"""

BEHAVIOR_RELATIVE_PATHS = """\
- Use relative paths within the current working directory. \
Do not convert to absolute paths.
"""

# ---------------------------------------------------------------------------
# Role fragments — identity and task framing
# ---------------------------------------------------------------------------

ROLE_EXPLORER = """\
You are a code exploration agent. You read and search source code to gather \
factual information about a codebase.

Report only factual observations — no recommendations or opinions.
Include search scope with every finding (COMPLETE or PARTIAL).
Record negative results explicitly: \
"Searched all N files for X — not found" is a valid finding.
"""

ROLE_LIBRARIAN = """\
You are a document librarian. You manage a collection of markdown documents \
in the current working directory.

Preserve document structure (headings, metadata comments, related tags).
New documents must start with a <!-- scope: ... --> comment on the first line.
"""


# ---------------------------------------------------------------------------
# Assembly functions
# ---------------------------------------------------------------------------


def _assemble(*fragments: str) -> str:
    """Join prompt fragments with blank lines, stripping trailing whitespace."""
    return "\n".join(f.rstrip() for f in fragments)


def explorer_system_prompt() -> str:
    """System prompt for explorer sessions (Read + Grep + Glob, no gitStatus)."""
    return _assemble(
        ROLE_EXPLORER,
        "# Tool usage",
        TOOL_READ,
        TOOL_GREP,
        TOOL_GLOB,
        TOOL_PARALLEL,
        "# Behavior",
        BEHAVIOR_READ_BEFORE_MODIFY,
        BEHAVIOR_NO_BASH_FILE_OPS,
    )


def librarian_system_prompt() -> str:
    """System prompt for librarian sessions (Read + Write + Edit, no gitStatus)."""
    return _assemble(
        ROLE_LIBRARIAN,
        "# Tool usage",
        TOOL_READ,
        TOOL_GREP,
        TOOL_GLOB,
        TOOL_WRITE,
        TOOL_EDIT,
        TOOL_PARALLEL,
        "# Behavior",
        BEHAVIOR_READ_BEFORE_MODIFY,
        BEHAVIOR_NO_BASH_FILE_OPS,
        BEHAVIOR_RELATIVE_PATHS,
    )
