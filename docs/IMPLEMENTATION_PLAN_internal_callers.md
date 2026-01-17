# Implementation Plan: Update Internal src/*.cpp Callers to Use fds::*() Namespace

## Executive Summary

This document details the plan to update internal `src/*.cpp` callers from using `fds_*()` backward-compatibility wrappers to direct `fds::*()` namespace function calls.

## Analysis Summary

### Functions Requiring Updates (3 total)

Only **three** functions in internal source files are backward-compatibility wrappers that need to be changed from `fds_*()` to `fds::*()`:

| Current Call | New Call | Locations |
|-------------|----------|-----------|
| `fds_cursor_get()` | `fds::cursor_get()` | env.cpp:252, freelist.cpp:171 |
| `fds_cursor_put()` | `fds::cursor_put()` | txn.cpp:885 |
| `fds_strerror()` | `fds::errstr()` | env.cpp:965, env.cpp:2672, env.cpp:2679 |

### Items NOT Requiring Changes (5 total - all macros)

The following are **macros** defined in internal headers, not backward-compatibility wrapper functions. They should remain unchanged:

| Macro | Definition Location | Purpose |
|-------|---------------------|---------|
| `fds_cassert(mc, expr)` | util.h:74 | Cursor context assertion |
| `fds_tassert(txn, expr)` | util.h:76 | Transaction context assertion |
| `fds_strdup` | internal.h:35,101 | Platform string duplication |
| `fds_fname_destroy(fname)` | env.h:245-246 | Filename cleanup macro |
| `fds_mutex_consistent(mutex)` | platform.h:100,155,170 | Mutex consistency macro |

---

## Detailed Changes by File

### 1. env.cpp (5 changes + 1 optional comment update)

**File:** `C:\UnitySrc\fds2\src\env.cpp`

#### Change 0: Line 23 (include comment - optional cleanup)
```cpp
// BEFORE:
#include "util.h"    /* For fds_strerror */

// AFTER:
#include "util.h"    /* For fds::errstr */
```

#### Change 1: Line 252 (audit function)
```cpp
// BEFORE:
while ((rc = fds_cursor_get(&mc, &key, &data, fds::CursorOp::Next)) == 0)

// AFTER:
while ((rc = fds::cursor_get(&mc, &key, &data, fds::CursorOp::Next)) == 0)
```

#### Change 2: Line 965 (meta_read function)
```cpp
// BEFORE:
DPRINTF(("read: %s", fds_strerror(rc)));

// AFTER:
DPRINTF(("read: %s", fds::errstr(rc)));
```

#### Change 3: Line 2672 (mutex_failed function)
```cpp
// BEFORE:
DPRINTF(("LOCK_MUTEX recovery failed, %s", fds_strerror(rc)));

// AFTER:
DPRINTF(("LOCK_MUTEX recovery failed, %s", fds::errstr(rc)));
```

#### Change 4: Line 2679 (mutex_failed function)
```cpp
// BEFORE:
DPRINTF(("LOCK_MUTEX failed, %s", fds_strerror(rc)));

// AFTER:
DPRINTF(("LOCK_MUTEX failed, %s", fds::errstr(rc)));
```

**Note:** Lines 2065, 2108 use `fds_fname_destroy` and `fds_strdup` which are macros and should NOT be changed.

---

### 2. freelist.cpp (1 change)

**File:** `C:\UnitySrc\fds2\src\freelist.cpp`

#### Change 1: Line 171
```cpp
// BEFORE:
const int cursorRc = fds_cursor_get(&m2, &key, nullptr, op);

// AFTER:
const int cursorRc = fds::cursor_get(&m2, &key, nullptr, op);
```

**Note:** Lines 311, 314, 358, 474, 557 use `fds_tassert`/`fds_cassert` which are macros and should NOT be changed.

---

### 3. txn.cpp (1 change)

**File:** `C:\UnitySrc\fds2\src\txn.cpp`

#### Change 1: Line 885
```cpp
// BEFORE:
int rc = fds_cursor_put(&mc, &txn->mt_dbxs[dbi].md_name, &data,
    fromNodeFlags(NodeFlags::SubData));

// AFTER:
int rc = fds::cursor_put(&mc, &txn->mt_dbxs[dbi].md_name, &data,
    fromNodeFlags(NodeFlags::SubData));
```

**Note:** Line 825 uses `fds_tassert` which is a macro and should NOT be changed.

---

## Files Requiring NO Changes

The following files contain only macro calls (`fds_cassert`, `fds_tassert`, `fds_strdup`, etc.) and require **no changes**:

| File | Macro Usage |
|------|-------------|
| btree.cpp | `fds_cassert` (3 calls) |
| copy.cpp | `fds_fname_destroy` (1 call) |
| core.cpp | `fds_tassert` (2 calls) |
| cursor.cpp | `fds_cassert` (6), `fds_tassert` (1) |
| dbi.cpp | `fds_cassert` (1), `fds_strdup` (1) |
| node.cpp | `fds_cassert` (7 calls) |
| page.cpp | `fds_cassert` (7), `fds_tassert` (1) |

---

## Implementation Order

1. **env.cpp** - 4 edits (1 cursor_get, 3 errstr)
2. **freelist.cpp** - 1 edit (1 cursor_get)
3. **txn.cpp** - 1 edit (1 cursor_put)

Total: **6 edits across 3 files**

---

## Verification Checklist

After implementing changes:

- [ ] Compile all source files in src/
- [ ] Run unit tests
- [ ] Verify no remaining `fds_cursor_get` calls in src/*.cpp (except test files)
- [ ] Verify no remaining `fds_cursor_put` calls in src/*.cpp (except test files)
- [ ] Verify no remaining `fds_strerror` calls in src/*.cpp (except test files)

---

## Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Missing a call site | Grep verification step ensures completeness |
| Breaking macro functionality | Macros are NOT being changed; only wrapper functions |
| Namespace resolution issues | All files already include fds.h with namespace declarations |

---

## Not In Scope

The following are explicitly **not part of this subtask** (handled by sibling tasks):

1. Changes to function definitions (moving into namespace)
2. Changes to fds.h header
3. Changes to test files in tests/
4. Changes to tool files in tools/
5. Changes to macro definitions

---

## Appendix: Complete fds_* Call Inventory

### Wrapper Functions (to be updated)
- `fds_cursor_get`: env.cpp:252, freelist.cpp:171
- `fds_cursor_put`: txn.cpp:885
- `fds_strerror`: env.cpp:965, env.cpp:2672, env.cpp:2679

### Macros (no changes needed)
- `fds_cassert`: btree.cpp (3), cursor.cpp (6), dbi.cpp (1), freelist.cpp (1), node.cpp (7), page.cpp (7)
- `fds_tassert`: core.cpp (2), cursor.cpp (1), env.cpp (2), freelist.cpp (4), page.cpp (1), txn.cpp (1)
- `fds_strdup`: dbi.cpp (1), env.cpp (1)
- `fds_fname_destroy`: copy.cpp (1), env.cpp (1)
- `fds_mutex_consistent`: env.cpp (1)
