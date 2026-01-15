/** @file mdb_xcursor.h
 *	@brief LMDB XCursor (Sorted-Duplicate Cursor) Structures and Operations
 *
 *	This header contains the FDS_xcursor struct definition for sorted-dup
 *	record handling, xcursor macros (XCURSOR_INITED, XCURSOR_REFRESH),
 *	and declarations for xcursor initialization functions.
 *
 *	FDS_cursor is included via mdb_cursor.h, which provides the full
 *	struct definition needed since FDS_xcursor contains FDS_cursor as
 *	a full member (not a pointer).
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
#include "cursor.h"    /* For FDS_cursor, CursorFlags, C_INITIALIZED */
#include "meta.h"      /* For FDS_dbi */
/* txn.h is included by cursor.h */
#include "page.h"      /* For FDS_page, NUMKEYS, COPY_PGNO, MP_PGNO */
#include "node.h"      /* For FDS_node, NodeFlags, NODEDATA, NODEPTR */

/*============================================================================
 * XCursor Structure
 *============================================================================*/

namespace fds::internal {

	/** Context for sorted-dup records.
	 *	We could have gone to a fully recursive design, with arbitrarily
	 *	deep nesting of sub-databases. But for now we only handle these
	 *	levels - main DB, optional sub-DB, sorted-duplicate DB.
	 */
// Purpose: Container for nested cursor state when navigating sorted duplicate values
// Public: Access via mc_xcursor from parent cursor; use XCURSOR_INITED macro to check validity
// Internal: mx_cursor navigates dup sub-DB; parent's md_dcmp becomes mx_dbx.md_cmp for dup sorting
struct FDS_xcursor {
	/** A sub-cursor for traversing the Dup DB */
	FDS_cursor mx_cursor;
	/** The database record for this Dup DB */
	FDS_dbi	mx_db;
	/**	The auxiliary DB record for this Dup DB */
	FDS_dbx	mx_dbx;
	/** The @ref mt_dbflag for this Dup DB */
	unsigned char mx_dbflag;
};

} // namespace fds::internal

/*============================================================================
 * XCursor Macros
 *============================================================================*/

	/** Check if there is an inited xcursor */
#define XCURSOR_INITED(mc) \
	((mc)->mc_xcursor && ((mc)->mc_xcursor->mx_cursor.mc_flags & C_INITIALIZED))

	/** Update the xcursor's sub-page pointer, if any, in \b mc.  Needed
	 *	when the node which contains the sub-page may have moved.  Called
	 *	with leaf page \b mp = mc->mc_pg[\b top].
	 */
#define XCURSOR_REFRESH(mc, top, mp) do { \
	FDS_page *xr_pg = (mp); \
	FDS_node *xr_node; \
	if (!XCURSOR_INITED(mc) || (mc)->mc_ki[top] >= NUMKEYS(xr_pg)) break; \
	xr_node = NODEPTR(xr_pg, (mc)->mc_ki[top]); \
	if ((xr_node->mn_flags & fromNodeFlags(NodeFlags::DupData | NodeFlags::SubData)) == fromNodeFlags(NodeFlags::DupData)) \
		(mc)->mc_xcursor->mx_cursor.mc_pg[0] = (FDS_page *)NODEDATA(xr_node); \
} while (0)

/*============================================================================
 * XCursor Function Declarations
 *============================================================================*/

namespace fds::internal {

/** Initial setup of a sorted-dups cursor.
 * Sorted duplicates are implemented as a sub-database for the given key.
 * The duplicate data items are actually keys of the sub-database.
 * Operations on the duplicate data items are performed using a sub-cursor
 * initialized when the sub-database is first accessed. This function does
 * the preliminary setup of the sub-cursor, filling in the fields that
 * depend only on the parent DB.
 * @param[in] mc The main cursor whose sorted-dups cursor is to be initialized.
 */
void xcursor_init0(FDS_cursor *mc);

/** Final setup of a sorted-dups cursor.
 *	Sets up the fields that depend on the data from the main cursor.
 * @param[in] mc The main cursor whose sorted-dups cursor is to be initialized.
 * @param[in] node The data containing the #FDS_dbi record for the
 * sorted-dup database.
 */
void xcursor_init1(FDS_cursor *mc, FDS_node *node);

/** Fixup a sorted-dups cursor due to underlying update.
 *	Sets up some fields that depend on the data from the main cursor.
 *	Almost the same as init1, but skips initialization steps if the
 *	xcursor had already been used.
 * @param[in] mc The main cursor whose sorted-dups cursor is to be fixed up.
 * @param[in] src_mx The xcursor of an up-to-date cursor.
 * @param[in] new_dupdata True if converting from a non-DupData item.
 */
void xcursor_init2(FDS_cursor *mc, FDS_xcursor *src_mx, int new_dupdata);

} // namespace fds::internal

// Backward compatibility - bring xcursor functions into global scope
using fds::internal::xcursor_init0;
using fds::internal::xcursor_init1;
using fds::internal::xcursor_init2;
