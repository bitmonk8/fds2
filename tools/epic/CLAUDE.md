# Epic Tool

Python orchestration tool for large tasks using Claude Code.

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
