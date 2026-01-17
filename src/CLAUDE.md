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
int fds_db_open(...) {
```

**Types/Fields/Globals (purpose only):**
```cpp
// Tracks free pages available for reuse in current transaction
FDS_IDL mf_pghead;
```

## File Organization

### Definition Location Rules

| File Type | What Gets Commented |
|-----------|---------------------|
| `.cpp` | Function definitions |
| `.h` | Type definitions, `inline`/`constexpr` functions, global variable definitions |

### Module Identification

A "module" is:
- A `.h`/`.cpp` pair with the same base name (e.g., `mdb_env.h` + `mdb_env.cpp`)
- A standalone `.h` file (e.g., `fds.h`)

### Source File Types

| Extension | Purpose | Count |
|-----------|---------|-------|
| `.h` | Header files with declarations, type definitions, inline functions | 18 |
| `.cpp` | Implementation files with function definitions | 17 |
| `.md` | Module documentation files | 19+ |

## Module Reference

### Core Modules

| Module | Files | Purpose |
|--------|-------|---------|
| **fds** | `fds.h` | Public C API - all external-facing functions and types |
| **mdb_core** | `mdb_core.h/cpp` | Central dispatcher integrating all subsystems |
| **mdb_internal** | `mdb_internal.h/cpp` | Shared internal macros, includes, and platform detection |

### Environment & Transaction

| Module | Files | Purpose |
|--------|-------|---------|
| **mdb_env** | `mdb_env.h/cpp` | Database environment lifecycle and configuration |
| **mdb_txn** | `mdb_txn.h/cpp` | Transaction begin/commit/abort and state management |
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
| **mdb_btree** | `mdb_btree.h/cpp` | B-tree split, merge, rebalance operations |
| **mdb_page** | `mdb_page.h/cpp` | Page allocation, layout, and search |
| **mdb_node** | `mdb_node.h/cpp` | Node manipulation within pages |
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
                    │   fds.h     │  Public API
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
    │  mdb_btree  │
    └──────┬──────┘
           │
    ┌──────┴──────┐
    │             │
┌───▼───┐   ┌─────▼─────┐
│mdb_page│   │ mdb_node  │
└───────┘   └───────────┘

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
| `FDS_db` | `mdb_env.h` | Database environment - handles, page size, flags |
| `FDS_txn` | `mdb_txn.h` | Transaction state (read-only or read-write) |
| `FDS_cursor` | `mdb_cursor.h` | Iterator for database traversal |
| `FDS_xcursor` | `mdb_xcursor.h` | Nested cursor for sorted duplicates |
| `FDS_page` | `mdb_page.h` | In-memory page structure |
| `FDS_node` | `mdb_node.h` | B-tree node within a page |
| `FDS_dbi` | `mdb_meta.h` | Database statistics and root page |
| `FDS_dbx` | `mdb_txn.h` | Auxiliary DB info (name, comparators) |
| `FDS_reader` | `mdb_lock.h` | Reader table entry for MVCC |
| `FDS_txninfo` | `mdb_lock.h` | Shared lock file header |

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

1. **Public API functions**: Declared in `fds.h`, implemented in `mdb_core.cpp`
2. **Internal functions**: Usually in the `.cpp` file matching the header
3. **Inline functions**: Defined in `.h` files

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
| `fds_cassert` | `mdb_util.h` | Cursor-context assertion |
| `fds_tassert` | `mdb_util.h` | Transaction-context assertion |
| `fds_eassert` | `mdb_util.h` | Environment-context assertion |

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
| `FDS_PID_T` | `int` | `pid_t` | `mdb_internal.h` |
| `FDS_THR_T` | `DWORD` | `pthread_t` | `mdb_internal.h` |
| `FDS_OFF_T` | `int64_t` | `off_t` | `mdb_internal.h` |
| `HANDLE` | native | `int` (fd) | `mdb_platform.h` |
| `fds_mutex_t` | `HANDLE` | `pthread_mutex_t` | `mdb_lock.h` |

### Build Configuration

| Define | Effect |
|--------|--------|
| `FDS_VL32` | 32-bit with large file support |
| `FDS_USE_SYSV_SEM` | Use System V semaphores |
| `FDS_USE_POSIX_SEM` | Use POSIX semaphores |
| `FDS_FDATASYNC_WORKS` | Trust fdatasync on ext3/4 |

## Quick Reference: Where to Look

| Looking For | Start Here |
|-------------|------------|
| Public API | `fds.h`, `fds.md` |
| How transactions work | `mdb_txn.md`, `mdb_txn.h` |
| Page structure | `mdb_page.md`, `mdb_page.h` |
| B-tree operations | `mdb_btree.md`, `mdb_btree.cpp` |
| Cursor navigation | `mdb_cursor.md`, `mdb_cursor.h` |
| Platform specifics | `mdb_platform.md`, `mdb_platform.h` |
| Lock management | `mdb_lock.md`, `mdb_lock.h` |
| Free page handling | `mdb_freelist.md`, `mdb_freelist.h` |
| Error codes | `fds.h` (FDS_* error defines) |
| Debugging macros | `mdb_internal.h` (DPRINTF, DKBUF) |

## Code Architecture Overview

### Transaction Lifecycle

```
fds_txn_begin() → FDS_txn created
    ├── Read-only: registers in reader table (mdb_lock.h)
    └── Read-write: acquires write lock, copies meta

fds_txn_commit() → changes persisted
    ├── mdb_freelist_save() - record freed pages
    ├── mdb_page_flush() - write dirty pages
    └── fds_db_sync() - fsync to disk

fds_txn_abort() → changes discarded
    └── Free dirty pages, release locks
```

### Cursor Operations

```
fds_cursor_open() → FDS_cursor created
    │
fds_cursor_get(CursorOp::Set/CursorOp::First/etc)
    ├── mdb_page_search() [mdb_page.cpp]
    │   └── mdb_node_search() - binary search in page
    └── Position updated in mc_pg[], mc_ki[]

fds_cursor_put()
    ├── cursor_touch() - CoW dirty pages
    ├── mdb_node_add() - insert node
    └── mdb_page_split() [mdb_btree.cpp] if full
```

### Memory-Mapped I/O

LMDB maps the entire database file into memory:
- `me_map` in `FDS_db` points to the mapped region
- Pages are accessed via pointer arithmetic: `me_map + pgno * me_psize`
- Read-only transactions see consistent snapshots via MVCC
- Write transactions use copy-on-write for modified pages

## Testing and Debugging

### Debug Output

Enable with `FDS_DEBUG` compile flag:
- `DPRINTF((...))` - Debug printf with file/line
- `DKBUF` - Declare key debug buffer
- `DKEY(key)` - Format key for debug output

### Common Issues

| Symptom | Likely Cause | Check |
|---------|--------------|-------|
| `fds::Error::MapFull` | Database file at mapsize limit | Increase `fds_db_set_mapsize()` |
| `fds::Error::TxnFull` | Too many dirty pages | Commit more frequently |
| `fds::Error::ReadersFull` | Reader table exhausted | Check for leaked read txns |
| `fds::Error::BadTxn` | Using aborted/committed txn | Transaction lifecycle |
| Stale readers | Crashed process left reader slot | Run `fds_reader_check()` |
