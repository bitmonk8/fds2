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

**Current:** `FDS_db`, `fds_db_*` functions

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

**Current:** `FDS_tid` (just an integer handle), `fds_table_open`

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
| `FDS_db` | `FDS_db` | Opaque struct (the database) |
| `FDS_tid` | `FDS_tid` | Table ID (integer handle) |
| `FDS_txn` | `FDS_txn` | Unchanged concept |
| `FDS_cursor` | `FDS_cursor` | Unchanged concept |
| `FDS_val` | `FDS_val` | Unchanged concept |
| `FDS_stat` | `FDS_stat` | Unchanged concept |

## Function Rename Mapping

### Database (was Environment)

| Old Function | New Function |
|--------------|--------------|
| `fds_db_create` | `fds_db_create` |
| `fds_db_open` | `fds_db_open` |
| `fds_db_close` | `fds_db_close` |
| `fds_db_copy` | `fds_db_copy` |
| `fds_db_stat` | `fds_db_stat` |
| `fds_db_info` | `fds_db_info` |
| `fds_db_sync` | `fds_db_sync` |
| `fds_db_set_mapsize` | `fds_db_set_mapsize` |
| `fds_db_set_max_tables` | `fds_db_set_max_tables` |
| `fds_db_set_max_readers` | `fds_db_set_max_readers` |
| `fds_db_get_max_readers` | `fds_db_get_max_readers` |
| `fds_db_get_max_keysize` | `fds_db_get_max_keysize` |
| `fds_db_set_flags` | `fds_db_set_flags` |
| `fds_db_get_flags` | `fds_db_get_flags` |
| `fds_db_get_path` | `fds_db_get_path` |
| `fds_db_get_fd` | `fds_db_get_fd` |

### Table (was Database)

| Old Function | New Function |
|--------------|--------------|
| `fds_table_open` | `fds_table_open` |
| `fds_table_close` | `fds_table_close` |
| `fds_table_flags` | `fds_table_flags` |
| `fds_table_drop` | `fds_table_drop` |
| `fds_table_stat` | `fds_table_stat` |

### Transaction

| Old Function | New Function |
|--------------|--------------|
| `fds_txn_begin` | `fds_txn_begin` |
| `fds_txn_commit` | `fds_txn_commit` |
| `fds_txn_abort` | `fds_txn_abort` |
| `fds_txn_reset` | `fds_txn_reset` |
| `fds_txn_renew` | `fds_txn_renew` |
| `fds_txn_env` | `fds_txn_db` |
| `fds_txn_id` | `fds_txn_id` |

### Cursor

| Old Function | New Function |
|--------------|--------------|
| `fds_cursor_open` | `fds_cursor_open` |
| `fds_cursor_close` | `fds_cursor_close` |
| `fds_cursor_get` | `fds_cursor_get` |
| `fds_cursor_put` | `fds_cursor_put` |
| `fds_cursor_del` | `fds_cursor_del` |
| `fds_cursor_count` | `fds_cursor_count` |
| `fds_cursor_txn` | `fds_cursor_txn` |
| `fds_cursor_tid` | `fds_cursor_tid` |
| `fds_cursor_renew` | `fds_cursor_renew` |

### Data Operations

| Old Function | New Function |
|--------------|--------------|
| `fds_get` | `fds_get` |
| `fds_put` | `fds_put` |
| `fds_del` | `fds_del` |
| `fds_cmp` | `fds_cmp` |
| `fds_dcmp` | `fds_dcmp` |

### Utility

| Old Function | New Function |
|--------------|--------------|
| `fds_version` | `fds_version` |
| `fds_strerror` | `fds_strerror` |
| `fds_reader_list` | `fds_reader_list` |
| `fds_reader_check` | `fds_reader_check` |

## Constants/Flags

Prefix change: `MDB_` → `FDS_` (completed)

Examples:
- `FDS_RDONLY` (was `MDB_RDONLY`)
- `FDS_NOSUBDIR` (was `MDB_NOSUBDIR`)
- `FDS_DUPSORT`

## Internal Constants

| Old | New | Meaning |
|-----|-----|---------|
| `FREE_TID` | `FREE_TID` | Internal table tracking free pages (index 0) |
| `MAIN_TID` | `MAIN_TID` | Default unnamed table (index 1) |

