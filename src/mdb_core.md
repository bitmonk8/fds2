# mdb_core

## Purpose

Central dispatcher for LMDB operations, consolidating core functionality that spans multiple subsystems. Contains implementations for key/value comparison dispatch, page memory management (allocation, deallocation, copy-on-write), node operations within pages (search, add, delete), cursor support for duplicate keys (xcursor initialization), and the public API entry points (`mdb_get`, `mdb_put`, `mdb_del`). This module coordinates page management, node manipulation, and B-tree operations by delegating to specialized modules while maintaining the core execution flow.

## Public

### Key Functions

| Function | Purpose |
|----------|---------|
| `mdb_cmp(txn, dbi, a, b)` | Compare two keys using the database's comparison function |
| `mdb_dcmp(txn, dbi, a, b)` | Compare two data items using the database's data comparison function |
| `mdb_get(txn, dbi, key, data)` | Retrieve data for a key from a database |
| `mdb_put(txn, dbi, key, data, flags)` | Store a key/data pair in a database |
| `mdb_del(txn, dbi, key, data)` | Delete a key/data pair from a database |

### Page Operations

| Function | Purpose |
|----------|---------|
| `mdb_page_alloc(mc, num, mp)` | Allocate page(s) from freelist or extend database file |
| `mdb_page_new(mc, flags, num, mp)` | Allocate and initialize a new page with type flags |
| `mdb_page_get(mc, pgno, ret, lvl)` | Retrieve page by number from dirty list or mmap |
| `mdb_page_touch(mc)` | Make page writable via copy-on-write |
| `mdb_page_flush(txn, keep)` | Write dirty pages to disk during commit |
| `mdb_page_spill(m0, key, data)` | Spill dirty pages to disk to free memory |

### Node Operations

| Function | Purpose |
|----------|---------|
| `mdb_node_search(mc, key, exactp)` | Binary search for key within a page |
| `mdb_node_add(mc, indx, key, data, pgno, flags)` | Add a node at specified index |
| `mdb_node_del(mc, ksize)` | Delete node at cursor position |
| `mdb_node_read(mc, leaf, data)` | Read data from a leaf node (handles overflow) |
| `mdb_node_move(csrc, cdst, fromleft)` | Move a node between pages during rebalancing |
| `mdb_node_shrink(mp, indx)` | Compact page after deleting from subpage |

### Freelist Operations

| Function | Purpose |
|----------|---------|
| `mdb_freelist_save(txn)` | Persist freed pages to freeDB during commit |
| `mdb_find_oldest(txn)` | Find minimum active transaction ID for page recycling |

### Xcursor Operations

| Function | Purpose |
|----------|---------|
| `mdb_xcursor_init0(mc)` | Initial setup of sorted-dups cursor |
| `mdb_xcursor_init1(mc, node)` | Final setup with data from main cursor |
| `mdb_xcursor_init2(mc, src_mx, new_dupdata)` | Fixup xcursor after underlying update |

### Usage Patterns

```cpp
// Simple key lookup
MDB_val key, data;
key.mv_data = "mykey";
key.mv_size = 5;
rc = mdb_get(txn, dbi, &key, &data);

// Insert key/value
data.mv_data = "myvalue";
data.mv_size = 7;
rc = mdb_put(txn, dbi, &key, &data, 0);

// Delete entry
rc = mdb_del(txn, dbi, &key, NULL);
```

### Return Values

- `MDB_SUCCESS` (0): Operation completed successfully
- `MDB_NOTFOUND`: Key not found in database
- `MDB_PAGE_FULL`: Page has no room for new node (triggers split)
- `MDB_TXN_FULL`: Transaction's dirty list is full (triggers spill)
- `MDB_MAP_FULL`: Database file reached maximum size
- `ENOMEM`: Memory allocation failed

## Internal

### Architecture

This module acts as a coordination hub:

```
                    +-----------------+
                    |    mdb_core     |
                    |  (dispatcher)   |
                    +--------+--------+
                             |
     +-----------+-----------+-----------+-----------+
     |           |           |           |           |
+----v----+ +----v----+ +----v----+ +----v----+ +----v----+
|mdb_page | |mdb_node | |mdb_btree| |mdb_txn  | |mdb_cursor|
| structs | | structs | |split/   | |commit   | |navigation|
|         | |         | |merge    | |         | |          |
+---------+ +---------+ +---------+ +---------+ +----------+
```

### Files

| File | Contents |
|------|----------|
| `mdb_core.h` | Constants (`MDB_COMMIT_PAGES`, `MAX_WRITE`), module references |
| `mdb_core.cpp` | Primary implementations (~2900 lines) |
| `mdb_page_search.inc` | `#include`d implementation of page search functions |
| `mdb_btree.inc` | `#include`d implementation of B-tree operations |
| `mdb_txn.inc` | `#include`d implementation of transaction operations |

### Page Allocation Strategy

`mdb_page_alloc()` uses a priority-based allocation:

1. **Loose pages** (`mt_loose_pgs`): Pages freed and re-dirtied in same txn; instant reuse
2. **Free page head** (`me_pghead`): Cached pages from freeDB; no I/O needed
3. **FreeDB scan**: Read freeDB records for pages freed by older committed txns
4. **File extension** (`mt_next_pgno`): Allocate new pages at end of database file

```
Allocation Flow:
if (num == 1 && mt_loose_pgs)     -> return loose page
if (me_pghead has contiguous num) -> return from pghead
while (can read more freeDB)      -> merge into me_pghead, retry
if (mt_next_pgno + num < max)     -> extend file, return new pages
else                              -> MDB_MAP_FULL
```

### Copy-on-Write Implementation

`mdb_page_touch()` implements CoW for MVCC:

```
if (page not dirty):
    if (page in spill list):
        unspill -> make writable again
    else:
        allocate new page
        copy content from mmap
        add old pgno to mt_free_pgs
        update parent's child pointer
else if (txn has parent && page dirty in parent):
    copy page to child's dirty list
else:
    already dirty in this txn -> no-op

Update all cursors pointing to old page
```

### Page Lookup Hierarchy

`mdb_page_get()` searches in order:

1. Current txn's dirty list
2. Parent txn's dirty lists (nested txns)
3. Spill lists (pages written early due to memory pressure)
4. Memory-mapped file

Returns `lvl` indicating where page was found:
- `lvl > 0`: Found in dirty list at inheritance level
- `lvl == 0`: Found in mmap (read-only until touched)

### Node Binary Search

`mdb_node_search()` performs binary search within a page:

```cpp
// For LEAF2 pages (fixed-size keys, no node headers):
while (low <= high) {
    i = (low + high) >> 1;
    nodekey.mv_data = LEAF2KEY(mp, i, keysize);
    rc = cmp(key, &nodekey);
    // adjust low/high based on rc
}

// For regular pages:
while (low <= high) {
    i = (low + high) >> 1;
    node = NODEPTR(mp, i);
    nodekey = {NODEKSZ(node), NODEKEY(node)};
    rc = cmp(key, &nodekey);
}
```

Branch pages skip index 0 (has null key, just child pointer).

### Spill Mechanism

When `mt_dirty_room` approaches zero, `mdb_page_spill()`:

1. Estimates space needed for current operation
2. Marks pages in cursor stacks with `P_KEEP` (don't spill)
3. Selects ~1/8 of dirty pages to spill
4. Writes selected pages via `mdb_page_flush()`
5. Clears `P_DIRTY`, records in `mt_spill_pgs`
6. Clears `P_KEEP` flags

Pages in `mt_spill_pgs` are still valid in mmap but can be re-dirtied via `mdb_page_unspill()`.

### Freelist Persistence

`mdb_freelist_save()` runs during commit:

```
Loop until stable:
    Delete consumed freeDB records (pglast < me_pglast)
    Write mt_free_pgs to freeDB record keyed by mt_txnid
    Reserve space for me_pghead in freeDB
    Return loose pages to me_pghead
    Fill reserved records with me_pghead contents
```

The loop handles instability: writing to freeDB may allocate pages, changing the freelist.

### Memory Management

| Function | Purpose |
|----------|---------|
| `mdb_page_malloc(txn, num)` | Allocate page memory; uses cached `me_dpages` for singles |
| `mdb_page_free(env, mp)` | Return single page to `me_dpages` cache |
| `mdb_dpage_free(env, dp)` | Free dirty page; singles cached, overflow freed directly |
| `mdb_dlist_free(txn)` | Free all pages in txn's dirty list (abort/cleanup) |
| `mdb_page_loose(mc, mp)` | Mark freed page as "loose" for same-txn reuse |

### Critical Invariants

- `mdb_page_touch()` must be called before any page modification
- Dirty pages are either in dirty list OR on disk, never both active
- `mt_dirty_room` accurately tracks available dirty list slots
- Loose pages must be consumed or returned to pghead before commit
- Node operations maintain 2-byte alignment for `MDB_node` headers
- Branch page index 0 has null key; binary search starts at index 1

### Dependencies

- `mdb_page.h` - Page structures and flags
- `mdb_node.h` - Node structures and flags
- `mdb_txn.h` - Transaction structures
- `mdb_cursor.h` - Cursor structures
- `mdb_btree.h` - B-tree rebalance operations
- `mdb_freelist.h` - ID list utilities
- `mdb_util.h` - Comparison functions
- `midl.h` - ID list data structures
