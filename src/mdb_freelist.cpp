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

#include "mdb_freelist.h"

/*
 * Future: Move these functions here from mdb.cpp:
 * - mdb_freelist_save()
 * - mdb_ovpage_free()
 * - mdb_page_alloc() (freelist portion)
 * - mdb_find_oldest()
 *
 * These functions depend on:
 * - MDB_cursor (mdb_cursor_init, mdb_cursor_first, mdb_cursor_next, etc.)
 * - MDB_page operations (mdb_page_dirty, mdb_dpage_free, mdb_page_malloc)
 * - Full MDB_txn and MDB_env definitions
 *
 * They will be moved when the cursor and page modules are extracted.
 */
