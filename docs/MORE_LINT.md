# Lint Check Decisions

## Disabled Bugprone Checks

### bugprone-branch-clone (KEEP DISABLED)
- **Issue count**: 3
- **Rationale**: All warnings are false positives for intentional patterns:
  1. Symmetric error handling across `#ifdef` branches (`rc = ErrCode()` in both paths)
  2. Exhaustive switch statements with intentional no-ops (Windows DLL callback)
- **Decision**: Disabled - warnings flag idiomatic systems programming patterns

### bugprone-assignment-in-if-condition (KEEP DISABLED)
- **Issue count**: 86
- **Rationale**: All instances are intentional C idiom for error handling:
  - `if ((rc = function(...)) != SUCCESS)` pattern
  - Double parentheses already signal intent
  - LMDB heritage code style
- **Decision**: Disabled - legitimate idiom, high refactoring risk, low benefit

### bugprone-narrowing-conversions (ENABLED)
- **Issue count**: 43 (before fixes)
- **Rationale**: Fixable mechanical changes improving type safety
- **Decision**: Enabled - fixes applied

## Other Permanently Disabled Checks

### bugprone-easily-swappable-parameters
- Too noisy for C API with many similar-typed parameters

### bugprone-casting-through-void
- Required for type-punning in memory-mapped database code

### bugprone-reserved-identifier
- False positives on POSIX/Win32 API names

### bugprone-implicit-widening-of-multiplication-result
- Many intentional size calculations

### bugprone-tagged-union-member-count
- Not applicable to this codebase
