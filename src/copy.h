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

#include "internal.h"
#include "platform.h"  /* For pthread_mutex_t, pthread_cond_t on Windows */

#include <atomic>

/*============================================================================
 * Copy Operation Constants
 *============================================================================*/

/** Default size of copy buffer */
#ifndef FDS_WBUF
#define FDS_WBUF (1024*1024)
#endif

/** Flag indicating #fds_db_copyfd1() is done reading */
#define FDS_EOF		0x10

/* Forward declarations */
struct FDS_db;
struct FDS_txn;

namespace fds::internal {

/*============================================================================
 * Copy State Structure
 *============================================================================*/

	/** State needed for a double-buffering compacting copy. */
struct fds_copy {
	::FDS_db *mc_env;
	::FDS_txn *mc_txn;
	pthread_mutex_t mc_mutex;
	pthread_cond_t mc_cond;	/**< Condition variable for #mc_new */
	char *mc_wbuf[2];
	char *mc_over[2];
	size_t mc_wlen[2];
	size_t mc_olen[2];
	pgno_t mc_next_pgno;
	HANDLE mc_fd;
	int mc_toggle;			/**< Buffer number in provider */
	int mc_new;				/**< (0-2 buffers to write) | (#FDS_EOF at end) */
	/** Error code.  Never cleared if set.  Both threads can set nonzero
	 *	to fail the copy.  Not mutex-protected, uses std::atomic for thread safety.
	 */
	std::atomic<int> mc_error;
};

/*============================================================================
 * Internal Copy Function Declarations
 *============================================================================*/

/** Copy environment with compaction.
 * @param[in] env The environment handle.
 * @param[in] fd The file descriptor to copy to.
 * @return 0 on success, non-zero on failure.
 */
int ESECT fds_db_copyfd1(::FDS_db *env, HANDLE fd);

/** Copy environment as-is (no compaction).
 * @param[in] env The environment handle.
 * @param[in] fd The file descriptor to copy to.
 * @return 0 on success, non-zero on failure.
 */
int ESECT fds_db_copyfd0(::FDS_db *env, HANDLE fd);

/** Give buffer and/or #FDS_EOF to writer thread, await unused buffer.
 * @param[in] my control structure.
 * @param[in] adjust (1 to hand off 1 buffer) | (FDS_EOF when ending).
 * @return Error code from writer thread.
 */
int ESECT fds_db_cthr_toggle(fds_copy *my, int adjust);

/** Depth-first tree traversal for compacting copy.
 * @param[in] my control structure.
 * @param[in,out] pg database root.
 * @param[in] flags includes #F_DUPDATA if it is a sorted-duplicate sub-DB.
 * @return 0 on success, non-zero on failure.
 */
int ESECT fds_db_cwalk(fds_copy *my, pgno_t *pg, int flags);

} // namespace fds::internal

// Bring internal types into scope for backward compatibility during migration
using fds::internal::fds_copy;
using fds::internal::fds_db_copyfd1;
using fds::internal::fds_db_copyfd0;
using fds::internal::fds_db_cthr_toggle;
using fds::internal::fds_db_cwalk;

/*============================================================================
 * Public Copy Function Declarations
 *
 * These functions are also declared in lmdb.h as part of the public API.
 * They are redeclared here for internal use within the library.
 *============================================================================*/

/** @brief Copy an LMDB environment to the specified path.
 * See lmdb.h for full documentation.
 */
int fds_db_copy(FDS_db *env, const char *path);

/** @brief Copy an LMDB environment to the specified path, with options.
 * See lmdb.h for full documentation.
 */
int fds_db_copy2(FDS_db *env, const char *path, unsigned int flags);

/** @brief Copy an LMDB environment to the specified file descriptor.
 * See lmdb.h for full documentation.
 */
int fds_db_copyfd(FDS_db *env, HANDLE fd);

/** @brief Copy an LMDB environment to the specified file descriptor, with options.
 * See lmdb.h for full documentation.
 */
int fds_db_copyfd2(FDS_db *env, HANDLE fd, unsigned int flags);
