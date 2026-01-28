// btree.cpp - FDS B-tree Operations Implementation
//
// Implementation of B-tree page merge, rebalance, and split operations.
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

#include "btree.h"
#include "scope_exit.h"
#include "cursor.h"
#include "txn.h"
#include "env.h"
#include "freelist.h"
#include "xcursor.h"
#include "util.h"

namespace fds::internal {

/*============================================================================
 * Cursor Helper Functions
 *============================================================================*/

// Purpose: Copy cursor state for temporary operations during tree modifications
// Public: Copies transaction, db, page stack, key indices, and flags from csrc to cdst
// Internal: Does NOT copy xcursor; xcursor set to nullptr by caller after copy
void
cursor_copy(const fds::internal::cursor *csrc, fds::internal::cursor *cdst)
{
	cdst->mc_txn = csrc->mc_txn;
	cdst->mc_dbi = csrc->mc_dbi;
	cdst->mc_db  = csrc->mc_db;
	cdst->mc_dbx = csrc->mc_dbx;
	cdst->mc_snum = csrc->mc_snum;
	cdst->mc_top = csrc->mc_top;
	cdst->mc_flags = csrc->mc_flags;
	MC_SET_OVPG(cdst, MC_OVPG(csrc));

	for (unsigned int i = 0; i < csrc->mc_snum; i++) {
		cdst->mc_pg[i] = csrc->mc_pg[i];
		cdst->mc_ki[i] = csrc->mc_ki[i];
	}
}

/*============================================================================
 * B-tree Page Merge
 *============================================================================*/

// Purpose: Merge source page into destination page during tree rebalancing
// Public: Copies all nodes from csrc to cdst, frees csrc page; returns 0 on success
// Internal: For branch pages, finds lowest key in subtree for node 0; adjusts all cursors in txn
int
page_merge(fds::internal::cursor *csrc, fds::internal::cursor *cdst)
{
	fds::val		 key, data;

	FDS_page *const psrc = csrc->mc_pg[csrc->mc_top];
	FDS_page *pdst = cdst->mc_pg[cdst->mc_top];

	DPRINTF(("merging page %" Yu" into %" Yu, psrc->mp_pgno, pdst->mp_pgno));

	fds_cassert(csrc, csrc->mc_snum > 1);	/* can't merge root page */
	fds_cassert(csrc, cdst->mc_snum > 1);

	/* Mark dst as dirty. */
	{
		const int touchRc = page_touch(cdst);
		if (touchRc)
			return touchRc;
	}

	/* get dst page again now that we've touched it. */
	pdst = cdst->mc_pg[cdst->mc_top];

	/* Move all nodes from src to dst.
	 */
	const unsigned nkeys = NUMKEYS(pdst);
	unsigned int j = nkeys;
	if (IS_LEAF2(psrc)) {
		key.mv_size = csrc->mc_db->md_pad;
		key.mv_data = METADATA(psrc);
		for (unsigned int i = 0; i < NUMKEYS(psrc); i++, j++) {
			const int addRc = node_add(cdst, j, &key, nullptr, 0, 0);
			if (addRc != static_cast<int>(fds::Error::Success))
				return addRc;
			key.mv_data = (char *)key.mv_data + key.mv_size;
		}
	} else {
		for (unsigned int i = 0; i < NUMKEYS(psrc); i++, j++) {
			FDS_node *const srcnode = NODEPTR(psrc, i);
			if (i == 0 && IS_BRANCH(psrc)) {
				fds::internal::cursor mn;
				cursor_copy(csrc, &mn);
				mn.mc_xcursor = nullptr;
				/* must find the lowest key below src */
				const int searchRc = page_search_lowest(&mn);
				if (searchRc)
					return searchRc;
				if (IS_LEAF2(mn.mc_pg[mn.mc_top])) {
					key.mv_size = mn.mc_db->md_pad;
					key.mv_data = LEAF2KEY(mn.mc_pg[mn.mc_top], 0, key.mv_size);
				} else {
					FDS_node *const s2 = NODEPTR(mn.mc_pg[mn.mc_top], 0);
					key.mv_size = NODEKSZ(s2);
					key.mv_data = NODEKEY(s2);
				}
			} else {
				key.mv_size = srcnode->mn_ksize;
				key.mv_data = NODEKEY(srcnode);
			}

			data.mv_size = NODEDSZ(srcnode);
			data.mv_data = NODEDATA(srcnode);
			const int addRc = node_add(cdst, j, &key, &data, NODEPGNO(srcnode), srcnode->mn_flags);
			if (addRc != static_cast<int>(fds::Error::Success))
				return addRc;
		}
	}

	DPRINTF(("dst page %" Yu" now has %u keys (%.1f%% filled)",
	    pdst->mp_pgno, NUMKEYS(pdst),
		(float)PAGEFILL(cdst->mc_txn->mt_env, pdst) / 10));

	/* Unlink the src page from parent and add to free list.
	 */
	csrc->mc_top--;
	node_del(csrc, 0);
	if (csrc->mc_ki[csrc->mc_top] == 0) {
		key.mv_size = 0;
		const int updateRc = update_key(csrc, &key);
		if (updateRc) {
			csrc->mc_top++;
			return updateRc;
		}
	}
	csrc->mc_top++;

	FDS_page *const psrcAfter = csrc->mc_pg[csrc->mc_top];
	/* If not operating on FreeDB, allow this page to be reused
	 * in this txn. Otherwise just add to free list.
	 */
	{
		const int looseRc = page_loose(csrc, psrcAfter);
		if (looseRc)
			return looseRc;
	}
	if (IS_LEAF(psrcAfter))
		csrc->mc_db->md_leaf_pages--;
	else
		csrc->mc_db->md_branch_pages--;
	{
		/* Adjust other cursors pointing to mp */
		const fds::tid dbi = csrc->mc_dbi;
		const unsigned int top = csrc->mc_top;

		for (fds::internal::cursor *m2 = csrc->mc_txn->mt_cursors[dbi]; m2; m2 = m2->mc_next) {
			fds::internal::cursor *m3 = nullptr;
			if (csrc->mc_flags & CursorFlags::Sub)
				m3 = &m2->mc_xcursor->mx_cursor;
			else
				m3 = m2;
			if (m3 == csrc) continue;
			if (m3->mc_snum < csrc->mc_snum) continue;
			if (m3->mc_pg[top] == psrcAfter) {
				m3->mc_pg[top] = pdst;
				m3->mc_ki[top] += nkeys;
				m3->mc_ki[top-1] = cdst->mc_ki[top-1];
			} else if (m3->mc_pg[top-1] == csrc->mc_pg[top-1] &&
				m3->mc_ki[top-1] > csrc->mc_ki[top-1]) {
				m3->mc_ki[top-1]--;
			}
			if (IS_LEAF(psrcAfter))
				XCURSOR_REFRESH(m3, top, m3->mc_pg[top]);
		}
	}
	{
		const unsigned int snum = cdst->mc_snum;
		const uint16_t depth = cdst->mc_db->md_depth;
		cdst->pop();
		const int rebalanceRc = rebalance(cdst);
		/* Did the tree height change? */
		unsigned int newSnum = snum;
		if (depth != cdst->mc_db->md_depth)
			newSnum += cdst->mc_db->md_depth - depth;
		cdst->mc_snum = newSnum;
		cdst->mc_top = newSnum - 1;
		return rebalanceRc;
	}
}

/*============================================================================
 * B-tree Rebalance
 *============================================================================*/

// Purpose: Rebalance B-tree after deletion when page fill drops below threshold
// Public: May collapse root, move keys from neighbor, or merge pages; returns 0 on success
// Internal: Empty root clears tree; single-child branch root collapses; underfilled pages merge/borrow
int
rebalance(fds::internal::cursor *mc)
{
	fds::internal::cursor	mn;

	const unsigned int minkeys = IS_BRANCH(mc->mc_pg[mc->mc_top]) ? 2 : 1;
	const unsigned int thresh = IS_BRANCH(mc->mc_pg[mc->mc_top]) ? 1 : FILL_THRESHOLD;

	DPRINTF(("rebalancing %s page %" Yu" (has %u keys, %.1f%% full)",
	    IS_LEAF(mc->mc_pg[mc->mc_top]) ? "leaf" : "branch",
	    dbg_pgno(mc->mc_pg[mc->mc_top]), NUMKEYS(mc->mc_pg[mc->mc_top]),
		(float)PAGEFILL(mc->mc_txn->mt_env, mc->mc_pg[mc->mc_top]) / 10));

	if (PAGEFILL(mc->mc_txn->mt_env, mc->mc_pg[mc->mc_top]) >= thresh &&
		NUMKEYS(mc->mc_pg[mc->mc_top]) >= minkeys) {
		DPRINTF(("no need to rebalance page %" Yu", above fill threshold",
		    dbg_pgno(mc->mc_pg[mc->mc_top])));
		return static_cast<int>(fds::Error::Success);
	}

	if (mc->mc_snum < 2) {
		FDS_page *const mp = mc->mc_pg[0];
		if (IS_SUBP(mp)) {
			DPUTS("Can't rebalance a subpage, ignoring");
			return static_cast<int>(fds::Error::Success);
		}
		if (NUMKEYS(mp) == 0) {
			DPUTS("tree is completely empty");
			mc->mc_db->md_root = P_INVALID;
			mc->mc_db->md_depth = 0;
			mc->mc_db->md_leaf_pages = 0;
			const int appendRc = midl_append(&mc->mc_txn->mt_free_pgs, mp->mp_pgno);
			if (appendRc)
				return appendRc;
			/* Adjust cursors pointing to mp */
			mc->mc_snum = 0;
			mc->mc_top = 0;
			mc->mc_flags &= ~CursorFlags::Initialized;
			{
				const fds::tid dbi = mc->mc_dbi;

				for (fds::internal::cursor *m2 = mc->mc_txn->mt_cursors[dbi]; m2; m2 = m2->mc_next) {
					fds::internal::cursor *m3 = nullptr;
					if (mc->mc_flags & CursorFlags::Sub)
						m3 = &m2->mc_xcursor->mx_cursor;
					else
						m3 = m2;
					if (!(m3->mc_flags & CursorFlags::Initialized) || (m3->mc_snum < mc->mc_snum))
						continue;
					if (m3->mc_pg[0] == mp) {
						m3->mc_snum = 0;
						m3->mc_top = 0;
						m3->mc_flags &= ~CursorFlags::Initialized;
					}
				}
			}
		} else if (IS_BRANCH(mp) && NUMKEYS(mp) == 1) {
			DPUTS("collapsing root page!");
			const int appendRc = midl_append(&mc->mc_txn->mt_free_pgs, mp->mp_pgno);
			if (appendRc)
				return appendRc;
			mc->mc_db->md_root = NODEPGNO(NODEPTR(mp, 0));
			const int getRc = page_get(mc, mc->mc_db->md_root, &mc->mc_pg[0], nullptr);
			if (getRc)
				return getRc;
			mc->mc_db->md_depth--;
			mc->mc_db->md_branch_pages--;
			mc->mc_ki[0] = mc->mc_ki[1];
			for (int i = 1; i < mc->mc_db->md_depth; i++) {
				mc->mc_pg[i] = mc->mc_pg[i+1];
				mc->mc_ki[i] = mc->mc_ki[i+1];
			}
			{
				/* Adjust other cursors pointing to mp */
				const fds::tid dbi = mc->mc_dbi;

				for (fds::internal::cursor *m2 = mc->mc_txn->mt_cursors[dbi]; m2; m2 = m2->mc_next) {
					fds::internal::cursor *m3 = nullptr;
					if (mc->mc_flags & CursorFlags::Sub)
						m3 = &m2->mc_xcursor->mx_cursor;
					else
						m3 = m2;
					if (m3 == mc) continue;
					if (!(m3->mc_flags & CursorFlags::Initialized))
						continue;
					if (m3->mc_pg[0] == mp) {
						for (int i = 0; i < mc->mc_db->md_depth; i++) {
							m3->mc_pg[i] = m3->mc_pg[i+1];
							m3->mc_ki[i] = m3->mc_ki[i+1];
						}
						m3->mc_snum--;
						m3->mc_top--;
					}
				}
			}
		} else
			DPUTS("root page doesn't need rebalancing");
		return static_cast<int>(fds::Error::Success);
	}

	/* The parent (branch page) must have at least 2 pointers,
	 * otherwise the tree is invalid.
	 */
	const unsigned int ptop = mc->mc_top - 1;
	fds_cassert(mc, NUMKEYS(mc->mc_pg[ptop]) > 1);

	/* Leaf page fill factor is below the threshold.
	 * Try to move keys from left or right neighbor, or
	 * merge with a neighbor page.
	 */

	/* Find neighbors.
	 */
	cursor_copy(mc, &mn);
	mn.mc_xcursor = nullptr;

	indx_t oldki = mc->mc_ki[mc->mc_top];
	int fromleft = 0;
	int rc = static_cast<int>(fds::Error::Success);
	if (mc->mc_ki[ptop] == 0) {
		/* We're the leftmost leaf in our parent.
		 */
		DPUTS("reading right neighbor");
		mn.mc_ki[ptop]++;
		FDS_node *const node = NODEPTR(mc->mc_pg[ptop], mn.mc_ki[ptop]);
		rc = page_get(mc, NODEPGNO(node), &mn.mc_pg[mn.mc_top], nullptr);
		if (rc)
			return rc;
		mn.mc_ki[mn.mc_top] = 0;
		mc->mc_ki[mc->mc_top] = NUMKEYS(mc->mc_pg[mc->mc_top]);
		fromleft = 0;
	} else {
		/* There is at least one neighbor to the left.
		 */
		DPUTS("reading left neighbor");
		mn.mc_ki[ptop]--;
		FDS_node *const node = NODEPTR(mc->mc_pg[ptop], mn.mc_ki[ptop]);
		rc = page_get(mc, NODEPGNO(node), &mn.mc_pg[mn.mc_top], nullptr);
		if (rc)
			return rc;
		mn.mc_ki[mn.mc_top] = NUMKEYS(mn.mc_pg[mn.mc_top]) - 1;
		mc->mc_ki[mc->mc_top] = 0;
		fromleft = 1;
	}

	DPRINTF(("found neighbor page %" Yu" (%u keys, %.1f%% full)",
	    mn.mc_pg[mn.mc_top]->mp_pgno, NUMKEYS(mn.mc_pg[mn.mc_top]),
		(float)PAGEFILL(mc->mc_txn->mt_env, mn.mc_pg[mn.mc_top]) / 10));

	/* If the neighbor page is above threshold and has enough keys,
	 * move one key from it. Otherwise we should try to merge them.
	 * (A branch page must never have less than 2 keys.)
	 */
	if (PAGEFILL(mc->mc_txn->mt_env, mn.mc_pg[mn.mc_top]) >= thresh && NUMKEYS(mn.mc_pg[mn.mc_top]) > minkeys) {
		rc = node_move(&mn, mc, fromleft);
		if (fromleft) {
			/* if we inserted on left, bump position up */
			oldki++;
		}
	} else {
		if (!fromleft) {
			rc = page_merge(&mn, mc);
		} else {
			oldki += NUMKEYS(mn.mc_pg[mn.mc_top]);
			mn.mc_ki[mn.mc_top] += mc->mc_ki[mn.mc_top] + 1;
			/* We want rebalance to find mn when doing fixups */
			WITH_CURSOR_TRACKING(mn,
				rc = page_merge(mc, &mn));
			cursor_copy(&mn, mc);
		}
		mc->mc_flags &= ~CursorFlags::Eof;
	}
	mc->mc_ki[mc->mc_top] = oldki;
	return rc;
}

/*============================================================================
 * B-tree Page Split
 *============================================================================*/

// Purpose: Split a full page and insert a new node, creating right sibling page
// Public: Updates cursor to new location after split; sets TxnFlags::Error on failure
// Internal: Root split creates new parent and increases depth; split point optimized for sequential inserts
int
page_split(fds::internal::cursor *mc, fds::val *newkey, fds::val *newdata, pgno_t newpgno,
	unsigned int nflags)
{
	fds::internal::db *const env = mc->mc_txn->mt_env;
	DKBUF;

	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	const indx_t newindx = mc->mc_ki[mc->mc_top];
	int nkeys = NUMKEYS(mp);

	DPRINTF(("-----> splitting %s page %" Yu" and adding [%s] at index %i/%i",
	    IS_LEAF(mp) ? "leaf" : "branch", mp->mp_pgno,
	    DKEY(newkey), mc->mc_ki[mc->mc_top], nkeys));

	/* Create a right sibling. */
	FDS_page *rp = nullptr;
	int rc = page_new(mc, mp->mp_flags, 1, &rp);
	if (rc)
		return rc;
	rp->mp_pad = mp->mp_pad;
	DPRINTF(("new right sibling: page %" Yu, rp->mp_pgno));

	/* Guard for copy page cleanup - will be set later if copy is allocated */
	FDS_page *copy = nullptr;
	auto copy_guard = make_scope_exit([&]{
		if (copy)
			page_free(env, copy);
	});

	/* Usually when splitting the root page, the cursor
	 * height is 1. But when called from update_key,
	 * the cursor height may be greater because it walks
	 * up the stack while finding the branch slot to update.
	 */
	int new_root = 0;
	int ptop = 0;
	if (mc->mc_top < 1) {
		FDS_page *pp = nullptr;
		rc = page_new(mc, to_uint16(PageFlags::Branch), 1, &pp);
		if (rc) {
			mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
			return rc;
		}
		/* shift current top to make room for new parent */
		for (int i = mc->mc_snum; i > 0; i--) {
			mc->mc_pg[i] = mc->mc_pg[i-1];
			mc->mc_ki[i] = mc->mc_ki[i-1];
		}
		mc->mc_pg[0] = pp;
		mc->mc_ki[0] = 0;
		mc->mc_db->md_root = pp->mp_pgno;
		DPRINTF(("root split! new root = %" Yu, pp->mp_pgno));
		new_root = mc->mc_db->md_depth++;

		/* Add left (implicit) pointer. */
		rc = node_add(mc, 0, nullptr, nullptr, mp->mp_pgno, 0);
		if (rc != static_cast<int>(fds::Error::Success)) {
			/* undo the pre-push */
			mc->mc_pg[0] = mc->mc_pg[1];
			mc->mc_ki[0] = mc->mc_ki[1];
			mc->mc_db->md_root = mp->mp_pgno;
			mc->mc_db->md_depth--;
			mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
			return rc;
		}
		mc->mc_snum++;
		mc->mc_top++;
		ptop = 0;
	} else {
		ptop = mc->mc_top - 1;
		DPRINTF(("parent branch page is %" Yu, mc->mc_pg[ptop]->mp_pgno));
	}

	fds::internal::cursor mn;
	cursor_copy(mc, &mn);
	mn.mc_xcursor = nullptr;
	mn.mc_pg[mn.mc_top] = rp;
	mn.mc_ki[ptop] = mc->mc_ki[ptop] + 1;

	fds::val sepkey;
	fds::val rkey;
	fds::val xdata;
	fds::val *rdata = &xdata;
	int split_indx = 0;
	int did_split = 0;

	if (nflags & static_cast<unsigned>(fds::WriteFlags::Append)) {
		mn.mc_ki[mn.mc_top] = 0;
		sepkey = *newkey;
		split_indx = newindx;
		nkeys = 0;
	} else {

		split_indx = (nkeys + 1) / 2;

		if (IS_LEAF2(rp)) {
			const unsigned int ksize = mc->mc_db->md_pad;
			const int x = mc->mc_ki[mc->mc_top] - split_indx;
			char *const split = LEAF2KEY(mp, split_indx, ksize);
			const unsigned int rsize = (nkeys - split_indx) * ksize;
			const unsigned int lsize = (nkeys - split_indx) * sizeof(indx_t);
			/* Move half of the keys to the right sibling */
			mp->mp_lower -= lsize;
			rp->mp_lower += lsize;
			mp->mp_upper += rsize - lsize;
			rp->mp_upper -= rsize - lsize;
			sepkey.mv_size = ksize;
			if (newindx == split_indx) {
				sepkey.mv_data = newkey->mv_data;
			} else {
				sepkey.mv_data = split;
			}
			if (x < 0) {
				char *const ins = LEAF2KEY(mp, mc->mc_ki[mc->mc_top], ksize);
				memcpy(rp->mp_ptrs, split, rsize);
				sepkey.mv_data = rp->mp_ptrs;
				memmove(ins + ksize, ins, (split_indx - mc->mc_ki[mc->mc_top]) * ksize);
				memcpy(ins, newkey->mv_data, ksize);
				mp->mp_lower += sizeof(indx_t);
				mp->mp_upper -= (indx_t)(ksize - sizeof(indx_t));
			} else {
				if (x)
					memcpy(rp->mp_ptrs, split, x * ksize);
				char *const ins = LEAF2KEY(rp, x, ksize);
				memcpy(ins, newkey->mv_data, ksize);
				memcpy(ins + ksize, split + x * ksize, rsize - x * ksize);
				rp->mp_lower += sizeof(indx_t);
				rp->mp_upper -= (indx_t)(ksize - sizeof(indx_t));
				mc->mc_ki[mc->mc_top] = x;
			}
		} else {
			/* Maximum free space in an empty page */
			const int pmax = static_cast<int>(env->me_psize - PAGEHDRSZ);
			/* Threshold number of keys considered "small" */
			const int keythresh = static_cast<int>(env->me_psize >> 7);

			int nsize = 0;
			if (IS_LEAF(mp))
				nsize = (int)leaf_size(env, newkey, newdata);
			else
				nsize = (int)branch_size(env, newkey);
			nsize = EVEN(nsize);

			/* grab a page to hold a temporary copy */
			copy = page_malloc(mc->mc_txn, 1);
			if (copy == nullptr) {
				mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
				return ENOMEM;
			}
			copy->mp_pgno  = mp->mp_pgno;
			copy->mp_flags = mp->mp_flags;
			copy->mp_lower = (PAGEHDRSZ-PAGEBASE);
			copy->mp_upper = env->me_psize - PAGEBASE;

			/* prepare to insert */
			for (int i = 0, j = 0; i < nkeys; i++) {
				if (i == newindx) {
					copy->mp_ptrs[j++] = 0;
				}
				copy->mp_ptrs[j++] = mp->mp_ptrs[i];
			}

			/* When items are relatively large the split point needs
			 * to be checked, because being off-by-one will make the
			 * difference between success or failure in node_add.
			 *
			 * It's also relevant if a page happens to be laid out
			 * such that one half of its nodes are all "small" and
			 * the other half of its nodes are "large." If the new
			 * item is also "large" and falls on the half with
			 * "large" nodes, it also may not fit.
			 *
			 * As a final tweak, if the new item goes on the last
			 * spot on the page (and thus, onto the new page), bias
			 * the split so the new page is emptier than the old page.
			 * This yields better packing during sequential inserts.
			 */
			if (nkeys < keythresh || nsize > pmax/16 || newindx >= nkeys) {
				/* Find split point */
				int psize = 0;
				int i = 0, j = 0, k = 0;
				if (newindx <= split_indx || newindx >= nkeys) {
					i = 0; j = 1;
					k = newindx >= nkeys ? nkeys : split_indx + 1 + IS_LEAF(mp);
				} else {
					i = nkeys; j = -1;
					k = split_indx - 1;
				}
				for (; i != k; i += j) {
					if (i == newindx) {
						psize += nsize;
					} else {
						FDS_node *const node = (FDS_node *)((char *)mp + copy->mp_ptrs[i] + PAGEBASE);
						psize += NODESIZE + NODEKSZ(node) + sizeof(indx_t);
						if (IS_LEAF(mp)) {
							if (nodeIsBigData(node))
								psize += sizeof(pgno_t);
							else
								psize += static_cast<int>(NODEDSZ(node));
						}
						psize = EVEN(psize);
					}
					if (psize > pmax || i == k - j) {
						split_indx = i + (j < 0);
						break;
					}
				}
			}
			if (split_indx == newindx) {
				sepkey.mv_size = newkey->mv_size;
				sepkey.mv_data = newkey->mv_data;
			} else {
				FDS_node *const node = (FDS_node *)((char *)mp + copy->mp_ptrs[split_indx] + PAGEBASE);
				sepkey.mv_size = node->mn_ksize;
				sepkey.mv_data = NODEKEY(node);
			}
		}
	}

	DPRINTF(("separator is %d [%s]", split_indx, DKEY(&sepkey)));

	/* Copy separator key to the parent.
	 */
	if (SIZELEFT(mn.mc_pg[ptop]) < branch_size(env, &sepkey)) {
		const int snum = mc->mc_snum;
		mn.mc_snum--;
		mn.mc_top--;
		did_split = 1;
		/* We want other splits to find mn when doing fixups */
		WITH_CURSOR_TRACKING(mn,
			rc = page_split(&mn, &sepkey, nullptr, rp->mp_pgno, 0));
		if (rc) {
			mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
			return rc;
		}

		/* root split? */
		if (mc->mc_snum > snum) {
			ptop++;
		}
		/* Right page might now have changed parent.
		 * Check if left page also changed parent.
		 */
		if (mn.mc_pg[ptop] != mc->mc_pg[ptop] &&
		    mc->mc_ki[ptop] >= NUMKEYS(mc->mc_pg[ptop])) {
			for (int i = 0; i < ptop; i++) {
				mc->mc_pg[i] = mn.mc_pg[i];
				mc->mc_ki[i] = mn.mc_ki[i];
			}
			mc->mc_pg[ptop] = mn.mc_pg[ptop];
			if (mn.mc_ki[ptop]) {
				mc->mc_ki[ptop] = mn.mc_ki[ptop] - 1;
			} else {
				/* find right page's left sibling */
				mc->mc_ki[ptop] = mn.mc_ki[ptop];
				rc = mc->sibling(0);
			}
		}
	} else {
		mn.mc_top--;
		rc = node_add(&mn, mn.mc_ki[ptop], &sepkey, nullptr, rp->mp_pgno, 0);
		mn.mc_top++;
	}
	if (rc != static_cast<int>(fds::Error::Success)) {
		if (rc == static_cast<int>(fds::Error::NotFound)) /* improper cursor_sibling() result */
			rc = static_cast<int>(fds::Error::Problem);
		mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
		return rc;
	}
	if (nflags & static_cast<unsigned>(fds::WriteFlags::Append)) {
		mc->mc_pg[mc->mc_top] = rp;
		mc->mc_ki[mc->mc_top] = 0;
		rc = node_add(mc, 0, newkey, newdata, newpgno, nflags);
		if (rc) {
			mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
			return rc;
		}
		for (int i = 0; i < mc->mc_top; i++)
			mc->mc_ki[i] = mn.mc_ki[i];
	} else if (!IS_LEAF2(mp)) {
		/* Move nodes */
		mc->mc_pg[mc->mc_top] = rp;
		int i = split_indx;
		int j = 0;
		pgno_t pgno = 0;
		unsigned int flags = 0;
		do {
			if (i == newindx) {
				rkey.mv_data = newkey->mv_data;
				rkey.mv_size = newkey->mv_size;
				if (IS_LEAF(mp)) {
					rdata = newdata;
				} else
					pgno = newpgno;
				flags = nflags;
				/* Update index for the new key. */
				mc->mc_ki[mc->mc_top] = j;
			} else {
				FDS_node *const node = (FDS_node *)((char *)mp + copy->mp_ptrs[i] + PAGEBASE);
				rkey.mv_data = NODEKEY(node);
				rkey.mv_size = node->mn_ksize;
				if (IS_LEAF(mp)) {
					xdata.mv_data = NODEDATA(node);
					xdata.mv_size = NODEDSZ(node);
					rdata = &xdata;
				} else
					pgno = NODEPGNO(node);
				flags = node->mn_flags;
			}

			if (!IS_LEAF(mp) && j == 0) {
				/* First branch index doesn't need key data. */
				rkey.mv_size = 0;
			}

			rc = node_add(mc, j, &rkey, rdata, pgno, flags);
			if (rc) {
				mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
				return rc;
			}
			if (i == nkeys) {
				i = 0;
				j = 0;
				mc->mc_pg[mc->mc_top] = copy;
			} else {
				i++;
				j++;
			}
		} while (i != split_indx);

		nkeys = NUMKEYS(copy);
		for (int idx = 0; idx < nkeys; idx++)
			mp->mp_ptrs[idx] = copy->mp_ptrs[idx];
		mp->mp_lower = copy->mp_lower;
		mp->mp_upper = copy->mp_upper;
		memcpy(NODEPTR(mp, nkeys-1), NODEPTR(copy, nkeys-1),
			env->me_psize - copy->mp_upper - PAGEBASE);

		/* reset back to original page */
		if (newindx < split_indx) {
			mc->mc_pg[mc->mc_top] = mp;
		} else {
			mc->mc_pg[mc->mc_top] = rp;
			mc->mc_ki[ptop]++;
			/* Make sure mc_ki is still valid.
			 */
			if (mn.mc_pg[ptop] != mc->mc_pg[ptop] &&
				mc->mc_ki[ptop] >= NUMKEYS(mc->mc_pg[ptop])) {
				for (int idx = 0; idx <= ptop; idx++) {
					mc->mc_pg[idx] = mn.mc_pg[idx];
					mc->mc_ki[idx] = mn.mc_ki[idx];
				}
			}
		}
		if (nflags & static_cast<unsigned>(fds::WriteFlags::Reserve)) {
			FDS_node *const node = NODEPTR(mc->mc_pg[mc->mc_top], mc->mc_ki[mc->mc_top]);
			if (!nodeIsBigData(node))
				newdata->mv_data = NODEDATA(node);
		}
	} else {
		if (newindx >= split_indx) {
			mc->mc_pg[mc->mc_top] = rp;
			mc->mc_ki[ptop]++;
			/* Make sure mc_ki is still valid.
			 */
			if (mn.mc_pg[ptop] != mc->mc_pg[ptop] &&
				mc->mc_ki[ptop] >= NUMKEYS(mc->mc_pg[ptop])) {
				for (int i = 0; i <= ptop; i++) {
					mc->mc_pg[i] = mn.mc_pg[i];
					mc->mc_ki[i] = mn.mc_ki[i];
				}
			}
		}
	}

	{
		/* Adjust other cursors pointing to mp */
		const fds::tid dbi = mc->mc_dbi;
		nkeys = NUMKEYS(mp);

		for (fds::internal::cursor *m2 = mc->mc_txn->mt_cursors[dbi]; m2; m2 = m2->mc_next) {
			fds::internal::cursor *m3 = nullptr;
			if (mc->mc_flags & CursorFlags::Sub)
				m3 = &m2->mc_xcursor->mx_cursor;
			else
				m3 = m2;
			if (m3 == mc)
				continue;
			if (!(m2->mc_flags & m3->mc_flags & CursorFlags::Initialized))
				continue;
			if (new_root) {
				/* sub cursors may be on different DB */
				if (m3->mc_pg[0] != mp)
					continue;
				/* root split */
				for (int k = new_root; k >= 0; k--) {
					m3->mc_ki[k+1] = m3->mc_ki[k];
					m3->mc_pg[k+1] = m3->mc_pg[k];
				}
				if (m3->mc_ki[0] >= nkeys) {
					m3->mc_ki[0] = 1;
				} else {
					m3->mc_ki[0] = 0;
				}
				m3->mc_pg[0] = mc->mc_pg[0];
				m3->mc_snum++;
				m3->mc_top++;
			}
			if (m3->mc_top >= mc->mc_top && m3->mc_pg[mc->mc_top] == mp) {
				if (m3->mc_ki[mc->mc_top] >= newindx && !(nflags & FDS_SPLIT_REPLACE))
					m3->mc_ki[mc->mc_top]++;
				if (m3->mc_ki[mc->mc_top] >= nkeys) {
					m3->mc_pg[mc->mc_top] = rp;
					m3->mc_ki[mc->mc_top] -= nkeys;
					for (int idx = 0; idx < mc->mc_top; idx++) {
						m3->mc_ki[idx] = mn.mc_ki[idx];
						m3->mc_pg[idx] = mn.mc_pg[idx];
					}
				}
			} else if (!did_split && m3->mc_top >= ptop && m3->mc_pg[ptop] == mc->mc_pg[ptop] &&
				m3->mc_ki[ptop] >= mc->mc_ki[ptop]) {
				m3->mc_ki[ptop]++;
			}
			if (IS_LEAF(mp))
				XCURSOR_REFRESH(m3, mc->mc_top, m3->mc_pg[mc->mc_top]);
		}
	}
	DPRINTF(("mp left: %d, rp left: %d", SIZELEFT(mp), SIZELEFT(rp)));

	return rc;
}

} // namespace fds::internal
