# mdb_node

## Purpose

Provides B-tree node structures and operations for key-value storage within LMDB pages. Nodes are the fundamental data units stored in B-tree pages, containing keys and either values (leaf nodes) or child page pointers (branch nodes). This module handles node search, insertion, deletion, and data retrieval including overflow page handling.

## Public

**Key Types:**
- `NodeFlags` - Enum flags for node type: `None`, `BigData` (overflow), `SubData` (sub-database), `DupData` (duplicates)
- `MDB_node` - Node structure with `mn_lo`/`mn_hi` (data size or pgno), `mn_flags`, `mn_ksize`, `mn_data[]`

**Key Macros:**
- `NODESIZE` - Size of node header (8 bytes), excludes key/data
- `INDXSIZE(k)` - Size needed for branch node with key k
- `LEAFSIZE(k, d)` - Size needed for leaf node with key k and data d
- `NODEPTR(p, i)` - Get pointer to node i in page p
- `NODEKEY(node)` / `NODEDATA(node)` - Get key/data pointers
- `NODEPGNO(node)` / `NODEKSZ(node)` / `NODEDSZ(node)` - Get page number/key size/data size
- `LEAF2KEY(p, i, ks)` - Access key in LEAF2 (fixed-size) page

**Core Functions:**
- `mdb_node_search(mc, key, exactp)` - Binary search for key in page, returns node or NULL
- `mdb_node_read(mc, leaf, data)` - Read node data, handles overflow pages
- `mdb_leaf_size(env, key, data)` / `mdb_branch_size(env, key)` - Calculate node sizes
- `mdb_node_add(mc, indx, key, data, pgno, flags)` - Insert node at index
- `mdb_node_del(mc, ksize)` - Delete node at cursor position
- `mdb_node_shrink(mp, indx)` - Compact page after subpage deletion
- `mdb_node_move(csrc, cdst, fromleft)` - Move node between pages for rebalancing
- `mdb_update_key(mc, key)` - Replace branch node key

**Usage Constraints:**
- Nodes must be 2-byte aligned
- Branch nodes store child pgno in `mn_lo`/`mn_hi`/`mn_flags`, not flags
- `F_BIGDATA` nodes store pgno to overflow page, not actual data
- LEAF2 pages (for `MDB_DUPFIXED`) have no node headers, just contiguous keys

## Internal

**Architecture:**
- Header (`mdb_node.h`): Type definitions, macros, function declarations
- Stub (`mdb_node.cpp`): Exists for build verification only
- Implementation (`mdb_node.inc`): Actual code, `#include`d from `mdb.cpp` for internal struct access

**Binary Search Algorithm (`mdb_node_search`):**
- `low` starts at 0 for leaf pages, 1 for branch pages (branch has implicit left pointer)
- For integer keys on branch pages, uses optimized `mdb_cmp_int`/`mdb_cmp_long` instead of `mdb_cmp_cint`
- Returns NULL if no entry >= search key exists
- Sets `mc_ki[mc_top]` to the found/insertion index
- LEAF2 pages: keys accessed via `LEAF2KEY()`, node pointer is fake

**Overflow Page Handling (`mdb_node_read`):**
- Unreferences previous overflow page via `MC_OVPG(mc)` before loading new
- If `F_BIGDATA`: first 8 bytes of node data contain overflow page number
- Overflow page data accessed via `METADATA(omp)`

**Node Byte Layout:**
```
[mn_lo:2][mn_hi:2][mn_flags:2][mn_ksize:2][key:mn_ksize][data:mn_lo|mn_hi<<16]
         ^-- little-endian: mn_lo first; big-endian: mn_hi first
```

**Dependencies:**
- `mdb_internal.h` - Core types (`MDB_val`, `pgno_t`, `indx_t`)
- `mdb_page.h` - Page structures (`MDB_page`, `NUMKEYS`, `IS_LEAF`, etc.)
- Uses: `mdb_page_get()`, `mdb_cmp_*()` comparison functions

**Invariants:**
- All cursors in transaction must be adjusted when nodes move
- Node size must fit in page (checked by caller)
- `mn_flags` only valid for leaf nodes; branch nodes use this field for upper bits of pgno on 64-bit systems
