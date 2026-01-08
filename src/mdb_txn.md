# mdb_txn

## Purpose

Manages transaction lifecycle, state, and nesting for LMDB's ACID guarantees. Transactions provide isolated, consistent views of the database: read-only transactions share a snapshot via the reader table, while write transactions maintain dirty page lists and coordinate commits through the write mutex. This module handles transaction creation, commit, abort, reset/renew for read-only reuse, and nested transaction support with cursor shadowing and dirty list merging.

## Public

### Key Types

- **`MDB_txn`** - Main transaction structure containing:
  - Transaction ID and environment pointer
  - Dirty page list (write txns) or reader slot (read txns)
  - Per-DB state arrays (`mt_dbs`, `mt_dbflags`, `mt_dbxs`)
  - Nested transaction pointers (`mt_parent`, `mt_child`)
  - Free/loose/spill page lists for memory management

- **`MDB_ntxn`** - Nested transaction wrapper that includes `MDB_txn` plus saved parent freelist state (`MDB_pgstate`) for rollback

- **`MDB_dbx`** - Auxiliary per-database info (static/read-only): database name, key/data comparators, relocation callback

- **`DbStateFlags`** - Per-DB state within a transaction:
  - `Dirty` - DB was modified in this txn
  - `Stale` - Named-DB record needs refresh
  - `New` - DB handle opened in this txn
  - `Valid` / `UsrValid` - Handle is valid for use

- **`TxnFlags`** - Transaction state and behavior:
  - `RdOnly` - Read-only transaction
  - `Finished` - Transaction ended
  - `Error` - Transaction unusable after error
  - `Dirty` - Must write even if dirty list empty
  - `Spills` - Transaction has spilled pages
  - `HasChild` - Has active nested transaction

### Key Functions

| Function | Purpose |
|----------|---------|
| `mdb_txn_begin()` | Create a new transaction (read-only, write, or nested) |
| `mdb_txn_commit()` | Commit transaction changes to database |
| `mdb_txn_abort()` | Discard transaction changes |
| `mdb_txn_reset()` | Release read-only transaction resources, keep handle |
| `mdb_txn_renew()` | Reactivate a reset read-only transaction |
| `mdb_txn_env()` | Get environment handle from transaction |
| `mdb_txn_id()` | Get transaction ID |

### Usage Patterns

```cpp
// Basic read-only transaction
MDB_txn *txn;
mdb_txn_begin(env, NULL, MDB_RDONLY, &txn);
// ... read operations ...
mdb_txn_abort(txn);  // or commit, same effect for read-only

// Basic write transaction
MDB_txn *txn;
mdb_txn_begin(env, NULL, 0, &txn);
// ... write operations ...
rc = mdb_txn_commit(txn);  // writes to disk

// Read-only transaction reuse (avoids allocation overhead)
MDB_txn *txn;
mdb_txn_begin(env, NULL, MDB_RDONLY, &txn);
// ... read operations ...
mdb_txn_reset(txn);   // release reader slot, keep handle
// ... later ...
mdb_txn_renew(txn);   // reacquire reader slot
// ... more reads ...
mdb_txn_abort(txn);   // final cleanup

// Nested write transaction
MDB_txn *parent, *child;
mdb_txn_begin(env, NULL, 0, &parent);
// ... parent writes ...
mdb_txn_begin(env, parent, 0, &child);  // nested
// ... child writes ...
mdb_txn_commit(child);  // merges to parent, doesn't write to disk
// ... more parent writes ...
mdb_txn_commit(parent); // writes everything to disk
```

### Constraints

- **Single writer**: Only one write transaction active at a time (enforced by write mutex)
- **Thread affinity**: A transaction and its cursors must only be used by one thread
- **One transaction per thread**: A thread may only have one active transaction at a time
- **Nested transaction rules**:
  - Only write transactions can have children
  - `MDB_WRITEMAP` mode does not support nested transactions
  - Max one level of nesting active at a time (parent blocked while child active)
- **Reset/renew**: Only valid for read-only transactions
- **Cursor lifetime**: Cursors are invalidated when their transaction ends

## Internal

### Transaction Lifecycle

**Begin (mdb_txn_begin)**:
1. Validate flags and parent constraints
2. For top-level write txn: reuse preallocated `env->me_txn0`
3. For read-only or nested: allocate new `MDB_txn` (or `MDB_ntxn`)
4. Call `mdb_txn_renew0()` to initialize state

**Renew0 (mdb_txn_renew0)** - shared initialization:
1. Read-only: acquire reader slot from `me_txns->mti_readers[]`
2. Write: acquire write mutex, increment txn ID
3. Copy DB metadata from current meta page
4. Initialize dirty/free page lists
5. Set up per-DB state arrays

**Commit (mdb_txn_commit_inner)**:
1. Recursively commit any child transaction
2. For nested txn: merge dirty list, cursors, DB state to parent; return
3. For root write txn:
   - Close cursors
   - Update DB root pointers in MAIN_DBI
   - Save freelist (`mdb_freelist_save`)
   - Flush dirty pages (`mdb_page_flush`)
   - Sync if required
   - Write new meta page (`mdb_env_write_meta`)
4. Call `mdb_txn_end()` with commit mode

**Abort (mdb_txn_abort_inner)**:
1. Recursively abort any child transaction
2. Call `mdb_txn_end()` with abort mode

**End (mdb_txn_end)** - common cleanup:
1. Export or close DBI handles (`mdb_dbis_update`)
2. Read-only: release reader slot (set `mr_txnid = -1`)
3. Write: close cursors, free dirty list, restore parent state if nested
4. Release write mutex (root write txn only)
5. Free transaction struct if not `me_txn0`

### Nested Transaction Mechanics

Nested transactions provide savepoint semantics within a write transaction:

**Creation**:
1. Allocate `MDB_ntxn` with separate dirty list and cursor array
2. Save parent's freelist state in `mnt_pgstate`
3. Copy parent's `me_pghead` (freelist) to new allocation
4. Call `mdb_cursor_shadow()` to backup parent's cursors

**Cursor Shadowing** (`mdb_cursor_shadow`):
- For each parent cursor: allocate backup copy, redirect original to child txn
- Backups stored in `mc_backup` pointer
- Parent cursors are "borrowed" by child until child ends

**Commit**:
- Merge child's free pages to parent's list
- Merge dirty lists (complex: handle spill list conflicts)
- Call `mdb_cursors_close(merge=1)` to restore cursors with updated positions
- Free child's `MDB_ntxn`, restore parent's freelist state

**Abort**:
- Call `mdb_cursors_close(merge=0)` to restore original cursor state
- Free child's dirty list and `MDB_ntxn`
- Restore parent's freelist state from saved `mnt_pgstate`

### Reader Slot Management

Read-only transactions acquire slots in the shared reader table:

1. **Slot acquisition** (in `mdb_txn_renew0`):
   - Lock reader mutex
   - Find free slot (`mr_pid == 0`) or allocate new
   - Write PID and TID, then txn ID (careful ordering for lock-free readers)
   - Store in thread-local storage unless `MDB_NOTLS`

2. **Slot release** (in `mdb_txn_end`):
   - Set `mr_txnid = -1` (marks slot as not actively reading)
   - With `MDB_NOTLS`: also clear `mr_pid` to free slot entirely
   - Without `MDB_NOTLS`: slot stays bound to thread

3. **Reset/renew optimization**:
   - `mdb_txn_reset()`: releases reader lock but keeps handle and slot binding
   - `mdb_txn_renew()`: reacquires fresh snapshot in same slot

### Files

| File | Contents |
|------|----------|
| `mdb_txn.h` | `MDB_txn`, `MDB_ntxn`, `MDB_dbx`, `DbStateFlags`, `TxnFlags`, function declarations |
| `mdb_txn.cpp` | Stub file (implementations are in mdb_txn.inc) |
| `mdb_txn.inc` | All function implementations, `#include`d from mdb.cpp |

### Critical Invariants

- Transaction IDs only increment on successful write commits
- A transaction's view of data is frozen at begin time (snapshot isolation)
- `mt_numdbs` only increases within a transaction; DB handles never shrink
- Write transactions own the dirty list; read transactions never modify pages
- Nested transaction's dirty pages must not conflict with parent's spill list
- `MDB_TXN_BLOCKED` prevents operations when txn is finished, errored, or has child
- Reader slots with `mr_txnid != -1` block page reclamation of that snapshot
