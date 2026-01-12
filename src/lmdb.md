# lmdb

## Purpose

Public API header for the Lightning Memory-Mapped Database (LMDB). Defines the complete interface for creating and managing transactional key-value databases using memory-mapped files. This is the only header that external applications need to include.

## Public

### Core Concepts

LMDB organizes data into **environments** containing multiple **databases**, accessed through **transactions** using **cursors** for navigation. All data access is transactional with full ACID guarantees.

### Handle Types

| Type | Description |
|------|-------------|
| `MDB_env` | Opaque environment handle; one per data directory |
| `MDB_txn` | Opaque transaction handle; read-only or read-write |
| `MDB_dbi` | Database handle (unsigned int); identifies a database within an environment |
| `MDB_cursor` | Opaque cursor handle for iterating through a database |
| `MDB_val` | Key/data container with `mv_size` and `mv_data` fields |

### Environment Operations

```cpp
// Lifecycle
mdb_env_create(&env)          // Allocate environment handle
mdb_env_open(env, path, flags, mode)  // Open the environment
mdb_env_close(env)            // Close and free environment

// Configuration (call before mdb_env_open)
mdb_env_set_mapsize(env, size)     // Set memory map size (also max DB size)
mdb_env_set_maxreaders(env, count) // Set max concurrent readers (default 126)
mdb_env_set_maxdbs(env, count)     // Set max named databases

// Runtime
mdb_env_sync(env, force)      // Flush buffers to disk
mdb_env_copy(env, path)       // Backup environment to path
mdb_env_copy2(env, path, MDB_CP_COMPACT)  // Backup with compaction
mdb_env_stat(env, &stat)      // Get B-tree statistics
mdb_env_info(env, &info)      // Get environment info
```

**Environment Flags** (`mdb_env_open`):
- `MDB_RDONLY` - Read-only mode
- `MDB_NOSUBDIR` - Path is file, not directory
- `MDB_WRITEMAP` - Use writable mmap (faster but less safe)
- `MDB_NOSYNC` - Don't fsync after commit (risk data loss)
- `MDB_NOMETASYNC` - Don't fsync metapage (safer than NOSYNC)
- `MDB_NOTLS` - Allow multiple read transactions per thread
- `MDB_NOLOCK` - Caller manages locking
- `MDB_NORDAHEAD` - Disable OS readahead
- `MDB_NOMEMINIT` - Skip zeroing malloc'd pages
- `MDB_PREVSNAPSHOT` - Open previous snapshot (recovery mode)

### Transaction Operations

```cpp
// Lifecycle
mdb_txn_begin(env, parent, flags, &txn)  // Start transaction
mdb_txn_commit(txn)           // Commit and free transaction
mdb_txn_abort(txn)            // Abort and free transaction

// Read-only transaction reuse
mdb_txn_reset(txn)            // Release read lock, keep handle
mdb_txn_renew(txn)            // Reacquire read lock

// Accessors
mdb_txn_env(txn)              // Get environment handle
mdb_txn_id(txn)               // Get transaction ID (snapshot ID for readers)
```

**Transaction Flags** (`mdb_txn_begin`):
- `MDB_RDONLY` - Read-only transaction
- `MDB_NOSYNC` - Don't sync on commit
- `MDB_NOMETASYNC` - Don't sync metapage on commit

**Constraints**:
- One write transaction at a time per environment (serialized)
- Read transactions see a consistent snapshot
- Nested transactions supported (pass parent to `mdb_txn_begin`)
- Thread owns its transactions (unless `MDB_NOTLS`)

### Database Operations

```cpp
// Open/Close
mdb_dbi_open(txn, name, flags, &dbi)  // Open named database (NULL for default)
mdb_dbi_close(env, dbi)               // Close handle (usually not needed)
fds_table_drop(txn, dbi, del)               // Empty (del=0) or delete (del=1) database

// CRUD
mdb_get(txn, dbi, &key, &data)        // Read value by key
mdb_put(txn, dbi, &key, &data, flags) // Write key-value pair
mdb_del(txn, dbi, &key, &data)        // Delete key (or key+data if DUPSORT)

// Metadata
fds_table_stat(txn, dbi, &stat)             // Get database statistics
mdb_dbi_flags(txn, dbi, &flags)       // Get database flags

// Custom comparators
mdb_set_compare(txn, dbi, cmp)        // Set key comparison function
mdb_set_dupsort(txn, dbi, cmp)        // Set data comparison function (DUPSORT only)
```

**Database Flags** (`mdb_dbi_open`):
- `MDB_CREATE` - Create if not exists
- `MDB_DUPSORT` - Allow duplicate keys (sorted data values)
- `MDB_DUPFIXED` - Fixed-size duplicate data items (with DUPSORT)
- `MDB_INTEGERKEY` - Keys are native integers
- `MDB_INTEGERDUP` - Duplicate data are native integers
- `MDB_REVERSEKEY` - Compare keys in reverse order
- `MDB_REVERSEDUP` - Compare data in reverse order

**Write Flags** (`mdb_put`):
- `MDB_NOOVERWRITE` - Don't replace existing key
- `MDB_NODUPDATA` - Don't add duplicate key+data (DUPSORT only)
- `MDB_RESERVE` - Reserve space, return pointer (caller fills in data)
- `MDB_APPEND` - Append mode (keys must be in order)
- `MDB_APPENDDUP` - Append duplicate data (must be in order)

### Cursor Operations

```cpp
// Lifecycle
mdb_cursor_open(txn, dbi, &cursor)    // Create cursor
mdb_cursor_close(cursor)               // Free cursor
mdb_cursor_renew(txn, cursor)          // Reuse cursor in new read-only txn

// Navigation and data access
mdb_cursor_get(cursor, &key, &data, op)    // Position and retrieve
mdb_cursor_put(cursor, &key, &data, flags) // Store at cursor position
mdb_cursor_del(cursor, flags)              // Delete at cursor position
mdb_cursor_count(cursor, &count)           // Count duplicates (DUPSORT)

// Accessors
mdb_cursor_txn(cursor)                     // Get transaction handle
mdb_cursor_dbi(cursor)                     // Get database handle
```

**Cursor Operations** (`MDB_cursor_op` for `mdb_cursor_get`):
- `MDB_FIRST`, `MDB_LAST` - Move to first/last entry
- `MDB_NEXT`, `MDB_PREV` - Move to next/previous entry
- `MDB_SET`, `MDB_SET_KEY`, `MDB_SET_RANGE` - Position at/near key
- `MDB_GET_CURRENT` - Get current position
- `MDB_GET_BOTH`, `MDB_GET_BOTH_RANGE` - Position at key+data (DUPSORT)
- `MDB_FIRST_DUP`, `MDB_LAST_DUP`, `MDB_NEXT_DUP`, `MDB_PREV_DUP` - Navigate duplicates
- `MDB_NEXT_NODUP`, `MDB_PREV_NODUP` - Skip to next/prev unique key
- `MDB_GET_MULTIPLE`, `MDB_NEXT_MULTIPLE`, `MDB_PREV_MULTIPLE` - Bulk retrieve (DUPFIXED)

### Comparison Functions

```cpp
mdb_cmp(txn, dbi, &a, &b)     // Compare keys using database's comparator
fds_dcmp(txn, dbi, &a, &b)    // Compare data using database's comparator (DUPSORT)
```

### Utility Functions

```cpp
mdb_version(&major, &minor, &patch)  // Get library version
mdb_strerror(err)                     // Error code to string
mdb_env_get_maxkeysize(env)           // Max key size (default 511)
mdb_reader_list(env, func, ctx)       // Dump reader lock table
mdb_reader_check(env, &dead)          // Clear stale reader locks
```

### Error Codes

| Code | Meaning |
|------|---------|
| `MDB_SUCCESS` (0) | Operation succeeded |
| `MDB_KEYEXIST` | Key already exists (NOOVERWRITE) |
| `MDB_NOTFOUND` | Key not found |
| `MDB_PAGE_NOTFOUND` | Database corruption |
| `MDB_CORRUPTED` | Page type mismatch (corruption) |
| `MDB_PANIC` | Fatal error, environment unusable |
| `MDB_VERSION_MISMATCH` | Database version incompatible |
| `MDB_INVALID` | File is not an LMDB database |
| `MDB_MAP_FULL` | Environment mapsize limit reached |
| `MDB_DBS_FULL` | Max databases limit reached |
| `MDB_READERS_FULL` | Max readers limit reached |
| `MDB_TXN_FULL` | Transaction has too many dirty pages |
| `MDB_MAP_RESIZED` | Another process grew the database |
| `MDB_INCOMPATIBLE` | Operation incompatible with database flags |
| `MDB_BAD_TXN` | Transaction cannot be used |
| `MDB_BAD_VALSIZE` | Key or data size invalid |
| `MDB_BAD_DBI` | Database handle invalid |

### C++ Enhancements

When compiled as C++, additional type-safe constructs are available:

- `MdbError` enum class - Strongly typed error codes
- `MdbEnvFlags` enum class - Type-safe environment flags with bitwise operators
- `MdbDbFlags` enum class - Type-safe database flags
- `MdbWriteFlags` enum class - Type-safe write flags
- `constexpr` version constants

### Usage Pattern

```cpp
MDB_env *env;
MDB_txn *txn;
MDB_dbi dbi;
MDB_val key, data;

// Setup
mdb_env_create(&env);
mdb_env_set_mapsize(env, 10ULL * 1024 * 1024 * 1024);  // 10GB
mdb_env_open(env, "/path/to/db", 0, 0664);

// Write
mdb_txn_begin(env, NULL, 0, &txn);
mdb_dbi_open(txn, NULL, 0, &dbi);
key.mv_data = "hello"; key.mv_size = 5;
data.mv_data = "world"; data.mv_size = 5;
mdb_put(txn, dbi, &key, &data, 0);
mdb_txn_commit(txn);

// Read
mdb_txn_begin(env, NULL, MDB_RDONLY, &txn);
mdb_get(txn, dbi, &key, &data);  // data.mv_data points into mmap
mdb_txn_abort(txn);

// Cleanup
mdb_env_close(env);
```

### Critical Constraints

1. **Memory ownership**: Values returned by `mdb_get` and `mdb_cursor_get` point directly into the memory map. Do not modify or free them. They are valid only until the transaction ends or the next write operation.

2. **Thread safety**: One thread per transaction. Use `MDB_NOTLS` to allow multiple read transactions per thread.

3. **Long-lived transactions**: Avoid keeping read transactions open; they prevent page reclamation and cause database growth.

4. **Single writer**: Only one write transaction at a time. Writers are serialized.

5. **Process isolation**: Do not open the same environment twice in one process. Do not use after `fork()` without `exec()`.

6. **No remote filesystems**: LMDB requires local filesystem semantics for locking and mmap.

## Internal

### Header Organization

The header is organized into sections using Doxygen groups:
- Version macros and functions
- Opaque handle type declarations
- Flag definitions (environment, database, write, copy)
- `MDB_cursor_op` enumeration
- Error codes
- Statistics structures (`MDB_stat`, `MDB_envinfo`)
- Function declarations by category
- C++ type-safe enum classes (conditional on `__cplusplus`)

### Platform Abstraction

- `mdb_mode_t`: Unix permissions type (`mode_t` on POSIX, `int` on Windows)
- `mdb_filehandle_t`: File handle type (`int` on POSIX, `void*` on Windows)
- `mdb_size_t`: Size type (normally `size_t`, `uint64_t` with `MDB_VL32`)

### Callback Types

- `MDB_cmp_func`: Key/data comparison callback `int(const MDB_val*, const MDB_val*)`
- `MDB_rel_func`: Relocation callback (unimplemented)
- `MDB_msg_func`: Message printing callback for `mdb_reader_list`
- `MDB_assert_func`: Custom assert handler

### Error Code Range

LMDB error codes use the range -30799 to -30779 (below BerkeleyDB's -30800 to -30999 range).

### Compatibility Macros

- `mdb_open` / `mdb_close`: Aliases for `mdb_dbi_open` / `mdb_dbi_close` (pre-0.9.4 compatibility)
- `MDB_VL32`: Compile-time option for 32-bit systems with large databases (changes `mdb_size_t` to `uint64_t`)

### Implementation Notes

All functions in this header are declarations only. Implementations reside in:
- `mdb_env.cpp` - Environment operations
- `mdb_txn.cpp` - Transaction operations
- `mdb_cursor.cpp` - Cursor operations
- `mdb_core.cpp` - Core database operations, comparison functions
- `mdb_copy.cpp` - Environment copy operations
- `mdb_util.cpp` - Utility functions (mdb_strerror, mdb_version)

The opaque types (`MDB_env`, `MDB_txn`, `MDB_cursor`) are defined in `mdb_internal.h` with their full structure layouts.
