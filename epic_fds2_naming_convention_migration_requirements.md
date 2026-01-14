# FDS2 Naming Convention Migration

## Why
The FDS2 codebase is partially migrated from LMDB naming conventions, leaving an inconsistent mix of naming styles (mdb_, fds_, MDB_, FDS_, etc.). This inconsistency:
- Confuses maintainers and users who encounter mixed terminology
- Makes the codebase harder to navigate and understand
- Doesn't follow modern C++ best practices (prefixes vs namespaces)

This migration will complete the transition to a consistent FDS2 identity with proper C++ namespace organization, improving code clarity and long-term maintainability. C API compatibility is explicitly not required.

## What
Implement all 5 sections outlined in NAMING2.md:

### 1. Documentation Comments in lmdb.h
- Update comments that reference "environment" to say "database"
- Update comments that reference "database" to say "table" (in the context of sub-databases)
- Change "An environment handle" parameter descriptions to "A database handle"

### 2. C++ Enum Names in lmdb.h
- Rename `MdbEnvFlags` → `FdsDbFlags`
- Rename `MdbDbFlags` → `FdsTableFlags`
- Rename `MdbWriteFlags` → `FdsWriteFlags`
- Rename `MdbCopyFlags` → `FdsCopyFlags`
- Rename `MdbCursorOp` → `FdsCursorOp`

### 3. Doxygen Group Names in lmdb.h
- Change `@defgroup mdb_env` → `@defgroup fds_db`
- Change `@defgroup mdb_cpp` → `@defgroup fds_cpp`
- Update associated group descriptions

### 4. Source File Renames
- Rename 17 modules in src/ (remove mdb_ prefix): mdb_btree.*, mdb_copy.*, mdb_core.*, mdb_cursor.*, mdb_dbi.*, mdb_env.*, mdb_freelist.*, mdb_internal.*, mdb_lock.*, mdb_meta.*, mdb_node.*, mdb_page.*, mdb_platform.*, mdb_scope_exit.h, mdb_txn.*, mdb_util.*, mdb_xcursor.*
- Rename 3 files in tools/: mdb_copy.cpp, mdb_dump.cpp, mdb_load.cpp
- Rename 16 test files in tests/doctest/ (remove mdb_/lmdb_ prefix)
- Update all #include statements to reference new filenames

### 5. Replace fds_ Prefix with C++ Namespaces
- Move translation-unit-local symbols to anonymous namespaces
- Move public API symbols to `namespace fds { }`
- Move internal cross-TU symbols to `namespace fds::internal { }`
- Remove fds_/FDS_/Fds prefixes from functions, types, and constants
- Convert macros to constexpr where possible
- **Remove all `extern "C"` blocks from midl.h/midl.cpp** - the codebase is pure C++ and does not require C linkage compatibility

## Success Criteria
- [ ] No source files in src/, tools/, or tests/doctest/ have the mdb_ or test_mdb_ prefix
- [ ] No C++ enum names in lmdb.h use the Mdb prefix (all use Fds prefix with correct terminology)
- [ ] All documentation comments in lmdb.h use "database" instead of "environment" and "table" instead of "database" (for sub-databases)
- [ ] Doxygen group names use fds_ prefix instead of mdb_
- [ ] Public API symbols are in `namespace fds { }` without fds_ prefixes
- [ ] Internal symbols are in `namespace fds::internal { }` or anonymous namespaces as appropriate
- [ ] No `extern "C"` blocks remain in midl.h or midl.cpp
- [ ] All #include statements reference the renamed files correctly
- [ ] Project builds successfully
- [ ] All tests pass