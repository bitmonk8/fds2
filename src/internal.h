/** @file mdb_internal.h
 *	@brief LMDB internal shared definitions.
 *
 *	This header contains shared macros, constants, typedefs, and forward
 *	declarations used across LMDB internal modules.
 */
/*
 * Copyright 2011-2021 Howard Chu, Symas Corp.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted only as authorized by the OpenLDAP
 * Public License.
 *
 * A copy of this license is available in the file LICENSE in the
 * top-level directory of the distribution or, alternatively, at
 * <http://www.OpenLDAP.org/license.html>.
 */
#pragma once

// Feature test macros - must come before any includes to enable GNU extensions and large file support
#ifndef _GNU_SOURCE
#define _GNU_SOURCE 1
#endif
#if defined(FDS_VL32) || defined(__WIN64__)
#define _FILE_OFFSET_BITS	64
#endif

/*
 * Platform includes
 */
#ifdef _WIN32
#include <malloc.h>
#include <windows.h>
#include <cwchar>				/* get wcscpy() */
// Platform wrapper for string duplication - maps to _strdup on Windows
#define fds_strdup _strdup

/** getpid() returns int; MinGW defines pid_t but MinGW64 typedefs it
 *  as int64 which is wrong. MSVC doesn't define it at all, so just
 *  don't use it.
 */
// Platform-specific process ID type - avoids MinGW64's incorrect int64 typedef
#define FDS_PID_T	int
// Platform-specific thread ID type - DWORD on Windows, pthread_t on POSIX
#define FDS_THR_T	DWORD
#include <sys/types.h>
#include <sys/stat.h>
#ifdef __GNUC__
# include <sys/param.h>
#else
# define LITTLE_ENDIAN	1234
# define BIG_ENDIAN	4321
# define BYTE_ORDER	LITTLE_ENDIAN
# ifndef SSIZE_MAX
#  define SSIZE_MAX	INT_MAX
# endif
#endif
// Platform-specific file offset type for large file support (64-bit on Windows)
#define FDS_OFF_T	int64_t
#else
#include <sys/types.h>
#include <sys/stat.h>
// POSIX process ID type
#define FDS_PID_T	pid_t
// POSIX thread ID type
#define FDS_THR_T	pthread_t
#include <sys/param.h>
#include <sys/uio.h>
#include <sys/mman.h>
#ifdef HAVE_SYS_FILE_H
#include <sys/file.h>
#endif
#include <fcntl.h>
// POSIX file offset type (64-bit on most modern systems)
#define FDS_OFF_T	off_t
#endif

// MIPS cache coherency workaround - explicitly flushes CPU cache on MIPS/Linux
#if defined(__mips) && defined(__linux)
/* MIPS has cache coherency issues, requires explicit cache control */
#include <sys/cachectl.h>
#define CACHEFLUSH(addr, bytes, cache)	cacheflush(addr, bytes, cache)
#else
// No-op on architectures with hardware cache coherency
#define CACHEFLUSH(addr, bytes, cache)
#endif

// Linux ext3/ext4 fdatasync bug workaround - kernels < 3.6 may lose data
#if defined(__linux) && !defined(FDS_FDATASYNC_WORKS)
/** fdatasync is broken on ext3/ext4fs on older kernels, see
 *	description in #fds_db_open2 comments. You can safely
 *	define FDS_FDATASYNC_WORKS if this code will only be run
 *	on kernels 3.6 and newer.
 */
#define	BROKEN_FDATASYNC
#endif

#include <cerrno>
#include <climits>
#include <cstddef>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>

#ifndef fds_strdup
#define fds_strdup strdup
#endif

#ifdef _MSC_VER
#include <io.h>
typedef SSIZE_T	ssize_t;
#else
#include <unistd.h>
#endif

#if defined(__sun) || defined(__ANDROID__)
/* Most platforms have posix_memalign, older may only have memalign */
#define HAVE_MEMALIGN	1
#include <malloc.h>
/* On Solaris, we need the POSIX sigwait function */
#if defined (__sun)
# define _POSIX_PTHREAD_SEMANTICS	1
#endif
#endif

#if !(defined(BYTE_ORDER) || defined(__BYTE_ORDER))
#include <netinet/in.h>
#include <resolv.h>	/* defines BYTE_ORDER on HPUX and Solaris */
#endif

// Synchronization primitive and fdatasync selection based on platform capabilities
#if defined(__FreeBSD__) && defined(__FreeBSD_version) && __FreeBSD_version >= 1100110
// FreeBSD 11+ has robust POSIX mutexes
# define FDS_USE_POSIX_MUTEX	1
# define FDS_USE_ROBUST	1
#elif defined(__APPLE__) || defined (BSD) || defined(__FreeBSD_kernel__)
// macOS/BSD: System V semaphores (POSIX semaphores unreliable on these platforms)
# if !(defined(FDS_USE_POSIX_MUTEX) || defined(FDS_USE_POSIX_SEM))
# define FDS_USE_SYSV_SEM	1
# endif
# if defined(__APPLE__)
// macOS: F_FULLFSYNC required for true durability (fsync doesn't flush disk cache)
# define FDS_FDATASYNC(fd)		fcntl(fd, F_FULLFSYNC)
# else
# define FDS_FDATASYNC		fsync
# endif
#elif defined(__ANDROID__)
// Android lacks robust mutexes; fdatasync works correctly
# define FDS_FDATASYNC		fsync
#endif

#ifndef _WIN32
#include <pthread.h>
#include <signal.h>
#ifdef FDS_USE_POSIX_SEM
# define FDS_USE_HASH		1
#include <semaphore.h>
#elif defined(FDS_USE_SYSV_SEM)
#include <sys/ipc.h>
#include <sys/sem.h>
#ifdef _SEM_SEMUN_UNDEFINED
union semun {
	int val;
	struct semid_ds *buf;
	unsigned short *array;
};
#endif /* _SEM_SEMUN_UNDEFINED */
#else
#define FDS_USE_POSIX_MUTEX	1
#endif /* FDS_USE_POSIX_SEM */
#endif /* !_WIN32 */

#if defined(_WIN32) + defined(FDS_USE_POSIX_SEM) + defined(FDS_USE_SYSV_SEM) \
	+ defined(FDS_USE_POSIX_MUTEX) != 1
# error "Ambiguous shared-lock implementation"
#endif

// Valgrind memory pool instrumentation - enables memory tracking when USE_VALGRIND defined
#ifdef USE_VALGRIND
#include <valgrind/memcheck.h>
#define VGMEMP_CREATE(h,r,z)    VALGRIND_CREATE_MEMPOOL(h,r,z)
#define VGMEMP_ALLOC(h,a,s) VALGRIND_MEMPOOL_ALLOC(h,a,s)
#define VGMEMP_FREE(h,a) VALGRIND_MEMPOOL_FREE(h,a)
#define VGMEMP_DESTROY(h)	VALGRIND_DESTROY_MEMPOOL(h)
#define VGMEMP_DEFINED(a,s)	VALGRIND_MAKE_MEM_DEFINED(a,s)
#else
// No-op when not running under Valgrind
#define VGMEMP_CREATE(h,r,z)
#define VGMEMP_ALLOC(h,a,s)
#define VGMEMP_FREE(h,a)
#define VGMEMP_DESTROY(h)
#define VGMEMP_DEFINED(a,s)
#endif

#ifndef BYTE_ORDER
# if (defined(_LITTLE_ENDIAN) || defined(_BIG_ENDIAN)) && !(defined(_LITTLE_ENDIAN) && defined(_BIG_ENDIAN))
/* Solaris just defines one or the other */
#  define LITTLE_ENDIAN	1234
#  define BIG_ENDIAN	4321
#  ifdef _LITTLE_ENDIAN
#   define BYTE_ORDER  LITTLE_ENDIAN
#  else
#   define BYTE_ORDER  BIG_ENDIAN
#  endif
# else
#  define BYTE_ORDER   __BYTE_ORDER
# endif
#endif

#ifndef LITTLE_ENDIAN
#define LITTLE_ENDIAN	__LITTLE_ENDIAN
#endif
#ifndef BIG_ENDIAN
#define BIG_ENDIAN	__BIG_ENDIAN
#endif

// Unaligned memory access is safe on x86/x86_64 - enables optimized code paths
#if defined(__i386) || defined(__x86_64) || defined(_M_IX86)
#define MISALIGNED_OK	1
#endif

#include "lmdb.h"
#include "midl.h"

#if (BYTE_ORDER == LITTLE_ENDIAN) == (BYTE_ORDER == BIG_ENDIAN)
# error "Unknown or unsupported endianness (BYTE_ORDER)"
#elif (-6 & 5) || CHAR_BIT!=8 || UINT_MAX!=0xffffffff || FDS_SIZE_MAX%UINT_MAX
# error "Two's complement, reasonably sized integer types, please"
#endif

// Marks infrequently-used functions as "cold" for size optimization and section grouping
/** Mark infrequently used env functions as cold. This puts them in a separate
 *  section, and optimizes them for size */
#if (((__clang_major__ << 8) | __clang_minor__) >= 0x0302) || (((__GNUC__ << 8) | __GNUC_MINOR__) >= 0x0403)
#define ESECT __attribute__ ((cold))
#else
/* On older compilers, use a separate section */
# ifdef __GNUC__
#  ifdef __APPLE__
#   define      ESECT   __attribute__ ((section("__TEXT,text_env")))
#  else
#   define      ESECT   __attribute__ ((section("text_env")))
#  endif
# else
// No special handling on non-GCC compilers
#  define ESECT
# endif
#endif

// Platform calling convention - WINAPI on Windows, default elsewhere
#ifdef _WIN32
#define CALL_CONV WINAPI
#else
#define CALL_CONV
#endif

/** @defgroup internal	LMDB Internals
 *	@{
 */
/** @defgroup compat	Compatibility Macros
 *	A bunch of macros to minimize the amount of platform-specific ifdefs
 *	needed throughout the rest of the code. When the features this library
 *	needs are similar enough to POSIX to be hidden in a one-or-two line
 *	replacement, this macro approach is used.
 *	@{
 */

	// Development/debug build flag - non-zero enables experimental features and version 999
	/** Features under development */
#ifndef FDS_DEVEL
#define FDS_DEVEL 0
#endif

	// Portable function name macro for debug messages - uses __func__ (C99) or __FUNCTION__
	/** Wrapper around __func__, which is a C99 feature */
#if __STDC_VERSION__ >= 199901L
# define fds_func_	__func__
#elif __GNUC__ >= 2 || _MSC_VER >= 1300
# define fds_func_	__FUNCTION__
#else
/* If a debug message says <fds_unknown>(), update the #if statements above */
# define fds_func_	"<fds_unknown>"
#endif

// Internal error codes not exposed in public API
/* Internal error codes, not exposed outside liblmdb */
// FDS_NO_ROOT: Database has no root page (empty B-tree)
#define	FDS_NO_ROOT		(FDS_LAST_ERRCODE + 10)
// FDS_OWNERDEAD: Lock owner died while holding lock (robust mutex support)
#ifdef _WIN32
#define FDS_OWNERDEAD	((int) WAIT_ABANDONED)
#elif defined FDS_USE_SYSV_SEM
#define FDS_OWNERDEAD	(FDS_LAST_ERRCODE + 11)
#elif defined(FDS_USE_POSIX_MUTEX) && defined(EOWNERDEAD)
#define FDS_OWNERDEAD	EOWNERDEAD	/**< #LOCK_MUTEX0() result if dead owner */
#endif

// glibc version encoding for feature detection (major << 16 | minor)
#ifdef __GLIBC__
#define	GLIBC_VER	((__GLIBC__ << 16 )| __GLIBC_MINOR__)
#endif
// Robust mutex support detection - disabled on platforms lacking kernel support
/** Some platforms define the EOWNERDEAD error code
 * even though they don't support Robust Mutexes.
 * Compile with -DFDS_USE_ROBUST=0, or use some other
 * mechanism like -DFDS_USE_SYSV_SEM instead of
 * -DFDS_USE_POSIX_MUTEX. (SysV semaphores are
 * also Robust, but some systems don't support them
 * either.)
 */
#ifndef FDS_USE_ROBUST
/* Android currently lacks Robust Mutex support. So does glibc < 2.4. */
# if defined(FDS_USE_POSIX_MUTEX) && (defined(__ANDROID__) || \
	(defined(__GLIBC__) && GLIBC_VER < 0x020004))
#  define FDS_USE_ROBUST	0
# else
#  define FDS_USE_ROBUST	1
# endif
#endif /* !FDS_USE_ROBUST */

// Compatibility shims for older glibc robust mutex API (glibc < 2.12 used _np suffix)
#if defined(FDS_USE_POSIX_MUTEX) && (FDS_USE_ROBUST)
/* glibc < 2.12 only provided _np API */
#  if (defined(__GLIBC__) && GLIBC_VER < 0x02000c) || \
	(defined(PTHREAD_MUTEX_ROBUST_NP) && !defined(PTHREAD_MUTEX_ROBUST))
#   define PTHREAD_MUTEX_ROBUST	PTHREAD_MUTEX_ROBUST_NP
#   define pthread_mutexattr_setrobust(attr, flag)	pthread_mutexattr_setrobust_np(attr, flag)
#   define pthread_mutex_consistent(mutex)	pthread_mutex_consistent_np(mutex)
#  endif
#endif /* FDS_USE_POSIX_MUTEX && FDS_USE_ROBUST */

// Master flag indicating full robust mutex support is available
#if defined(FDS_OWNERDEAD) && (FDS_USE_ROBUST)
#define FDS_ROBUST_SUPPORTED	1
#endif

/** @} */

// Printf format macros for portable size_t/fds_size_t formatting
#define	Z	FDS_FMT_Z	/**< printf/scanf format modifier for size_t */
#define	Yu	FDS_PRIy(u)	/**< printf format for #fds_size_t */
#define	Yd	FDS_PRIy(d)	/**< printf format for 'signed #fds_size_t' */

// Size of mutex name storage - varies by synchronization primitive type
#ifdef FDS_USE_SYSV_SEM
#define MNAME_LEN	(sizeof(int))
#else
#define MNAME_LEN	(sizeof(pthread_mutex_t))
#endif

// Named mutex prefix for process-shared synchronization objects
/** Initial part of #FDS_db.me_mutexname[].
 *	Changes to this code must be reflected in #FDS_LOCK_FORMAT.
 */
#ifdef _WIN32
#define MUTEXNAME_PREFIX		"Global\\MDB"
#elif defined FDS_USE_POSIX_SEM
#define MUTEXNAME_PREFIX		"/MDB"
#endif

namespace fds::internal {

	// Page number type - indexes pages within the memory-mapped database file
	/** A page number in the database.
	 *	Note that 64 bit page numbers are overkill, since pages themselves
	 *	already represent 12-13 bits of addressable memory, and the OS will
	 *	always limit applications to a maximum of 63 bits of address space.
	 *
	 *	@note In the #FDS_node structure, we only store 48 bits of this value,
	 *	which thus limits us to only 60 bits of addressable data.
	 */
typedef FDS_ID	pgno_t;

	// Transaction ID type - monotonically increasing, used for MVCC versioning
	/** A transaction ID.
	 *	See struct FDS_txn.mt_txnid for details.
	 */
typedef FDS_ID	txnid_t;

/** @defgroup debug	Debug Macros
 *	@{
 */
// Debug verbosity: 0=off (production), 1=info messages, 2=full trace with IDL dumps
#ifndef FDS_DEBUG
	/**	Enable debug output.  Needs variable argument macros (a C99 feature).
	 *	Set this to 1 for copious tracing. Set to 2 to add dumps of all IDLs
	 *	read from and written to the database (used for free space management).
	 */
#define FDS_DEBUG 0
#endif

// Debug output level flags for selective message filtering
#define FDS_DBG_INFO	1
#define FDS_DBG_TRACE	2

// Debug control globals - only defined when FDS_DEBUG > 0
#if FDS_DEBUG
// Bitmask selecting active debug levels (FDS_DBG_INFO, FDS_DBG_TRACE)
inline int fds_debug = FDS_DBG_TRACE;
// Filter debug output to transactions >= this ID (0 = no filter)
inline txnid_t fds_debug_start;

	// Debug printf with function name and line number context
	/**	Print a debug message with printf formatting.
	 *	Requires double parenthesis around 2 or more args.
	 */
# define DPRINTF(args) ((void) ((fds_debug & FDS_DBG_INFO) && DPRINTF0 args))
# define DPRINTF0(fmt, ...) \
	fprintf(stderr, "%s:%d " fmt "\n", fds_func_, __LINE__, __VA_ARGS__)
	// Trace output for replay debugging - includes PID for multi-process scenarios
	/** Trace info for replaying */
# define FDS_TRACE(args)	((void) ((fds_debug & FDS_DBG_TRACE) && DPRINTF1 args))
# define DPRINTF1(fmt, ...) \
	fprintf(stderr, ">%d:%s: " fmt "\n", getpid(), fds_func_, __VA_ARGS__)
#else
// No-op when debugging disabled - compiles to nothing in production
# define DPRINTF(args)	((void) 0)
# define FDS_TRACE(args)	((void) 0)
#endif
	// Debug print literal string (no format arguments)
	/**	Print a debug string.
	 *	The string is printed literally, with no format processing.
	 */
#define DPUTS(arg)	DPRINTF(("%s", arg))
	// Format cursor DBI for debug output - negative value indicates sub-cursor
	/** Debugging output value of a cursor DBI: Negative in a sub-cursor. */
#define DDBI(mc) \
	(((mc)->mc_flags & C_SUB) ? -(int)(mc)->mc_dbi : (int)(mc)->mc_dbi)
/** @} */

	// Maximum page size limit - 64KB if PAGEBASE, else 32KB (constrained by mp_upper field)
	/**	@brief The maximum size of a database page.
	 *
	 *	It is 32k or 64k, since value-PAGEBASE must fit in
	 *	#FDS_page.%mp_upper.
	 *
	 *	LMDB will use database pages < OS pages if needed.
	 *	That causes more I/O in write transactions: The OS must
	 *	know (read) the whole page before writing a partial page.
	 *
	 *	Note that we don't currently support Huge pages. On Linux,
	 *	regular data files cannot use Huge pages, and in general
	 *	Huge pages aren't actually pageable. We rely on the OS
	 *	demand-pager to read our data and page it out when memory
	 *	pressure from other processes is high. So until OSs have
	 *	actual paging support for Huge pages, they're not viable.
	 */
#define MAX_PAGESIZE	 (PAGEBASE ? 0x10000 : 0x8000)

	// Minimum keys per B-tree page - must be >= 2 to maintain tree structure
	/** The minimum number of keys required in a database page.
	 *	Setting this to a larger value will place a smaller bound on the
	 *	maximum size of a data item. Data items larger than this size will
	 *	be pushed into overflow pages instead of being stored directly in
	 *	the B-tree node. This value used to default to 4. With a page size
	 *	of 4096 bytes that meant that any item larger than 1024 bytes would
	 *	go into an overflow page. That also meant that on average 2-3KB of
	 *	each overflow page was wasted space. The value cannot be lower than
	 *	2 because then there would no longer be a tree structure. With this
	 *	value, items larger than 2KB will go into overflow pages, and on
	 *	average only 1KB will be wasted.
	 */
constexpr int FDS_MINKEYS = 2;

	// Database file magic number - detects file format and byte order mismatches
	/**	A stamp that identifies a file as an LMDB file.
	 *	There's nothing special about this value other than that it is easily
	 *	recognizable, and it will reflect any byte order mismatches.
	 */
constexpr uint32_t FDS_MAGIC = 0xBEEFC0DE;

	// File format versions - 999 in development builds, stable values in production
	/**	The version number for a database's datafile format. */
#define FDS_DATA_VERSION	 ((FDS_DEVEL) ? 999 : 1)
	/**	The version number for a database's lockfile format. */
#define FDS_LOCK_VERSION	 ((FDS_DEVEL) ? 999 : 2)
	// Bits reserved for lock version in FDS_LOCK_FORMAT - remaining bits for lock descriptor
	/** Number of bits representing #FDS_LOCK_VERSION in #FDS_LOCK_FORMAT.
	 *	The remaining bits must leave room for #FDS_lock_desc.
	 */
#define FDS_LOCK_VERSION_BITS 12

	// Maximum key size - 0 means computed from page size, 511 for backwards compatibility
	/**	@brief The max size of a key we can write, or 0 for computed max.
	 *
	 *	This macro should normally be left alone or set to 0.
	 *	Note that a database with big keys or dupsort data cannot be
	 *	reliably modified by a liblmdb which uses a smaller max.
	 *	The default is 511 for backwards compat, or 0 when #FDS_DEVEL.
	 *
	 *	Other values are allowed, for backwards compat.  However:
	 *	A value bigger than the computed max can break if you do not
	 *	know what you are doing, and liblmdb <= 0.9.10 can break when
	 *	modifying a DB with keys/dupsort data bigger than its max.
	 *
	 *	Data items in an #FDS_DUPSORT database are also limited to
	 *	this size, since they're actually keys of a sub-DB.  Keys and
	 *	#FDS_DUPSORT data items must fit on a node in a regular page.
	 */
#ifndef FDS_MAXKEYSIZE
#define FDS_MAXKEYSIZE	 ((FDS_DEVEL) ? 0 : 511)
#endif

	// Get maximum key size for environment - compile-time constant or per-env value
	/**	The maximum size of a key we can write to the environment. */
#if FDS_MAXKEYSIZE
#define ENV_MAXKEY(env)	((void)(env), (FDS_MAXKEYSIZE))
#else
#define ENV_MAXKEY(env)	((env)->me_maxkey)
#endif

	// Maximum data value size - limited by 32-bit node size field
	/**	@brief The maximum size of a data item.
	 *
	 *	We only store a 32 bit value for node sizes.
	 */
constexpr unsigned long MAXDATASIZE = 0xffffffffUL;

// Debug key/data buffer macros for hex dump output
#if FDS_DEBUG
	/**	Key size which fits in a #DKBUF.
	 *	@ingroup debug
	 */
#define DKBUF_MAXKEYSIZE ((FDS_MAXKEYSIZE) > 0 ? (FDS_MAXKEYSIZE) : 511)
	// Buffer for hex-formatted key output (2 hex chars per byte + null)
	/**	A key buffer.
	 *	@ingroup debug
	 *	This is used for printing a hex dump of a key's contents.
	 */
#define DKBUF	char kbuf[DKBUF_MAXKEYSIZE*2+1]
	// Buffer for hex-formatted DUPSORT data output
	/**	A data value buffer.
	 *	@ingroup debug
	 *	This is used for printing a hex dump of a #FDS_DUPSORT value's contents.
	 */
#define DDBUF	char dbuf[DKBUF_MAXKEYSIZE*2+1+2]
	// Convert key to hex string using DKBUF buffer
	/**	Display a key in hex.
	 *	@ingroup debug
	 *	Invoke a function to display a key in hex.
	 */
#define	DKEY(x)	fds_dkey(x, kbuf)
#else
// No-op debug buffer macros in production
#define	DKBUF
#define	DDBUF
#define DKEY(x)	0
#endif

	// Invalid page number sentinel - indicates empty tree or null page reference
	/** An invalid page number.
	 *	Mainly used to denote an empty tree.
	 */
constexpr pgno_t P_INVALID = ~static_cast<pgno_t>(0);

	// Bitwise flag test - returns true if ALL flags in f are set in word w
	/** Test if the flags \b f are set in a flag word \b w. */
inline constexpr bool F_ISSET(unsigned w, unsigned f) noexcept {
	return (w & f) == f;
}

	// Round up to even number - used for alignment calculations
	/** Round \b n up to an even number. */
#define EVEN(n)		(((n) + 1U) & -2) /* sign-extending -2 to match n+1U */

	// Extract least significant 1-bit - for power-of-2 detection and alignment
	/** Least significant 1-bit of \b n.  n must be of an unsigned type. */
#define LOW_BIT(n)		((n) & (size_t)(-(ssize_t)(n)))

	// Compute (log2(p2) % n) efficiently for power-of-2 p2 - used in page calculations
	/** (log2(\b p2) % \b n), for p2 = power of 2 and 0 < n < 8. */
#define LOG2_MOD(p2, n)	(7 - 86 / ((p2) % ((1U<<(n))-1) + 11))
	/* Explanation: Let p2 = 2**(n*y + x), x<n and M = (1U<<n)-1. Now p2 =
	 * (M+1)**y * 2**x = 2**x (mod M). Finally "/" "happens" to return 7-x.
	 */

	// Portable alignment-of operator - uses alignof in C++, offsetof trick in C
	/** Should be alignment of \b type. Ensure it is a power of 2. */
#ifdef __cplusplus
#define ALIGNOF2(type)	alignof(type)
#else
#define ALIGNOF2(type) \
	LOW_BIT(offsetof(struct { char ch_; type align_; }, align_))
#endif

	// 16-bit page offset type - sufficient for offsets within 4-64KB pages
	/**	Used for offsets within a single page.
	 *	Since memory pages are typically 4 or 8KB in size, 12-13 bits,
	 *	this is plenty.
	 */
typedef uint16_t	 indx_t;

// Hash type for environment/file identification
typedef unsigned long long	fds_hash_t;

	// Default memory map size (1MB) - applications should set explicitly via fds_db_set_mapsize()
	/**	Default size of memory map.
	 *	This is certainly too small for any actual applications. Apps should always set
	 *	the size explicitly using #fds_db_set_mapsize().
	 */
constexpr size_t DEFAULT_MAPSIZE = 1048576;

/**	@defgroup readers	Reader Lock Table
 *	Readers don't acquire any locks for their data access. Instead, they
 *	simply record their transaction ID in the reader table. The reader
 *	mutex is needed just to find an empty slot in the reader table. The
 *	slot's address is saved in thread-specific data so that subsequent read
 *	transactions started by the same thread need no further locking to proceed.
 *
 *	If #FDS_NOTLS is set, the slot address is not saved in thread-specific data.
 *
 *	No reader table is used if the database is on a read-only filesystem, or
 *	if #FDS_NOLOCK is set.
 *
 *	Since the database uses multi-version concurrency control, readers don't
 *	actually need any locking. This table is used to keep track of which
 *	readers are using data from which old transactions, so that we'll know
 *	when a particular old transaction is no longer in use. Old transactions
 *	that have discarded any data pages can then have those pages reclaimed
 *	for use by a later write transaction.
 *
 *	The lock table is constructed such that reader slots are aligned with the
 *	processor's cache line size. Any slot is only ever used by one thread.
 *	This alignment guarantees that there will be no contention or cache
 *	thrashing as threads update their own slot info, and also eliminates
 *	any need for locking when accessing a slot.
 *
 *	A writer thread will scan every slot in the table to determine the oldest
 *	outstanding reader transaction. Any freed pages older than this will be
 *	reclaimed by the writer. The writer doesn't use any locks when scanning
 *	this table. This means that there's no guarantee that the writer will
 *	see the most up-to-date reader info, but that's not required for correct
 *	operation - all we need is to know the upper bound on the oldest reader,
 *	we don't care at all about the newest reader. So the only consequence of
 *	reading stale information here is that old pages might hang around a
 *	while longer before being reclaimed. That's actually good anyway, because
 *	the longer we delay reclaiming old pages, the more likely it is that a
 *	string of contiguous pages can be found after coalescing old pages from
 *	many old transactions together.
 *	@{
 */
	// Default reader table slots (126) - fits in 8KB with two mutexes on typical systems
	/**	Number of slots in the reader table.
	 *	This value was chosen somewhat arbitrarily. 126 readers plus a
	 *	couple mutexes fit exactly into 8KB on my development machine.
	 *	Applications should set the table size using #fds_db_set_max_readers().
	 */
constexpr unsigned DEFAULT_READERS = 126;

	// CPU cache line size (64 bytes) - for avoiding false sharing in lock structures
	/**	The size of a CPU cache line in bytes. We want our lock structures
	 *	aligned to this size to avoid false cache line sharing in the
	 *	lock table.
	 *	This value works for most CPUs. For Itanium this should be 128.
	 */
#ifndef CACHELINE
constexpr int CACHELINE = 64;
#endif

/** @} */

// Forward declarations for all major internal structures - minimizes header dependencies
/*
 * Forward declarations for major structures
 * Note: FDS_db, FDS_txn, FDS_cursor are typedef'd in lmdb.h to their namespaced versions
 */
struct FDS_xcursor;  // Nested cursor for DUPSORT sub-databases
struct FDS_page;     // Memory-mapped page structure
struct FDS_page2;    // Alternative page layout
struct FDS_node;     // B-tree node within a page
struct FDS_dbi;       // Database statistics and B-tree root
struct FDS_meta;     // Metadata page structure
struct FDS_reader;   // Reader table entry for MVCC
struct FDS_rxbody;   // Reader slot body (cache-aligned)
struct FDS_txbody;   // Transaction info body
struct FDS_txninfo;  // Shared lock file header
struct FDS_dbx;      // Auxiliary DB info (name, comparators)
struct FDS_ntxn;     // Nested transaction tracking
struct FDS_pgstate;  // Page allocation state
union FDS_metabuf;   // Meta page buffer union

} // namespace fds::internal

// Bring internal types into scope for backward compatibility during migration
// TODO: Remove these once all internal headers are wrapped in namespace fds::internal
using fds::internal::pgno_t;
using fds::internal::txnid_t;
using fds::internal::indx_t;
using fds::internal::fds_hash_t;
using fds::internal::FDS_MINKEYS;
using fds::internal::FDS_MAGIC;
using fds::internal::MAXDATASIZE;
using fds::internal::P_INVALID;
using fds::internal::F_ISSET;
using fds::internal::DEFAULT_MAPSIZE;
using fds::internal::DEFAULT_READERS;
using fds::internal::CACHELINE;
#if FDS_DEBUG
using fds::internal::fds_debug;
using fds::internal::fds_debug_start;
#endif
// Forward declarations
using fds::internal::FDS_xcursor;
using fds::internal::FDS_page;
using fds::internal::FDS_page2;
using fds::internal::FDS_node;
using fds::internal::FDS_dbi;
using fds::internal::FDS_meta;
using fds::internal::FDS_reader;
using fds::internal::FDS_rxbody;
using fds::internal::FDS_txbody;
using fds::internal::FDS_txninfo;
using fds::internal::FDS_dbx;
using fds::internal::FDS_ntxn;
using fds::internal::FDS_pgstate;
using fds::internal::FDS_metabuf;
