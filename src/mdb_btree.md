# mdb_btree

## Purpose

Implements B-tree structural operations for maintaining tree balance after insertions and deletions. Handles page splitting when nodes overflow, page merging when pages become underfilled, and tree rebalancing to maintain optimal fill factors. These operations preserve B-tree invariants and ensure consistent tree height across all paths.

## Public

**Core Functions:**
- `mdb_page_split(mc, newkey, newdata, newpgno, nflags)` - Split full page and insert new node
- `mdb_page_merge(csrc, cdst)` - Merge source page into destination during deletion
- `mdb_rebalance(mc)` - Rebalance tree after deletion when fill factor drops
- `mdb_cursor_copy(csrc, cdst)` - Copy cursor state (helper for tree operations)

**Function Behaviors:**

*mdb_page_split:*
- Creates right sibling page for overflow nodes
- If splitting root: creates new parent branch page, increases tree depth
- Determines split point (usually middle, biased for sequential inserts)
- Copies separator key to parent (may trigger recursive parent split)
- Updates all cursors pointing to affected pages
- Sets `MDB_TXN_ERROR` on failure

*mdb_rebalance:*
- Branch pages require minimum 2 keys
- Leaf pages require minimum 1 key
- Empty root: clears tree structure (`md_root = P_INVALID`)
- Single-child branch root: collapses root, decreases tree depth
- Underfilled page: moves key from neighbor or merges with neighbor

*mdb_page_merge:*
- Copies all nodes from source to destination
- Frees source page, adds to free list
- For branch pages, finds lowest key in subtree for first node
- Recursively rebalances parent after merge

**Flags:**
- `MDB_APPEND` - Optimizes split for sequential inserts (empties right page)
- `MDB_RESERVE` - Returns pointer to allocated data area
- `MDB_SPLIT_REPLACE` - Internal flag for key replacement during split

## Internal

**Architecture:**
- Header (`mdb_btree.h`): Function declarations
- Stub (`mdb_btree.cpp`): Exists for build verification only
- Implementation (`mdb_btree.inc`): Actual code, `#include`d from `mdb.cpp`

**Page Split Algorithm:**
1. Create right sibling page with `mdb_page_new()`
2. If root split needed (`mc_top < 1`): create new branch root, shift page stack
3. Calculate split point:
   - Default: `(nkeys+1) / 2`
   - For large items or few keys: scan to find where psize > pmax
   - Sequential insert hint: bias toward emptier right page
4. LEAF2 pages: memcpy key blocks directly (no node headers)
5. Regular pages: use temp copy page, iterate and add nodes to right page
6. Add separator key to parent (may trigger recursive split)
7. Copy temp page content back to original page
8. Adjust all cursors in transaction

**Rebalance Decision Tree:**
```
if (fill >= FILL_THRESHOLD && keys >= minkeys):
    return SUCCESS  // no rebalance needed
if (snum < 2):  // root page
    if (empty):
        clear tree structure
    else if (branch with 1 key):
        collapse root
else:  // non-root page
    find neighbor (prefer left)
    if (neighbor above threshold):
        move one key
    else:
        merge pages
```

**Page Merge Flow:**
1. Mark destination dirty via `mdb_page_touch()`
2. For branch pages: find lowest key in source subtree for node 0
3. Copy all nodes with `mdb_node_add()`
4. Unlink source from parent with `mdb_node_del()`
5. Free source page via `mdb_page_loose()`
6. Adjust all cursors pointing to source or parent
7. Pop cursor and recursively rebalance parent

**Cursor Adjustment:**
- `WITH_CURSOR_TRACKING(cursor, operation)` - Enables cursor fixups during operation
- All cursors in `mc_txn->mt_cursors[dbi]` must be checked
- Sub-cursors accessed via `mc_xcursor->mx_cursor` when `C_SUB` flag set
- `XCURSOR_REFRESH()` called for leaf pages to refresh xcursor state

**Critical Constants:**
- `FILL_THRESHOLD` - Minimum fill percentage before rebalancing (derived from page size)
- `keythresh = me_psize >> 7` - Threshold for "small" item count
- `pmax = me_psize - PAGEHDRSZ` - Maximum free space in empty page

**Dependencies:**
- `mdb_node.h` - Node operations (`mdb_node_add`, `mdb_node_del`, `mdb_node_search`)
- `mdb_page.h` - Page operations (`mdb_page_new`, `mdb_page_touch`, `mdb_page_loose`)
- `mdb_cursor.h` - Cursor navigation (`mdb_cursor_sibling`, `mdb_cursor_pop`)

**Invariants:**
- Tree height consistent across all paths
- Branch pages always have >= 2 keys (except collapsing root)
- All cursors must remain valid after structural operations
- Page fill factor maintained above threshold
- Root can only be collapsed, never merged with sibling
