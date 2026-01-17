# CLAUDE.md - AI Agent Guide for FDS Codebase

This document helps AI agents (and developers) navigate and understand the FDS codebase documentation system.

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
- A `.h`/`.cpp` pair with the same base name (e.g., `env.h` + `env.cpp`)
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
| **core** | `core.h/cpp` | Central dispatcher integrating all subsystems |
| **internal** | `internal.h/cpp` | Shared internal macros, includes, and platform detection |

### Environment & Transaction

| Module | Files | Purpose |
|--------|-------|---------|
| **env** | `env.h/cpp` | Database environment lifecycle and configuration |
| **txn** | `txn.h/cpp` | Transaction begin/commit/abort and state management |
| **meta** | `meta.h/cpp` | Meta page structure and persistence |

### Data Access

| Module | Files | Purpose |
|--------|-------|---------|
| **cursor** | `cursor.h/cpp` | Database iteration and positioned operations |
| **xcursor** | `xcursor.h/cpp` | Sorted-duplicate (DUPSORT) cursor handling |
| **dbi** | `dbi.h/cpp` | Database handle (index) open/close/drop |

### B-tree & Storage

| Module | Files | Purpose |
|--------|-------|---------|
| **btree** | `btree.h/cpp` | B-tree split, merge, rebalance operations |
| **page** | `page.h/cpp` | Page allocation, layout, and search |
| **node** | `node.h/cpp` | Node manipulation within pages |
| **freelist** | `freelist.h/cpp` | Free page tracking and reclamation |

### Platform & Utilities

| Module | Files | Purpose |
|--------|-------|---------|
| **platform** | `platform.h/cpp` | OS abstraction (file I/O, memory mapping) |
| **lock** | `lock.h/cpp` | Reader lock table and synchronization |
| **util** | `util.h/cpp` | Comparison functions, assertions, helpers |
| **copy** | `copy.h/cpp` | Database backup/copy with double-buffering |
| **midl** | `midl.h/cpp` | ID list management (from OpenLDAP) |

## Module Dependency Graph

```
                    ┌─────────────┐
                    │   fds.h     │  Public API
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │    core     │  Integration layer
                    └──────┬──────┘
           ┌───────────────┼───────────────┐
           │               │               │
    ┌──────▼──────┐ ┌──────▼──────┐ ┌──────▼──────┐
    │     env     │ │     txn     │ │   cursor    │
    └──────┬──────┘ └──────┬──────┘ └──────┬──────┘
           │               │               │
           │        ┌──────▼──────┐ ┌──────▼──────┐
           │        │    meta     │ │   xcursor   │
           │        └─────────────┘ └─────────────┘
           │
    ┌──────▼──────┐
    │    btree    │
    └──────┬──────┘
           │
    ┌──────┴──────┐
    │             │
┌───▼───┐   ┌─────▼─────┐
│ page  │   │   node    │
└───────┘   └───────────┘

Foundation Layer:
┌────────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐
│  platform  │ │   lock   │ │ freelist │ │  midl  │
└────────────┘ └──────────┘ └──────────┘ └────────┘
        │
 ┌──────▼──────┐
 │  internal   │  Shared macros/includes
 └─────────────┘
```

## Key Data Structures

### Primary Types

| Type | Defined In | Description |
|------|------------|-------------|
| `FDS_db` | `env.h` | Database environment - handles, page size, flags |
| `FDS_txn` | `txn.h` | Transaction state (read-only or read-write) |
| `FDS_cursor` | `cursor.h` | Iterator for database traversal |
| `FDS_xcursor` | `xcursor.h` | Nested cursor for sorted duplicates |
| `FDS_page` | `page.h` | In-memory page structure |
| `FDS_node` | `node.h` | B-tree node within a page |
| `FDS_dbi` | `meta.h` | Database statistics and root page |
| `FDS_dbx` | `txn.h` | Auxiliary DB info (name, comparators) |
| `FDS_reader` | `lock.h` | Reader table entry for MVCC |
| `FDS_txninfo` | `lock.h` | Shared lock file header |

### Flag Enums (C++ enum classes)

| Enum | Defined In | Description |
|------|------------|-------------|
| `PageFlags` | `page.h` | P_BRANCH, P_LEAF, P_OVERFLOW, P_META, P_DIRTY |
| `NodeFlags` | `node.h` | N_BIGDATA, N_SUBDATA, N_DUPDATA |
| `CursorFlags` | `cursor.h` | C_INITIALIZED, C_EOF, C_SUB, C_DEL |
| `TxnFlags` | `txn.h` | Transaction state flags |
| `DbStateFlags` | `txn.h` | Database handle state |

## Navigation Tips for AI Agents

### Finding Definitions

1. **Public API functions**: Declared in `fds.h`, implemented in `core.cpp`
2. **Internal functions**: Usually in the `.cpp` file matching the header
3. **Inline functions**: Defined in `.h` files

### Understanding a Function

1. Read the module's `.md` file for context
2. Check the function's `// Purpose:` comment at its definition
3. Look at `// Public:` for usage constraints
4. See `// Internal:` for implementation details

### Tracing Data Flow

1. Start at `core.cpp` for public API entry points
2. Follow calls through `txn` module for transaction context
3. `cursor` module handles most data access operations
4. `btree`, `page`, `node` modules for storage layer

### Common Patterns

- **Error handling**: Functions return `int` status codes (0 = success)
- **Memory management**: FDS uses memory-mapped files; minimal malloc
- **Thread safety**: One write transaction at a time; many concurrent readers
- **Copy-on-write**: Pages are never modified in place during transactions

### Key Macros and Helpers

| Macro/Function | Location | Purpose |
|----------------|----------|---------|
| `NODEPTR(mp, i)` | `node.h` | Get pointer to node i on page mp |
| `NUMKEYS(mp)` | `page.h` | Get number of keys on page |
| `IS_LEAF(mp)` | `page.h` | Check if page is a leaf page |
| `IS_BRANCH(mp)` | `page.h` | Check if page is a branch page |
| `PAGEHDRSZ` | `page.h` | Page header size |
| `fds_cassert` | `util.h` | Cursor-context assertion |
| `fds_tassert` | `util.h` | Transaction-context assertion |
| `fds_eassert` | `util.h` | Environment-context assertion |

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
| `FDS_PID_T` | `int` | `pid_t` | `internal.h` |
| `FDS_THR_T` | `DWORD` | `pthread_t` | `internal.h` |
| `FDS_OFF_T` | `int64_t` | `off_t` | `internal.h` |
| `HANDLE` | native | `int` (fd) | `platform.h` |
| `fds_mutex_t` | `HANDLE` | `pthread_mutex_t` | `lock.h` |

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
| How transactions work | `txn.md`, `txn.h` |
| Page structure | `page.md`, `page.h` |
| B-tree operations | `btree.md`, `btree.cpp` |
| Cursor navigation | `cursor.md`, `cursor.h` |
| Platform specifics | `platform.md`, `platform.h` |
| Lock management | `lock.md`, `lock.h` |
| Free page handling | `freelist.md`, `freelist.h` |
| Error codes | `fds.h` (FDS_* error defines) |
| Debugging macros | `internal.h` (DPRINTF, DKBUF) |

## Code Architecture Overview

### Transaction Lifecycle

```
fds_txn_begin() → FDS_txn created
    ├── Read-only: registers in reader table (lock.h)
    └── Read-write: acquires write lock, copies meta

fds_txn_commit() → changes persisted
    ├── freelist_save() - record freed pages
    ├── page_flush() - write dirty pages
    └── fds_db_sync() - fsync to disk

fds_txn_abort() → changes discarded
    └── Free dirty pages, release locks
```

### Cursor Operations

```
fds_cursor_open() → FDS_cursor created
    │
fds_cursor_get(CursorOp::Set/CursorOp::First/etc)
    ├── page_search() [page.cpp]
    │   └── node_search() - binary search in page
    └── Position updated in mc_pg[], mc_ki[]

fds_cursor_put()
    ├── cursor_touch() - CoW dirty pages
    ├── node_add() - insert node
    └── page_split() [btree.cpp] if full
```

### Memory-Mapped I/O

FDS maps the entire database file into memory:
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
