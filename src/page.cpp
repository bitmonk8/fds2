/** @file mdb_page.cpp
 *	@brief LMDB Page Module - Page search implementations
 *
 *	This file contains page search implementations for LMDB:
 *	- fds_page_search_root() - B-tree traversal from root to leaf
 *	- fds_page_search_lowest() - Navigate to leftmost leaf
 *	- fds_page_search() - Main entry point for page search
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

#include "page.h"
#include "node.h"
#include "cursor.h"
#include "txn.h"
#include "env.h"
#include "meta.h"
#include "util.h"

namespace fds::internal {

// Purpose: Complete B-tree traversal from root to leaf page, building cursor stack.
// Public: Called by fds_page_search() after root is loaded. Cursor stack built on success.
// Internal: Binary searches each branch page, descends to child. Touches pages if FDS_PS_MODIFY.
//   FDS_PS_FIRST/LAST optimize for min/max key access. Returns FDS_CORRUPTED if leaf not found.
/** Finish #fds_page_search() / #fds_page_search_lowest().
 *	The cursor is at the root page, set up the rest of it.
 */
int
fds_page_search_root(FDS_cursor *mc, FDS_val *key, int flags)
{
	FDS_page	*mp = mc->mc_pg[mc->mc_top];
	DKBUF;

	while (IS_BRANCH(mp)) {
		FDS_node	*node = nullptr;
		indx_t		i = 0;

		DPRINTF(("branch page %" Yu" has %u keys", mp->mp_pgno, NUMKEYS(mp)));
		/* Don't assert on branch pages in the FreeDB. We can get here
		 * while in the process of rebalancing a FreeDB branch page; we must
		 * let that proceed. ITS#8336
		 */
		fds_cassert(mc, !mc->mc_dbi || NUMKEYS(mp) > 1);
		DPRINTF(("found index 0 to page %" Yu, NODEPGNO(NODEPTR(mp, 0))));

		if (flags & (FDS_PS_FIRST|FDS_PS_LAST)) {
			i = 0;
			if (flags & FDS_PS_LAST) {
				i = NUMKEYS(mp) - 1;
				/* if already init'd, see if we're already in right place */
				if (mc->mc_flags & C_INITIALIZED) {
					if (mc->mc_ki[mc->mc_top] == i) {
						mc->mc_top = mc->mc_snum++;
						mp = mc->mc_pg[mc->mc_top];
						goto ready;
					}
				}
			}
		} else {
			int exact = 0;
			node = fds_node_search(mc, key, &exact);
			if (node == nullptr)
				i = NUMKEYS(mp) - 1;
			else {
				i = mc->mc_ki[mc->mc_top];
				if (!exact) {
					fds_cassert(mc, i > 0);
					i--;
				}
			}
			DPRINTF(("following index %u for key [%s]", i, DKEY(key)));
		}

		fds_cassert(mc, i < NUMKEYS(mp));
		node = NODEPTR(mp, i);

		{
			const int rc = fds_page_get(mc, NODEPGNO(node), &mp, nullptr);
			if (rc != 0)
				return rc;
		}

		mc->mc_ki[mc->mc_top] = i;
		{
			const int rc = fds_cursor_push(mc, mp);
			if (rc)
				return rc;
		}

ready:
		if (flags & FDS_PS_MODIFY) {
			const int rc = fds_page_touch(mc);
			if (rc != 0)
				return rc;
			mp = mc->mc_pg[mc->mc_top];
		}
	}

	if (!IS_LEAF(mp)) {
		DPRINTF(("internal error, index points to a %02X page!?",
		    mp->mp_flags));
		mc->mc_txn->mt_flags |= FDS_TXN_ERROR;
		return FDS_CORRUPTED;
	}

	DPRINTF(("found leaf page %" Yu" for key [%s]", mp->mp_pgno,
	    key ? DKEY(key) : "null"));
	mc->mc_flags |= C_INITIALIZED;
	mc->mc_flags &= ~C_EOF;

	return FDS_SUCCESS;
}

// Purpose: Navigate to leftmost leaf under current branch page (for rebalancing operations).
// Public: Cursor must be on a branch page. Updates cursor to point to leftmost leaf.
// Internal: Bypasses NUMKEYS validation since callers know page is underfilled during rebalance.
/** Search for the lowest key under the current branch page.
 * This just bypasses a NUMKEYS check in the current page
 * before calling fds_page_search_root(), because the callers
 * are all in situations where the current page is known to
 * be underfilled.
 */
int
fds_page_search_lowest(FDS_cursor *mc)
{
	FDS_page	*mp = mc->mc_pg[mc->mc_top];
	FDS_node *const node = NODEPTR(mp, 0);

	{
		const int rc = fds_page_get(mc, NODEPGNO(node), &mp, nullptr);
		if (rc != 0)
			return rc;
	}

	mc->mc_ki[mc->mc_top] = 0;
	{
		const int rc = fds_cursor_push(mc, mp);
		if (rc)
			return rc;
	}
	return fds_page_search_root(mc, nullptr, FDS_PS_FIRST);
}

// Purpose: Main entry point for B-tree page search; initializes cursor and finds target leaf.
// Public: Call with cursor, key (or NULL for first/last), and FDS_PS_* flags. Builds cursor stack.
// Internal: Validates txn, refreshes stale DB root from MAIN_TID, loads root page, then calls
//   fds_page_search_root() for traversal. Returns FDS_NOTFOUND for empty tree, FDS_BAD_TXN if blocked.
/** Search for the page a given key should be in.
 * Push it and its parent pages on the cursor stack.
 * @param[in,out] mc the cursor for this operation.
 * @param[in] key the key to search for, or NULL for first/last page.
 * @param[in] flags If FDS_PS_MODIFY is set, visited pages in the DB
 *   are touched (updated with new page numbers).
 *   If FDS_PS_FIRST or FDS_PS_LAST is set, find first or last leaf.
 *   This is used by #fds_cursor_first() and #fds_cursor_last().
 *   If FDS_PS_ROOTONLY set, just fetch root node, no further lookups.
 * @return 0 on success, non-zero on failure.
 */
int
fds_page_search(FDS_cursor *mc, FDS_val *key, int flags)
{
	/* Make sure the txn is still viable, then find the root from
	 * the txn's db table and set it as the root of the cursor's stack.
	 */
	if (mc->mc_txn->mt_flags & FDS_TXN_BLOCKED) {
		DPUTS("transaction may not be used now");
		return FDS_BAD_TXN;
	} else {
		/* Make sure we're using an up-to-date root */
		if (*mc->mc_dbflag & DB_STALE) {
				FDS_cursor mc2;
				if (TXN_DBI_CHANGED(mc->mc_txn, mc->mc_dbi))
					return FDS_BAD_DBI;
				fds_cursor_init(&mc2, mc->mc_txn, MAIN_TID, nullptr);
				const int searchRc = fds_page_search(&mc2, &mc->mc_dbx->md_name, 0);
				if (searchRc)
					return searchRc;
				{
					FDS_val data;
					int exact = 0;
					FDS_node *const leaf = fds_node_search(&mc2,
						&mc->mc_dbx->md_name, &exact);
					if (!exact)
						return FDS_BAD_DBI;
					if ((leaf->mn_flags & (F_DUPDATA|F_SUBDATA)) != F_SUBDATA)
						return FDS_INCOMPATIBLE; /* not a named DB */
					const int readRc = fds_node_read(&mc2, leaf, &data);
					if (readRc)
						return readRc;
					uint16_t dbFlags = 0;
					memcpy(&dbFlags, ((char *) data.mv_data + offsetof(FDS_dbi, md_flags)),
						sizeof(uint16_t));
					/* The txn may not know this DBI, or another process may
					 * have dropped and recreated the DB with other flags.
					 */
					if ((mc->mc_db->md_flags & PERSISTENT_FLAGS) != dbFlags)
						return FDS_INCOMPATIBLE;
					memcpy(mc->mc_db, data.mv_data, sizeof(FDS_dbi));
				}
				*mc->mc_dbflag &= ~DB_STALE;
		}
		const pgno_t root = mc->mc_db->md_root;

		if (root == P_INVALID) {		/* Tree is empty. */
			DPUTS("tree is empty");
			return FDS_NOTFOUND;
		}

		fds_cassert(mc, root > 1);
		if (!mc->mc_pg[0] || mc->mc_pg[0]->mp_pgno != root) {
#ifdef FDS_VL32
			if (mc->mc_pg[0])
				FDS_PAGE_UNREF(mc->mc_txn, mc->mc_pg[0]);
#endif
			const int getRc = fds_page_get(mc, root, &mc->mc_pg[0], nullptr);
			if (getRc != 0)
				return getRc;
		}

#ifdef FDS_VL32
		{
			for (int i = 1; i < mc->mc_snum; i++)
				FDS_PAGE_UNREF(mc->mc_txn, mc->mc_pg[i]);
		}
#endif
		mc->mc_snum = 1;
		mc->mc_top = 0;

		DPRINTF(("db %d root page %" Yu" has flags 0x%X",
			DDBI(mc), root, mc->mc_pg[0]->mp_flags));

		if (flags & FDS_PS_MODIFY) {
			const int touchRc = fds_page_touch(mc);
			if (touchRc)
				return touchRc;
		}

		if (flags & FDS_PS_ROOTONLY)
			return FDS_SUCCESS;

		return fds_page_search_root(mc, key, flags);
	}
}

} // namespace fds::internal
