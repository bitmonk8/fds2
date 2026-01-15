# FDS2 Cleanup Requirements

Requirements that must be satisfied for cleanup to be complete.

---

## 1. Header Files Must Use FDS Naming

**Requirement:** No files named `lmdb.*` in the codebase.

**Current violations:**
- `src/lmdb.h` exists (rename to `src/fds.h`)
- `src/lmdb.md` exists (rename to `src/fds.md`)

---

## 2. Internal Functions Must Not Have `fds_` Prefix

**Requirement:** Functions in `namespace fds::internal` or anonymous namespaces must not have the `fds_` prefix. The namespace provides scoping.

**Current violations by file:**

| File | Functions with `fds_` prefix |
|------|------------------------------|
| env.cpp | 56 |
| cursor.cpp | 24 |
| midl.cpp | 17 |
| txn.cpp | 14 |
| copy.cpp | 9 |
| util.cpp | 6 |
| btree.cpp | 4 |
| page.cpp | 3 |
| platform.cpp | 2 |
| **Total** | **135** |

**Rule:**
| Namespace | Prefix |
|-----------|--------|
| Anonymous `namespace { }` | No prefix |
| `namespace fds::internal { }` | No prefix |
| `namespace fds { }` (public API) | Keep `fds_` for C linkage |

---

## 3. No Backward Compatibility Code

**Requirement:** FDS does not maintain backward compatibility with LMDB or older FDS versions. All backward compatibility scaffolding must be removed.

### 3.1 `using` Declarations Exposing Internals

**Requirement:** No `using fds::internal::*` declarations at file scope.

**Current violations (174 declarations across 16 files):**

| File | Count |
|------|-------|
| page.h | 36 |
| midl.h | 34 |
| env.h | 32 |
| internal.h | 27 |
| node.h | 23 |
| cursor.h | 14 |
| txn.h | 10 |
| platform.h | 5 |
| util.h | 5 |
| copy.h | 5 |
| btree.h | 4 |
| meta.h | 6 |
| dbi.h | 3 |
| xcursor.h | 3 |
| freelist.h | 4 |
| lock.h | 1 |

### 3.2 C Macro Shims

**Requirement:** No C preprocessor macros that expose enum values.

**Current violations:**
- `node.h:85-87` — `F_BIGDATA`, `F_SUBDATA`, `F_DUPDATA`
- `cursor.h:104-106` — `C_INITIALIZED`, `C_EOF`, `C_SUB`, `C_DEL`, `C_UNTRACK`
- `txn.h:116-119` — `DB_DIRTY`, `DB_STALE`, `DB_NEW`, `DB_VALID`, `DB_USRVALID`, `DB_DUPDATA`
- `txn.h:193-200` — `FDS_TXN_BEGIN_FLAGS`, `FDS_TXN_NOMETASYNC`, etc.
- `page.h:88-101` — `P_BRANCH`, `P_LEAF`, `P_OVERFLOW`, `P_META`, `P_DIRTY`, etc.
- `midl.h:106-112` — `FDS_IDL_SIZEOF`, `FDS_IDL_IS_ZERO`, etc.

### 3.3 LMDB Legacy Defaults

**Requirement:** No configuration defaults chosen for LMDB compatibility.

**Current violations:**
- `internal.h:486-496` — Max key size 511 "for backwards compat"

### 3.4 API Naming Aliases

**Requirement:** No type aliases or function declarations for old naming conventions.

**Current violations:**
- `lmdb.h:1886-1942` — "BACKWARD COMPATIBILITY SECTION" with type aliases and function declarations

---

## 4. Module Organization Must Be Consistent

**Requirement:** Each module (`.h`/`.cpp`/`.md` triplet) must own its symbols:

| Visibility | Declared In | Defined In | Namespace |
|------------|-------------|------------|-----------|
| Public API | fds.h | module's .cpp | `fds` |
| Internal cross-module | module's .h | module's .cpp | `fds::internal` |
| Module-private | nowhere | module's .cpp only | anonymous |

### 4.1 Functions Declared in Wrong Module

**Requirement:** Functions declared in `X.h` must be defined in `X.cpp`.

**Current violations (functions defined in core.cpp instead of their module):**

**freelist.h → core.cpp:**
- `fds_freelist_save`
- `fds_ovpage_free`
- `fds_page_alloc`
- `fds_find_oldest`

**node.h → core.cpp:**
- `fds_node_search`
- `fds_node_read`
- `fds_leaf_size`
- `fds_branch_size`
- `fds_node_add`
- `fds_node_del`
- `fds_node_shrink`
- `fds_node_move`
- `fds_update_key`

**page.h → core.cpp:**
- `fds_page_malloc`
- `fds_page_free`
- `fds_dpage_free`
- `fds_dlist_free`
- `fds_page_copy`
- `fds_page_dirty`
- `fds_page_new`
- `fds_page_touch`
- `fds_page_loose`
- `fds_page_get`
- `fds_page_unspill`
- `fds_page_spill`
- `fds_page_flush`
- `fds_pages_xkeep`

**meta.h → core.cpp/env.cpp:**
- `fds_db_read_header`
- `fds_db_pick_meta`
- `fds_db_init_meta0`
- `fds_db_init_meta`

---

## 5. No Doxygen Comments

**Requirement:** All documentation uses structured `//` comments per `src/CLAUDE.md`. No `/** */` Doxygen comments.

**Current violations (20 files, ~192 comment blocks):**

| File | Doxygen blocks |
|------|----------------|
| lmdb.h | 48 |
| cursor.cpp | 18 |
| internal.h | 17 |
| midl.cpp | 15 |
| page.h | 13 |
| node.h | 13 |
| midl.h | 12 |
| txn.cpp | 12 |
| cursor.h | 11 |
| env.h | 10 |
| txn.h | 10 |
| copy.cpp | 9 |
| util.cpp | 7 |
| util.h | 7 |
| copy.h | 6 |
| lock.h | 6 |
| meta.h | 6 |
| platform.h | 5 |
| xcursor.h | 4 |
| env.cpp | 2 |

**Also remove:** `docs/Doxyfile`
