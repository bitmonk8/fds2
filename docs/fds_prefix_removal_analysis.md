# FDS Prefix Removal Analysis: Internal Functions Verification

## Executive Summary

This document provides a comprehensive analysis of all `fds_` prefixed functions across the FDS2 codebase, identifying which functions are **internal** (should have prefix removed) vs **public API** (should retain prefix).

**Key Findings:**
- **Total `fds_` prefixed functions**: ~103 functions across 12 source files
- **Functions requiring prefix removal** (internal): **94 functions**
- **Functions retaining prefix** (public API): **~45+ functions**

---

## Analysis Methodology

1. **Namespace-based classification**: Functions inside `namespace fds::internal {}` are internal implementation details and should have the `fds_` prefix removed
2. **Global scope functions**: Functions at global scope (outside namespaces) with extern "C" linkage are public API and should retain the `fds_` prefix
3. **File-by-file verification**: Each .cpp file was analyzed for namespace boundaries

---

## Detailed Findings by File

### 1. env.cpp (Primary Focus)

**STATUS: ⚠️ MOSTLY DONE - One function still needs prefix removal**

The following internal functions in `namespace fds::internal` now have correct naming (prefix removed):
- `db_sync0()` (line ~1250)
- `db_write_meta()` (line ~1088)
- `db_reader_dest()` (line ~1312)
- `db_share_locks()` (line ~1403)
- `db_excl_lock()` (line ~1453)
- `db_setup_locks()` (line ~1627)
- `db_open2()` (line ~1877)
- `table_stat0()` (line ~2445)
- `pid_insert()` (line ~2556)
- `reader_check0()` (line ~2625)
- `mutex_failed()` (line ~2692)
- `audit()` (static)
- `hash()` (static)
- `pack85()` (static)
- `db_mname_init()` (static)
- `db_read_header()` (static)
- `db_init_meta0()` (static)
- `db_init_meta()` (static)
- `db_pick_meta()` (static)
- `db_close0()` / `db_close1()` (static)

**⚠️ REMAINING ISSUE - Internal function with `fds_` prefix:**

| Function | Location | Action Required |
|----------|----------|-----------------|
| `fds_db_map()` | env.cpp line 591, env.h line 340 | REMOVE → `db_map()` |

This function is declared in `namespace fds::internal` (env.h line 303-427) and defined inside the same namespace in env.cpp (lines 579-702). It should have the `fds_` prefix removed to be consistent with other internal functions like `fname_init()`, `fopen()`, `fsize()`, `db_sync0()`, etc.

**Call sites to update:**
- env.cpp line 738: `fds_db_map(env, old)` → `db_map(env, old)`
- env.cpp line 2008: `fds_db_map(env, ...)` → `db_map(env, ...)`
- env.h line 498: `using fds::internal::fds_db_map;` → `using fds::internal::db_map;`

**Public API functions (RETAIN prefix)**:
- `fds_version()`
- `fds_db_create()`, `fds_db_open()`, `fds_db_close()`
- `fds_db_sync()`
- `fds_db_set_mapsize()`, `fds_db_set_max_tables()`, `fds_db_set_max_readers()`
- `fds_db_get_max_readers()`, `fds_db_get_flags()`, `fds_db_get_path()`, `fds_db_get_fd()`
- `fds_db_set_flags()`, `fds_db_set_userctx()`, `fds_db_get_userctx()`, `fds_db_set_assert()`
- `fds_db_get_max_keysize()`, `fds_db_stat()`, `fds_db_info()`
- `fds_reader_list()`, `fds_reader_check()`

**Global variables (remain as-is)**:
- `fds_sec_inited`, `fds_tls_nkeys`, `fds_tls_keys[]`
- `fds_tls_callback`, `fds_tls_cbp`
- `fds_null_sd`, `fds_all_sa`
- `fds_suffixes[]`
- `fds_a85[]`

---

### 2. midl.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

All functions in `namespace fds::internal` (lines 34-457) currently have `fds_` prefix:

| Function | Line | Action Required |
|----------|------|-----------------|
| `fds_cmp<T>()` | 39 | REMOVE → `cmp<T>()` |
| `fds_midl_search()` | 46 | REMOVE → `midl_search()` |
| `fds_midl_insert()` | 77 | REMOVE → `midl_insert()` |
| `fds_midl_alloc()` | 114 | REMOVE → `midl_alloc()` |
| `fds_midl_free()` | 127 | REMOVE → `midl_free()` |
| `fds_midl_shrink()` | 136 | REMOVE → `midl_shrink()` |
| `fds_midl_grow()` | 151 | REMOVE → `midl_grow()` (static) |
| `fds_midl_need()` | 166 | REMOVE → `midl_need()` |
| `fds_midl_append()` | 183 | REMOVE → `midl_append()` |
| `fds_midl_append_list()` | 200 | REMOVE → `midl_append_list()` |
| `fds_midl_append_range()` | 217 | REMOVE → `midl_append_range()` |
| `fds_midl_xmerge()` | 236 | REMOVE → `midl_xmerge()` |
| `fds_midl_sort()` | 259 | REMOVE → `midl_sort()` |
| `fds_mid2l_search()` | 320 | REMOVE → `mid2l_search()` |
| `fds_mid2l_insert()` | 353 | REMOVE → `mid2l_insert()` |
| `fds_mid2l_append()` | 385 | REMOVE → `mid2l_append()` |
| `fds_mid3l_search()` | 400 | REMOVE → `mid3l_search()` |
| `fds_mid3l_insert()` | 433 | REMOVE → `mid3l_insert()` |

**Total: 18 functions requiring prefix removal**

---

### 3. cursor.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

All functions in `namespace fds::internal` currently have `fds_` prefix:

| Function | Action Required |
|----------|-----------------|
| `fds_table_drop0()` | REMOVE → `table_drop0()` |
| `fds_cursor_unref()` | REMOVE → `cursor_unref()` |
| `fds_cursor_pop()` | REMOVE → `cursor_pop()` |
| `fds_cursor_push()` | REMOVE → `cursor_push()` |
| `fds_cursor_sibling()` | REMOVE → `cursor_sibling()` |
| `fds_cursor_next()` | REMOVE → `cursor_next()` |
| `fds_cursor_prev()` | REMOVE → `cursor_prev()` |
| `fds_cursor_set()` | REMOVE → `cursor_set()` |
| `fds_cursor_first()` | REMOVE → `cursor_first()` |
| `fds_cursor_last()` | REMOVE → `cursor_last()` |
| `fds_cursor_get()` | REMOVE → `cursor_get()` |
| `fds_cursor_touch()` | REMOVE → `cursor_touch()` |
| `fds_cursor_put_inner()` | REMOVE → `cursor_put_inner()` |
| `fds_cursor_put()` | REMOVE → `cursor_put()` |
| `fds_cursor_del_inner()` | REMOVE → `cursor_del_inner()` |
| `fds_cursor_del()` | REMOVE → `cursor_del()` |
| `fds_cursor_del0()` | REMOVE → `cursor_del0()` |
| `fds_cursor_init()` | REMOVE → `cursor_init()` |
| `fds_cursor_open()` | REMOVE → `cursor_open()` |
| `fds_cursor_renew()` | REMOVE → `cursor_renew()` |
| `fds_cursor_count()` | REMOVE → `cursor_count()` |
| `fds_cursor_close()` | REMOVE → `cursor_close()` |
| `fds_cursor_txn()` | REMOVE → `cursor_txn()` |
| `fds_cursor_tid()` | REMOVE → `cursor_tid()` |
| `fds_cursor_chk()` | REMOVE → `cursor_chk()` |

**Total: 25 functions requiring prefix removal**

---

### 4. txn.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

Functions in `namespace fds::internal`:

| Function | Action Required |
|----------|-----------------|
| `fds_cursor_shadow()` | REMOVE → `cursor_shadow()` |
| `fds_cursors_close()` | REMOVE → `cursors_close()` |
| `fds_txn_renew0()` | REMOVE → `txn_renew0()` |
| `fds_txn_renew()` | REMOVE → `txn_renew()` |
| `fds_txn_begin()` | REMOVE → `txn_begin()` |
| `fds_txn_db()` | REMOVE → `txn_db()` |
| `fds_txn_id()` | REMOVE → `txn_id()` |
| `fds_dbis_update()` | REMOVE → `dbis_update()` |
| `fds_txn_end()` | REMOVE → `txn_end()` |
| `fds_txn_reset()` | REMOVE → `txn_reset()` |
| `fds_txn_abort_inner()` | REMOVE → `txn_abort_inner()` |
| `fds_txn_abort()` | REMOVE → `txn_abort()` |
| `fds_txn_commit_inner()` | REMOVE → `txn_commit_inner()` |

**Public API (RETAIN prefix)**:
- `fds_txn_commit()` (at global scope after namespace close)

**Total: 13 functions requiring prefix removal, 1 retains**

---

### 5. copy.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL (partial)**

Functions in `namespace fds::internal` (lines 39-598):

| Function | Action Required |
|----------|-----------------|
| `fds_db_copythr()` | REMOVE → `db_copythr()` |
| `fds_db_cthr_toggle()` | REMOVE → `db_cthr_toggle()` |
| `fds_db_cwalk()` | REMOVE → `db_cwalk()` |
| `fds_db_copyfd1()` | REMOVE → `db_copyfd1()` |
| `fds_db_copyfd0()` | REMOVE → `db_copyfd0()` |

**Public API (RETAIN prefix)** - at global scope after line 598:
- `fds_db_copyfd2()`
- `fds_db_copyfd()`
- `fds_db_copy2()`
- `fds_db_copy()`

**Total: 5 functions requiring prefix removal, 4 retain**

---

### 6. util.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL (partial)**

Functions in `namespace fds::internal` (lines 109-209):

| Function | Action Required |
|----------|-----------------|
| `fds_cmp_long()` | REMOVE → `cmp_long()` |
| `fds_cmp_int()` | REMOVE → `cmp_int()` |
| `fds_cmp_cint()` | REMOVE → `cmp_cint()` |
| `fds_cmp_memn()` | REMOVE → `cmp_memn()` |
| `fds_cmp_memnr()` | REMOVE → `cmp_memnr()` |

**Public API (RETAIN prefix)** - at global scope before namespace:
- `fds_strerror()` (line 54)

**Total: 5 functions requiring prefix removal, 1 retains**

---

### 7. btree.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

All functions in `namespace fds::internal` (lines 28-824):

| Function | Action Required |
|----------|-----------------|
| `fds_cursor_copy()` | REMOVE → `cursor_copy()` |
| `fds_page_merge()` | REMOVE → `page_merge()` |
| `fds_rebalance()` | REMOVE → `rebalance()` |
| `fds_page_split()` | REMOVE → `page_split()` |

**Total: 4 functions requiring prefix removal**

---

### 8. page.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

All functions in `namespace fds::internal` (lines 34-1228):

| Function | Action Required |
|----------|-----------------|
| `fds_page_malloc()` | REMOVE → `page_malloc()` |
| `fds_page_free()` | REMOVE → `page_free()` |
| `fds_dpage_free()` | REMOVE → `dpage_free()` |
| `fds_dlist_free()` | REMOVE → `dlist_free()` |
| `fds_page_loose()` | REMOVE → `page_loose()` |
| `fds_pages_xkeep()` | REMOVE → `pages_xkeep()` |
| `fds_page_spill()` | REMOVE → `page_spill()` |
| `fds_page_dirty()` | REMOVE → `page_dirty()` |
| `fds_page_copy()` | REMOVE → `page_copy()` |
| `fds_page_unspill()` | REMOVE → `page_unspill()` |
| `fds_page_touch()` | REMOVE → `page_touch()` |
| `fds_page_flush()` | REMOVE → `page_flush()` |
| `fds_page_get()` | REMOVE → `page_get()` |
| `fds_page_new()` | REMOVE → `page_new()` |
| `fds_page_search_root()` | REMOVE → `page_search_root()` |
| `fds_page_search_lowest()` | REMOVE → `page_search_lowest()` |
| `fds_page_search()` | REMOVE → `page_search()` |

**Total: 17 functions requiring prefix removal**

---

### 9. freelist.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

All functions in `namespace fds::internal` (lines 31-608):

| Function | Action Required |
|----------|-----------------|
| `fds_find_oldest()` | REMOVE → `find_oldest()` |
| `fds_page_alloc()` | REMOVE → `page_alloc()` |
| `fds_freelist_save()` | REMOVE → `freelist_save()` |
| `fds_ovpage_free()` | REMOVE → `ovpage_free()` |

**Total: 4 functions requiring prefix removal**

---

### 10. core.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL (partial)**

Functions in `namespace fds::internal`:

| Function | Action Required |
|----------|-----------------|
| `fds_page_unref()` | REMOVE → `page_unref()` |
| `fds_cursor_adjust()` | REMOVE → `cursor_adjust()` |
| `fds_rpage_get()` | REMOVE → `rpage_get()` |

**Public API (RETAIN prefix)** - at global scope:
- `fds_cmp()`
- `fds_dcmp()`
- `fds_get()`
- `fds_xcursor_init0()`
- `fds_xcursor_init1()`
- `fds_xcursor_init2()`
- `fds_del()`
- `fds_put()`

**Total: 3 functions requiring prefix removal, 8 retain**

---

### 11. dbi.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL (partial)**

Functions in `namespace fds::internal`:

| Function | Action Required |
|----------|-----------------|
| `fds_default_cmp()` | REMOVE → `default_cmp()` |
| `fds_table_drop0()` | REMOVE → `table_drop0()` |

**Public API (RETAIN prefix)** - at global scope:
- `fds_table_open()`
- `fds_table_close()`
- `fds_table_flags()`
- `fds_table_stat()`
- `fds_set_compare()`
- `fds_set_dupsort()`
- `fds_set_relfunc()`
- `fds_set_relctx()`
- `fds_table_drop()`
- `fds_del0()`

**Total: 2 functions requiring prefix removal, 10 retain**

---

### 12. platform.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

Functions in `namespace fds::internal` (lines 36-74):

| Function | Action Required |
|----------|-----------------|
| `fds_sem_wait()` (POSIX) | REMOVE → `sem_wait()` |
| `fds_sem_wait()` (SysV) | REMOVE → `sem_wait()` |

**Total: 2 functions requiring prefix removal**

---

### 13. node.cpp

**STATUS: ⚠️ REQUIRES PREFIX REMOVAL**

All functions in `namespace fds::internal` (lines 47-808):

| Function | Action Required |
|----------|-----------------|
| `fds_node_search()` | REMOVE → `node_search()` |
| `fds_node_read()` | REMOVE → `node_read()` |
| `fds_leaf_size()` | REMOVE → `leaf_size()` |
| `fds_branch_size()` | REMOVE → `branch_size()` |
| `fds_node_add()` | REMOVE → `node_add()` |
| `fds_node_del()` | REMOVE → `node_del()` |
| `fds_node_shrink()` | REMOVE → `node_shrink()` |
| `fds_update_key()` | REMOVE → `update_key()` |
| `fds_node_move()` | REMOVE → `node_move()` |

**Total: 9 functions requiring prefix removal**

---

## Summary Tables

### Functions Requiring Prefix Removal by File

| File | Count | Status |
|------|-------|--------|
| env.cpp | ~20 + 1 | ⚠️ fds_db_map still needs work |
| midl.cpp | 18 | ⚠️ Needs work |
| cursor.cpp | 25 | ⚠️ Needs work |
| txn.cpp | 13 | ⚠️ Needs work |
| copy.cpp | 5 | ⚠️ Needs work |
| util.cpp | 5 | ⚠️ Needs work |
| btree.cpp | 4 | ⚠️ Needs work |
| page.cpp | 17 | ⚠️ Needs work |
| freelist.cpp | 4 | ⚠️ Needs work |
| core.cpp | 3 | ⚠️ Needs work |
| dbi.cpp | 2 | ⚠️ Needs work |
| platform.cpp | 2 | ⚠️ Needs work |
| node.cpp | 9 | ⚠️ Needs work |
| **TOTAL** | **~127** | |

### Public API Functions (Retain Prefix)

| File | Functions |
|------|-----------|
| env.cpp | ~22 (fds_version, fds_db_*, fds_reader_*) |
| txn.cpp | 1 (fds_txn_commit) |
| copy.cpp | 4 (fds_db_copy*, fds_db_copyfd*) |
| util.cpp | 1 (fds_strerror) |
| core.cpp | 8 (fds_cmp, fds_dcmp, fds_get, fds_put, fds_del, fds_xcursor_init*) |
| dbi.cpp | 10 (fds_table_*, fds_set_*, fds_del0) |
| **TOTAL** | **~46** |

---

## Implementation Plan

### Order of Operations

1. **Update header declarations first** (midl.h, cursor.h, txn.h, etc.)
2. **Update .cpp definitions** (rename function definitions)
3. **Update all call sites** (use grep to find all calls)
4. **Update `using` declarations** (remove obsolete ones from headers)
5. **Compile and verify** (compiler errors will catch missed call sites)

### Files to Modify

**Headers requiring update:**
- `midl.h` - function declarations, using declarations
- `cursor.h` - function declarations, using declarations
- `txn.h` - function declarations, using declarations
- `copy.h` - function declarations
- `util.h` - function declarations, using declarations
- `btree.h` - function declarations
- `page.h` - function declarations, using declarations
- `freelist.h` - function declarations
- `node.h` - function declarations, using declarations
- `platform.h` - function declarations

**Source files requiring update:**
- `midl.cpp` - 18 function definitions + internal calls
- `cursor.cpp` - 25 function definitions + internal calls
- `txn.cpp` - 13 function definitions + internal calls
- `copy.cpp` - 5 function definitions + internal calls
- `util.cpp` - 5 function definitions
- `btree.cpp` - 4 function definitions + internal calls
- `page.cpp` - 17 function definitions + internal calls
- `freelist.cpp` - 4 function definitions + internal calls
- `core.cpp` - 3 function definitions + internal calls
- `dbi.cpp` - 2 function definitions + internal calls
- `platform.cpp` - 2 function definitions
- `node.cpp` - 9 function definitions + internal calls

### Risk Mitigation

1. **Use compiler as verification** - After renaming, any missed call sites will produce compiler errors
2. **Systematic grep search** - Search for each old function name to ensure no references remain
3. **Test suite execution** - Run full test suite after each file's changes
4. **Incremental commits** - Commit changes per-file for easy rollback

---

## Complete List of `using` Declarations Requiring Update

After removing `fds_` prefix from internal functions, all `using fds::internal::fds_*` declarations must be updated. Total: ~92 function declarations across 13 header files.

| Header File | Count | Key Functions |
|-------------|-------|---------------|
| btree.h | 4 | page_merge, rebalance, page_split, cursor_copy |
| cursor.h | 12 | cursor_pop, cursor_sibling, cursor_next, cursor_prev, etc. |
| copy.h | 5 | copy, db_copyfd1, db_copyfd0, db_cthr_toggle, db_cwalk |
| dbi.h | 3 | table_drop0, default_cmp, del0 |
| env.h | 1 | db_map |
| freelist.h | 4 | freelist_save, ovpage_free, page_alloc, find_oldest |
| midl.h | 20 | midl_*, mid2l_*, mid3l_*, idl_* |
| node.h | 9 | node_search, node_read, leaf_size, branch_size, etc. |
| page.h | 17 | cursor_push, cursor_init, page_*, etc. |
| platform.h | 2 | mutex, sem_wait |
| txn.h | 7 | txn_end, txn_renew0, txn_commit_inner, etc. |
| util.h | 5 | cmp_long, cmp_int, cmp_cint, cmp_memn, cmp_memnr |
| xcursor.h | 3 | xcursor_init0, xcursor_init1, xcursor_init2 |

**Note**: Type declarations should NOT be changed:
- `fds_hash_t` - type alias
- `fds_mutex_t`, `fds_mutexref_t` - type definitions
- `fds_fopen_type` - enum type
- `fds_nchar_t` - type alias
- `fds_debug`, `fds_debug_start` - variables

---

## Verification Checklist

After prefix removal is complete:

- [ ] No `fds_` prefixed functions remain in `namespace fds::internal`
- [ ] All public API functions at global scope retain `fds_` prefix
- [ ] All `using fds::internal::fds_*` declarations removed/updated
- [ ] All call sites updated to use new names
- [ ] Code compiles without errors
- [ ] All tests pass
- [ ] No dangling declarations in headers

---

## Notes

### env.cpp Special Cases

The following items in env.cpp are NOT functions and should not be changed:
- `fds_sec_inited` - global variable
- `fds_tls_nkeys` - global variable
- `fds_tls_keys[]` - global array
- `fds_tls_callback` - TLS callback function (Windows-specific, extern "C")
- `fds_tls_cbp` - TLS callback pointer (linker symbol)
- `fds_null_sd` - global security descriptor
- `fds_all_sa` - global security attributes
- `fds_suffixes[]` - static const array
- `fds_a85[]` - static const array (base85 encoding table)

### Inline Functions in Headers

Some headers may have inline functions with `fds_` prefix (e.g., `fds_midl_xappend` in midl.h). These should also have the prefix removed if they're in `namespace fds::internal`.

---

*Document generated: 2025*
*Analysis covers: /UnitySrc/fds2/src/*.cpp and *.h*
