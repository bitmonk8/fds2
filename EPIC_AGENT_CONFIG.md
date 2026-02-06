# Epic Agent Configuration: Session Log Isolation

## Problem

When running the epic tool, multiple Claude Agent SDK agents are spawned. Each agent creates session logs in `~/.claude/`—the same location used by the user's own Claude Code sessions.

This causes:
- Pollution of the user's conversation history
- Difficulty distinguishing personal sessions from epic-spawned sessions
- Session logs growing excessively (related: issue #18682 reports 4+ GB logs from subagent activity)

## Known Workaround

Set `CLAUDE_CONFIG_DIR` environment variable via `ClaudeAgentOptions.env`:

```python
options = ClaudeAgentOptions(
    env={
        "CLAUDE_CONFIG_DIR": "/path/to/epic/sessions"
    }
)
```

This redirects Claude's configuration and session logs to a separate directory.

**Note:** The `env` option is not documented in official SDK docs, but `CLAUDE_CONFIG_DIR` is a known environment variable that Claude respects.

## User MCP Configuration Location

MCP servers are configured in `~/.claude.json` (note: `.claude.json` in home, not inside `.claude/`):

```json
"mcpServers": {
  "perplexity-ask": {
    "command": "npx.cmd",
    "args": ["-y", "server-perplexity-ask"],
    "env": {
      "PERPLEXITY_API_KEY": "pplx-..."
    }
  }
}
```

Key observations:
- API key is embedded in the `env` field within the MCP server config
- Not stored as a standalone environment variable
- Configuration file also contains project-specific settings, usage stats, etc.

## New Problems Introduced

Setting a custom `CLAUDE_CONFIG_DIR` isolates the agent from the user's configuration:

1. **MCP server configurations lost** - Epic requires Perplexity MCP access for research tasks. User's MCP servers defined in `~/.claude.json` won't be available.

2. **User settings lost** - Any custom settings the user has configured won't apply to epic agents.

3. **Credential/auth issues** - Authentication state may be stored in the config directory.

## ClaudeAgentOptions Available

Per official documentation, `ClaudeAgentOptions` supports:

- `cli_path` - Custom path to Claude Code CLI binary
- `mcp_servers` - Dictionary of MCP servers (can define inline)
- `system_prompt` - Custom system prompt or preset
- `setting_sources` - Sources for loading settings (e.g., `["project"]` for CLAUDE.md)
- `allowed_tools` - Array of permitted tools

The `env` option is used in practice but not officially documented.

## Proposed Solution

Create a minimal config file with MCP servers in epic's isolated config directory.

At epic startup:
1. Read `~/.claude.json` and extract `mcpServers`
2. Create a minimal `.claude.json` in epic's config directory with just `mcpServers`
3. Set `CLAUDE_CONFIG_DIR` environment variable for spawned agents

```python
import json
from pathlib import Path

def setup_epic_config_dir(epic_config_dir: Path) -> Path:
    """
    Create an isolated Claude config directory for epic agents.
    Copies MCP server configuration from user's ~/.claude.json.
    """
    user_config = Path.home() / ".claude.json"
    if user_config.exists():
        config = json.loads(user_config.read_text())
        mcp_servers = config.get("mcpServers", {})
    else:
        mcp_servers = {}

    epic_config_dir.mkdir(parents=True, exist_ok=True)
    epic_claude_json = epic_config_dir / ".claude.json"
    epic_claude_json.write_text(json.dumps({"mcpServers": mcp_servers}, indent=2))

    return epic_config_dir
```

Usage in agent creation:

```python
project_root = Path("/path/to/project")
epic_config_dir = setup_epic_config_dir(project_root / ".epic" / "local" / "claudeconfig")

options = ClaudeAgentOptions(
    env={"CLAUDE_CONFIG_DIR": str(epic_config_dir)},
    # ... other options
)
```

**Benefits:**
- Full session isolation (logs don't pollute user's history)
- Inherits user's MCP config (including Perplexity)
- API keys remain in user's home directory, not in epic code
- Extensible to copy other settings if needed later

**Configuration:**
- **Location:** `<project>/.epic/local/claudeconfig/` (gitignored via `.epic/local/`)
- **Refresh:** Once at epic startup; changes to user's MCP config require epic restart

## References

- [Claude Agent SDK Python docs](https://platform.claude.com/docs/en/agent-sdk/python)
- [GitHub: claude-agent-sdk-python](https://github.com/anthropics/claude-agent-sdk-python)
- [Issue #84: Add CLAUDE_HOME for session storage](https://github.com/anthropics/claude-agent-sdk-typescript/issues/84)
- [Issue #18682: Subagent log bloat](https://github.com/anthropics/claude-code/issues/18682)
- [Issue #19244: Per-workspace data isolation](https://github.com/anthropics/claude-code/issues/19244)
