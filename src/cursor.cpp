// cursor.cpp - LMDB Cursor Operations Implementation
//
// This file contains implementations of all cursor-related functions:
// navigation, put, delete, open, close, and helper functions.
//
// Functions implemented here:
// - cursor_pop, cursor_push, cursor_sibling
// - cursor_next, cursor_prev, cursor_set
// - cursor_first, cursor_last, fds_cursor_get
// - cursor_touch, cursor_put_inner, fds_cursor_put
// - cursor_del_inner, fds_cursor_del, cursor_del0
// - cursor_init, fds_cursor_open, fds_cursor_renew
// - fds_cursor_count, fds_cursor_close
// - fds_cursor_txn, fds_cursor_tid
// - cursor_unref, cursor_chk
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

#include "cursor.h"
#include "scope_exit.h"
#include "xcursor.h"
#include "env.h"
#include "page.h"
#include "node.h"
#include "btree.h"
#include "freelist.h"
#include "util.h"

/*============================================================================
 * External Function Declarations
 *
 * These functions are defined in mdb.cpp but called from cursor operations.
 * They will be properly extracted in future refactoring phases.
 *============================================================================*/

namespace fds::internal {
// Delete all the pages and data items in a specified database.
// mc: Cursor pointing to the database.
// subs: If true, free pages from child databases too.
// Returns 0 on success, non-zero on failure.
int table_drop0(fds::cursor *mc, int subs);

#if FDS_DEBUG
// Display a data value in debug output.
// txn: The transaction.
// dbi: The database index.
// data: The data value to display.
// buf: Buffer for the output string.
// Returns the buffer containing the formatted string.
char *dval(fds::txn *txn, fds::tid dbi, fds::val *data, char *buf);
#endif

/*============================================================================
 * VL32 Mode Functions
 *============================================================================*/

#ifdef FDS_VL32
// Purpose: Release page references held by cursor stack in VL32 mode
// Public: Called automatically via FDS_CURSOR_UNREF macro when cursor invalidated
// Internal: Decrements page refcounts, clears stack, removes CursorFlags::Initialized flag
void
cursor_unref(fds::cursor *mc)
{
	if (mc->mc_txn->mt_rpages[0].mid) {
		if (!mc->mc_snum || !mc->mc_pg[0] || IS_SUBP(mc->mc_pg[0]))
			return;
		for (int i = 0; i < mc->mc_snum; i++)
			page_unref(mc->mc_txn, mc->mc_pg[i]);
		if (mc->mc_ovpg) {
			page_unref(mc->mc_txn, mc->mc_ovpg);
			mc->mc_ovpg = 0;
		}
	}
	mc->mc_snum = mc->mc_top = 0;
	mc->mc_pg[0] = NULL;
	mc->mc_flags &= ~CursorFlags::Initialized;
}
#endif /* FDS_VL32 */

/*============================================================================
 * Stack Operations
 *============================================================================*/

// Pop a page off the top of the cursor's stack.
// Purpose: Remove top page from cursor's navigation stack during tree traversal
// Public: Not directly called; used internally by sibling navigation
// Internal: Decrements mc_snum/mc_top; clears CursorFlags::Initialized when stack empty
void
cursor_pop(fds::cursor *mc)
{
	if (mc->mc_snum) {
		DPRINTF(("popping page %" Yu" off db %d cursor %p",
			mc->mc_pg[mc->mc_top]->mp_pgno, DDBI(mc), (void *) mc));

		mc->mc_snum--;
		if (mc->mc_snum) {
			mc->mc_top--;
		} else {
			mc->mc_flags &= ~CursorFlags::Initialized;
		}
	}
}

// Push a page onto the top of the cursor's stack.
// Sets TxnFlags::Error on failure.
// Purpose: Add page to cursor stack when descending tree toward leaf
// Public: Returns 0 on success or fds::Error::CursorFull if stack overflow
// Internal: Increments mc_snum, sets mc_pg[mc_top]=mp, initializes mc_ki[mc_top]=0
int
cursor_push(fds::cursor *mc, FDS_page *mp)
{
	DPRINTF(("pushing page %" Yu" on db %d cursor %p", mp->mp_pgno,
		DDBI(mc), (void *) mc));

	if (mc->mc_snum >= CURSOR_STACK) {
		mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
		return static_cast<int>(fds::Error::CursorFull);
	}

	mc->mc_top = mc->mc_snum++;
	mc->mc_pg[mc->mc_top] = mp;
	mc->mc_ki[mc->mc_top] = 0;

	return static_cast<int>(fds::Error::Success);
}

/*============================================================================
 * Navigation Functions
 *============================================================================*/

// Move the cursor to a sibling node.
// mc: The cursor for this operation.
// move_right: Non-zero if the right sibling is requested, otherwise the left sibling.
// Returns 0 on success, non-zero on failure.
// Purpose: Navigate horizontally to adjacent page at same tree level
// Public: Returns 0 on success or fds::Error::NotFound if no sibling exists
// Internal: Pops stack, moves parent index, pushes sibling; recursive if parent exhausted
int
cursor_sibling(fds::cursor *mc, int move_right)
{
#ifdef FDS_VL32
	FDS_page *const op = mc->mc_pg[mc->mc_top];
#endif

	if (mc->mc_snum < 2) {
		return static_cast<int>(fds::Error::NotFound);		/* root has no siblings */
	}

	cursor_pop(mc);
	DPRINTF(("parent page is page %" Yu", index %u",
		mc->mc_pg[mc->mc_top]->mp_pgno, mc->mc_ki[mc->mc_top]));

	if (move_right ? (mc->mc_ki[mc->mc_top] + 1u >= NUMKEYS(mc->mc_pg[mc->mc_top]))
		       : (mc->mc_ki[mc->mc_top] == 0)) {
		DPRINTF(("no more keys left, moving to %s sibling",
		    move_right ? "right" : "left"));
		const int siblingRc = cursor_sibling(mc, move_right);
		if (siblingRc != static_cast<int>(fds::Error::Success)) {
			/* undo cursor_pop before returning */
			mc->mc_top++;
			mc->mc_snum++;
			return siblingRc;
		}
	} else {
		if (move_right)
			mc->mc_ki[mc->mc_top]++;
		else
			mc->mc_ki[mc->mc_top]--;
		DPRINTF(("just moving to %s index key %u",
		    move_right ? "right" : "left", mc->mc_ki[mc->mc_top]));
	}
	fds_cassert(mc, IS_BRANCH(mc->mc_pg[mc->mc_top]));

	FDS_PAGE_UNREF(mc->mc_txn, op);

	FDS_node *const indx = NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);
	FDS_page *mp = nullptr;
	const int pageRc = page_get(mc, NODEPGNO(indx), &mp, nullptr);
	if (pageRc != 0) {
		/* mc will be inconsistent if caller does mc_snum++ as above */
		mc->mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
		return pageRc;
	}

	cursor_push(mc, mp);
	if (!move_right)
		mc->mc_ki[mc->mc_top] = NUMKEYS(mp)-1;

	return static_cast<int>(fds::Error::Success);
}

// Move the cursor to the next data item.
// Purpose: Advance cursor to next key/data pair in sort order
// Public: Returns 0 on success with key/data, fds::Error::NotFound at end, or error
// Internal: Handles DUPSORT via xcursor; advances within page or to sibling; sets CursorFlags::Eof at end
int
cursor_next(fds::cursor *mc, fds::val *key, fds::val *data, fds::CursorOp op)
{
	if ((mc->mc_flags & CursorFlags::Del) && op == fds::CursorOp::NextDup)
		return static_cast<int>(fds::Error::NotFound);

	if (!(mc->mc_flags & CursorFlags::Initialized))
		return cursor_first(mc, key, data);

	FDS_page *mp = mc->mc_pg[mc->mc_top];

	if (mc->mc_flags & CursorFlags::Eof) {
		if (mc->mc_ki[mc->mc_top] >= NUMKEYS(mp)-1)
			return static_cast<int>(fds::Error::NotFound);
		mc->mc_flags ^= CursorFlags::Eof;
	}

	if (mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) {
		FDS_node *const dupLeaf = NODEPTR(mp, mc->mc_ki[mc->mc_top]);
		if (nodeIsDupData(dupLeaf)) {
			if (op == fds::CursorOp::Next || op == fds::CursorOp::NextDup) {
				const int xcursorRc = cursor_next(&mc->mc_xcursor->mx_cursor, data, nullptr, fds::CursorOp::Next);
				if (op != fds::CursorOp::Next || xcursorRc != static_cast<int>(fds::Error::NotFound)) {
					if (xcursorRc == static_cast<int>(fds::Error::Success))
						FDS_GET_KEY(dupLeaf, key);
					return xcursorRc;
				}
			}
			else {
				FDS_CURSOR_UNREF(&mc->mc_xcursor->mx_cursor, 0);
			}
		} else {
			mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
			if (op == fds::CursorOp::NextDup)
				return static_cast<int>(fds::Error::NotFound);
		}
	}

	DPRINTF(("cursor_next: top page is %" Yu" in cursor %p",
		dbg_pgno(mp), (void *) mc));
	if (mc->mc_flags & CursorFlags::Del) {
		mc->mc_flags ^= CursorFlags::Del;
		goto skip;
	}

	if (mc->mc_ki[mc->mc_top] + 1u >= NUMKEYS(mp)) {
		DPUTS("=====> move to next sibling page");
		const int siblingRc = cursor_sibling(mc, 1);
		if (siblingRc != static_cast<int>(fds::Error::Success)) {
			mc->mc_flags |= CursorFlags::Eof;
			return siblingRc;
		}
		mp = mc->mc_pg[mc->mc_top];
		DPRINTF(("next page is %" Yu", key index %u", mp->mp_pgno, mc->mc_ki[mc->mc_top]));
	} else
		mc->mc_ki[mc->mc_top]++;

skip:
	DPRINTF(("==> cursor points to page %" Yu" with %u keys, key index %u",
	    dbg_pgno(mp), NUMKEYS(mp), mc->mc_ki[mc->mc_top]));

	if (IS_LEAF2(mp)) {
		key->mv_size = mc->mc_db->md_pad;
		key->mv_data = LEAF2KEY(mp, mc->mc_ki[mc->mc_top], key->mv_size);
		return static_cast<int>(fds::Error::Success);
	}

	fds_cassert(mc, IS_LEAF(mp));
	FDS_node *const leaf = NODEPTR(mp, mc->mc_ki[mc->mc_top]);

	if (nodeIsDupData(leaf)) {
		xcursor_init1(mc, leaf);
		const int firstRc = cursor_first(&mc->mc_xcursor->mx_cursor, data, nullptr);
		if (firstRc != static_cast<int>(fds::Error::Success))
			return firstRc;
	} else if (data) {
		const int readRc = node_read(mc, leaf, data);
		if (readRc != static_cast<int>(fds::Error::Success))
			return readRc;
	}

	FDS_GET_KEY(leaf, key);
	return static_cast<int>(fds::Error::Success);
}

// Move the cursor to the previous data item.
// Purpose: Move cursor to previous key/data pair in reverse sort order
// Public: Returns 0 on success with key/data, fds::Error::NotFound at beginning, or error
// Internal: Handles DUPSORT via xcursor; decrements within page or to sibling; clears CursorFlags::Eof
int
cursor_prev(fds::cursor *mc, fds::val *key, fds::val *data, fds::CursorOp op)
{
	if (!(mc->mc_flags & CursorFlags::Initialized)) {
		const int lastRc = cursor_last(mc, key, data);
		if (lastRc)
			return lastRc;
		mc->mc_ki[mc->mc_top]++;
	}

	FDS_page *mp = mc->mc_pg[mc->mc_top];

	if ((mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) &&
		mc->mc_ki[mc->mc_top] < NUMKEYS(mp)) {
		FDS_node *const dupLeaf = NODEPTR(mp, mc->mc_ki[mc->mc_top]);
		if (nodeIsDupData(dupLeaf)) {
			if (op == fds::CursorOp::Prev || op == fds::CursorOp::PrevDup) {
				const int xcursorRc = cursor_prev(&mc->mc_xcursor->mx_cursor, data, nullptr, fds::CursorOp::Prev);
				if (op != fds::CursorOp::Prev || xcursorRc != static_cast<int>(fds::Error::NotFound)) {
					if (xcursorRc == static_cast<int>(fds::Error::Success)) {
						FDS_GET_KEY(dupLeaf, key);
						mc->mc_flags &= ~CursorFlags::Eof;
					}
					return xcursorRc;
				}
			}
			else {
				FDS_CURSOR_UNREF(&mc->mc_xcursor->mx_cursor, 0);
			}
		} else {
			mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
			if (op == fds::CursorOp::PrevDup)
				return static_cast<int>(fds::Error::NotFound);
		}
	}

	DPRINTF(("cursor_prev: top page is %" Yu" in cursor %p",
		dbg_pgno(mp), (void *) mc));

	mc->mc_flags &= ~(CursorFlags::Eof | CursorFlags::Del);

	if (mc->mc_ki[mc->mc_top] == 0)  {
		DPUTS("=====> move to prev sibling page");
		const int siblingRc = cursor_sibling(mc, 0);
		if (siblingRc != static_cast<int>(fds::Error::Success)) {
			return siblingRc;
		}
		mp = mc->mc_pg[mc->mc_top];
		mc->mc_ki[mc->mc_top] = NUMKEYS(mp) - 1;
		DPRINTF(("prev page is %" Yu", key index %u", mp->mp_pgno, mc->mc_ki[mc->mc_top]));
	} else
		mc->mc_ki[mc->mc_top]--;

	DPRINTF(("==> cursor points to page %" Yu" with %u keys, key index %u",
	    dbg_pgno(mp), NUMKEYS(mp), mc->mc_ki[mc->mc_top]));

	if (!IS_LEAF(mp))
		return static_cast<int>(fds::Error::Corrupted);

	if (IS_LEAF2(mp)) {
		key->mv_size = mc->mc_db->md_pad;
		key->mv_data = LEAF2KEY(mp, mc->mc_ki[mc->mc_top], key->mv_size);
		return static_cast<int>(fds::Error::Success);
	}

	FDS_node *const leaf = NODEPTR(mp, mc->mc_ki[mc->mc_top]);

	if (nodeIsDupData(leaf)) {
		xcursor_init1(mc, leaf);
		const int lastRc = cursor_last(&mc->mc_xcursor->mx_cursor, data, nullptr);
		if (lastRc != static_cast<int>(fds::Error::Success))
			return lastRc;
	} else if (data) {
		const int readRc = node_read(mc, leaf, data);
		if (readRc != static_cast<int>(fds::Error::Success))
			return readRc;
	}

	FDS_GET_KEY(leaf, key);
	return static_cast<int>(fds::Error::Success);
}

// Set the cursor on a specific data item.
// Purpose: Position cursor at specified key, optionally with exact match requirement
// Public: Returns 0 on success, fds::Error::NotFound if key missing (and exactp set), or error
// Internal: Optimizes by checking current page first; uses page_search for full lookup
int
cursor_set(fds::cursor *mc, fds::val *key, fds::val *data,
    fds::CursorOp op, int *exactp)
{
	int rc;
	FDS_node *leaf = nullptr;
	DKBUF;

	if (key->mv_size == 0)
		return static_cast<int>(fds::Error::BadValsize);

	if (mc->mc_xcursor) {
		FDS_CURSOR_UNREF(&mc->mc_xcursor->mx_cursor, 0);
		mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
	}

	/* See if we're already on the right page */
	FDS_page *mp = nullptr;
	if (mc->mc_flags & CursorFlags::Initialized) {
		fds::val nodekey;

		mp = mc->mc_pg[mc->mc_top];
		if (!NUMKEYS(mp)) {
			mc->mc_ki[mc->mc_top] = 0;
			return static_cast<int>(fds::Error::NotFound);
		}
		if (MP_FLAGS(mp) & to_uint16(PageFlags::Leaf2)) {
			nodekey.mv_size = mc->mc_db->md_pad;
			nodekey.mv_data = LEAF2KEY(mp, 0, nodekey.mv_size);
		} else {
			leaf = NODEPTR(mp, 0);
			FDS_GET_KEY2(leaf, nodekey);
		}
		rc = mc->mc_dbx->md_cmp(key, &nodekey);
		if (rc == 0) {
			/* Probably happens rarely, but first node on the page
			 * was the one we wanted.
			 */
			mc->mc_ki[mc->mc_top] = 0;
			if (exactp)
				*exactp = 1;
			goto set1;
		}
		if (rc > 0) {
			const unsigned int nkeys = NUMKEYS(mp);
			if (nkeys > 1) {
				if (MP_FLAGS(mp) & to_uint16(PageFlags::Leaf2)) {
					nodekey.mv_data = LEAF2KEY(mp,
						 nkeys-1, nodekey.mv_size);
				} else {
					leaf = NODEPTR(mp, nkeys-1);
					FDS_GET_KEY2(leaf, nodekey);
				}
				rc = mc->mc_dbx->md_cmp(key, &nodekey);
				if (rc == 0) {
					/* last node was the one we wanted */
					mc->mc_ki[mc->mc_top] = nkeys-1;
					if (exactp)
						*exactp = 1;
					goto set1;
				}
				if (rc < 0) {
					if (mc->mc_ki[mc->mc_top] < NUMKEYS(mp)) {
						/* This is definitely the right page, skip search_page */
						if (MP_FLAGS(mp) & to_uint16(PageFlags::Leaf2)) {
							nodekey.mv_data = LEAF2KEY(mp,
								 mc->mc_ki[mc->mc_top], nodekey.mv_size);
						} else {
							leaf = NODEPTR(mp, mc->mc_ki[mc->mc_top]);
							FDS_GET_KEY2(leaf, nodekey);
						}
						rc = mc->mc_dbx->md_cmp(key, &nodekey);
						if (rc == 0) {
							/* current node was the one we wanted */
							if (exactp)
								*exactp = 1;
							goto set1;
						}
					}
					rc = 0;
					mc->mc_flags &= ~CursorFlags::Eof;
					goto set2;
				}
			}
			/* If any parents have right-sibs, search.
			 * Otherwise, there's nothing further.
			 */
			unsigned int i;
			for (i = 0; i < mc->mc_top; i++)
				if (mc->mc_ki[i] <
					NUMKEYS(mc->mc_pg[i])-1)
					break;
			if (i == mc->mc_top) {
				/* There are no other pages */
				mc->mc_ki[mc->mc_top] = nkeys;
				return static_cast<int>(fds::Error::NotFound);
			}
		}
		if (!mc->mc_top) {
			/* There are no other pages */
			mc->mc_ki[mc->mc_top] = 0;
			if (op == fds::CursorOp::SetRange && !exactp) {
				rc = 0;
				goto set1;
			} else
				return static_cast<int>(fds::Error::NotFound);
		}
	} else {
		mc->mc_pg[0] = nullptr;
	}

	rc = page_search(mc, key, 0);
	if (rc != static_cast<int>(fds::Error::Success))
		return rc;

	mp = mc->mc_pg[mc->mc_top];
	fds_cassert(mc, IS_LEAF(mp));

set2:
	leaf = node_search(mc, key, exactp);
	if (exactp != nullptr && !*exactp) {
		/* CursorOp::Set specified and not an exact match. */
		return static_cast<int>(fds::Error::NotFound);
	}

	if (leaf == nullptr) {
		DPUTS("===> inexact leaf not found, goto sibling");
		if ((rc = cursor_sibling(mc, 1)) != static_cast<int>(fds::Error::Success)) {
			mc->mc_flags |= CursorFlags::Eof;
			return rc;		/* no entries matched */
		}
		mp = mc->mc_pg[mc->mc_top];
		fds_cassert(mc, IS_LEAF(mp));
		leaf = NODEPTR(mp, 0);
	}

set1:
	mc->mc_flags |= CursorFlags::Initialized;
	mc->mc_flags &= ~CursorFlags::Eof;

	if (IS_LEAF2(mp)) {
		if (op == fds::CursorOp::SetRange || op == fds::CursorOp::SetKey) {
			key->mv_size = mc->mc_db->md_pad;
			key->mv_data = LEAF2KEY(mp, mc->mc_ki[mc->mc_top], key->mv_size);
		}
		return static_cast<int>(fds::Error::Success);
	}

	if (nodeIsDupData(leaf)) {
		xcursor_init1(mc, leaf);
		if (op == fds::CursorOp::Set || op == fds::CursorOp::SetKey || op == fds::CursorOp::SetRange) {
			rc = cursor_first(&mc->mc_xcursor->mx_cursor, data, nullptr);
		} else {
			int ex2 = 0;
			int *const ex2p = (op == fds::CursorOp::GetBoth) ? &ex2 : nullptr;
			rc = cursor_set(&mc->mc_xcursor->mx_cursor, data, nullptr, fds::CursorOp::SetRange, ex2p);
			if (rc != static_cast<int>(fds::Error::Success))
				return rc;
		}
	} else if (data) {
		if (op == fds::CursorOp::GetBoth || op == fds::CursorOp::GetBothRange) {
			fds::val olddata;
			if ((rc = node_read(mc, leaf, &olddata)) != static_cast<int>(fds::Error::Success))
				return rc;
			fds::cmp_func *dcmp = mc->mc_dbx->md_dcmp;
			if (NEED_CMP_CLONG(dcmp, olddata.mv_size))
				dcmp = cmp_clong;
			rc = dcmp(data, &olddata);
			if (rc) {
				if (op == fds::CursorOp::GetBoth || rc > 0)
					return static_cast<int>(fds::Error::NotFound);
				rc = 0;
			}
			*data = olddata;

		} else {
			if (mc->mc_xcursor)
				mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
			if ((rc = node_read(mc, leaf, data)) != static_cast<int>(fds::Error::Success))
				return rc;
		}
	}

	/* The key already matches in all other cases */
	if (op == fds::CursorOp::SetRange || op == fds::CursorOp::SetKey)
		FDS_GET_KEY(leaf, key);
	DPRINTF(("==> cursor placed on key [%s]", DKEY(key)));

	return rc;
}

// Move the cursor to the first item in the database.
// Purpose: Position cursor at first (smallest) key in database
// Public: Returns 0 on success with key/data, or error; key/data may be NULL
// Internal: Uses page_search with FDS_PS_FIRST to find leftmost leaf
int
cursor_first(fds::cursor *mc, fds::val *key, fds::val *data)
{
	if (mc->mc_xcursor) {
		FDS_CURSOR_UNREF(&mc->mc_xcursor->mx_cursor, 0);
		mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
	}

	if (!(mc->mc_flags & CursorFlags::Initialized) || mc->mc_top) {
		const int searchRc = page_search(mc, nullptr, FDS_PS_FIRST);
		if (searchRc != static_cast<int>(fds::Error::Success))
			return searchRc;
	}
	fds_cassert(mc, IS_LEAF(mc->mc_pg[mc->mc_top]));

	FDS_node *const leaf = NODEPTR(mc->mc_pg[mc->mc_top], 0);
	mc->mc_flags |= CursorFlags::Initialized;
	mc->mc_flags &= ~CursorFlags::Eof;

	mc->mc_ki[mc->mc_top] = 0;

	if (IS_LEAF2(mc->mc_pg[mc->mc_top])) {
		if ( key ) {
			key->mv_size = mc->mc_db->md_pad;
			key->mv_data = LEAF2KEY(mc->mc_pg[mc->mc_top], 0, key->mv_size);
		}
		return static_cast<int>(fds::Error::Success);
	}

	if (nodeIsDupData(leaf)) {
		xcursor_init1(mc, leaf);
		const int firstRc = cursor_first(&mc->mc_xcursor->mx_cursor, data, nullptr);
		if (firstRc)
			return firstRc;
	} else if (data) {
		const int readRc = node_read(mc, leaf, data);
		if (readRc != static_cast<int>(fds::Error::Success))
			return readRc;
	}

	FDS_GET_KEY(leaf, key);
	return static_cast<int>(fds::Error::Success);
}

// Move the cursor to the last item in the database.
// Purpose: Position cursor at last (largest) key in database
// Public: Returns 0 on success with key/data, or error; sets CursorFlags::Eof flag
// Internal: Uses page_search with FDS_PS_LAST to find rightmost leaf
int
cursor_last(fds::cursor *mc, fds::val *key, fds::val *data)
{
	if (mc->mc_xcursor) {
		FDS_CURSOR_UNREF(&mc->mc_xcursor->mx_cursor, 0);
		mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
	}

	if (!(mc->mc_flags & CursorFlags::Initialized) || mc->mc_top) {
		const int searchRc = page_search(mc, nullptr, FDS_PS_LAST);
		if (searchRc != static_cast<int>(fds::Error::Success))
			return searchRc;
	}
	fds_cassert(mc, IS_LEAF(mc->mc_pg[mc->mc_top]));

	mc->mc_ki[mc->mc_top] = NUMKEYS(mc->mc_pg[mc->mc_top]) - 1;
	mc->mc_flags |= CursorFlags::Initialized | CursorFlags::Eof;
	FDS_node *const leaf = NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);

	if (IS_LEAF2(mc->mc_pg[mc->mc_top])) {
		if (key) {
			key->mv_size = mc->mc_db->md_pad;
			key->mv_data = LEAF2KEY(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top], key->mv_size);
		}
		return static_cast<int>(fds::Error::Success);
	}

	if (nodeIsDupData(leaf)) {
		xcursor_init1(mc, leaf);
		const int lastRc = cursor_last(&mc->mc_xcursor->mx_cursor, data, nullptr);
		if (lastRc)
			return lastRc;
	} else if (data) {
		const int readRc = node_read(mc, leaf, data);
		if (readRc != static_cast<int>(fds::Error::Success))
			return readRc;
	}

	FDS_GET_KEY(leaf, key);
	return static_cast<int>(fds::Error::Success);
}

} // namespace fds::internal

/*============================================================================
 * Public Get Function
 *============================================================================*/

namespace fds {

// Purpose: Main public interface for cursor positioning and data retrieval
// Public: Dispatches to appropriate handler based on op (CursorOp::First, CursorOp::Next, etc.)
// Internal: Switch on op routes to cursor_first/next/prev/set/last; handles DUPSORT ops
int
cursor_get(cursor *mc, val *key, val *data, CursorOp op)
{
	int rc;
	int exact = 0;
	int (*mfunc)(fds::cursor *mc, fds::val *key, fds::val *data) = nullptr;

	if (mc == nullptr)
		return EINVAL;

	if (mc->mc_txn->mt_flags & static_cast<unsigned>(fds::internal::TxnFlags::Blocked))
		return static_cast<int>(Error::BadTxn);

	switch (op) {
	case fds::CursorOp::GetCurrent:
		if (!(mc->mc_flags & fds::internal::CursorFlags::Initialized)) {
			rc = EINVAL;
		} else {
			fds::internal::FDS_page *const mp = mc->mc_pg[mc->mc_top];
			const int nkeys = NUMKEYS(mp);
			if (!nkeys || mc->mc_ki[mc->mc_top] >= nkeys) {
				mc->mc_ki[mc->mc_top] = nkeys;
				rc = static_cast<int>(Error::NotFound);
				break;
			}
			rc = static_cast<int>(Error::Success);
			if (fds::internal::IS_LEAF2(mp)) {
				key->mv_size = mc->mc_db->md_pad;
				key->mv_data = fds::internal::LEAF2KEY(mp, mc->mc_ki[mc->mc_top], key->mv_size);
			} else {
				fds::internal::FDS_node *const leaf = fds::internal::NODEPTR(mp, mc->mc_ki[mc->mc_top]);
				fds::internal::FDS_GET_KEY(leaf, key);
				if (data) {
					if (fds::internal::nodeIsDupData(leaf)) {
						rc = cursor_get(&mc->mc_xcursor->mx_cursor, data, nullptr, CursorOp::GetCurrent);
					} else {
						rc = fds::internal::node_read(mc, leaf, data);
					}
				}
			}
		}
		break;
	case fds::CursorOp::GetBoth:
	case fds::CursorOp::GetBothRange:
		if (data == nullptr) {
			rc = EINVAL;
			break;
		}
		if (mc->mc_xcursor == nullptr) {
			rc = static_cast<int>(Error::Incompatible);
			break;
		}
		/* FALLTHRU */
	case fds::CursorOp::Set:
	case fds::CursorOp::SetKey:
	case fds::CursorOp::SetRange:
		if (key == nullptr) {
			rc = EINVAL;
		} else {
			rc = fds::internal::cursor_set(mc, key, data, op,
				op == fds::CursorOp::SetRange ? nullptr : &exact);
		}
		break;
	case fds::CursorOp::GetMultiple:
		if (data == nullptr || !(mc->mc_flags & fds::internal::CursorFlags::Initialized)) {
			rc = EINVAL;
			break;
		}
		if (!(mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupFixed))) {
			rc = static_cast<int>(Error::Incompatible);
			break;
		}
		rc = static_cast<int>(Error::Success);
		if (!(mc->mc_xcursor->mx_cursor.mc_flags & fds::internal::CursorFlags::Initialized) ||
			(mc->mc_xcursor->mx_cursor.mc_flags & fds::internal::CursorFlags::Eof))
			break;
		goto fetchm;
	case fds::CursorOp::NextMultiple:
		if (data == nullptr) {
			rc = EINVAL;
			break;
		}
		if (!(mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupFixed))) {
			rc = static_cast<int>(Error::Incompatible);
			break;
		}
		rc = fds::internal::cursor_next(mc, key, data, fds::CursorOp::NextDup);
		if (rc == static_cast<int>(Error::Success)) {
			if (mc->mc_xcursor->mx_cursor.mc_flags & fds::internal::CursorFlags::Initialized) {
				fds::cursor *mx;
fetchm:
				mx = &mc->mc_xcursor->mx_cursor;
				data->mv_size = NUMKEYS(mx->mc_pg[mx->mc_top]) *
					mx->mc_db->md_pad;
				data->mv_data = fds::internal::METADATA(mx->mc_pg[mx->mc_top]);
				mx->mc_ki[mx->mc_top] = NUMKEYS(mx->mc_pg[mx->mc_top])-1;
			} else {
				rc = static_cast<int>(Error::NotFound);
			}
		}
		break;
	case fds::CursorOp::PrevMultiple:
		if (data == nullptr) {
			rc = EINVAL;
			break;
		}
		if (!(mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupFixed))) {
			rc = static_cast<int>(Error::Incompatible);
			break;
		}
		if (!(mc->mc_flags & fds::internal::CursorFlags::Initialized))
			rc = fds::internal::cursor_last(mc, key, data);
		else
			rc = static_cast<int>(Error::Success);
		if (rc == static_cast<int>(Error::Success)) {
			fds::cursor *const mx = &mc->mc_xcursor->mx_cursor;
			if (mx->mc_flags & fds::internal::CursorFlags::Initialized) {
				rc = fds::internal::cursor_sibling(mx, 0);
				if (rc == static_cast<int>(Error::Success))
					goto fetchm;
			} else {
				rc = static_cast<int>(Error::NotFound);
			}
		}
		break;
	case fds::CursorOp::Next:
	case fds::CursorOp::NextDup:
	case fds::CursorOp::NextNodup:
		rc = fds::internal::cursor_next(mc, key, data, op);
		break;
	case fds::CursorOp::Prev:
	case fds::CursorOp::PrevDup:
	case fds::CursorOp::PrevNodup:
		rc = fds::internal::cursor_prev(mc, key, data, op);
		break;
	case fds::CursorOp::First:
		rc = fds::internal::cursor_first(mc, key, data);
		break;
	case fds::CursorOp::FirstDup:
		mfunc = fds::internal::cursor_first;
	mmove:
		if (data == nullptr || !(mc->mc_flags & fds::internal::CursorFlags::Initialized)) {
			rc = EINVAL;
			break;
		}
		if (mc->mc_xcursor == nullptr) {
			rc = static_cast<int>(Error::Incompatible);
			break;
		}
		if (mc->mc_ki[mc->mc_top] >= NUMKEYS(mc->mc_pg[mc->mc_top])) {
			mc->mc_ki[mc->mc_top] = NUMKEYS(mc->mc_pg[mc->mc_top]);
			rc = static_cast<int>(Error::NotFound);
			break;
		}
		mc->mc_flags &= ~fds::internal::CursorFlags::Eof;
		{
			fds::internal::FDS_node *const leaf = fds::internal::NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);
			if (!fds::internal::nodeIsDupData(leaf)) {
				fds::internal::FDS_GET_KEY(leaf, key);
				rc = fds::internal::node_read(mc, leaf, data);
				break;
			}
		}
		if (!(mc->mc_xcursor->mx_cursor.mc_flags & fds::internal::CursorFlags::Initialized)) {
			rc = EINVAL;
			break;
		}
		rc = mfunc(&mc->mc_xcursor->mx_cursor, data, nullptr);
		break;
	case fds::CursorOp::Last:
		rc = fds::internal::cursor_last(mc, key, data);
		break;
	case fds::CursorOp::LastDup:
		mfunc = fds::internal::cursor_last;
		goto mmove;
	default:
		DPRINTF(("unhandled/unimplemented cursor operation %u", op));
		rc = EINVAL;
		break;
	}

	if (mc->mc_flags & fds::internal::CursorFlags::Del)
		mc->mc_flags ^= fds::internal::CursorFlags::Del;

	return rc;
}

} // namespace fds

// Backward-compatible wrapper
int fds_cursor_get(fds::cursor *mc, fds::val *key, fds::val *data, fds::CursorOp op) {
	return fds::cursor_get(mc, key, data, op);
}

namespace fds::internal {

/*============================================================================
 * Touch Function
 *============================================================================*/

// Touch all the pages in the cursor stack. Set mc_top.
// Makes sure all the pages are writable, before attempting a write operation.
// mc: The cursor to operate on.
// Purpose: Ensure all pages in cursor stack are writable before modification
// Public: Returns 0 on success or error; called internally before put/del
// Internal: For named DBs, touches DB record in MAIN_TID; copies pages from parent txn via page_touch
int
cursor_touch(fds::cursor *mc)
{
	int rc = static_cast<int>(fds::Error::Success);

	if (mc->mc_dbi >= CORE_DBS && !(*mc->mc_dbflag & (static_cast<unsigned char>(DbStateFlags::Dirty)|static_cast<unsigned char>(DbStateFlags::DupData)))) {
		/* Touch DB record of named DB */
		fds::cursor mc2;
		FDS_xcursor mcx;
		if (TXN_DBI_CHANGED(mc->mc_txn, mc->mc_dbi))
			return static_cast<int>(fds::Error::BadDbi);
		cursor_init(&mc2, mc->mc_txn, MAIN_TID, &mcx);
		rc = page_search(&mc2, &mc->mc_dbx->md_name, FDS_PS_MODIFY);
		if (rc)
			 return rc;
		*mc->mc_dbflag |= static_cast<unsigned char>(DbStateFlags::Dirty);
	}
	mc->mc_top = 0;
	if (mc->mc_snum) {
		do {
			rc = page_touch(mc);
		} while (!rc && ++(mc->mc_top) < mc->mc_snum);
		mc->mc_top = mc->mc_snum-1;
	}
	return rc;
}

/*============================================================================
 * Put Functions
 *============================================================================*/

// Purpose: Internal implementation of cursor put - insert or update key/data pair
// Public: Returns 0 on success, fds::Error::KeyExist (NoOverwrite), fds::Error::BadValsize, or error
// Internal: Handles page splits, overflow pages, DUPSORT sub-pages/sub-DBs, WriteFlags::Multiple batch insert
int
cursor_put_inner(fds::cursor *mc, fds::val *key, fds::val *data,
    unsigned int flags)
{
	fds::db		*env;
	FDS_node	*leaf = nullptr;
	FDS_page	*fp, *mp, *sub_root = nullptr;
	uint16_t	fp_flags;
	fds::val		xdata, *rdata, dkey, olddata;
	FDS_dbi dummy;
	int do_sub = 0, insert_key, insert_data;
	unsigned int mcount = 0, dcount = 0, nospill;
	size_t nsize;
	int rc, rc2;
	unsigned int nflags;
	DKBUF;

	if (mc == nullptr || key == nullptr)
		return EINVAL;

	env = mc->mc_txn->mt_env;

	/* Check this first so counter will always be zero on any
	 * early failures.
	 */
	if (flags & static_cast<unsigned>(fds::WriteFlags::Multiple)) {
		dcount = (unsigned)data[1].mv_size;
		data[1].mv_size = 0;
		if (!F_ISSET(mc->mc_db->md_flags, static_cast<uint16_t>(fds::TableFlags::DupFixed)))
			return static_cast<int>(fds::Error::Incompatible);
	}

	nospill = flags & static_cast<unsigned>(fds::WriteFlags::NoSpill);
	flags &= ~static_cast<unsigned>(fds::WriteFlags::NoSpill);

	if (mc->mc_txn->mt_flags & (static_cast<unsigned>(TxnFlags::RdOnly)|static_cast<unsigned>(TxnFlags::Blocked)))
		return (mc->mc_txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : static_cast<int>(fds::Error::BadTxn);

	if (key->mv_size-1 >= (size_t)ENV_MAXKEY(env))
		return static_cast<int>(fds::Error::BadValsize);

#if SIZE_MAX > MAXDATASIZE
	if (data->mv_size > ((mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) ? ENV_MAXKEY(env) : MAXDATASIZE))
		return static_cast<int>(fds::Error::BadValsize);
#else
	if ((mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) && data->mv_size > ENV_MAXKEY(env))
		return static_cast<int>(fds::Error::BadValsize);
#endif

	DPRINTF(("==> put db %d key [%s], size %" Z "u, data size %" Z "u",
		DDBI(mc), DKEY(key), key ? key->mv_size : 0, data->mv_size));

	dkey.mv_size = 0;

	if (flags & static_cast<unsigned>(fds::WriteFlags::Current)) {
		if (!(mc->mc_flags & CursorFlags::Initialized))
			return EINVAL;
		rc = static_cast<int>(fds::Error::Success);
	} else if (mc->mc_db->md_root == P_INVALID) {
		/* new database, cursor has nothing to point to */
		mc->mc_snum = 0;
		mc->mc_top = 0;
		mc->mc_flags &= ~CursorFlags::Initialized;
		rc = FDS_NO_ROOT;
	} else {
		int exact = 0;
		fds::val d2;
		if (flags & static_cast<unsigned>(fds::WriteFlags::Append)) {
			fds::val k2;
			rc = cursor_last(mc, &k2, &d2);
			if (rc == 0) {
				rc = mc->mc_dbx->md_cmp(key, &k2);
				if (rc > 0) {
					rc = static_cast<int>(fds::Error::NotFound);
					mc->mc_ki[mc->mc_top]++;
				} else {
					/* new key is <= last key */
					rc = static_cast<int>(fds::Error::KeyExist);
				}
			}
		} else {
			rc = cursor_set(mc, key, &d2, fds::CursorOp::Set, &exact);
		}
		if ((flags & static_cast<unsigned>(fds::WriteFlags::NoOverwrite)) && rc == 0) {
			DPRINTF(("duplicate key [%s]", DKEY(key)));
			*data = d2;
			return static_cast<int>(fds::Error::KeyExist);
		}
		if (rc && rc != static_cast<int>(fds::Error::NotFound))
			return rc;
	}

	if (mc->mc_flags & CursorFlags::Del)
		mc->mc_flags ^= CursorFlags::Del;

	/* Cursor is positioned, check for room in the dirty list */
	if (!nospill) {
		if (flags & static_cast<unsigned>(fds::WriteFlags::Multiple)) {
			rdata = &xdata;
			xdata.mv_size = data->mv_size * dcount;
		} else {
			rdata = data;
		}
		if ((rc2 = page_spill(mc, key, rdata)))
			return rc2;
	}

	if (rc == FDS_NO_ROOT) {
		FDS_page *np;
		/* new database, write a root leaf page */
		DPUTS("allocating new root leaf page");
		if ((rc2 = page_new(mc, to_uint16(PageFlags::Leaf), 1, &np))) {
			return rc2;
		}
		cursor_push(mc, np);
		mc->mc_db->md_root = np->mp_pgno;
		mc->mc_db->md_depth++;
		*mc->mc_dbflag |= static_cast<unsigned char>(DbStateFlags::Dirty);
		if ((mc->mc_db->md_flags & (static_cast<uint16_t>(fds::TableFlags::DupSort)|static_cast<uint16_t>(fds::TableFlags::DupFixed)))
			== static_cast<uint16_t>(fds::TableFlags::DupFixed))
			MP_FLAGS(np) |= to_uint16(PageFlags::Leaf2);
		mc->mc_flags |= CursorFlags::Initialized;
	} else {
		/* make sure all cursor pages are writable */
		rc2 = cursor_touch(mc);
		if (rc2)
			return rc2;
	}

	insert_key = insert_data = rc;
	if (insert_key) {
		/* The key does not exist */
		DPRINTF(("inserting key at index %i", mc->mc_ki[mc->mc_top]));
		if ((mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) &&
			LEAFSIZE(key, data) > env->me_nodemax)
		{
			/* Too big for a node, insert in sub-DB.  Set up an empty
			 * "old sub-page" for prep_subDB to expand to a full page.
			 */
			fp_flags = to_uint16(PageFlags::Leaf | PageFlags::Dirty);
			fp = (FDS_page *)env->me_pbuf;
			fp->mp_pad = (uint16_t)data->mv_size; /* used if TableFlags::DupFixed */
			MP_LOWER(fp) = MP_UPPER(fp) = (PAGEHDRSZ-PAGEBASE);
			olddata.mv_size = PAGEHDRSZ;
			goto prep_subDB;
		}
	} else {
		/* there's only a key anyway, so this is a no-op */
		if (IS_LEAF2(mc->mc_pg[mc->mc_top])) {
			char *ptr;
			unsigned int ksize;
			ksize = mc->mc_db->md_pad;
			if (key->mv_size != ksize)
				return static_cast<int>(fds::Error::BadValsize);
			ptr = LEAF2KEY(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top], ksize);
			memcpy(ptr, key->mv_data, ksize);
fix_parent:
			/* if overwriting slot 0 of leaf, need to
			 * update branch key if there is a parent page
			 */
			if (mc->mc_top && !mc->mc_ki[mc->mc_top]) {
				unsigned short dtop = 1;
				mc->mc_top--;
				/* slot 0 is always an empty key, find real slot */
				while (mc->mc_top && !mc->mc_ki[mc->mc_top]) {
					mc->mc_top--;
					dtop++;
				}
				if (mc->mc_ki[mc->mc_top])
					rc2 = update_key(mc, key);
				else
					rc2 = static_cast<int>(fds::Error::Success);
				mc->mc_top += dtop;
				if (rc2)
					return rc2;
			}
			return static_cast<int>(fds::Error::Success);
		}

more:
		leaf = NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);
		olddata.mv_size = NODEDSZ(leaf);
		olddata.mv_data = NODEDATA(leaf);

		/* DB has dups? */
		if (F_ISSET(mc->mc_db->md_flags, static_cast<uint16_t>(fds::TableFlags::DupSort))) {
			/* Prepare (sub-)page/sub-DB to accept the new item,
			 * if needed.  fp: old sub-page or a header faking
			 * it.  mp: new (sub-)page.  offset: growth in page
			 * size.  xdata: node data with new page or DB.
			 */
			unsigned	i;
			unsigned	offset;
			offset = 0;
			mp = fp = (FDS_page *)(xdata.mv_data = env->me_pbuf);
			mp->mp_pgno = mc->mc_pg[mc->mc_top]->mp_pgno;

			/* Was a single item before, must convert now */
			if (!nodeIsDupData(leaf)) {
				fds::cmp_func *dcmp;
				/* Just overwrite the current item */
				if (flags == static_cast<unsigned>(fds::WriteFlags::Current))
					goto current;
				dcmp = mc->mc_dbx->md_dcmp;
				if (NEED_CMP_CLONG(dcmp, olddata.mv_size))
					dcmp = cmp_clong;
				/* does data match? */
				if (!dcmp(data, &olddata)) {
					if (flags & (static_cast<unsigned>(fds::WriteFlags::NoDupData) | static_cast<unsigned>(fds::WriteFlags::AppendDup)))
						return static_cast<int>(fds::Error::KeyExist);
					/* overwrite it */
					goto current;
				}

				/* Back up original data item */
				dkey.mv_size = olddata.mv_size;
				dkey.mv_data = memcpy(fp+1, olddata.mv_data, olddata.mv_size);

				/* Make sub-page header for the dup items, with dummy body */
				MP_FLAGS(fp) = to_uint16(PageFlags::Leaf | PageFlags::Dirty | PageFlags::Subp);
				MP_LOWER(fp) = (PAGEHDRSZ-PAGEBASE);
				xdata.mv_size = PAGEHDRSZ + dkey.mv_size + data->mv_size;
				if (mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupFixed)) {
					MP_FLAGS(fp) |= to_uint16(PageFlags::Leaf2);
					fp->mp_pad = (uint16_t)data->mv_size;
					xdata.mv_size += 2 * data->mv_size;	/* leave space for 2 more */
				} else {
					xdata.mv_size += 2 * (sizeof(indx_t) + NODESIZE) +
						(dkey.mv_size & 1) + (data->mv_size & 1);
				}
				MP_UPPER(fp) = (indx_t)(xdata.mv_size - PAGEBASE);
				olddata.mv_size = xdata.mv_size; /* pretend olddata is fp */
			} else if (hasNodeFlag(leaf->mn_flags, NodeFlags::SubData)) {
				/* Data is on sub-DB, just store it */
				flags |= fromNodeFlags(NodeFlags::DupData | NodeFlags::SubData);
				goto put_sub;
			} else {
				/* Data is on sub-page */
				fp = (FDS_page *)olddata.mv_data;
				switch (flags) {
				default:
					if (!(mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupFixed))) {
						offset = EVEN(NODESIZE + sizeof(indx_t) +
							data->mv_size);
						break;
					}
					offset = fp->mp_pad;
					if (SIZELEFT(fp) < offset) {
						offset *= 4; /* space for 4 more */
						break;
					}
					/* FALLTHRU */ /* Big enough TableFlags::DupFixed sub-page */
				case static_cast<unsigned>(fds::WriteFlags::Current):
					MP_FLAGS(fp) |= to_uint16(PageFlags::Dirty);
					COPY_PGNO(MP_PGNO(fp), MP_PGNO(mp));
					mc->mc_xcursor->mx_cursor.mc_pg[0] = fp;
					flags |= fromNodeFlags(NodeFlags::DupData);
					goto put_sub;
				}
				xdata.mv_size = olddata.mv_size + offset;
			}

			fp_flags = MP_FLAGS(fp);
			if (NODESIZE + NODEKSZ(leaf) + xdata.mv_size > env->me_nodemax) {
					/* Too big for a sub-page, convert to sub-DB */
					fp_flags &= ~to_uint16(PageFlags::Subp);
prep_subDB:
					if (mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupFixed)) {
						fp_flags |= to_uint16(PageFlags::Leaf2);
						dummy.md_pad = fp->mp_pad;
						dummy.md_flags = static_cast<uint16_t>(fds::TableFlags::DupFixed);
						if (mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::IntegerDup))
							dummy.md_flags |= static_cast<uint16_t>(fds::TableFlags::IntegerKey);
					} else {
						dummy.md_pad = 0;
						dummy.md_flags = 0;
					}
					dummy.md_depth = 1;
					dummy.md_branch_pages = 0;
					dummy.md_leaf_pages = 1;
					dummy.md_overflow_pages = 0;
					dummy.md_entries = NUMKEYS(fp);
					xdata.mv_size = sizeof(FDS_dbi);
					xdata.mv_data = &dummy;
					if ((rc = page_alloc(mc, 1, &mp)))
						return rc;
					offset = (unsigned)(env->me_psize - olddata.mv_size);
					flags |= fromNodeFlags(NodeFlags::DupData | NodeFlags::SubData);
					dummy.md_root = mp->mp_pgno;
					sub_root = mp;
			}
			if (mp != fp) {
				MP_FLAGS(mp) = fp_flags | to_uint16(PageFlags::Dirty);
				MP_PAD(mp)   = MP_PAD(fp);
				MP_LOWER(mp) = MP_LOWER(fp);
				MP_UPPER(mp) = MP_UPPER(fp) + offset;
				if (fp_flags & to_uint16(PageFlags::Leaf2)) {
					memcpy(METADATA(mp), METADATA(fp), NUMKEYS(fp) * fp->mp_pad);
				} else {
					memcpy((char *)mp + MP_UPPER(mp) + PAGEBASE, (char *)fp + MP_UPPER(fp) + PAGEBASE,
						olddata.mv_size - MP_UPPER(fp) - PAGEBASE);
					memcpy((char *)MP_PTRS(mp), (char *)MP_PTRS(fp), NUMKEYS(fp) * sizeof(mp->mp_ptrs[0]));
					for (i=0; i<NUMKEYS(fp); i++)
						mp->mp_ptrs[i] += offset;
				}
			}

			rdata = &xdata;
			flags |= fromNodeFlags(NodeFlags::DupData);
			do_sub = 1;
			if (!insert_key)
				node_del(mc, 0);
			goto new_sub;
		}
current:
		/* LMDB passes SubData in 'flags' to write a DB record */
		if ((leaf->mn_flags ^ flags) & fromNodeFlags(NodeFlags::SubData))
			return static_cast<int>(fds::Error::Incompatible);
		/* overflow page overwrites need special handling */
		if (nodeIsBigData(leaf)) {
			FDS_page *omp;
			pgno_t pg;
			int level, ovpages, dpages = (int)OVPAGES(data->mv_size, env->me_psize);

			memcpy(&pg, olddata.mv_data, sizeof(pg));
			if ((rc2 = page_get(mc, pg, &omp, &level)) != 0)
				return rc2;
			ovpages = static_cast<int>(omp->mp_pages);

			/* Is the ov page large enough? */
			if (ovpages >= dpages) {
			  if (!(omp->mp_flags & to_uint16(PageFlags::Dirty)) &&
				  (level || (env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap))))
			  {
				rc = page_unspill(mc->mc_txn, omp, &omp);
				if (rc)
					return rc;
				level = 0;		/* dirty in this txn or clean */
			  }
			  /* Is it dirty? */
			  if (omp->mp_flags & to_uint16(PageFlags::Dirty)) {
				/* yes, overwrite it. Note in this case we don't
				 * bother to try shrinking the page if the new data
				 * is smaller than the overflow threshold.
				 */
				if (level > 1) {
					/* It is writable only in a parent txn */
					size_t sz = (size_t) env->me_psize * ovpages, off;
					FDS_page *np = page_malloc(mc->mc_txn, ovpages);
					FDS_ID2 id2;
					if (!np)
						return ENOMEM;
					id2.mid = pg;
					id2.mptr = np;
					/* Note - this page is already counted in parent's dirty_room */
					rc2 = mid2l_insert(mc->mc_txn->mt_u.dirty_list, &id2);
					fds_cassert(mc, rc2 == 0);
					/* Currently we make the page look as with put() in the
					 * parent txn, in case the user peeks at WriteFlags::Reserve
					 * or unused parts. Some users treat ovpages specially.
					 */
					if (!(flags & static_cast<unsigned>(fds::WriteFlags::Reserve))) {
						/* Skip the part where LMDB will put *data.
						 * Copy end of page, adjusting alignment so
						 * compiler may copy words instead of bytes.
						 */
						off = (PAGEHDRSZ + data->mv_size) & -(int)sizeof(size_t);
						memcpy((size_t *)((char *)np + off),
							(size_t *)((char *)omp + off), sz - off);
						sz = PAGEHDRSZ;
					}
					memcpy(np, omp, sz); /* Copy beginning of page */
					omp = np;
				}
				SETDSZ(leaf, data->mv_size);
				if (F_ISSET(flags, static_cast<unsigned>(fds::WriteFlags::Reserve)))
					data->mv_data = METADATA(omp);
				else
					memcpy(METADATA(omp), data->mv_data, data->mv_size);
				return static_cast<int>(fds::Error::Success);
			  }
			}
			if ((rc2 = ovpage_free(mc, omp)) != static_cast<int>(fds::Error::Success))
				return rc2;
		} else if (data->mv_size == olddata.mv_size) {
			/* same size, just replace it. Note that we could
			 * also reuse this node if the new data is smaller,
			 * but instead we opt to shrink the node in that case.
			 */
			if (F_ISSET(flags, static_cast<unsigned>(fds::WriteFlags::Reserve)))
				data->mv_data = olddata.mv_data;
			else if (!(mc->mc_flags & CursorFlags::Sub))
				memcpy(olddata.mv_data, data->mv_data, data->mv_size);
			else {
				if (key->mv_size != NODEKSZ(leaf))
					goto new_ksize;
				memcpy(NODEKEY(leaf), key->mv_data, key->mv_size);
				goto fix_parent;
			}
			return static_cast<int>(fds::Error::Success);
		}
new_ksize:
		node_del(mc, 0);
	}

	rdata = data;

new_sub:
	nflags = flags & NODE_ADD_FLAGS_MASK;
	nsize = IS_LEAF2(mc->mc_pg[mc->mc_top]) ? key->mv_size : leaf_size(env, key, rdata);
	if (SIZELEFT(mc->mc_pg[mc->mc_top]) < nsize) {
		if ((flags & fromNodeFlags(NodeFlags::DupData | NodeFlags::SubData)) == fromNodeFlags(NodeFlags::DupData))
			nflags &= ~static_cast<unsigned>(fds::WriteFlags::Append); /* sub-page may need room to grow */
		if (!insert_key)
			nflags |= FDS_SPLIT_REPLACE;
		rc = page_split(mc, key, rdata, P_INVALID, nflags);
	} else {
		/* There is room already in this leaf page. */
		rc = node_add(mc, mc->mc_ki[mc->mc_top], key, rdata, 0, nflags);
		if (rc == 0) {
			/* Adjust other cursors pointing to mp */
			fds::cursor *m2, *m3;
			fds::tid dbi = mc->mc_dbi;
			unsigned i = mc->mc_top;
			FDS_page *mp = mc->mc_pg[i];

			for (m2 = mc->mc_txn->mt_cursors[dbi]; m2; m2=m2->mc_next) {
				if (mc->mc_flags & CursorFlags::Sub)
					m3 = &m2->mc_xcursor->mx_cursor;
				else
					m3 = m2;
				if (m3 == mc || m3->mc_snum < mc->mc_snum || m3->mc_pg[i] != mp) continue;
				if (m3->mc_ki[i] >= mc->mc_ki[i] && insert_key) {
					m3->mc_ki[i]++;
				}
				XCURSOR_REFRESH(m3, i, mp);
			}
		}
	}

	if (rc == static_cast<int>(fds::Error::Success)) {
		/* Now store the actual data in the child DB. Note that we're
		 * storing the user data in the keys field, so there are strict
		 * size limits on dupdata. The actual data fields of the child
		 * DB are all zero size.
		 */
		if (do_sub) {
			int xflags, new_dupdata;
			fds::size_t ecount;
put_sub:
			xdata.mv_size = 0;
			xdata.mv_data = (void *)"";
			leaf = NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);
			if ((flags & (static_cast<unsigned>(fds::WriteFlags::Current) | static_cast<unsigned>(fds::WriteFlags::AppendDup))) == static_cast<unsigned>(fds::WriteFlags::Current)) {
				xflags = static_cast<unsigned>(fds::WriteFlags::Current | fds::WriteFlags::NoSpill);
			} else {
				xcursor_init1(mc, leaf);
				xflags = (flags & static_cast<unsigned>(fds::WriteFlags::NoDupData)) ?
					static_cast<unsigned>(fds::WriteFlags::NoOverwrite | fds::WriteFlags::NoSpill) : static_cast<unsigned>(fds::WriteFlags::NoSpill);
			}
			if (sub_root)
				mc->mc_xcursor->mx_cursor.mc_pg[0] = sub_root;
			new_dupdata = (int)dkey.mv_size;
			/* converted, write the original data first */
			if (dkey.mv_size) {
				rc = cursor_put_inner(&mc->mc_xcursor->mx_cursor, &dkey, &xdata, xflags);
				if (rc)
					goto bad_sub;
				/* we've done our job */
				dkey.mv_size = 0;
			}
			if (!hasNodeFlag(leaf->mn_flags, NodeFlags::SubData) || sub_root) {
				/* Adjust other cursors pointing to mp */
				fds::cursor *m2;
				FDS_xcursor *mx = mc->mc_xcursor;
				unsigned i = mc->mc_top;
				FDS_page *mp = mc->mc_pg[i];

				for (m2 = mc->mc_txn->mt_cursors[mc->mc_dbi]; m2; m2=m2->mc_next) {
					if (m2 == mc || m2->mc_snum < mc->mc_snum) continue;
					if (!(m2->mc_flags & CursorFlags::Initialized)) continue;
					if (m2->mc_pg[i] == mp) {
						if (m2->mc_ki[i] == mc->mc_ki[i]) {
							xcursor_init2(m2, mx, new_dupdata);
						} else if (!insert_key) {
							XCURSOR_REFRESH(m2, i, mp);
						}
					}
				}
			}
			ecount = mc->mc_xcursor->mx_db.md_entries;
			if (flags & static_cast<unsigned>(fds::WriteFlags::AppendDup))
				xflags |= static_cast<unsigned>(fds::WriteFlags::Append);
			rc = cursor_put_inner(&mc->mc_xcursor->mx_cursor, data, &xdata, xflags);
			if (flags & fromNodeFlags(NodeFlags::SubData)) {
				void *db = NODEDATA(leaf);
				memcpy(db, &mc->mc_xcursor->mx_db, sizeof(FDS_dbi));
			}
			insert_data = (int)(mc->mc_xcursor->mx_db.md_entries - ecount);
		}
		/* Increment count unless we just replaced an existing item. */
		if (insert_data)
			mc->mc_db->md_entries++;
		if (insert_key) {
			/* Invalidate txn if we created an empty sub-DB */
			if (rc)
				goto bad_sub;
			/* If we succeeded and the key didn't exist before,
			 * make sure the cursor is marked valid.
			 */
			mc->mc_flags |= CursorFlags::Initialized;
		}
		if (flags & static_cast<unsigned>(fds::WriteFlags::Multiple)) {
			if (!rc) {
				mcount++;
				/* let caller know how many succeeded, if any */
				data[1].mv_size = mcount;
				if (mcount < dcount) {
					data[0].mv_data = (char *)data[0].mv_data + data[0].mv_size;
					insert_key = insert_data = 0;
					goto more;
				}
			}
		}
		return rc;
bad_sub:
		if (rc == static_cast<int>(fds::Error::KeyExist))	/* should not happen, we deleted that item */
			rc = static_cast<int>(fds::Error::Problem);
	}
	mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
	return rc;
}

} // namespace fds::internal

namespace fds {

// Purpose: Public wrapper for cursor_put_inner with debug tracing
// Public: Store key/data pair; flags control overwrite, append, reserve behavior
// Internal: Delegates to cursor_put_inner; adds FDS_TRACE logging
int
cursor_put(cursor *mc, val *key, val *data, unsigned int flags)
{
	DKBUF;
	DDBUF;
	int rc = fds::internal::cursor_put_inner(mc, key, data, flags);
	FDS_TRACE(("%p, %" Z "u[%s], %" Z "u%s, %u",
		mc, key ? key->mv_size:0, DKEY(key), data ? data->mv_size:0,
			data ? dval(mc->mc_txn, mc->mc_dbi, data, dbuf):"", flags));
	return rc;
}

} // namespace fds

// Backward-compatible wrapper
int fds_cursor_put(fds::cursor *mc, fds::val *key, fds::val *data, unsigned int flags) {
	return fds::cursor_put(mc, key, data, flags);
}

namespace fds::internal {

/*============================================================================
 * Delete Functions
 *============================================================================*/

// Purpose: Internal implementation of cursor delete - remove current key/data pair
// Public: Returns 0 on success, EACCES (read-only), fds::Error::NotFound, or error
// Internal: Handles DUPSORT (single dup vs all dups), overflow page freeing, sub-DB cleanup
int
cursor_del_inner(fds::cursor *mc, unsigned int flags)
{
	if (mc->mc_txn->mt_flags & (static_cast<unsigned>(TxnFlags::RdOnly)|static_cast<unsigned>(TxnFlags::Blocked)))
		return (mc->mc_txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : static_cast<int>(fds::Error::BadTxn);

	if (!(mc->mc_flags & CursorFlags::Initialized))
		return EINVAL;

	if (mc->mc_ki[mc->mc_top] >= NUMKEYS(mc->mc_pg[mc->mc_top]))
		return static_cast<int>(fds::Error::NotFound);

	int rc = 0;
	if (!(flags & static_cast<unsigned>(fds::WriteFlags::NoSpill)) && (rc = page_spill(mc, nullptr, nullptr)))
		return rc;

	rc = cursor_touch(mc);
	if (rc)
		return rc;

	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	if (!IS_LEAF(mp))
		return static_cast<int>(fds::Error::Corrupted);
	if (IS_LEAF2(mp))
		return cursor_del0(mc);

	FDS_node *leaf = NODEPTR(mp, mc->mc_ki[mc->mc_top]);

	if (nodeIsDupData(leaf)) {
		if (flags & static_cast<unsigned>(fds::WriteFlags::NoDupData)) {
			/* cursor_del0() will subtract the final entry */
			mc->mc_db->md_entries -= mc->mc_xcursor->mx_db.md_entries - 1;
			mc->mc_xcursor->mx_cursor.mc_flags &= ~CursorFlags::Initialized;
		} else {
			if (!nodeIsSubData(leaf)) {
				mc->mc_xcursor->mx_cursor.mc_pg[0] = (FDS_page *)NODEDATA(leaf);
			}
			rc = cursor_del_inner(&mc->mc_xcursor->mx_cursor, static_cast<unsigned>(fds::WriteFlags::NoSpill));
			if (rc)
				return rc;
			/* If sub-DB still has entries, we're done */
			if (mc->mc_xcursor->mx_db.md_entries) {
				if (hasNodeFlag(leaf->mn_flags, NodeFlags::SubData)) {
					/* update subDB info */
					void *db = NODEDATA(leaf);
					memcpy(db, &mc->mc_xcursor->mx_db, sizeof(FDS_dbi));
				} else {
					/* shrink fake page */
					node_shrink(mp, mc->mc_ki[mc->mc_top]);
					leaf = NODEPTR(mp, mc->mc_ki[mc->mc_top]);
					mc->mc_xcursor->mx_cursor.mc_pg[0] = (FDS_page *)NODEDATA(leaf);
					/* fix other sub-DB cursors pointed at fake pages on this page */
					for (fds::cursor *m2 = mc->mc_txn->mt_cursors[mc->mc_dbi]; m2; m2=m2->mc_next) {
						if (m2 == mc || m2->mc_snum < mc->mc_snum) continue;
						if (!(m2->mc_flags & CursorFlags::Initialized)) continue;
						if (m2->mc_pg[mc->mc_top] == mp) {
							XCURSOR_REFRESH(m2, mc->mc_top, mp);
						}
					}
				}
				mc->mc_db->md_entries--;
				return rc;
			} else {
				mc->mc_xcursor->mx_cursor.mc_flags &= ~CursorFlags::Initialized;
			}
			/* otherwise fall thru and delete the sub-DB */
		}

		if (hasNodeFlag(leaf->mn_flags, NodeFlags::SubData)) {
			/* add all the child DB's pages to the free list */
			rc = table_drop0(&mc->mc_xcursor->mx_cursor, 0);
			if (rc) {
				mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
				return rc;
			}
		}
	}
	/* LMDB passes SubData in 'flags' to delete a DB record */
	else if ((leaf->mn_flags ^ flags) & fromNodeFlags(NodeFlags::SubData)) {
		mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
		return static_cast<int>(fds::Error::Incompatible);
	}

	/* add overflow pages to free list */
	if (nodeIsBigData(leaf)) {
		pgno_t pg;
		memcpy(&pg, NODEDATA(leaf), sizeof(pg));
		FDS_page *omp = nullptr;
		rc = page_get(mc, pg, &omp, nullptr);
		if (rc) {
			mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
			return rc;
		}
		rc = ovpage_free(mc, omp);
		if (rc) {
			mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
			return rc;
		}
	}

	return cursor_del0(mc);
}

} // namespace fds::internal

namespace fds {

// Purpose: Public wrapper for cursor_del_inner with debug tracing
// Public: Delete current item; WriteFlags::NoDupData deletes all duplicates for key
// Internal: Delegates to cursor_del_inner; adds FDS_TRACE logging
int
cursor_del(cursor *mc, unsigned int flags)
{
	FDS_TRACE(("%p, %u",
		mc, flags));
	return fds::internal::cursor_del_inner(mc, flags);
}

} // namespace fds

// Backward-compatible wrapper
int fds_cursor_del(fds::cursor *mc, unsigned int flags) {
	return fds::cursor_del(mc, flags);
}

namespace fds::internal {

// Complete a delete operation started by fds_cursor_del().
// Purpose: Finalize node deletion, rebalance tree, and adjust other cursors
// Public: Returns 0 on success or error; sets CursorFlags::Del flag on affected cursors
// Internal: Calls node_del then rebalance; updates sibling cursor positions
int
cursor_del0(fds::cursor *mc)
{
	const fds::tid dbi = mc->mc_dbi;
	const indx_t ki = mc->mc_ki[mc->mc_top];
	FDS_page *mp = mc->mc_pg[mc->mc_top];
	node_del(mc, static_cast<int>(mc->mc_db->md_pad));
	mc->mc_db->md_entries--;
	{
		/* Adjust other cursors pointing to mp */
		for (fds::cursor *m2 = mc->mc_txn->mt_cursors[dbi]; m2; m2 = m2->mc_next) {
			fds::cursor *const m3 = (mc->mc_flags & CursorFlags::Sub) ? &m2->mc_xcursor->mx_cursor : m2;
			if (! (m2->mc_flags & m3->mc_flags & CursorFlags::Initialized))
				continue;
			if (m3 == mc || m3->mc_snum < mc->mc_snum)
				continue;
			if (m3->mc_pg[mc->mc_top] == mp) {
				if (m3->mc_ki[mc->mc_top] == ki) {
					m3->mc_flags |= CursorFlags::Del;
					if (mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) {
						/* Sub-cursor referred into dataset which is gone */
						m3->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
					}
					continue;
				} else if (m3->mc_ki[mc->mc_top] > ki) {
					m3->mc_ki[mc->mc_top]--;
				}
				XCURSOR_REFRESH(m3, mc->mc_top, mp);
			}
		}
	}
	int rc = rebalance(mc);
	if (rc) {
		mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
		return rc;
	}

	/* DB is totally empty now, just bail out.
	 * Other cursors adjustments were already done
	 * by rebalance and aren't needed here.
	 */
	if (!mc->mc_snum) {
		mc->mc_flags |= CursorFlags::Eof;
		return rc;
	}

	mp = mc->mc_pg[mc->mc_top];
	const unsigned int nkeys = NUMKEYS(mp);

	/* Adjust other cursors pointing to mp */
	for (fds::cursor *m2 = mc->mc_txn->mt_cursors[dbi]; !rc && m2; m2 = m2->mc_next) {
		fds::cursor *const m3 = (mc->mc_flags & CursorFlags::Sub) ? &m2->mc_xcursor->mx_cursor : m2;
		if (!(m2->mc_flags & m3->mc_flags & CursorFlags::Initialized))
			continue;
		if (m3->mc_snum < mc->mc_snum)
			continue;
		if (m3->mc_pg[mc->mc_top] == mp) {
			if (m3->mc_ki[mc->mc_top] >= mc->mc_ki[mc->mc_top]) {
			/* if m3 points past last node in page, find next sibling */
				if (m3->mc_ki[mc->mc_top] >= nkeys) {
					rc = cursor_sibling(m3, 1);
					if (rc == static_cast<int>(fds::Error::NotFound)) {
						m3->mc_flags |= CursorFlags::Eof;
						rc = static_cast<int>(fds::Error::Success);
						continue;
					}
					if (rc) {
						mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
						return rc;
					}
				}
				if (m3->mc_xcursor && !(m3->mc_flags & CursorFlags::Eof)) {
					FDS_node *node = NODEPTR(m3->mc_pg[mc->mc_top], m3->mc_ki[mc->mc_top]);
					/* If this node has dupdata, it may need to be reinited
					 * because its data has moved.
					 * If the xcursor was not initd it must be reinited.
					 * Else if node points to a subDB, nothing is needed.
					 * Else (xcursor was initd, not a subDB) needs mc_pg[0] reset.
					 */
					if (hasNodeFlag(node->mn_flags, NodeFlags::DupData)) {
						if (m3->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized) {
							if (!hasNodeFlag(node->mn_flags, NodeFlags::SubData))
								m3->mc_xcursor->mx_cursor.mc_pg[0] = (FDS_page *)NODEDATA(node);
						} else {
							xcursor_init1(m3, node);
							rc = cursor_first(&m3->mc_xcursor->mx_cursor, nullptr, nullptr);
							if (rc) {
								mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
								return rc;
							}
						}
					}
					m3->mc_xcursor->mx_cursor.mc_flags |= CursorFlags::Del;
				}
			}
		}
	}
	mc->mc_flags |= CursorFlags::Del;
	return rc;
}

/*============================================================================
 * Cursor Initialization and Management
 *============================================================================*/

// Initialize a cursor for a given transaction and database.
// Purpose: Set up cursor structure for database access within transaction
// Public: Not directly called; use fds_cursor_open for public API
// Internal: Links to txn arrays (dbs, dbxs, dbflags); sets up xcursor for DUPSORT; handles stale DBs
void
cursor_init(fds::cursor *mc, fds::txn *txn, fds::tid dbi, FDS_xcursor *mx)
{
	mc->mc_next = nullptr;
	mc->mc_backup = nullptr;
	mc->mc_dbi = dbi;
	mc->mc_txn = txn;
	mc->mc_db = &txn->mt_dbs[dbi];
	mc->mc_dbx = &txn->mt_dbxs[dbi];
	mc->mc_dbflag = &txn->mt_dbflags[dbi];
	mc->mc_snum = 0;
	mc->mc_top = 0;
	mc->mc_pg[0] = nullptr;
	mc->mc_ki[0] = 0;
	MC_SET_OVPG(mc, NULL);
	mc->mc_flags = txn->mt_flags & (CursorFlags::OrigRdOnly | CursorFlags::WriteMap);
	if (txn->mt_dbs[dbi].md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) {
		fds_tassert(txn, mx != nullptr);
		mc->mc_xcursor = mx;
		xcursor_init0(mc);
	} else {
		mc->mc_xcursor = nullptr;
	}
	if (*mc->mc_dbflag & static_cast<unsigned char>(DbStateFlags::Stale)) {
		page_search(mc, nullptr, FDS_PS_ROOTONLY);
	}
}

} // namespace fds::internal

namespace fds {

// Purpose: Allocate and initialize cursor for database access
// Public: Returns 0 on success with *ret set, EINVAL, ENOMEM, or fds::Error::BadTxn
// Internal: Allocates cursor+xcursor together; links into txn->mt_cursors for write txns
int
cursor_open(txn *txn, tid dbi, cursor **ret)
{
	cursor *mc;
	size_t size = sizeof(cursor);

	if (!ret || !TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(fds::internal::DbStateFlags::Valid)))
		return EINVAL;

	if (txn->mt_flags & static_cast<unsigned>(fds::internal::TxnFlags::Blocked))
		return static_cast<int>(Error::BadTxn);

	if (dbi == fds::internal::FREE_TID && !fds::internal::F_ISSET(txn->mt_flags, static_cast<unsigned>(fds::internal::TxnFlags::RdOnly)))
		return EINVAL;

	if (txn->mt_dbs[dbi].md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort))
		size += sizeof(fds::internal::FDS_xcursor);

	if ((mc = (cursor *)malloc(size)) != nullptr) {
		fds::internal::cursor_init(mc, txn, dbi, (fds::internal::FDS_xcursor *)(mc + 1));
		if (txn->mt_cursors) {
			mc->mc_next = txn->mt_cursors[dbi];
			txn->mt_cursors[dbi] = mc;
			mc->mc_flags |= fds::internal::CursorFlags::Untrack;
		}
	} else {
		return ENOMEM;
	}

	FDS_TRACE(("%p, %u = %p", txn, dbi, mc));
	*ret = mc;

	return static_cast<int>(Error::Success);
}

// Purpose: Reuse existing cursor with new read-only transaction
// Public: Returns 0 on success or EINVAL; cursor must not be tracked (untracked read cursors only)
// Internal: Re-initializes cursor state while keeping allocated memory
int
cursor_renew(txn *txn, cursor *mc)
{
	if (!mc || !TXN_DBI_EXIST(txn, mc->mc_dbi, static_cast<unsigned char>(fds::internal::DbStateFlags::Valid)))
		return EINVAL;

	if ((mc->mc_flags & fds::internal::CursorFlags::Untrack) || txn->mt_cursors)
		return EINVAL;

	if (txn->mt_flags & static_cast<unsigned>(fds::internal::TxnFlags::Blocked))
		return static_cast<int>(Error::BadTxn);

	fds::internal::cursor_init(mc, txn, mc->mc_dbi, mc->mc_xcursor);
	return static_cast<int>(Error::Success);
}

// Return the count of duplicate data items for the current key
// Purpose: Get number of duplicate values for current key in DUPSORT database
// Public: Returns 0 on success with *countp set, or fds::Error::Incompatible if not DUPSORT
// Internal: Returns 1 for non-dup keys; returns mx_db.md_entries for duplicates
int
cursor_count(cursor *mc, size_t *countp)
{
	if (mc == nullptr || countp == nullptr)
		return EINVAL;

	if (mc->mc_xcursor == nullptr)
		return static_cast<int>(Error::Incompatible);

	if (mc->mc_txn->mt_flags & static_cast<unsigned>(fds::internal::TxnFlags::Blocked))
		return static_cast<int>(Error::BadTxn);

	if (!(mc->mc_flags & fds::internal::CursorFlags::Initialized))
		return EINVAL;

	if (!mc->mc_snum)
		return static_cast<int>(Error::NotFound);

	if (mc->mc_flags & fds::internal::CursorFlags::Eof) {
		if (mc->mc_ki[mc->mc_top] >= NUMKEYS(mc->mc_pg[mc->mc_top]))
			return static_cast<int>(Error::NotFound);
		mc->mc_flags ^= fds::internal::CursorFlags::Eof;
	}

	fds::internal::FDS_node *const leaf = fds::internal::NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);
	if (!fds::internal::nodeIsDupData(leaf)) {
		*countp = 1;
	} else {
		if (!(mc->mc_xcursor->mx_cursor.mc_flags & fds::internal::CursorFlags::Initialized))
			return EINVAL;

		*countp = mc->mc_xcursor->mx_db.md_entries;
	}
	return static_cast<int>(Error::Success);
}

// Purpose: Close cursor and release resources
// Public: Safe to call with NULL; cursor memory freed unless it's a backup cursor
// Internal: Unrefs pages in VL32 mode; unlinks from txn->mt_cursors if tracked
void
cursor_close(cursor *mc)
{
	FDS_TRACE(("%p", mc));
	if (mc) {
		FDS_CURSOR_UNREF(mc, 0);
	}
	if (mc && !mc->mc_backup) {
		/* Remove from txn, if tracked.
		 * A read-only txn (!CursorFlags::Untrack) may have been freed already,
		 * so do not peek inside it.  Only write txns track cursors.
		 */
		if ((mc->mc_flags & fds::internal::CursorFlags::Untrack) && mc->mc_txn->mt_cursors) {
			cursor **prev = &mc->mc_txn->mt_cursors[mc->mc_dbi];
			while (*prev && *prev != mc) prev = &(*prev)->mc_next;
			if (*prev == mc)
				*prev = mc->mc_next;
		}
		free(mc);
	}
}

// Purpose: Get transaction handle associated with cursor
// Public: Returns mc_txn pointer or NULL if cursor is NULL
txn *
cursor_txn(cursor *mc)
{
	if (!mc) return nullptr;
	return mc->mc_txn;
}

// Purpose: Get database handle associated with cursor
// Public: Returns mc_dbi index; undefined behavior if cursor is NULL
tid
cursor_tid(cursor *mc)
{
	return mc->mc_dbi;
}

} // namespace fds

// Backward-compatible wrappers
int fds_cursor_open(fds::txn *txn, fds::tid dbi, fds::cursor **ret) {
	return fds::cursor_open(txn, dbi, ret);
}

int fds_cursor_renew(fds::txn *txn, fds::cursor *mc) {
	return fds::cursor_renew(txn, mc);
}

int fds_cursor_count(fds::cursor *mc, fds::size_t *countp) {
	return fds::cursor_count(mc, countp);
}

void fds_cursor_close(fds::cursor *mc) {
	fds::cursor_close(mc);
}

fds::txn* fds_cursor_txn(fds::cursor *mc) {
	return fds::cursor_txn(mc);
}

fds::tid fds_cursor_tid(fds::cursor *mc) {
	return fds::cursor_tid(mc);
}

/*============================================================================
 * Debug Functions
 *============================================================================*/

#if FDS_DEBUG
namespace fds::internal {
// Purpose: Debug function to verify cursor stack integrity
// Internal: Checks page chain consistency and xcursor alignment; prints errors to stdout
void
cursor_chk(fds::cursor *mc)
{
	if (!mc->mc_snum || !(mc->mc_flags & CursorFlags::Initialized)) return;
	unsigned int i;
	for (i = 0; i < mc->mc_top; i++) {
		FDS_page *const mp = mc->mc_pg[i];
		FDS_node *const node = NODEPTR(mp, mc->mc_ki[i]);
		if (NODEPGNO(node) != mc->mc_pg[i+1]->mp_pgno)
			printf("oops!\n");
	}
	if (mc->mc_ki[i] >= NUMKEYS(mc->mc_pg[i]))
		printf("ack!\n");
	if (XCURSOR_INITED(mc)) {
		FDS_node *const node = NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);
		if (((node->mn_flags & fromNodeFlags(NodeFlags::DupData | NodeFlags::SubData)) == fromNodeFlags(NodeFlags::DupData)) &&
			mc->mc_xcursor->mx_cursor.mc_pg[0] != NODEDATA(node)) {
			printf("blah!\n");
		}
	}
}
} // namespace fds::internal
#endif /* FDS_DEBUG */
