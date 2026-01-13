# mdb_dbi

## Purpose
Manages database handles (DBIs) within an LMDB environment, providing operations for opening, closing, and configuring named databases. Each DBI is an index into per-transaction arrays holding database metadata, comparison functions, and state flags.

## Public
**Key Types:**
- `FDS_tid`: Unsigned integer handle identifying a database within the environment
- Special indices: `MAIN_DBI` (0), `FREE_DBI` (freelist), `CORE_DBS` (first user DB slot)

**Key Functions (declared in lmdb.h):**
- `fds_table_open(txn, name, flags, &dbi)`: Open/create named database
  - `name=NULL` returns MAIN_DBI
  - `flags`: MDB_CREATE (create if missing), MDB_DUPSORT, MDB_INTEGERKEY, etc.
  - Returns MDB_DBS_FULL if max databases reached

- `fds_table_close(env, dbi)`: Close database handle (invalidates in all transactions)
  - Only for named DBs (dbi >= CORE_DBS)
  - Frees database name, increments sequence number

- `fds_table_flags(txn, dbi, &flags)`: Get persistent database flags

- `fds_set_compare(txn, dbi, cmp)`: Set custom key comparison function
- `fds_set_dupsort(txn, dbi, cmp)`: Set custom duplicate value comparison
- `fds_set_relfunc(txn, dbi, rel)`: Set relocation callback for fixed-address data
- `fds_set_relctx(txn, dbi, ctx)`: Set context for relocation callback

- `fds_table_stat(txn, dbi, &stat)`: Get database statistics (depth, pages, entries)

- `fds_table_drop(txn, dbi, del)`: Empty database; if del=1, also delete and close it

**Persistent Flags:**
- `MDB_REVERSEKEY`: Reverse string key comparison
- `MDB_DUPSORT`: Allow duplicate keys with sorted values
- `MDB_INTEGERKEY`: Keys are native integers
- `MDB_DUPFIXED`: Fixed-size duplicate values
- `MDB_INTEGERDUP`: Duplicate values are integers
- `MDB_REVERSEDUP`: Reverse duplicate value comparison

## Internal
**Database Registry Architecture:**
```
FDS_db (persistent across transactions):
  me_dbxs[]:     Database extensions (name, comparators)
  me_dbflags[]:  State flags
  me_dbiseqs[]:  Sequence numbers for change detection
  me_maxdbs:     Maximum database count

FDS_txn (transaction-local view):
  mt_dbs[]:      Database metadata (MDB_db: root, depth, entries)
  mt_dbxs[]:     Copy of me_dbxs for transaction
  mt_dbflags[]:  DB_NEW, DB_VALID, DB_USRVALID, DB_STALE, DB_DIRTY
  mt_dbiseqs[]:  Copy for detecting changes
  mt_numdbs:     Current database count
```

**fds_table_open() Flow:**
1. If name=NULL, return MAIN_DBI with updated flags
2. Check if already open by scanning `mt_dbxs[].md_name`
3. Search MAIN_DBI for database record (stored as F_SUBDATA node)
4. If MDB_CREATE and not found: create new MDB_db record
5. Register in first available slot, set default comparators

**fds_default_cmp():**
- Sets comparison functions based on database flags
- Key comparator: `fds_cmp_memn` (default), `fds_cmp_memnr` (REVERSEKEY), `fds_cmp_cint` (INTEGERKEY)
- Data comparator: NULL if no DUPSORT, else similar pattern for INTEGERDUP/REVERSEDUP

**fds_table_drop0() - Internal Page Freeing:**
- Traverses entire B-tree adding pages to `mt_free_pgs`
- Handles overflow pages (F_BIGDATA)
- Recursively processes sub-databases (F_SUBDATA)
- Optimization: Skips leaf scanning for DUPSORT sub-DBs (no overflow/sub-DBs)

**fds_del0() - Internal Delete:**
- Initializes temporary cursor with xcursor for DUPSORT
- Searches for key (and optional data for GET_BOTH)
- Links cursor into tracking list during delete+rebalance
- Used by `fds_table_drop()` to delete DB record from MAIN_DBI

**Sequence Numbers:**
- Incremented on `fds_table_close()` and when DB is modified
- `TXN_DBI_CHANGED()` macro detects if DB changed since txn start
- Prevents use of stale DBI handles across transactions

**Key Invariants:**
- Named DBs stored in MAIN_DBI as F_SUBDATA nodes
- MAIN_DBI cannot be deleted (only emptied)
- Custom comparators must be set before any data access
