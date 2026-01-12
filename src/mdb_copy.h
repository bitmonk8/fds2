/** @file mdb_copy.h
 *	@brief LMDB Database Copy/Backup Operations
 *
 *	This header contains the mdb_copy structure for managing backup
 *	operations and declarations for copy-related functions.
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
#include "mdb_platform.h"  /* For pthread_mutex_t, pthread_cond_t on Windows */

#include <atomic>

/*============================================================================
 * Copy Operation Constants
 *============================================================================*/

/** Default size of copy buffer */
#ifndef MDB_WBUF
constexpr size_t MDB_WBUF = (1024*1024);
#endif

/** Flag indicating #mdb_env_copyfd1() is done reading */
#define MDB_EOF		0x10

/*============================================================================
 * Copy State Structure
 *============================================================================*/

/* Forward declarations */
struct MDB_env;
struct MDB_txn;

	/** State needed for a double-buffering compacting copy. */
struct mdb_copy {
	MDB_env *mc_env;
	MDB_txn *mc_txn;
	pthread_mutex_t mc_mutex;
	pthread_cond_t mc_cond;	/**< Condition variable for #mc_new */
	char *mc_wbuf[2];
	char *mc_over[2];
	size_t mc_wlen[2];
	size_t mc_olen[2];
	pgno_t mc_next_pgno;
	HANDLE mc_fd;
	int mc_toggle;			/**< Buffer number in provider */
	int mc_new;				/**< (0-2 buffers to write) | (#MDB_EOF at end) */
	/** Error code.  Never cleared if set.  Both threads can set nonzero
	 *	to fail the copy.  Not mutex-protected, uses std::atomic for thread safety.
	 */
	std::atomic<int> mc_error;
};

/*============================================================================
 * Public Copy Function Declarations
 *
 * These functions are also declared in lmdb.h as part of the public API.
 * They are redeclared here for internal use within the library.
 *============================================================================*/

/** @brief Copy an LMDB environment to the specified path.
 * See lmdb.h for full documentation.
 */
int mdb_env_copy(MDB_env *env, const char *path);

/** @brief Copy an LMDB environment to the specified path, with options.
 * See lmdb.h for full documentation.
 */
int mdb_env_copy2(MDB_env *env, const char *path, unsigned int flags);

/** @brief Copy an LMDB environment to the specified file descriptor.
 * See lmdb.h for full documentation.
 */
int mdb_env_copyfd(MDB_env *env, HANDLE fd);

/** @brief Copy an LMDB environment to the specified file descriptor, with options.
 * See lmdb.h for full documentation.
 */
int mdb_env_copyfd2(MDB_env *env, HANDLE fd, unsigned int flags);

/*============================================================================
 * Internal Copy Function Declarations
 *============================================================================*/

/** Copy environment with compaction.
 * @param[in] env The environment handle.
 * @param[in] fd The file descriptor to copy to.
 * @return 0 on success, non-zero on failure.
 */
int ESECT mdb_env_copyfd1(MDB_env *env, HANDLE fd);

/** Copy environment as-is (no compaction).
 * @param[in] env The environment handle.
 * @param[in] fd The file descriptor to copy to.
 * @return 0 on success, non-zero on failure.
 */
int ESECT mdb_env_copyfd0(MDB_env *env, HANDLE fd);

/** Give buffer and/or #MDB_EOF to writer thread, await unused buffer.
 * @param[in] my control structure.
 * @param[in] adjust (1 to hand off 1 buffer) | (MDB_EOF when ending).
 * @return Error code from writer thread.
 */
int ESECT mdb_env_cthr_toggle(mdb_copy *my, int adjust);

/** Depth-first tree traversal for compacting copy.
 * @param[in] my control structure.
 * @param[in,out] pg database root.
 * @param[in] flags includes #F_DUPDATA if it is a sorted-duplicate sub-DB.
 * @return 0 on success, non-zero on failure.
 */
int ESECT mdb_env_cwalk(mdb_copy *my, pgno_t *pg, int flags);
