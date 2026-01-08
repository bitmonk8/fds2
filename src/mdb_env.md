# mdb_env

## Purpose

Defines the `MDB_env` structure representing an LMDB database environment—the central coordinator for memory mapping, file handles, transaction management, reader tables, and database handles. This module also provides environment lifecycle operations (open, map, sync, close), lock setup, meta page writing, and cross-platform file operations. All database operations ultimately reference the environment for configuration (page size, node limits, flags) and shared state.

## Public

### Key Types

- **`MDB_env`** - Central environment structure containing:
  - File handles (`me_fd`, `me_lfd`, `me_mfd`) for data, lock, and meta files
  - Memory map (`me_map`) and size configuration (`me_mapsize`, `me_psize`)
  - Transaction pointers (`me_txn` for active write, `me_txn0` for preallocated)
  - Database arrays (`me_dbxs`, `me_dbflags`, `me_dbiseqs`)
  - Reader table (`me_txns`) for MVCC coordination
  - Meta page pointers and free page state

- **`MDB_metabuf`** - Stack-allocated buffer for meta page I/O, ensuring proper alignment and size for safe page operations

- **`MDB_name`** - Filename wrapper for cross-platform path handling (UTF-8 on Unix, UTF-16 on Windows)

- **`enum Pidlock_op`** - Reader process ID lock operations: `Pidset` to acquire, `Pidcheck` to verify liveness

- **`enum mdb_fopen_type`** - File open mode flags for different LMDB files (data, meta, lock, copy)

### Key Functions

| Function | Purpose |
|----------|---------|
| `mdb_env_create()` | Allocate a new environment handle |
| `mdb_env_open()` | Open/create database files and initialize environment |
| `mdb_env_close()` | Close environment and release all resources |
| `mdb_env_sync()` | Flush data buffers to disk |
| `mdb_env_set_mapsize()` | Configure memory map size before opening |
| `mdb_env_set_maxdbs()` | Configure maximum named databases |
| `mdb_env_set_maxreaders()` | Configure reader table size |
| `mdb_env_get_flags()` | Query environment flags |
| `mdb_env_stat()` | Get database statistics |
| `mdb_env_info()` | Get environment information |
| `mdb_env_copy()` | Create a backup copy of the database |
| `mdb_reader_list()` | List active readers |
| `mdb_reader_check()` | Clear stale reader slots |

### Usage Patterns

```cpp
// Basic environment setup
MDB_env *env;
mdb_env_create(&env);
mdb_env_set_mapsize(env, 10485760);  // 10MB
mdb_env_set_maxdbs(env, 4);
mdb_env_open(env, "/path/to/db", 0, 0664);
// ... use environment for transactions ...
mdb_env_close(env);

// Read-only environment
MDB_env *env;
mdb_env_create(&env);
mdb_env_open(env, "/path/to/db", MDB_RDONLY, 0);
// ... read operations only ...
mdb_env_close(env);

// Environment with write-map (faster, riskier)
MDB_env *env;
mdb_env_create(&env);
mdb_env_open(env, "/path/to/db", MDB_WRITEMAP, 0664);
// ... direct page writes without copy-on-write ...
mdb_env_close(env);
```

### Constraints

- **Single environment per directory**: Only one MDB_env may have a database directory open at a time (within a process)
- **Map size limits**: Must be set before `mdb_env_open()`; cannot easily resize after opening
- **Reader table fixed**: `me_maxreaders` set at open time, cannot grow
- **Thread safety**: Environment can be shared across threads; transactions cannot
- **Flags immutable**: Most flags (`CHANGELESS`) cannot be altered after open

## Internal

### Environment Initialization Flow

**mdb_env_create()**:
1. Allocate zeroed MDB_env
2. Initialize sizes to defaults (1MB mapsize, 126 maxreaders)
3. Set `me_maxdbs=2` (MAIN_DBI + FREE_DBI minimum)
4. Initialize mutexes if not using POSIX_MUTEX
5. Platform-specific setup (Windows security descriptors)

**mdb_env_open()**:
1. Validate flags, convert path to native format (`mdb_fname_init`)
2. Open data file (`mdb_fopen` with appropriate mode)
3. Setup lock file and reader table (`mdb_env_setup_locks`)
4. Memory-map the database (`mdb_env_map`)
5. Read and validate meta pages (`mdb_env_open2`)
6. Allocate per-DB arrays (`me_dbxs`, `me_dbflags`, etc.)
7. Preallocate write transaction (`me_txn0`)

**mdb_env_open2()** - Post-file-open setup:
1. Calculate page size from meta or OS default
2. Compute derived values (`me_nodemax`, `me_maxfree_1pg`)
3. Validate meta page magic/version
4. Initialize meta page pointers

### Memory Mapping

The database uses two memory maps:
1. **Data map** (`me_map`): Main database pages at `me_mapsize` bytes
2. **Lock map** (`me_txns`): Reader table in lock file (separate mmap)

**Map lifecycle**:
- Created in `mdb_env_map()` after file sizing
- On Windows with `MDB_VL32`: uses file mapping handle (`me_fmh`)
- Can be resized only by closing and reopening environment
- WRITEMAP mode allows direct writes; otherwise pages are COW'd

### Meta Page Management

Two meta pages at fixed positions (pages 0 and 1) provide crash recovery:
- Only one is "active" at any time (highest valid txnid)
- Commits alternate between them (`mdb_env_write_meta`)
- `MDB_PREVSNAPSHOT` flag allows using older meta for recovery

**mdb_env_write_meta()** flow:
1. Build new meta with updated txnid, root pointers, last pgno
2. Calculate checksum (if enabled via mm_flags)
3. Write to inactive meta slot
4. Sync (fdatasync/FlushFileBuffers) unless NOSYNC
5. New meta becomes active on successful sync

### Lock File Structure

Lock file (`-lock` suffix) contains:
- `MDB_txninfo` header with format version, mutexes
- Reader table array (`mti_readers[]`)
- PID locks for stale reader detection

**Lock setup** (`mdb_env_setup_locks`):
1. Open or create lock file
2. Try exclusive lock (new DB) or shared (existing)
3. Initialize or validate lock format
4. Memory-map lock region
5. Set up reader/writer mutexes (platform-specific)

### File Handle Purposes

| Handle | Purpose | Open Mode |
|--------|---------|-----------|
| `me_fd` | Main data file, memory-mapped | `MDB_O_RDWR` or `MDB_O_RDONLY` |
| `me_mfd` | Meta page writes with sync | `MDB_O_META` (O_WRONLY\|O_DSYNC) |
| `me_lfd` | Lock file for reader coordination | `MDB_O_LOCKS` |
| `me_ovfd` | Windows overlapped I/O (optional) | `MDB_O_OVERLAPPED` |

### Platform Abstractions

**File operations**:
- `mdb_fname_init`: Convert path, handle UTF-8→UTF-16 on Windows
- `mdb_fopen`: Platform abstraction for open() with appropriate flags
- `mdb_fsize`: Get file size portably

**Mutexes**:
- POSIX: pthread_mutex in shared memory
- Windows: Named mutex with hash-based name
- SysV: Semaphore (legacy)

### Files

| File | Contents |
|------|----------|
| `mdb_env.h` | `MDB_env` struct, `MDB_metabuf`, enums, function declarations |
| `mdb_env.cpp` | All environment function implementations |

### Critical Invariants

- `me_flags & MDB_ENV_ACTIVE` indicates environment is initialized
- `me_txn` is non-NULL only when a write transaction is active
- `me_txn0` is preallocated at open time, reused for top-level write txns
- `me_metas[]` always points to the two meta pages in the map
- `me_close_readers` tracks max reader index seen, for cleanup
- `MDB_FATAL_ERROR` flag prevents all operations after I/O failure
- Meta page writes must complete atomically (single page, synced)
- Lock file format must match between all processes sharing the environment
