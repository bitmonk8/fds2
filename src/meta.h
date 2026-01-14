/** @file mdb_meta.h
 *	@brief LMDB Meta Page Structures and Operations
 *
 *	This header contains the database info structures (FDS_dbi),
 *	meta page structures (FDS_meta), database index constants,
 *	and declarations for meta page functions.
 *
 *	Note: FDS_metabuf remains in mdb.cpp as it depends on FDS_page
 *	which will be extracted in a later phase (mdb_page.h).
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

namespace fds::internal {

/*============================================================================
 * Database Info Structure
 *============================================================================*/

// Purpose: Stores B-tree statistics and root pointer for a single database (sub-tree).
// Public: Read md_entries for record count, md_root for root page (P_INVALID if empty).
// Internal: Embedded in FDS_meta for FREE_TID and MAIN_TID; stored as node data for named DBs.
	/** Information about a single database in the environment. */
struct FDS_dbi {
	uint32_t	md_pad;		/**< also ksize for LEAF2 pages */
	uint16_t	md_flags;	/**< @ref fds_table_open */
	uint16_t	md_depth;	/**< depth of this tree */
	pgno_t		md_branch_pages;	/**< number of internal pages */
	pgno_t		md_leaf_pages;		/**< number of leaf pages */
	pgno_t		md_overflow_pages;	/**< number of overflow pages */
	fds_size_t	md_entries;		/**< number of data items */
	pgno_t		md_root;		/**< the root page of this tree */
};

} // namespace fds::internal

#define FDS_VALID	0x8000		/**< DB handle is valid, for me_dbflags */
#define PERSISTENT_FLAGS	(0xffff & ~(FDS_VALID))
	/** #fds_table_open() flags */
#define VALID_FLAGS	(FDS_REVERSEKEY|FDS_DUPSORT|FDS_INTEGERKEY|FDS_DUPFIXED|\
	FDS_INTEGERDUP|FDS_REVERSEDUP|FDS_CREATE)

namespace fds::internal {

/*============================================================================
 * Database Index Constants
 *============================================================================*/

// Purpose: Built-in database indices in mm_dbs[] array
	/** Handle for the DB used to track free pages. */
constexpr FDS_tid FREE_TID = 0;
	/** Handle for the default DB. */
constexpr FDS_tid MAIN_TID = 1;
	/** Number of DBs in metapage (free and main) - also hardcoded elsewhere */
constexpr int CORE_DBS = 2;

	/** Number of meta pages - also hardcoded elsewhere */
constexpr int NUM_METAS = 2;

/*============================================================================
 * Meta Page Structure
 *============================================================================*/

// Purpose: Root of database snapshot stored in pages 0 and 1 (ping-pong commit).
// Public: mm_txnid identifies snapshot version; mm_dbs[] contains FREE_TID and MAIN_TID roots.
// Internal: Transaction N commits to page N%2. mm_last_pg bounds valid page range.
//   mm_psize/mm_flags are aliased through mm_dbs[FREE_TID].md_pad/md_flags.
	/** Meta page content.
	 *	A meta page is the start point for accessing a database snapshot.
	 *	Pages 0-1 are meta pages. Transaction N writes meta page #(N % 2).
	 */
struct FDS_meta {
		/** Stamp identifying this as an LMDB file. It must be set
		 *	to #FDS_MAGIC. */
	uint32_t	mm_magic;
		/** Version number of this file. Must be set to #FDS_DATA_VERSION. */
	uint32_t	mm_version;
#ifdef FDS_VL32
	union {		/* always zero since we don't support fixed mapping in FDS_VL32 */
		FDS_ID	mmun_ull;
		void *mmun_address;
	} mm_un;
#define	mm_address mm_un.mmun_address
#else
	void		*mm_address;		/**< address for fixed mapping */
#endif
	fds_size_t	mm_mapsize;			/**< size of mmap region */
	FDS_dbi		mm_dbs[CORE_DBS];	/**< first is free space, 2nd is main db */
	/** The size of pages used in this DB */
#define	mm_psize	mm_dbs[FREE_TID].md_pad
	/** Any persistent environment flags. @ref mdb_env */
#define	mm_flags	mm_dbs[FREE_TID].md_flags
	/** Last used page in the datafile.
	 *	Actually the file may be shorter if the freeDB lists the final pages.
	 */
	pgno_t		mm_last_pg;
	volatile txnid_t	mm_txnid;	/**< txnid that committed this page */
};

} // namespace fds::internal

/*============================================================================
 * Meta Page Functions
 *
 * Note: Function implementations remain in mdb.cpp for now as they require
 * access to FDS_db which is not yet extracted. They will be moved to
 * mdb_meta.cpp when FDS_db is extracted to mdb_env.h.
 *============================================================================*/

/* Forward declaration - full definition in env.h (at global scope for now) */
struct FDS_db;

/** Read the environment parameters of a DB environment from the meta pages.
 * @param[in] env the environment handle
 * @param[in] prev whether to read the backup meta page
 * @param[out] meta address of where to store the meta information
 * @return 0 on success, non-zero on failure.
 */
int ESECT fds_db_read_header(FDS_db *env, int prev, fds::internal::FDS_meta *meta);

/** Pick the meta page with the newest txnid (or oldest if FDS_PREVSNAPSHOT).
 * @param[in] env the environment handle
 * @return pointer to the chosen meta page
 */
fds::internal::FDS_meta *fds_db_pick_meta(const FDS_db *env);

/** Fill in most of the zeroed #FDS_meta for an empty database environment.
 * @param[in] env the environment handle
 * @param[in,out] meta the meta structure to initialize
 */
void ESECT fds_db_init_meta0(FDS_db *env, fds::internal::FDS_meta *meta);

/** Write the environment parameters of a freshly created DB environment.
 * @param[in] env the environment handle
 * @param[in] meta the #FDS_meta to write
 * @return 0 on success, non-zero on failure.
 */
int ESECT fds_db_init_meta(FDS_db *env, fds::internal::FDS_meta *meta);

// Backward compatibility - will be removed after full namespace migration
using fds::internal::FDS_dbi;
using fds::internal::FDS_meta;
using fds::internal::FREE_TID;
using fds::internal::MAIN_TID;
using fds::internal::CORE_DBS;
using fds::internal::NUM_METAS;
