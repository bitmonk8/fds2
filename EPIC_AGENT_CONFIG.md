# Epic Agent Configuration: Session Log Isolation

## Problem

When running the epic tool, multiple Claude Agent SDK agents are spawned. Each agent creates session logs in `~/.claude/`—the same location used by the user's own Claude Code sessions.

This causes:
- Pollution of the user's conversation history
- Difficulty distinguishing personal sessions from epic-spawned sessions
- Session logs growing excessively (related: issue #18682 reports 4+ GB logs from subagent activity)

## Environment

- **Claude Code CLI:** 2.1.17
- **Claude Agent SDK:** 0.1.18 (package: `claude-agent-sdk`, formerly `claude-code-sdk`)

## Research Findings

### CLAUDE_CONFIG_DIR Behavior (Verified)

Per [GitHub issue #3833](https://github.com/anthropics/claude-code/issues/3833) and [official docs](https://code.claude.com/docs/en/settings):

| What | Behavior with CLAUDE_CONFIG_DIR |
|------|--------------------------------|
| Session logs | ✅ Redirected to `$CLAUDE_CONFIG_DIR/projects/` |
| `.claude.json` | ✅ Redirected to `$CLAUDE_CONFIG_DIR/.claude.json` (v2.0.42+) |
| `.credentials.json` | ✅ Redirected to `$CLAUDE_CONFIG_DIR/.credentials.json` |
| `settings.json` | ✅ Redirected to `$CLAUDE_CONFIG_DIR/settings.json` |
| Local `.claude/settings.local.json` | ❌ Still created in workspace |

**Conclusion:** `CLAUDE_CONFIG_DIR` is sufficient for session isolation on current versions.

### Authentication

OAuth tokens stored in `~/.claude/.credentials.json`. When using `CLAUDE_CONFIG_DIR`, this file must exist at `$CLAUDE_CONFIG_DIR/.credentials.json` for OAuth to work.

**Options:**
1. Copy `~/.claude/.credentials.json` to epic's config dir
2. Symlink the credentials file
3. Use `ANTHROPIC_API_KEY` env var (bypasses OAuth, not currently used)

### MCP Server Configuration

The SDK supports two approaches:

1. **File-based:** Point to a config file via `mcp_servers` option (str or Path)
2. **Inline dict:** Pass MCP server configs directly in `mcp_servers` option

```python
# Option 1: File path
options = ClaudeAgentOptions(
    mcp_servers="/path/to/mcp-config.json"
)

# Option 2: Inline (requires McpServerConfig TypedDict)
options = ClaudeAgentOptions(
    mcp_servers={
        "perplexity-ask": {
            "command": "npx.cmd",
            "args": ["-y", "server-perplexity-ask"],
            "env": {"PERPLEXITY_API_KEY": "..."}
        }
    }
)
```

## ClaudeAgentOptions (SDK v0.1.18)

Per `claude_agent_sdk/types.py`:

| Option | Type | Description |
|--------|------|-------------|
| `tools` | `list[str] \| ToolsPreset \| None` | Tools preset |
| `allowed_tools` | `list[str]` | Permitted tools |
| `disallowed_tools` | `list[str]` | Blocked tools |
| `system_prompt` | `str \| SystemPromptPreset \| None` | Custom system prompt |
| `mcp_servers` | `dict \| str \| Path` | MCP servers (inline or file path) |
| `permission_mode` | `PermissionMode \| None` | Permission handling |
| `continue_conversation` | `bool` | Continue previous conversation |
| `resume` | `str \| None` | Resume session ID |
| `fork_session` | `bool` | Fork to new session ID when resuming |
| `max_turns` | `int \| None` | Max conversation turns |
| `max_budget_usd` | `float \| None` | Spending limit |
| `model` | `str \| None` | Model selection |
| `fallback_model` | `str \| None` | Fallback model |
| `cli_path` | `str \| Path \| None` | Custom CLI binary path |
| `cwd` | `str \| Path \| None` | Working directory |
| `settings` | `str \| None` | Settings file path |
| `add_dirs` | `list[str \| Path]` | Additional directories |
| `env` | `dict[str, str]` | Environment variables |
| `extra_args` | `dict[str, str \| None]` | Arbitrary CLI flags |
| `can_use_tool` | callback | Tool permission callback |
| `hooks` | `dict[HookEvent, list[HookMatcher]]` | Hook configurations |
| `agents` | `dict[str, AgentDefinition] \| None` | Custom agent definitions |

## Implementation

Implemented in `tools/epic/agent/config_dir.py`. Session isolation is set up automatically at epic startup.

**Key files:**
- `agent/config_dir.py` - `setup_epic_config_dir()` function
- `agent/config.py` - `AgentConfig.env` field for environment variables
- `agent/factory.py` - `config_dir` parameter propagates `CLAUDE_CONFIG_DIR`
- `agent/agent.py` - Passes `env` to `ClaudeAgentOptions`
- `epic.py` - Calls setup at startup

**Behavior:**
1. At epic startup, creates `<project>/.epic/local/claudeconfig/`
2. Copies MCP servers from `~/.claude.json`
3. Copies OAuth credentials from `~/.claude/.credentials.json`
4. All spawned agents use `CLAUDE_CONFIG_DIR` pointing to this directory

## Resolved Questions

| Question | Resolution |
|----------|------------|
| Does `CLAUDE_CONFIG_DIR` redirect session logs? | Yes, to `$CLAUDE_CONFIG_DIR/projects/` |
| Does `CLAUDE_CONFIG_DIR` redirect `.claude.json`? | Yes, on v2.0.42+ (current: 2.1.17) |
| Where are OAuth tokens stored? | `~/.claude/.credentials.json`, respects `CLAUDE_CONFIG_DIR` |
| Can MCP servers be passed inline? | Yes, via `mcp_servers` dict option |
| SDK package name? | `claude-agent-sdk` (current), `claude-code-sdk` (deprecated) |
| Credentials refresh during epic run? | Not a concern in practice; defer if it becomes one |
| Symlink vs copy for credentials? | Copy (symlinks unreliable on Windows) |
| Local `settings.local.json` in workspace? | Desirable and expected behavior |

## Configuration Summary

- **Location:** `<project>/.epic/local/claudeconfig/` (gitignored via `.epic/local/`)
- **Files copied:** `.claude.json` (MCP servers), `.credentials.json` (OAuth)
- **Refresh:** Once at epic startup

## References

- [Claude Code Settings](https://code.claude.com/docs/en/settings)
- [GitHub: claude-code-sdk-python](https://github.com/anthropics/claude-code-sdk-python)
- [Issue #3833: CLAUDE_CONFIG_DIR behavior](https://github.com/anthropics/claude-code/issues/3833)
- [Issue #18682: Subagent log bloat](https://github.com/anthropics/claude-code/issues/18682)
- [Issue #19244: Per-workspace data isolation](https://github.com/anthropics/claude-code/issues/19244)
