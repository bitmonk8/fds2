# FDS2 Naming Conventions

This document tracks terminology changes from upstream LMDB to clearer names.

## Problem: LMDB's Confusing Terminology

LMDB uses unconventional names that conflict with standard database terminology:

| LMDB Term | LMDB Meaning | Standard Meaning | Confusion Level |
|-----------|--------------|------------------|-----------------|
| Environment | Database file/instance | Config/runtime context | High |
| Database | Named B-tree (table) | Separate file/schema | High |
| Transaction | MVCC snapshot | Same | None |
| Cursor | B-tree iterator | Same | None |

## Proposed Renames

### Environment → Database

**Current:** `MDB_env`, `mdb_env_*` functions

**LMDB's "Environment" actually manages:**
- Single memory-mapped file (the actual database)
- Page allocation and free list
- Reader/writer locks
- All transactions and cursors

**Why "Database":**
- Matches standard terminology - this IS the database
- What users expect when they hear "database"
- Clear hierarchical relationship: Database contains Tables

**Alternatives considered:**
- "Store" - Accurate but less familiar
- "Instance" - Too generic
- "Connection" - Implies network, LMDB is embedded

### Database → Table (handle type: `FDS_tid`)

**Current:** `MDB_dbi` (just an integer handle), `mdb_dbi_open`

**LMDB's "Database" actually is:**
- A named B-tree within the single file
- Integer handle (0-N) indexing into an array
- Logical partition, not a separate file
- All "databases" share the same file, locks, transactions

**Why "Table":**
- Familiar from SQL: multiple tables in one database
- Accurately represents a named key-value namespace
- Clear hierarchical relationship: Database contains Tables

**Handle type `FDS_tid`:**
- Short for "table ID"
- Makes clear it's an integer handle, not an opaque struct
- Functions use `fds_table_*` (operations on tables)
- Getters return `FDS_tid` (e.g., `fds_cursor_tid`)

**Alternatives considered:**
- "Keyspace" - Less familiar, but accurate
- "Collection" - MongoDB terminology, reasonable
- "Namespace" - Too generic
- "Tree" - Implementation detail, not concept

## Type Rename Mapping

| Old Type | New Type | Notes |
|----------|----------|-------|
| `MDB_env` | `FDS_db` | Opaque struct (the database) |
| `MDB_dbi` | `FDS_tid` | Table ID (integer handle) |
| `MDB_txn` | `FDS_txn` | Unchanged concept |
| `MDB_cursor` | `FDS_cursor` | Unchanged concept |
| `MDB_val` | `FDS_val` | Unchanged concept |
| `MDB_stat` | `FDS_stat` | Unchanged concept |

## Function Rename Mapping

### Database (was Environment)

| Old Function | New Function |
|--------------|--------------|
| `mdb_env_create` | `fds_db_create` |
| `mdb_env_open` | `fds_db_open` |
| `mdb_env_close` | `fds_db_close` |
| `mdb_env_copy` | `fds_db_copy` |
| `mdb_env_stat` | `fds_db_stat` |
| `mdb_env_info` | `fds_db_info` |
| `mdb_env_sync` | `fds_db_sync` |
| `mdb_env_set_mapsize` | `fds_db_set_mapsize` |
| `mdb_env_set_maxdbs` | `fds_db_set_max_tables` |
| `mdb_env_set_maxreaders` | `fds_db_set_max_readers` |
| `mdb_env_get_maxreaders` | `fds_db_get_max_readers` |
| `mdb_env_get_maxkeysize` | `fds_db_get_max_keysize` |
| `mdb_env_set_flags` | `fds_db_set_flags` |
| `mdb_env_get_flags` | `fds_db_get_flags` |
| `mdb_env_get_path` | `fds_db_get_path` |
| `mdb_env_get_fd` | `fds_db_get_fd` |

### Table (was Database)

| Old Function | New Function |
|--------------|--------------|
| `mdb_dbi_open` | `fds_table_open` |
| `mdb_dbi_close` | `fds_table_close` |
| `mdb_dbi_flags` | `fds_table_flags` |
| `fds_table_drop` | `fds_table_drop` |
| `fds_table_stat` | `fds_table_stat` |

### Transaction

| Old Function | New Function |
|--------------|--------------|
| `mdb_txn_begin` | `fds_txn_begin` |
| `mdb_txn_commit` | `fds_txn_commit` |
| `mdb_txn_abort` | `fds_txn_abort` |
| `mdb_txn_reset` | `fds_txn_reset` |
| `mdb_txn_renew` | `fds_txn_renew` |
| `mdb_txn_env` | `fds_txn_db` |
| `mdb_txn_id` | `fds_txn_id` |

### Cursor

| Old Function | New Function |
|--------------|--------------|
| `mdb_cursor_open` | `fds_cursor_open` |
| `mdb_cursor_close` | `fds_cursor_close` |
| `mdb_cursor_get` | `fds_cursor_get` |
| `mdb_cursor_put` | `fds_cursor_put` |
| `mdb_cursor_del` | `fds_cursor_del` |
| `mdb_cursor_count` | `fds_cursor_count` |
| `mdb_cursor_txn` | `fds_cursor_txn` |
| `mdb_cursor_dbi` | `fds_cursor_tid` |
| `mdb_cursor_renew` | `fds_cursor_renew` |

### Data Operations

| Old Function | New Function |
|--------------|--------------|
| `mdb_get` | `fds_get` |
| `mdb_put` | `fds_put` |
| `mdb_del` | `fds_del` |
| `mdb_cmp` | `fds_cmp` |
| `fds_dcmp` | `fds_dcmp` |

### Utility

| Old Function | New Function |
|--------------|--------------|
| `mdb_version` | `fds_version` |
| `mdb_strerror` | `fds_strerror` |
| `mdb_reader_list` | `fds_reader_list` |
| `mdb_reader_check` | `fds_reader_check` |

## Constants/Flags

Prefix change: `MDB_` → `FDS_`

Examples:
- `MDB_RDONLY` → `FDS_RDONLY`
- `MDB_NOSUBDIR` → `FDS_NOSUBDIR`
- `MDB_DUPSORT` → `FDS_DUPSORT`

## Internal Constants

| Old | New | Meaning |
|-----|-----|---------|
| `FREE_DBI` | `FREE_TID` | Internal table tracking free pages (index 0) |
| `MAIN_DBI` | `MAIN_TID` | Default unnamed table (index 1) |

