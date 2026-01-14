/** @file mdb_freelist.cpp
 *	@brief LMDB Freelist Management Implementation
 *
 *	This file currently serves as a compilation unit for the freelist module.
 *	Freelist-related functions will be moved here in a future phase when
 *	the cursor and page modules are extracted.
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

#include "freelist.h"

/*
 * Future: Move these functions here from mdb.cpp:
 * - fds_freelist_save()
 * - fds_ovpage_free()
 * - fds_page_alloc() (freelist portion)
 * - fds_find_oldest()
 *
 * These functions depend on:
 * - FDS_cursor (fds_cursor_init, fds_cursor_first, fds_cursor_next, etc.)
 * - FDS_page operations (fds_page_dirty, fds_dpage_free, fds_page_malloc)
 * - Full FDS_txn and FDS_db definitions
 *
 * They will be moved when the cursor and page modules are extracted.
 *
 * Note: When these functions are moved here, they should be wrapped in
 * namespace fds::internal{} along with updating the declarations in
 * freelist.h.
 */
