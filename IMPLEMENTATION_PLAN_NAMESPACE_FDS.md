# Implementation Plan: Move fds_* Functions into namespace fds

## Executive Summary

This document details the implementation plan for moving all `fds_*` public API functions into `namespace fds` with unprefixed names, while providing backward-compatible wrapper functions that call the namespaced versions.

### Current State

1. **Header (fds.h)**: Already has functions declared twice:
   - Lines 581-1513: Inside `namespace fds { extern "C" { ... } }` with **unprefixed** names (e.g., `db_create`, `txn_begin`)
   - Lines 1678-1733: Outside namespace with **prefixed** names (e.g., `fds_db_create`, `fds_txn_begin`)

2. **Implementation files (*.cpp)**: Functions are defined with `fds_*` prefixes at global scope

### Target State

1. **Implementation files**: Functions defined inside `namespace fds` with unprefixed names
2. **Wrapper functions**: `fds_*` functions become thin inline wrappers calling namespaced versions
3. **Header**: Keep both declaration styles for backward compatibility

---

## Detailed Changes by File

### Phase 1: Implementation Files (src/*.cpp)

For each implementation file, wrap the public API function definitions in `namespace fds` and remove the `fds_` prefix from function names.

#### 1.1 env.cpp - Environment Functions (22 functions)

**Functions to move into `namespace fds`:**

| Current Name | New Name (in namespace fds) | Line |
|-------------|---------------------------|------|
| `fds_version` | `lib_version` | 60 |
| `fds_db_create` | `db_create` | 538 |
| `fds_db_set_mapsize` | `db_set_mapsize` | 697 |
| `fds_db_set_max_tables` | `db_set_max_tables` | 738 |
| `fds_db_set_max_readers` | `db_set_max_readers` | 752 |
| `fds_db_get_max_readers` | `db_get_max_readers` | 765 |
| `fds_db_set_flags` | `db_set_flags` | 778 |
| `fds_db_get_flags` | `db_get_flags` | 794 |
| `fds_db_set_userctx` | `db_set_userctx` | 808 |
| `fds_db_get_userctx` | `db_get_userctx` | 820 |
| `fds_db_set_assert` | `db_set_assert` | 830 |
| `fds_db_get_path` | `db_get_path` | 845 |
| `fds_db_get_fd` | `db_get_fd` | 859 |
| `fds_db_get_max_keysize` | `db_get_max_keysize` | 873 |
| `fds_db_open` | `db_open` | 2017 |
| `fds_db_close` | `db_close` | 2344 |
| `fds_db_stat` | `db_stat` | 2394 |
| `fds_db_info` | `db_info` | 2411 |
| `fds_db_sync` | `db_sync` | ~2430 |
| `fds_reader_list` | `reader_list` | 2439 |
| `fds_reader_check` | `reader_check` | 2527 |

**Implementation Pattern:**
```cpp
// Before:
char * ESECT
fds_version(int *major, int *minor, int *patch)
{
    if (major) *major = FDS_VERSION_MAJOR;
    // ...
}

// After:
namespace fds {
char * ESECT
lib_version(int *major, int *minor, int *patch)
{
    if (major) *major = FDS_VERSION_MAJOR;
    // ...
}
} // namespace fds

// Wrapper (add at end of file or in separate section):
char* fds_version(int* major, int* minor, int* patch) {
    return fds::lib_version(major, minor, patch);
}
```

#### 1.2 txn.cpp - Transaction Functions (7 functions)

**Functions to move into `namespace fds`:**

| Current Name | New Name | Line |
|-------------|----------|------|
| `fds_txn_begin` | `txn_begin` | 312 |
| `fds_txn_renew` | `txn_renew` | 286 |
| `fds_txn_db` | `txn_db` | 436 |
| `fds_txn_id` | `txn_id` | 447 |
| `fds_txn_commit` | `txn_commit` | 947 |
| `fds_txn_abort` | `txn_abort` | 653 |
| `fds_txn_reset` | `txn_reset` | 608 |

**Note:** These functions are currently at global scope (not in `fds::internal`). They should move to `namespace fds` (public namespace, not internal).

#### 1.3 cursor.cpp - Cursor Functions (9 functions)

**Functions to move into `namespace fds`:**

| Current Name | New Name | Line |
|-------------|----------|------|
| `fds_cursor_open` | `cursor_open` | 1741 |
| `fds_cursor_close` | `cursor_close` | 1838 |
| `fds_cursor_renew` | `cursor_renew` | 1779 |
| `fds_cursor_get` | `cursor_get` | 683 |
| `fds_cursor_put` | `cursor_put` | 1455 |
| `fds_cursor_del` | `cursor_del` | 1585 |
| `fds_cursor_count` | `cursor_count` | 1799 |
| `fds_cursor_txn` | `cursor_txn` | 1862 |
| `fds_cursor_tid` | `cursor_tid` | 1871 |

#### 1.4 core.cpp - Data Operations (5 functions)

**Functions to move into `namespace fds`:**

| Current Name | New Name | Line |
|-------------|----------|------|
| `fds_get` | `get` | 563 |
| `fds_put` | `put` | 769 |
| `fds_del` | `del` | 736 |
| `fds_cmp` | `cmp` | 132 |
| `fds_dcmp` | `dcmp` | 143 |

#### 1.5 dbi.cpp - Table/DBI Functions (9 functions)

**Functions to move into `namespace fds`:**

| Current Name | New Name | Line |
|-------------|----------|------|
| `fds_table_open` | `table_open` | 84 |
| `fds_table_close` | `table_close` | 205 |
| `fds_table_flags` | `table_flags` | 224 |
| `fds_table_stat` | `table_stat` | 241 |
| `fds_table_drop` | `table_drop` | 444 |
| `fds_set_compare` | `set_compare` | 265 |
| `fds_set_dupsort` | `set_dupsort` | 277 |
| `fds_set_relfunc` | `set_relfunc` | 289 |
| `fds_set_relctx` | `set_relctx` | 301 |

#### 1.6 copy.cpp - Copy/Backup Functions (4 functions)

**Functions to move into `namespace fds`:**

| Current Name | New Name | Line |
|-------------|----------|------|
| `fds_db_copy` | `db_copy` | 634 |
| `fds_db_copy2` | `db_copy2` | 612 |
| `fds_db_copyfd` | `db_copyfd` | 603 |
| `fds_db_copyfd2` | `db_copyfd2` | 591 |

#### 1.7 util.cpp - Utility Functions (1 function)

**Functions to move into `namespace fds`:**

| Current Name | New Name | Line |
|-------------|----------|------|
| `fds_strerror` | `errstr` | varies |

---

### Phase 2: Header File Updates (fds.h)

The header already has both declaration styles. We need to:

1. **Keep the unprefixed declarations** inside `namespace fds { extern "C" { ... } }` (lines 581-1513) - these are the primary API
2. **Convert `fds_*` declarations to inline wrappers** (lines 1678-1733)

#### 2.1 Convert fds_* Declarations to Inline Wrappers

**Before (current state):**
```cpp
// Line 1678-1733
char* fds_version(int* major, int* minor, int* patch);
char* fds_strerror(int err);
int fds_db_create(struct FDS_db** env);
// ...
```

**After (target state):**
```cpp
// Backward-compatible wrapper functions
// These provide the fds_* prefixed API for compatibility

inline char* fds_version(int* major, int* minor, int* patch) {
    return fds::lib_version(major, minor, patch);
}

inline char* fds_strerror(int err) {
    return fds::errstr(err);
}

inline int fds_db_create(FDS_db** env) {
    return fds::db_create(reinterpret_cast<fds::db**>(env));
}

inline int fds_db_open(FDS_db* env, const char* path, unsigned int flags, fds::mode_t mode) {
    return fds::db_open(reinterpret_cast<fds::db*>(env), path, flags, mode);
}

// ... etc for all 56 functions
```

---

### Phase 3: Internal Header Updates

Update internal headers to declare the namespaced versions:

#### 3.1 txn.h

**Before:**
```cpp
int fds_txn_begin(FDS_db *env, FDS_txn *parent, unsigned int flags, FDS_txn **txn);
int fds_txn_commit(FDS_txn *txn);
void fds_txn_abort(FDS_txn *txn);
```

**After:**
```cpp
namespace fds {
int txn_begin(db *env, txn *parent, unsigned int flags, txn **txn);
int txn_commit(txn *txn);
void txn_abort(txn *txn);
// ...
} // namespace fds
```

#### 3.2 dbi.h

Similar pattern - move declarations into `namespace fds`.

#### 3.3 copy.h

Similar pattern.

---

## Complete Function Mapping Table (56 functions)

| # | Old Name (fds_*) | New Name (namespace fds) | File | Return Type |
|---|------------------|--------------------------|------|-------------|
| 1 | fds_version | lib_version | env.cpp | char* |
| 2 | fds_strerror | errstr | util.cpp | char* |
| 3 | fds_db_create | db_create | env.cpp | int |
| 4 | fds_db_open | db_open | env.cpp | int |
| 5 | fds_db_copy | db_copy | copy.cpp | int |
| 6 | fds_db_copyfd | db_copyfd | copy.cpp | int |
| 7 | fds_db_copy2 | db_copy2 | copy.cpp | int |
| 8 | fds_db_copyfd2 | db_copyfd2 | copy.cpp | int |
| 9 | fds_db_stat | db_stat | env.cpp | int |
| 10 | fds_db_info | db_info | env.cpp | int |
| 11 | fds_db_sync | db_sync | env.cpp | int |
| 12 | fds_db_close | db_close | env.cpp | void |
| 13 | fds_db_set_flags | db_set_flags | env.cpp | int |
| 14 | fds_db_get_flags | db_get_flags | env.cpp | int |
| 15 | fds_db_get_path | db_get_path | env.cpp | int |
| 16 | fds_db_get_fd | db_get_fd | env.cpp | int |
| 17 | fds_db_set_mapsize | db_set_mapsize | env.cpp | int |
| 18 | fds_db_set_max_readers | db_set_max_readers | env.cpp | int |
| 19 | fds_db_get_max_readers | db_get_max_readers | env.cpp | int |
| 20 | fds_db_set_max_tables | db_set_max_tables | env.cpp | int |
| 21 | fds_db_get_max_keysize | db_get_max_keysize | env.cpp | int |
| 22 | fds_db_set_userctx | db_set_userctx | env.cpp | int |
| 23 | fds_db_get_userctx | db_get_userctx | env.cpp | void* |
| 24 | fds_db_set_assert | db_set_assert | env.cpp | int |
| 25 | fds_txn_begin | txn_begin | txn.cpp | int |
| 26 | fds_txn_db | txn_db | txn.cpp | FDS_db* |
| 27 | fds_txn_id | txn_id | txn.cpp | fds::size_t |
| 28 | fds_txn_commit | txn_commit | txn.cpp | int |
| 29 | fds_txn_abort | txn_abort | txn.cpp | void |
| 30 | fds_txn_reset | txn_reset | txn.cpp | void |
| 31 | fds_txn_renew | txn_renew | txn.cpp | int |
| 32 | fds_table_open | table_open | dbi.cpp | int |
| 33 | fds_table_stat | table_stat | dbi.cpp | int |
| 34 | fds_table_flags | table_flags | dbi.cpp | int |
| 35 | fds_table_close | table_close | dbi.cpp | void |
| 36 | fds_table_drop | table_drop | dbi.cpp | int |
| 37 | fds_set_compare | set_compare | dbi.cpp | int |
| 38 | fds_set_dupsort | set_dupsort | dbi.cpp | int |
| 39 | fds_set_relfunc | set_relfunc | dbi.cpp | int |
| 40 | fds_set_relctx | set_relctx | dbi.cpp | int |
| 41 | fds_get | get | core.cpp | int |
| 42 | fds_put | put | core.cpp | int |
| 43 | fds_del | del | core.cpp | int |
| 44 | fds_cursor_open | cursor_open | cursor.cpp | int |
| 45 | fds_cursor_close | cursor_close | cursor.cpp | void |
| 46 | fds_cursor_renew | cursor_renew | cursor.cpp | int |
| 47 | fds_cursor_txn | cursor_txn | cursor.cpp | FDS_txn* |
| 48 | fds_cursor_tid | cursor_tid | cursor.cpp | fds::tid |
| 49 | fds_cursor_get | cursor_get | cursor.cpp | int |
| 50 | fds_cursor_put | cursor_put | cursor.cpp | int |
| 51 | fds_cursor_del | cursor_del | cursor.cpp | int |
| 52 | fds_cursor_count | cursor_count | cursor.cpp | int |
| 53 | fds_cmp | cmp | core.cpp | int |
| 54 | fds_dcmp | dcmp | core.cpp | int |
| 55 | fds_reader_list | reader_list | env.cpp | int |
| 56 | fds_reader_check | reader_check | env.cpp | int |

---

## Implementation Order

### Step 1: Prepare - Add `namespace fds` blocks to .cpp files

For each .cpp file with public API functions, add `namespace fds { }` block around the function definitions.

**Order of files:**
1. `util.cpp` (1 function - simplest)
2. `core.cpp` (5 functions)
3. `dbi.cpp` (9 functions)
4. `cursor.cpp` (9 functions)
5. `txn.cpp` (7 functions)
6. `copy.cpp` (4 functions)
7. `env.cpp` (21 functions - most complex)

### Step 2: Rename functions within namespace

For each function, remove the `fds_` prefix (or `fds_db_`, `fds_txn_`, etc. prefix).

### Step 3: Add wrapper functions

At the end of each .cpp file (outside the namespace), add inline wrapper functions:

```cpp
// ============================================================================
// Backward-Compatible Wrapper Functions
// ============================================================================

char* fds_version(int* major, int* minor, int* patch) {
    return fds::lib_version(major, minor, patch);
}

int fds_db_create(FDS_db** env) {
    return fds::db_create(reinterpret_cast<fds::db**>(env));
}
// ... etc
```

### Step 4: Update internal headers

Update txn.h, dbi.h, copy.h to declare functions in `namespace fds`.

### Step 5: Update fds.h

Convert the `fds_*` function declarations (lines 1678-1733) to inline wrapper definitions.

### Step 6: Update internal calls

Any internal code that calls `fds_*` functions should be updated to call the namespaced versions directly (since most internal code already uses `using namespace fds::internal`).

---

## Type Casting Considerations

The wrapper functions need to handle type conversion between:
- `struct FDS_db*` and `fds::db*` (same underlying type)
- `struct FDS_txn*` and `fds::txn*` (same underlying type)
- `struct FDS_cursor*` and `fds::cursor*` (same underlying type)

Since these are typedef aliases to the same struct types, `reinterpret_cast` is safe:

```cpp
inline int fds_db_create(FDS_db** env) {
    return fds::db_create(reinterpret_cast<fds::db**>(env));
}
```

However, since the typedefs are:
```cpp
typedef struct FDS_db db;      // in namespace fds
typedef struct FDS_txn txn;    // in namespace fds
typedef struct FDS_cursor cursor; // in namespace fds
```

These are actually the **same types** (typedef creates an alias, not a new type), so no casting is needed:

```cpp
// This works because fds::db is typedef for FDS_db
inline int fds_db_create(FDS_db** env) {
    return fds::db_create(env);  // No cast needed
}
```

---

## Edge Cases and Considerations

### 1. ESECT Macro

Some functions use the `ESECT` macro (Environment SECTion - for placing code in specific sections). This should be preserved:

```cpp
namespace fds {
char * ESECT
lib_version(int *major, int *minor, int *patch)
{
    // ...
}
} // namespace fds
```

### 2. Functions with Multiline Signatures

Some functions have signatures spanning multiple lines:
```cpp
int
fds_cursor_get(FDS_cursor *mc, fds::val *key, fds::val *data,
			    fds::CursorOp op)
```

These should be reformatted consistently within the namespace.

### 3. Internal Calls to Public API

Some internal code calls public API functions (e.g., `fds_cursor_get` called from within internal code). These should be updated to use the namespaced versions:

```cpp
// Before
rc = fds_cursor_get(&mc, &key, &data, fds::CursorOp::Next);

// After
rc = fds::cursor_get(&mc, &key, &data, fds::CursorOp::Next);
// Or if already in namespace fds:
rc = cursor_get(&mc, &key, &data, CursorOp::Next);
```

### 4. `extern "C"` Linkage

The current declarations inside `namespace fds { extern "C" { ... } }` have C linkage. The implementations should NOT be in `extern "C"` blocks - they should be regular C++ functions. The `extern "C"` in the header is for the declarations only.

### 5. Avoiding Duplicate Symbols

Since fds.h already declares both:
- `fds::db_create(db **env)` - inside namespace
- `fds_db_create(FDS_db** env)` - outside namespace

And both need implementations, we have two options:

**Option A: Implement namespaced version, wrapper calls it**
```cpp
// In env.cpp
namespace fds {
int db_create(db **env) {
    // actual implementation
}
} // namespace fds

int fds_db_create(FDS_db** env) {
    return fds::db_create(env);  // wrapper
}
```

**Option B: Make wrapper inline in header**
```cpp
// In fds.h
inline int fds_db_create(FDS_db** env) {
    return fds::db_create(env);
}
```

**Recommendation:** Option A is preferred because:
- Keeps implementations in .cpp files
- Avoids header bloat
- Matches existing code organization

---

## Testing Strategy

1. **Build the library** after each file modification
2. **Run existing tests** - they use `fds_*` functions, which should work via wrappers
3. **Add namespace tests** - test calling `fds::db_create()` directly

---

## Files Changed Summary

| File | Changes |
|------|---------|
| src/env.cpp | Add namespace fds block, rename 21 functions, add 21 wrappers |
| src/txn.cpp | Add namespace fds block, rename 7 functions, add 7 wrappers |
| src/cursor.cpp | Add namespace fds block, rename 9 functions, add 9 wrappers |
| src/core.cpp | Add namespace fds block, rename 5 functions, add 5 wrappers |
| src/dbi.cpp | Add namespace fds block, rename 9 functions, add 9 wrappers |
| src/copy.cpp | Add namespace fds block, rename 4 functions, add 4 wrappers |
| src/util.cpp | Add namespace fds block, rename 1 function, add 1 wrapper |
| src/fds.h | Optional: convert fds_* declarations to inline wrappers |
| src/txn.h | Move declarations into namespace fds |
| src/dbi.h | Move declarations into namespace fds |
| src/copy.h | Move declarations into namespace fds |

---

## Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Breaking existing callers | Wrapper functions maintain exact same signatures |
| Type incompatibility | Types are typedefs, not separate types - implicit conversion works |
| Missing function updates | Grep for `fds_` pattern to find all occurrences |
| Build failures | Incremental changes with builds after each file |
| Test failures | Run full test suite after complete migration |

---

## Success Criteria

1. All `fds_*` functions have namespaced implementations in `namespace fds`
2. All `fds_*` functions are thin wrappers calling namespaced versions
3. Library builds without errors
4. All existing tests pass
5. New code can call either `fds::db_create()` or `fds_db_create()`
