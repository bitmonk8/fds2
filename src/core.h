// core.h - FDS core functions - consolidated declarations.
//
// This header is the counterpart to core.cpp which contains
// the implementations of core FDS functions. Most function declarations
// are in their respective domain-specific headers:
// - page.h - Page allocation, spilling, flushing
// - node.h - Node search, add, delete operations
// - freelist.h - Free page tracking
// - txn.h - Transaction operations
// - cursor.h - Cursor operations
// - xcursor.h - Duplicate key cursor operations
//
// This header exists to maintain the header/source pairing convention.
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

// Max number of pages to commit in one writev() call
#define FDS_COMMIT_PAGES	 64
#if defined(IOV_MAX) && IOV_MAX < FDS_COMMIT_PAGES
#undef FDS_COMMIT_PAGES
#define FDS_COMMIT_PAGES	IOV_MAX
#endif

// Max bytes to write in one call
#define MAX_WRITE		(0x40000000U >> (int)(sizeof(ssize_t) == 4))

namespace fds::internal {

/*
 * Function declarations are in domain-specific headers:
 * - Page functions: page.h
 * - Node functions: node.h
 * - Freelist functions: freelist.h
 * - Transaction functions: txn.h
 * - Cursor functions: cursor.h
 * - Xcursor functions: xcursor.h
 */

} // namespace fds::internal
