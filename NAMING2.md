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
