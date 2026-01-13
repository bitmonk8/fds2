# FDS2 Naming Convention - Remaining Work

## 1. Documentation Comments in lmdb.h

Comments still reference "environment" when they should say "database":

| Line | Current | Should Be |
|------|---------|-----------|
| 265 | "Opaque structure for a database environment" | "Opaque structure for a database" |
| 267 | "A DB environment supports multiple databases" | "A database supports multiple tables" |
| 279 | "individual database in the DB environment" | "individual table in the database" |
| 553 | "Statistics for a database in the environment" | "Statistics for a table in the database" |
| 564 | "Information about the environment" | "Information about the database" |
| 570-571 | "reader slots in the environment" | "reader slots in the database" |

Parameter descriptions throughout the file say "An environment handle" — should say "A database handle".

## 2. C++ Enum Names in lmdb.h

Lines 1719-1816 define C++ enums with old LMDB naming:

| Current | Should Be | Reason |
|---------|-----------|--------|
| `MdbEnvFlags` | `FdsDbFlags` | Prefix + "Env" → "Db" |
| `MdbDbFlags` | `FdsTableFlags` | Prefix + "Db" → "Table" |
| `MdbWriteFlags` | `FdsWriteFlags` | Prefix only |
| `MdbCopyFlags` | `FdsCopyFlags` | Prefix only |
| `MdbCursorOp` | `FdsCursorOp` | Prefix only |

## 3. Doxygen Group Names in lmdb.h

| Line | Current | Should Be |
|------|---------|-----------|
| 320 | `@defgroup mdb_env Environment Flags` | `@defgroup fds_db Database Flags` |
| 1719 | `@defgroup mdb_cpp C++ Type-Safe Flag Enums` | `@defgroup fds_cpp C++ Type-Safe Flag Enums` |

## 4. Source File Renames (remove mdb_ prefix)

### src/ — 17 modules (each has .cpp, .h, .md)

| Current | New |
|---------|-----|
| mdb_btree.* | btree.* |
| mdb_copy.* | copy.* |
| mdb_core.* | core.* |
| mdb_cursor.* | cursor.* |
| mdb_dbi.* | dbi.* |
| mdb_env.* | env.* |
| mdb_freelist.* | freelist.* |
| mdb_internal.* | internal.* |
| mdb_lock.* | lock.* |
| mdb_meta.* | meta.* |
| mdb_node.* | node.* |
| mdb_page.* | page.* |
| mdb_platform.* | platform.* |
| mdb_scope_exit.h | scope_exit.h |
| mdb_txn.* | txn.* |
| mdb_util.* | util.* |
| mdb_xcursor.* | xcursor.* |

### tools/ — 3 files

| Current | New |
|---------|-----|
| mdb_copy.cpp | copy.cpp |
| mdb_dump.cpp | dump.cpp |
| mdb_load.cpp | load.cpp |

### tests/doctest/ — 16 files

| Current | New |
|---------|-----|
| test_lmdb_basic.cpp | test_basic.cpp |
| test_mdb_backup.cpp | test_backup.cpp |
| test_mdb_basic_ops.cpp | test_basic_ops.cpp |
| test_mdb_comparison.cpp | test_comparison.cpp |
| test_mdb_cursor_ops.cpp | test_cursor_ops.cpp |
| test_mdb_cursor_put.cpp | test_cursor_put.cpp |
| test_mdb_database.cpp | test_database.cpp |
| test_mdb_dupfixed.cpp | test_dupfixed.cpp |
| test_mdb_dupsort.cpp | test_dupsort.cpp |
| test_mdb_env_config.cpp | test_env_config.cpp |
| test_mdb_errors.cpp | test_errors.cpp |
| test_mdb_integerkey.cpp | test_integerkey.cpp |
| test_mdb_readers.cpp | test_readers.cpp |
| test_mdb_subdbs.cpp | test_subdbs.cpp |
| test_mdb_txn.cpp | test_txn.cpp |
| test_mdb_write_flags.cpp | test_write_flags.cpp |

## 5. Replace fds_ Prefix with Namespaces

Remove `fds_` / `FDS_` / `Fds` prefixes from functions, types, and constants. Use C++ namespaces instead.

### Namespace mapping

| Scope | Namespace | Description |
|-------|-----------|-------------|
| Translation-unit-local | `namespace { }` (anonymous) | Symbols only reachable within current .cpp |
| Public API | `namespace fds { }` | Symbols declared in lmdb.h (C++ linkage, breaks C compatibility) |
| Internal cross-TU | `namespace fds::internal { }` | Symbols in headers but not in lmdb.h |

### Examples

```cpp
// Before
static void fds_helper_func();           // local to .cpp
FDS_API int fds_env_open(...);           // public API
void fds_internal_sync(...);             // internal, in header

// After
namespace { void helper_func(); }        // anonymous
namespace fds { int env_open(...); }     // public
namespace fds::internal { void sync(...); }  // internal
```

### Affected symbol types

- Functions (fds_*, mdb_* remnants)
- Types/structs (FDS_*, MDB_* remnants)
- Constants/enums (FDS_*, MDB_* remnants)
- Macros may need conversion to constexpr where possible
