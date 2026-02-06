"""Session log isolation for epic agents.

Creates an isolated Claude config directory to prevent epic-spawned agents
from polluting the user's personal session history at ~/.claude/.

See EPIC_AGENT_CONFIG.md for design rationale.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path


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
