// =============================================================================
// File: fds.h
// Purpose: FDS memory-mapped database library (public API)
// =============================================================================
//
// INTRODUCTION
// -----------------------------------------------------------------------------
// FDS is a Btree-based database management library modeled loosely on the
// BerkeleyDB API, but much simplified. The entire database is exposed in a
// memory map, and all data fetches return data directly from the mapped memory,
// so no malloc's or memcpy's occur during data fetches. As such, the library is
// extremely simple because it requires no page caching layer of its own, and it
// is extremely high performance and memory-efficient. It is also fully
// transactional with full ACID semantics, and when the memory map is read-only,
// the database integrity cannot be corrupted by stray pointer writes from
// application code.
//
// The library is fully thread-aware and supports concurrent read/write access
// from multiple processes and threads. Data pages use a copy-on-write strategy
// so no active data pages are ever overwritten, which also provides resistance
// to corruption and eliminates the need of any special recovery procedures
// after a system crash. Writes are fully serialized; only one write transaction
// may be active at a time, which guarantees that writers can never deadlock.
// The database structure is multi-versioned so readers run with no locks;
// writers cannot block readers, and readers don't block writers.
//
// Unlike other well-known database mechanisms which use either write-ahead
// transaction logs or append-only data writes, FDS requires no maintenance
// during operation. Both write-ahead loggers and append-only databases require
// periodic checkpointing and/or compaction of their log or database files
// otherwise they grow without bound. FDS tracks free pages within the database
// and re-uses them for new write operations, so the database size does not grow
// without bound in normal use.
//
// The memory map can be used as a read-only or read-write map. It is read-only
// by default as this provides total immunity to corruption. Using read-write
// mode offers much higher write performance, but adds the possibility for stray
// application writes thru pointers to silently corrupt the database.
//
// CAVEATS
// -----------------------------------------------------------------------------
// Lock file and semaphore troubleshooting:
//
// - A broken lockfile can cause sync issues. Stale reader transactions left
//   behind by an aborted program cause further writes to grow the database
//   quickly, and stale locks can block further operation.
//
//   Fix: Check for stale readers periodically using reader_check() or the
//   fds_stat tool. Stale writers are cleared automatically on most systems:
//     - Windows: automatic
//     - BSD, systems using SysV semaphores: automatic
//     - Linux, systems using POSIX mutexes with Robust option: automatic
//   Otherwise, close all programs using the database; the lockfile is always
//   reset on first open.
//
// - On BSD systems or others configured with FDS_USE_SYSV_SEM or
//   FDS_USE_POSIX_SEM, startup can fail due to semaphores owned by another
//   userid.
//
//   Fix: Open and close the database as the user which owns the semaphores
//   (likely last user) or as root, while no other process is using the
//   database.
//
// Restrictions and caveats (in addition to those listed for some functions):
//
// - Only the database owner should normally use the database on BSD systems or
//   when otherwise configured with FDS_USE_POSIX_SEM. Multiple users can cause
//   startup to fail later, as noted above.
//
// - There is normally no pure read-only mode, since readers need write access
//   to locks and lock file. Exceptions: read-only filesystems or FDS_NOLOCK
//   flag described under db_open().
//
// - FDS may reserve considerable unused memory address space and file size for
//   future growth. This does not use actual memory or disk space.
//
// - By default, unused portions of the data file are initialized before writing
//   (since version 0.9.10). Applications may disable this with FDS_NOMEMINIT
//   for slightly better performance. Applications handling sensitive data
//   should not use FDS_NOMEMINIT. This flag is irrelevant with FDS_WRITEMAP.
//
// - A thread can only use one transaction at a time, plus any child
//   transactions. Each transaction belongs to one thread. FDS_NOTLS changes
//   this for read-only transactions.
//
// - Use a db_handle in the process which opened it, not after fork().
//
// - Do not have an FDS database open twice in the same process at the same
//   time. Not even from a plain open() call - close()ing it breaks fcntl()
//   advisory locking. (It is OK to reopen after fork() - exec*(), since the
//   lockfile has FD_CLOEXEC set.)
//
// - Avoid long-lived transactions. Read transactions prevent reuse of pages
//   freed by newer write transactions, so the database can grow quickly. Write
//   transactions prevent other write transactions since writes are serialized.
//
// - Avoid suspending a process with active transactions. These would then be
//   "long-lived" as above. Also read transactions suspended when writers commit
//   could sometimes see wrong data.
//
// When several processes can use a database concurrently:
//
// - Avoid aborting a process with an active transaction. The transaction
//   becomes "long-lived" until a check for stale readers is performed or the
//   lockfile is reset, since the process may not remove it from the lockfile.
//   This does not apply to write transactions if the system clears stale
//   writers (see above).
//
// - If you do that anyway, do a periodic check for stale readers, or close the
//   database once in a while so the lockfile can get reset.
//
// - Do not use FDS databases on remote filesystems, even between processes on
//   the same host. This breaks flock() on some OSes, possibly memory map sync,
//   and certainly sync between programs on different hosts.
//
// - Opening a database can fail if another process is opening or closing it at
//   exactly the same time.
//
// AUTHOR
// -----------------------------------------------------------------------------
// Howard Chu, Symas Corporation
//
// LICENSE
// -----------------------------------------------------------------------------
// Copyright 2011-2021 Howard Chu, Symas Corp. All rights reserved.
//
// Redistribution and use in source and binary forms, with or without
// modification, are permitted only as authorized by the OpenLDAP
// Public License.
//
// A copy of this license is available in the file LICENSE in the top-level
// directory of the distribution or at <http://www.OpenLDAP.org/license.html>.
//
// DERIVED FROM
// -----------------------------------------------------------------------------
// This code is derived from btree.c written by Martin Hedenfalk.
//
// Copyright (c) 2009, 2010 Martin Hedenfalk <martin@bzero.se>
//
// Permission to use, copy, modify, and distribute this software for any
// purpose with or without fee is hereby granted, provided that the above
// copyright notice and this permission notice appear in all copies.
//
// THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
// WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
// MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
// ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
// WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
// ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
// OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
// =============================================================================
#ifndef _FDS_H_
#define _FDS_H_

#ifndef __cplusplus
#error "FDS requires a C++ compiler"
#endif

#include <sys/types.h>
#include <inttypes.h>
#include <limits.h>
#include <cstddef>

namespace fds {

// Handle class forward declarations
class txn_handle;
class cursor_handle;
class db_handle;

// Forward declarations for internal namespace (opaque implementation types)
namespace internal {
	struct db;
	struct txn;
	struct cursor;
	void assert_fail(db*, const char*, const char*, const char*, int);
}

// A callback function type used to print a message from the library.
//   msg - The string to be printed
//   ctx - An arbitrary context pointer for the callback
//   Returns: < 0 on failure, >= 0 on success
typedef int (msg_func)(const char *msg, void *ctx);

// Unix permissions for creating files, or dummy definition for Windows
#ifdef _MSC_VER
typedef	int	mode_t;
#else
typedef	::mode_t	mode_t;
#endif

#ifdef _WIN32
# define FDS_FMT_Z	"I"
#else
// printf/scanf format modifier for size_t
# define FDS_FMT_Z	"z"
#endif

#ifndef FDS_VL32
// Unsigned type used for mapsize, entry counts and page/transaction IDs.
//
// It is normally size_t, hence the name. Defining FDS_VL32 makes it
// uint64_t, but do not try this unless you know what you are doing.
typedef ::size_t	size_t;
// max fds::size_t
# define FDS_SIZE_MAX	SIZE_MAX
// fds::size_t printf formats, t = one of [diouxX] without quotes
# define FDS_PRIy(t)	FDS_FMT_Z #t
// fds::size_t scanf formats, t = one of [dioux] without quotes
# define FDS_SCNy(t)	FDS_FMT_Z #t
#else
typedef uint64_t	size_t;
# define FDS_SIZE_MAX	UINT64_MAX
# define FDS_PRIy(t)	PRI##t##64
# define FDS_SCNy(t)	SCN##t##64
// Prevent mixing with non-VL32 builds
# define db_create	db_create_vl32
#endif

// An abstraction for a file handle.
// On POSIX systems file handles are small integers. On Windows
// they're opaque pointers.
#ifdef _WIN32
typedef	void *filehandle_t;
#else
typedef int filehandle_t;
#endif

// --- FDS API ---
// FDS Memory-Mapped Database Manager

// --- Version Macros ---

// Library major version
#define FDS_VERSION_MAJOR	0
// Library minor version
#define FDS_VERSION_MINOR	9
// Library patch version
#define FDS_VERSION_PATCH	70
// The release date of this library version
#define FDS_VERSION_DATE	"December 19, 2015"

// Library major version (constexpr)
constexpr int FDS_VERSION_MAJOR_VAL = FDS_VERSION_MAJOR;
// Library minor version (constexpr)
constexpr int FDS_VERSION_MINOR_VAL = FDS_VERSION_MINOR;
// Library patch version (constexpr)
constexpr int FDS_VERSION_PATCH_VAL = FDS_VERSION_PATCH;
// The release date of this library version (constexpr)
constexpr const char* FDS_VERSION_DATE_VAL = FDS_VERSION_DATE;

// Combine args a,b,c into a single integer for easy version comparisons
#define FDS_VERINT(a,b,c)	(((a) << 24) | ((b) << 16) | (c))

// The full library version as a single integer
#define FDS_VERSION_FULL	\
	FDS_VERINT(FDS_VERSION_MAJOR,FDS_VERSION_MINOR,FDS_VERSION_PATCH)

// A stringifier for the version info
#define FDS_VERSTR(a,b,c,d)	"FDS " #a "." #b "." #c ": (" d ")"

// A helper for the stringifier macro
#define FDS_VERFOO(a,b,c,d)	FDS_VERSTR(a,b,c,d)

// The full library version as a C string
#define	FDS_VERSION_STRING	\
	FDS_VERFOO(FDS_VERSION_MAJOR,FDS_VERSION_MINOR,FDS_VERSION_PATCH,FDS_VERSION_DATE)

// Database handle type (db_handle).
//
// A database supports multiple tables, all residing in the same
// shared-memory map. Use db_handle for all database operations.
// Note: The underlying implementation is not exposed in the public API.

// Transaction handle type (txn_handle).
//
// All database operations require a transaction handle. Transactions may be
// read-only or read-write. Use txn_handle for all transaction operations.
// Note: The underlying implementation is not exposed in the public API.

// A handle for an individual table in the database.
typedef unsigned int	tid;

// Cursor handle type (cursor_handle).
//
// Cursors are used for navigating through a database.
// Use cursor_handle for all cursor operations.
// Note: The underlying implementation is not exposed in the public API.

// Generic structure used for passing keys and data in and out of the database.
//
// Values returned from the database are valid only until a subsequent
// update operation, or the end of the transaction. Do not modify or
// free them, they commonly point into the database itself.
//
// Key sizes must be between 1 and fds::db_get_max_keysize() inclusive.
// The same applies to data sizes in databases with the FDS_DUPSORT flag.
// Other data items can in theory be from 0 to 0xffffffff bytes long.
struct val {
	// size of the data item
	::size_t	 mv_size;
	// address of the data item
	void		*mv_data;
};

// A callback function used to compare two keys in a database
typedef int  (cmp_func)(const val *a, const val *b);

// A callback function used to relocate a position-dependent data item
// in a fixed-address database.
//
// The newptr gives the item's desired address in the memory map, and oldptr
// gives its previous address. The item's actual data resides at the address
// in item. This callback is expected to walk through the fields of the record
// in item and modify any values based at the oldptr address to be relative
// to the newptr address.
//
// Parameters:
//   item   - [in,out] The item that is to be relocated.
//   oldptr - [in] The previous address.
//   newptr - [in] The new address to relocate to.
//   relctx - [in] An application-provided context, set by fds::set_relctx().
//
// Note: This feature is currently unimplemented.
typedef void (rel_func)(val *item, void *oldptr, void *newptr, void *relctx);

// Cursor Get operations.
//
// This is the set of all operations for retrieving data using a cursor.
enum class CursorOp {
	// Position at first key/data item
	First,
	// Position at first data item of current key. Only for FDS_DUPSORT
	FirstDup,
	// Position at key/data pair. Only for FDS_DUPSORT
	GetBoth,
	// position at key, nearest data. Only for FDS_DUPSORT
	GetBothRange,
	// Return key/data at current cursor position
	GetCurrent,
	// Return up to a page of duplicate data items from current cursor position.
	// Move cursor to prepare for NextMultiple. Only for FDS_DUPFIXED
	GetMultiple,
	// Position at last key/data item
	Last,
	// Position at last data item of current key. Only for FDS_DUPSORT
	LastDup,
	// Position at next data item
	Next,
	// Position at next data item of current key. Only for FDS_DUPSORT
	NextDup,
	// Return up to a page of duplicate data items from next cursor position.
	// Move cursor to prepare for NextMultiple. Only for FDS_DUPFIXED
	NextMultiple,
	// Position at first data item of next key
	NextNodup,
	// Position at previous data item
	Prev,
	// Position at previous data item of current key. Only for FDS_DUPSORT
	PrevDup,
	// Position at last data item of previous key
	PrevNodup,
	// Position at specified key
	Set,
	// Position at specified key, return key + data
	SetKey,
	// Position at first key greater than or equal to specified key.
	SetRange,
	// Position at previous page and return up to a page of duplicate data items.
	// Only for FDS_DUPFIXED
	PrevMultiple
};

// --- Return Codes ---
//
// BerkeleyDB uses -30800 to -30999, we'll go under them

// Strongly-typed error codes for FDS operations
enum class Error : int {
	// Successful result
	Success = 0,
	// key/data pair already exists
	KeyExist = -30799,
	// key/data pair not found (EOF)
	NotFound = -30798,
	// Requested page not found - this usually indicates corruption
	PageNotFound = -30797,
	// Located page was wrong type
	Corrupted = -30796,
	// Update of meta page failed or database had fatal error
	Panic = -30795,
	// Database version mismatch
	VersionMismatch = -30794,
	// File is not a valid FDS file
	Invalid = -30793,
	// Database mapsize reached
	MapFull = -30792,
	// Database max tables reached
	DbsFull = -30791,
	// Database maxreaders reached
	ReadersFull = -30790,
	// Too many TLS keys in use - Windows only
	TlsFull = -30789,
	// Txn has too many dirty pages
	TxnFull = -30788,
	// Cursor stack too deep - internal error
	CursorFull = -30787,
	// Page has not enough space - internal error
	PageFull = -30786,
	// Database contents grew beyond database mapsize
	MapResized = -30785,
	// Operation and DB incompatible, or DB type changed
	Incompatible = -30784,
	// Invalid reuse of reader locktable slot
	BadRslot = -30783,
	// Transaction must abort, has a child, or is invalid
	BadTxn = -30782,
	// Unsupported size of key/DB name/data, or wrong DUPFIXED size
	BadValsize = -30781,
	// The specified DBI was changed unexpectedly
	BadDbi = -30780,
	// Unexpected problem - txn should abort
	Problem = -30779,
};

// The last defined error code (enum value)
constexpr Error FDS_LAST_ERRCODE_VAL = Error::Problem;

// Statistics for a table in the database
struct stat {
	// Size of a database page. This is currently the same for all databases.
	unsigned int	ms_psize;
	// Depth (height) of the B-tree
	unsigned int	ms_depth;
	// Number of internal (non-leaf) pages
	size_t		ms_branch_pages;
	// Number of leaf pages
	size_t		ms_leaf_pages;
	// Number of overflow pages
	size_t		ms_overflow_pages;
	// Number of data items
	size_t		ms_entries;
};

// Information about the database
struct dbinfo {
	// Address of map, if fixed
	void	*me_mapaddr;
	// Size of the data memory map
	size_t	me_mapsize;
	// ID of the last used page
	size_t	me_last_pgno;
	// ID of the last committed transaction
	size_t	me_last_txnid;
	// max reader slots in the database
	unsigned int me_maxreaders;
	// max reader slots used in the database
	unsigned int me_numreaders;
};

// Return the library version information.
//
// Params:
//   major - if non-NULL, the library major version number is copied here (output)
//   minor - if non-NULL, the library minor version number is copied here (output)
//   patch - if non-NULL, the library patch version number is copied here (output)
// Returns: The library version as a string
// Note: Named lib_version instead of version to avoid conflict with common variable names.
char *lib_version(int *major, int *minor, int *patch);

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

// Create a database handle.
//
// This function allocates memory for a database structure. To release
// the allocated memory and discard the handle, call db_handle::close().
// Before the handle may be used, it must be opened using db_handle::open().
// Various other options may also need to be set before opening the handle,
// e.g. db_handle::set_mapsize(), db_handle::set_max_readers(), db_handle::set_max_tables(),
// depending on usage requirements.
//
// Params:
//   env - The address where the new handle will be stored (output)
// Returns: A non-zero error value on failure and 0 on success.
int  db_create(db_handle& env);

// A callback function for most assert() failures, called before printing
// the message and aborting.
//
// Params:
//   env - A database handle returned by db_create()
//   msg - The assertion message, not including newline.
typedef void assert_func(db_handle env, const char *msg);

// Open a database handle.
//
// If this function fails, db_close() must be called to discard the db handle.
//
// Params:
//   env - A database handle returned by db_create()
//   path - The directory in which the database files reside. This directory must
//          already exist and be writable.
//   flags - Special options for this database. This parameter must be set to 0 or
//           by bitwise OR'ing together one or more of the values described below.
//           Flags set by db_set_flags() are also used.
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
//       FDS_WRITEMAP on the same database. This can defeat durability (db_sync etc).
//   FDS_NOMETASYNC - Flush system buffers to disk only once per transaction, omit
//       the metadata flush. Defer that until the system flushes files to disk, or
//       next non-FDS_RDONLY commit or db_sync(). This optimization maintains
//       database integrity, but a system crash may undo the last committed transaction.
//       I.e. it preserves ACI (atomicity, consistency, isolation) but not D (durability).
//       This flag may be changed at any time using db_set_flags().
//   FDS_NOSYNC - Don't flush system buffers to disk when committing a transaction.
//       This optimization means a system crash can corrupt the database or lose the
//       last transactions if buffers are not yet flushed to disk. The risk is governed
//       by how often the system flushes dirty buffers to disk and how often db_sync()
//       is called. However, if the filesystem preserves write order and FDS_WRITEMAP is
//       not used, transactions exhibit ACI properties and only lose D (durability).
//       Note that (FDS_NOSYNC | FDS_WRITEMAP) leaves the system with no hint for when
//       to write transactions to disk, unless db_sync() is called.
//       (FDS_MAPASYNC | FDS_WRITEMAP) may be preferable.
//       This flag may be changed at any time using db_set_flags().
//   FDS_MAPASYNC - When using FDS_WRITEMAP, use asynchronous flushes to disk. As with
//       FDS_NOSYNC, a system crash can then corrupt the database or lose the last
//       transactions. Calling db_sync() ensures on-disk database integrity until
//       next commit. This flag may be changed at any time using db_set_flags().
//   FDS_NOTLS - Don't use Thread-Local Storage. Tie reader locktable slots to txn
//       objects instead of to threads. I.e. txn_reset() keeps the slot reserved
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
//       This flag may be changed at any time using db_set_flags().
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

// Purpose: Create a transaction for use with the database.
// Public: A transaction and its cursors must only be used by a single thread,
//   and a thread may only have a single transaction at a time (unless FDS_NOTLS
//   is in use for read-only transactions). Cursors may not span transactions.
//   The transaction handle may be discarded using txn_abort() or txn_commit().
//
// Params:
//   env - A database handle returned by db_create()
//   parent - If non-NULL, creates a nested transaction with parent as its parent.
//            Transactions may be nested to any level. A parent transaction and its
//            cursors may not issue any operations other than txn_commit and txn_abort
//            while it has active child transactions.
//   flags - Special options for this transaction. Must be 0 or bitwise OR of:
//           FDS_RDONLY - This transaction will not perform any write operations.
//           FDS_NOSYNC - Don't flush system buffers to disk when committing.
//           FDS_NOMETASYNC - Flush system buffers but omit metadata flush.
//   txn - Address where the new transaction handle will be stored (output)
// Returns: 0 on success, non-zero on failure. Possible errors:
//   FDS_PANIC - a fatal error occurred earlier and the database must be shut down.
//   FDS_MAP_RESIZED - another process wrote data beyond this db's mapsize.
//                     See db_set_mapsize().
//   FDS_READERS_FULL - read-only transaction requested and reader lock table is full.
//                      See db_set_max_readers().
//   ENOMEM - out of memory.

// Purpose: Returns the transaction's database handle.
// Public: Returns the db associated with this transaction.
// Purpose: Close a table handle. Normally unnecessary. Use with care.
// Public:
//   This call is not mutex protected. Handles should only be closed by a single
//   thread, and only if no other threads are going to reference the table handle
//   or one of its cursors any further. Do not close a handle if an existing
//   transaction has modified its table. Doing so can cause misbehavior from
//   database corruption to errors like FDS_BAD_VALSIZE (since the table name is gone).
//
//   Closing a table handle is not necessary, but lets table_open() reuse the
//   handle value. Usually it's better to set a bigger db_set_max_tables(),
//   unless that value would be large.
//
//   Parameters:
//     env - A database handle returned by db_create()
//     dbi - A table handle returned by table_open()
void table_close(db_handle& env, tid dbi);

// Copy function declarations and table operations in internal namespace
namespace internal {
	int db_copyfd1(db *env, int fd);
	int db_copyfd0(db *env, int fd);

	// Purpose: Open a table in the database.
	// Public:
	//   A table handle denotes the name and parameters of a table, independently of
	//   whether such a table exists. The table handle may be discarded by calling
	//   table_close(). The old table handle is returned if the table was already open.
	//   The handle may only be closed once.
	//
	//   The table handle will be private to the current transaction until the transaction
	//   is successfully committed. If the transaction is aborted the handle will be closed
	//   automatically. After a successful commit the handle will reside in the shared
	//   database, and may be used by other transactions.
	//
	//   This function must not be called from multiple concurrent transactions in the same
	//   process. A transaction that uses this function must finish (either commit or abort)
	//   before any other transaction in the process may use this function.
	//
	//   To use named tables (with name != NULL), db_set_max_tables() must be called
	//   before opening the database. Table names are keys in the unnamed table, and may
	//   be read but not written.
	//
	//   Parameters:
	//     txn   - A transaction handle returned by txn_begin()
	//     name  - The name of the table to open. If only a single table is needed in the
	//             database, this value may be NULL.
	//     flags - Special options for this table (0 or bitwise OR of):
	//             FDS_REVERSEKEY - Keys are strings compared in reverse order
	//             FDS_DUPSORT    - Duplicate keys may be used in the table
	//             FDS_INTEGERKEY - Keys are binary integers in native byte order
	//             FDS_DUPFIXED   - Data items are all the same size (requires FDS_DUPSORT)
	//             FDS_INTEGERDUP - Duplicate data items are binary integers
	//             FDS_REVERSEDUP - Duplicate data items compared in reverse order
	//             FDS_CREATE     - Create the named table if it doesn't exist
	//     dbi   - Address where the new fds::tid handle will be stored
	//
	//   Returns: 0 on success, non-zero on failure
	//     FDS_NOTFOUND - The specified table doesn't exist and FDS_CREATE was not specified
	//     FDS_DBS_FULL - Too many tables have been opened (see db_set_max_tables())
	int table_open(txn *txn, const char *name, unsigned int flags, tid *dbi);

	// Purpose: Retrieve statistics for a table.
	// Public:
	//   Parameters:
	//     txn  - A transaction handle returned by txn_begin()
	//     dbi  - A table handle returned by table_open()
	//     stat - Address of a fds::stat structure where the statistics will be copied
	//   Returns: 0 on success, non-zero on failure
	//     EINVAL - An invalid parameter was specified
	int table_stat(txn *txn, tid dbi, stat *stat);

	// Purpose: Retrieve the flags for a table handle.
	// Public:
	//   Parameters:
	//     txn   - A transaction handle returned by txn_begin()
	//     dbi   - A table handle returned by table_open()
	//     flags - Address where the flags will be returned
	//   Returns: 0 on success, non-zero on failure
	int table_flags(txn *txn, tid dbi, unsigned int *flags);

	// Purpose: Empty or delete+close a table.
	// Public:
	//   See table_close() for restrictions about closing the table handle.
	//   Parameters:
	//     txn - A transaction handle returned by txn_begin()
	//     dbi - A table handle returned by table_open()
	//     del - 0 to empty the table, 1 to delete it from the database and close the handle
	//   Returns: 0 on success, non-zero on failure
	int table_drop(txn *txn, tid dbi, int del);

	// Purpose: Set a custom key comparison function for a table.
	// Public:
	//   The comparison function is called whenever it is necessary to compare a key
	//   specified by the application with a key currently stored in the table. If no
	//   comparison function is specified, and no special key flags were specified with
	//   table_open(), the keys are compared lexically, with shorter keys collating
	//   before longer keys.
	//
	//   WARNING: This function must be called before any data access functions are used,
	//   otherwise data corruption may occur. The same comparison function must be used
	//   by every program accessing the table, every time the table is used.
	//
	//   Parameters:
	//     txn - A transaction handle returned by txn_begin()
	//     dbi - A table handle returned by table_open()
	//     cmp - A fds::cmp_func function
	//   Returns: 0 on success, non-zero on failure
	//     EINVAL - An invalid parameter was specified
	int set_compare(txn *txn, tid dbi, cmp_func *cmp);

	// Purpose: Set a custom data comparison function for a FDS_DUPSORT table.
	// Public:
	//   This comparison function is called whenever it is necessary to compare a data
	//   item specified by the application with a data item currently stored in the table.
	//   This function only takes effect if the table was opened with the FDS_DUPSORT flag.
	//   If no comparison function is specified, and no special key flags were specified
	//   with table_open(), the data items are compared lexically, with shorter items
	//   collating before longer items.
	//
	//   WARNING: This function must be called before any data access functions are used,
	//   otherwise data corruption may occur. The same comparison function must be used
	//   by every program accessing the table, every time the table is used.
	//
	//   Parameters:
	//     txn - A transaction handle returned by txn_begin()
	//     dbi - A table handle returned by table_open()
	//     cmp - A fds::cmp_func function
	//   Returns: 0 on success, non-zero on failure
	//     EINVAL - An invalid parameter was specified
	int set_dupsort(txn *txn, tid dbi, cmp_func *cmp);

	// Purpose: Set a relocation function for a FDS_FIXEDMAP table.
	// Public:
	//   The relocation function is called whenever it is necessary to move the data
	//   of an item to a different position in the table (e.g. through tree balancing
	//   operations, shifts as a result of adds or deletes, etc.). It is intended to
	//   allow address/position-dependent data items to be stored in a table in a
	//   database opened with the FDS_FIXEDMAP option.
	//
	//   NOTE: Currently the relocation feature is unimplemented and setting this
	//   function has no effect.
	//
	//   Parameters:
	//     txn - A transaction handle returned by txn_begin()
	//     dbi - A table handle returned by table_open()
	//     rel - A fds::rel_func function
	//   Returns: 0 on success, non-zero on failure
	//     EINVAL - An invalid parameter was specified
	int set_relfunc(txn *txn, tid dbi, rel_func *rel);

	// Purpose: Set a context pointer for a FDS_FIXEDMAP table's relocation function.
	// Public:
	//   See set_relfunc and fds::rel_func for more details.
	//   Parameters:
	//     txn - A transaction handle returned by txn_begin()
	//     dbi - A table handle returned by table_open()
	//     ctx - An arbitrary pointer for whatever the application needs. It will be
	//           passed to the callback function set by set_relfunc as its relctx
	//           parameter whenever the callback is invoked.
	//   Returns: 0 on success, non-zero on failure
	//     EINVAL - An invalid parameter was specified
	int set_relctx(txn *txn, tid dbi, void *ctx);

	// Purpose: Retrieve items from a table.
	// Public:
	//   This function retrieves key/data pairs from the table. The address and length
	//   of the data associated with the specified key are returned in the structure
	//   to which data refers. If the table supports duplicate keys (FDS_DUPSORT) then
	//   the first data item for the key will be returned. Retrieval of other items
	//   requires the use of cursor_get().
	//
	//   NOTE: The memory pointed to by the returned values is owned by the table. The
	//   caller should copy the value if it needs to be used outside the transaction, as
	//   FDS uses zero-copy for performance and the data pointer is not persistent. The
	//   caller must not modify or free this memory. Doing so can cause table corruption,
	//   cause a SIGSEGV. Values returned from the database are valid only until a
	//   subsequent update operation, or the end of the transaction.
	//
	//   Parameters:
	//     txn  - A transaction handle returned by txn_begin()
	//     dbi  - A table handle returned by table_open()
	//     key  - The key to search for in the table
	//     data - [out] The data corresponding to the key
	//   Returns: 0 on success, non-zero on failure
	//     FDS_NOTFOUND - The key was not in the table
	//     EINVAL       - An invalid parameter was specified
	int get(txn *txn, tid dbi, val *key, val *data);

	// Purpose: Store items into a table.
	// Public:
	//   This function stores key/data pairs in the table. The default behavior is to
	//   enter the new key/data pair, replacing any previously existing key if duplicates
	//   are disallowed, or adding a duplicate data item if duplicates are allowed (FDS_DUPSORT).
	//
	//   Parameters:
	//     txn   - A transaction handle returned by txn_begin()
	//     dbi   - A table handle returned by table_open()
	//     key   - The key to store in the table
	//     data  - [in,out] The data to store
	//     flags - Special options for this operation (0 or bitwise OR of):
	//             FDS_NODUPDATA   - Enter new key/data pair only if it doesn't exist
	//                               (requires FDS_DUPSORT, returns FDS_KEYEXIST if exists)
	//             FDS_NOOVERWRITE - Enter new key/data pair only if key doesn't exist
	//                               (returns FDS_KEYEXIST if exists, sets data to existing item)
	//             FDS_RESERVE     - Reserve space for data but don't copy it; returns pointer
	//                               to reserved space for caller to fill (not with FDS_DUPSORT)
	//             FDS_APPEND      - Append key/data pair to end (fast bulk loading for sorted keys)
	//             FDS_APPENDDUP   - As above, but for sorted dup data
	//   Returns: 0 on success, non-zero on failure
	//     FDS_MAP_FULL - The database is full (see db_set_mapsize())
	//     FDS_TXN_FULL - The transaction has too many dirty pages
	//     EACCES       - Attempt to write in a read-only transaction
	//     EINVAL       - An invalid parameter was specified
	int put(txn *txn, tid dbi, val *key, val *data, unsigned int flags);

	// Purpose: Delete items from a table.
	// Public:
	//   This function removes key/data pairs from the table. If the table does not
	//   support sorted duplicate data items (FDS_DUPSORT) the data parameter is ignored.
	//   If the table supports sorted duplicates and the data parameter is NULL, all of
	//   the duplicate data items for the key will be deleted. Otherwise, if the data
	//   parameter is non-NULL only the matching data item will be deleted. This function
	//   will return FDS_NOTFOUND if the specified key/data pair is not in the table.
	//
	//   Parameters:
	//     txn  - A transaction handle returned by txn_begin()
	//     dbi  - A table handle returned by table_open()
	//     key  - The key to delete from the table
	//     data - The data to delete (NULL to delete all duplicates for the key)
	//   Returns: 0 on success, non-zero on failure
	//     EACCES - Attempt to write in a read-only transaction
	//     EINVAL - An invalid parameter was specified
	int del(txn *txn, tid dbi, val *key, val *data);

	// Purpose: Compare two data items according to a particular table's key ordering.
	// Public:
	//   Returns a comparison as if the two data items were keys in the specified table.
	//
	//   Parameters:
	//     txn - A transaction handle returned by txn_begin()
	//     dbi - A table handle returned by table_open()
	//     a   - The first item to compare
	//     b   - The second item to compare
	//   Returns: < 0 if a < b, 0 if a == b, > 0 if a > b
	int cmp(txn *txn, tid dbi, const val *a, const val *b);

	// Purpose: Compare two data items according to a particular table's data ordering.
	// Public:
	//   Returns a comparison as if the two items were data items of the specified
	//   table. The table must have the FDS_DUPSORT flag.
	//
	//   Parameters:
	//     txn - A transaction handle returned by txn_begin()
	//     dbi - A table handle returned by table_open()
	//     a   - The first item to compare
	//     b   - The second item to compare
	//   Returns: < 0 if a < b, 0 if a == b, > 0 if a > b
	int dcmp(txn *txn, tid dbi, const val *a, const val *b);

	// Purpose: Create a transaction for use with the database.
	// Public: A transaction and its cursors must only be used by a single thread,
	//   and a thread may only have a single transaction at a time (unless FDS_NOTLS
	//   is in use for read-only transactions). Cursors may not span transactions.
	//   The transaction handle may be discarded using txn_abort() or txn_commit().
	//
	// Params:
	//   env - A database handle returned by db_create()
	//   parent - If non-NULL, creates a nested transaction with parent as its parent.
	//            Transactions may be nested to any level. A parent transaction and its
	//            cursors may not issue any operations other than txn_commit and txn_abort
	//            while it has active child transactions.
	//   flags - Special options for this transaction. Must be 0 or bitwise OR of:
	//           FDS_RDONLY - This transaction will not perform any write operations.
	//           FDS_NOSYNC - Don't flush system buffers to disk when committing.
	//           FDS_NOMETASYNC - Flush system buffers but omit metadata flush.
	//   txn - Address where the new transaction handle will be stored (output)
	// Returns: 0 on success, non-zero on failure. Possible errors:
	//   FDS_PANIC - a fatal error occurred earlier and the database must be shut down.
	//   FDS_MAP_RESIZED - another process wrote data beyond this db's mapsize.
	//                     See db_set_mapsize().
	//   FDS_READERS_FULL - read-only transaction requested and reader lock table is full.
	//                      See db_set_max_readers().
	//   ENOMEM - out of memory.
	int txn_begin(db_handle& env, internal::txn *parent, unsigned int flags, txn_handle& txn);
}

// Purpose: Non-owning handle wrapper for txn pointers.
// Public:
//   Provides member function interface for transaction operations.
//   Does not manage transaction lifetime - use txn_begin/txn_commit/txn_abort for that.
//   Can be copied freely, compared, and tested for validity.
class txn_handle {
	internal::txn* ptr_ = nullptr;

	// Private constructor - only internal implementation can create handles
	explicit txn_handle(internal::txn* p) : ptr_(p) {}

	friend struct internal::txn;
	friend class cursor_handle;
	friend int internal::txn_begin(db_handle& env, internal::txn *parent, unsigned int flags, txn_handle& txn);
	friend int txn_begin(db_handle& env, txn_handle* parent, unsigned int flags, txn_handle& txn);

	// Friend declarations for freestanding functions that need raw txn* access
	friend int internal::table_open(internal::txn *txn, const char *name, unsigned int flags, tid *dbi);
	friend int internal::table_stat(internal::txn *txn, tid dbi, stat *stat);
	friend int internal::table_flags(internal::txn *txn, tid dbi, unsigned int *flags);
	friend int internal::table_drop(internal::txn *txn, tid dbi, int del);
	friend int internal::set_compare(internal::txn *txn, tid dbi, cmp_func *cmp);
	friend int internal::set_dupsort(internal::txn *txn, tid dbi, cmp_func *cmp);
	friend int internal::set_relfunc(internal::txn *txn, tid dbi, rel_func *rel);
	friend int internal::set_relctx(internal::txn *txn, tid dbi, void *ctx);
	friend int internal::get(internal::txn *txn, tid dbi, val *key, val *data);
	friend int internal::put(internal::txn *txn, tid dbi, val *key, val *data, unsigned int flags);
	friend int internal::del(internal::txn *txn, tid dbi, val *key, val *data);
	friend int internal::cmp(internal::txn *txn, tid dbi, const val *a, const val *b);
	friend int internal::dcmp(internal::txn *txn, tid dbi, const val *a, const val *b);

	// Friend declarations for convenience overload functions that need ptr_ access
	friend int set_compare(txn_handle& txn, tid dbi, cmp_func *cmp);
	friend int set_dupsort(txn_handle& txn, tid dbi, cmp_func *cmp);
	friend int set_relfunc(txn_handle& txn, tid dbi, rel_func *rel);
	friend int set_relctx(txn_handle& txn, tid dbi, void *ctx);
	friend int table_open(txn_handle& txn, const char *name, unsigned int flags, tid *dbi);
	friend int table_stat(txn_handle& txn, tid dbi, stat *stat);
	friend int table_flags(txn_handle& txn, tid dbi, unsigned int *flags);
	friend int table_drop(txn_handle& txn, tid dbi, int del);
	friend int get(txn_handle& txn, tid dbi, val *key, val *data);
	friend int put(txn_handle& txn, tid dbi, val *key, val *data, unsigned int flags);
	friend int del(txn_handle& txn, tid dbi, val *key, val *data);
	friend int cmp(txn_handle& txn, tid dbi, const val *a, const val *b);
	friend int dcmp(txn_handle& txn, tid dbi, const val *a, const val *b);

private:
	// Private accessor for friend functions - replaces public internal_ptr()
	[[nodiscard]] internal::txn* internal_ptr_() const { return ptr_; }

public:
	// Default constructor creates null handle
	txn_handle() = default;

	// Copy constructor and assignment
	txn_handle(const txn_handle&) = default;
	txn_handle& operator=(const txn_handle&) = default;

	// Transaction operations
	int commit();
	void abort();
	void reset();
	int renew();
	db_handle get_db();
	size_t get_id();

	// Table operations
	int table_open(const char *name, unsigned int flags, tid *dbi);
	int table_stat(tid dbi, stat *stat);
	int table_flags(tid dbi, unsigned int *flags);
	int table_drop(tid dbi, int del);

	// Data operations
	int get(tid dbi, val *key, val *data);
	int put(tid dbi, val *key, val *data, unsigned int flags);
	int del(tid dbi, val *key, val *data);

	// Cursor operations
	int cursor_open(tid dbi, cursor_handle& cursor);

	// Comparison operations
	int cmp(tid dbi, const val *a, const val *b);
	int dcmp(tid dbi, const val *a, const val *b);

	// Comparison operators
	bool operator==(const txn_handle& other) const { return ptr_ == other.ptr_; }
	bool operator!=(const txn_handle& other) const { return ptr_ != other.ptr_; }
	bool operator<(const txn_handle& other) const { return ptr_ < other.ptr_; }
	bool operator<=(const txn_handle& other) const { return ptr_ <= other.ptr_; }
	bool operator>(const txn_handle& other) const { return ptr_ > other.ptr_; }
	bool operator>=(const txn_handle& other) const { return ptr_ >= other.ptr_; }

	// Test for validity
	explicit operator bool() const { return ptr_ != nullptr; }
};

// Convenience overload for txn_begin that accepts txn_handle* for parent parameter
// Defined here after txn_handle class is complete so ptr_ is accessible via friendship
inline int txn_begin(db_handle& env, txn_handle* parent, unsigned int flags, txn_handle& txn) {
	return internal::txn_begin(env, parent ? parent->ptr_ : static_cast<internal::txn*>(nullptr), flags, txn);
}

// Overload for nullptr to resolve ambiguity between txn* and txn_handle* overloads
inline int txn_begin(db_handle& env, std::nullptr_t, unsigned int flags, txn_handle& txn) {
	return internal::txn_begin(env, static_cast<internal::txn*>(nullptr), flags, txn);
}

// Convenience overloads that accept txn_handle& instead of txn*
// Defined here after txn_handle class is complete so ptr_ is accessible via friendship
inline int set_compare(txn_handle& txn, tid dbi, cmp_func *cmp) {
	return internal::set_compare(txn.ptr_, dbi, cmp);
}

inline int set_dupsort(txn_handle& txn, tid dbi, cmp_func *cmp) {
	return internal::set_dupsort(txn.ptr_, dbi, cmp);
}

inline int set_relfunc(txn_handle& txn, tid dbi, rel_func *rel) {
	return internal::set_relfunc(txn.ptr_, dbi, rel);
}

inline int set_relctx(txn_handle& txn, tid dbi, void *ctx) {
	return internal::set_relctx(txn.ptr_, dbi, ctx);
}

inline int table_open(txn_handle& txn, const char *name, unsigned int flags, tid *dbi) {
	return internal::table_open(txn.ptr_, name, flags, dbi);
}

inline int table_stat(txn_handle& txn, tid dbi, stat *stat) {
	return internal::table_stat(txn.ptr_, dbi, stat);
}

inline int table_flags(txn_handle& txn, tid dbi, unsigned int *flags) {
	return internal::table_flags(txn.ptr_, dbi, flags);
}

inline int table_drop(txn_handle& txn, tid dbi, int del) {
	return internal::table_drop(txn.ptr_, dbi, del);
}

// Purpose: Create a cursor handle for navigating table data.
// Public:
//   A cursor is associated with a specific transaction and table. It cannot be
//   used when its table handle is closed, nor when its transaction has ended
//   (except with cursor_renew()). It can be discarded with cursor_close().
//
//   Write-transaction cursors can be closed before transaction ends, or will be
//   closed automatically when the transaction ends. Read-only transaction cursors
//   must be closed explicitly (before or after transaction ends), and can be
//   reused with cursor_renew() before finally closing.
//
//   Note: Earlier documentation incorrectly stated all cursors were closed when
//   their transaction committed or aborted.
//
//   Parameters:
//     txn    - A transaction handle returned by txn_begin()
//     dbi    - A table handle returned by table_open()
//     cursor - Address where the new cursor handle will be stored
//   Returns: 0 on success, non-zero on failure
//     EINVAL - An invalid parameter was specified

// Purpose: Non-owning handle wrapper for cursor pointers.
// Public:
//   Provides member function interface for cursor operations.
//   Does not manage cursor lifetime - use cursor_open/cursor_close for that.
//   Can be copied freely, compared, and tested for validity.
class cursor_handle {
	internal::cursor* ptr_ = nullptr;

	// Private constructor - only internal implementation can create handles
	explicit cursor_handle(internal::cursor* p) : ptr_(p) {}

	friend struct internal::cursor;
	friend int txn_handle::cursor_open(tid dbi, cursor_handle& cursor);

	int renew(internal::txn* t);

public:
	// Default constructor creates null handle
	cursor_handle() = default;

	// Copy constructor and assignment
	cursor_handle(const cursor_handle&) = default;
	cursor_handle& operator=(const cursor_handle&) = default;

	// Cursor operations
	int get(val* key, val* data, CursorOp op);
	int put(val* key, val* data, unsigned int flags);
	int del(unsigned int flags);
	int count(size_t* countp);
#ifdef _WIN32
#pragma push_macro("close")
#undef close
#endif
	void close();
#ifdef _WIN32
#pragma pop_macro("close")
#endif
	// Convenience overload that accepts txn_handle&
	int renew(txn_handle& t) { return renew(t.ptr_); }
	txn_handle get_txn();
	tid get_tid();

	// Comparison operators
	bool operator==(const cursor_handle& other) const { return ptr_ == other.ptr_; }
	bool operator!=(const cursor_handle& other) const { return ptr_ != other.ptr_; }
	bool operator<(const cursor_handle& other) const { return ptr_ < other.ptr_; }
	bool operator<=(const cursor_handle& other) const { return ptr_ <= other.ptr_; }
	bool operator>(const cursor_handle& other) const { return ptr_ > other.ptr_; }
	bool operator>=(const cursor_handle& other) const { return ptr_ >= other.ptr_; }

	// Test for validity
	explicit operator bool() const { return ptr_ != nullptr; }
};

// Purpose: Non-owning handle wrapper for db pointers.
// Public:
//   Provides member function interface for database operations.
//   Does not manage database lifetime - use db_create/close for that.
//   Can be copied freely, compared, and tested for validity.
class db_handle {
	internal::db* ptr_ = nullptr;

	// Private constructor - only internal implementation can create handles
	explicit db_handle(internal::db* p) : ptr_(p) {}

	friend struct internal::db;
	friend class txn_handle;
	friend int db_create(db_handle& env);
	friend int reader_list(db_handle& env, msg_func *func, void *ctx);
	friend int reader_check(db_handle& env, int *dead);
	friend int internal::txn_begin(db_handle& env, internal::txn *parent, unsigned int flags, txn_handle& ret);
	friend void table_close(db_handle& env, tid dbi);
	friend void internal::assert_fail(internal::db*, const char*, const char*, const char*, int);

private:
	// Private accessor for friend functions - replaces public internal_ptr()
	[[nodiscard]] internal::db* internal_ptr_() const { return ptr_; }

public:
	// Default constructor creates null handle
	db_handle() = default;

	// Copy constructor and assignment
	db_handle(const db_handle&) = default;
	db_handle& operator=(const db_handle&) = default;

	// Database operations
	int open(const char *path, unsigned int flags, mode_t mode);
	void close();
	int sync(int force);
	int copy(const char *path);
	int copyfd(filehandle_t fd);
	int copy2(const char *path, unsigned int flags);
	int copyfd2(filehandle_t fd, unsigned int flags);
	int stat(fds::stat *stat);
	int info(dbinfo *stat);
	int set_flags(unsigned int flags, int onoff);
	int get_flags(unsigned int *flags);
	int get_path(const char **path);
	int get_fd(filehandle_t *fd);
	int set_mapsize(size_t size);
	int set_max_readers(unsigned int readers);
	int get_max_readers(unsigned int *readers);
	int set_max_tables(tid dbs);
	int get_max_keysize();
	int set_userctx(void *ctx);
	void *get_userctx();
	int set_assert(assert_func *func);
	int reader_list(msg_func *func, void *ctx);
	int reader_check(int *dead);
	void table_close(tid dbi);

	// Comparison operators
	bool operator==(const db_handle& other) const { return ptr_ == other.ptr_; }
	bool operator!=(const db_handle& other) const { return ptr_ != other.ptr_; }
	bool operator<(const db_handle& other) const { return ptr_ < other.ptr_; }
	bool operator<=(const db_handle& other) const { return ptr_ <= other.ptr_; }
	bool operator>(const db_handle& other) const { return ptr_ > other.ptr_; }
	bool operator>=(const db_handle& other) const { return ptr_ >= other.ptr_; }

	// Test for validity
	explicit operator bool() const { return ptr_ != nullptr; }
};

// Convenience overloads for txn_handle - defined here after txn* versions are declared
inline int get(txn_handle& txn, tid dbi, val *key, val *data) {
	return internal::get(txn.ptr_, dbi, key, data);
}

inline int put(txn_handle& txn, tid dbi, val *key, val *data, unsigned int flags) {
	return internal::put(txn.ptr_, dbi, key, data, flags);
}

inline int del(txn_handle& txn, tid dbi, val *key, val *data) {
	return internal::del(txn.ptr_, dbi, key, data);
}

inline int cmp(txn_handle& txn, tid dbi, const val *a, const val *b) {
	return internal::cmp(txn.ptr_, dbi, a, b);
}

inline int dcmp(txn_handle& txn, tid dbi, const val *a, const val *b) {
	return internal::dcmp(txn.ptr_, dbi, a, b);
}

// Purpose: Dump the entries in the reader lock table.
// Public:
//   Parameters:
//     env  - A database handle returned by db_create()
//     func - A msg_func callback function
//     ctx  - Anything the message function needs
//   Returns: < 0 on failure, >= 0 on success
int	reader_list(db_handle& env, msg_func *func, void *ctx);

// Purpose: Check for stale entries in the reader lock table.
// Public:
//   Parameters:
//     env  - A database handle returned by db_create()
//     dead - Address where the number of stale slots cleared will be stored
//   Returns: 0 on success, non-zero on failure
int	reader_check(db_handle& env, int *dead);

} // namespace fds

namespace fds {
// =============================================================================
// C++ Type-Safe Flag Enums
// =============================================================================
// Type-safe enum classes for FDS flags with bitwise operator support.

// Database flags as type-safe enum class. Use bitwise operators to combine flags.
enum class DbFlags : unsigned int {
	None         = 0,
	FixedMap     = 0x01,       // mmap at a fixed address (experimental)
	NoSubDir     = 0x4000,     // no database directory
	NoSync       = 0x10000,    // don't fsync after commit
	RdOnly       = 0x20000,    // read only
	NoMetaSync   = 0x40000,    // don't fsync metapage after commit
	WriteMap     = 0x80000,    // use writable mmap
	MapAsync     = 0x100000,   // use asynchronous msync when WriteMap is used
	NoTls        = 0x200000,   // tie reader locktable slots to txn_handle objects instead of threads
	NoLock       = 0x400000,   // don't do any locking, caller must manage their own locks
	NoRdAhead    = 0x800000,   // don't do readahead (no effect on Windows)
	NoMemInit    = 0x1000000,  // don't initialize malloc'd memory before writing to datafile
	PrevSnapshot = 0x2000000   // use the previous snapshot rather than the latest one
};

constexpr DbFlags operator|(DbFlags a, DbFlags b) noexcept {
	return static_cast<DbFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr DbFlags operator&(DbFlags a, DbFlags b) noexcept {
	return static_cast<DbFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr DbFlags operator^(DbFlags a, DbFlags b) noexcept {
	return static_cast<DbFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr DbFlags operator~(DbFlags a) noexcept {
	return static_cast<DbFlags>(~static_cast<unsigned>(a));
}
constexpr DbFlags& operator|=(DbFlags& a, DbFlags b) noexcept {
	return a = a | b;
}
constexpr DbFlags& operator&=(DbFlags& a, DbFlags b) noexcept {
	return a = a & b;
}
constexpr DbFlags& operator^=(DbFlags& a, DbFlags b) noexcept {
	return a = a ^ b;
}

// Table open flags as type-safe enum class. Use bitwise operators to combine flags.
enum class TableFlags : unsigned int {
	None       = 0,
	ReverseKey = 0x02,    // use reverse string keys
	DupSort    = 0x04,    // use sorted duplicates
	IntegerKey = 0x08,    // numeric keys in native byte order
	DupFixed   = 0x10,    // with DupSort, sorted dup items have fixed size
	IntegerDup = 0x20,    // with DupSort, dups are IntegerKey-style integers
	ReverseDup = 0x40,    // with DupSort, use reverse string dups
	Create     = 0x40000  // create table if not already existing
};

constexpr TableFlags operator|(TableFlags a, TableFlags b) noexcept {
	return static_cast<TableFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr TableFlags operator&(TableFlags a, TableFlags b) noexcept {
	return static_cast<TableFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr TableFlags operator^(TableFlags a, TableFlags b) noexcept {
	return static_cast<TableFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr TableFlags operator~(TableFlags a) noexcept {
	return static_cast<TableFlags>(~static_cast<unsigned>(a));
}
constexpr TableFlags& operator|=(TableFlags& a, TableFlags b) noexcept {
	return a = a | b;
}
constexpr TableFlags& operator&=(TableFlags& a, TableFlags b) noexcept {
	return a = a & b;
}
constexpr TableFlags& operator^=(TableFlags& a, TableFlags b) noexcept {
	return a = a ^ b;
}

// Write flags as type-safe enum class. Use bitwise operators to combine flags.
enum class WriteFlags : unsigned int {
	None        = 0,
	NoOverwrite = 0x10,    // For put: Don't write if the key already exists
	NoDupData   = 0x20,    // For put: don't write if key/data pair exists; For del: remove all dups
	Current     = 0x40,    // For cursor_put: overwrite the current key/data pair
	NoSpill     = 0x8000,  // Internal: Don't spill pages to disk if txn is getting full
	Reserve     = 0x10000, // For put: Just reserve space for data, don't copy it
	Append      = 0x20000, // Data is being appended, don't split full pages
	AppendDup   = 0x40000, // Duplicate data is being appended, don't split full pages
	Multiple    = 0x80000  // Store multiple data items in one call. Only for DupFixed
};

constexpr WriteFlags operator|(WriteFlags a, WriteFlags b) noexcept {
	return static_cast<WriteFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr WriteFlags operator&(WriteFlags a, WriteFlags b) noexcept {
	return static_cast<WriteFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr WriteFlags operator^(WriteFlags a, WriteFlags b) noexcept {
	return static_cast<WriteFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr WriteFlags operator~(WriteFlags a) noexcept {
	return static_cast<WriteFlags>(~static_cast<unsigned>(a));
}
constexpr WriteFlags& operator|=(WriteFlags& a, WriteFlags b) noexcept {
	return a = a | b;
}
constexpr WriteFlags& operator&=(WriteFlags& a, WriteFlags b) noexcept {
	return a = a & b;
}
constexpr WriteFlags& operator^=(WriteFlags& a, WriteFlags b) noexcept {
	return a = a ^ b;
}

// Copy flags as type-safe enum class. Use bitwise operators to combine flags.
enum class CopyFlags : unsigned int {
	None    = 0,
	Compact = 0x01  // Compacting copy: Omit free space from copy, and renumber all pages sequentially
};

constexpr CopyFlags operator|(CopyFlags a, CopyFlags b) noexcept {
	return static_cast<CopyFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr CopyFlags operator&(CopyFlags a, CopyFlags b) noexcept {
	return static_cast<CopyFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr CopyFlags operator^(CopyFlags a, CopyFlags b) noexcept {
	return static_cast<CopyFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr CopyFlags operator~(CopyFlags a) noexcept {
	return static_cast<CopyFlags>(~static_cast<unsigned>(a));
}
constexpr CopyFlags& operator|=(CopyFlags& a, CopyFlags b) noexcept {
	return a = a | b;
}
constexpr CopyFlags& operator&=(CopyFlags& a, CopyFlags b) noexcept {
	return a = a & b;
}
constexpr CopyFlags& operator^=(CopyFlags& a, CopyFlags b) noexcept {
	return a = a ^ b;
}

} // namespace fds

// On Windows, <io.h> defines 'close' as a macro (mapping to _close).
// This conflicts with cursor_handle::close() calls in user code.
// We undef it here so user code that includes fds.h can call cursor.close().
// Note: This must be at the END of fds.h, after all internal headers that
// might include <io.h> have been processed.
#ifdef _WIN32
#ifdef close
#undef close
#endif
#endif

#endif /* _FDS_H_ */
