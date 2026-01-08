# mdb_page

## Purpose

Defines page structures, flags, and operations for LMDB's memory-mapped B-tree storage. Pages are the fundamental unit of storage: every database key/value, metadata, and free list entry resides in pages that are mapped directly from the data file. This module handles page allocation, deallocation, copy-on-write (CoW) semantics, spilling to disk, and B-tree page search traversal.

## Public

### Key Types

- **`PageFlags`** - Enum class for page type and state flags:
  - `Branch`, `Leaf`, `Overflow`, `Meta` - Page types
  - `Leaf2` - Compact leaf for `MDB_DUPFIXED` records (no node headers)
  - `Subp` - Sub-page embedded in a node for `MDB_DUPSORT`
  - `Dirty`, `Loose`, `Keep` - Transaction state flags

- **`MDB_page`** - Common page header (12-16 bytes depending on architecture):
  - `mp_pgno` / `mp_next` - Page number or next pointer in free list
  - `mp_flags` - `PageFlags` cast to uint16_t
  - `mp_lower` / `mp_upper` - Free space bounds (or `mp_pages` for overflow count)
  - `mp_ptrs[]` - Zero-length array; node pointers grow down from here

- **`MDB_page2`** - Alternate header for 2-byte aligned access on strict-alignment platforms

### Key Functions

| Function | Purpose |
|----------|---------|
| `mdb_page_get()` | Retrieve page by number; checks dirty list, spill list, then mmap |
| `mdb_page_touch()` | Make page writable via CoW; adds to dirty list |
| `mdb_page_new()` | Allocate and initialize a new page |
| `mdb_page_search()` | Find leaf page for a key; builds cursor stack |
| `mdb_page_split()` | Split full page during insertion |
| `mdb_page_merge()` | Merge underfull pages during deletion |

### Usage Patterns

```cpp
// Searching for a key's page
MDB_cursor mc;
mdb_cursor_init(&mc, txn, dbi, nullptr);
rc = mdb_page_search(&mc, &key, MDB_PS_MODIFY);
// mc now points to the leaf page containing or nearest to key

// Making a page writable before modification
rc = mdb_page_touch(mc);  // CoW if needed, page now in dirty list
```

### Constraints

- Page sizes are powers of 2, minimum 512, maximum 65536 bytes
- Pages 0-1 are reserved for meta pages
- `mp_lower` grows upward (node pointers), `mp_upper` grows downward (node data)
- Overflow pages have valid header only on first page; `mp_pages` indicates count

## Internal

### Page Layout

```
+----------------+  offset 0
|   mp_pgno      |  Page number (or mp_next for freed pages)
+----------------+
|   mp_pad       |  Key size for LEAF2 pages
+----------------+
|   mp_flags     |  PageFlags
+----------------+
|   mp_lower     |  End of node pointer array (grows up)
+----------------+
|   mp_upper     |  Start of node data area (grows down)
+----------------+  <- PAGEHDRSZ (12 bytes on 32-bit, 16 on 64-bit)
|   mp_ptrs[0]   |  Node pointers (indices into page)
|   mp_ptrs[1]   |
|   ...          |  <- free space between mp_lower and mp_upper
+----------------+  <- mp_upper
|   Node N data  |  Nodes stored from page end, growing upward
|   Node N-1     |
|   ...          |
+----------------+  offset pagesize
```

### Copy-on-Write Semantics

1. **Clean page**: Points to mmap'd file data; read-only
2. **Dirty page**: Copied to malloc'd memory; in txn's dirty list
3. **Spilled page**: Dirty page written to disk early (memory pressure)
4. **Loose page**: Was dirtied then freed; can be reused without disk I/O

`mdb_page_touch()` implements CoW:
- If page already dirty in this txn: no-op
- If page in parent txn's dirty list: copy to new allocation
- If page in spill list: `mdb_page_unspill()` to make writable again
- Otherwise: allocate, copy from mmap, add to dirty list

### Page Search Algorithm

`mdb_page_search()` builds cursor stack from root to leaf:

1. Validate transaction not blocked
2. Refresh stale DB root from MAIN_DBI if needed
3. Load root page into `mc_pg[0]`
4. Call `mdb_page_search_root()`:
   - While on branch page: binary search for key, descend to child
   - Touch pages if `MDB_PS_MODIFY` flag set
   - Push each page onto cursor stack
5. Return with cursor at leaf page

### Spill/Unspill Mechanism

When dirty list exceeds threshold:
1. `mdb_page_spill()` writes selected dirty pages to disk
2. Clears `P_DIRTY`, adds page numbers to spill list
3. `mdb_pages_xkeep()` prevents spilling pages in active cursor stacks

If spilled page needs modification:
1. `mdb_page_unspill()` removes from spill list
2. Reallocates page memory, sets `P_DIRTY`
3. For writemap mode: page stays in place

### Split/Merge Operations

**Split** (`mdb_page_split`):
- Triggered when `mdb_node_add()` returns `MDB_PAGE_FULL`
- Creates new sibling page, redistributes nodes
- May recursively split parent branch pages
- Special handling for `MDB_APPEND` mode (split at end)

**Merge** (`mdb_page_merge`):
- Triggered when page fill < `FILL_THRESHOLD` (25%)
- Moves all nodes to sibling, frees source page
- Updates parent's branch node to point to merged page

### Files

| File | Contents |
|------|----------|
| `mdb_page.h` | `PageFlags`, `MDB_page`, accessor macros, function declarations |
| `mdb_page.cpp` | Stub file (documents that implementations are elsewhere) |
| `mdb_page_search.inc` | `mdb_page_search()`, `mdb_page_search_root()`, `mdb_page_search_lowest()` |
| `mdb_core.cpp` | Most page function implementations |

### Critical Invariants

- Every allocated page is either in dirty list OR on disk (never both active)
- Page numbers are stable within a transaction
- `mp_lower <= mp_upper` always; violation means page corruption
- Sub-pages (`P_SUBP`) are embedded in nodes, not in page table
- Loose pages must be reused or freed before txn commit
