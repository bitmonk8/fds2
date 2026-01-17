# lmdb

## Purpose

Public API header for the Lightning Memory-Mapped Database (LMDB). Defines the complete interface for creating and managing transactional key-value databases using memory-mapped files. This is the only header that external applications need to include.

## Public

### Core Concepts

LMDB organizes data into **environments** containing multiple **databases**, accessed through **transactions** using **cursors** for navigation. All data access is transactional with full ACID guarantees.

### Handle Types

| Type | Description |
|------|-------------|
| `FDS_db` | Opaque environment handle; one per data directory |
| `FDS_txn` | Opaque transaction handle; read-only or read-write |
| `FDS_tid` | Database handle (unsigned int); identifies a database within an environment |
| `FDS_cursor` | Opaque cursor handle for iterating through a database |
| `FDS_val` | Key/data container with `mv_size` and `mv_data` fields |

### Environment Operations

```cpp
// Lifecycle
fds_db_create(&env)          // Allocate environment handle
fds_db_open(env, path, flags, mode)  // Open the environment
fds_db_close(env)            // Close and free environment

// Configuration (call before fds_db_open)
fds_db_set_mapsize(env, size)     // Set memory map size (also max DB size)
fds_db_set_max_readers(env, count) // Set max concurrent readers (default 126)
fds_db_set_max_tables(env, count)     // Set max named databases

// Runtime
fds_db_sync(env, force)      // Flush buffers to disk
fds_db_copy(env, path)       // Backup environment to path
fds_db_copy2(env, path, FDS_CP_COMPACT)  // Backup with compaction
fds_db_stat(env, &stat)      // Get B-tree statistics
fds_db_info(env, &info)      // Get environment info
```

**Environment Flags** (`fds_db_open`):
- `FDS_RDONLY` - Read-only mode
- `FDS_NOSUBDIR` - Path is file, not directory
- `FDS_WRITEMAP` - Use writable mmap (faster but less safe)
- `FDS_NOSYNC` - Don't fsync after commit (risk data loss)
- `FDS_NOMETASYNC` - Don't fsync metapage (safer than NOSYNC)
- `FDS_NOTLS` - Allow multiple read transactions per thread
- `FDS_NOLOCK` - Caller manages locking
- `FDS_NORDAHEAD` - Disable OS readahead
- `FDS_NOMEMINIT` - Skip zeroing malloc'd pages
- `FDS_PREVSNAPSHOT` - Open previous snapshot (recovery mode)

### Transaction Operations

```cpp
// Lifecycle
fds_txn_begin(env, parent, flags, &txn)  // Start transaction
fds_txn_commit(txn)           // Commit and free transaction
fds_txn_abort(txn)            // Abort and free transaction

// Read-only transaction reuse
fds_txn_reset(txn)            // Release read lock, keep handle
fds_txn_renew(txn)            // Reacquire read lock

// Accessors
fds_txn_db(txn)              // Get environment handle
fds_txn_id(txn)               // Get transaction ID (snapshot ID for readers)
```

**Transaction Flags** (`fds_txn_begin`):
- `FDS_RDONLY` - Read-only transaction
- `FDS_NOSYNC` - Don't sync on commit
- `FDS_NOMETASYNC` - Don't sync metapage on commit

**Constraints**:
- One write transaction at a time per environment (serialized)
- Read transactions see a consistent snapshot
- Nested transactions supported (pass parent to `fds_txn_begin`)
- Thread owns its transactions (unless `FDS_NOTLS`)

### Database Operations

```cpp
// Open/Close
fds_table_open(txn, name, flags, &dbi)  // Open named database (NULL for default)
fds_table_close(env, dbi)               // Close handle (usually not needed)
fds_table_drop(txn, dbi, del)               // Empty (del=0) or delete (del=1) database

// CRUD
fds_get(txn, dbi, &key, &data)        // Read value by key
fds_put(txn, dbi, &key, &data, flags) // Write key-value pair
fds_del(txn, dbi, &key, &data)        // Delete key (or key+data if DUPSORT)

// Metadata
fds_table_stat(txn, dbi, &stat)             // Get database statistics
fds_table_flags(txn, dbi, &flags)       // Get database flags

// Custom comparators
fds_set_compare(txn, dbi, cmp)        // Set key comparison function
fds_set_dupsort(txn, dbi, cmp)        // Set data comparison function (DUPSORT only)
```

**Database Flags** (`fds_table_open`):
- `FDS_CREATE` - Create if not exists
- `FDS_DUPSORT` - Allow duplicate keys (sorted data values)
- `FDS_DUPFIXED` - Fixed-size duplicate data items (with DUPSORT)
- `FDS_INTEGERKEY` - Keys are native integers
- `FDS_INTEGERDUP` - Duplicate data are native integers
- `FDS_REVERSEKEY` - Compare keys in reverse order
- `FDS_REVERSEDUP` - Compare data in reverse order

**Write Flags** (`fds_put`):
- `FDS_NOOVERWRITE` - Don't replace existing key
- `FDS_NODUPDATA` - Don't add duplicate key+data (DUPSORT only)
- `FDS_RESERVE` - Reserve space, return pointer (caller fills in data)
- `FDS_APPEND` - Append mode (keys must be in order)
- `FDS_APPENDDUP` - Append duplicate data (must be in order)

### Cursor Operations

```cpp
// Lifecycle
fds_cursor_open(txn, dbi, &cursor)    // Create cursor
fds_cursor_close(cursor)               // Free cursor
fds_cursor_renew(txn, cursor)          // Reuse cursor in new read-only txn

// Navigation and data access
fds_cursor_get(cursor, &key, &data, op)    // Position and retrieve
fds_cursor_put(cursor, &key, &data, flags) // Store at cursor position
fds_cursor_del(cursor, flags)              // Delete at cursor position
fds_cursor_count(cursor, &count)           // Count duplicates (DUPSORT)

// Accessors
fds_cursor_txn(cursor)                     // Get transaction handle
fds_cursor_tid(cursor)                     // Get database handle
```

**Cursor Operations** (`fds::CursorOp` for `fds_cursor_get`):
- `CursorOp::First`, `CursorOp::Last` - Move to first/last entry
- `CursorOp::Next`, `CursorOp::Prev` - Move to next/previous entry
- `CursorOp::Set`, `CursorOp::SetKey`, `CursorOp::SetRange` - Position at/near key
- `CursorOp::GetCurrent` - Get current position
- `CursorOp::GetBoth`, `CursorOp::GetBothRange` - Position at key+data (DUPSORT)
- `CursorOp::FirstDup`, `CursorOp::LastDup`, `CursorOp::NextDup`, `CursorOp::PrevDup` - Navigate duplicates
- `CursorOp::NextNodup`, `CursorOp::PrevNodup` - Skip to next/prev unique key
- `CursorOp::GetMultiple`, `CursorOp::NextMultiple`, `CursorOp::PrevMultiple` - Bulk retrieve (DUPFIXED)

### Comparison Functions

```cpp
fds_cmp(txn, dbi, &a, &b)     // Compare keys using database's comparator
fds_dcmp(txn, dbi, &a, &b)    // Compare data using database's comparator (DUPSORT)
```

### Utility Functions

```cpp
fds_version(&major, &minor, &patch)  // Get library version
fds_strerror(err)                     // Error code to string
fds_db_get_max_keysize(env)           // Max key size (default 511)
fds_reader_list(env, func, ctx)       // Dump reader lock table
fds_reader_check(env, &dead)          // Clear stale reader locks
```

### Error Codes

| Code | Meaning |
|------|---------|
| `fds::Error::Success` (0) | Operation succeeded |
| `fds::Error::KeyExist` | Key already exists (NOOVERWRITE) |
| `fds::Error::NotFound` | Key not found |
| `fds::Error::PageNotFound` | Database corruption |
| `fds::Error::Corrupted` | Page type mismatch (corruption) |
| `fds::Error::Panic` | Fatal error, environment unusable |
| `fds::Error::VersionMismatch` | Database version incompatible |
| `fds::Error::Invalid` | File is not an FDS database |
| `fds::Error::MapFull` | Environment mapsize limit reached |
| `fds::Error::DbsFull` | Max databases limit reached |
| `fds::Error::ReadersFull` | Max readers limit reached |
| `fds::Error::TxnFull` | Transaction has too many dirty pages |
| `fds::Error::MapResized` | Another process grew the database |
| `fds::Error::Incompatible` | Operation incompatible with database flags |
| `fds::Error::BadTxn` | Transaction cannot be used |
| `fds::Error::BadValsize` | Key or data size invalid |
| `fds::Error::BadDbi` | Database handle invalid |

### C++ Enhancements

When compiled as C++, additional type-safe constructs are available:

- `MdbError` enum class - Strongly typed error codes
- `FdsDbFlags` enum class - Type-safe database flags with bitwise operators
- `FdsTableFlags` enum class - Type-safe table flags
- `FdsWriteFlags` enum class - Type-safe write flags
- `constexpr` version constants

### Usage Pattern

```cpp
FDS_db *env;
FDS_txn *txn;
FDS_tid dbi;
FDS_val key, data;

// Setup
fds_db_create(&env);
fds_db_set_mapsize(env, 10ULL * 1024 * 1024 * 1024);  // 10GB
fds_db_open(env, "/path/to/db", 0, 0664);

// Write
fds_txn_begin(env, NULL, 0, &txn);
fds_table_open(txn, NULL, 0, &dbi);
key.mv_data = "hello"; key.mv_size = 5;
data.mv_data = "world"; data.mv_size = 5;
fds_put(txn, dbi, &key, &data, 0);
fds_txn_commit(txn);

// Read
fds_txn_begin(env, NULL, FDS_RDONLY, &txn);
fds_get(txn, dbi, &key, &data);  // data.mv_data points into mmap
fds_txn_abort(txn);

// Cleanup
fds_db_close(env);
```

### Critical Constraints

1. **Memory ownership**: Values returned by `fds_get` and `fds_cursor_get` point directly into the memory map. Do not modify or free them. They are valid only until the transaction ends or the next write operation.

2. **Thread safety**: One thread per transaction. Use `FDS_NOTLS` to allow multiple read transactions per thread.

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
- `fds::CursorOp` enumeration
- Error codes
- Statistics structures (`FDS_stat`, `FDS_dbinfo`)
- Function declarations by category
- C++ type-safe enum classes (conditional on `__cplusplus`)

### Platform Abstraction

- `fds_mode_t`: Unix permissions type (`mode_t` on POSIX, `int` on Windows)
- `fds_filehandle_t`: File handle type (`int` on POSIX, `void*` on Windows)
- `fds_size_t`: Size type (normally `size_t`, `uint64_t` with `FDS_VL32`)

### Callback Types

- `fds::cmp_func`: Key/data comparison callback `int(const fds::val*, const fds::val*)`
- `fds::rel_func`: Relocation callback (unimplemented)
- `fds::msg_func`: Message printing callback for `fds_reader_list`
- `fds::assert_func`: Custom assert handler

### Error Code Range

LMDB error codes use the range -30799 to -30779 (below BerkeleyDB's -30800 to -30999 range).

### Compatibility Macros

- `fds_open` / `fds_close`: Aliases for `fds_table_open` / `fds_table_close` (pre-0.9.4 compatibility)
- `FDS_VL32`: Compile-time option for 32-bit systems with large databases (changes `fds_size_t` to `uint64_t`)

### Implementation Notes

All functions in this header are declarations only. Implementations reside in:
- `mdb_env.cpp` - Environment operations
- `mdb_txn.cpp` - Transaction operations
- `mdb_cursor.cpp` - Cursor operations
- `mdb_core.cpp` - Core database operations, comparison functions
- `mdb_copy.cpp` - Environment copy operations
- `mdb_util.cpp` - Utility functions (fds_strerror, fds_version)

The opaque types (`FDS_db`, `FDS_txn`, `FDS_cursor`) are defined in `mdb_internal.h` with their full structure layouts.
