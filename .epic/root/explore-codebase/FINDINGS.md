## Summary
FDS2 is a B-tree database library with a public API in fds.h using freestanding functions for opaque types (db, txn, cursor), and internal implementations in separate .cpp/.h files using the fds::internal namespace. The codebase follows a clear pattern where internal functions match type_operation(type* ptr, ...) signatures ready for conversion to member functions.

## Details
# Codebase Structure

## Directory Layout
- **src/**: Core library implementation
  - `fds.h`: Public API header (opaque type forward declarations, freestanding functions)
  - `env.h/cpp`, `txn.h/cpp`, `cursor.h/cpp`: Internal type definitions and implementations
  - `internal.h`: Shared internal definitions, macros, platform abstractions
  - Additional support: `btree.h/cpp`, `page.h/cpp`, `node.h/cpp`, `freelist.h/cpp`, `dbi.h/cpp`, etc.
- **tests/doctest/**: Test files (17 test files covering basic ops, cursors, txns, etc.)
- **tools/**: Utility programs (copy, dump, load, stat, etc.)
- Build system: Meson (meson.build)

## Type System Architecture

### Public Opaque Types (fds.h)
**Forward-declared only, definitions in internal headers:**
- `fds::db` (defined in env.h) - Database environment handle
- `fds::txn` (defined in txn.h) - Transaction handle  
- `fds::cursor` (defined in cursor.h) - Cursor handle

**Public API Pattern:**
All functions are freestanding in `namespace fds`:
```cpp
int db_create(db **env);                    // Root creation function
int db_open(db *env, ...);                  // type_operation pattern
int txn_begin(db *env, txn *parent, ..., txn **ret);
int cursor_open(txn *txn, tid dbi, cursor **cursor);
```

### Internal Types (defined in internal headers)
**Namespace:** `fds::internal`
**Key types:** `FDS_page`, `FDS_dbi`, `FDS_xcursor`, `FDS_txninfo`, `FDS_meta`, etc.

### Internal Function Pattern
**Current state:** Functions in `fds::internal` namespace follow the conversion pattern:
- `cursor_pop(fds::cursor *mc)` → should become `fds::cursor::pop()`
- `cursor_sibling(fds::cursor *mc, int move_right)` → `fds::cursor::sibling(int move_right)`
- `cursor_next(fds::cursor *mc, ...)` → `fds::cursor::next(...)`
- `txn_renew0(fds::txn *txn)` → `fds::txn::renew0()`
- `db_sync0(fds::db *env, int force, pgno_t numpgs)` → `fds::db::sync0(int force, pgno_t numpgs)`

**Implementation location:** Function definitions are in `.cpp` files within `namespace fds::internal { ... }` blocks

## Key Files for Migration

### Opaque Type Public API (fds.h)
**db (environment) functions:**
- db_create, db_open, db_close, db_sync, db_copy, db_copyfd, db_copy2, db_copyfd2
- db_stat, db_info, db_set_flags, db_get_flags, db_get_path, db_get_fd
- db_set_mapsize, db_set_max_readers, db_get_max_readers, db_set_max_tables
- db_get_max_keysize, db_set_userctx, db_get_userctx, db_set_assert
- reader_list, reader_check (take db*)
- table_close (takes db*)

**txn (transaction) functions:**
- txn_begin, txn_commit, txn_abort, txn_reset, txn_renew
- txn_db, txn_id
- table_open, table_stat, table_flags, table_drop (all take txn*)
- set_compare, set_dupsort, set_relfunc, set_relctx (take txn*)
- get, put, del, cmp, dcmp (take txn*)

**cursor functions:**
- cursor_open, cursor_close, cursor_renew
- cursor_txn, cursor_tid
- cursor_get, cursor_put, cursor_del, cursor_count

### Internal Type Definitions
**cursor.h** (lines 162-179): `struct cursor` definition with 15+ members
**txn.h** (lines 162-206): `struct txn` definition with 25+ members  
**env.h** (lines 37-121): `struct db` definition with 45+ members

### Internal Function Declarations
**cursor.h** (lines 221-310): 15+ internal cursor functions
**txn.h** (lines 311-342): 7+ internal txn functions
**env.h** (lines 329-438): 15+ internal env/db functions

### Implementation Files
- **cursor.cpp**: ~2000+ lines, implements all cursor operations
- **txn.cpp**: ~1500+ lines, implements transaction lifecycle
- **env.cpp**: ~3500+ lines, implements environment operations
- Additional: btree.cpp, page.cpp, node.cpp, freelist.cpp, dbi.cpp

## Namespace Organization

**Current structure:**
```cpp
namespace fds {
    // Public types (opaque - forward declared only)
    struct db;
    struct txn;
    struct cursor;
    
    // Public API functions (freestanding)
    int db_create(db **env);
    int db_open(db *env, ...);
    // etc.
}

namespace fds::internal {
    // Internal types (fully defined)
    struct FDS_page { ... };
    struct FDS_dbi { ... };
    
    // Internal functions (freestanding, to be converted)
    void cursor_pop(fds::cursor *mc);
    int cursor_sibling(fds::cursor *mc, int move_right);
    // etc.
}
```

**Critical namespace note from METHODS.md:**
- Internal types (`cursor`, `txn`, `db`) are defined in `namespace fds`, NOT `fds::internal`
- Internal *functions* are currently in `namespace fds::internal`
- When converting to member functions, definitions must be in `namespace fds` or fully qualified
- Member function definitions CANNOT be inside `namespace fds::internal` blocks (causes C2888 error)

## Function Inventory (Pattern Matching)

### Functions Matching type_operation(type* ptr, ...) Pattern

**Public API (fds.h):**
- db_*: 25+ functions (db_open, db_close, db_sync, db_set_flags, etc.)
- txn_*: 11+ functions (txn_begin, txn_commit, txn_abort, txn_reset, etc.)
- cursor_*: 10+ functions (cursor_open, cursor_close, cursor_get, cursor_put, etc.)

**Internal (cursor.h):**
- cursor_pop, cursor_sibling, cursor_next, cursor_prev, cursor_set
- cursor_first, cursor_last, cursor_put_inner, cursor_del_inner
- cursor_del0, cursor_touch, cursor_chk (15+ total)

**Internal (txn.h):**
- txn_end, txn_renew0, txn_commit_inner, txn_abort_inner
- cursor_shadow, cursors_close (7+ total)

**Internal (env.h):**
- db_sync0, db_write_meta, db_open2, db_map
- db_share_locks, db_excl_lock, db_setup_locks
- reader_check0, reader_pid (15+ total)

### Functions NOT Matching Pattern
- db_create (root creation, no instance)
- lib_version, errstr (utilities, no instance)
- table_open, table_stat, etc. (operate on txn, not table)
- Static helpers, internal utilities

## Dependencies and Build
- **Build system:** Meson
- **Tests:** Doctest framework (17 test files)
- **Platform support:** Windows + POSIX (conditional compilation throughout)
- **Key dependencies:** pthread (POSIX), Windows API (Win32)

## Current Testing Infrastructure
Test files show current usage:
```cpp
fds::db *env = nullptr;
fds::db_create(&env);
fds::db_open(env, path, flags, mode);
fds::txn *txn = nullptr;
fds::txn_begin(env, nullptr, 0, &txn);
fds::cursor *cursor = nullptr;
fds::cursor_open(txn, dbi, &cursor);
```

## Implications
# Implications for Migration

## Architecture Readiness
✅ **Well-organized for migration:**
- Clean separation between public API (fds.h) and internal types (env.h, txn.h, cursor.h)
- Consistent naming pattern: type_operation(type* ptr, ...) across 50+ functions
- Internal functions already in fds::internal namespace
- Type definitions already in correct namespace (fds, not fds::internal)

## Critical Migration Considerations

### 1. Handle Class Implementation Strategy
**As documented in METHODS.md:**
- Need to create NEW file: `src/fds.cpp` (doesn't exist yet)
- Handle classes (`db_handle`, `txn_handle`, `cursor_handle`) will be in `fds.h`
- Handle implementations in `fds.cpp` will forward to internal code
- No existing `fds.cpp` file - clean slate for handle implementation layer

### 2. Namespace Handling (CRITICAL)
**From METHODS.md lines 210-244:**
```cpp
// WRONG - causes C2888 error
namespace fds::internal {
    void fds::cursor::pop() { ... }  // ERROR
}

// CORRECT - use fully qualified name
void fds::cursor::pop() { ... }

// ALSO CORRECT - inside namespace fds
namespace fds {
    void cursor::pop() { ... }
}
```

**Action required:** Close `namespace fds::internal` blocks before defining member functions

### 3. Migration Scope (50+ Functions)
**Public API functions to migrate:** ~45 functions
- db_* (25 functions) → db_handle methods
- txn_* (11 functions) → txn_handle methods  
- cursor_* (10 functions) → cursor_handle methods

**Internal functions to migrate:** ~40 functions
- cursor internal (15 functions) → fds::cursor methods
- txn internal (7 functions) → fds::txn methods
- db internal (15 functions) → fds::db methods

### 4. Test Impact
**All 17 test files need updates:**
- Change from `fds::db_open(env, ...)` to `env->open(...)`
- Change output parameters: `db_create(&env)` → `db_create(env)` (handle reference)
- Update all function call sites (hundreds of call sites across tests)

### 5. Call Site Patterns
**Current internal call pattern:**
```cpp
cursor_pop(mc);
cursor_sibling(mc, 1);
txn_renew0(txn);
```

**Target pattern:**
```cpp
mc->pop();
mc->sibling(1);
txn->renew0();
```

### 6. No Existing fds.cpp
**Opportunity:** Clean implementation of handle wrapper layer without legacy code
**Requirement:** Must create from scratch following METHODS.md design

## Migration Risks

### Low Risk (Mitigated by Design)
- ✅ Type definitions already correct (in fds namespace)
- ✅ Clear pattern matching for function selection
- ✅ Comprehensive test coverage exists
- ✅ No existing fds.cpp to conflict with

### Medium Risk (Requires Care)
- ⚠️ Namespace errors (C2888) if member functions defined inside fds::internal
- ⚠️ Handle class design (non-owning, private constructors, friendship)
- ⚠️ Call site updates (many files to touch)

### High Risk (Needs Verification)
- 🔴 Ensure ALL matching pattern functions are converted (no partial migration)
- 🔴 Verify no raw pointer usage in public API after migration
- 🔴 Test all 17 test files pass after migration
- 🔴 Grep verification for removal of old freestanding declarations

## Recommended Migration Order
**From METHODS.md Phase 1:**
1. Internal types first (simpler, no handle wrappers needed)
   - cursor (most isolated) → txn → db
2. Then public API (requires handle classes)
   - Create fds.cpp
   - Add handle classes to fds.h
   - Implement handle methods in fds.cpp

## Key Success Criteria Mapping
✅ All pattern-matching functions identified (50+ functions catalogued)
✅ No src/fds.cpp exists yet (clean start for handle implementation)
✅ Headers already separated (public fds.h vs internal env.h/txn.h/cursor.h)
✅ Type definitions in correct namespace (fds, not fds::internal)
✅ Test infrastructure exists (17 test files for verification)
⚠️ Will need grep verification after migration for removal checks