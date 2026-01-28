// freelist.h - FDS Freelist Management
//
// This header contains declarations for freelist and loose page management,
// including saving the freelist during commit and overflow page operations.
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

/*============================================================================
 * Freelist Functions
 *
 * Note: Function implementations remain in core.cpp for now as they require
 * access to fds::internal::cursor, fds::internal::txn, FDS_page, and fds::internal::db internals which are
 * not yet extracted. They will be moved to freelist.cpp when the page
 * and cursor modules are extracted.
 *============================================================================*/

namespace fds::internal {

// Purpose: Persist freed page list to freeDB during transaction commit.
// Public: Called internally by txn_commit(). Not for external use.
// Internal: Iterates until freelist stabilizes (writing may require new pages).
int freelist_save(fds::internal::txn *txn);

// Purpose: Return multi-page overflow record to the free page pool.
// Public: Called when deleting large data nodes. mp must be overflow page header.
// Internal: Adds all pages in overflow chain to mt_free_pgs or mt_loose_pgs depending on origin.
int ovpage_free(fds::internal::cursor *mc, FDS_page *mp);

// Purpose: Allocate page(s) for writing; reuses free pages or extends file.
// Public: Returns zeroed page(s) ready for use. num > 1 for overflow pages (contiguous).
// Internal: Priority: loose pages > me_pghead > freeDB records > extend mt_next_pgno.
//   Maintains me_pglast cursor into freeDB. Sets FDS_TXN_ERROR on failure.
int page_alloc(fds::internal::cursor *mc, int num, FDS_page **mp);

// Purpose: Determine which freeDB records can be safely recycled.
// Public: Returns minimum txnid from reader table. Pages freed before this are reusable.
// Internal: Scans mti_readers[] array. Result cached in me_pgoldest for efficiency.
txnid_t find_oldest(fds::internal::txn *txn);

} // namespace fds::internal
