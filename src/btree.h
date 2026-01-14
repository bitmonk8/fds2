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

#include "internal.h"
#include "page.h"
#include "node.h"

namespace fds::internal {

/*============================================================================
 * B-tree Operation Declarations
 *============================================================================*/

// Purpose: Merge source page into destination page during tree rebalancing after deletion
// Public: Copies all nodes from csrc to cdst, frees csrc page; returns 0 on success
// Internal: Handles LEAF2 specially; finds lowest key for branch node 0; recursively rebalances parent
int fds_page_merge(FDS_cursor *csrc, FDS_cursor *cdst);

// Purpose: Rebalance B-tree after deletion when page fill drops below threshold
// Public: May collapse root, move keys from neighbor, or merge pages; returns 0 on success
// Internal: Branch pages need min 2 keys; leaf pages need min 1 key; prefers key movement over merge
int fds_rebalance(FDS_cursor *mc);

// Purpose: Split a full page and insert a new node, creating right sibling
// Public: Updates cursor to new location; sets FDS_TXN_ERROR on failure; returns 0 on success
// Internal: May create new root (increasing depth); split point biased for sequential inserts (FDS_APPEND)
int fds_page_split(FDS_cursor *mc, FDS_val *newkey, FDS_val *newdata,
				pgno_t newpgno, unsigned int nflags);

/*============================================================================
 * Supporting Function Declarations (used by btree operations)
 *============================================================================*/

// Purpose: Copy cursor state for temporary operations during tree modifications
// Public: Copies transaction, db, page stack, key indices, and flags from csrc to cdst
// Internal: Does NOT copy xcursor; used by merge/rebalance/split to work with temporary cursor
void fds_cursor_copy(const FDS_cursor *csrc, FDS_cursor *cdst);

} // namespace fds::internal

// Backward compatibility - bring internal functions into global scope
using fds::internal::fds_page_merge;
using fds::internal::fds_rebalance;
using fds::internal::fds_page_split;
using fds::internal::fds_cursor_copy;
