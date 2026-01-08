# mdb_meta

## Purpose

Defines meta page structures that serve as the root of database snapshots in LMDB. Each LMDB file has two meta pages (pages 0 and 1) that alternate as transaction commit targets. The meta page contains database statistics, the page size, map size, and root page pointers for the free list and main databases. This ping-pong design enables atomic commits without write-ahead logging.

## Public

### Key Types

- **`MDB_db`** - Database statistics and root pointer for a single B-tree:
  - `md_root` - Root page number (`P_INVALID` if empty)
  - `md_depth` - Tree depth (1 = root is leaf)
  - `md_branch_pages`, `md_leaf_pages`, `md_overflow_pages` - Page counts
  - `md_entries` - Total key/value count
  - `md_flags` - Database flags (e.g., `MDB_DUPSORT`, `MDB_INTEGERKEY`)
  - `md_pad` - Also serves as key size for `LEAF2` pages

- **`MDB_meta`** - Meta page content (stored in pages 0 and 1):
  - `mm_magic` - Magic number (`MDB_MAGIC`) for file identification
  - `mm_version` - Data format version (`MDB_DATA_VERSION`)
  - `mm_address` - Fixed mapping address (or 0)
  - `mm_mapsize` - Size of memory-mapped region
  - `mm_psize` - Page size (via `mm_dbs[FREE_DBI].md_pad`)
  - `mm_flags` - Environment flags (via `mm_dbs[FREE_DBI].md_flags`)
  - `mm_dbs[CORE_DBS]` - Built-in databases: `FREE_DBI` (free list), `MAIN_DBI` (default)
  - `mm_last_pg` - Highest page number in use
  - `mm_txnid` - Transaction ID that committed this meta page

### Key Constants

| Constant | Value | Description |
|----------|-------|-------------|
| `FREE_DBI` | 0 | Database index for free page list |
| `MAIN_DBI` | 1 | Database index for default/main database |
| `CORE_DBS` | 2 | Number of built-in databases |
| `NUM_METAS` | 2 | Number of meta pages (ping-pong) |
| `MDB_VALID` | 0x8000 | Flag: DB handle is valid |
| `PERSISTENT_FLAGS` | 0x7FFF | Flags stored in file (excludes `MDB_VALID`) |

### Key Functions

| Function | Purpose |
|----------|---------|
| `mdb_env_read_header()` | Read and validate meta page from file |
| `mdb_env_pick_meta()` | Select meta page with newest (or oldest) txnid |
| `mdb_env_init_meta0()` | Initialize meta page structure for new database |
| `mdb_env_init_meta()` | Write initial meta pages to new database file |

### Usage Patterns

```cpp
// Opening existing database - read and validate meta
MDB_meta meta;
rc = mdb_env_read_header(env, 0, &meta);
if (rc == ENOENT) {
    // New database, initialize meta
    mdb_env_init_meta0(env, &meta);
    rc = mdb_env_init_meta(env, &meta);
}

// Get current snapshot for reading
MDB_meta *meta = mdb_env_pick_meta(env);
txnid_t current_txn = meta->mm_txnid;
pgno_t root = meta->mm_dbs[MAIN_DBI].md_root;
```

### Constraints

- Meta pages must pass magic number and version validation
- `mm_txnid` must be non-zero for valid snapshots
- Named databases are stored as sub-trees in `MAIN_DBI`
- `mm_last_pg` defines the valid page range; pages beyond are unallocated

## Internal

### Meta Page Layout

```
Page 0 or 1:
+------------------+  offset 0
| Page Header      |  mp_pgno, mp_flags=P_META, etc.
+------------------+  offset PAGEHDRSZ
| mm_magic         |  0xBEEFC0DE
+------------------+
| mm_version       |  Format version (1)
+------------------+
| mm_address       |  Fixed map address or NULL
+------------------+
| mm_mapsize       |  mmap region size
+------------------+
| mm_dbs[0]        |  FREE_DBI: free list database
|   .md_pad        |  (Also mm_psize: page size)
|   .md_flags      |  (Also mm_flags: env flags)
|   .md_depth      |
|   .md_*_pages    |
|   .md_entries    |
|   .md_root       |  Root of free list B-tree
+------------------+
| mm_dbs[1]        |  MAIN_DBI: main database
|   ...            |
|   .md_root       |  Root of main B-tree
+------------------+
| mm_last_pg       |  Last allocated page number
+------------------+
| mm_txnid         |  Committing transaction ID
+------------------+
```

### Ping-Pong Commit Protocol

LMDB's atomic commit uses alternating meta pages:

1. **Read phase**: Pick meta page with higher `mm_txnid`
2. **Write phase**: Transaction N writes to meta page `N % 2`
3. **Commit**: Update `mm_txnid` last (atomic on aligned write)

Recovery after crash:
- Read both meta pages
- Use one with higher valid `mm_txnid`
- Incomplete writes leave old meta intact

`MDB_PREVSNAPSHOT` flag inverts selection to read older snapshot (for recovery tools).

### Meta Page Initialization

`mdb_env_init_meta0()` sets up a fresh meta structure:
- `mm_magic = MDB_MAGIC`
- `mm_version = MDB_DATA_VERSION`
- `mm_psize` from environment or OS page size
- Both `md_root` set to `P_INVALID` (empty trees)

`mdb_env_init_meta()` writes both meta pages:
- Allocates page-aligned buffer
- Writes page 0 with `mm_txnid = 0`
- Writes page 1 with `mm_txnid = 1` (so page 1 is "current")

### Database Handle Validation

The `MDB_VALID` flag in `md_flags` indicates a DB handle is open:
- Set by `mdb_dbi_open()` in `me_dbflags[]`
- Cleared on `mdb_dbi_close()`
- `PERSISTENT_FLAGS` mask strips it before disk storage

### Files

| File | Contents |
|------|----------|
| `mdb_meta.h` | `MDB_db`, `MDB_meta`, constants, function declarations |
| `mdb_meta.cpp` | Stub (implementations in `mdb_env.cpp`) |
| `mdb_env.cpp` | `mdb_env_read_header()`, `mdb_env_pick_meta()`, `mdb_env_init_meta*()` |

### Critical Invariants

- `mm_magic` must equal `MDB_MAGIC` or file is not LMDB format
- `mm_version` must match `MDB_DATA_VERSION` or file is incompatible
- `mm_txnid` is monotonically increasing; never reused
- `mm_last_pg >= 1` (meta pages are 0 and 1)
- `mm_psize` must be power of 2, within [512, 65536]
- Unused space in meta page is reserved; do not assume zero-filled

### Relationship to Transactions

- Read transactions snapshot meta at start; see consistent view
- Write transaction copies meta to `mt_dbs[]`, modifies during txn
- Commit updates meta page atomically (single sector write)
- Nested transactions don't write meta until outermost commits
