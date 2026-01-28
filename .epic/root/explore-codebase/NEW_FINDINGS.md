## Summary
The FDS codebase currently has opaque types (db, txn, cursor) declared in the fds namespace with handle wrappers. An fds::internal namespace exists but opaque types are not yet moved there. The assert_func typedef uses raw db* instead of db_handle.

## Details
## Codebase Structure

**Public API Header:**
- `src/fds.h` - The single public header file containing the complete public API
- Currently has forward declarations at lines 168-170: `struct db;`, `struct txn;`, `struct cursor;` in the `fds` namespace
- Handle classes (db_handle, txn_handle, cursor_handle) are defined in fds.h as non-owning wrappers

**Internal Headers:**
- `src/env.h` - Contains full `fds::db` struct definition (40+ members)
- `src/txn.h` - Contains full `fds::txn` struct definition  
- `src/cursor.h` - Contains full `fds::cursor` struct definition
- `src/internal.h` - Contains shared internal definitions and already has `fds::internal` namespace established

**Current Namespace Usage:**
- `fds::internal` namespace already exists in internal.h and is used extensively
- Opaque types (db, txn, cursor) are currently forward-declared in `fds` namespace (fds.h:168-170)
- Internal types like FDS_page, FDS_meta, pgno_t, txnid_t are already in `fds::internal`

**Assert Function Issue:**
- Line 500 in fds.h: `typedef void assert_func(db *env, const char *msg);`
- Uses raw `db*` pointer instead of `db_handle`
- Used in db_handle::set_assert() and fds::db::me_assert_func

**Internal Namespace Declaration Location:**
- Lines 789-792 in fds.h declare `namespace internal` with forward declarations for copy functions
- This is the only place `fds::internal` appears in the public header

**Test Suite:**
- Tests located in `tests/doctest/*.cpp`
- Tests include `fds.h` and sometimes internal headers like `env.h` (test_basic.cpp:3)
- No usage of `fds::internal::` found in tests (grep returned no matches)
- No raw pointer usage `fds::db*`, `fds::txn*`, `fds::cursor*` found in tests

**Project Build:**
- Uses Meson build system (meson.build)
- C++17 standard
- Single library built from all src/*.cpp files
- Public header is `src/fds.h`

## Implications
## Key Findings for Implementation:

1. **Opaque types are NOT yet in fds::internal** - They are currently forward-declared directly in the `fds` namespace (lines 168-170 of fds.h). This is the main work item.

2. **fds::internal namespace infrastructure exists** - Already used extensively for internal types like FDS_page, pgno_t, txnid_t, etc. in internal.h and other internal headers.

3. **Forward declaration location in public header** - The public API header (fds.h) only has one `namespace internal` block (lines 789-792) for copy function declarations. This will need to accommodate opaque type forward declarations.

4. **assert_func typedef needs updating** - Currently uses `db*` (raw pointer to opaque type) instead of `db_handle`. This violates the requirement that public API should only reference handle types.

5. **Test suite may be using internal headers** - test_basic.cpp includes both "fds.h" and "env.h", which would break if env.h is made truly internal. Need to verify all tests only use public API or move them into the library.

6. **Handle classes are complete** - db_handle, txn_handle, and cursor_handle already provide full API coverage with private ptr_ members and friend declarations.

7. **No anonymous namespaces detected yet** - Need to check .cpp files for proper encapsulation of file-local functions.

8. **Potential breaking change risk** - Moving opaque types to fds::internal will break any code that tries to forward-declare `fds::db`, `fds::txn`, or `fds::cursor` directly. However, this is the desired behavior per requirements.