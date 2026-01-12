/** @file mdb_env.h
 *	@brief LMDB Environment Structure Definition
 *
 *	This header contains the MDB_env struct definition which represents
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

#include "mdb_internal.h"
#include "mdb_lock.h"      /* For MDB_txninfo, mdb_mutex_t */
#include "mdb_meta.h"      /* For MDB_meta, MDB_pgstate */
#include "mdb_txn.h"       /* For MDB_txn, MDB_dbx */
#include "mdb_page.h"      /* For MDB_page */

#include <atomic>

/*============================================================================
 * Environment Structure
 *============================================================================*/

// Central coordinator for an LMDB database instance, holding file handles,
// memory maps, configuration, and shared state. One MDB_env per open database
// directory; shared across threads but not processes.
	/** The database environment. */
struct MDB_env {
	HANDLE		me_fd;		/**< The main data file */
	HANDLE		me_lfd;		/**< The lock file */
	HANDLE		me_mfd;		/**< For writing and syncing the meta pages */
#ifdef _WIN32
#ifdef MDB_VL32
	HANDLE		me_fmh;		/**< File Mapping handle */
#endif /* MDB_VL32 */
	HANDLE		me_ovfd;	/**< Overlapped/async with write-through file handle */
#endif /* _WIN32 */
	/** Failed to update the meta page. Probably an I/O error. */
#define	MDB_FATAL_ERROR	0x80000000U
	/** Some fields are initialized. */
#define	MDB_ENV_ACTIVE	0x20000000U
	/** me_txkey is set */
#define	MDB_ENV_TXKEY	0x10000000U
	/** fdatasync is unreliable */
#define	MDB_FSYNCONLY	0x08000000U
	uint32_t 	me_flags;		/**< @ref mdb_env */
	unsigned int	me_psize;	/**< DB page size, inited from me_os_psize */
	unsigned int	me_os_psize;	/**< OS page size, from #GET_PAGESIZE */
	unsigned int	me_maxreaders;	/**< size of the reader table */
	/** Max #MDB_txninfo.%mti_numreaders of interest to #mdb_env_close() */
	std::atomic<int>	me_close_readers;
	MDB_dbi		me_numdbs;		/**< number of DBs opened */
	MDB_dbi		me_maxdbs;		/**< size of the DB table */
	MDB_PID_T	me_pid;		/**< process ID of this env */
	char		*me_path;		/**< path to the DB files */
	char		*me_map;		/**< the memory map of the data file */
	MDB_txninfo	*me_txns;		/**< the memory map of the lock file or NULL */
	MDB_meta	*me_metas[NUM_METAS];	/**< pointers to the two meta pages */
	void		*me_pbuf;		/**< scratch area for DUPSORT put() */
	MDB_txn		*me_txn;		/**< current write transaction */
	MDB_txn		*me_txn0;		/**< prealloc'd write transaction */
	mdb_size_t	me_mapsize;		/**< size of the data memory map */
	MDB_OFF_T	me_size;		/**< current file size */
	pgno_t		me_maxpg;		/**< me_mapsize / me_psize */
	MDB_dbx		*me_dbxs;		/**< array of static DB info */
	uint16_t	*me_dbflags;	/**< array of flags from MDB_db.md_flags */
	unsigned int	*me_dbiseqs;	/**< array of dbi sequence numbers */
	pthread_key_t	me_txkey;	/**< thread-key for readers */
	txnid_t		me_pgoldest;	/**< ID of oldest reader last time we looked */
	MDB_pgstate	me_pgstate;		/**< state of old pages from freeDB */
#	define		me_pglast	me_pgstate.mf_pglast
#	define		me_pghead	me_pgstate.mf_pghead
	MDB_page	*me_dpages;		/**< list of malloc'd blocks for re-use */
	/** IDL of pages that became unused in a write txn */
	MDB_IDL		me_free_pgs;
	/** ID2L of pages written during a write txn. Length MDB_IDL_UM_SIZE. */
	MDB_ID2L	me_dirty_list;
	/** Max number of freelist items that can fit in a single overflow page */
	int			me_maxfree_1pg;
	/** Max size of a node on a page */
	unsigned int	me_nodemax;
#if !(MDB_MAXKEYSIZE)
	unsigned int	me_maxkey;	/**< max size of a key */
#endif
	int		me_live_reader;		/**< have liveness lock in reader table */
#ifdef _WIN32
	int		me_pidquery;		/**< Used in OpenProcess */
	OVERLAPPED	*ov;			/**< Used for for overlapping I/O requests */
	int		ovs;				/**< Count of OVERLAPPEDs */
#endif
#ifdef MDB_USE_POSIX_MUTEX	/* Posix mutexes reside in shared mem */
#	define		me_rmutex	me_txns->mti_rmutex /**< Shared reader lock */
#	define		me_wmutex	me_txns->mti_wmutex /**< Shared writer lock */
#else
	mdb_mutex_t	me_rmutex;
	mdb_mutex_t	me_wmutex;
# if defined(_WIN32) || defined(MDB_USE_POSIX_SEM)
	/** Half-initialized name of mutexes, to be completed by #MUTEXNAME() */
	char		me_mutexname[sizeof(MUTEXNAME_PREFIX) + 11];
# endif
#endif
#ifdef MDB_VL32
	MDB_ID3L	me_rpages;	/**< like #mt_rpages, but global to env */
	pthread_mutex_t	me_rpmutex;	/**< control access to #me_rpages */
#define MDB_ERPAGE_SIZE	16384
#define MDB_ERPAGE_MAX	(MDB_ERPAGE_SIZE-1)
	unsigned int me_rpcheck;
#endif
	void		*me_userctx;	 /**< User-settable context */
	MDB_assert_func *me_assert_func; /**< Callback for assertion failures */
};

/*============================================================================
 * MDB_metabuf Union
 *============================================================================*/

// Stack-allocated buffer for building meta pages before writing to disk.
// Union layout ensures proper alignment for both page header and meta content.
/** Buffer for a stack-allocated meta page.
 *	The members define size and alignment, and silence type
 *	aliasing warnings.  They are not used directly; that could
 *	mean incorrectly using several union members in parallel.
 */
union MDB_metabuf {
	MDB_page	mb_page;
	struct {
		char		mm_pad[PAGEHDRSZ];
		MDB_meta	mm_meta;
	} mb_metabuf;
};

/*============================================================================
 * Windows Security Globals
 *============================================================================*/

#ifdef _WIN32
extern SECURITY_DESCRIPTOR mdb_null_sd;
extern SECURITY_ATTRIBUTES mdb_all_sa;
extern int mdb_sec_inited;
#endif

/*============================================================================
 * PID Lock Operations
 *============================================================================*/

// Operations for reader liveness checking: Pidset acquires a lock for the
// current process, Pidcheck tests if another process still holds its lock.
// On POSIX, maps to F_SETLK/F_GETLK fcntl operations; on Windows, uses handles.
/** Operations for mdb_reader_pid() */
#if !(MDB_PIDLOCK)		/* Currently the same as defined(_WIN32) */
enum Pidlock_op {
	Pidset, Pidcheck
};
#else
enum Pidlock_op {
	Pidset = F_SETLK, Pidcheck = F_GETLK
};
#endif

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
int mdb_reader_pid(MDB_env *env, enum Pidlock_op op, MDB_PID_T pid);

/*============================================================================
 * Environment Flags
 *============================================================================*/

/** Flags changeable at runtime with mdb_env_set_flags() */
#define	CHANGEABLE	(MDB_NOSYNC|MDB_NOMETASYNC|MDB_MAPASYNC|MDB_NOMEMINIT)

/** Flags not changeable at runtime */
#define	CHANGELESS	(MDB_FIXEDMAP|MDB_NOSUBDIR|MDB_RDONLY| \
	MDB_WRITEMAP|MDB_NOTLS|MDB_NOLOCK|MDB_NORDAHEAD|MDB_PREVSNAPSHOT)

/*============================================================================
 * Filename Types and Functions (for file operations)
 *============================================================================*/

// Native filename character type: wchar_t on Windows (UTF-16), char on Unix.
// Used by MDB_name and mdb_fopen for cross-platform file operations.
#ifdef _WIN32
typedef wchar_t	mdb_nchar_t;
# define MDB_NAME(str)	L##str
#else
/** Character type for file names: char on Unix, wchar_t on Windows */
typedef char	mdb_nchar_t;
# define MDB_NAME(str)	str		/**< #mdb_nchar_t[] string literal */
#endif

// Filename wrapper for cross-platform path handling. Stores the base path
// with room for suffix appending (e.g., "-lock"). On Windows, converts
// UTF-8 to UTF-16; on Unix, stores char* directly. Free with mdb_fname_destroy().
/** Filename - string of #mdb_nchar_t[] */
struct MDB_name {
	int mn_len;					/**< Length  */
	int mn_alloced;				/**< True if #mn_val was malloced */
	mdb_nchar_t	*mn_val;		/**< Contents */
};

/** Max string length in #mdb_suffixes[] */
constexpr int MDB_SUFFLEN = 9;

/** Destroy \b fname from #mdb_fname_init() */
#define mdb_fname_destroy(fname) \
	do { if ((fname).mn_alloced) free((fname).mn_val); } while (0)

#ifdef O_CLOEXEC /* POSIX.1-2008: Set FD_CLOEXEC atomically at open() */
# define MDB_CLOEXEC		O_CLOEXEC
#else
# define MDB_CLOEXEC		0
#endif

// File open modes for LMDB's different file handles: data file (RDONLY/RDWR),
// meta file (META with sync flags), lock file (LOCKS), and backup (COPY).
// On POSIX, values encode actual O_* flags; on Windows, they're symbolic.
/** File type, access mode etc. for #mdb_fopen() */
enum mdb_fopen_type {
#ifdef _WIN32
	MDB_O_RDONLY, MDB_O_RDWR, MDB_O_OVERLAPPED, MDB_O_META, MDB_O_COPY, MDB_O_LOCKS
#else
	/* A comment in mdb_fopen() explains some O_* flag choices. */
	MDB_O_RDONLY= O_RDONLY,                            /**< for RDONLY me_fd */
	MDB_O_RDWR  = O_RDWR  |O_CREAT,                    /**< for me_fd */
	MDB_O_META  = O_WRONLY|MDB_DSYNC     |MDB_CLOEXEC, /**< for me_mfd */
	MDB_O_COPY  = O_WRONLY|O_CREAT|O_EXCL|MDB_CLOEXEC, /**< for #mdb_env_copy() */
	/** Bitmask for open() flags in enum #mdb_fopen_type.  The other bits
	 * distinguish otherwise-equal MDB_O_* constants from each other.
	 */
	MDB_O_MASK  = MDB_O_RDWR|MDB_CLOEXEC | MDB_O_RDONLY|MDB_O_META|MDB_O_COPY,
	MDB_O_LOCKS = MDB_O_RDWR|MDB_CLOEXEC | ((MDB_O_MASK+1) & ~MDB_O_MASK) /**< for me_lfd */
#endif
};

/*============================================================================
 * Environment Lifecycle Function Declarations
 *============================================================================*/

/** Set up filename + scratch area for filename suffix, for opening files.
 * It should be freed with #mdb_fname_destroy().
 * On Windows, paths are converted from char *UTF-8 to wchar_t *UTF-16.
 */
int mdb_fname_init(const char *path, unsigned envflags, MDB_name *fname);

/** Open an LMDB file.
 * @param[in] env	The LMDB environment.
 * @param[in,out] fname	Path from from #mdb_fname_init().  A suffix is
 * appended if necessary to create the filename, without changing mn_len.
 * @param[in] which	Determines file type, access mode, etc.
 * @param[in] mode	The Unix permissions for the file, if we create it.
 * @param[out] res	Resulting file handle.
 * @return 0 on success, non-zero on failure.
 */
int mdb_fopen(const MDB_env *env, MDB_name *fname,
	enum mdb_fopen_type which, mdb_mode_t mode,
	HANDLE *res);

/** Get the size of an open file.
 * @param[in] fd The file handle.
 * @param[out] size The size of the file.
 * @return 0 on success, non-zero on failure.
 */
int mdb_fsize(HANDLE fd, mdb_size_t *size);

/** Map the database file.
 * @param[in] env The environment handle.
 * @param[in] addr The address to map at (or NULL).
 * @return 0 on success, non-zero on failure.
 */
int mdb_env_map(MDB_env *env, void *addr);

#ifdef _WIN32
/** @brief Map a result from an NTAPI call to WIN32. */
DWORD mdb_nt2win32(NTSTATUS st);

/** Convert UTF-8 to UTF-16 (Windows only) */
int utf8_to_utf16(const char *src, MDB_name *dst, int xtra);
#endif

/*============================================================================
 * Meta Page and Sync Function Declarations
 *============================================================================*/

/** Synchronize data buffers to disk.
 * This is a lower-level function that takes an explicit page count.
 * @param[in] env The environment handle.
 * @param[in] force Force a synchronous flush even if MDB_NOSYNC is set.
 * @param[in] numpgs Number of pages to sync.
 * @return 0 on success, non-zero on failure.
 */
int mdb_env_sync0(MDB_env *env, int force, pgno_t numpgs);

/** Write transaction meta data to commit the transaction.
 * Called by mdb_txn_commit (in mdb_txn.inc).
 * @param[in] txn The transaction handle.
 * @return 0 on success, non-zero on failure.
 */
int mdb_env_write_meta(MDB_txn *txn);

/*============================================================================
 * Locking and Setup Function Declarations
 *============================================================================*/

/** Release a reader thread's slot in the reader lock table.
 * This function is called automatically when a thread exits.
 * @param[in] ptr This points to the slot in the reader lock table.
 */
void mdb_env_reader_dest(void *ptr);

/** Downgrade the exclusive lock on the region back to shared.
 * @param[in] env The environment handle.
 * @param[in,out] excl Lock state: -1 none, 0 shared, 1 exclusive.
 * @return 0 on success, non-zero on failure.
 */
int mdb_env_share_locks(MDB_env *env, int *excl);

/** Try to get exclusive lock, otherwise shared.
 * Maintain *excl = -1: no/unknown lock, 0: shared, 1: exclusive.
 * @param[in] env The environment handle.
 * @param[in,out] excl Lock state: -1 none, 0 shared, 1 exclusive.
 * @return 0 on success, non-zero on failure.
 */
int mdb_env_excl_lock(MDB_env *env, int *excl);

/** Open and/or initialize the lock region for the environment.
 * @param[in] env The LMDB environment.
 * @param[in] fname Filename + scratch area, from #mdb_fname_init().
 * @param[in] mode The Unix permissions for the file, if we create it.
 * @param[in,out] excl In -1, out lock type: -1 none, 0 shared, 1 exclusive
 * @return 0 on success, non-zero on failure.
 */
int mdb_env_setup_locks(MDB_env *env, MDB_name *fname, int mode, int *excl);

/*============================================================================
 * MUTEXNAME Macro - used by locking functions and mdb_env_close
 *============================================================================*/

#ifdef MDB_USE_HASH
/** Return env->me_mutexname after filling in ch ('r'/'w') for convenience */
#define MUTEXNAME(env, ch) ( \
		(void) ((env)->me_mutexname[sizeof(MUTEXNAME_PREFIX)-1] = (ch)), \
		(env)->me_mutexname)
#endif

/*============================================================================
 * Environment Open/Close Function Declarations
 *============================================================================*/

/** Further setup required for opening an LMDB environment.
 * Called by mdb_env_open() after file operations.
 * @param[in] env The environment handle.
 * @param[in] prev Whether to use the previous (backup) meta page.
 * @return 0 on success, non-zero on failure.
 */
int mdb_env_open2(MDB_env *env, int prev);

/*============================================================================
 * Windows TLS Callback Infrastructure Declarations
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
extern pthread_key_t mdb_tls_keys[MAX_TLS_KEYS];

/** Number of active TLS keys. */
extern int mdb_tls_nkeys;
#endif /* _WIN32 */

/*============================================================================
 * Environment Statistics Function Declarations
 *============================================================================*/

/** Common code for #fds_table_stat() and #mdb_env_stat().
 * @param[in] env The environment to operate in.
 * @param[in] db The #MDB_db record containing the stats to return.
 * @param[out] arg The address of an #MDB_stat structure to receive the stats.
 * @return 0, this function always succeeds.
 */
int fds_table_stat0(MDB_env *env, MDB_db *db, MDB_stat *arg);

/*============================================================================
 * Reader Management Function Declarations
 *============================================================================*/

/** Insert pid into list if not already present.
 * @param[in,out] ids Array of PIDs with count at index 0.
 * @param[in] pid The PID to insert.
 * @return 0 on success, -1 if already present.
 */
int mdb_pid_insert(MDB_PID_T *ids, MDB_PID_T pid);

/** As #mdb_reader_check(). \b rlocked is set if caller locked #me_rmutex.
 * @param[in] env The environment handle.
 * @param[in] rlocked Whether caller already holds the reader mutex.
 * @param[out] dead Number of stale readers cleared.
 * @return 0 on success, non-zero on failure.
 */
int mdb_reader_check0(MDB_env *env, int rlocked, int *dead);

#ifdef MDB_ROBUST_SUPPORTED
/** Handle #LOCK_MUTEX0() failure.
 * Try to repair the lock file if the mutex owner died.
 * @param[in] env The environment handle.
 * @param[in] mutex LOCK_MUTEX0() mutex.
 * @param[in] rc LOCK_MUTEX0() error (nonzero).
 * @return 0 on success with the mutex locked, or an error code on failure.
 */
int mdb_mutex_failed(MDB_env *env, mdb_mutexref_t mutex, int rc);
#endif
