"""Session log isolation for epic agents.

Creates an isolated Claude config directory to prevent epic-spawned agents
from polluting the user's personal session history at ~/.claude/.

See EPIC_AGENT_CONFIG.md for design rationale.
"""

from __future__ import annotations

import itertools
import json
import shutil
from pathlib import Path

_session_counter = itertools.count(1)


def setup_epic_config_dir(epic_config_dir: Path) -> Path:
    """Create an isolated Claude config directory for epic agents.

    Copies MCP server configuration and OAuth credentials from user's config.
    Call once at epic startup before spawning agents.

    Args:
        epic_config_dir: Directory to create (e.g., <project>/.epic/local/claudeconfig/)

    Returns:
        The epic_config_dir path (for convenience)
    """
    epic_config_dir.mkdir(parents=True, exist_ok=True)

    # Sweep leftover sessions dir from a previous run
    sessions_dir = epic_config_dir / "sessions"
    if sessions_dir.exists():
        shutil.rmtree(sessions_dir, ignore_errors=True)

    # Copy MCP servers from ~/.claude.json
    user_claude_json = Path.home() / ".claude.json"
    epic_claude_json = epic_config_dir / ".claude.json"
    mcp_servers: dict[str, object] = {}
    if user_claude_json.exists():
        try:
            config = json.loads(user_claude_json.read_text(encoding="utf-8"))
            if isinstance(config, dict):
                mcp_servers = config.get("mcpServers", {})
        except (json.JSONDecodeError, OSError):
            pass  # Continue without MCP servers

    epic_claude_json.write_text(json.dumps({"mcpServers": mcp_servers}, indent=2))

    # Copy OAuth credentials from ~/.claude/.credentials.json
    user_credentials = Path.home() / ".claude" / ".credentials.json"
    epic_credentials = epic_config_dir / ".credentials.json"
    if user_credentials.exists():
        shutil.copy2(user_credentials, epic_credentials)

    return epic_config_dir


def create_session_config_dir(base: Path, session_id: str | None = None) -> Path:
    """Create an isolated config dir for a single agent session.

    Copies .claude.json and .credentials.json from the base config dir.
    Each session gets its own directory under base/sessions/<id>/.

    Args:
        base: Base config directory (e.g., .epic/local/claudeconfig/)
        session_id: Optional session identifier. Auto-generated if None.

    Returns:
        Path to the session-specific config directory.
    """
    if session_id is None:
        session_id = f"{next(_session_counter):03d}"
    session_dir = base / "sessions" / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    for filename in (".claude.json", ".credentials.json"):
        src = base / filename
        if src.exists():
            shutil.copy2(src, session_dir / filename)

    return session_dir


def cleanup_session_config_dir(session_dir: Path) -> None:
    """Remove a session config directory.

    Safe to call if the directory doesn't exist or cleanup fails.
    """
    shutil.rmtree(session_dir, ignore_errors=True)
