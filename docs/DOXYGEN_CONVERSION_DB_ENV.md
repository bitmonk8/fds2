# Doxygen Conversion Plan: Database/Environment Functions

## Status: ✅ COMPLETED

**Converted:** January 16, 2026
**Method:** Python script (`tools/convert_doxygen.py`)
**Verification:** Static library compiles successfully

## Scope
- **File:** `src/fds.h`
- **Lines:** 573-1042
- **Functions:** lib_version, errstr, db_create, db_open, db_copy*, db_stat, db_info, db_sync, db_close, db_set_flags, db_get_flags, db_get_path, db_get_fd, db_set_mapsize, db_set_max_readers, db_get_max_readers, db_set_max_tables, db_get_max_keysize, db_set_userctx, db_get_userctx, assert_func, db_set_assert

## Conversion Rules

### General Pattern
```cpp
// Before (Doxygen):
/** @brief Brief description.
 *
 * Extended description.
 * @param[in] x Input parameter description
 * @param[out] y Output parameter description
 * @return Return description
 * @note Additional note
 */

// After (// comments):
// Brief description.
//
// Extended description.
//
// Params:
//   x - Input parameter description
//   y - Output parameter description (output)
// Returns: Return description
// Note: Additional note
```

### Markup Transformations
- `/** @brief X */` → `// X`
- `@param[in] x desc` → `//   x - desc`
- `@param[out] x desc` → `//   x - desc (output)`
- `@return` → `// Returns:`
- `@retval "x" desc` → `// Returns: desc (the value "x")`
- `@note` → `// Note:`
- `#FDS_xxx` → `FDS_xxx` (remove Doxygen linking hash)
- `#fds::xxx` → `fds::xxx` (remove Doxygen linking hash)
- `#fds_xxx()` → `fds_xxx()` (remove Doxygen linking hash)
- `\b word` → `word` (remove bold markup)
- `@ref section` → `section` (remove Doxygen refs)
- `<ul><li>X</ul>` → `//   - X` (convert HTML lists to bullet points)

---

## Detailed Conversions

### 1. lib_version (lines 573-581)

**Before:**
```cpp
	/** @brief Return the LMDB library version information.
	 *
	 * @param[out] major if non-NULL, the library major version number is copied here
	 * @param[out] minor if non-NULL, the library minor version number is copied here
	 * @param[out] patch if non-NULL, the library patch version number is copied here
	 * @retval "version string" The library version as a string
	 * @note Named lib_version instead of version to avoid conflict with common variable names.
	 */
char *lib_version(int *major, int *minor, int *patch);
```

**After:**
```cpp
// Return the library version information.
//
// Params:
//   major - if non-NULL, the library major version number is copied here (output)
//   minor - if non-NULL, the library minor version number is copied here (output)
//   patch - if non-NULL, the library patch version number is copied here (output)
// Returns: The library version as a string
// Note: Named lib_version instead of version to avoid conflict with common variable names.
char *lib_version(int *major, int *minor, int *patch);
```

---

### 2. errstr (lines 583-594)

**Before:**
```cpp
	/** @brief Return a string describing a given error code.
	 *
	 * This function is a superset of the ANSI C X3.159-1989 (ANSI C) strerror(3)
	 * function. If the error code is greater than or equal to 0, then the string
	 * returned by the system function strerror(3) is returned. If the error code
	 * is less than 0, an error string corresponding to the LMDB library error is
	 * returned. See @ref errors for a list of LMDB-specific error codes.
	 * @param[in] err The error code
	 * @retval "error message" The description of the error
	 * @note Named errstr instead of strerror to avoid conflict with C library.
	 */
char *errstr(int err);
```

**After:**
```cpp
// Return a string describing a given error code.
//
// This function is a superset of the ANSI C X3.159-1989 (ANSI C) strerror(3)
// function. If the error code is greater than or equal to 0, then the string
// returned by the system function strerror(3) is returned. If the error code
// is less than 0, an error string corresponding to the FDS library error is
// returned. See the error enum for a list of FDS-specific error codes.
//
// Params:
//   err - The error code
// Returns: The description of the error
// Note: Named errstr instead of strerror to avoid conflict with C library.
char *errstr(int err);
```

---

### 3. db_create (lines 596-607)

**Before:**
```cpp
	/** @brief Create an LMDB database handle.
	 *
	 * This function allocates memory for a #fds::db structure. To release
	 * the allocated memory and discard the handle, call #fds::db_close().
	 * Before the handle may be used, it must be opened using #fds::db_open().
	 * Various other options may also need to be set before opening the handle,
	 * e.g. #fds::db_set_mapsize(), #fds::db_set_max_readers(), #fds::db_set_max_tables(),
	 * depending on usage requirements.
	 * @param[out] env The address where the new handle will be stored
	 * @return A non-zero error value on failure and 0 on success.
	 */
int  db_create(db **env);
```

**After:**
```cpp
// Create a database handle.
//
// This function allocates memory for a fds::db structure. To release
// the allocated memory and discard the handle, call fds::db_close().
// Before the handle may be used, it must be opened using fds::db_open().
// Various other options may also need to be set before opening the handle,
// e.g. fds::db_set_mapsize(), fds::db_set_max_readers(), fds::db_set_max_tables(),
// depending on usage requirements.
//
// Params:
//   env - The address where the new handle will be stored (output)
// Returns: A non-zero error value on failure and 0 on success.
int  db_create(db **env);
```

---

### 4. db_open (lines 609-736)

**Before:** (Large block with HTML lists for flags and errors)

**After:**
```cpp
// Open a database handle.
//
// If this function fails, fds_db_close() must be called to discard the db handle.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   path - The directory in which the database files reside. This directory must
//          already exist and be writable.
//   flags - Special options for this database. This parameter must be set to 0 or
//           by bitwise OR'ing together one or more of the values described below.
//           Flags set by fds_db_set_flags() are also used.
//   mode - The UNIX permissions to set on created files and semaphores.
//          This parameter is ignored on Windows.
//
// Flags:
//   FDS_FIXEDMAP - Use a fixed address for the mmap region. This flag must be
//       specified when creating the database, and is stored persistently.
//       If successful, the memory map will always reside at the same virtual
//       address and pointers used to reference data items will be constant
//       across multiple invocations. This option may not always work, depending
//       on how the operating system has allocated memory to shared libraries
//       and other uses. The feature is highly experimental.
//   FDS_NOSUBDIR - By default, the database is created in a directory whose
//       pathname is given in path, and creates its data and lock files under
//       that directory. With this option, path is used as-is for the database
//       main data file. The database lock file is the path with "-lock" appended.
//   FDS_RDONLY - Open the database in read-only mode. No write operations will
//       be allowed. The library will still modify the lock file - except on
//       read-only filesystems, where it does not use locks.
//   FDS_WRITEMAP - Use a writeable memory map unless FDS_RDONLY is set. This uses
//       fewer mallocs but loses protection from application bugs like wild pointer
//       writes and other bad updates into the database. This may be slightly faster
//       for DBs that fit entirely in RAM, but is slower for DBs larger than RAM.
//       Incompatible with nested transactions. Do not mix processes with and without
//       FDS_WRITEMAP on the same database. This can defeat durability (fds_db_sync etc).
//   FDS_NOMETASYNC - Flush system buffers to disk only once per transaction, omit
//       the metadata flush. Defer that until the system flushes files to disk, or
//       next non-FDS_RDONLY commit or fds_db_sync(). This optimization maintains
//       database integrity, but a system crash may undo the last committed transaction.
//       I.e. it preserves ACI (atomicity, consistency, isolation) but not D (durability).
//       This flag may be changed at any time using fds_db_set_flags().
//   FDS_NOSYNC - Don't flush system buffers to disk when committing a transaction.
//       This optimization means a system crash can corrupt the database or lose the
//       last transactions if buffers are not yet flushed to disk. The risk is governed
//       by how often the system flushes dirty buffers to disk and how often fds_db_sync()
//       is called. However, if the filesystem preserves write order and FDS_WRITEMAP is
//       not used, transactions exhibit ACI properties and only lose D (durability).
//       Note that (FDS_NOSYNC | FDS_WRITEMAP) leaves the system with no hint for when
//       to write transactions to disk, unless fds_db_sync() is called.
//       (FDS_MAPASYNC | FDS_WRITEMAP) may be preferable.
//       This flag may be changed at any time using fds_db_set_flags().
//   FDS_MAPASYNC - When using FDS_WRITEMAP, use asynchronous flushes to disk. As with
//       FDS_NOSYNC, a system crash can then corrupt the database or lose the last
//       transactions. Calling fds_db_sync() ensures on-disk database integrity until
//       next commit. This flag may be changed at any time using fds_db_set_flags().
//   FDS_NOTLS - Don't use Thread-Local Storage. Tie reader locktable slots to txn
//       objects instead of to threads. I.e. fds_txn_reset() keeps the slot reserved
//       for the txn object. A thread may use parallel read-only transactions. A
//       read-only transaction may span threads if the user synchronizes its use.
//       Applications that multiplex many user threads over individual OS threads need
//       this option. Such an application must also serialize the write transactions
//       in an OS thread, since the write locking is unaware of user threads.
//   FDS_NOLOCK - Don't do any locking. If concurrent access is anticipated, the caller
//       must manage all concurrency itself. For proper operation the caller must
//       enforce single-writer semantics, and must ensure that no readers are using
//       old transactions while a writer is active. The simplest approach is to use
//       an exclusive lock so that no readers may be active at all when a writer begins.
//   FDS_NORDAHEAD - Turn off readahead. Most operating systems perform readahead on
//       read requests by default. This option turns it off if the OS supports it.
//       Turning it off may help random read performance when the DB is larger than
//       RAM and system RAM is full. The option is not implemented on Windows.
//   FDS_NOMEMINIT - Don't initialize malloc'd memory before writing to unused spaces
//       in the data file. By default, memory for pages written to the data file is
//       obtained using malloc. While these pages may be reused in subsequent
//       transactions, freshly malloc'd pages will be initialized to zeroes before use.
//       This avoids persisting leftover data from other code into the data file.
//       Note that many other system libraries may allocate and free memory from the
//       heap for arbitrary uses. This initialization step has a modest performance
//       cost so some applications may want to disable it using this flag. This option
//       can be a problem for applications which handle sensitive data like passwords,
//       and it makes memory checkers like Valgrind noisy. This flag is not needed
//       with FDS_WRITEMAP, which writes directly to the mmap instead of using malloc
//       for pages. The initialization is also skipped if FDS_RESERVE is used; the
//       caller is expected to overwrite all of the memory that was reserved in that case.
//       This flag may be changed at any time using fds_db_set_flags().
//   FDS_PREVSNAPSHOT - Open the database with the previous snapshot rather than the
//       latest one. This loses the latest transaction, but may help work around some
//       types of corruption. If opened with write access, this must be the only
//       process using the database. This flag is automatically reset after a write
//       transaction is successfully committed.
//
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   FDS_VERSION_MISMATCH - the version of the library doesn't match the version
//       that created the database.
//   FDS_INVALID - the database file headers are corrupted.
//   ENOENT - the directory specified by the path parameter doesn't exist.
//   EACCES - the user didn't have permission to access the database files.
//   EAGAIN - the database was locked by another process.
int  db_open(db *env, const char *path, unsigned int flags, mode_t mode);
```

---

### 5. db_copy (lines 738-752)

**After:**
```cpp
// Copy a database to the specified path.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   path - The directory in which the copy will reside. This directory must
//          already exist and be writable but must otherwise be empty.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copy(db *env, const char *path);
```

---

### 6. db_copyfd (lines 754-767)

**After:**
```cpp
// Copy a database to the specified file descriptor.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   fd - The filedescriptor to write the copy to. It must have already been
//        opened for Write access.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copyfd(db *env, filehandle_t fd);
```

---

### 7. db_copy2 (lines 769-792)

**After:**
```cpp
// Copy a database to the specified path, with options.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   path - The directory in which the copy will reside. This directory must
//          already exist and be writable but must otherwise be empty.
//   flags - Special options for this operation. This parameter must be set to 0
//           or by bitwise OR'ing together one or more of the following:
//           FDS_CP_COMPACT - Perform compaction while copying: omit free pages
//               and sequentially renumber all pages in output. This option
//               consumes more CPU and runs more slowly than the default.
//               Currently it fails if the database has suffered a page leak.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copy2(db *env, const char *path, unsigned int flags);
```

---

### 8. db_copyfd2 (lines 794-811)

**After:**
```cpp
// Copy a database to the specified file descriptor, with options.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need. See db_copy2()
// for further details.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   fd - The filedescriptor to write the copy to. It must have already been
//        opened for Write access.
//   flags - Special options for this operation. See db_copy2() for options.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copyfd2(db *env, filehandle_t fd, unsigned int flags);
```

---

### 9. db_stat (lines 813-819)

**After:**
```cpp
// Return statistics about the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   stat - The address of a stat structure where the statistics will be copied (output)
int  db_stat(db *env, stat *stat);
```

---

### 10. db_info (lines 821-827)

**After:**
```cpp
// Return information about the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   stat - The address of a dbinfo structure where the information will be copied (output)
int  db_info(db *env, dbinfo *stat);
```

---

### 11. db_sync (lines 829-848)

**After:**
```cpp
// Flush the data buffers to disk.
//
// Data is always written to disk when fds_txn_commit() is called, but the
// operating system may keep it buffered. The library always flushes the OS
// buffers upon commit as well, unless the database was opened with FDS_NOSYNC
// or in part FDS_NOMETASYNC. This call is not valid if the database was opened
// with FDS_RDONLY.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   force - If non-zero, force a synchronous flush. Otherwise if the database
//           has the FDS_NOSYNC flag set the flushes will be omitted, and with
//           FDS_MAPASYNC they will be asynchronous.
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EACCES - the database is read-only.
//   EINVAL - an invalid parameter was specified.
//   EIO - an error occurred during synchronization.
int  db_sync(db *env, int force);
```

---

### 12. db_close (lines 850-858)

**After:**
```cpp
// Close the database and release the memory map.
//
// Only a single thread may call this function. All transactions, tables,
// and cursors must already be closed before calling this function. Attempts
// to use any such handles after calling this function will cause a SIGSEGV.
// The database handle will be freed and must not be used again after this call.
//
// Params:
//   env - A database handle returned by fds_db_create()
void db_close(db *env);
```

---

### 13. db_set_flags (lines 860-874)

**After:**
```cpp
// Set database flags.
//
// This may be used to set some flags in addition to those from fds_db_open(),
// or to unset these flags. If several threads change the flags at the same
// time, the result is undefined.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   flags - The flags to change, bitwise OR'ed together
//   onoff - A non-zero value sets the flags, zero clears them.
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_set_flags(db *env, unsigned int flags, int onoff);
```

---

### 14. db_get_flags (lines 876-886)

**After:**
```cpp
// Get database flags.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   flags - The address of an integer to store the flags (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_flags(db *env, unsigned int *flags);
```

---

### 15. db_get_path (lines 888-900)

**After:**
```cpp
// Return the path that was used in fds_db_open().
//
// Params:
//   env - A database handle returned by fds_db_create()
//   path - Address of a string pointer to contain the path (output). This is the
//          actual string in the database, not a copy. It should not be altered
//          in any way.
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_path(db *env, const char **path);
```

---

### 16. db_get_fd (lines 902-916)

**After:**
```cpp
// Return the filedescriptor for the given database.
//
// This function may be called after fork(), so the descriptor can be closed
// before exec*(). Other file descriptors have FD_CLOEXEC.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   fd - Address of a filehandle_t to contain the descriptor (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_fd(db *env, filehandle_t *fd);
```

---

### 17. db_set_mapsize (lines 918-950)

**After:**
```cpp
// Set the size of the memory map to use for this database.
//
// The size should be a multiple of the OS page size. The default is 10485760
// bytes. The size of the memory map is also the maximum size of the database.
// The value should be chosen as large as possible, to accommodate future growth
// of the database.
//
// This function should be called after fds_db_create() and before fds_db_open().
// It may be called at later times if no transactions are active in this process.
// Note that the library does not check for this condition, the caller must
// ensure it explicitly.
//
// The new size takes effect immediately for the current process but will not be
// persisted to any others until a write transaction has been committed by the
// current process. Also, only mapsize increases are persisted into the database.
//
// If the mapsize is increased by another process, and data has grown beyond the
// range of the current mapsize, fds_txn_begin() will return FDS_MAP_RESIZED.
// This function may be called with a size of zero to adopt the new size.
//
// Any attempt to set a size smaller than the space already consumed by the
// database will be silently changed to the current size of the used space.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   size - The size in bytes
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified, or the database has an active
//            write transaction.
int  db_set_mapsize(db *env, size_t size);
```

---

### 18. db_set_max_readers (lines 952-969)

**After:**
```cpp
// Set the maximum number of threads/reader slots for the database.
//
// This defines the number of slots in the lock table that is used to track
// readers in the database. The default is 126.
//
// Starting a read-only transaction normally ties a lock table slot to the
// current thread until the database closes or the thread exits. If FDS_NOTLS
// is in use, fds_txn_begin() instead ties the slot to the txn object until
// it or the db object is destroyed.
//
// This function may only be called after fds_db_create() and before fds_db_open().
//
// Params:
//   env - A database handle returned by fds_db_create()
//   readers - The maximum number of reader lock table slots
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified, or the database is already open.
int  db_set_max_readers(db *env, unsigned int readers);
```

---

### 19. db_get_max_readers (lines 971-981)

**After:**
```cpp
// Get the maximum number of threads/reader slots for the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   readers - Address of an integer to store the number of readers (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_max_readers(db *env, unsigned int *readers);
```

---

### 20. db_set_max_tables (lines 983-1001)

**After:**
```cpp
// Set the maximum number of named tables for the database.
//
// This function is only needed if multiple tables will be used in the database.
// Simpler applications that use the database as a single unnamed table can
// ignore this option.
//
// This function may only be called after fds_db_create() and before fds_db_open().
//
// Currently a moderate number of slots are cheap but a huge number gets
// expensive: 7-120 words per transaction, and every fds_table_open() does
// a linear search of the opened slots.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   dbs - The maximum number of tables
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified, or the database is already open.
int  db_set_max_tables(db *env, tid dbs);
```

---

### 21. db_get_max_keysize (lines 1003-1010)

**After:**
```cpp
// Get the maximum size of keys and FDS_DUPSORT data we can write.
//
// Depends on the compile-time constant FDS_MAXKEYSIZE. Default 511.
// See fds::val documentation.
//
// Params:
//   env - A database handle returned by fds_db_create()
// Returns: The maximum size of a key we can write
int  db_get_max_keysize(db *env);
```

---

### 22. db_set_userctx (lines 1012-1018)

**After:**
```cpp
// Set application information associated with the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   ctx - An arbitrary pointer for whatever the application needs.
// Returns: A non-zero error value on failure and 0 on success.
int  db_set_userctx(db *env, void *ctx);
```

---

### 23. db_get_userctx (lines 1020-1025)

**After:**
```cpp
// Get the application information associated with the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
// Returns: The pointer set by fds_db_set_userctx().
void *db_get_userctx(db *env);
```

---

### 24. assert_func typedef (lines 1027-1033)

**After:**
```cpp
// A callback function for most assert() failures, called before printing
// the message and aborting.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   msg - The assertion message, not including newline.
typedef void assert_func(db *env, const char *msg);
```

---

### 25. db_set_assert (lines 1035-1042)

**After:**
```cpp
// Set or reset the assert() callback of the database.
//
// Disabled if the library is built with NDEBUG.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   func - An assert_func function, or 0.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This hack should become obsolete as error handling matures.
int  db_set_assert(db *env, assert_func *func);
```

---

## Implementation Order

1. Start from line 573 (lib_version) and work through to line 1042 (db_set_assert)
2. Perform edits in sequential blocks to avoid conflicts
3. Each edit replaces a `/** ... */` block with the corresponding `//` comment block
4. Preserve the function signature line exactly as-is

## Edge Cases

1. **HTML entities in flags documentation**: Convert `<ul><li>` patterns to readable bullet points
2. **Doxygen cross-references**: Remove `#` prefix from type/function references
3. **Bold markup**: Remove `\b` markup, keep the word
4. **Long lines**: Keep reasonable line length (~80-100 chars) with continuation
5. **Empty lines**: Use blank `//` comment lines for paragraph breaks within comments

## Verification

After implementation:
1. Search for remaining `/** @brief` patterns in the affected line range
2. Ensure no HTML tags remain (`<ul>`, `<li>`, etc.)
3. Verify all function signatures are intact
4. Build to ensure no syntax errors introduced
