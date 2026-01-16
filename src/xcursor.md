# mdb_xcursor

## Purpose
Implements nested cursor support for DUPSORT databases, enabling navigation through sorted duplicate values for a given key. The xcursor treats duplicate data items as keys in a sub-database, providing a second level of B-tree traversal within the main cursor's current position.

## Public
**Key Types:**
- `FDS_xcursor`: Container holding sub-cursor state for duplicate value navigation
  - `mx_cursor`: Embedded FDS_cursor for traversing the duplicate sub-database
  - `mx_db`: Database metadata (root, depth, entry count) for duplicates
  - `mx_dbx`: Auxiliary info with comparator (uses parent's md_dcmp as key comparator)
  - `mx_dbflag`: Validity flags for the duplicate database

**Key Macros:**
- `XCURSOR_INITED(mc)`: Test if xcursor exists and is initialized for use
- `XCURSOR_REFRESH(mc, top, mp)`: Update xcursor's sub-page pointer after node movement

**Usage Pattern:**
1. Parent cursor positions on key with FDS_DUPSORT database
2. If key has duplicates (NodeFlags::DupData flag), xcursor is auto-initialized
3. Operations like CursorOp::NextDup, CursorOp::PrevDup navigate via xcursor
4. `fds_cursor_count()` returns `mx_db.md_entries` for duplicate count

## Internal
**Three-Level Architecture:**
```
Level 1: Main Database (regular cursor)
Level 2: Named Sub-Database (optional)
Level 3: Duplicate Sub-Database (xcursor's mx_cursor)
```

**Initialization Functions (implemented in mdb_core.cpp):**
- `mdb_xcursor_init0(mc)`: One-time setup when opening DUPSORT database
  - Sets up static fields: txn pointer, db/dbx pointers to local structs
  - Copies parent's data comparator as xcursor's key comparator
  - Marks sub-cursor with C_SUB flag

- `mdb_xcursor_init1(mc, node)`: Called when positioning on key with duplicates
  - Detects storage mode from node flags:
    - NodeFlags::DupData only: Inline sub-page embedded in node data
    - NodeFlags::SubData: Separate sub-database with its own B-tree
  - For inline: Single-page cursor, immediately initialized
  - For sub-DB: Loads metadata, cursor finds root on first access

- `mdb_xcursor_init2(mc, src_mx, new_dupdata)`: Fixup after tree rebalancing
  - Copies metadata from up-to-date source xcursor
  - Handles conversion from non-DUPDATA to DUPDATA node

**Duplicate Storage Strategies:**
- **Inline sub-page**: Small number of duplicates stored directly in node
  - Single page, P_SUBP flag set
  - `mx_cursor.mc_pg[0]` points directly to sub-page
  - Fast access, no additional page reads

- **Sub-database**: Large number of duplicates in separate B-tree
  - NodeFlags::SubData flag set, node contains FDS_dbi metadata
  - Full multi-level tree navigation
  - Grows automatically when inline sub-page overflows

**Comparator Switching:**
- Parent's `md_dcmp` (data comparator) becomes xcursor's `md_cmp` (key comparator)
- Allows duplicate values to be sorted as first-class keys
- `md_dcmp` in xcursor is always NULL (no nested duplicates)

**Key Invariants:**
- xcursor only exists for databases with FDS_DUPSORT flag
- `mx_cursor.mc_flags & C_SUB` always set for sub-cursors
- After delete of last duplicate, xcursor becomes uninitialized
