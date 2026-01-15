# Implementation Plan: Remove `fds_` Prefix from cursor.cpp Internal Functions

## Executive Summary

This document details the plan to remove the `fds_` prefix from ~18 internal functions in `cursor.cpp` and `cursor.h`, updating all call sites across the codebase while preserving the `fds_` prefix on public API functions.

## Scope Analysis

### Functions to Rename (Internal - namespace fds::internal)

| Current Name | New Name | Location | Declaration |
|--------------|----------|----------|-------------|
| `fds_cursor_pop` | `cursor_pop` | cursor.cpp:110 | cursor.h:215 |
| `fds_cursor_push` | `cursor_push` | cursor.cpp:132 | page.h:316 |
| `fds_cursor_sibling` | `cursor_sibling` | cursor.cpp:163 | cursor.h:226 |
| `fds_cursor_next` | `cursor_next` | cursor.cpp:221 | cursor.h:235 |
| `fds_cursor_prev` | `cursor_prev` | cursor.cpp:310 | cursor.h:244 |
| `fds_cursor_set` | `cursor_set` | cursor.cpp:396 | cursor.h:254 |
| `fds_cursor_first` | `cursor_first` | cursor.cpp:591 | cursor.h:263 |
| `fds_cursor_last` | `cursor_last` | cursor.cpp:639 | cursor.h:271 |
| `fds_cursor_touch` | `cursor_touch` | cursor.cpp:891 | cursor.h:301 |
| `fds_cursor_put_inner` | `cursor_put_inner` | cursor.cpp:925 | cursor.h:280 |
| `fds_cursor_del_inner` | `cursor_del_inner` | cursor.cpp:1485 | cursor.h:287 |
| `fds_cursor_del0` | `cursor_del0` | cursor.cpp:1607 | cursor.h:294 |
| `fds_cursor_init` | `cursor_init` | cursor.cpp:1716 | page.h:317 |
| `fds_cursor_unref` | `cursor_unref` | cursor.cpp:83 | page.h:505 |
| `fds_cursor_chk` | `cursor_chk` | cursor.cpp:1893 | cursor.h:308 |

**Total: 15 functions** (fds_cursor_chk is FDS_DEBUG only)

### Functions to KEEP with `fds_` Prefix (Public API)

These are public API functions, NOT in namespace fds::internal:

| Function | Line | Reason |
|----------|------|--------|
| `fds_cursor_get` | cursor.cpp:690 | Public API |
| `fds_cursor_put` | cursor.cpp:1463 | Public API wrapper |
| `fds_cursor_del` | cursor.cpp:1593 | Public API wrapper |
| `fds_cursor_open` | cursor.cpp:1749 | Public API |
| `fds_cursor_close` | cursor.cpp:1846 | Public API |
| `fds_cursor_renew` | cursor.cpp:1787 | Public API |
| `fds_cursor_count` | cursor.cpp:1807 | Public API |
| `fds_cursor_txn` | cursor.cpp:1870 | Public API |
| `fds_cursor_tid` | cursor.cpp:1879 | Public API |

## Files Affected

### Primary Files (definitions)
1. **cursor.cpp** - Function definitions
2. **cursor.h** - Declarations and using declarations
3. **page.h** - Declarations for push/init/unref

### Secondary Files (call sites)
4. **btree.cpp** - Uses cursor_pop, cursor_sibling
5. **copy.cpp** - Uses cursor_pop, cursor_init
6. **dbi.cpp** - Uses cursor_init, cursor_set, cursor_put_inner, cursor_del_inner, cursor_pop, cursor_sibling
7. **env.cpp** - Uses cursor_init, cursor_sibling
8. **freelist.cpp** - Uses cursor_init, cursor_first, cursor_del_inner, cursor_put_inner, cursor_next
9. **page.cpp** - Uses cursor_push, cursor_init
10. **txn.cpp** - Uses cursor_init

### Documentation Files (update references)
11. **cursor.md** - Documentation
12. **btree.md** - Documentation
13. **page.md** - Documentation
14. **CLAUDE.md** - Documentation

## Detailed Changes by File

### 1. cursor.h

**Lines to modify:**

```cpp
// Line 196: Update FDS_CURSOR_UNREF macro
#ifdef FDS_VL32
#define FDS_CURSOR_UNREF(mc, force) \
	(((force) || ((mc)->mc_flags & C_INITIALIZED)) \
	 ? cursor_unref(mc) \          // Changed from fds_cursor_unref
	 : (void)0)
#else
...

// Lines 215-309: Rename declarations
void cursor_pop(FDS_cursor *mc);                    // Was: fds_cursor_pop
int cursor_sibling(FDS_cursor *mc, int move_right); // Was: fds_cursor_sibling
int cursor_next(FDS_cursor *mc, FDS_val *key, FDS_val *data, FDS_cursor_op op);
int cursor_prev(FDS_cursor *mc, FDS_val *key, FDS_val *data, FDS_cursor_op op);
int cursor_set(FDS_cursor *mc, FDS_val *key, FDS_val *data, FDS_cursor_op op, int *exactp);
int cursor_first(FDS_cursor *mc, FDS_val *key, FDS_val *data);
int cursor_last(FDS_cursor *mc, FDS_val *key, FDS_val *data);
int cursor_put_inner(FDS_cursor *mc, FDS_val *key, FDS_val *data, unsigned int flags);
int cursor_del_inner(FDS_cursor *mc, unsigned int flags);
int cursor_del0(FDS_cursor *mc);
int cursor_touch(FDS_cursor *mc);
void cursor_chk(FDS_cursor *mc);  // FDS_DEBUG only

// Lines 314-327: Remove using declarations (no longer needed)
// DELETE these lines:
using fds::internal::fds_cursor_pop;
using fds::internal::fds_cursor_sibling;
using fds::internal::fds_cursor_next;
using fds::internal::fds_cursor_prev;
using fds::internal::fds_cursor_set;
using fds::internal::fds_cursor_first;
using fds::internal::fds_cursor_last;
using fds::internal::fds_cursor_put_inner;
using fds::internal::fds_cursor_del_inner;
using fds::internal::fds_cursor_del0;
using fds::internal::fds_cursor_touch;
using fds::internal::fds_cursor_chk;
```

### 2. page.h

**Lines to modify:**

```cpp
// Lines 316-317: Rename declarations
int cursor_push(FDS_cursor *mc, FDS_page *mp);     // Was: fds_cursor_push
void cursor_init(FDS_cursor *mc, FDS_txn *txn, FDS_tid dbi, FDS_xcursor *mx);  // Was: fds_cursor_init

// Lines 322-323: Remove using declarations
// DELETE:
using fds::internal::fds_cursor_push;
using fds::internal::fds_cursor_init;

// Line 505: Rename declaration
void cursor_unref(FDS_cursor *mc);  // Was: fds_cursor_unref

// Line 509: Remove using declaration
// DELETE:
using fds::internal::fds_cursor_unref;

// Line 516: Update FDS_PAGE_UNREF macro (if cursor_unref is called)
// No change needed - this calls fds_page_unref, not cursor_unref
```

### 3. cursor.cpp

**Function definition renames (15 total):**

| Line | Current | New |
|------|---------|-----|
| 83 | `fds_cursor_unref` | `cursor_unref` |
| 110 | `fds_cursor_pop` | `cursor_pop` |
| 132 | `fds_cursor_push` | `cursor_push` |
| 163 | `fds_cursor_sibling` | `cursor_sibling` |
| 221 | `fds_cursor_next` | `cursor_next` |
| 310 | `fds_cursor_prev` | `cursor_prev` |
| 396 | `fds_cursor_set` | `cursor_set` |
| 591 | `fds_cursor_first` | `cursor_first` |
| 639 | `fds_cursor_last` | `cursor_last` |
| 891 | `fds_cursor_touch` | `cursor_touch` |
| 925 | `fds_cursor_put_inner` | `cursor_put_inner` |
| 1485 | `fds_cursor_del_inner` | `cursor_del_inner` |
| 1607 | `fds_cursor_del0` | `cursor_del0` |
| 1716 | `fds_cursor_init` | `cursor_init` |
| 1893 | `fds_cursor_chk` | `cursor_chk` |

**Internal call sites within cursor.cpp:**

| Line | Change |
|------|--------|
| 173 | `fds_cursor_pop(mc)` -> `cursor_pop(mc)` |
| 181 | `fds_cursor_sibling(mc, move_right)` -> `cursor_sibling(mc, move_right)` |
| 209 | `fds_cursor_push(mc, mp)` -> `cursor_push(mc, mp)` |
| 227 | `fds_cursor_first(mc, key, data)` -> `cursor_first(mc, key, data)` |
| 241 | `fds_cursor_next(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_next(...)` |
| 267 | `fds_cursor_sibling(mc, 1)` -> `cursor_sibling(mc, 1)` |
| 292 | `fds_cursor_first(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_first(...)` |
| 313 | `fds_cursor_last(mc, key, data)` -> `cursor_last(mc, key, data)` |
| 326 | `fds_cursor_prev(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_prev(...)` |
| 352 | `fds_cursor_sibling(mc, 0)` -> `cursor_sibling(mc, 0)` |
| 378 | `fds_cursor_last(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_last(...)` |
| 522 | `fds_cursor_sibling(mc, 1)` -> `cursor_sibling(mc, 1)` |
| 546 | `fds_cursor_first(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_first(...)` |
| 550 | `fds_cursor_set(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_set(...)` |
| 621 | `fds_cursor_first(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_first(...)` |
| 667 | `fds_cursor_last(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_last(...)` |
| 749 | `fds_cursor_set(mc, ...)` -> `cursor_set(mc, ...)` |
| 776 | `fds_cursor_next(mc, ...)` -> `cursor_next(mc, ...)` |
| 801 | `fds_cursor_last(mc, ...)` -> `cursor_last(mc, ...)` |
| 807 | `fds_cursor_sibling(mx, 0)` -> `cursor_sibling(mx, 0)` |
| 818 | `fds_cursor_next(mc, ...)` -> `cursor_next(mc, ...)` |
| 823 | `fds_cursor_prev(mc, ...)` -> `cursor_prev(mc, ...)` |
| 826 | `fds_cursor_first(mc, ...)` -> `cursor_first(mc, ...)` |
| 829 | `mfunc = fds_cursor_first` -> `mfunc = cursor_first` |
| 860 | `fds_cursor_last(mc, ...)` -> `cursor_last(mc, ...)` |
| 863 | `mfunc = fds_cursor_last` -> `mfunc = cursor_last` |
| 901 | `fds_cursor_init(&mc2, ...)` -> `cursor_init(&mc2, ...)` |
| 993 | `fds_cursor_last(mc, &k2, &d2)` -> `cursor_last(mc, &k2, &d2)` |
| 1005 | `fds_cursor_set(mc, ...)` -> `cursor_set(mc, ...)` |
| 1038 | `fds_cursor_push(mc, np)` -> `cursor_push(mc, np)` |
| 1048 | `fds_cursor_touch(mc)` -> `cursor_touch(mc)` |
| 1389 | `fds_cursor_put_inner(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_put_inner(...)` |
| 1417 | `fds_cursor_put_inner(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_put_inner(...)` |
| 1468 | `fds_cursor_put_inner(mc, ...)` -> `cursor_put_inner(mc, ...)` |
| 1500 | `fds_cursor_touch(mc)` -> `cursor_touch(mc)` |
| 1508 | `fds_cursor_del0(mc)` -> `cursor_del0(mc)` |
| 1521 | `fds_cursor_del_inner(&mc->mc_xcursor->mx_cursor, ...)` -> `cursor_del_inner(...)` |
| 1584 | `fds_cursor_del0(mc)` -> `cursor_del0(mc)` |
| 1597 | `fds_cursor_del_inner(mc, flags)` -> `cursor_del_inner(mc, flags)` |
| 1666 | `fds_cursor_sibling(m3, 1)` -> `cursor_sibling(m3, 1)` |
| 1691 | `fds_cursor_first(&m3->mc_xcursor->mx_cursor, ...)` -> `cursor_first(...)` |
| 1767 | `fds_cursor_init(mc, ...)` -> `cursor_init(mc, ...)` |
| 1798 | `fds_cursor_init(mc, ...)` -> `cursor_init(mc, ...)` |

**Update comments and documentation within cursor.cpp:**

| Line | Type | Change |
|------|------|--------|
| 8-16 | Comment | Update function list in file header |
| 688 | Comment | Update reference |
| 1459-1461 | Comment | Update wrapper description |
| 1514 | Comment | `fds_cursor_del0()` -> `cursor_del0()` |
| 1589-1591 | Comment | Update wrapper description |
| 1602 | Comment | `#fds_cursor_del()` -> `#cursor_del()` |

### 4. btree.cpp

**Call sites:**

| Line | Change |
|------|--------|
| 189 | `fds_cursor_pop(cdst)` -> `cursor_pop(cdst)` |
| 647 | `fds_cursor_sibling(mc, 0)` -> `cursor_sibling(mc, 0)` |
| 656 | Comment: `fds_cursor_sibling()` -> `cursor_sibling()` |

### 5. copy.cpp

**Call sites:**

| Line | Change |
|------|--------|
| 337 | `fds_cursor_pop(&mc)` -> `cursor_pop(&mc)` |
| 448 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |

### 6. dbi.cpp

**Call sites:**

| Line | Change |
|------|--------|
| 147 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |
| 150 | `fds_cursor_set(&mc, ...)` -> `cursor_set(&mc, ...)` |
| 177 | `fds_cursor_put_inner(&mc, ...)` -> `cursor_put_inner(&mc, ...)` |
| 259 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |
| 345 | `fds_cursor_pop(mc)` -> `cursor_pop(mc)` |
| 417 | `fds_cursor_sibling(mc, 1)` -> `cursor_sibling(mc, 1)` |
| 431 | `fds_cursor_pop(mc)` -> `cursor_pop(mc)` |
| 525 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |
| 540 | `fds_cursor_set(&mc, ...)` -> `cursor_set(&mc, ...)` |
| 552 | `fds_cursor_del_inner(&mc, ...)` -> `cursor_del_inner(&mc, ...)` |

### 7. env.cpp

**Call sites:**

| Line | Change |
|------|--------|
| 23 | Comment: Update include comment |
| 257 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |
| 267 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |
| 275 | `fds_cursor_sibling(&mc, 1)` -> `cursor_sibling(&mc, 1)` |

### 8. freelist.cpp

**Call sites:**

| Line | Change |
|------|--------|
| 160 | `fds_cursor_init(&m2, ...)` -> `cursor_init(&m2, ...)` |
| 312 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |
| 379 | `fds_cursor_first(&mc, ...)` -> `cursor_first(&mc, ...)` |
| 385 | `fds_cursor_del_inner(&mc, 0)` -> `cursor_del_inner(&mc, 0)` |
| 405 | `fds_cursor_put_inner(&mc, ...)` -> `cursor_put_inner(&mc, ...)` |
| 454 | `fds_cursor_put_inner(&mc, ...)` -> `cursor_put_inner(&mc, ...)` |
| 494 | `fds_cursor_first(&mc, ...)` -> `cursor_first(&mc, ...)` |
| 495 | `fds_cursor_next(&mc, ...)` -> `cursor_next(&mc, ...)` |
| 509 | `fds_cursor_put_inner(&mc, ...)` -> `cursor_put_inner(&mc, ...)` |

### 9. page.cpp

**Call sites:**

| Line | Change |
|------|--------|
| 1068 | `fds_cursor_push(mc, mp)` -> `cursor_push(mc, mp)` |
| 1120 | `fds_cursor_push(mc, mp)` -> `cursor_push(mc, mp)` |
| 1138 | Comment: `#fds_cursor_first()` -> `#cursor_first()` |
| 1157 | `fds_cursor_init(&mc2, ...)` -> `cursor_init(&mc2, ...)` |

### 10. txn.cpp

**Call sites:**

| Line | Change |
|------|--------|
| 877 | `fds_cursor_init(&mc, ...)` -> `cursor_init(&mc, ...)` |

### 11. Documentation Files

**cursor.md:**
- Line 36-37: Update function names
- Line 40-42: Update function names

**btree.md:**
- Line 102: Update function references

**page.md:**
- Line 41: Update example

**CLAUDE.md:**
- Line 314: Update call hierarchy

## Implementation Order

1. **Phase 1: Header Files**
   - Update cursor.h declarations
   - Update page.h declarations
   - Remove using declarations from both headers

2. **Phase 2: cursor.cpp**
   - Rename all function definitions (15 functions)
   - Update all internal call sites (~45 call sites)
   - Update comments

3. **Phase 3: Other Source Files**
   - btree.cpp (3 changes)
   - copy.cpp (2 changes)
   - dbi.cpp (10 changes)
   - env.cpp (4 changes)
   - freelist.cpp (9 changes)
   - page.cpp (4 changes)
   - txn.cpp (1 change)

4. **Phase 4: Documentation**
   - cursor.md
   - btree.md
   - page.md
   - CLAUDE.md

5. **Phase 5: Verification**
   - Compile and check for errors
   - Grep for remaining `fds_cursor_` references in internal namespace
   - Verify public API functions still have `fds_` prefix

## Edge Cases and Special Handling

### 1. FDS_CURSOR_UNREF Macro (cursor.h:194-200)

The macro references `fds_cursor_unref`. Must update to `cursor_unref`:

```cpp
#ifdef FDS_VL32
#define FDS_CURSOR_UNREF(mc, force) \
	(((force) || ((mc)->mc_flags & C_INITIALIZED)) \
	 ? cursor_unref(mc) \
	 : (void)0)
#else
#define FDS_CURSOR_UNREF(mc, force) ((void)0)
#endif
```

### 2. Function Pointer Assignment (cursor.cpp:829, 863)

```cpp
// Line 829
mfunc = cursor_first;  // Was: fds_cursor_first

// Line 863
mfunc = cursor_last;   // Was: fds_cursor_last
```

The function pointer type declaration at line 695 is already generic:
```cpp
int (*mfunc)(FDS_cursor *mc, FDS_val *key, FDS_val *data) = nullptr;
```

### 3. FDS_DEBUG Conditional (cursor_chk)

The function `fds_cursor_chk` and its using declaration are wrapped in `#if FDS_DEBUG`. Both the definition and declaration must be renamed together.

### 4. VL32 Conditional (cursor_unref)

The function `fds_cursor_unref` is only defined when `FDS_VL32` is defined. The declaration in page.h is also conditional. Both must be renamed together.

### 5. Comments Referencing Old Names

Several comments reference the old function names. These should be updated for consistency but are not critical to compilation.

## Verification Checklist

After implementation, verify:

- [ ] No `fds_cursor_pop` in namespace fds::internal
- [ ] No `fds_cursor_push` in namespace fds::internal
- [ ] No `fds_cursor_sibling` in namespace fds::internal
- [ ] No `fds_cursor_next` in namespace fds::internal
- [ ] No `fds_cursor_prev` in namespace fds::internal
- [ ] No `fds_cursor_set` in namespace fds::internal
- [ ] No `fds_cursor_first` in namespace fds::internal
- [ ] No `fds_cursor_last` in namespace fds::internal
- [ ] No `fds_cursor_touch` in namespace fds::internal
- [ ] No `fds_cursor_put_inner` in namespace fds::internal
- [ ] No `fds_cursor_del_inner` in namespace fds::internal
- [ ] No `fds_cursor_del0` in namespace fds::internal
- [ ] No `fds_cursor_init` in namespace fds::internal
- [ ] No `fds_cursor_unref` in namespace fds::internal
- [ ] No `fds_cursor_chk` in namespace fds::internal
- [ ] Public API functions still named `fds_cursor_get`, `fds_cursor_put`, `fds_cursor_del`, `fds_cursor_open`, `fds_cursor_close`, `fds_cursor_renew`, `fds_cursor_count`, `fds_cursor_txn`, `fds_cursor_tid`
- [ ] No using declarations for renamed functions remain
- [ ] Code compiles successfully
- [ ] All tests pass

## Risk Assessment

| Risk | Impact | Mitigation |
|------|--------|------------|
| Missing call site | Build failure | Compiler will catch; grep verification |
| Breaking public API | High | Only rename functions in fds::internal namespace |
| Incomplete using declaration removal | Warning/build issue | Systematic removal in step 1 |
| Documentation out of sync | Low | Update as part of Phase 4 |

## Summary Statistics

- **Functions renamed:** 15
- **Files modified:** 14 (10 source + 4 documentation)
- **Call sites updated:** ~80
- **Using declarations removed:** 15
- **Public API functions unchanged:** 9
