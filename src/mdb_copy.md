# mdb_copy

## Purpose
Implements environment copy/backup operations for LMDB databases. Provides two strategies: direct byte-for-byte copy (fast, preserves free space) and compacting copy (slower, removes free pages and defragments data). Uses a double-buffered producer/consumer threading model for efficient I/O during compaction.

## Public
**Copy to Path:**
- `mdb_env_copy(env, path)`: Copy environment to destination path (no compaction)
- `mdb_env_copy2(env, path, flags)`: Copy with options; `MDB_CP_COMPACT` enables compaction

**Copy to File Descriptor:**
- `mdb_env_copyfd(env, fd)`: Copy environment to open file descriptor (no compaction)
- `mdb_env_copyfd2(env, fd, flags)`: Copy to fd with options; `MDB_CP_COMPACT` enables compaction

**Copy Flags (MDB_CP_*):**
- `MDB_CP_COMPACT`: Enable compacting copy (reclaims free space, defragments)

**Usage Constraints:**
- Environment must be open and healthy
- Destination path must be writable; file created with mode 0666
- Compacting copy requires more time but produces smaller files
- Direct copy is faster but preserves all free pages and fragmentation
- Thread-safe: copy operations use read transactions and don't block writers (except briefly for meta pages)

**Error Returns:**
- `ENOENT`, `EACCES`: Path/permission errors
- `EIO`: Write failure during copy
- `ENOMEM`: Memory allocation failure
- `MDB_INCOMPATIBLE`: Page count mismatch detected (indicates corruption or page leak)

## Internal
**Architecture:**
Two copy implementations selected by `mdb_env_copyfd2()`:
1. **Direct copy** (`mdb_env_copyfd0`): Sequential file write, no transformation
2. **Compacting copy** (`mdb_env_copyfd1`): Producer/consumer with B-tree traversal

**mdb_copy Structure:**
```cpp
struct mdb_copy {
    MDB_env *mc_env;       // Source environment
    MDB_txn *mc_txn;       // Read transaction for consistent snapshot
    pthread_mutex_t mc_mutex;  // Protects buffer handoff
    pthread_cond_t mc_cond;    // Signals buffer availability
    char *mc_wbuf[2];      // Double-buffered write buffers (MDB_WBUF each)
    char *mc_over[2];      // Overflow page tails (for multi-page overflows)
    size_t mc_wlen[2];     // Bytes written to each buffer
    size_t mc_olen[2];     // Overflow tail lengths
    pgno_t mc_next_pgno;   // Next page number to assign (compaction renumbering)
    HANDLE mc_fd;          // Destination file descriptor
    int mc_toggle;         // Current buffer index (0 or 1)
    int mc_new;            // Buffer handoff state: (0-2 buffers) | MDB_EOF
    volatile int mc_error; // Error code (atomic, set by either thread)
};
```

**Double-Buffer Protocol:**
1. Provider (main thread) fills `mc_wbuf[mc_toggle]`
2. When buffer full, calls `mdb_env_cthr_toggle(my, 1)` to hand off
3. Writer thread writes buffer, signals completion via `mc_cond`
4. Provider toggles to other buffer, continues filling
5. EOF signaled with `mdb_env_cthr_toggle(my, MDB_EOF)`

**mdb_env_copyfd0 (Direct Copy):**
1. Begin read transaction
2. If locking enabled: reset txn, acquire write mutex, renew txn
   - Ensures meta pages are consistent snapshot
3. Write meta pages (first NUM_METAS pages)
4. Release write mutex
5. Write remaining pages up to `mt_next_pgno`
6. Uses MAX_WRITE chunks to avoid platform write size limits

**mdb_env_copyfd1 (Compacting Copy):**
1. Allocate aligned double-buffer (MDB_WBUF * 2, page-aligned)
2. Spawn writer thread (`mdb_env_copythr`)
3. Begin read transaction
4. Write fresh meta pages to buffer (pages 0 and 1)
5. Calculate new root by subtracting free pages from last_pg
6. Call `mdb_env_cwalk()` to traverse and copy B-tree
7. Verify final page count matches expected (detects corruption)
8. Signal EOF, join writer thread

**mdb_env_cwalk (B-tree Traversal):**
- Depth-first post-order traversal
- Assigns new sequential page numbers (compaction)
- Handles special cases:
  - **Overflow pages** (`F_BIGDATA`): Copy with overflow tail in `mc_over`
  - **Sub-databases** (`F_SUBDATA`): Recursive call to cwalk
  - **Branch pages**: Descend before writing, update child pointers
- Uses temporary writable copy of cursor stack for pointer updates
- Parent pointers updated after child pages written

**mdb_env_copythr (Writer Thread):**
- Waits on `mc_cond` for buffer handoff
- Writes buffer contents via platform write (WriteFile/write)
- Handles partial writes by looping
- Writes overflow tails if present (`mc_olen[toggle]`)
- SIGPIPE handling on POSIX (blocked, consumed on occurrence)
- Sets `mc_error` on failure; error visible to provider

**Page Number Reassignment:**
During compaction, pages receive new sequential numbers:
- Meta pages: 0, 1 (always)
- Data pages: NUM_METAS onwards, assigned in traversal order
- Overflow pages: Consecutive from their header page
- Parent branch nodes updated with new child page numbers

**Error Handling:**
- `mc_error` is volatile int, set by either thread
- Provider checks `mc_error` after each `cthr_toggle`
- Writer thread checks `mc_error` before each write
- First error wins; copy aborts with that error code

**Platform Differences:**
- Windows: `CreateMutex`/`CreateEvent` for sync, `WriteFile` for I/O, `_aligned_malloc`
- POSIX: `pthread_mutex`/`pthread_cond`, `write()`, `posix_memalign`/`memalign`
- MAX_WRITE limit: 1GB on 64-bit, 0.5GB on 32-bit (platform write syscall limits)

**Key Invariants:**
- Copy uses read transaction: consistent snapshot, writers not blocked (except meta snapshot)
- Compacting copy produces minimal file: no free pages, sequential page layout
- Page count after compaction = last_pg - free_count + 1 (if mismatch, corruption detected)
- Write buffers are page-aligned for O_DIRECT compatibility on some platforms
