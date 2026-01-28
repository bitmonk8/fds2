// FDS Meta Page Structures and Operations
//
// This header contains the database info structures (fds::internal::FDS_dbi),
// meta page structures (FDS_meta), database index constants,
// and declarations for meta page functions.
//
// Note: FDS_metabuf remains in core.cpp as it depends on FDS_page
// which will be extracted in a later phase (page.h).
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
struct FDS_dbi {
	uint32_t	md_pad;		// also ksize for LEAF2 pages
	uint16_t	md_flags;	// table_open flags
	uint16_t	md_depth;	// depth of this tree
	pgno_t		md_branch_pages;	// number of internal pages
	pgno_t		md_leaf_pages;		// number of leaf pages
	pgno_t		md_overflow_pages;	// number of overflow pages
	fds::size_t	md_entries;		// number of data items
	pgno_t		md_root;		// the root page of this tree
};

} // namespace fds::internal

constexpr unsigned FDS_VALID = 0x8000;		// DB handle is valid, for me_dbflags
constexpr unsigned PERSISTENT_FLAGS = (0xffff & ~FDS_VALID);
// table_open() flags
constexpr unsigned VALID_FLAGS = static_cast<unsigned>(
	fds::TableFlags::ReverseKey | fds::TableFlags::DupSort |
	fds::TableFlags::IntegerKey | fds::TableFlags::DupFixed |
	fds::TableFlags::IntegerDup | fds::TableFlags::ReverseDup |
	fds::TableFlags::Create);

namespace fds::internal {

/*============================================================================
 * Database Index Constants
 *============================================================================*/

// Built-in database indices in mm_dbs[] array
constexpr fds::tid FREE_TID = 0;	// Handle for the DB used to track free pages
constexpr fds::tid MAIN_TID = 1;	// Handle for the default DB
constexpr int CORE_DBS = 2;		// Number of DBs in metapage (free and main)

constexpr int NUM_METAS = 2;	// Number of meta pages

/*============================================================================
 * Meta Page Structure
 *============================================================================*/

// Purpose: Root of database snapshot stored in pages 0 and 1 (ping-pong commit).
// Public: mm_txnid identifies snapshot version; mm_dbs[] contains FREE_TID and MAIN_TID roots.
// Internal: Transaction N commits to page N%2. mm_last_pg bounds valid page range.
//   mm_psize/mm_flags are aliased through mm_dbs[FREE_TID].md_pad/md_flags.
struct FDS_meta {
	uint32_t	mm_magic;	// Stamp identifying this as an FDS file (must be FDS_MAGIC)
	uint32_t	mm_version;	// Version number of this file (must be FDS_DATA_VERSION)
#ifdef FDS_VL32
	union {		/* always zero since we don't support fixed mapping in FDS_VL32 */
		FDS_ID	mmun_ull;
		void *mmun_address;
	} mm_un;
#define	mm_address mm_un.mmun_address
#else
	void		*mm_address;		// address for fixed mapping
#endif
	fds::size_t	mm_mapsize;			// size of mmap region
	FDS_dbi		mm_dbs[CORE_DBS];	// first is free space, 2nd is main db
#define	mm_psize	mm_dbs[FREE_TID].md_pad		// The size of pages used in this DB
#define	mm_flags	mm_dbs[FREE_TID].md_flags	// Any persistent environment flags
	// Last used page in the datafile (file may be shorter if freeDB lists final pages)
	pgno_t		mm_last_pg;
	volatile txnid_t	mm_txnid;	// txnid that committed this page
};

} // namespace fds::internal

/*============================================================================
 * Meta Page Functions
 *
 * Note: Function implementations remain in core.cpp for now as they require
 * access to fds::internal::db which is not yet extracted. They will be moved to
 * meta.cpp when fds::internal::db is extracted to env.h.
 *============================================================================*/

// Read the environment parameters of a DB environment from the meta pages
int ESECT db_read_header(fds::internal::db *env, int prev, fds::internal::FDS_meta *meta);

// Pick the meta page with the newest txnid (or oldest if FDS_PREVSNAPSHOT)
fds::internal::FDS_meta *db_pick_meta(const fds::internal::db *env);

// Fill in most of the zeroed FDS_meta for an empty database environment
void ESECT db_init_meta0(fds::internal::db *env, fds::internal::FDS_meta *meta);

// Write the environment parameters of a freshly created DB environment
int ESECT db_init_meta(fds::internal::db *env, fds::internal::FDS_meta *meta);

