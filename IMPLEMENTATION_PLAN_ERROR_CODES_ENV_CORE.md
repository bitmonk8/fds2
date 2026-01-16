# Implementation Plan: Error Code Macro Replacements in env.cpp and core.cpp

## Overview

This document details the plan to replace error code macro usages (FDS_SUCCESS, FDS_NOTFOUND, etc.) with `fds::Error` enum class equivalents or integer literals in `src/env.cpp` and `src/core.cpp`.

## Current State Analysis

### fds.h Error Definitions (lines 437-485)

The `fds::Error` enum class is already defined:
```cpp
enum class Error : int {
    Success = 0,
    KeyExist = -30799,
    NotFound = -30798,
    PageNotFound = -30797,
    Corrupted = -30796,
    Panic = -30795,
    VersionMismatch = -30794,
    Invalid = -30793,
    MapFull = -30792,
    DbsFull = -30791,
    ReadersFull = -30790,
    TlsFull = -30789,
    TxnFull = -30788,
    CursorFull = -30787,
    PageFull = -30786,
    MapResized = -30785,
    Incompatible = -30784,
    BadRslot = -30783,
    BadTxn = -30782,
    BadValsize = -30781,
    BadDbi = -30780,
    Problem = -30779,
};
```

The backward-compatible macros still exist (lines 491-539):
```cpp
#define FDS_SUCCESS     0
#define FDS_KEYEXIST    (-30799)
// ... etc.
```

### Files to Modify

1. **src/env.cpp** - 56 occurrences
2. **src/core.cpp** - 20 occurrences

**Total: 76 occurrences**

---

## Detailed Changes

### Strategy

Since functions return `int` and callers compare against integer values, we have two options:

1. **Use `static_cast<int>(fds::Error::Success)`** - Explicit, type-safe, verbose
2. **Use integer literals directly** - `0` for success, use enum for errors

**Recommended approach**: Use `static_cast<int>(fds::Error::X)` for all error codes to maintain type safety and clarity. This aligns with the parent context recommendation.

However, for common patterns like `return 0` for success, we can use `0` directly since `Error::Success = 0`.

### Helper Pattern

Consider adding a helper to reduce verbosity (could be added to internal.h):
```cpp
namespace fds::internal {
    template<typename E>
    constexpr int to_int(E e) { return static_cast<int>(e); }
}
```

For this implementation, we'll use explicit `static_cast<int>(fds::Error::X)` to be consistent with the parent context's recommendation.

---

## src/env.cpp Changes (56 occurrences)

### Line 259: fds_tassert comparison
```cpp
// Before:
fds_tassert(txn, rc == FDS_NOTFOUND);
// After:
fds_tassert(txn, rc == static_cast<int>(fds::Error::NotFound));
```

### Line 274: Loop condition
```cpp
// Before:
for (; rc == FDS_SUCCESS; rc = cursor_sibling(&mc, 1)) {
// After:
for (; rc == static_cast<int>(fds::Error::Success); rc = cursor_sibling(&mc, 1)) {
// Note: Can also use rc == 0 since Success = 0
```

### Line 286: fds_tassert comparison
```cpp
// Before:
fds_tassert(txn, rc == FDS_NOTFOUND);
// After:
fds_tassert(txn, rc == static_cast<int>(fds::Error::NotFound));
```

### Line 406: Return statement
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
// Or simply: return 0;
```

### Line 435: Return statement
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 448: Variable initialization
```cpp
// Before:
int rc = FDS_SUCCESS;
// After:
int rc = static_cast<int>(fds::Error::Success);
// Or: int rc = 0;
```

### Line 573: Return statement
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 701: Return statement
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 751: Return statement (db_set_mapsize)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 765: Return statement (db_set_max_tables)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 779: Return statement (db_set_max_readers)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 791: Return statement (db_get_max_readers)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 807: Return statement (db_set_flags)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 821: Return statement (db_get_flags)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 834: Return statement (db_get_path)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 858: Return statement (db_set_assert)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 872: Return statement (db_get_fd)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 886: Return statement (db_get_max_keysize)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 982: Return statement (utf8_to_utf16)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 1023: Error assignment
```cpp
// Before:
rc = rc < 0 ? (int)ErrCode() : FDS_INVALID;
// After:
rc = rc < 0 ? (int)ErrCode() : static_cast<int>(fds::Error::Invalid);
```

### Line 1032: Return statement
```cpp
// Before:
return FDS_INVALID;
// After:
return static_cast<int>(fds::Error::Invalid);
```

### Line 1038: Return statement
```cpp
// Before:
return FDS_INVALID;
// After:
return static_cast<int>(fds::Error::Invalid);
```

### Line 1044: Return statement
```cpp
// Before:
return FDS_VERSION_MISMATCH;
// After:
return static_cast<int>(fds::Error::VersionMismatch);
```

### Line 1112: Assignment
```cpp
// Before:
rc = FDS_SUCCESS;
// After:
rc = static_cast<int>(fds::Error::Success);
```

### Line 1150: Return statement
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 1658: Return statement (db_setup_locks)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 1671: Return statement
```cpp
// Before:
return FDS_TLS_FULL;
// After:
return static_cast<int>(fds::Error::TlsFull);
```

### Line 1826: Return statement
```cpp
// Before:
return FDS_INVALID;
// After:
return static_cast<int>(fds::Error::Invalid);
```

### Line 1831: Return statement
```cpp
// Before:
return FDS_VERSION_MISMATCH;
// After:
return static_cast<int>(fds::Error::VersionMismatch);
```

### Line 1869: Return statement
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 1904, 1907, 1910, 1913: Return statements (db_open2 Windows)
```cpp
// Before:
return FDS_PROBLEM;
// After:
return static_cast<int>(fds::Error::Problem);
```

### Line 2029: Comparison
```cpp
// Before:
if (initMetaRc != FDS_SUCCESS) {
// After:
if (initMetaRc != static_cast<int>(fds::Error::Success)) {
// Or: if (initMetaRc != 0) {
```

### Line 2062: Return statement
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 2482: Return statement (table_stat0)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 2525: Return statement (db_info)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 2656: Ternary expression (reader_check)
```cpp
// Before:
return env->me_txns ? fds::internal::reader_check0(env, 0, dead) : FDS_SUCCESS;
// After:
return env->me_txns ? fds::internal::reader_check0(env, 0, dead) : static_cast<int>(fds::Error::Success);
```

### Line 2689: Variable initialization
```cpp
// Before:
int rc = FDS_SUCCESS;
// After:
int rc = static_cast<int>(fds::Error::Success);
```

### Line 2744: Assignment
```cpp
// Before:
rc = FDS_SUCCESS;
// After:
rc = static_cast<int>(fds::Error::Success);
```

### Line 2756: Assignment
```cpp
// Before:
rc = FDS_PANIC;
// After:
rc = static_cast<int>(fds::Error::Panic);
```

---

## src/core.cpp Changes (20 occurrences)

### Line 340: Return statement (rpage_get helper)
```cpp
// Before:
return FDS_SUCCESS;
// After:
return static_cast<int>(fds::Error::Success);
```

### Line 427: Return statement
```cpp
// Before:
return FDS_TXN_FULL;
// After:
return static_cast<int>(fds::Error::TxnFull);
```

### Line 516: Return statement
```cpp
// Before:
return FDS_MAP_FULL;
// After:
return static_cast<int>(fds::Error::MapFull);
```

### Line 555: Return statement
```cpp
// Before:
return FDS_TXN_FULL;
// After:
return static_cast<int>(fds::Error::TxnFull);
```

### Line 586: Return statement (get function)
```cpp
// Before:
return FDS_BAD_TXN;
// After:
return static_cast<int>(fds::Error::BadTxn);
```

### Line 763: Ternary expression (del function)
```cpp
// Before:
return (txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : FDS_BAD_TXN;
// After:
return (txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : static_cast<int>(fds::Error::BadTxn);
```

### Line 799: Ternary expression (put function)
```cpp
// Before:
return (txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : FDS_BAD_TXN;
// After:
return (txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : static_cast<int>(fds::Error::BadTxn);
```

---

## Comments Only (No Code Changes Needed)

The following lines contain error code macros only in comments/documentation and do NOT need changes:

### env.cpp comments:
- Line 386: "Returns FDS_SUCCESS or ENOMEM"
- Line 415: "Returns FDS_SUCCESS or system error code"
- Line 439: "Returns FDS_SUCCESS or system error code"
- Line 545: "Returns FDS_SUCCESS or ENOMEM"
- Line 590: "Returns FDS_SUCCESS or error"
- Line 713: "Returns FDS_SUCCESS or EINVAL"
- Line 755: "Returns FDS_SUCCESS or EINVAL"
- Line 769: "Returns FDS_SUCCESS or EINVAL"
- Line 783: "Returns FDS_SUCCESS or EINVAL"
- Line 795: "Returns FDS_SUCCESS or EINVAL"
- Line 811: "Returns FDS_SUCCESS or EINVAL"
- Line 825: "Returns FDS_SUCCESS or EINVAL"
- Line 847: "Returns FDS_SUCCESS or EINVAL"
- Line 862: "Returns FDS_SUCCESS or EINVAL"
- Line 876: "Returns FDS_SUCCESS or EINVAL"
- Line 958: "Returns FDS_SUCCESS, ENOMEM"
- Line 994: "Returns ENOENT for new file, FDS_INVALID for corrupt file"
- Line 1630: "Returns 0 on success, FDS_INVALID if magic mismatch"
- Line 1878: "Returns 0 on success, or error code (ENOENT for new env if read-only, FDS_PROBLEM on Windows)"
- Line 2469: "Always returns FDS_SUCCESS"

### core.cpp comments:
- Lines 264, 570-571, 749-750, 777-778: Documentation comments

**Decision**: Leave documentation comments as-is. They describe the API behavior using the public macro names which users may still reference.

---

## Implementation Order

1. **env.cpp first** (larger file, more changes)
2. **core.cpp second** (smaller file, fewer changes)

Within each file:
- Work top-to-bottom by line number
- Group related changes (e.g., all return statements in a function)

---

## Edge Cases and Considerations

### 1. Success comparisons
For `rc == FDS_SUCCESS` or `rc == 0`, both are equivalent since `Error::Success = 0`. Use:
- `rc == static_cast<int>(fds::Error::Success)` for explicit type safety
- `rc == 0` is also acceptable for success checks

### 2. Variable initializations
```cpp
int rc = FDS_SUCCESS;  // Can become:
int rc = 0;            // Simple and clear
// OR
int rc = static_cast<int>(fds::Error::Success);  // Explicit
```

### 3. Ternary expressions
Keep the structure, just replace the macro:
```cpp
return condition ? EACCES : static_cast<int>(fds::Error::BadTxn);
```

### 4. Lambda return values
The helper lambdas like `success_exit` and `fail_exit` return FDS_SUCCESS/error codes - these need updating too.

### 5. Namespace context
Both files already have `using namespace fds::internal;` at the top, so `fds::Error` must be fully qualified or we need to ensure the enum is accessible.

---

## Verification Steps

1. **Compile** - Ensure no type mismatches
2. **Grep check** - Run `grep -n "FDS_SUCCESS\|FDS_NOTFOUND\|FDS_.*" src/env.cpp src/core.cpp` to verify no macros remain in code (only in comments)
3. **Test** - Run the test suite to verify behavior unchanged

---

## Accurate Summary Table

| File | Total Occurrences | Code Changes | Comment-Only |
|------|-------------------|--------------|--------------|
| env.cpp | ~56 | ~36 | ~20 |
| core.cpp | ~20 | ~7 | ~13 |
| **Total** | **76** | **43** | **33** |

Note: The exact counts may vary based on actual grep results vs. the initial estimate of 76 occurrences. The plan covers all actual code usages that need modification.

---

## ACCURATE COUNTS (Verified via grep)

### Actual Code Changes Required

| File | Code Changes |
|------|--------------|
| env.cpp | 42 |
| core.cpp | 7 |
| **Total** | **49** |

### Exact Line Numbers for All Code Changes

**env.cpp (42 changes):**
```
Line 259:  fds_tassert(txn, rc == FDS_NOTFOUND);
Line 274:  for (; rc == FDS_SUCCESS; rc = cursor_sibling(&mc, 1)) {
Line 286:  fds_tassert(txn, rc == FDS_NOTFOUND);
Line 406:  return FDS_SUCCESS;
Line 435:  return FDS_SUCCESS;
Line 448:  int rc = FDS_SUCCESS;
Line 573:  return FDS_SUCCESS;
Line 701:  return FDS_SUCCESS;
Line 751:  return FDS_SUCCESS;
Line 765:  return FDS_SUCCESS;
Line 779:  return FDS_SUCCESS;
Line 791:  return FDS_SUCCESS;
Line 807:  return FDS_SUCCESS;
Line 821:  return FDS_SUCCESS;
Line 834:  return FDS_SUCCESS;
Line 858:  return FDS_SUCCESS;
Line 872:  return FDS_SUCCESS;
Line 886:  return FDS_SUCCESS;
Line 982:  return FDS_SUCCESS;
Line 1023: rc = rc < 0 ? (int)ErrCode() : FDS_INVALID;
Line 1032: return FDS_INVALID;
Line 1038: return FDS_INVALID;
Line 1044: return FDS_VERSION_MISMATCH;
Line 1112: rc = FDS_SUCCESS;
Line 1150: return FDS_SUCCESS;
Line 1658: return FDS_SUCCESS;
Line 1671: return FDS_TLS_FULL;
Line 1826: return FDS_INVALID;
Line 1831: return FDS_VERSION_MISMATCH;
Line 1869: return FDS_SUCCESS;
Line 1904: return FDS_PROBLEM;
Line 1907: return FDS_PROBLEM;
Line 1910: return FDS_PROBLEM;
Line 1913: return FDS_PROBLEM;
Line 2029: if (initMetaRc != FDS_SUCCESS) {
Line 2062: return FDS_SUCCESS;
Line 2482: return FDS_SUCCESS;
Line 2525: return FDS_SUCCESS;
Line 2656: return env->me_txns ? fds::internal::reader_check0(env, 0, dead) : FDS_SUCCESS;
Line 2689: int rc = FDS_SUCCESS;
Line 2744: rc = FDS_SUCCESS;
Line 2756: rc = FDS_PANIC;
```

**core.cpp (7 changes):**
```
Line 340:  return FDS_SUCCESS;
Line 427:  return FDS_TXN_FULL;
Line 516:  return FDS_MAP_FULL;
Line 555:  return FDS_TXN_FULL;
Line 586:  return FDS_BAD_TXN;
Line 763:  return (txn->mt_flags & ...) ? EACCES : FDS_BAD_TXN;
Line 799:  return (txn->mt_flags & ...) ? EACCES : FDS_BAD_TXN;
```

### Replacement Mappings

| Macro | Replacement |
|-------|-------------|
| `FDS_SUCCESS` | `static_cast<int>(fds::Error::Success)` or `0` |
| `FDS_NOTFOUND` | `static_cast<int>(fds::Error::NotFound)` |
| `FDS_INVALID` | `static_cast<int>(fds::Error::Invalid)` |
| `FDS_VERSION_MISMATCH` | `static_cast<int>(fds::Error::VersionMismatch)` |
| `FDS_TLS_FULL` | `static_cast<int>(fds::Error::TlsFull)` |
| `FDS_PROBLEM` | `static_cast<int>(fds::Error::Problem)` |
| `FDS_PANIC` | `static_cast<int>(fds::Error::Panic)` |
| `FDS_TXN_FULL` | `static_cast<int>(fds::Error::TxnFull)` |
| `FDS_MAP_FULL` | `static_cast<int>(fds::Error::MapFull)` |
| `FDS_BAD_TXN` | `static_cast<int>(fds::Error::BadTxn)` |

### Implementation Notes

1. For `return FDS_SUCCESS;` patterns, use `return 0;` for brevity (since Success = 0)
2. For comparisons like `rc == FDS_SUCCESS`, use `rc == 0` for brevity
3. For all other error codes, use the full `static_cast<int>(fds::Error::X)` pattern
4. Do NOT change error code references in comments - they document the API
