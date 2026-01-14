/** @file mdb_core.h
 *	@brief LMDB core functions - consolidated declarations.
 *
 *	This header is the counterpart to mdb_core.cpp which contains
 *	the implementations of core LMDB functions. Most function declarations
 *	are in their respective domain-specific headers:
 *	- mdb_page.h - Page allocation, spilling, flushing
 *	- mdb_node.h - Node search, add, delete operations
 *	- mdb_freelist.h - Free page tracking
 *	- mdb_txn.h - Transaction operations
 *	- mdb_cursor.h - Cursor operations
 *	- mdb_xcursor.h - Duplicate key cursor operations
 *
 *	This header exists to maintain the header/source pairing convention.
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

/* Core implementation constants */

/** Max number of pages to commit in one writev() call */
#define FDS_COMMIT_PAGES	 64
#if defined(IOV_MAX) && IOV_MAX < FDS_COMMIT_PAGES
#undef FDS_COMMIT_PAGES
#define FDS_COMMIT_PAGES	IOV_MAX
#endif

/** Max bytes to write in one call */
#define MAX_WRITE		(0x40000000U >> (int)(sizeof(ssize_t) == 4))

namespace fds::internal {

/*
 * Function declarations are in domain-specific headers:
 * - Page functions: mdb_page.h
 * - Node functions: mdb_node.h
 * - Freelist functions: mdb_freelist.h
 * - Transaction functions: mdb_txn.h
 * - Cursor functions: mdb_cursor.h
 * - Xcursor functions: mdb_xcursor.h
 */

} // namespace fds::internal
