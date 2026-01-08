/** @file mdb_freelist.h
 *	@brief LMDB Freelist Management
 *
 *	This header contains declarations for freelist and loose page management,
 *	including saving the freelist during commit and overflow page operations.
 *
 *	Note: Function implementations remain in mdb.cpp for now as they require
 *	access to cursor, page, and environment operations which are not yet
 *	extracted. They will be moved to mdb_freelist.cpp when those modules
 *	are extracted.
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
 * Forward Declarations
 *============================================================================*/

/* Full definitions in mdb.cpp (will be extracted later) */
struct MDB_txn;
struct MDB_cursor;
struct MDB_page;

/*============================================================================
 * Freelist Functions
 *
 * Note: Function implementations remain in mdb_core.cpp for now as they require
 * access to MDB_cursor, MDB_txn, MDB_page, and MDB_env internals which are
 * not yet extracted. They will be moved to mdb_freelist.cpp when the page
 * and cursor modules are extracted.
 *============================================================================*/

// Purpose: Persist freed page list to freeDB during transaction commit.
// Public: Called internally by mdb_txn_commit(). Not for external use.
// Internal: Iterates until freelist stabilizes (writing may require new pages).
/** Save the freelist as of this transaction to the freeDB.
 * This changes the freelist. Keep trying until it stabilizes.
 *
 * When (MDB_DEVEL) & 2, the changes do not affect #mdb_page_alloc(),
 * it then uses the transaction's original snapshot of the freeDB.
 *
 * @param[in] txn the transaction handle
 * @return 0 on success, non-zero on failure.
 */
int mdb_freelist_save(MDB_txn *txn);

// Purpose: Return multi-page overflow record to the free page pool.
// Public: Called when deleting large data nodes. mp must be overflow page header.
// Internal: Adds all pages in overflow chain to mt_free_pgs or mt_loose_pgs depending on origin.
/** Free an overflow page.
 * Return overflow pages to the freelist or add to mt_free_pgs.
 *
 * @param[in] mc cursor pointing to the page
 * @param[in] mp the overflow page to free
 * @return 0 on success, non-zero on failure.
 */
int mdb_ovpage_free(MDB_cursor *mc, MDB_page *mp);

// Purpose: Allocate page(s) for writing; reuses free pages or extends file.
// Public: Returns zeroed page(s) ready for use. num > 1 for overflow pages (contiguous).
// Internal: Priority: loose pages > me_pghead > freeDB records > extend mt_next_pgno.
//   Maintains me_pglast cursor into freeDB. Sets MDB_TXN_ERROR on failure.
/** Allocate page numbers and memory for writing.
 * Maintain me_pglast, me_pghead and mt_next_pgno.
 *
 * If there are free pages available from older transactions, they
 * are re-used first. Otherwise allocate a new page at mt_next_pgno.
 *
 * @param[in] mc cursor handle identifying the transaction and database
 * @param[in] num the number of pages to allocate
 * @param[out] mp Address of the allocated page(s)
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_alloc(MDB_cursor *mc, int num, MDB_page **mp);

// Purpose: Determine which freeDB records can be safely recycled.
// Public: Returns minimum txnid from reader table. Pages freed before this are reusable.
// Internal: Scans mti_readers[] array. Result cached in me_pgoldest for efficiency.
/** Find oldest txnid still referenced.
 * Expects txn->mt_txnid > 0.
 *
 * @param[in] txn the transaction handle
 * @return the oldest transaction ID still in use
 */
txnid_t mdb_find_oldest(MDB_txn *txn);
