# Epic Tool

Python orchestration tool for large tasks using Claude Code.

**See `tools/epic/README.md`** for comprehensive documentation on usage, purpose, and features.

## Checking Code Quality

When modifying epic source files, run these checks before committing:

```bash
please build          # Runs Ruff format, Ruff check, Mypy, then C++ build
```

Or run checks individually:

```bash
please ruff           # Format and lint (modifies files)
please ruff --check   # Check only, no modifications
please ruff --fix     # Auto-fix lint issues where possible
please mypy           # Type check
please mypy --strict  # Type check with strict mode
```

## Testing

```bash
please test           # Run all tests (pytest + C++ doctest)
please test pytest    # Run pytest only
please test -v        # Verbose output
please test --list    # List available test suites
```

Tests are located in `tools/epic/tests/`. Add new tests as `test_*.py` files.

**Self-test** (requires API keys, makes real agent calls):

```bash
epic --selftest       # Tests structured output extraction for all models (haiku, sonnet, opus) × (two-query, single-query)
```

This verifies that the agent query pipeline works end-to-end. Runs 6 minimal queries and reports PASS/FAIL per combination. Use after changing `agent/agent.py`, `agent/factory.py`, or extraction logic.

**Test code quality**: Test code follows the same Ruff and Mypy rules as production code. No relaxed settings for tests.

**Test constraints**: Tests must not:
- Run actual AI agents (use stubs/mocks)
- Test the TUI
- Have permanent side effects (use tmp_path fixtures)

## Configuration

- **Ruff**: `tools/epic/pyproject.toml` under `[tool.ruff]`
- **Mypy**: `tools/epic/pyproject.toml` under `[tool.mypy]`
- **Pytest**: `tools/epic/pyproject.toml` under `[tool.pytest.ini_options]`

## Type Annotations

Mypy is configured with moderate strictness. Key rules:
- Functions inside untyped code are still checked (`check_untyped_defs`)
- Returning `Any` triggers warnings (`warn_return_any`)
- Implicit `Optional` is disallowed (`no_implicit_optional`)

When adding new code, prefer explicit type annotations. Use runtime checks for None values rather than silencing type errors.

## Singleton-like Types (MANDATORY)

The following types MUST only be instantiated in `epic.py:main()`:
- `AgentMetrics` - accumulates token usage across the entire session
- `AgentEvents` - forwards agent events to the TUI/logging
- `AgentConfigFactory` - creates agent configs with shared metrics and events
- `EpicState` - the task tree and session state

**The only exception is test code**, which may create its own instances for isolation.

This is a mandatory architectural constraint, not a recommendation. Rationale:
- Prevents metrics from being lost when multiple instances accumulate separately
- Ensures consistent event forwarding throughout the session
- Avoids double-counting tokens across pre-TUI and TUI phases

All other modules must receive these as parameters (dependency injection). If you need to make agent queries, accept `AgentConfigFactory` as a parameter and call `query(config_factory, ...)` from `epic.agent`.

For `EpicState`:
- Resume mode: load via `load_state()` in main()
- New run mode: create with placeholder values in main(), orchestrator populates task tree and branch
