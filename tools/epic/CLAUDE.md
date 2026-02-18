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

Epic has three testing approaches:

### 1. Unit Tests (`please test`)

Standalone tests using pytest. No actual AI agents or TUI.

```bash
please test           # Run all tests (pytest + C++ doctest)
please test pytest    # Run pytest only
please test -v        # Verbose output
please test --list    # List available test suites
```

Tests are located in `tools/epic/tests/`. Add new tests as `test_*.py` files.

**Constraints** - unit tests must not:
- Run actual AI agents (use stubs/mocks)
- Test the TUI
- Have permanent side effects (use tmp_path fixtures)

**Code quality**: Test code follows the same Ruff and Mypy rules as production code. No relaxed settings for tests.

### 2. Self Tests (`./epic --selftest`)

Uses actual AI agents but no TUI. Requires API keys, makes real agent calls.
Run from project root — `epic` / `epic.bat` are wrapper scripts that invoke `python tools/epic/epic.py`.

```bash
./epic --selftest       # Tests structured output extraction for all models
```

Verifies that the agent query pipeline works end-to-end. Runs minimal queries and reports PASS/FAIL per combination. Use after changing `agent/agent.py`, `agent/factory.py`, or extraction logic.

### 3. Manual Tests

Human-performed testing. Tests everything including TUI and full workflows. Expensive (time and API costs) but provides complete coverage.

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

All other modules must receive these as parameters (dependency injection). If you need to make agent queries, accept `AgentContext` as a parameter and call `query(context, ...)` from `epic.agent`.

`AgentContext` bundles:
- `config_factory: AgentConfigFactory` - creates configs for agent queries
- `document_store: DocumentStore` - manages project documents

For `EpicState`:
- Resume mode: load via `load_state()` in main()
- New run mode: create with placeholder values in main(), orchestrator populates task tree and branch

## Null Checks and None Handling (MANDATORY)

Prefer compile-time guarantees over runtime checks. Avoid "defensive relaxed" style where functions silently accept None and do nothing.

**Trust mypy**: If a type is not `Optional` or `| None`, never add runtime None checks. The type system guarantees the value exists. Adding redundant checks is dead code that obscures the actual contract.

### Decision order (most preferred first)

1. **Type-level enforcement**: If mypy can enforce `not None`, do that. Code can then safely assume non-None. Do not add runtime checks for constraints mypy already guarantees.

2. **Programming by contract**: If type-checking cannot enforce the constraint, document the precondition and use `assert`. The caller made the bug; the caller should guarantee the constraint before calling.
   ```python
   def process_store(store: DocumentStore | None) -> None:
       """Process the document store.

       Precondition: store must be set before calling.
       """
       assert store is not None, "DocumentStore must be set before task execution"
       store.do_work()
   ```

3. **Exception for protocol violations**: If the caller cannot reasonably guarantee the constraint (external input, network data, file content), catch the violation early and raise an exception.
   ```python
   if data is None:
       raise ValueError("Received null data from external API")
   ```

4. **Exception handling**: Catch specific exception classes (not `Exception` or `BaseException`). Log using epic events to ensure visibility in both log files and TUI. Apply appropriate error recovery.

5. **Fatal errors**: Unexpected exceptions should propagate to the call stack root and use epic's FatalError handling. This includes OOM, disk full, hardware issues, and **internal state corruption** (e.g., Epic-managed files unreadable). The test: can Epic produce reliable results after catching this? If no, FatalError is correct. Don't add error handling that masks unreliable state.

### Anti-patterns (NEVER do these)

- **Silent early return on None**: `if not store: return` hides contract violations. If None is unexpected, assert or raise.
- **Catching broad exceptions**: `except Exception` masks bugs. Catch specific types.
- **None checks that aren't errors**: If `None` is a valid non-error case, it doesn't need special handling beyond normal control flow.
