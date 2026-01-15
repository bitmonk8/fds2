# mdb_dbi

## Purpose
Manages database handles (DBIs) within an LMDB environment, providing operations for opening, closing, and configuring named databases. Each DBI is an index into per-transaction arrays holding database metadata, comparison functions, and state flags.

## Public
**Key Types:**
- `FDS_tid`: Unsigned integer handle identifying a database within the environment
- Special indices: `MAIN_TID` (0), `FREE_TID` (freelist), `CORE_DBS` (first user DB slot)

**Key Functions (declared in fds.h):**
- `fds_table_open(txn, name, flags, &dbi)`: Open/create named database
  - `name=NULL` returns MAIN_TID
  - `flags`: FDS_CREATE (create if missing), FDS_DUPSORT, FDS_INTEGERKEY, etc.
  - Returns FDS_DBS_FULL if max databases reached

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
- `FDS_REVERSEKEY`: Reverse string key comparison
- `FDS_DUPSORT`: Allow duplicate keys with sorted values
- `FDS_INTEGERKEY`: Keys are native integers
- `FDS_DUPFIXED`: Fixed-size duplicate values
- `FDS_INTEGERDUP`: Duplicate values are integers
- `FDS_REVERSEDUP`: Reverse duplicate value comparison

## Internal
**Database Registry Architecture:**
```
FDS_db (persistent across transactions):
  me_dbxs[]:     Database extensions (name, comparators)
  me_dbflags[]:  State flags
  me_dbiseqs[]:  Sequence numbers for change detection
  me_maxdbs:     Maximum database count

FDS_txn (transaction-local view):
  mt_dbs[]:      Database metadata (FDS_dbi: root, depth, entries)
  mt_dbxs[]:     Copy of me_dbxs for transaction
  mt_dbflags[]:  DB_NEW, DB_VALID, DB_USRVALID, DB_STALE, DB_DIRTY
  mt_dbiseqs[]:  Copy for detecting changes
  mt_numdbs:     Current database count
```

**fds_table_open() Flow:**
1. If name=NULL, return MAIN_TID with updated flags
2. Check if already open by scanning `mt_dbxs[].md_name`
3. Search MAIN_TID for database record (stored as NodeFlags::SubData node)
4. If FDS_CREATE and not found: create new FDS_dbi record
5. Register in first available slot, set default comparators

**fds_default_cmp():**
- Sets comparison functions based on database flags
- Key comparator: `fds_cmp_memn` (default), `fds_cmp_memnr` (REVERSEKEY), `fds_cmp_cint` (INTEGERKEY)
- Data comparator: NULL if no DUPSORT, else similar pattern for INTEGERDUP/REVERSEDUP

**table_drop0() - Internal Page Freeing:**
- Traverses entire B-tree adding pages to `mt_free_pgs`
- Handles overflow pages (NodeFlags::BigData)
- Recursively processes sub-databases (NodeFlags::SubData)
- Optimization: Skips leaf scanning for DUPSORT sub-DBs (no overflow/sub-DBs)

**del0() - Internal Delete:**
- Initializes temporary cursor with xcursor for DUPSORT
- Searches for key (and optional data for GET_BOTH)
- Links cursor into tracking list during delete+rebalance
- Used by `fds_table_drop()` to delete DB record from MAIN_TID

**Sequence Numbers:**
- Incremented on `fds_table_close()` and when DB is modified
- `TXN_DBI_CHANGED()` macro detects if DB changed since txn start
- Prevents use of stale DBI handles across transactions

**Key Invariants:**
- Named DBs stored in MAIN_TID as NodeFlags::SubData nodes
- MAIN_TID cannot be deleted (only emptied)
- Custom comparators must be set before any data access
