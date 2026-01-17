# FDS Cleanup Phase 3 - Documentation and C++ Linkage Modernization

## Why

The FDS namespace migration is code-complete, but several cleanup items remain to finalize the modernization:

1. **Consistency**: Documentation comments still reference old `fds_`-prefixed function names (e.g., `fds_db_create()`) while the actual code uses the new unprefixed namespace form (`fds::db_create()`). This creates confusion for developers reading the code.

2. **Accuracy**: The `extern "C"` linkage and `#ifdef __cplusplus` guards imply C language compatibility, but FDS is a C++-only library. These artifacts are misleading and add unnecessary complexity.

3. **Cleanup**: The `convert_doxygen.py` script was a one-time migration tool that has served its purpose and is now dead code.

## What

### 1. Remove `extern "C"` Linkage from Public API
- Remove `extern "C"` wrapper from `src/fds.h` (lines 169-1387 area)
- **KEEP** `extern "C"` on Windows TLS callbacks in `src/env.cpp` (platform requirement - PE loader needs undecorated symbols)
- Do NOT modify `include/doctest.h` (third-party code)

### 2. Remove `#ifdef __cplusplus` Guards
- Add `#error "FDS requires a C++ compiler"` at the top of `fds.h` (fail early)
- Remove all `#ifdef __cplusplus` / `#endif` pairs and their C-only branches from:
  - `src/fds.h` (4 occurrences)
  - `src/internal.h` (1 occurrence - `ALIGNOF2` macro)

### 3. Update Documentation Comments
Update old `fds_`-prefixed function name references to unprefixed form:
- `src/fds.h` (~40 occurrences)
- `src/cursor.cpp` (2 occurrences)
- `src/txn.cpp` (2 occurrences)
- `src/fds.md`, `src/txn.md`, `src/env.md`, `src/cursor.md`, `src/CLAUDE.md` (~25 occurrences total)

Replacements include:
- `fds_db_create()` → `db_create()`
- `fds_db_open()` → `db_open()`
- `fds_db_close()` → `db_close()`
- `fds_txn_begin()` → `txn_begin()`
- `fds_txn_commit()` → `txn_commit()`
- `fds_txn_abort()` → `txn_abort()`
- `fds_txn_renew()` → `txn_renew()`
- `fds_cursor_open()` → `cursor_open()`
- `fds_cursor_get()` → `cursor_get()`
- `fds_cursor_close()` → `cursor_close()`
- `fds_table_open()` → `table_open()`
- `fds_put()` → `put()`
- `fds_get()` → `get()`
- `fds_del()` → `del()`

### 4. Delete Obsolete Migration Script
- Delete `tools/convert_doxygen.py`

## Success Criteria

- [ ] `grep -rn "extern \"C\"" src/fds.h` returns no matches
- [ ] `grep -n "extern \"C\"" src/env.cpp` returns ONLY the TLS callback lines (Windows platform requirement preserved)
- [ ] `grep -rn "#ifdef __cplusplus" src/fds.h src/internal.h` returns no matches
- [ ] `grep -n "#error.*C++ compiler" src/fds.h` returns a match near the top of the file
- [ ] `grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor_open" src/*.h src/*.cpp` returns no matches
- [ ] `grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor_open" src/*.md` returns no matches
- [ ] File `tools/convert_doxygen.py` does not exist
- [ ] `include/doctest.h` is unmodified (third-party code untouched)
- [ ] Build succeeds (epic runs `please build`)
- [ ] All tests pass (epic runs `please test`)
- [ ] Lint passes (epic runs `please lint`)

## Negative Cases (What Would Mean Failure)

- Any documentation comment still references `fds_`-prefixed function names in source files
- The `#error` directive for C++ requirement is placed after includes or other code that might fail first
- Windows TLS callbacks in `env.cpp` lose their `extern "C"` linkage (would break Windows builds)
- Third-party `doctest.h` is modified in any way
- Build scripts are modified to make tests pass (cheating)
- Any `#ifdef __cplusplus` guards remain in FDS source files (not third-party)

## Anti-Patterns (Technically Correct But Wrong)

- **Removing `extern "C"` from TLS callbacks**: The Windows PE loader requires undecorated symbols for TLS callbacks in `.CRT$XLB`. This must be preserved even though we're removing `extern "C"` elsewhere.
- **Placing `#error` after problematic code**: The C++ requirement check should be as early as possible in `fds.h` so the error message is clear and immediate.
- **Modifying third-party code**: `doctest.h` contains `extern "C"` but must not be touched.
- **Leaving orphaned preprocessor directives**: When removing `#ifdef __cplusplus` blocks, all corresponding `#endif` and `#else` branches must also be removed to avoid mismatched blocks.

## Removal Verification

After completion, these should NOT exist in any form:
- `extern "C"` in `src/fds.h`
- `#ifdef __cplusplus` guards in `src/fds.h` or `src/internal.h`
- Any `fds_`-prefixed function name references in comments within `src/*.h`, `src/*.cpp`, or `src/*.md`
- The file `tools/convert_doxygen.py`