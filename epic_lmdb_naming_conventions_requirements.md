# Implement FDS2 Naming Convention Renames

## Why
The FDS2 codebase currently uses LMDB's unconventional terminology which conflicts with standard database concepts and causes confusion:
- LMDB's "Environment" actually means a database file/instance
- LMDB's "Database" actually means a table/B-tree within that file

Renaming to standard terminology will:
- Reduce confusion for developers working with the codebase
- Make the library clearer for external users
- Improve documentation clarity with intuitive naming

## What
Implement all naming convention changes specified in NAMING.md:

### Type Renames
- `FDS_db` → `FDS_db` (the database)
- `FDS_tid` → `FDS_tid` (table ID handle)
- `FDS_txn` → `FDS_txn`
- `FDS_cursor` → `FDS_cursor`
- `FDS_val` → `FDS_val`
- `FDS_stat` → `FDS_stat`

### Function Renames
- All `mdb_env_*` functions → `fds_db_*`
- All `fds_table_*` functions → `fds_table_*`
- All `mdb_txn_*` functions → `fds_txn_*`
- All `mdb_cursor_*` functions → `fds_cursor_*`
- Data operations: `mdb_get/put/del/cmp/dcmp` → `fds_get/put/del/cmp/dcmp`
- Utilities: `mdb_version`, `mdb_strerror`, `mdb_reader_*` → `fds_*` equivalents
- Special cases: `fds_table_drop` (done), `fds_table_stat` (done)

### Constants/Flags
- Prefix change: `MDB_*` → `FDS_*` (e.g., `MDB_RDONLY` → `FDS_RDONLY`)

### Internal Constants
- `FREE_DBI` → `FREE_TID`
- `MAIN_DBI` → `MAIN_TID`

### Scope
- All source code files
- All header files
- All comments
- All documentation
- No original LMDB names should remain (except where FDS name happens to match)

## Success Criteria
- [ ] All `FDS_db` type references renamed to `FDS_db`
- [ ] All `FDS_tid` type references renamed to `FDS_tid`
- [ ] All other `MDB_*` types renamed to `FDS_*` equivalents
- [ ] All `mdb_env_*` functions renamed to `fds_db_*`
- [ ] All `fds_table_*` functions renamed to `fds_table_*`
- [ ] All `mdb_txn_*` functions renamed to `fds_txn_*`
- [ ] All `mdb_cursor_*` functions renamed to `fds_cursor_*`
- [ ] All `mdb_get/put/del/cmp/dcmp` renamed to `fds_*`
- [ ] All utility functions (`mdb_version`, `mdb_strerror`, `mdb_reader_*`) renamed to `fds_*`
- [ ] All `MDB_*` constants/flags renamed to `FDS_*`
- [ ] Internal constants `FREE_DBI` and `MAIN_DBI` renamed to `FREE_TID` and `MAIN_TID`
- [ ] No remaining references to old `MDB_*` or `mdb_*` names in source, headers, comments, or documentation (except where new name is identical)
- [ ] Project builds successfully
- [ ] All tests pass