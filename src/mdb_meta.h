/** @file mdb_meta.h
 *	@brief LMDB Meta Page Structures and Operations
 *
 *	This header contains the database info structures (MDB_db),
 *	meta page structures (MDB_meta), database index constants,
 *	and declarations for meta page functions.
 *
 *	Note: MDB_metabuf remains in mdb.cpp as it depends on MDB_page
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

#include "mdb_internal.h"

/*============================================================================
 * Database Info Structure
 *============================================================================*/

// Purpose: Stores B-tree statistics and root pointer for a single database (sub-tree).
// Public: Read md_entries for record count, md_root for root page (P_INVALID if empty).
// Internal: Embedded in MDB_meta for FREE_DBI and MAIN_DBI; stored as node data for named DBs.
	/** Information about a single database in the environment. */
typedef struct MDB_db {
	uint32_t	md_pad;		/**< also ksize for LEAF2 pages */
	uint16_t	md_flags;	/**< @ref mdb_dbi_open */
	uint16_t	md_depth;	/**< depth of this tree */
	pgno_t		md_branch_pages;	/**< number of internal pages */
	pgno_t		md_leaf_pages;		/**< number of leaf pages */
	pgno_t		md_overflow_pages;	/**< number of overflow pages */
	mdb_size_t	md_entries;		/**< number of data items */
	pgno_t		md_root;		/**< the root page of this tree */
} MDB_db;

#define MDB_VALID	0x8000		/**< DB handle is valid, for me_dbflags */
#define PERSISTENT_FLAGS	(0xffff & ~(MDB_VALID))
	/** #mdb_dbi_open() flags */
#define VALID_FLAGS	(MDB_REVERSEKEY|MDB_DUPSORT|MDB_INTEGERKEY|MDB_DUPFIXED|\
	MDB_INTEGERDUP|MDB_REVERSEDUP|MDB_CREATE)

/*============================================================================
 * Database Index Constants
 *============================================================================*/

// Purpose: Built-in database indices in mm_dbs[] array
	/** Handle for the DB used to track free pages. */
constexpr MDB_dbi FREE_DBI = 0;
	/** Handle for the default DB. */
constexpr MDB_dbi MAIN_DBI = 1;
	/** Number of DBs in metapage (free and main) - also hardcoded elsewhere */
constexpr int CORE_DBS = 2;

	/** Number of meta pages - also hardcoded elsewhere */
constexpr int NUM_METAS = 2;

/*============================================================================
 * Meta Page Structure
 *============================================================================*/

// Purpose: Root of database snapshot stored in pages 0 and 1 (ping-pong commit).
// Public: mm_txnid identifies snapshot version; mm_dbs[] contains FREE_DBI and MAIN_DBI roots.
// Internal: Transaction N commits to page N%2. mm_last_pg bounds valid page range.
//   mm_psize/mm_flags are aliased through mm_dbs[FREE_DBI].md_pad/md_flags.
	/** Meta page content.
	 *	A meta page is the start point for accessing a database snapshot.
	 *	Pages 0-1 are meta pages. Transaction N writes meta page #(N % 2).
	 */
typedef struct MDB_meta {
		/** Stamp identifying this as an LMDB file. It must be set
		 *	to #MDB_MAGIC. */
	uint32_t	mm_magic;
		/** Version number of this file. Must be set to #MDB_DATA_VERSION. */
	uint32_t	mm_version;
#ifdef MDB_VL32
	union {		/* always zero since we don't support fixed mapping in MDB_VL32 */
		MDB_ID	mmun_ull;
		void *mmun_address;
	} mm_un;
#define	mm_address mm_un.mmun_address
#else
	void		*mm_address;		/**< address for fixed mapping */
#endif
	mdb_size_t	mm_mapsize;			/**< size of mmap region */
	MDB_db		mm_dbs[CORE_DBS];	/**< first is free space, 2nd is main db */
	/** The size of pages used in this DB */
#define	mm_psize	mm_dbs[FREE_DBI].md_pad
	/** Any persistent environment flags. @ref mdb_env */
#define	mm_flags	mm_dbs[FREE_DBI].md_flags
	/** Last used page in the datafile.
	 *	Actually the file may be shorter if the freeDB lists the final pages.
	 */
	pgno_t		mm_last_pg;
	volatile txnid_t	mm_txnid;	/**< txnid that committed this page */
} MDB_meta;

/*============================================================================
 * Meta Page Functions
 *
 * Note: Function implementations remain in mdb.cpp for now as they require
 * access to MDB_env which is not yet extracted. They will be moved to
 * mdb_meta.cpp when MDB_env is extracted to mdb_env.h.
 *============================================================================*/

/* Forward declaration - full definition in mdb.cpp */
struct MDB_env;

/** Read the environment parameters of a DB environment from the meta pages.
 * @param[in] env the environment handle
 * @param[in] prev whether to read the backup meta page
 * @param[out] meta address of where to store the meta information
 * @return 0 on success, non-zero on failure.
 */
int ESECT mdb_env_read_header(MDB_env *env, int prev, MDB_meta *meta);

/** Pick the meta page with the newest txnid (or oldest if MDB_PREVSNAPSHOT).
 * @param[in] env the environment handle
 * @return pointer to the chosen meta page
 */
MDB_meta *mdb_env_pick_meta(const MDB_env *env);

/** Fill in most of the zeroed #MDB_meta for an empty database environment.
 * @param[in] env the environment handle
 * @param[in,out] meta the meta structure to initialize
 */
void ESECT mdb_env_init_meta0(MDB_env *env, MDB_meta *meta);

/** Write the environment parameters of a freshly created DB environment.
 * @param[in] env the environment handle
 * @param[in] meta the #MDB_meta to write
 * @return 0 on success, non-zero on failure.
 */
int ESECT mdb_env_init_meta(MDB_env *env, MDB_meta *meta);
