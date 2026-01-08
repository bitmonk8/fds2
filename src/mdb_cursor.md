# mdb_cursor

## Purpose
Provides cursor-based navigation and modification of B-tree databases. Cursors maintain a stack of page pointers representing the path from root to current position, enabling efficient sequential access, random key lookup, and in-place data modification within a transaction context.

## Public
**Key Types:**
- `MDB_cursor`: Main cursor structure holding navigation state and transaction context
- `CursorFlags`: Enum class for cursor state flags (Initialized, Eof, Sub, Del, Untrack, WriteMap, OrigRdOnly)

**Key Functions (declared in lmdb.h):**
- `mdb_cursor_open(txn, dbi, &cursor)`: Create cursor for database, returns MDB_SUCCESS or error
- `mdb_cursor_close(cursor)`: Free cursor resources, removes from transaction tracking
- `mdb_cursor_renew(txn, cursor)`: Reuse cursor with new read-only transaction
- `mdb_cursor_get(cursor, &key, &data, op)`: Retrieve data using cursor operation (MDB_FIRST, MDB_NEXT, MDB_SET, etc.)
- `mdb_cursor_put(cursor, &key, &data, flags)`: Store data at cursor position
- `mdb_cursor_del(cursor, flags)`: Delete current item, optionally all duplicates (MDB_NODUPDATA)
- `mdb_cursor_count(cursor, &count)`: Get duplicate count for current key (DUPSORT only)
- `mdb_cursor_txn(cursor)`: Get transaction handle
- `mdb_cursor_dbi(cursor)`: Get database handle

**Usage Constraints:**
- Cursor must be opened within active transaction
- Write operations require write transaction (not MDB_TXN_RDONLY)
- Cursor becomes invalid if transaction is aborted/reset
- For DUPSORT databases, use MDB_GET_BOTH to position on specific key+data pair

## Internal
**Architecture:**
- Stack-based navigation: `mc_pg[CURSOR_STACK]` holds page pointers from root to leaf
- Key indices: `mc_ki[CURSOR_STACK]` tracks position within each page
- `mc_snum` = stack depth, `mc_top` = index of current (leaf) page

**Navigation Flow:**
1. `mdb_page_search()` fills stack from root to target leaf
2. `mdb_cursor_sibling()` moves horizontally through tree
3. `mdb_cursor_push/pop()` manage stack during vertical movement

**Write Operations:**
- `mdb_cursor_touch()` ensures all pages in stack are writable (COW from parent txn if needed)
- `mdb_cursor_put_inner()` handles node insertion, page splits, overflow pages
- `mdb_cursor_del0()` completes deletion after removing node, triggers rebalance

**Cursor Tracking:**
- Write transactions track cursors via `txn->mt_cursors[dbi]` linked list
- Cursors adjusted when pages split/merge to maintain consistency
- `C_UNTRACK` flag indicates cursor should be removed from list on close

**DUPSORT Handling:**
- `mc_xcursor` points to nested cursor for duplicate values
- `mdb_xcursor_init1()` called when positioning on key with duplicates
- `XCURSOR_REFRESH()` updates sub-page pointer after node movement

**Key Invariants:**
- `mc_flags & C_INITIALIZED` must be set before navigation operations
- `mc_ki[mc_top] < NUMKEYS(mc_pg[mc_top])` for valid position
- After delete, `C_DEL` flag set; next operation handles repositioning
