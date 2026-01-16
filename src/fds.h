// =============================================================================
// File: fds.h
// Purpose: Lightning memory-mapped database library (public API)
// =============================================================================
//
// INTRODUCTION
// -----------------------------------------------------------------------------
// LMDB is a Btree-based database management library modeled loosely on the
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
// transaction logs or append-only data writes, LMDB requires no maintenance
// during operation. Both write-ahead loggers and append-only databases require
// periodic checkpointing and/or compaction of their log or database files
// otherwise they grow without bound. LMDB tracks free pages within the database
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
//   Fix: Check for stale readers periodically using fds_reader_check() or the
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
//   flag described under fds_db_open().
//
// - LMDB may reserve considerable unused memory address space and file size for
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
// - Use an FDS_db* in the process which opened it, not after fork().
//
// - Do not have an LMDB database open twice in the same process at the same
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
// - Do not use LMDB databases on remote filesystems, even between processes on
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

#include <sys/types.h>
#include <inttypes.h>
#include <limits.h>

#ifdef __cplusplus
// Forward declarations at global scope - these structs are defined in internal headers
// (env.h, txn.h, cursor.h). Declaring them here before namespace fds ensures that
// typedefs inside namespace fds refer to the global struct types.
struct FDS_db;
struct FDS_txn;
struct FDS_cursor;

namespace fds {
extern "C" {
#endif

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
// OpenLDAP Lightning Memory-Mapped Database Manager

// --- Version Macros ---

// Library major version
#define FDS_VERSION_MAJOR	0
// Library minor version
#define FDS_VERSION_MINOR	9
// Library patch version
#define FDS_VERSION_PATCH	70
// The release date of this library version
#define FDS_VERSION_DATE	"December 19, 2015"

#ifdef __cplusplus
// Library major version (constexpr)
constexpr int FDS_VERSION_MAJOR_VAL = FDS_VERSION_MAJOR;
// Library minor version (constexpr)
constexpr int FDS_VERSION_MINOR_VAL = FDS_VERSION_MINOR;
// Library patch version (constexpr)
constexpr int FDS_VERSION_PATCH_VAL = FDS_VERSION_PATCH;
// The release date of this library version (constexpr)
constexpr const char* FDS_VERSION_DATE_VAL = FDS_VERSION_DATE;
#endif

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

// Opaque structure for a database.
//
// A database supports multiple tables, all residing in the same
// shared-memory map.
typedef struct FDS_db db;

// Opaque structure for a transaction handle.
//
// All database operations require a transaction handle. Transactions may be
// read-only or read-write.
typedef struct FDS_txn txn;

// A handle for an individual table in the database.
typedef unsigned int	tid;

// Opaque structure for navigating through a database
typedef struct FDS_cursor cursor;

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

// --- Database Flags ---

// mmap at a fixed address (experimental)
#define FDS_FIXEDMAP	0x01
// no database directory
#define FDS_NOSUBDIR	0x4000
// don't fsync after commit
#define FDS_NOSYNC		0x10000
// read only
#define FDS_RDONLY		0x20000
// don't fsync metapage after commit
#define FDS_NOMETASYNC		0x40000
// use writable mmap
#define FDS_WRITEMAP		0x80000
// use asynchronous msync when FDS_WRITEMAP is used
#define FDS_MAPASYNC		0x100000
// tie reader locktable slots to FDS_txn objects instead of to threads
#define FDS_NOTLS		0x200000
// don't do any locking, caller must manage their own locks
#define FDS_NOLOCK		0x400000
// don't do readahead (no effect on Windows)
#define FDS_NORDAHEAD	0x800000
// don't initialize malloc'd memory before writing to datafile
#define FDS_NOMEMINIT	0x1000000
// use the previous snapshot rather than the latest one
#define FDS_PREVSNAPSHOT	0x2000000

// --- Table Open Flags ---

// use reverse string keys
#define FDS_REVERSEKEY	0x02
// use sorted duplicates
#define FDS_DUPSORT		0x04
// numeric keys in native byte order, either unsigned int or fds_size_t.
// (lmdb expects 32-bit int <= size_t <= 32/64-bit fds_size_t.)
// The keys must all be of the same size.
#define FDS_INTEGERKEY	0x08
// with FDS_DUPSORT, sorted dup items have fixed size
#define FDS_DUPFIXED	0x10
// with FDS_DUPSORT, dups are FDS_INTEGERKEY-style integers
#define FDS_INTEGERDUP	0x20
// with FDS_DUPSORT, use reverse string dups
#define FDS_REVERSEDUP	0x40
// create DB if not already existing
#define FDS_CREATE		0x40000

// --- Write Flags ---

// For put: Don't write if the key already exists.
#define FDS_NOOVERWRITE	0x10
// Only for FDS_DUPSORT
// For put: don't write if the key and data pair already exist.
// For fds_cursor_del: remove all duplicate data items.
#define FDS_NODUPDATA	0x20
// For fds_cursor_put: overwrite the current key/data pair
#define FDS_CURRENT	0x40
// For put: Just reserve space for data, don't copy it. Return a
// pointer to the reserved space.
#define FDS_RESERVE	0x10000
// Data is being appended, don't split full pages.
#define FDS_APPEND	0x20000
// Duplicate data is being appended, don't split full pages.
#define FDS_APPENDDUP	0x40000
// Store multiple data items in one call. Only for FDS_DUPFIXED.
#define FDS_MULTIPLE	0x80000

// --- Copy Flags ---

// Compacting copy: Omit free space from copy, and renumber all
// pages sequentially.
#define FDS_CP_COMPACT	0x01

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

#ifdef __cplusplus
// Strongly-typed error codes for LMDB operations
enum class error : int {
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
	// File is not a valid LMDB file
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
constexpr error FDS_LAST_ERRCODE_VAL = error::Problem;
#endif /* __cplusplus */

// Backward-compatible macro aliases

// Successful result
#define FDS_SUCCESS	 0
// key/data pair already exists
#define FDS_KEYEXIST	(-30799)
// key/data pair not found (EOF)
#define FDS_NOTFOUND	(-30798)
// Requested page not found - this usually indicates corruption
#define FDS_PAGE_NOTFOUND	(-30797)
// Located page was wrong type
#define FDS_CORRUPTED	(-30796)
// Update of meta page failed or database had fatal error
#define FDS_PANIC		(-30795)
// Database version mismatch
#define FDS_VERSION_MISMATCH	(-30794)
// File is not a valid LMDB file
#define FDS_INVALID	(-30793)
// Database mapsize reached
#define FDS_MAP_FULL	(-30792)
// Database max tables reached
#define FDS_DBS_FULL	(-30791)
// Database maxreaders reached
#define FDS_READERS_FULL	(-30790)
// Too many TLS keys in use - Windows only
#define FDS_TLS_FULL	(-30789)
// Txn has too many dirty pages
#define FDS_TXN_FULL	(-30788)
// Cursor stack too deep - internal error
#define FDS_CURSOR_FULL	(-30787)
// Page has not enough space - internal error
#define FDS_PAGE_FULL	(-30786)
// Database contents grew beyond database mapsize
#define FDS_MAP_RESIZED	(-30785)
// Operation and DB incompatible, or DB type changed. This can mean:
// - The operation expects an FDS_DUPSORT / FDS_DUPFIXED database.
// - Opening a named DB when the unnamed DB has FDS_DUPSORT / FDS_INTEGERKEY.
// - Accessing a data record as a database, or vice versa.
// - The database was dropped and recreated with different flags.
#define FDS_INCOMPATIBLE	(-30784)
// Invalid reuse of reader locktable slot
#define FDS_BAD_RSLOT		(-30783)
// Transaction must abort, has a child, or is invalid
#define FDS_BAD_TXN			(-30782)
// Unsupported size of key/DB name/data, or wrong DUPFIXED size
#define FDS_BAD_VALSIZE		(-30781)
// The specified DBI was changed unexpectedly
#define FDS_BAD_DBI		(-30780)
// Unexpected problem - txn should abort
#define FDS_PROBLEM		(-30779)
// The last defined error code
#define FDS_LAST_ERRCODE	FDS_PROBLEM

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

// Return statistics about the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   stat - The address of a stat structure where the statistics will be copied (output)
int  db_stat(db *env, stat *stat);

// Return information about the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   stat - The address of a dbinfo structure where the information will be copied (output)
int  db_info(db *env, dbinfo *stat);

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

// Get database flags.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   flags - The address of an integer to store the flags (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_flags(db *env, unsigned int *flags);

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

// Get the maximum number of threads/reader slots for the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   readers - Address of an integer to store the number of readers (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_max_readers(db *env, unsigned int *readers);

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

// Get the maximum size of keys and FDS_DUPSORT data we can write.
//
// Depends on the compile-time constant FDS_MAXKEYSIZE. Default 511.
// See fds::val documentation.
//
// Params:
//   env - A database handle returned by fds_db_create()
// Returns: The maximum size of a key we can write
int  db_get_max_keysize(db *env);

// Set application information associated with the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   ctx - An arbitrary pointer for whatever the application needs.
// Returns: A non-zero error value on failure and 0 on success.
int  db_set_userctx(db *env, void *ctx);

// Get the application information associated with the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
// Returns: The pointer set by fds_db_set_userctx().
void *db_get_userctx(db *env);

// A callback function for most assert() failures, called before printing
// the message and aborting.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   msg - The assertion message, not including newline.
typedef void assert_func(db *env, const char *msg);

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

// Purpose: Create a transaction for use with the database.
// Public: A transaction and its cursors must only be used by a single thread,
//   and a thread may only have a single transaction at a time (unless FDS_NOTLS
//   is in use for read-only transactions). Cursors may not span transactions.
//   The transaction handle may be discarded using txn_abort() or txn_commit().
// Internal: Acquires reader lock slot for read-only txns; nested txns share parent's lock.
//
// Params:
//   env - A database handle returned by fds_db_create()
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
//                     See fds_db_set_mapsize().
//   FDS_READERS_FULL - read-only transaction requested and reader lock table is full.
//                      See fds_db_set_max_readers().
//   ENOMEM - out of memory.
int  txn_begin(db *env, txn *parent, unsigned int flags, txn **txn);

// Purpose: Returns the transaction's database handle.
// Public: Returns the db associated with this transaction.
// Internal: Simple accessor to txn->mt_env field.
//
// Params:
//   txn - A transaction handle returned by txn_begin()
// Returns: The database handle for this transaction.
db *txn_db(txn *txn);

// Purpose: Return the transaction's ID.
// Public: For read-only transactions, this corresponds to the snapshot being read;
//   concurrent readers will frequently have the same transaction ID. For write
//   transactions, this is the commit ID that will be assigned if the transaction commits.
// Internal: Returns txn->mt_txnid; value is only meaningful for active transactions.
//
// Params:
//   txn - A transaction handle returned by txn_begin()
// Returns: A transaction ID, valid if input is an active transaction.
size_t txn_id(txn *txn);

// Purpose: Commit all the operations of a transaction into the database.
// Public: The transaction handle is freed. It and its cursors must not be used
//   again after this call, except with cursor_renew(). Note: only write transactions
//   free cursors; read-only transaction cursors can be renewed.
// Internal: Flushes dirty pages, updates meta page, releases locks, frees txn resources.
//
// Params:
//   txn - A transaction handle returned by txn_begin()
// Returns: 0 on success, non-zero on failure. Possible errors:
//   EINVAL - an invalid parameter was specified.
//   ENOSPC - no more disk space.
//   EIO - a low-level I/O error occurred while writing.
//   ENOMEM - out of memory.
int  txn_commit(txn *txn);

// Purpose: Abandon all operations of the transaction instead of saving them.
// Public: The transaction handle is freed. It and its cursors must not be used
//   again after this call, except with cursor_renew(). Note: only write transactions
//   free cursors; read-only transaction cursors can be renewed.
// Internal: Discards dirty pages, releases locks, frees txn resources without writing.
//
// Params:
//   txn - A transaction handle returned by txn_begin()
void txn_abort(txn *txn);

// Purpose: Reset a read-only transaction.
// Public: Aborts the transaction like txn_abort(), but keeps the handle for reuse
//   via txn_renew(). This saves allocation overhead for repeated read-only transactions,
//   and locking overhead if FDS_NOTLS is in use. Cursors opened within the transaction
//   must not be used again after this call, except with cursor_renew().
//   Use txn_abort() to fully discard the handle and free its lock table slot.
// Internal: Reader table lock is released, but slot stays tied to thread or txn object.
//   Reader locks keep old page versions allocated, preventing reuse by writers, so
//   database may grow faster under heavy load if readers hold old snapshots.
//
// Params:
//   txn - A transaction handle returned by txn_begin()
void txn_reset(txn *txn);

// Purpose: Renew a read-only transaction.
// Public: Acquires a new reader lock for a transaction handle that was released by
//   txn_reset(). Must be called before a reset transaction may be used again.
// Internal: Re-acquires reader slot (may be same slot if FDS_NOTLS) and updates txnid.
//
// Params:
//   txn - A transaction handle returned by txn_begin()
// Returns: 0 on success, non-zero on failure. Possible errors:
//   FDS_PANIC - a fatal error occurred earlier and the database must be shut down.
//   EINVAL - an invalid parameter was specified.
int  txn_renew(txn *txn);

// Compat with version <= 0.9.4, avoid clash with libmdb from MDB Tools project
#define mdb_open(txn,name,flags,dbi)	fds_table_open(txn,name,flags,dbi)
// Compat with version <= 0.9.4, avoid clash with libmdb from MDB Tools project
#define mdb_close(env,dbi)				fds_table_close(env,dbi)

// Purpose: Open a table in the database.
// Public:
//   A table handle denotes the name and parameters of a table, independently of
//   whether such a table exists. The table handle may be discarded by calling
//   fds_table_close(). The old table handle is returned if the table was already open.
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
//   To use named tables (with name != NULL), fds_db_set_max_tables() must be called
//   before opening the database. Table names are keys in the unnamed table, and may
//   be read but not written.
//
//   Parameters:
//     txn   - A transaction handle returned by fds_txn_begin()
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
//     dbi   - Address where the new FDS_tid handle will be stored
//
//   Returns: 0 on success, non-zero on failure
//     FDS_NOTFOUND - The specified table doesn't exist and FDS_CREATE was not specified
//     FDS_DBS_FULL - Too many tables have been opened (see fds_db_set_max_tables())
int  table_open(txn *txn, const char *name, unsigned int flags, tid *dbi);

// Purpose: Retrieve statistics for a table.
// Public:
//   Parameters:
//     txn  - A transaction handle returned by fds_txn_begin()
//     dbi  - A table handle returned by fds_table_open()
//     stat - Address of an FDS_stat structure where the statistics will be copied
//   Returns: 0 on success, non-zero on failure
//     EINVAL - An invalid parameter was specified
int  table_stat(txn *txn, tid dbi, stat *stat);

// Purpose: Retrieve the flags for a table handle.
// Public:
//   Parameters:
//     txn   - A transaction handle returned by fds_txn_begin()
//     dbi   - A table handle returned by fds_table_open()
//     flags - Address where the flags will be returned
//   Returns: 0 on success, non-zero on failure
int table_flags(txn *txn, tid dbi, unsigned int *flags);

// Purpose: Close a table handle. Normally unnecessary. Use with care.
// Public:
//   This call is not mutex protected. Handles should only be closed by a single
//   thread, and only if no other threads are going to reference the table handle
//   or one of its cursors any further. Do not close a handle if an existing
//   transaction has modified its table. Doing so can cause misbehavior from
//   database corruption to errors like FDS_BAD_VALSIZE (since the table name is gone).
//
//   Closing a table handle is not necessary, but lets fds_table_open() reuse the
//   handle value. Usually it's better to set a bigger fds_db_set_max_tables(),
//   unless that value would be large.
//
//   Parameters:
//     env - A database handle returned by fds_db_create()
//     dbi - A table handle returned by fds_table_open()
void table_close(db *env, tid dbi);

// Purpose: Empty or delete+close a table.
// Public:
//   See fds_table_close() for restrictions about closing the table handle.
//   Parameters:
//     txn - A transaction handle returned by fds_txn_begin()
//     dbi - A table handle returned by fds_table_open()
//     del - 0 to empty the table, 1 to delete it from the database and close the handle
//   Returns: 0 on success, non-zero on failure
int  table_drop(txn *txn, tid dbi, int del);

// Purpose: Set a custom key comparison function for a table.
// Public:
//   The comparison function is called whenever it is necessary to compare a key
//   specified by the application with a key currently stored in the table. If no
//   comparison function is specified, and no special key flags were specified with
//   fds_table_open(), the keys are compared lexically, with shorter keys collating
//   before longer keys.
//
//   WARNING: This function must be called before any data access functions are used,
//   otherwise data corruption may occur. The same comparison function must be used
//   by every program accessing the table, every time the table is used.
//
//   Parameters:
//     txn - A transaction handle returned by fds_txn_begin()
//     dbi - A table handle returned by fds_table_open()
//     cmp - A FDS_cmp_func function
//   Returns: 0 on success, non-zero on failure
//     EINVAL - An invalid parameter was specified
int  set_compare(txn *txn, tid dbi, cmp_func *cmp);

// Purpose: Set a custom data comparison function for a FDS_DUPSORT table.
// Public:
//   This comparison function is called whenever it is necessary to compare a data
//   item specified by the application with a data item currently stored in the table.
//   This function only takes effect if the table was opened with the FDS_DUPSORT flag.
//   If no comparison function is specified, and no special key flags were specified
//   with fds_table_open(), the data items are compared lexically, with shorter items
//   collating before longer items.
//
//   WARNING: This function must be called before any data access functions are used,
//   otherwise data corruption may occur. The same comparison function must be used
//   by every program accessing the table, every time the table is used.
//
//   Parameters:
//     txn - A transaction handle returned by fds_txn_begin()
//     dbi - A table handle returned by fds_table_open()
//     cmp - A FDS_cmp_func function
//   Returns: 0 on success, non-zero on failure
//     EINVAL - An invalid parameter was specified
int  set_dupsort(txn *txn, tid dbi, cmp_func *cmp);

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
//     txn - A transaction handle returned by fds_txn_begin()
//     dbi - A table handle returned by fds_table_open()
//     rel - A FDS_rel_func function
//   Returns: 0 on success, non-zero on failure
//     EINVAL - An invalid parameter was specified
int  set_relfunc(txn *txn, tid dbi, rel_func *rel);

// Purpose: Set a context pointer for a FDS_FIXEDMAP table's relocation function.
// Public:
//   See fds_set_relfunc and FDS_rel_func for more details.
//   Parameters:
//     txn - A transaction handle returned by fds_txn_begin()
//     dbi - A table handle returned by fds_table_open()
//     ctx - An arbitrary pointer for whatever the application needs. It will be
//           passed to the callback function set by fds_set_relfunc as its relctx
//           parameter whenever the callback is invoked.
//   Returns: 0 on success, non-zero on failure
//     EINVAL - An invalid parameter was specified
int  set_relctx(txn *txn, tid dbi, void *ctx);

// Purpose: Get items from a table.
// Public:
//   This function retrieves key/data pairs from the table. The address and length
//   of the data associated with the specified key are returned in the structure to
//   which data refers. If the table supports duplicate keys (FDS_DUPSORT) then the
//   first data item for the key will be returned. Retrieval of other items requires
//   the use of fds_cursor_get().
//
//   NOTE: The memory pointed to by the returned values is owned by the database.
//   The caller need not dispose of the memory, and may not modify it in any way.
//   For values returned in a read-only transaction any modification attempts will
//   cause a SIGSEGV. Values returned from the database are valid only until a
//   subsequent update operation, or the end of the transaction.
//
//   Parameters:
//     txn  - A transaction handle returned by fds_txn_begin()
//     dbi  - A table handle returned by fds_table_open()
//     key  - The key to search for in the table
//     data - [out] The data corresponding to the key
//   Returns: 0 on success, non-zero on failure
//     FDS_NOTFOUND - The key was not in the table
//     EINVAL       - An invalid parameter was specified
int  get(txn *txn, tid dbi, val *key, val *data);

// Purpose: Store items into a table.
// Public:
//   This function stores key/data pairs in the table. The default behavior is to
//   enter the new key/data pair, replacing any previously existing key if duplicates
//   are disallowed, or adding a duplicate data item if duplicates are allowed (FDS_DUPSORT).
//
//   Parameters:
//     txn   - A transaction handle returned by fds_txn_begin()
//     dbi   - A table handle returned by fds_table_open()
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
//     FDS_MAP_FULL - The database is full (see fds_db_set_mapsize())
//     FDS_TXN_FULL - The transaction has too many dirty pages
//     EACCES       - Attempt to write in a read-only transaction
//     EINVAL       - An invalid parameter was specified
int  put(txn *txn, tid dbi, val *key, val *data,
			    unsigned int flags);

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
//     txn  - A transaction handle returned by fds_txn_begin()
//     dbi  - A table handle returned by fds_table_open()
//     key  - The key to delete from the table
//     data - The data to delete (NULL to delete all duplicates for the key)
//   Returns: 0 on success, non-zero on failure
//     EACCES - Attempt to write in a read-only transaction
//     EINVAL - An invalid parameter was specified
int  del(txn *txn, tid dbi, val *key, val *data);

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
int  cursor_open(txn *txn, tid dbi, cursor **cursor);

// Purpose: Close a cursor handle.
// Public:
//   The cursor handle will be freed and must not be used again after this call.
//   Its transaction must still be live if it is a write-transaction.
//
//   Parameters:
//     cursor - A cursor handle returned by cursor_open()
void cursor_close(cursor *cursor);

// Purpose: Renew a cursor handle for reuse in a new read-only transaction.
// Public:
//   Cursors used only in read-only transactions may be re-used to avoid
//   unnecessary malloc/free overhead. The cursor may be associated with a new
//   read-only transaction while referencing the same table handle it was created
//   with. This may be done whether the previous transaction is live or dead.
//
//   Parameters:
//     txn    - A transaction handle returned by txn_begin()
//     cursor - A cursor handle returned by cursor_open()
//   Returns: 0 on success, non-zero on failure
//     EINVAL - An invalid parameter was specified
int  cursor_renew(txn *txn, cursor *cursor);

// Purpose: Return the cursor's transaction handle.
// Public:
//   Parameters:
//     cursor - A cursor handle returned by cursor_open()
//   Returns: The transaction handle associated with this cursor
txn *cursor_txn(cursor *cursor);

// Purpose: Return the cursor's table handle.
// Public:
//   Parameters:
//     cursor - A cursor handle returned by cursor_open()
//   Returns: The table handle (tid) associated with this cursor
tid cursor_tid(cursor *cursor);

// Purpose: Retrieve key/data pairs by cursor.
// Public:
//   Retrieves key/data pairs from the database. The address and length of the
//   key are returned in the key object (except for SET, where key is unchanged),
//   and the address and length of the data are returned in the data object.
//   See get() for restrictions on using the output values.
//
//   Parameters:
//     cursor - A cursor handle returned by cursor_open()
//     key    - [in,out] The key for a retrieved item
//     data   - [in,out] The data of a retrieved item
//     op     - A cursor operation (CursorOp enum)
//   Returns: 0 on success, non-zero on failure
//     FDS_NOTFOUND - No matching key found
//     EINVAL       - An invalid parameter was specified
int  cursor_get(cursor *cursor, val *key, val *data,
			    CursorOp op);

// Purpose: Store key/data pairs by cursor.
// Public:
//   Stores key/data pairs into the table. The cursor is positioned at the new
//   item, or on failure usually near it.
//
//   Note: Earlier documentation incorrectly said errors would leave the cursor
//   state unchanged.
//
//   Parameters:
//     cursor - A cursor handle returned by cursor_open()
//     key    - The key operated on
//     data   - The data operated on
//     flags  - Options for this operation (0 or bitwise OR of):
//              FDS_CURRENT     - Replace item at current cursor position;
//                                key must match; with FDS_DUPSORT data must sort
//                                to same place. Best when new data is same size.
//              FDS_NODUPDATA   - Enter key/data pair only if it doesn't exist
//                                (requires FDS_DUPSORT, returns FDS_KEYEXIST if exists)
//              FDS_NOOVERWRITE - Enter key/data pair only if key doesn't exist
//                                (returns FDS_KEYEXIST if key exists)
//              FDS_RESERVE     - Reserve space for data but don't copy it; returns
//                                pointer to reserved space (not with FDS_DUPSORT)
//              FDS_APPEND      - Append to end of table for fast bulk loading
//                                (keys must be in order, else FDS_KEYEXIST)
//              FDS_APPENDDUP   - As above, but for sorted dup data
//              FDS_MULTIPLE    - Store multiple contiguous data elements; requires
//                                FDS_DUPFIXED; data is array of two vals: first has
//                                element size and data pointer, second has count
//   Returns: 0 on success, non-zero on failure
//     FDS_MAP_FULL - Database is full (see db_set_mapsize())
//     FDS_TXN_FULL - Transaction has too many dirty pages
//     EACCES       - Attempt to write in a read-only transaction
//     EINVAL       - An invalid parameter was specified
int  cursor_put(cursor *cursor, val *key, val *data,
				unsigned int flags);

// Purpose: Delete the current key/data pair.
// Public:
//   Deletes the key/data pair to which the cursor refers. This does not
//   invalidate the cursor, so operations such as NEXT can still be used.
//   Both NEXT and GET_CURRENT will return the same record after this operation.
//
//   Parameters:
//     cursor - A cursor handle returned by cursor_open()
//     flags  - Options for this operation (0 or):
//              FDS_NODUPDATA - Delete all data items for the current key
//                              (requires table opened with FDS_DUPSORT)
//   Returns: 0 on success, non-zero on failure
//     EACCES - Attempt to write in a read-only transaction
//     EINVAL - An invalid parameter was specified
int  cursor_del(cursor *cursor, unsigned int flags);

// Purpose: Return count of duplicates for current key.
// Public:
//   Only valid on tables that support sorted duplicate data items (FDS_DUPSORT).
//
//   Parameters:
//     cursor - A cursor handle returned by cursor_open()
//     countp - Address where the count will be stored
//   Returns: 0 on success, non-zero on failure
//     EINVAL - Cursor is not initialized, or an invalid parameter was specified
int  cursor_count(cursor *cursor, size_t *countp);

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
int  cmp(txn *txn, tid dbi, const val *a, const val *b);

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
int  dcmp(txn *txn, tid dbi, const val *a, const val *b);

// A callback function type used to print a message from the library.
//   msg - The string to be printed
//   ctx - An arbitrary context pointer for the callback
//   Returns: < 0 on failure, >= 0 on success
typedef int (msg_func)(const char *msg, void *ctx);

// Purpose: Dump the entries in the reader lock table.
// Public:
//   Parameters:
//     env  - A database handle returned by db_create()
//     func - A msg_func callback function
//     ctx  - Anything the message function needs
//   Returns: < 0 on failure, >= 0 on success
int	reader_list(db *env, msg_func *func, void *ctx);

// Purpose: Check for stale entries in the reader lock table.
// Public:
//   Parameters:
//     env  - A database handle returned by db_create()
//     dead - Address where the number of stale slots cleared will be stored
//   Returns: 0 on success, non-zero on failure
int	reader_check(db *env, int *dead);

#ifdef __cplusplus
} // extern "C"
} // namespace fds
#endif

#ifdef __cplusplus
namespace fds {
// =============================================================================
// C++ Type-Safe Flag Enums
// =============================================================================
// Type-safe enum classes for LMDB flags with bitwise operator support.
// These are only available in C++ compilation units.
// Note: These are defined after extern "C" to support being included within
// extern "C" blocks.

// Database flags as type-safe enum class. Use bitwise operators to combine flags.
enum class db_flags : unsigned int {
	None         = 0,
	FixedMap     = 0x01,       // mmap at a fixed address (experimental)
	NoSubDir     = 0x4000,     // no database directory
	NoSync       = 0x10000,    // don't fsync after commit
	RdOnly       = 0x20000,    // read only
	NoMetaSync   = 0x40000,    // don't fsync metapage after commit
	WriteMap     = 0x80000,    // use writable mmap
	MapAsync     = 0x100000,   // use asynchronous msync when WriteMap is used
	NoTls        = 0x200000,   // tie reader locktable slots to fds::txn objects instead of threads
	NoLock       = 0x400000,   // don't do any locking, caller must manage their own locks
	NoRdAhead    = 0x800000,   // don't do readahead (no effect on Windows)
	NoMemInit    = 0x1000000,  // don't initialize malloc'd memory before writing to datafile
	PrevSnapshot = 0x2000000   // use the previous snapshot rather than the latest one
};

constexpr db_flags operator|(db_flags a, db_flags b) noexcept {
	return static_cast<db_flags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr db_flags operator&(db_flags a, db_flags b) noexcept {
	return static_cast<db_flags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr db_flags operator^(db_flags a, db_flags b) noexcept {
	return static_cast<db_flags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr db_flags operator~(db_flags a) noexcept {
	return static_cast<db_flags>(~static_cast<unsigned>(a));
}
constexpr db_flags& operator|=(db_flags& a, db_flags b) noexcept {
	return a = a | b;
}
constexpr db_flags& operator&=(db_flags& a, db_flags b) noexcept {
	return a = a & b;
}
constexpr db_flags& operator^=(db_flags& a, db_flags b) noexcept {
	return a = a ^ b;
}

// Table open flags as type-safe enum class. Use bitwise operators to combine flags.
enum class table_open_flags : unsigned int {
	None       = 0,
	ReverseKey = 0x02,    // use reverse string keys
	DupSort    = 0x04,    // use sorted duplicates
	IntegerKey = 0x08,    // numeric keys in native byte order
	DupFixed   = 0x10,    // with DupSort, sorted dup items have fixed size
	IntegerDup = 0x20,    // with DupSort, dups are IntegerKey-style integers
	ReverseDup = 0x40,    // with DupSort, use reverse string dups
	Create     = 0x40000  // create table if not already existing
};

constexpr table_open_flags operator|(table_open_flags a, table_open_flags b) noexcept {
	return static_cast<table_open_flags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr table_open_flags operator&(table_open_flags a, table_open_flags b) noexcept {
	return static_cast<table_open_flags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr table_open_flags operator^(table_open_flags a, table_open_flags b) noexcept {
	return static_cast<table_open_flags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr table_open_flags operator~(table_open_flags a) noexcept {
	return static_cast<table_open_flags>(~static_cast<unsigned>(a));
}
constexpr table_open_flags& operator|=(table_open_flags& a, table_open_flags b) noexcept {
	return a = a | b;
}
constexpr table_open_flags& operator&=(table_open_flags& a, table_open_flags b) noexcept {
	return a = a & b;
}
constexpr table_open_flags& operator^=(table_open_flags& a, table_open_flags b) noexcept {
	return a = a ^ b;
}

// Write flags as type-safe enum class. Use bitwise operators to combine flags.
enum class write_flags : unsigned int {
	None        = 0,
	NoOverwrite = 0x10,    // For put: Don't write if the key already exists
	NoDupData   = 0x20,    // For put: don't write if key/data pair exists; For del: remove all dups
	Current     = 0x40,    // For cursor_put: overwrite the current key/data pair
	Reserve     = 0x10000, // For put: Just reserve space for data, don't copy it
	Append      = 0x20000, // Data is being appended, don't split full pages
	AppendDup   = 0x40000, // Duplicate data is being appended, don't split full pages
	Multiple    = 0x80000  // Store multiple data items in one call. Only for DupFixed
};

constexpr write_flags operator|(write_flags a, write_flags b) noexcept {
	return static_cast<write_flags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr write_flags operator&(write_flags a, write_flags b) noexcept {
	return static_cast<write_flags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr write_flags operator^(write_flags a, write_flags b) noexcept {
	return static_cast<write_flags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr write_flags operator~(write_flags a) noexcept {
	return static_cast<write_flags>(~static_cast<unsigned>(a));
}
constexpr write_flags& operator|=(write_flags& a, write_flags b) noexcept {
	return a = a | b;
}
constexpr write_flags& operator&=(write_flags& a, write_flags b) noexcept {
	return a = a & b;
}
constexpr write_flags& operator^=(write_flags& a, write_flags b) noexcept {
	return a = a ^ b;
}

// Copy flags as type-safe enum class. Use bitwise operators to combine flags.
enum class copy_flags : unsigned int {
	None    = 0,
	Compact = 0x01  // Compacting copy: Omit free space from copy, and renumber all pages sequentially
};

constexpr copy_flags operator|(copy_flags a, copy_flags b) noexcept {
	return static_cast<copy_flags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr copy_flags operator&(copy_flags a, copy_flags b) noexcept {
	return static_cast<copy_flags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr copy_flags operator^(copy_flags a, copy_flags b) noexcept {
	return static_cast<copy_flags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr copy_flags operator~(copy_flags a) noexcept {
	return static_cast<copy_flags>(~static_cast<unsigned>(a));
}
constexpr copy_flags& operator|=(copy_flags& a, copy_flags b) noexcept {
	return a = a | b;
}
constexpr copy_flags& operator&=(copy_flags& a, copy_flags b) noexcept {
	return a = a & b;
}
constexpr copy_flags& operator^=(copy_flags& a, copy_flags b) noexcept {
	return a = a ^ b;
}

} // namespace fds

// =============================================================================
// C API Type Aliases
// These typedefs provide the C-compatible public API interface, mapping
// the C++ namespace types to traditional C-style names for external use.
// =============================================================================

typedef fds::tid FDS_tid;
typedef fds::val FDS_val;
typedef fds::stat FDS_stat;
typedef fds::dbinfo FDS_dbinfo;
using FDS_cursor_op = fds::CursorOp;
using FDS_cmp_func = fds::cmp_func;
using FDS_rel_func = fds::rel_func;
using FDS_assert_func = fds::assert_func;
using FDS_msg_func = fds::msg_func;

// Cursor operation constants for C API
constexpr fds::CursorOp FDS_FIRST = fds::CursorOp::First;
constexpr fds::CursorOp FDS_FIRST_DUP = fds::CursorOp::FirstDup;
constexpr fds::CursorOp FDS_GET_BOTH = fds::CursorOp::GetBoth;
constexpr fds::CursorOp FDS_GET_BOTH_RANGE = fds::CursorOp::GetBothRange;
constexpr fds::CursorOp FDS_GET_CURRENT = fds::CursorOp::GetCurrent;
constexpr fds::CursorOp FDS_GET_MULTIPLE = fds::CursorOp::GetMultiple;
constexpr fds::CursorOp FDS_LAST = fds::CursorOp::Last;
constexpr fds::CursorOp FDS_LAST_DUP = fds::CursorOp::LastDup;
constexpr fds::CursorOp FDS_NEXT = fds::CursorOp::Next;
constexpr fds::CursorOp FDS_NEXT_DUP = fds::CursorOp::NextDup;
constexpr fds::CursorOp FDS_NEXT_MULTIPLE = fds::CursorOp::NextMultiple;
constexpr fds::CursorOp FDS_NEXT_NODUP = fds::CursorOp::NextNodup;
constexpr fds::CursorOp FDS_PREV = fds::CursorOp::Prev;
constexpr fds::CursorOp FDS_PREV_DUP = fds::CursorOp::PrevDup;
constexpr fds::CursorOp FDS_PREV_NODUP = fds::CursorOp::PrevNodup;
constexpr fds::CursorOp FDS_SET = fds::CursorOp::Set;
constexpr fds::CursorOp FDS_SET_KEY = fds::CursorOp::SetKey;
constexpr fds::CursorOp FDS_SET_RANGE = fds::CursorOp::SetRange;
constexpr fds::CursorOp FDS_PREV_MULTIPLE = fds::CursorOp::PrevMultiple;

// =============================================================================
// C API Function Declarations
// Public API functions implemented in the library .cpp files.
// =============================================================================

char* fds_version(int* major, int* minor, int* patch);
char* fds_strerror(int err);
int fds_db_create(struct FDS_db** env);
int fds_db_open(struct FDS_db* env, const char* path, unsigned int flags, fds::mode_t mode);
int fds_db_copy(struct FDS_db* env, const char* path);
int fds_db_copyfd(struct FDS_db* env, fds::filehandle_t fd);
int fds_db_copy2(struct FDS_db* env, const char* path, unsigned int flags);
int fds_db_copyfd2(struct FDS_db* env, fds::filehandle_t fd, unsigned int flags);
int fds_db_stat(struct FDS_db* env, FDS_stat* stat);
int fds_db_info(struct FDS_db* env, FDS_dbinfo* info);
int fds_db_sync(struct FDS_db* env, int force);
void fds_db_close(struct FDS_db* env);
int fds_db_set_flags(struct FDS_db* env, unsigned int flags, int onoff);
int fds_db_get_flags(struct FDS_db* env, unsigned int* flags);
int fds_db_get_path(struct FDS_db* env, const char** path);
int fds_db_get_fd(struct FDS_db* env, fds::filehandle_t* fd);
int fds_db_set_mapsize(struct FDS_db* env, fds::size_t size);
int fds_db_set_max_readers(struct FDS_db* env, unsigned int readers);
int fds_db_get_max_readers(struct FDS_db* env, unsigned int* readers);
int fds_db_set_max_tables(struct FDS_db* env, FDS_tid dbs);
int fds_db_get_max_keysize(struct FDS_db* env);
int fds_db_set_userctx(struct FDS_db* env, void* ctx);
void* fds_db_get_userctx(struct FDS_db* env);
int fds_db_set_assert(struct FDS_db* env, FDS_assert_func* func);
int fds_txn_begin(struct FDS_db* env, struct FDS_txn* parent, unsigned int flags, struct FDS_txn** txn);
struct FDS_db* fds_txn_db(struct FDS_txn* txn);
fds::size_t fds_txn_id(struct FDS_txn* txn);
int fds_txn_commit(struct FDS_txn* txn);
void fds_txn_abort(struct FDS_txn* txn);
void fds_txn_reset(struct FDS_txn* txn);
int fds_txn_renew(struct FDS_txn* txn);
int fds_table_open(struct FDS_txn* txn, const char* name, unsigned int flags, FDS_tid* dbi);
int fds_table_stat(struct FDS_txn* txn, FDS_tid dbi, FDS_stat* stat);
int fds_table_flags(struct FDS_txn* txn, FDS_tid dbi, unsigned int* flags);
void fds_table_close(struct FDS_db* env, FDS_tid dbi);
int fds_table_drop(struct FDS_txn* txn, FDS_tid dbi, int del);
int fds_set_compare(struct FDS_txn* txn, FDS_tid dbi, FDS_cmp_func* cmp);
int fds_set_dupsort(struct FDS_txn* txn, FDS_tid dbi, FDS_cmp_func* cmp);
int fds_set_relfunc(struct FDS_txn* txn, FDS_tid dbi, FDS_rel_func* rel);
int fds_set_relctx(struct FDS_txn* txn, FDS_tid dbi, void* ctx);
int fds_get(struct FDS_txn* txn, FDS_tid dbi, FDS_val* key, FDS_val* data);
int fds_put(struct FDS_txn* txn, FDS_tid dbi, FDS_val* key, FDS_val* data, unsigned int flags);
int fds_del(struct FDS_txn* txn, FDS_tid dbi, FDS_val* key, FDS_val* data);
int fds_cursor_open(struct FDS_txn* txn, FDS_tid dbi, struct FDS_cursor** cursor);
void fds_cursor_close(struct FDS_cursor* cursor);
int fds_cursor_renew(struct FDS_txn* txn, struct FDS_cursor* cursor);
struct FDS_txn* fds_cursor_txn(struct FDS_cursor* cursor);
FDS_tid fds_cursor_tid(struct FDS_cursor* cursor);
int fds_cursor_get(struct FDS_cursor* cursor, FDS_val* key, FDS_val* data, fds::CursorOp op);
int fds_cursor_put(struct FDS_cursor* cursor, FDS_val* key, FDS_val* data, unsigned int flags);
int fds_cursor_del(struct FDS_cursor* cursor, unsigned int flags);
int fds_cursor_count(struct FDS_cursor* cursor, fds::size_t* countp);
int fds_cmp(struct FDS_txn* txn, FDS_tid dbi, const FDS_val* a, const FDS_val* b);
int fds_dcmp(struct FDS_txn* txn, FDS_tid dbi, const FDS_val* a, const FDS_val* b);
int fds_reader_list(struct FDS_db* env, FDS_msg_func* func, void* ctx);
int fds_reader_check(struct FDS_db* env, int* dead);

#endif /* __cplusplus */

#endif /* _FDS_H_ */
