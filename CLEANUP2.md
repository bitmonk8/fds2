# FDS2 Cleanup Phase 2 - Remaining Issues

Post-epic verification of the `epic/lmdb-legacy-cleanup` branch against original intent.

---

## Executive Summary

The epic completed ~80% of the mechanical cleanup but missed the semantic intent in several areas. Key issues:

1. **Backward compat section renamed, not removed** — Type aliases and C API declarations remain
2. **LMDB/MDB naming persists** — 50+ references in comments, meson.build names library "lmdb"
3. **Static functions not converted** — 15 static declarations should use anonymous namespaces
4. **Documentation errors** — page.h comments reference wrong file locations

---

## 1. Public API Migration to `fds::` Namespace (CRITICAL)

### Decision: Full Migration to Namespace (No Compromises)

**Decision:** Remove all type aliases, constant aliases, and `fds_*` prefixed functions. The public API will use the `fds::` namespace exclusively.

**Motivation:** Consistency. The codebase should use ONE naming convention:
- Namespaces provide scoping — prefixes become redundant
- `fds::db_create()` is cleaner than `fds_db_create()`
- `fds::val` is cleaner than `FDS_val`
- No mental mapping between `FDS_FIRST` and `fds::FIRST`
- Modern C++ style — namespaces are the standard scoping mechanism

### What Was Supposed to Happen

The backward compatibility section should have been **deleted entirely**, forcing all code to use the `fds::` namespace directly.

### What Actually Happened

The section was **renamed** from "BACKWARD COMPATIBILITY SECTION" to "C API Type Aliases" and "C API Function Declarations". All ~100 lines of aliases and declarations were preserved.

### What Must Be Done

#### 1.1 Remove Type Aliases (fds.h lines 1673-1681)

**DELETE:**
```cpp
typedef fds::tid FDS_tid;
typedef fds::val FDS_val;
typedef fds::stat FDS_stat;
typedef fds::dbinfo FDS_dbinfo;
using FDS_cursor_op = fds::cursor_op;
using FDS_cmp_func = fds::cmp_func;
using FDS_rel_func = fds::rel_func;
using FDS_assert_func = fds::assert_func;
using FDS_msg_func = fds::msg_func;
```

**Callers migrate:**
```cpp
// BEFORE                          // AFTER
FDS_val key, data;                 fds::val key, data;
FDS_tid dbi;                       fds::tid dbi;
FDS_stat stats;                    fds::stat stats;
FDS_cursor_op op;                  fds::cursor_op op;
```

#### 1.2 Remove Constant Aliases (fds.h lines 1684-1702)

**DELETE:**
```cpp
constexpr fds::cursor_op FDS_FIRST = fds::FIRST;
constexpr fds::cursor_op FDS_FIRST_DUP = fds::FIRST_DUP;
constexpr fds::cursor_op FDS_GET_BOTH = fds::GET_BOTH;
// ... 16 more constants
```

**Callers migrate:**
```cpp
// BEFORE                          // AFTER
fds_cursor_get(cur, &k, &v, FDS_FIRST);    fds::cursor_get(cur, &k, &v, fds::FIRST);
fds_cursor_get(cur, &k, &v, FDS_NEXT);     fds::cursor_get(cur, &k, &v, fds::NEXT);
fds_cursor_get(cur, &k, &v, FDS_SET);      fds::cursor_get(cur, &k, &v, fds::SET);
```

#### 1.3 Move Functions into `namespace fds` (fds.h lines 1709-1764)

**DELETE** the 55 `fds_*` function declarations and **ADD** equivalent functions in `namespace fds`:

```cpp
// BEFORE (global scope, fds_ prefix)
int fds_db_create(struct FDS_db** env);
int fds_db_open(struct FDS_db* env, const char* path, unsigned int flags, fds::mode_t mode);
int fds_txn_begin(struct FDS_db* env, struct FDS_txn* parent, unsigned int flags, struct FDS_txn** txn);
int fds_cursor_get(struct FDS_cursor* cursor, FDS_val* key, FDS_val* data, FDS_cursor_op op);

// AFTER (inside namespace fds, no prefix)
namespace fds {
    int db_create(db** env);
    int db_open(db* env, const char* path, unsigned int flags, mode_t mode);
    int txn_begin(db* env, txn* parent, unsigned int flags, txn** t);
    int cursor_get(cursor* cur, val* key, val* data, cursor_op op);
}
```

### Complete Before/After Example

```cpp
// ═══════════════════════════════════════════════════════════════════════════
// BEFORE: Mixed prefix style (current broken state)
// ═══════════════════════════════════════════════════════════════════════════
#include "fds.h"

TEST_CASE("database operations") {
    FDS_db* env;
    FDS_txn* txn;
    FDS_cursor* cursor;
    FDS_val key, data;
    FDS_tid dbi;

    REQUIRE(fds_db_create(&env) == 0);
    REQUIRE(fds_db_open(env, "./test.db", FDS_NOSUBDIR | FDS_NOSYNC, 0644) == 0);
    REQUIRE(fds_txn_begin(env, nullptr, 0, &txn) == 0);
    REQUIRE(fds_table_open(txn, nullptr, 0, &dbi) == 0);

    key.mv_data = (void*)"hello";
    key.mv_size = 5;
    data.mv_data = (void*)"world";
    data.mv_size = 5;

    REQUIRE(fds_put(txn, dbi, &key, &data, 0) == 0);
    REQUIRE(fds_cursor_open(txn, dbi, &cursor) == 0);
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_FIRST) == 0);
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_NEXT) == FDS_NOTFOUND);

    fds_cursor_close(cursor);
    fds_txn_commit(txn);
    fds_db_close(env);
}

// ═══════════════════════════════════════════════════════════════════════════
// AFTER: Clean namespace style (target state)
// ═══════════════════════════════════════════════════════════════════════════
#include "fds.h"
using namespace fds;

TEST_CASE("database operations") {
    db* env;
    txn* txn;
    cursor* cur;
    val key, data;
    tid dbi;

    REQUIRE(db_create(&env) == 0);
    REQUIRE(db_open(env, "./test.db", NOSUBDIR | NOSYNC, 0644) == 0);
    REQUIRE(txn_begin(env, nullptr, 0, &txn) == 0);
    REQUIRE(table_open(txn, nullptr, 0, &dbi) == 0);

    key.mv_data = (void*)"hello";
    key.mv_size = 5;
    data.mv_data = (void*)"world";
    data.mv_size = 5;

    REQUIRE(put(txn, dbi, &key, &data, 0) == 0);
    REQUIRE(cursor_open(txn, dbi, &cur) == 0);
    REQUIRE(cursor_get(cur, &key, &data, FIRST) == 0);
    REQUIRE(cursor_get(cur, &key, &data, NEXT) == NOTFOUND);

    cursor_close(cur);
    txn_commit(txn);
    db_close(env);
}
```

### Migration Scope

| Component | Files | Estimated Changes |
|-----------|-------|-------------------|
| Type aliases (`FDS_val`, `FDS_tid`, etc.) | ~45 | ~120 replacements |
| Constants (`FDS_FIRST`, `FDS_NEXT`, etc.) | ~25 | ~80 replacements |
| Functions (`fds_db_create`, etc.) | ~50 | ~300 replacements |
| Flag enums (`FDS_NOSUBDIR`, etc.) | ~30 | ~60 replacements |
| Error codes (`FDS_NOTFOUND`, etc.) | ~20 | ~40 replacements |
| **Total** | **~50 files** | **~600 replacements** |

### Implementation Approach

1. **Update `fds.h`:**
   - Move function declarations inside `namespace fds { }`
   - Remove `fds_` prefix from function names
   - Delete type alias section entirely
   - Delete constant alias section entirely

2. **Update implementation files (`env.cpp`, `txn.cpp`, `cursor.cpp`, etc.):**
   - Move function definitions inside `namespace fds { }`
   - Remove `fds_` prefix from function names

3. **Update all callers (tests, tools):**
   - Add `using namespace fds;` or qualify with `fds::`
   - Replace `FDS_*` types with `fds::*`
   - Replace `FDS_FIRST` etc. with `fds::FIRST`
   - Replace `fds_*` function calls with `fds::*`

### Success Criteria

After completion:
- `grep -r "FDS_val\|FDS_tid\|FDS_stat" src/ tests/ tools/` returns nothing
- `grep -r "FDS_FIRST\|FDS_NEXT\|FDS_SET" src/ tests/ tools/` returns nothing
- `grep -r "fds_db_create\|fds_txn_begin\|fds_cursor" src/ tests/ tools/` returns nothing
- All code uses `fds::` namespace exclusively
- Build passes, all tests pass

---

## 2. LMDB/MDB Naming Remnants (HIGH)

### 2.1 Build Configuration
**File:** `meson.build`
```
Line 1:   project('lmdb', ...)        # Should be 'fds'
Line 90:  lmdb_static = static_library('lmdb', ...)
Line 100: lmdb_shared = shared_library('lmdb', ...)
Line 114: lmdb_dep = declare_dependency(...)
```

### 2.2 Backward Compat Macros
**File:** `src/fds.h` lines 1093-1096
```cpp
#define mdb_open(txn,name,flags,dbi)  fds_table_open(txn,name,flags,dbi)
#define mdb_close(env,dbi)            fds_table_close(env,dbi)
```

### 2.3 Documentation Comments (50+ occurrences)

| File | LMDB References |
|------|-----------------|
| fds.h | 12 (file description, version string, error codes) |
| env.h | 6 (struct descriptions, function comments) |
| cursor.h | 2 |
| txn.h | 1 |
| lock.h | 3 |
| meta.h | 2 |
| page.h | 1 |
| btree.h | 1 |
| util.h | 1 |
| platform.h | 1 |
| dbi.h | 1 |
| scope_exit.h | 1 |
| freelist.h | 2 |
| internal.h | 1 |

Notable examples:
- `fds.h:248`: `#define FDS_VERSTR(...) "LMDB " ...` — Version string says "LMDB"
- `fds.h:8-112`: Entire file description references LMDB
- `fds.h:452,504`: Error codes reference "LMDB file"

### 2.4 Tool Scripts
- `please.py:113`: `tempfile.TemporaryDirectory(prefix=f"lmdb_{name}_")`
- `tools/convert_doxygen.py`: Multiple LMDB references in templates

### 2.5 Documentation Files
- `docs/sample-mdb.txt` — File name contains "mdb"

---

## 3. Static vs Anonymous Namespace (MEDIUM)

**Original Intent:** Module-private symbols should use anonymous `namespace { }` instead of `static`.

**Current State:** 15 static declarations across 4 files that should be converted.

### env.cpp (9 violations)
- Line 139: `static char * dval(...)`
- Line 237: `static void audit(FDS_txn *txn)`
- Line 354: `static void name_cpy(...)`
- Line 363: `static const fds_nchar_t *const fds_suffixes[2][2]`
- Line 1480: `static fds_hash_t hash(...)`
- Line 1502: `static const char fds_a85[]`
- Line 1504: `static void pack85(...)`
- Line 1520: `static void db_mname_init(...)`
- Plus 4 forward declarations (lines 1292, 1980, 1983, 2182)

### midl.cpp (1 violation)
- Line 145: `static int midl_grow(FDS_IDL *idp, int num)`

### copy.cpp (1 violation)
- Line 43: `static THREAD_RET ESECT CALL_CONV db_copythr(void *arg)`

### util.cpp (1 violation)
- Line 25: `static const char *const fds_errstr[]`

**Note:** copy.cpp already has a good example of anonymous namespace usage (lines 145-184) that can be followed.

---

## 4. Namespace/Prefix Violations (LOW)

**Status:** Mostly compliant. Only 2 functions found with `fds_` prefix inside `namespace fds::internal`:

### txn.cpp
- Line ~286: `fds_txn_renew()` — should be `txn_renew()`
- Line ~312: `fds_txn_begin()` — should be `txn_begin()`

All other `fds_` prefixed functions are correctly in global scope (public C API).

---

## 5. Module Organization (LOW)

### 5.1 Meta Functions Still in env.cpp
Functions declared in `meta.h` but defined in `env.cpp`:
- `db_read_header()`
- `db_pick_meta()`
- `db_init_meta0()`
- `db_init_meta()`

**Note:** meta.cpp exists as a stub. A comment indicates these will be moved when FDS_db is extracted.

### 5.2 Documentation Errors in page.h
Comments in `page.h` incorrectly state functions are "implemented in core.cpp" when they're actually in `page.cpp`:

Lines 306, 332, 365, 386 contain incorrect comments for 14 functions:
- `page_malloc`, `page_free`, `dpage_free`, `dlist_free`
- `page_copy`, `page_dirty`, `page_new`, `page_touch`
- `page_loose`, `page_get`, `page_unspill`, `page_spill`
- `page_flush`, `pages_xkeep`

---

## 6. Documentation Style (COMPLETE ✓)

Doxygen conversion is complete:
- No `/**` blocks remain in source files
- No `@param`, `@return`, `@brief` markers
- No `///` Doxygen comments
- `docs/Doxyfile` deleted
- All comments use consistent `//` style

---

## Summary: Remaining Work by Priority

### Critical (Must Complete for Cleanup)
1. **Migrate public API to `fds::` namespace** — Remove all aliases, move functions into namespace (~600 changes)
2. **Rename meson.build project/library** — Change from "lmdb" to "fds"
3. **Remove mdb_open/mdb_close macros** — Lines 1093-1096 in fds.h

### High (Consistency)
4. **Update LMDB references in comments** — 50+ occurrences across headers
5. **Fix version string** — `FDS_VERSTR` says "LMDB"

### Medium (Code Quality)
6. **Convert static to anonymous namespace** — 15 declarations in 4 files
7. **Rename 2 functions in txn.cpp** — Remove fds_ prefix from internal functions

### Low (Documentation)
8. **Fix page.h comments** — Update 14 function location references
9. **Move meta functions** — When FDS_db extraction happens

---

## Verification Commands

```bash
# Check for old-style type aliases (should return nothing after migration)
grep -rn "FDS_val\|FDS_tid\|FDS_stat\|FDS_dbinfo" src/ tests/ tools/

# Check for old-style constants (should return nothing after migration)
grep -rn "FDS_FIRST\|FDS_NEXT\|FDS_SET\|FDS_PREV" src/ tests/ tools/

# Check for old-style function calls (should return nothing after migration)
grep -rn "fds_db_create\|fds_txn_begin\|fds_cursor_get" src/ tests/ tools/

# Check for LMDB/MDB naming
grep -rn "lmdb\|LMDB\|mdb_\|MDB_" src/ --include="*.h" --include="*.cpp"

# Check for static at file scope
grep -n "^static" src/*.cpp

# Check for fds_ prefix in internal namespace
grep -n "fds_" src/txn.cpp | head -20

# Verify meson.build
head -5 meson.build
```

---

## Anti-Patterns to Avoid

When implementing these changes, do NOT:

1. **Rename sections instead of removing them** — If something should be deleted, delete it
2. **Keep aliases "for compatibility"** — There is no compatibility requirement
3. **Add wrapper functions** — Move the actual implementation, don't wrap it
4. **Leave mixed naming** — Everything should be `fds::`, nothing should be `FDS_` or `fds_`
