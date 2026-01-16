/** @file mdb_env.h
 *	@brief LMDB Environment Structure Definition
 *
 *	This header contains the FDS_db struct definition which represents
 *	the database environment. It is used by multiple modules that need
 *	access to environment properties like page size, node max, flags, etc.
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

#include "internal.h"
#include "lock.h"      /* For FDS_txninfo, fds_mutex_t */
#include "meta.h"      /* For FDS_meta, FDS_pgstate */
#include "txn.h"       /* For FDS_txn, FDS_dbx */
#include "page.h"      /* For FDS_page */

#include <atomic>

/*============================================================================
 * Environment Structure
 *============================================================================*/

// Central coordinator for an LMDB database instance, holding file handles,
// memory maps, configuration, and shared state. One FDS_db per open database
// directory; shared across threads but not processes.
	/** The database environment. */
struct FDS_db {
	HANDLE		me_fd;		/**< The main data file */
	HANDLE		me_lfd;		/**< The lock file */
	HANDLE		me_mfd;		/**< For writing and syncing the meta pages */
#ifdef _WIN32
#ifdef FDS_VL32
	HANDLE		me_fmh;		/**< File Mapping handle */
#endif /* FDS_VL32 */
	HANDLE		me_ovfd;	/**< Overlapped/async with write-through file handle */
#endif /* _WIN32 */
	/** Failed to update the meta page. Probably an I/O error. */
#define	FDS_FATAL_ERROR	0x80000000U
	/** Some fields are initialized. */
#define	FDS_ENV_ACTIVE	0x20000000U
	/** me_txkey is set */
#define	FDS_ENV_TXKEY	0x10000000U
	/** fdatasync is unreliable */
#define	FDS_FSYNCONLY	0x08000000U
	uint32_t 	me_flags;		/**< @ref mdb_env */
	unsigned int	me_psize;	/**< DB page size, inited from me_os_psize */
	unsigned int	me_os_psize;	/**< OS page size, from #GET_PAGESIZE */
	unsigned int	me_maxreaders;	/**< size of the reader table */
	/** Max #FDS_txninfo.%mti_numreaders of interest to #fds_db_close() */
	std::atomic<int>	me_close_readers;
	FDS_tid		me_numdbs;		/**< number of DBs opened */
	FDS_tid		me_maxdbs;		/**< size of the DB table */
	FDS_PID_T	me_pid;		/**< process ID of this env */
	char		*me_path;		/**< path to the DB files */
	char		*me_map;		/**< the memory map of the data file */
	fds::internal::FDS_txninfo	*me_txns;		/**< the memory map of the lock file or NULL */
	fds::internal::FDS_meta	*me_metas[fds::internal::NUM_METAS];	/**< pointers to the two meta pages */
	void		*me_pbuf;		/**< scratch area for DUPSORT put() */
	FDS_txn		*me_txn;		/**< current write transaction */
	FDS_txn		*me_txn0;		/**< prealloc'd write transaction */
	fds::size_t	me_mapsize;		/**< size of the data memory map */
	FDS_OFF_T	me_size;		/**< current file size */
	fds::internal::pgno_t		me_maxpg;		/**< me_mapsize / me_psize */
	FDS_dbx		*me_dbxs;		/**< array of static DB info */
	uint16_t	*me_dbflags;	/**< array of flags from FDS_dbi.md_flags */
	unsigned int	*me_dbiseqs;	/**< array of dbi sequence numbers */
	pthread_key_t	me_txkey;	/**< thread-key for readers */
	fds::internal::txnid_t		me_pgoldest;	/**< ID of oldest reader last time we looked */
	FDS_pgstate	me_pgstate;		/**< state of old pages from freeDB */
#	define		me_pglast	me_pgstate.mf_pglast
#	define		me_pghead	me_pgstate.mf_pghead
	fds::internal::FDS_page	*me_dpages;		/**< list of malloc'd blocks for re-use */
	/** IDL of pages that became unused in a write txn */
	fds::internal::FDS_IDL		me_free_pgs;
	/** ID2L of pages written during a write txn. Length FDS_IDL_UM_SIZE. */
	fds::internal::FDS_ID2L	me_dirty_list;
	/** Max number of freelist items that can fit in a single overflow page */
	int			me_maxfree_1pg;
	/** Max size of a node on a page */
	unsigned int	me_nodemax;
#if !(FDS_MAXKEYSIZE)
	unsigned int	me_maxkey;	/**< max size of a key */
#endif
	int		me_live_reader;		/**< have liveness lock in reader table */
#ifdef _WIN32
	int		me_pidquery;		/**< Used in OpenProcess */
	OVERLAPPED	*ov;			/**< Used for for overlapping I/O requests */
	int		ovs;				/**< Count of OVERLAPPEDs */
#endif
#ifdef FDS_USE_POSIX_MUTEX	/* Posix mutexes reside in shared mem */
#	define		me_rmutex	me_txns->mti_rmutex /**< Shared reader lock */
#	define		me_wmutex	me_txns->mti_wmutex /**< Shared writer lock */
#else
	fds::internal::fds_mutex_t	me_rmutex;
	fds::internal::fds_mutex_t	me_wmutex;
# if defined(_WIN32) || defined(FDS_USE_POSIX_SEM)
	/** Half-initialized name of mutexes, to be completed by #MUTEXNAME() */
	char		me_mutexname[sizeof(MUTEXNAME_PREFIX) + 11];
# endif
#endif
#ifdef FDS_VL32
	fds::internal::FDS_ID3L	me_rpages;	/**< like #mt_rpages, but global to env */
	pthread_mutex_t	me_rpmutex;	/**< control access to #me_rpages */
#define FDS_ERPAGE_SIZE	16384
#define FDS_ERPAGE_MAX	(FDS_ERPAGE_SIZE-1)
	unsigned int me_rpcheck;
#endif
	void		*me_userctx;	 /**< User-settable context */
	FDS_assert_func *me_assert_func; /**< Callback for assertion failures */
};

namespace fds::internal {

/*============================================================================
 * FDS_metabuf Union
 *============================================================================*/

// Stack-allocated buffer for building meta pages before writing to disk.
// Union layout ensures proper alignment for both page header and meta content.
/** Buffer for a stack-allocated meta page.
 *	The members define size and alignment, and silence type
 *	aliasing warnings.  They are not used directly; that could
 *	mean incorrectly using several union members in parallel.
 */
union FDS_metabuf {
	FDS_page	mb_page;
	struct {
		char		mm_pad[PAGEHDRSZ];
		FDS_meta	mm_meta;
	} mb_metabuf;
};

} // namespace fds::internal

/*============================================================================
 * Windows Security Globals
 *============================================================================*/

#ifdef _WIN32
extern SECURITY_DESCRIPTOR fds_null_sd;
extern SECURITY_ATTRIBUTES fds_all_sa;
extern int fds_sec_inited;
#endif

namespace fds::internal {

/*============================================================================
 * PID Lock Operations
 *============================================================================*/

// Operations for reader liveness checking: Pidset acquires a lock for the
// current process, Pidcheck tests if another process still holds its lock.
// On POSIX, maps to F_SETLK/F_GETLK fcntl operations; on Windows, uses handles.
/** Operations for reader_pid() */
#if !(FDS_PIDLOCK)		/* Currently the same as defined(_WIN32) */
enum Pidlock_op {
	Pidset, Pidcheck
};
#else
enum Pidlock_op {
	Pidset = F_SETLK, Pidcheck = F_GETLK
};
#endif

} // namespace fds::internal

// Bring Pidlock_op and its values into global scope
using fds::internal::Pidlock_op;
using fds::internal::Pidset;
using fds::internal::Pidcheck;

namespace fds::internal {

/*============================================================================
 * Internal Environment Function Declarations
 *============================================================================*/

/** Set or check a pid lock.
 * Set returns 0 on success.
 * Check returns 0 if the process is certainly dead, nonzero if it may
 * be alive (the lock exists or an error happened so we do not know).
 *
 * @param[in] env The environment handle.
 * @param[in] op The operation (Pidset or Pidcheck).
 * @param[in] pid The process ID to set/check.
 * @return 0 on success/process dead, non-zero on error/process alive.
 */
int reader_pid(FDS_db *env, enum Pidlock_op op, FDS_PID_T pid);

/*============================================================================
 * Environment Flags
 *============================================================================*/

/** Flags changeable at runtime with fds_db_set_flags() */
#define	CHANGEABLE	(FDS_NOSYNC|FDS_NOMETASYNC|FDS_MAPASYNC|FDS_NOMEMINIT)

/** Flags not changeable at runtime */
#define	CHANGELESS	(FDS_FIXEDMAP|FDS_NOSUBDIR|FDS_RDONLY| \
	FDS_WRITEMAP|FDS_NOTLS|FDS_NOLOCK|FDS_NORDAHEAD|FDS_PREVSNAPSHOT)

} // namespace fds::internal (internal functions - part 1, before fds_fopen_type)

/*============================================================================
 * Filename Types and Functions (for file operations)
 *============================================================================*/

namespace fds::internal {

// Native filename character type: wchar_t on Windows (UTF-16), char on Unix.
// Used by FDS_name and fopen for cross-platform file operations.
#ifdef _WIN32
typedef wchar_t	fds_nchar_t;
#else
/** Character type for file names: char on Unix, wchar_t on Windows */
typedef char	fds_nchar_t;
#endif

// Filename wrapper for cross-platform path handling. Stores the base path
// with room for suffix appending (e.g., "-lock"). On Windows, converts
// UTF-8 to UTF-16; on Unix, stores char* directly. Free with fds_fname_destroy().
/** Filename - string of #fds_nchar_t[] */
struct FDS_name {
	int mn_len;					/**< Length  */
	int mn_alloced;				/**< True if #mn_val was malloced */
	fds_nchar_t	*mn_val;		/**< Contents */
};

/** Max string length in #fds_suffixes[] */
constexpr int FDS_SUFFLEN = 9;

} // namespace fds::internal

#ifdef _WIN32
# define FDS_FNAME(str)	L##str
#else
# define FDS_FNAME(str)	str		/**< #fds_nchar_t[] string literal */
#endif

/** Destroy \b fname from #fname_init() */
#define fds_fname_destroy(fname) \
	do { if ((fname).mn_alloced) free((fname).mn_val); } while (0)

#ifdef O_CLOEXEC /* POSIX.1-2008: Set FD_CLOEXEC atomically at open() */
# define FDS_CLOEXEC		O_CLOEXEC
#else
# define FDS_CLOEXEC		0
#endif

namespace fds::internal {

// File open modes for LMDB's different file handles: data file (RDONLY/RDWR),
// meta file (META with sync flags), lock file (LOCKS), and backup (COPY).
// On POSIX, values encode actual O_* flags; on Windows, they're symbolic.
/** File type, access mode etc. for #fopen() */
enum fds_fopen_type {
#ifdef _WIN32
	FDS_O_RDONLY, FDS_O_RDWR, FDS_O_OVERLAPPED, FDS_O_META, FDS_O_COPY, FDS_O_LOCKS
#else
	/* A comment in fopen() explains some O_* flag choices. */
	FDS_O_RDONLY= O_RDONLY,                            /**< for RDONLY me_fd */
	FDS_O_RDWR  = O_RDWR  |O_CREAT,                    /**< for me_fd */
	FDS_O_META  = O_WRONLY|FDS_DSYNC     |FDS_CLOEXEC, /**< for me_mfd */
	FDS_O_COPY  = O_WRONLY|O_CREAT|O_EXCL|FDS_CLOEXEC, /**< for #fds_db_copy() */
	/** Bitmask for open() flags in enum #fds_fopen_type.  The other bits
	 * distinguish otherwise-equal FDS_O_* constants from each other.
	 */
	FDS_O_MASK  = FDS_O_RDWR|FDS_CLOEXEC | FDS_O_RDONLY|FDS_O_META|FDS_O_COPY,
	FDS_O_LOCKS = FDS_O_RDWR|FDS_CLOEXEC | ((FDS_O_MASK+1) & ~FDS_O_MASK) /**< for me_lfd */
#endif
};

} // namespace fds::internal

// Bring fds_fopen_type and its values into global scope
using fds::internal::fds_fopen_type;
using fds::internal::FDS_O_RDONLY;
using fds::internal::FDS_O_RDWR;
using fds::internal::FDS_O_META;
using fds::internal::FDS_O_COPY;
using fds::internal::FDS_O_LOCKS;
#ifdef _WIN32
using fds::internal::FDS_O_OVERLAPPED;
#else
using fds::internal::FDS_O_MASK;
#endif

// Bring filename types into global scope
using fds::internal::fds_nchar_t;
using fds::internal::FDS_name;
using fds::internal::FDS_SUFFLEN;

namespace fds::internal {

/*============================================================================
 * Environment Lifecycle Function Declarations
 *============================================================================*/

/** Set up filename + scratch area for filename suffix, for opening files.
 * It should be freed with #fds_fname_destroy().
 * On Windows, paths are converted from char *UTF-8 to wchar_t *UTF-16.
 */
int fname_init(const char *path, unsigned envflags, FDS_name *fname);

/** Open an LMDB file.
 * @param[in] env	The LMDB environment.
 * @param[in,out] fname	Path from from #fname_init().  A suffix is
 * appended if necessary to create the filename, without changing mn_len.
 * @param[in] which	Determines file type, access mode, etc.
 * @param[in] mode	The Unix permissions for the file, if we create it.
 * @param[out] res	Resulting file handle.
 * @return 0 on success, non-zero on failure.
 */
int fopen(const FDS_db *env, FDS_name *fname,
	enum fds_fopen_type which, fds::mode_t mode,
	HANDLE *res);

/** Get the size of an open file.
 * @param[in] fd The file handle.
 * @param[out] size The size of the file.
 * @return 0 on success, non-zero on failure.
 */
int fsize(HANDLE fd, fds::size_t *size);

/** Map the database file.
 * @param[in] env The environment handle.
 * @param[in] addr The address to map at (or NULL).
 * @return 0 on success, non-zero on failure.
 */
int db_map(FDS_db *env, void *addr);

#ifdef _WIN32
/** @brief Map a result from an NTAPI call to WIN32. */
DWORD nt2win32(NTSTATUS st);

/** Convert UTF-8 to UTF-16 (Windows only) */
int utf8_to_utf16(const char *src, FDS_name *dst, int xtra);
#endif

/*============================================================================
 * Meta Page and Sync Function Declarations
 *============================================================================*/

/** Synchronize data buffers to disk.
 * This is a lower-level function that takes an explicit page count.
 * @param[in] env The environment handle.
 * @param[in] force Force a synchronous flush even if FDS_NOSYNC is set.
 * @param[in] numpgs Number of pages to sync.
 * @return 0 on success, non-zero on failure.
 */
int db_sync0(FDS_db *env, int force, pgno_t numpgs);

/** Write transaction meta data to commit the transaction.
 * Called by fds_txn_commit (in mdb_txn.inc).
 * @param[in] txn The transaction handle.
 * @return 0 on success, non-zero on failure.
 */
int db_write_meta(FDS_txn *txn);

/*============================================================================
 * Locking and Setup Function Declarations
 *============================================================================*/

/** Release a reader thread's slot in the reader lock table.
 * This function is called automatically when a thread exits.
 * @param[in] ptr This points to the slot in the reader lock table.
 */
void db_reader_dest(void *ptr);

/** Downgrade the exclusive lock on the region back to shared.
 * @param[in] env The environment handle.
 * @param[in,out] excl Lock state: -1 none, 0 shared, 1 exclusive.
 * @return 0 on success, non-zero on failure.
 */
int db_share_locks(FDS_db *env, int *excl);

/** Try to get exclusive lock, otherwise shared.
 * Maintain *excl = -1: no/unknown lock, 0: shared, 1: exclusive.
 * @param[in] env The environment handle.
 * @param[in,out] excl Lock state: -1 none, 0 shared, 1 exclusive.
 * @return 0 on success, non-zero on failure.
 */
int db_excl_lock(FDS_db *env, int *excl);

/** Open and/or initialize the lock region for the environment.
 * @param[in] env The LMDB environment.
 * @param[in] fname Filename + scratch area, from #fname_init().
 * @param[in] mode The Unix permissions for the file, if we create it.
 * @param[in,out] excl In -1, out lock type: -1 none, 0 shared, 1 exclusive
 * @return 0 on success, non-zero on failure.
 */
int db_setup_locks(FDS_db *env, FDS_name *fname, int mode, int *excl);

/*============================================================================
 * MUTEXNAME Macro - used by locking functions and fds_db_close
 *============================================================================*/

#ifdef FDS_USE_HASH
/** Return env->me_mutexname after filling in ch ('r'/'w') for convenience */
#define MUTEXNAME(env, ch) ( \
		(void) ((env)->me_mutexname[sizeof(MUTEXNAME_PREFIX)-1] = (ch)), \
		(env)->me_mutexname)
#endif

/*============================================================================
 * Environment Open/Close Function Declarations
 *============================================================================*/

/** Further setup required for opening an LMDB environment.
 * Called by fds_db_open() after file operations.
 * @param[in] env The environment handle.
 * @param[in] prev Whether to use the previous (backup) meta page.
 * @return 0 on success, non-zero on failure.
 */
int db_open2(FDS_db *env, int prev);

} // namespace fds::internal (before Windows TLS globals)

/*============================================================================
 * Windows TLS Callback Infrastructure Declarations (global scope)
 *============================================================================*/

#ifdef _WIN32
/** Maximum number of TLS keys for environments.
 * Windows supports up to 1088 keys. Let's assume nobody opens more than 64
 * environments in a single process, for now. They can override this if needed.
 */
#ifndef MAX_TLS_KEYS
#define MAX_TLS_KEYS	64
#endif

/** Array of TLS keys for thread cleanup callback. */
extern pthread_key_t fds_tls_keys[MAX_TLS_KEYS];

/** Number of active TLS keys. */
extern int fds_tls_nkeys;
#endif /* _WIN32 */

namespace fds::internal {

/*============================================================================
 * Environment Statistics Function Declarations
 *============================================================================*/

/** Common code for #fds_table_stat() and #fds_db_stat().
 * @param[in] env The environment to operate in.
 * @param[in] db The #FDS_dbi record containing the stats to return.
 * @param[out] arg The address of an #FDS_stat structure to receive the stats.
 * @return 0, this function always succeeds.
 */
int table_stat0(FDS_db *env, FDS_dbi *db, FDS_stat *arg);

/*============================================================================
 * Reader Management Function Declarations
 *============================================================================*/

/** Insert pid into list if not already present.
 * @param[in,out] ids Array of PIDs with count at index 0.
 * @param[in] pid The PID to insert.
 * @return 0 on success, -1 if already present.
 */
int pid_insert(FDS_PID_T *ids, FDS_PID_T pid);

/** As #fds_reader_check(). \b rlocked is set if caller locked #me_rmutex.
 * @param[in] env The environment handle.
 * @param[in] rlocked Whether caller already holds the reader mutex.
 * @param[out] dead Number of stale readers cleared.
 * @return 0 on success, non-zero on failure.
 */
int reader_check0(FDS_db *env, int rlocked, int *dead);

} // namespace fds::internal

/*============================================================================
 * Backward Compatibility - bring internal functions into global scope
 *============================================================================*/

// Note: FDS_db is NOT in namespace - it's part of public API (declared in fds.h)
// Other types (Pidlock_op, fds_fopen_type, FDS_name, etc.) are brought into
// global scope near their definitions above.
using fds::internal::FDS_metabuf;

// Bring internal functions into global scope for backward compatibility
using fds::internal::reader_pid;
using fds::internal::fname_init;
using fds::internal::fopen;
using fds::internal::fsize;
using fds::internal::db_map;
#ifdef _WIN32
using fds::internal::nt2win32;
using fds::internal::utf8_to_utf16;
#endif
using fds::internal::db_sync0;
using fds::internal::db_write_meta;
using fds::internal::db_reader_dest;
using fds::internal::db_share_locks;
using fds::internal::db_excl_lock;
using fds::internal::db_setup_locks;
using fds::internal::db_open2;
using fds::internal::table_stat0;
using fds::internal::pid_insert;
using fds::internal::reader_check0;
