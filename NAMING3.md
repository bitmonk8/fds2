# FDS2 Naming Convention - Remaining Work

## Overview

Remove `fds_` prefix from internal functions already wrapped in `namespace fds::internal`.

Functions inside namespaces don't need prefixes - the namespace provides scoping.

## Target Transformation

```cpp
// Before (current state)
namespace fds::internal {
int fds_page_merge(FDS_cursor *csrc, FDS_cursor *cdst) { ... }
}

// After
namespace fds::internal {
int page_merge(FDS_cursor *csrc, FDS_cursor *cdst) { ... }
}
```

## Files Requiring Migration

| File | Functions | Notes |
|------|-----------|-------|
| core.cpp | 90 | Largest - public API wrappers |
| env.cpp | 82 | Environment operations |
| cursor.cpp | 59 | Cursor operations |
| txn.cpp | 54 | Transaction operations |
| copy.cpp | 27 | Copy/backup operations |
| dbi.cpp | 19 | Database handle operations |
| btree.cpp | 16 | B-tree split/merge/rebalance |
| page.cpp | 8 | Page allocation |
| util.cpp | 6 | Helper functions |
| platform.cpp | 2 | Platform abstractions |
| midl.cpp | 1 | ID list (legacy) |

**Total:** ~364 function definitions

## Namespace Mapping

| Scope | Namespace | Prefix Removal |
|-------|-----------|----------------|
| Translation-unit-local | `namespace { }` | Remove `fds_` entirely |
| Internal cross-TU | `namespace fds::internal { }` | Remove `fds_` entirely |
| Public API | `namespace fds { }` | Keep `fds_` for C compatibility |

## Constraints

- Public API functions in `lmdb.h` retain `fds_` prefix for C linkage
- Each file must compile after migration
- Update all call sites when renaming
- Headers (.h) and implementations (.cpp) must stay synchronized

## Execution Order

Suggested order (dependency-aware):
1. util.cpp (helpers, few dependencies)
2. platform.cpp (low-level, few dependencies)
3. midl.cpp (standalone ID list)
4. page.cpp (used by btree, cursor)
5. btree.cpp (uses page)
6. dbi.cpp (database handles)
7. txn.cpp (transactions)
8. cursor.cpp (uses txn, page)
9. env.cpp (environment)
10. copy.cpp (backup, uses env)
11. core.cpp (public API wrappers - last, touches everything)
