# FDS Cleanup Phase 2 - Complete Namespace Migration and LMDB Naming Removal

## Why

The codebase was forked from LMDB and a previous cleanup effort completed ~80% of the migration to FDS naming. However, the semantic intent was missed in several areas - sections were renamed instead of removed, type aliases and C API declarations were preserved, and LMDB/MDB naming persists throughout.

The goal is to modernize to idiomatic C++ with:
- Namespaces instead of prefixes (redundant to have both)
- Enum classes instead of macro constants
- Consistent naming throughout (`fds::` namespace exclusively)
- No backward compatibility layer (clean break)

This creates a cleaner, more maintainable API that follows modern C++ conventions.

## What

### 1. Public API Migration to `fds::` Namespace (CRITICAL)

**Remove all type aliases from fds.h:**
- `FDS_tid`, `FDS_val`, `FDS_stat`, `FDS_dbinfo`
- `FDS_cursor_op`, `FDS_cmp_func`, `FDS_rel_func`, `FDS_assert_func`, `FDS_msg_func`

**Remove all constant aliases and convert to nested enum classes with PascalCase:**
- Cursor operations: `fds::CursorOp::First`, `fds::CursorOp::Next`, `fds::CursorOp::Prev`, etc.
- Error codes: `fds::Error::NotFound`, `fds::Error::KeyExist`, etc.
- Flags: `fds::Flags::NoSubdir`, `fds::Flags::NoSync`, etc.

**Move all `fds_*` functions into `namespace fds`:**
- `fds_db_create()` → `fds::db_create()`
- `fds_txn_begin()` → `fds::txn_begin()`
- `fds_cursor_get()` → `fds::cursor_get()`
- All ~55 public API functions

**Update all callers (tests, tools, implementation files):**
- Replace `FDS_*` types with `fds::*`
- Replace `FDS_FIRST` etc. with `fds::CursorOp::First`
- Replace `fds_*()` calls with `fds::*()`

### 2. LMDB/MDB Naming Removal (HIGH)

**Build configuration (meson.build):**
- Project name: `'lmdb'` → `'fds'`
- Library names: `'lmdb'` → `'fds'` (outputs `libfds.a`, `libfds.so`)

**Remove backward compat macros (fds.h):**
- Delete `mdb_open()` and `mdb_close()` macro definitions

**Update comments (50+ occurrences):**
- Replace LMDB/MDB references with FDS in all documentation comments
- Fix version string `FDS_VERSTR` to say "FDS" not "LMDB"
- Exception: Database format strings that affect file compatibility remain unchanged

**Update tool scripts:**
- `please.py`: Change `lmdb_` prefix in temp directories to `fds_`
- `tools/convert_doxygen.py`: Update LMDB references
- Rename `docs/sample-mdb.txt` to `docs/sample-fds.txt`

### 3. Static to Anonymous Namespace Conversion (MEDIUM)

Convert 15 static declarations to anonymous namespaces in:
- `env.cpp`: 9 static functions/variables
- `midl.cpp`: 1 static function
- `copy.cpp`: 1 static function
- `util.cpp`: 1 static variable

### 4. Internal Namespace Cleanup (LOW)

**txn.cpp:**
- `fds_txn_renew()` → `txn_renew()` (inside `namespace fds::internal`)
- `fds_txn_begin()` → `txn_begin()` (inside `namespace fds::internal`)

### 5. Documentation Fixes (LOW)

**page.h comments:**
- Update 14 function comments that incorrectly reference "core.cpp" to reference "page.cpp"

### 6. Macro Conversion

Convert macros to appropriate C++ constructs:
- Configuration/feature macros → `constexpr` values or `enum class` with PascalCase
- Exception: Conditional compilation macros (`#if`, `#ifdef`) remain as macros with `FDS_` prefix and UPPER_CASE

## Success Criteria

- [ ] `grep -rn "typedef.*FDS_" src/ tests/ tools/` returns no matches
- [ ] `grep -rn "using FDS_" src/ tests/ tools/` returns no matches
- [ ] `grep -rn "FDS_val\|FDS_tid\|FDS_stat\|FDS_dbinfo" src/ tests/ tools/` returns no matches
- [ ] `grep -rn "FDS_FIRST\|FDS_NEXT\|FDS_SET\|FDS_PREV" src/ tests/ tools/` returns no matches (constants are now PascalCase enum class members)
- [ ] `grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor_get" src/ tests/ tools/` returns no matches (functions are now in namespace)
- [ ] `grep -rn "^int fds_\|^void fds_\|^const.*fds_" src/*.h` returns no matches (no fds_ prefixed function declarations at global scope)
- [ ] `grep -rn "mdb_open\|mdb_close" src/` returns no matches
- [ ] `grep -rn "\"LMDB\|'LMDB" src/` returns no matches except database format strings
- [ ] `grep -n "^static" src/*.cpp` returns no file-scope static declarations (all converted to anonymous namespace)
- [ ] `head -1 meson.build` shows `project('fds', ...)`
- [ ] `grep "static_library\|shared_library" meson.build` shows `'fds'` not `'lmdb'`
- [ ] Built library files are named `libfds.*` not `liblmdb.*`
- [ ] All error codes are members of an `enum class` (e.g., `fds::Error::NotFound`)
- [ ] All cursor operations are members of an `enum class` (e.g., `fds::CursorOp::First`)
- [ ] All flags are members of an `enum class` or `constexpr` with PascalCase naming
- [ ] Build passes with no errors
- [ ] All tests pass

## Negative Cases (What Would Mean Failure)

Even if code compiles and tests pass, these outcomes indicate failure:

- Any remaining `FDS_*` type aliases exist in headers
- Any remaining `FDS_FIRST`, `FDS_NEXT` style constants exist (should be `fds::CursorOp::First`)
- Any `fds_*` prefixed functions remain at global scope
- The meson.build still references "lmdb" in project or library names
- User-visible strings (error messages, version output) still say "LMDB" or "MDB"
- Any `static` keyword used for file-scope linkage in .cpp files
- Mixed naming conventions (some code using old style, some using new)
- Constants using UPPER_CASE instead of PascalCase (except conditional compilation macros)
- Error codes or cursor operations as raw integers instead of enum class

## Anti-Patterns (Technically Correct But Wrong)

Implementations that satisfy the literal request but miss the intent:

- **Renaming sections instead of removing them** - If backward compat section should be deleted, delete it entirely
- **Adding wrapper functions** - No `fds::db_create()` that just calls `fds_db_create()` internally
- **`using namespace fds;` at global scope in headers** - This pollutes the global namespace for all includers
- **Leaving dead code commented out** - Unless a later task in the same plan removes it
- **Partial enum conversions** - All related constants must be converted together (e.g., all cursor ops, all error codes)
- **Inconsistent migration** - Header updated but .cpp implementation still uses old names
- **Adding compatibility layers "temporarily"** - Any temporary compat must be cleaned up within the same epic

## Removal Verification

After completion, these should NOT exist in any form:

- The "C API Type Aliases" section in fds.h (lines ~1673-1681)
- The "C API Constant Aliases" section in fds.h (lines ~1684-1702)
- The `fds_*` prefixed function declarations at global scope in fds.h (lines ~1709-1764)
- The `mdb_open` and `mdb_close` macro definitions
- Any `typedef` or `using` alias for `FDS_*` types
- Any `constexpr` alias for `FDS_*` constants
- The string "LMDB" in meson.build, version strings, or user-facing error messages
- The file `docs/sample-mdb.txt` (should be renamed)
- Any `static` keyword for file-scope functions/variables (replaced with anonymous namespace)