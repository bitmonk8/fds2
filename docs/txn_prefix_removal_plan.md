# Detailed Implementation Plan: Remove `fds_` Prefix from txn.cpp Internal Functions

## Executive Summary

This document details the complete plan for removing the `fds_` prefix from internal functions in `txn.cpp` and `txn.h`, updating all call sites across the codebase.

**Scope:** 6 internal functions to rename, ~35 call sites to update across 3 files

---

## 1. Functions to Rename

### 1.1 Complete Function List

| # | Current Name | New Name | Namespace | Location (Definition) |
|---|--------------|----------|-----------|----------------------|
| 1 | `fds_cursors_close` | `cursors_close` | `fds::internal` | txn.cpp:90-124 |
| 2 | `fds_txn_renew0` | `txn_renew0` | `fds::internal` | txn.cpp:141-285 |
| 3 | `fds_dbis_update` | `dbis_update` | `fds::internal` | txn.cpp:478-502 |
| 4 | `fds_txn_end` | `txn_end` | `fds::internal` | txn.cpp:520-612 |
| 5 | `fds_txn_abort_inner` | `txn_abort_inner` | `fds::internal` | txn.cpp:649-658 |
| 6 | `fds_txn_commit_inner` | `txn_commit_inner` | `fds::internal` | txn.cpp:690-952 |

### 1.2 Functions NOT to Rename (Public API - Keep `fds_` Prefix)

These functions are in global namespace and are public API:

| Function | Location | Reason to Keep Prefix |
|----------|----------|----------------------|
| `fds_txn_renew` | txn.cpp:298-310 | Public API (C linkage) |
| `fds_txn_begin` | txn.cpp:324-438 | Public API (C linkage) |
| `fds_txn_db` | txn.cpp:448-452 | Public API (C linkage) |
| `fds_txn_id` | txn.cpp:459-463 | Public API (C linkage) |
| `fds_txn_reset` | txn.cpp:626-636 | Public API (C linkage) |
| `fds_txn_abort` | txn.cpp:671-675 | Public API (C linkage) |
| `fds_txn_commit` | txn.cpp:965-969 | Public API (C linkage) |

### 1.3 Already Correct (No Prefix)

| Function | Location | Status |
|----------|----------|--------|
| `cursor_shadow` | txn.cpp:45-78 | Already correct - no `fds_` prefix |

---

## 2. Files Affected

### 2.1 Primary Files (txn module)

| File | Changes Required |
|------|------------------|
| `src/txn.cpp` | Function definitions + ~27 internal call sites |
| `src/txn.h` | Function declarations + using declarations |

### 2.2 Secondary Files (external callers)

| File | Changes Required |
|------|------------------|
| `src/copy.cpp` | 4 call sites (lines 420, 508, 512, 519) |

---

## 3. Detailed Call Site Analysis

### 3.1 Call Sites in txn.cpp

#### `fds_cursors_close` → `cursors_close` (3 call sites)
```
Line 552: fds_cursors_close(txn, 0);           // in txn_end
Line 741: fds_cursors_close(txn, 1);           // in txn_commit_inner
Line 863: fds_cursors_close(txn, 0);           // in txn_commit_inner
```

#### `fds_txn_renew0` → `txn_renew0` (2 call sites)
```
Line 303: const int rc = fds_txn_renew0(txn);  // in fds_txn_renew (public API)
Line 420: rc = fds_txn_renew0(txn);            // in fds_txn_begin (public API)
```

#### `fds_dbis_update` → `dbis_update` (1 call site)
```
Line 528: fds_dbis_update(txn, static_cast<int>(mode & FDS_END_UPDATE));  // in txn_end
```

#### `fds_txn_end` → `txn_end` (7 call sites)
```
Line 283: fds_txn_end(txn, new_notls /*...*/ | FDS_END_FAIL_BEGIN);  // in txn_renew0
Line 416: fds_txn_end(txn, FDS_END_FAIL_BEGINCHILD);                 // in fds_txn_begin (public)
Line 635: fds_txn_end(txn, FDS_END_RESET);                           // in fds_txn_reset (public)
Line 657: fds_txn_end(txn, FDS_END_ABORT|FDS_END_SLOT|FDS_END_FREE); // in txn_abort_inner
Line 709: fds_txn_end(txn, end_mode);                                // in txn_commit_inner
Line 867: fds_txn_end(txn, end_mode);                                // in txn_commit_inner
Line 950: fds_txn_end(txn, end_mode);                                // in txn_commit_inner
```

#### `fds_txn_abort_inner` → `txn_abort_inner` (13 call sites)
```
Line 655: fds_txn_abort_inner(txn->mt_child);  // recursive call in txn_abort_inner
Line 674: fds_txn_abort_inner(txn);            // in fds_txn_abort (public API)
Line 699: int rc = fds_txn_commit_inner(txn->mt_child);  // [this is commit_inner, not abort]
Line 701: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 717: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 729: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 859: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 883: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 890: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 900: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 916: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 924: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 932: fds_txn_abort_inner(txn);            // in txn_commit_inner
Line 943: fds_txn_abort_inner(txn);            // in txn_commit_inner
```

#### `fds_txn_commit_inner` → `txn_commit_inner` (2 call sites)
```
Line 699: int rc = fds_txn_commit_inner(txn->mt_child);  // recursive in txn_commit_inner
Line 968: return fds_txn_commit_inner(txn);              // in fds_txn_commit (public API)
```

### 3.2 Call Sites in copy.cpp

```
Line 420: auto txn_guard = make_scope_exit([txn]{ fds_txn_abort_inner(txn); });
Line 508: auto txn_guard = make_scope_exit([txn]{ fds_txn_abort_inner(txn); });
Line 512: fds_txn_end(txn, FDS_END_RESET_TMP);
Line 519: rc = fds_txn_renew0(txn);
```

### 3.3 Declarations in txn.h

```
Line 453: void fds_txn_end(FDS_txn *txn, unsigned mode);
Line 459: int fds_txn_renew0(FDS_txn *txn);
Line 465: int fds_txn_commit_inner(FDS_txn *txn);
Line 470: void fds_txn_abort_inner(FDS_txn *txn);
Line 480: void fds_dbis_update(FDS_txn *txn, int keep);
Line 497: void fds_cursors_close(FDS_txn *txn, unsigned merge);
```

### 3.4 Using Declarations in txn.h (to remove)

```
Line 502: using fds::internal::fds_txn_end;
Line 503: using fds::internal::fds_txn_renew0;
Line 504: using fds::internal::fds_txn_commit_inner;
Line 505: using fds::internal::fds_txn_abort_inner;
Line 506: using fds::internal::fds_dbis_update;
Line 507: using fds::internal::fds_cursors_close;
```

---

## 4. Implementation Order

### Phase 1: Update txn.h Declarations

**Order matters:** Update header first so changes are visible when compiling .cpp files.

1. **Rename function declarations** (lines 453-497):
   - `fds_txn_end` → `txn_end`
   - `fds_txn_renew0` → `txn_renew0`
   - `fds_txn_commit_inner` → `txn_commit_inner`
   - `fds_txn_abort_inner` → `txn_abort_inner`
   - `fds_dbis_update` → `dbis_update`
   - `fds_cursors_close` → `cursors_close`

2. **Remove using declarations** (lines 502-507):
   - Delete all 6 `using fds::internal::fds_*` lines
   - These are no longer needed once the prefix is removed

### Phase 2: Update txn.cpp Definitions

3. **Rename function definitions**:
   - Line 90: `fds_cursors_close` → `cursors_close`
   - Line 141: `fds_txn_renew0` → `txn_renew0`
   - Line 478: `fds_dbis_update` → `dbis_update`
   - Line 520: `fds_txn_end` → `txn_end`
   - Line 649: `fds_txn_abort_inner` → `txn_abort_inner`
   - Line 690: `fds_txn_commit_inner` → `txn_commit_inner`

4. **Update all call sites within txn.cpp** (~27 call sites as listed above)

### Phase 3: Update copy.cpp Call Sites

5. **Update 4 call sites in copy.cpp**:
   - Line 420: `fds_txn_abort_inner` → `txn_abort_inner`
   - Line 508: `fds_txn_abort_inner` → `txn_abort_inner`
   - Line 512: `fds_txn_end` → `txn_end`
   - Line 519: `fds_txn_renew0` → `txn_renew0`

### Phase 4: Update Comments/Documentation

6. **Update comment references** (optional but recommended):
   - Line 135 (txn.cpp): Comment references `fds_txn_end()`
   - Line 296 (txn.cpp): Comment references `fds_txn_renew0()`
   - Line 472 (txn.cpp): Comment references `fds_txn_end()`
   - Line 511 (txn.cpp): Comment references `fds_dbis_update()`
   - Line 623 (txn.cpp): Comment references `fds_txn_end()`
   - Line 646 (txn.cpp): Comment references `fds_txn_end()`
   - Line 669 (txn.cpp): Comment references `fds_txn_abort_inner()`
   - Line 688 (txn.cpp): Comment references `fds_txn_abort_inner()`
   - Line 695 (txn.cpp): Comment references `fds_txn_end()`
   - Line 963 (txn.cpp): Comment references `fds_txn_commit_inner()`

---

## 5. Edge Cases and Special Considerations

### 5.1 Namespace Qualification

**Important:** Some call sites are in public API functions (global namespace) while calling internal functions. After removing the prefix, these calls need proper namespace qualification:

| Caller | Namespace | Target Function | Required Qualification |
|--------|-----------|-----------------|----------------------|
| `fds_txn_renew` | global | `txn_renew0` | `fds::internal::txn_renew0` or unqualified if within using scope |
| `fds_txn_begin` | global | `txn_renew0`, `txn_end` | Need `fds::internal::` prefix |
| `fds_txn_reset` | global | `txn_end` | Need `fds::internal::` prefix |
| `fds_txn_abort` | global | `txn_abort_inner` | Need `fds::internal::` prefix |
| `fds_txn_commit` | global | `txn_commit_inner` | Need `fds::internal::` prefix |

**Solution:** The using declarations at file scope (lines 502-507) currently bring these into global scope. After removing them, we need to either:
- **Option A:** Keep using declarations but with new names (recommended for compatibility)
- **Option B:** Fully qualify all calls from global namespace functions

**Recommended approach:** Keep the using declarations but rename them:
```cpp
using fds::internal::txn_end;
using fds::internal::txn_renew0;
using fds::internal::txn_commit_inner;
using fds::internal::txn_abort_inner;
using fds::internal::dbis_update;
using fds::internal::cursors_close;
```

### 5.2 copy.cpp Namespace Context

`copy.cpp` has `using namespace fds::internal;` at line 34. This brings all internal namespace symbols into scope, so after renaming:
- Line 420: Lambda will resolve `txn_abort_inner` automatically
- Line 508: Lambda will resolve `txn_abort_inner` automatically
- Line 512: Will resolve `txn_end` automatically
- Line 519: Will resolve `txn_renew0` automatically

**No additional namespace qualification needed in copy.cpp** - the `using namespace fds::internal;` directive handles resolution.

### 5.3 Forward Declarations

Check if any forward declarations need updating (none found in current analysis).

---

## 6. Verification Checklist

After implementation, verify:

- [ ] `txn.h` has no `fds_` prefix on internal function declarations
- [ ] `txn.cpp` has no `fds_` prefix on internal function definitions
- [ ] All call sites in `txn.cpp` updated (27 sites)
- [ ] All call sites in `copy.cpp` updated (4 sites)
- [ ] Using declarations updated or removed
- [ ] Code compiles without errors
- [ ] No linker errors (symbol resolution)
- [ ] Tests pass

---

## 7. Complete Change Summary

### txn.h Changes

| Line | Old | New |
|------|-----|-----|
| 453 | `void fds_txn_end(...)` | `void txn_end(...)` |
| 459 | `int fds_txn_renew0(...)` | `int txn_renew0(...)` |
| 465 | `int fds_txn_commit_inner(...)` | `int txn_commit_inner(...)` |
| 470 | `void fds_txn_abort_inner(...)` | `void txn_abort_inner(...)` |
| 480 | `void fds_dbis_update(...)` | `void dbis_update(...)` |
| 497 | `void fds_cursors_close(...)` | `void cursors_close(...)` |
| 502-507 | `using fds::internal::fds_*` | `using fds::internal::*` (rename) or DELETE |

### txn.cpp Definition Changes

| Line | Old | New |
|------|-----|-----|
| 90 | `fds_cursors_close(...)` | `cursors_close(...)` |
| 141 | `fds_txn_renew0(...)` | `txn_renew0(...)` |
| 478 | `fds_dbis_update(...)` | `dbis_update(...)` |
| 520 | `fds_txn_end(...)` | `txn_end(...)` |
| 649 | `fds_txn_abort_inner(...)` | `txn_abort_inner(...)` |
| 690 | `fds_txn_commit_inner(...)` | `txn_commit_inner(...)` |

### txn.cpp Call Site Changes (27 sites)

All instances of `fds_cursors_close`, `fds_txn_renew0`, `fds_dbis_update`, `fds_txn_end`, `fds_txn_abort_inner`, `fds_txn_commit_inner` in txn.cpp updated to remove `fds_` prefix.

### copy.cpp Call Site Changes (4 sites)

| Line | Old | New |
|------|-----|-----|
| 420 | `fds_txn_abort_inner(txn)` | `txn_abort_inner(txn)` |
| 508 | `fds_txn_abort_inner(txn)` | `txn_abort_inner(txn)` |
| 512 | `fds_txn_end(txn, ...)` | `txn_end(txn, ...)` |
| 519 | `fds_txn_renew0(txn)` | `txn_renew0(txn)` |

---

## 8. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Missing call site | Low | High (compile error) | Comprehensive grep search completed |
| Namespace resolution issues | Medium | Medium | Keep using declarations with new names |
| Breaking public API | None | N/A | Public API functions retain `fds_` prefix |
| Linker errors | Low | High | Verify header/impl match exactly |

---

## 9. Documentation Updates

The following documentation files reference these function names and should be updated:

1. `src/txn.md` - Multiple references to internal function names
2. `docs/fds_prefix_removal_analysis.md` - Analysis document (update status)

---

## 10. Estimated Effort

- **txn.h changes:** 12 lines (6 declarations + 6 using declarations)
- **txn.cpp changes:** ~33 lines (6 definitions + 27 call sites)
- **copy.cpp changes:** 4 lines
- **Total:** ~49 line changes
- **Estimated time:** 15-30 minutes for implementation, 15 minutes for verification
