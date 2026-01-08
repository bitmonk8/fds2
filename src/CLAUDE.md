# CLAUDE.md - AI Agent Guide for LMDB Codebase

This document helps AI agents (and developers) navigate and understand the LMDB codebase documentation system.

## Documentation System Overview

This codebase uses a three-tier documentation approach:

1. **Module `.md` files** - High-level overview of each module's purpose and architecture
2. **In-source `//` comments** - Structured comments at function/type definitions
3. **Doxygen `/** */` comments** - API documentation (existing, preserved)

### Module Documentation Files

Each module has a corresponding `.md` file in `src/` with three sections:

```markdown
# module_name

## Purpose
[1-3 sentences: what this module does and why it exists]

## Public
[For API consumers: key types, functions, usage patterns, constraints]

## Internal
[For maintainers: architecture, algorithms, invariants, gotchas]
```

### In-Source Comment Format

Comments are placed at **definitions** (not declarations):

**Functions:**
```cpp
// Purpose: Brief description of what this function does
// Public: How callers should use it, constraints, return semantics
// Internal: Implementation approach, edge cases, performance notes
int mdb_env_open(...) {
```

**Types/Fields/Globals (purpose only):**
```cpp
// Tracks free pages available for reuse in current transaction
MDB_IDL mf_pghead;
```

## File Organization

### Definition Location Rules

| File Type | What Gets Commented |
|-----------|---------------------|
| `.cpp` | Function definitions |
| `.h` | Type definitions, `inline`/`constexpr` functions, global variable definitions |
| `.inc` | Function implementations (included into `mdb_core.cpp`) |

### Module Identification

A "module" is:
- A `.h`/`.cpp` pair with the same base name (e.g., `mdb_env.h` + `mdb_env.cpp`)
- A standalone `.h` file (e.g., `lmdb.h`)
- `.inc` files are documented within their parent module's `.md`

### Source File Types

| Extension | Purpose | Count |
|-----------|---------|-------|
| `.h` | Header files with declarations, type definitions, inline functions | 18 |
| `.cpp` | Implementation files with function definitions | 17 |
| `.inc` | Implementation fragments `#include`d into `mdb_core.cpp` | 4 |
| `.md` | Module documentation files | 19+ |

## Module Reference

### Core Modules

| Module | Files | Purpose |
|--------|-------|---------|
| **lmdb** | `lmdb.h` | Public C API - all external-facing functions and types |
| **mdb_core** | `mdb_core.h/cpp` | Central dispatcher integrating all subsystems |
| **mdb_internal** | `mdb_internal.h/cpp` | Shared internal macros, includes, and platform detection |

### Environment & Transaction

| Module | Files | Purpose |
|--------|-------|---------|
| **mdb_env** | `mdb_env.h/cpp` | Database environment lifecycle and configuration |
| **mdb_txn** | `mdb_txn.h/cpp`, `mdb_txn.inc` | Transaction begin/commit/abort and state management |
| **mdb_meta** | `mdb_meta.h/cpp` | Meta page structure and persistence |

### Data Access

| Module | Files | Purpose |
|--------|-------|---------|
| **mdb_cursor** | `mdb_cursor.h/cpp` | Database iteration and positioned operations |
| **mdb_xcursor** | `mdb_xcursor.h/cpp` | Sorted-duplicate (DUPSORT) cursor handling |
| **mdb_dbi** | `mdb_dbi.h/cpp` | Database handle (index) open/close/drop |

### B-tree & Storage

| Module | Files | Purpose |
|--------|-------|---------|
| **mdb_btree** | `mdb_btree.h/cpp`, `mdb_btree.inc` | B-tree split, merge, rebalance operations |
| **mdb_page** | `mdb_page.h/cpp`, `mdb_page_search.inc` | Page allocation, layout, and search |
| **mdb_node** | `mdb_node.h/cpp`, `mdb_node.inc` | Node manipulation within pages |
| **mdb_freelist** | `mdb_freelist.h/cpp` | Free page tracking and reclamation |

### Platform & Utilities

| Module | Files | Purpose |
|--------|-------|---------|
| **mdb_platform** | `mdb_platform.h/cpp` | OS abstraction (file I/O, memory mapping) |
| **mdb_lock** | `mdb_lock.h/cpp` | Reader lock table and synchronization |
| **mdb_util** | `mdb_util.h/cpp` | Comparison functions, assertions, helpers |
| **mdb_copy** | `mdb_copy.h/cpp` | Database backup/copy with double-buffering |
| **midl** | `midl.h/cpp` | ID list management (from OpenLDAP) |

## Module Dependency Graph

```
                    ┌─────────────┐
                    │   lmdb.h    │  Public API
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  mdb_core   │  Integration layer
                    └──────┬──────┘
           ┌───────────────┼───────────────┐
           │               │               │
    ┌──────▼──────┐ ┌──────▼──────┐ ┌──────▼──────┐
    │   mdb_env   │ │   mdb_txn   │ │  mdb_cursor │
    └──────┬──────┘ └──────┬──────┘ └──────┬──────┘
           │               │               │
           │        ┌──────▼──────┐ ┌──────▼──────┐
           │        │  mdb_meta   │ │ mdb_xcursor │
           │        └─────────────┘ └─────────────┘
           │
    ┌──────▼──────┐
    │  mdb_btree  │ ◄─── mdb_btree.inc
    └──────┬──────┘
           │
    ┌──────┴──────┐
    │             │
┌───▼───┐   ┌─────▼─────┐
│mdb_page│   │ mdb_node  │ ◄─── mdb_node.inc
└───┬───┘   └───────────┘
    │
    └──── mdb_page_search.inc

Foundation Layer:
┌────────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐
│mdb_platform│ │ mdb_lock │ │mdb_freelist│ │  midl  │
└────────────┘ └──────────┘ └──────────┘ └────────┘
        │
 ┌──────▼──────┐
 │mdb_internal │  Shared macros/includes
 └─────────────┘
```

## Key Data Structures

### Primary Types

| Type | Defined In | Description |
|------|------------|-------------|
| `MDB_env` | `mdb_env.h` | Database environment - handles, page size, flags |
| `MDB_txn` | `mdb_txn.h` | Transaction state (read-only or read-write) |
| `MDB_cursor` | `mdb_cursor.h` | Iterator for database traversal |
| `MDB_xcursor` | `mdb_xcursor.h` | Nested cursor for sorted duplicates |
| `MDB_page` | `mdb_page.h` | In-memory page structure |
| `MDB_node` | `mdb_node.h` | B-tree node within a page |
| `MDB_db` | `mdb_meta.h` | Database statistics and root page |
| `MDB_dbx` | `mdb_txn.h` | Auxiliary DB info (name, comparators) |
| `MDB_reader` | `mdb_lock.h` | Reader table entry for MVCC |
| `MDB_txninfo` | `mdb_lock.h` | Shared lock file header |

### Flag Enums (C++ enum classes)

| Enum | Defined In | Description |
|------|------------|-------------|
| `PageFlags` | `mdb_page.h` | P_BRANCH, P_LEAF, P_OVERFLOW, P_META, P_DIRTY |
| `NodeFlags` | `mdb_node.h` | N_BIGDATA, N_SUBDATA, N_DUPDATA |
| `CursorFlags` | `mdb_cursor.h` | C_INITIALIZED, C_EOF, C_SUB, C_DEL |
| `TxnFlags` | `mdb_txn.h` | Transaction state flags |
| `DbStateFlags` | `mdb_txn.h` | Database handle state |

## Navigation Tips for AI Agents

### Finding Definitions

1. **Public API functions**: Declared in `lmdb.h`, implemented in `mdb_core.cpp`
2. **Internal functions**: Usually in the `.cpp` file matching the header
3. **Inline functions**: Defined in `.h` files
4. **Large implementations**: In `.inc` files included by `mdb_core.cpp`

### Understanding a Function

1. Read the module's `.md` file for context
2. Check the function's `// Purpose:` comment at its definition
3. Look at `// Public:` for usage constraints
4. See `// Internal:` for implementation details

### Tracing Data Flow

1. Start at `mdb_core.cpp` for public API entry points
2. Follow calls through `mdb_txn` for transaction context
3. `mdb_cursor` handles most data access operations
4. `mdb_btree`, `mdb_page`, `mdb_node` for storage layer

### Common Patterns

- **Error handling**: Functions return `int` status codes (0 = success)
- **Memory management**: LMDB uses memory-mapped files; minimal malloc
- **Thread safety**: One write transaction at a time; many concurrent readers
- **Copy-on-write**: Pages are never modified in place during transactions

### Key Macros and Helpers

| Macro/Function | Location | Purpose |
|----------------|----------|---------|
| `NODEPTR(mp, i)` | `mdb_node.h` | Get pointer to node i on page mp |
| `NUMKEYS(mp)` | `mdb_page.h` | Get number of keys on page |
| `IS_LEAF(mp)` | `mdb_page.h` | Check if page is a leaf page |
| `IS_BRANCH(mp)` | `mdb_page.h` | Check if page is a branch page |
| `PAGEHDRSZ` | `mdb_page.h` | Page header size |
| `mdb_cassert` | `mdb_util.h` | Cursor-context assertion |
| `mdb_tassert` | `mdb_util.h` | Transaction-context assertion |
| `mdb_eassert` | `mdb_util.h` | Environment-context assertion |

## Include File (.inc) Handling

The `.inc` files contain implementations that are `#include`d into `mdb_core.cpp`:

| `.inc` File | Included From | Documents In |
|-------------|---------------|--------------|
| `mdb_btree.inc` | `mdb_core.cpp:2593` | `mdb_btree.md` |
| `mdb_txn.inc` | `mdb_core.cpp:2818` | `mdb_txn.md` |
| `mdb_page_search.inc` | `mdb_core.cpp:1904` | `mdb_page.md` |
| `mdb_node.inc` | (legacy, see note) | `mdb_node.md` |

**Note**: `mdb_node.inc` contains node operation implementations but is currently not `#include`d. The node functions are implemented directly in `mdb_core.cpp`. The file exists for reference but should be verified before use.

When reading `.inc` files, note they have access to all includes and definitions from `mdb_core.cpp`.

## Documentation Conventions

### What to Document

- **Do document**: Non-obvious behavior, invariants, constraints, edge cases
- **Don't document**: Self-evident code, obvious parameter meanings

### Comment Style

- Use `//` for new structured comments (Purpose/Public/Internal)
- Preserve existing `/** */` Doxygen comments
- Keep comments concise and actionable

### When to Add Comments

Add a `// Purpose:` comment when:
- The function name doesn't fully explain what it does
- There are non-obvious constraints or preconditions
- The implementation has important edge cases

Skip comments when:
- The function is a trivial getter/setter
- The name and signature are self-documenting

## Platform Abstractions

### Platform-Specific Types

| Type | Windows | POSIX | Defined In |
|------|---------|-------|------------|
| `MDB_PID_T` | `int` | `pid_t` | `mdb_internal.h` |
| `MDB_THR_T` | `DWORD` | `pthread_t` | `mdb_internal.h` |
| `MDB_OFF_T` | `int64_t` | `off_t` | `mdb_internal.h` |
| `HANDLE` | native | `int` (fd) | `mdb_platform.h` |
| `mdb_mutex_t` | `HANDLE` | `pthread_mutex_t` | `mdb_lock.h` |

### Build Configuration

| Define | Effect |
|--------|--------|
| `MDB_VL32` | 32-bit with large file support |
| `MDB_USE_SYSV_SEM` | Use System V semaphores |
| `MDB_USE_POSIX_SEM` | Use POSIX semaphores |
| `MDB_FDATASYNC_WORKS` | Trust fdatasync on ext3/4 |

## Quick Reference: Where to Look

| Looking For | Start Here |
|-------------|------------|
| Public API | `lmdb.h`, `lmdb.md` |
| How transactions work | `mdb_txn.md`, `mdb_txn.h` |
| Page structure | `mdb_page.md`, `mdb_page.h` |
| B-tree operations | `mdb_btree.md`, `mdb_btree.inc` |
| Cursor navigation | `mdb_cursor.md`, `mdb_cursor.h` |
| Platform specifics | `mdb_platform.md`, `mdb_platform.h` |
| Lock management | `mdb_lock.md`, `mdb_lock.h` |
| Free page handling | `mdb_freelist.md`, `mdb_freelist.h` |
| Error codes | `lmdb.h` (MDB_* error defines) |
| Debugging macros | `mdb_internal.h` (DPRINTF, DKBUF) |

## Code Architecture Overview

### Transaction Lifecycle

```
mdb_txn_begin() → MDB_txn created
    ├── Read-only: registers in reader table (mdb_lock.h)
    └── Read-write: acquires write lock, copies meta

mdb_txn_commit() → changes persisted
    ├── mdb_freelist_save() - record freed pages
    ├── mdb_page_flush() - write dirty pages
    └── mdb_env_sync() - fsync to disk

mdb_txn_abort() → changes discarded
    └── Free dirty pages, release locks
```

### Cursor Operations

```
mdb_cursor_open() → MDB_cursor created
    │
mdb_cursor_get(MDB_SET/MDB_FIRST/etc)
    ├── mdb_page_search() [mdb_page_search.inc]
    │   └── mdb_node_search() - binary search in page
    └── Position updated in mc_pg[], mc_ki[]

mdb_cursor_put()
    ├── mdb_cursor_touch() - CoW dirty pages
    ├── mdb_node_add() - insert node
    └── mdb_page_split() [mdb_btree.inc] if full
```

### Memory-Mapped I/O

LMDB maps the entire database file into memory:
- `me_map` in `MDB_env` points to the mapped region
- Pages are accessed via pointer arithmetic: `me_map + pgno * me_psize`
- Read-only transactions see consistent snapshots via MVCC
- Write transactions use copy-on-write for modified pages

## Testing and Debugging

### Debug Output

Enable with `MDB_DEBUG` compile flag:
- `DPRINTF((...))` - Debug printf with file/line
- `DKBUF` - Declare key debug buffer
- `DKEY(key)` - Format key for debug output

### Common Issues

| Symptom | Likely Cause | Check |
|---------|--------------|-------|
| `MDB_MAP_FULL` | Database file at mapsize limit | Increase `mdb_env_set_mapsize()` |
| `MDB_TXN_FULL` | Too many dirty pages | Commit more frequently |
| `MDB_READERS_FULL` | Reader table exhausted | Check for leaked read txns |
| `MDB_BAD_TXN` | Using aborted/committed txn | Transaction lifecycle |
| Stale readers | Crashed process left reader slot | Run `mdb_reader_check()` |
