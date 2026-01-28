// XCursor (Sorted-Duplicate Cursor) Structures and Operations
//
// This header contains the FDS_xcursor struct definition for sorted-dup
// record handling, xcursor macros (XCURSOR_INITED, XCURSOR_REFRESH),
// and declarations for xcursor initialization functions.
//
// fds::internal::cursor is included via cursor.h, which provides the full
// struct definition needed since fds::internal::FDS_xcursor contains fds::internal::cursor as
// a full member (not a pointer).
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
#include "cursor.h"    /* For fds::internal::cursor, CursorFlags */
#include "meta.h"      /* For FDS_dbi */
/* txn.h is included by cursor.h */
#include "page.h"      /* For FDS_page, NUMKEYS, COPY_PGNO, MP_PGNO */
#include "node.h"      /* For FDS_node, NodeFlags, NODEDATA, NODEPTR */

/*============================================================================
 * XCursor Structure
 *============================================================================*/

namespace fds::internal {

// Context for sorted-dup records
// Design note: Could support arbitrarily deep nesting of sub-databases,
// but currently only handles: main DB, optional sub-DB, sorted-duplicate DB.
// Purpose: Container for nested cursor state when navigating sorted duplicate values
// Public: Access via mc_xcursor from parent cursor; use XCURSOR_INITED macro to check validity
// Internal: mx_cursor navigates dup sub-DB; parent's md_dcmp becomes mx_dbx.md_cmp for dup sorting
struct FDS_xcursor {
	// Sub-cursor for traversing the Dup DB
	fds::internal::cursor mx_cursor;
	// Database record for this Dup DB
	FDS_dbi	mx_db;
	// Auxiliary DB record for this Dup DB
	FDS_dbx	mx_dbx;
	// Database flags for this Dup DB (see mt_dbflag)
	unsigned char mx_dbflag;
};

} // namespace fds::internal

/*============================================================================
 * XCursor Macros
 *============================================================================*/

// Check if xcursor is initialized
#define XCURSOR_INITED(mc) \
	((mc)->mc_xcursor && ((mc)->mc_xcursor->mx_cursor.mc_flags & fds::internal::CursorFlags::Initialized))

// Update the xcursor's sub-page pointer, if any, in mc
// Needed when the node which contains the sub-page may have moved
// Called with leaf page mp = mc->mc_pg[top]
#define XCURSOR_REFRESH(mc, top, mp) do { \
	fds::internal::FDS_page *xr_pg = (mp); \
	fds::internal::FDS_node *xr_node; \
	if (!XCURSOR_INITED(mc) || (mc)->mc_ki[top] >= NUMKEYS(xr_pg)) break; \
	xr_node = fds::internal::NODEPTR(xr_pg, (mc)->mc_ki[top]); \
	if ((xr_node->mn_flags & fds::internal::fromNodeFlags(fds::internal::NodeFlags::DupData | fds::internal::NodeFlags::SubData)) == fds::internal::fromNodeFlags(fds::internal::NodeFlags::DupData)) \
		(mc)->mc_xcursor->mx_cursor.mc_pg[0] = (fds::internal::FDS_page *)fds::internal::NODEDATA(xr_node); \
} while (0)

/*============================================================================
 * XCursor Function Declarations
 *============================================================================*/

namespace fds::internal {

// Purpose: Initial setup of a sorted-dups cursor
// Internal: Sorted duplicates are implemented as a sub-database for the given key.
//           The duplicate data items are actually keys of the sub-database.
//           Operations on the duplicate data items are performed using a sub-cursor
//           initialized when the sub-database is first accessed. This function does
//           the preliminary setup of the sub-cursor, filling in the fields that
//           depend only on the parent DB.
// Param mc: The main cursor whose sorted-dups cursor is to be initialized
void xcursor_init0(fds::internal::cursor *mc);

// Purpose: Final setup of a sorted-dups cursor
// Internal: Sets up the fields that depend on the data from the main cursor
// Param mc: The main cursor whose sorted-dups cursor is to be initialized
// Param node: The data containing the FDS_dbi record for the sorted-dup database
void xcursor_init1(fds::internal::cursor *mc, FDS_node *node);

// Purpose: Fixup a sorted-dups cursor due to underlying update
// Internal: Sets up some fields that depend on the data from the main cursor.
//           Almost the same as init1, but skips initialization steps if the
//           xcursor had already been used.
// Param mc: The main cursor whose sorted-dups cursor is to be fixed up
// Param src_mx: The xcursor of an up-to-date cursor
// Param new_dupdata: True if converting from a non-DupData item
void xcursor_init2(fds::internal::cursor *mc, FDS_xcursor *src_mx, int new_dupdata);

} // namespace fds::internal
