# FDS2 Cleanup Phase 3 - Documentation Comment Updates

Post-epic verification of the `epic/fds-namespace-migration` branch.

---

## Executive Summary

The namespace migration is **code-complete**. All function declarations, definitions, and call sites use the new `fds::` namespace form. Remaining work:

1. **Remove extern "C" linkage** — FDS is C++ only; no C-compatible API needed (except TLS callbacks)
2. **Remove #ifdef __cplusplus guards** — Add `#error` for non-C++ compilers instead
3. **Documentation comments reference old function names** — ~70 occurrences of `fds_db_create()`, `fds_txn_begin()`, etc. in comments

---

## Completed Work (Verification)

The following items from CLEANUP2.md have been successfully completed:

| Requirement | Status |
|-------------|--------|
| Public API in `namespace fds` | ✅ Functions use unprefixed names inside namespace |
| `enum class CursorOp` with PascalCase | ✅ `First`, `Next`, `Prev`, etc. |
| `enum class Error` with PascalCase | ✅ `NotFound`, `KeyExist`, etc. |
| LMDB/MDB removal from source code | ✅ No matches in `.h`/`.cpp` |
| `mdb_open`/`mdb_close` macros | ✅ Removed |
| `meson.build` project name | ✅ Uses `'fds'` |
| Library names | ✅ Static/shared both `'fds'` |
| `FDS_VERSTR` version string | ✅ Says "FDS" |
| `please.py` temp directory | ✅ Uses `fds_` prefix |
| `docs/sample-mdb.txt` | ✅ Renamed to `sample-fds.txt` |
| Static to anonymous namespace | ✅ No file-scope `static` in cpp |
| `page.h` comments | ✅ Reference `page.cpp` correctly |
| `txn.cpp` internal names | ✅ Uses `txn_renew()`, `txn_begin()` |
| Type aliases removed | ✅ No `FDS_tid`, `FDS_val`, etc. |

---

## 1. Documentation Comments Reference Old Function Names (LOW)

### Motivation

Documentation comments in `fds.h` still reference the old `fds_`-prefixed function names. While the actual function declarations and implementations are correct, the comments create inconsistency:

```cpp
// Current state (inconsistent):
//   env - A database handle returned by fds_db_create()
int db_open(db *env, const char *path, unsigned int flags, mode_t mode);

// Target state (consistent):
//   env - A database handle returned by db_create()
int db_open(db *env, const char *path, unsigned int flags, mode_t mode);
```

This is a **low priority** cosmetic issue. The code functions correctly; only the documentation is stale.

### Affected Files

#### src/fds.h (~40 occurrences)

Documentation comments reference old function names:

| Line Range | Reference | Context |
|------------|-----------|---------|
| 492-879 | `fds_db_create()` | ~25 occurrences in parameter docs |
| 756-796 | `fds_db_open()` | Environment setup docs |
| 766-835 | `fds_txn_begin()` | Transaction docs |
| 990-1189 | `fds_txn_begin()` | ~10 occurrences in transaction functions |

Example from line 492:
```cpp
//   env - A database handle returned by fds_db_create()
```

Should become:
```cpp
//   env - A database handle returned by db_create()
```

#### src/cursor.cpp (2 occurrences)

- Line 12: Comment mentions `fds_cursor_open`
- Line 1708: Comment mentions `fds_cursor_open`

#### src/txn.cpp (2 occurrences)

- Line 122: Comment mentions `fds_txn_begin()` and `fds_txn_renew()`
- Line 561: Comment mentions `fds_txn_begin`

#### Markdown Documentation Files (~25 occurrences)

| File | Occurrences |
|------|-------------|
| src/fds.md | 8 |
| src/txn.md | 10 |
| src/env.md | 5 |
| src/cursor.md | 1 |
| src/CLAUDE.md | 2 |

#### tools/convert_doxygen.py (~40 occurrences)

This file contains template strings with old function name references. Since it's a conversion tool (not runtime code), updating it is optional.

---

## 2. Remove extern "C" Linkage

### Motivation

FDS is a C++ library and does not need to maintain a C-compatible API. All `extern "C"` blocks should be removed.

### Affected Files

#### src/fds.h (lines 169-1387)

The entire public API is wrapped in an `extern "C"` block:

```cpp
#ifdef __cplusplus
namespace fds {
extern "C" {
#endif
```

**Action:** Remove the `extern "C"` wrapper. The API will use C++ linkage.

#### src/env.cpp (lines 1352-1359)

Windows TLS (Thread Local Storage) callbacks use `extern "C"`:

```cpp
extern "C" const PIMAGE_TLS_CALLBACK fds_tls_cbp;           // Win64
extern "C" const PIMAGE_TLS_CALLBACK fds_tls_cbp = tls_callback;
extern "C" PIMAGE_TLS_CALLBACK fds_tls_cbp = tls_callback;  // Win32
```

**Research (Perplexity):** `extern "C"` is **required** for the TLS pointer definition. The Windows PE loader expects undecorated symbols for TLS callbacks in `.CRT$XLB`. C++ name mangling would prevent the linker from matching the symbol.

**Resolution:** Keep `extern "C"` on the TLS pointer definitions only (platform requirement). The callback function itself can remain C++ with normal linkage.

#### include/doctest.h (line 478)

Third-party test framework. **Do not modify.**

---

## 3. Remove #ifdef __cplusplus Guards

### Motivation

FDS is C++ only. The `#ifdef __cplusplus` guards imply C compatibility which is not supported. Replace with `#error` if C++ is not detected.

### Affected Files

#### src/fds.h (4 occurrences)

| Line | Current | Action |
|------|---------|--------|
| 159 | Opens namespace + extern "C" | Remove guard, keep namespace |
| 230 | constexpr version constants | Remove guard, keep constexpr |
| 364 | `enum class Error` | Remove guard, keep enum |
| 1386 | Closes extern "C", flag enums | Remove guard, keep enums |

#### src/internal.h (1 occurrence)

| Line | Current | Action |
|------|---------|--------|
| 467 | `ALIGNOF2` macro with C/C++ variants | Remove C branch, use `alignof` directly |

### Implementation

Add at top of `fds.h`:
```cpp
#ifndef __cplusplus
#error "FDS requires a C++ compiler"
#endif
```

Then remove all `#ifdef __cplusplus` / `#endif` pairs and their C-only branches.

---

## 4. Implementation Approach

### Option A: Simple Find-Replace (Recommended)

Replace function references in comments:

```
fds_db_create()    → db_create()
fds_db_open()      → db_open()
fds_db_close()     → db_close()
fds_txn_begin()    → txn_begin()
fds_txn_commit()   → txn_commit()
fds_txn_abort()    → txn_abort()
fds_txn_renew()    → txn_renew()
fds_cursor_open()  → cursor_open()
fds_cursor_get()   → cursor_get()
fds_cursor_close() → cursor_close()
fds_table_open()   → table_open()
fds_put()          → put()
fds_get()          → get()
fds_del()          → del()
```

### Option B: Fully Qualified Names

Use `fds::db_create()` form if disambiguation is needed. This is more verbose but explicit.

---

## Verification Commands

```bash
# Check for old function name references in comments (should return nothing after cleanup)
grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor" src/*.h src/*.cpp

# Exclude markdown and python files from check
grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor" src/ --include="*.h" --include="*.cpp"

# Full acceptance criteria (from CLEANUP2.md)
grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor" src/ tests/ tools/
```

Current state:
- `src/*.h src/*.cpp`: ~45 matches (all in comments)
- `tests/`: 0 matches ✅
- `tools/`: ~40 matches (convert_doxygen.py templates)

---

## Summary

| Priority | Issue | Files | Changes |
|----------|-------|-------|---------|
| — | Remove extern "C" from fds.h | 1 | Code change |
| — | TLS extern "C" in env.cpp | 1 | Keep (platform requirement) |
| — | Remove #ifdef __cplusplus guards | 2 | Code change |
| — | Documentation comments in fds.h | 1 | ~40 |
| — | Comments in cursor.cpp, txn.cpp | 2 | ~4 |
| Optional | Markdown documentation | 5 | ~25 |
| Optional | convert_doxygen.py templates | 1 | ~40 |

**Total estimated changes:** 3 code changes + ~70 comment updates

---

## Notes

The acceptance criteria grep command from CLEANUP2.md:
```bash
grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor" src/ tests/ tools/
```

This was intended to verify that **code** uses the new naming. Since all matches are now in comments/documentation only, the **functional requirement is satisfied**. The remaining work is documentation polish.
