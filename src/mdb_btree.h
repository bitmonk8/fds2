/** @file mdb_btree.h
 *	@brief LMDB B-tree Operations
 *
 *	This header contains declarations for B-tree rebalancing,
 *	page splitting, and page merging operations.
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
#include "mdb_page.h"
#include "mdb_node.h"

/*============================================================================
 * B-tree Operation Declarations
 *============================================================================*/

/** Merge one page into another.
 * The nodes from the page pointed to by \b csrc will be copied to the page
 * pointed to by \b cdst and then the \b csrc page will be freed.
 * @param[in] csrc Cursor pointing to the source page.
 * @param[in] cdst Cursor pointing to the destination page.
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_merge(MDB_cursor *csrc, MDB_cursor *cdst);

/** Rebalance the tree after a delete operation.
 * @param[in] mc Cursor pointing to the page where rebalancing should begin.
 * @return 0 on success, non-zero on failure.
 */
int mdb_rebalance(MDB_cursor *mc);

/** Split a page and insert a new node.
 * Set #MDB_TXN_ERROR on failure.
 * @param[in,out] mc Cursor pointing to the page and desired insertion index.
 * The cursor will be updated to point to the actual page and index where
 * the node got inserted after the split.
 * @param[in] newkey The key for the newly inserted node.
 * @param[in] newdata The data for the newly inserted node.
 * @param[in] newpgno The page number, if the new node is a branch node.
 * @param[in] nflags The #NODE_ADD_FLAGS for the new node.
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_split(MDB_cursor *mc, MDB_val *newkey, MDB_val *newdata,
				pgno_t newpgno, unsigned int nflags);

/*============================================================================
 * Supporting Function Declarations (used by btree operations)
 *============================================================================*/

/** Copy the contents of a cursor.
 * @param[in] csrc The cursor to copy from.
 * @param[out] cdst The cursor to copy to.
 */
void mdb_cursor_copy(const MDB_cursor *csrc, MDB_cursor *cdst);
