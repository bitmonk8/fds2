/** @file node.cpp
 *	@brief FDS Node Module - Node manipulation functions
 *
 *	This file contains node function implementations for B-tree node
 *	operations including search, read, add, delete, and movement.
 *
 *	Node functions provided (declared in node.h):
 *	- fds_node_search() - binary search for key in page
 *	- fds_node_read() - read data from node, handle overflow
 *	- fds_leaf_size() - calculate leaf node size
 *	- fds_branch_size() - calculate branch node size
 *	- fds_node_add() - add node to page
 *	- fds_node_del() - delete node from page
 *	- fds_node_shrink() - compact page after subpage deletion
 *	- fds_update_key() - replace branch node key
 *	- fds_node_move() - move node between pages
 *
 *	All functions are in namespace fds::internal with backward-compatible
 *	using declarations at global scope in node.h.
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

#include "node.h"
#include "platform.h"
#include "page.h"
#include "cursor.h"
#include "txn.h"
#include "env.h"
#include "btree.h"
#include "util.h"
#include "xcursor.h"

// Bring internal namespace types into scope for implementation.
using namespace fds::internal;

namespace fds::internal {

// ============================================================================
// Node Search and Read Functions
// ============================================================================

// Purpose: Binary search for a key within a B-tree page, returning the matching or next-larger node.
// Public: Updates mc->mc_ki with found index. Returns node pointer, or NULL if key > all entries.
//   If exactp non-null, *exactp indicates exact match (1) or not (0).
// Internal: Optimizes for integer keys on branch pages using fds_cmp_int/long. LEAF2 pages use
//   fixed-size key layout. Updates cursor key index regardless of match result.
/** Search for key within a page, using binary search.
 * Returns the smallest entry larger or equal to the key.
 * If exactp is non-null, stores whether the found entry was an exact match
 * in *exactp (1 or 0).
 * Updates the cursor index with the index of the found entry.
 * If no entry larger or equal to the key is found, returns NULL.
 */
FDS_node *
fds_node_search(FDS_cursor *mc, FDS_val *key, int *exactp)
{
	unsigned int i = 0;
	int rc = 0;
	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	FDS_node *node = nullptr;
	FDS_val nodekey;
	DKBUF;

	const unsigned int nkeys = NUMKEYS(mp);

	DPRINTF(("searching %u keys in %s %spage %" Yu,
	    nkeys, IS_LEAF(mp) ? "leaf" : "branch", IS_SUBP(mp) ? "sub-" : "",
	    fds_dbg_pgno(mp)));

	int low = IS_LEAF(mp) ? 0 : 1;
	int high = static_cast<int>(nkeys) - 1;
	FDS_cmp_func *cmp = mc->mc_dbx->md_cmp;

	/* Branch pages have no data, so if using integer keys,
	 * alignment is guaranteed. Use faster fds_cmp_int.
	 */
	if (cmp == fds_cmp_cint && IS_BRANCH(mp)) {
		if (NODEPTR(mp, 1)->mn_ksize == sizeof(fds::size_t))
			cmp = fds_cmp_long;
		else
			cmp = fds_cmp_int;
	}

	if (IS_LEAF2(mp)) {
		nodekey.mv_size = mc->mc_db->md_pad;
		node = NODEPTR(mp, 0);	/* fake */
		while (low <= high) {
			i = (low + high) >> 1;
			nodekey.mv_data = LEAF2KEY(mp, i, nodekey.mv_size);
			rc = cmp(key, &nodekey);
			DPRINTF(("found leaf index %u [%s], rc = %i",
			    i, DKEY(&nodekey), rc));
			if (rc == 0)
				break;
			if (rc > 0)
				low = static_cast<int>(i) + 1;
			else
				high = static_cast<int>(i) - 1;
		}
	} else {
		while (low <= high) {
			i = (low + high) >> 1;

			node = NODEPTR(mp, i);
			nodekey.mv_size = NODEKSZ(node);
			nodekey.mv_data = NODEKEY(node);

			rc = cmp(key, &nodekey);
#if FDS_DEBUG
			if (IS_LEAF(mp))
				DPRINTF(("found leaf index %u [%s], rc = %i",
				    i, DKEY(&nodekey), rc));
			else
				DPRINTF(("found branch index %u [%s -> %" Yu"], rc = %i",
				    i, DKEY(&nodekey), NODEPGNO(node), rc));
#endif
			if (rc == 0)
				break;
			if (rc > 0)
				low = static_cast<int>(i) + 1;
			else
				high = static_cast<int>(i) - 1;
		}
	}

	if (rc > 0) {	/* Found entry is less than the key. */
		i++;	/* Skip to get the smallest entry larger than key. */
		if (!IS_LEAF2(mp))
			node = NODEPTR(mp, i);
	}
	if (exactp)
		*exactp = (rc == 0 && nkeys > 0);
	/* store the key index */
	mc->mc_ki[mc->mc_top] = i;
	if (i >= nkeys)
		/* There is no entry larger or equal to the key. */
		return nullptr;

	/* nodeptr is fake for LEAF2 */
	return node;
}

// Purpose: Extract the data value from a leaf node, handling both inline and overflow data.
// Public: data->mv_data points to the value; data->mv_size is set. Returns 0 on success.
// Internal: For F_BIGDATA nodes, reads overflow page chain via fds_page_get. Caches overflow
//   page in MC_OVPG to avoid repeated lookups. Caller must not modify returned data directly.
/** Return the data associated with a given node.
 * @param[in] mc The cursor for this operation.
 * @param[in] leaf The node being read.
 * @param[out] data Updated to point to the node's data.
 * @return 0 on success, non-zero on failure.
 */
int
fds_node_read(FDS_cursor *mc, FDS_node *leaf, FDS_val *data)
{
	if (MC_OVPG(mc)) {
		FDS_PAGE_UNREF(mc->mc_txn, MC_OVPG(mc));
		MC_SET_OVPG(mc, NULL);
	}
	if (!F_ISSET(leaf->mn_flags, F_BIGDATA)) {
		data->mv_size = NODEDSZ(leaf);
		data->mv_data = NODEDATA(leaf);
		return FDS_SUCCESS;
	}

	/* Read overflow data.
	 */
	data->mv_size = NODEDSZ(leaf);
	pgno_t pgno;
	memcpy(&pgno, NODEDATA(leaf), sizeof(pgno));
	FDS_page *omp = nullptr;
	const int rc = fds_page_get(mc, pgno, &omp, nullptr);
	if (rc != 0) {
		DPRINTF(("read overflow page %" Yu" failed", pgno));
		return rc;
	}
	data->mv_data = METADATA(omp);
	MC_SET_OVPG(mc, omp);

	return FDS_SUCCESS;
}

// ============================================================================
// Node Size Calculation Functions
// ============================================================================

// Purpose: Calculate the space needed to store a key-value pair as a leaf node.
// Public: Returns byte count including indx_t slot. Used to check if data fits on page.
// Internal: If data exceeds me_nodemax, only sizeof(pgno_t) is added (overflow page reference).
//   Result is EVEN-aligned for 2-byte FDS_node header alignment.
/** Calculate the size of a leaf node.
 * The size depends on the environment's page size; if a data item
 * is too large it will be put onto an overflow page and the node
 * size will only include the key and not the data. Sizes are always
 * rounded up to an even number of bytes, to guarantee 2-byte alignment
 * of the #FDS_node headers.
 * @param[in] env The environment handle.
 * @param[in] key The key for the node.
 * @param[in] data The data for the node.
 * @return The number of bytes needed to store the node.
 */
size_t
fds_leaf_size(FDS_db *env, FDS_val *key, FDS_val *data)
{
	size_t sz = LEAFSIZE(key, data);
	if (sz > env->me_nodemax) {
		/* put on overflow page */
		sz -= data->mv_size - sizeof(pgno_t);
	}

	return EVEN(sz + sizeof(indx_t));
}

// Purpose: Calculate the space needed to store a key as a branch node (no data, just key + child pgno).
// Public: Returns byte count including indx_t slot. Branch nodes never store data values.
// Internal: Large key overflow not implemented - sz > me_nodemax case is commented out.
//   Result includes sizeof(indx_t) for the page index slot.
/** Calculate the size of a branch node.
 * The size should depend on the environment's page size but since
 * we currently don't support spilling large keys onto overflow
 * pages, it's simply the size of the #FDS_node header plus the
 * size of the key. Sizes are always rounded up to an even number
 * of bytes, to guarantee 2-byte alignment of the #FDS_node headers.
 * @param[in] env The environment handle.
 * @param[in] key The key for the node.
 * @return The number of bytes needed to store the node.
 */
size_t
fds_branch_size(FDS_db *env, FDS_val *key)
{
	const size_t sz = INDXSIZE(key);
	if (sz > env->me_nodemax) {
		/* put on overflow page */
		/* not implemented */
		/* sz -= key->size - sizeof(pgno_t); */
	}

	return sz + sizeof(indx_t);
}

// ============================================================================
// Node Manipulation Functions
// ============================================================================

// Purpose: Insert a new node (key + data or key + child pgno) at a specified index on a page.
// Public: mc points to target page; indx is insertion position. Returns 0 on success,
//   FDS_PAGE_FULL (should not happen as callers pre-check), ENOMEM for overflow allocation failure.
// Internal: Shifts existing node pointers up, writes node header + key + data at mp_upper.
//   For large data (> me_nodemax), allocates overflow pages and sets F_BIGDATA flag.
//   LEAF2 pages use fixed-size key-only layout with no node headers.
/** Add a node to the page pointed to by the cursor.
 * Set #FDS_TXN_ERROR on failure.
 * @param[in] mc The cursor for this operation.
 * @param[in] indx The index on the page where the new node should be added.
 * @param[in] key The key for the new node.
 * @param[in] data The data for the new node, if any.
 * @param[in] pgno The page number, if adding a branch node.
 * @param[in] flags Flags for the node.
 * @return 0 on success, non-zero on failure. Possible errors are:
 * <ul>
 *	<li>ENOMEM - failed to allocate overflow pages for the node.
 *	<li>FDS_PAGE_FULL - there is insufficient room in the page. This error
 *	should never happen since all callers already calculate the
 *	page's free space before calling this function.
 * </ul>
 */
int
fds_node_add(FDS_cursor *mc, indx_t indx,
    FDS_val *key, FDS_val *data, pgno_t pgno, unsigned int flags)
{
	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	DKBUF;

	fds_cassert(mc, MP_UPPER(mp) >= MP_LOWER(mp));

	DPRINTF(("add to %s %spage %" Yu" index %i, data size %" Z "u key size %" Z "u [%s]",
	    IS_LEAF(mp) ? "leaf" : "branch",
		IS_SUBP(mp) ? "sub-" : "",
		fds_dbg_pgno(mp), indx, data ? data->mv_size : 0,
		key ? key->mv_size : 0, key ? DKEY(key) : "null"));

	if (IS_LEAF2(mp)) {
		/* Move higher keys up one slot. */
		const int ksize = static_cast<int>(mc->mc_db->md_pad);
		char* ptr = LEAF2KEY(mp, indx, ksize);
		const int dif = NUMKEYS(mp) - indx;
		if (dif > 0)
			memmove(ptr+ksize, ptr, dif*ksize);
		/* insert new key */
		memcpy(ptr, key->mv_data, ksize);

		/* Just using these for counting */
		MP_LOWER(mp) += sizeof(indx_t);
		MP_UPPER(mp) -= (indx_t)(ksize - sizeof(indx_t));
		return FDS_SUCCESS;
	}

	const ssize_t room = (ssize_t)SIZELEFT(mp) - (ssize_t)sizeof(indx_t);
	size_t node_size = NODESIZE;
	if (key != nullptr)
		node_size += key->mv_size;

	/* Helper lambda for page full error - avoids code duplication */
	auto report_page_full = [&]() -> int {
		DPRINTF(("not enough room in page %" Yu", got %u ptrs",
			fds_dbg_pgno(mp), NUMKEYS(mp)));
		DPRINTF(("upper-lower = %u - %u = %" Z "d", MP_UPPER(mp), MP_LOWER(mp), room));
		DPRINTF(("node size = %" Z "u", node_size));
		mc->mc_txn->mt_flags |= FDS_TXN_ERROR;
		return FDS_PAGE_FULL;
	};

	FDS_page* ofp = nullptr;  /* overflow page */

	if (IS_LEAF(mp)) {
		fds_cassert(mc, key && data);
		if (F_ISSET(flags, F_BIGDATA)) {
			/* Data already on overflow page. */
			node_size += sizeof(pgno_t);
			node_size = EVEN(node_size);
			if ((ssize_t)node_size > room)
				return report_page_full();
		} else if (node_size + data->mv_size > mc->mc_txn->mt_env->me_nodemax) {
			const int ovpages = (int)OVPAGES(data->mv_size, mc->mc_txn->mt_env->me_psize);
			/* Put data on overflow page. */
			DPRINTF(("data size is %" Z "u, node would be %" Z "u, put data on overflow page",
			    data->mv_size, node_size+data->mv_size));
			node_size = EVEN(node_size + sizeof(pgno_t));
			if ((ssize_t)node_size > room)
				return report_page_full();
			const int rc = fds_page_new(mc, P_OVERFLOW, ovpages, &ofp);
			if (rc)
				return rc;
			DPRINTF(("allocated overflow page %" Yu, ofp->mp_pgno));
			flags |= F_BIGDATA;
			/* node_size already finalized, fall through to update block */
		} else {
			node_size += data->mv_size;
			node_size = EVEN(node_size);
			if ((ssize_t)node_size > room)
				return report_page_full();
		}
	} else {
		/* Branch node case */
		node_size = EVEN(node_size);
		if ((ssize_t)node_size > room)
			return report_page_full();
	}

	/* Update block - insert the node */
	{
		/* Move higher pointers up one slot. */
		for (unsigned int i = NUMKEYS(mp); i > indx; i--)
			MP_PTRS(mp)[i] = MP_PTRS(mp)[i - 1];

		/* Adjust free space offsets. */
		const indx_t ofs = (indx_t)(MP_UPPER(mp) - node_size);
		fds_cassert(mc, ofs >= MP_LOWER(mp) + sizeof(indx_t));
		MP_PTRS(mp)[indx] = ofs;
		MP_UPPER(mp) = ofs;
		MP_LOWER(mp) += sizeof(indx_t);

		/* Write the node data. */
		FDS_node *const node = NODEPTR(mp, indx);
		node->mn_ksize = (key == nullptr) ? 0 : (unsigned short)key->mv_size;
		node->mn_flags = flags;
		if (IS_LEAF(mp))
			SETDSZ(node,data->mv_size);
		else
			SETPGNO(node,pgno);

		if (key)
			memcpy(NODEKEY(node), key->mv_data, key->mv_size);

		if (IS_LEAF(mp)) {
			void* ndata = NODEDATA(node);
			if (ofp == nullptr) {
				if (F_ISSET(flags, F_BIGDATA))
					memcpy(ndata, data->mv_data, sizeof(pgno_t));
				else if (F_ISSET(flags, FDS_RESERVE))
					data->mv_data = ndata;
				else
					memcpy(ndata, data->mv_data, data->mv_size);
			} else {
				memcpy(ndata, &ofp->mp_pgno, sizeof(pgno_t));
				ndata = METADATA(ofp);
				if (F_ISSET(flags, FDS_RESERVE))
					data->mv_data = ndata;
				else
					memcpy(ndata, data->mv_data, data->mv_size);
			}
		}

		return FDS_SUCCESS;
	}
}

// Purpose: Remove a node at the cursor's current position from its page, compacting remaining nodes.
// Public: mc->mc_ki[mc_top] specifies node to delete; ksize used only for DUPFIXED databases.
// Internal: Calculates node size (EVEN-aligned), shifts node data down to fill gap, adjusts
//   all mp_ptrs that pointed below the deleted node. Updates mp_lower/mp_upper bounds.
/** Delete the specified node from a page.
 * @param[in] mc Cursor pointing to the node to delete.
 * @param[in] ksize The size of a node. Only used if the page is
 * part of a #FDS_DUPFIXED database.
 */
void
fds_node_del(FDS_cursor *mc, int ksize)
{
	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	const indx_t indx = mc->mc_ki[mc->mc_top];

	DPRINTF(("delete node %u on %s page %" Yu, indx,
	    IS_LEAF(mp) ? "leaf" : "branch", fds_dbg_pgno(mp)));
	const indx_t numkeys = NUMKEYS(mp);
	fds_cassert(mc, indx < numkeys);

	if (IS_LEAF2(mp)) {
		const int x = numkeys - 1 - indx;
		char *const base = LEAF2KEY(mp, indx, ksize);
		if (x)
			memmove(base, base + ksize, x * ksize);
		MP_LOWER(mp) -= sizeof(indx_t);
		MP_UPPER(mp) += (indx_t)(ksize - sizeof(indx_t));
		return;
	}

	FDS_node *const node = NODEPTR(mp, indx);
	unsigned int sz = NODESIZE + node->mn_ksize;
	if (IS_LEAF(mp)) {
		if (F_ISSET(node->mn_flags, F_BIGDATA))
			sz += sizeof(pgno_t);
		else
			sz += NODEDSZ(node);
	}
	sz = EVEN(sz);

	const indx_t ptr = MP_PTRS(mp)[indx];
	for (indx_t i = 0, j = 0; i < numkeys; i++) {
		if (i != indx) {
			MP_PTRS(mp)[j] = MP_PTRS(mp)[i];
			if (MP_PTRS(mp)[i] < ptr)
				MP_PTRS(mp)[j] += sz;
			j++;
		}
	}

	char *const base = (char *)mp + MP_UPPER(mp) + PAGEBASE;
	memmove(base + sz, base, ptr - MP_UPPER(mp));

	MP_LOWER(mp) -= sizeof(indx_t);
	MP_UPPER(mp) += sz;
}

// Purpose: Compact a main page after deleting entries from an embedded subpage, reclaiming space.
// Public: mp is the main page; indx is the position of the node containing the subpage.
// Internal: Calculates free space (delta) in subpage, shifts main page content upward.
//   For LEAF2 subpages, skips if result would be uneven-sized. Updates all mp_ptrs and mp_upper.
/** Compact the main page after deleting a node on a subpage.
 * @param[in] mp The main page to operate on.
 * @param[in] indx The index of the subpage on the main page.
 */
void
fds_node_shrink(FDS_page *mp, indx_t indx)
{
	FDS_node *const node = NODEPTR(mp, indx);
	FDS_page *const sp = (FDS_page *)NODEDATA(node);
	const indx_t delta = SIZELEFT(sp);
	const indx_t nsize = NODEDSZ(node) - delta;

	/* Prepare to shift upward, set shiftLen = length(subpage part to shift) */
	indx_t shiftLen = 0;
	if (IS_LEAF2(sp)) {
		shiftLen = nsize;
		if (nsize & 1)
			return;		/* do not make the node uneven-sized */
	} else {
		FDS_page *const xp = (FDS_page *)((char *)sp + delta); /* destination subpage */
		for (int nodeIdx = NUMKEYS(sp); --nodeIdx >= 0; )
			MP_PTRS(xp)[nodeIdx] = MP_PTRS(sp)[nodeIdx] - delta;
		shiftLen = PAGEHDRSZ;
	}
	MP_UPPER(sp) = MP_LOWER(sp);
	COPY_PGNO(MP_PGNO(sp), mp->mp_pgno);
	SETDSZ(node, nsize);

	/* Shift <lower nodes...initial part of subpage> upward */
	char *const base = (char *)mp + mp->mp_upper + PAGEBASE;
	memmove(base + delta, base, (char *)sp + shiftLen - base);

	const indx_t ptr = mp->mp_ptrs[indx];
	for (int keyIdx = NUMKEYS(mp); --keyIdx >= 0; ) {
		if (mp->mp_ptrs[keyIdx] <= ptr)
			mp->mp_ptrs[keyIdx] += delta;
	}
	mp->mp_upper += delta;
}

// Purpose: Replace a branch node's key with a new key value, adjusting page layout if size differs.
// Public: mc points to the branch node; key is the new key. Returns 0 on success.
// Internal: If EVEN(new size) != EVEN(old size), shifts page content to accommodate. If no room
//   for larger key, falls back to delete + page split. Updates mn_ksize and copies key data.
/** Replace the key for a branch node with a new key.
 * Set #FDS_TXN_ERROR on failure.
 * @param[in] mc Cursor pointing to the node to operate on.
 * @param[in] key The new key to use.
 * @return 0 on success, non-zero on failure.
 */
int
fds_update_key(FDS_cursor *mc, FDS_val *key)
{
	DKBUF;

	const indx_t indx = mc->mc_ki[mc->mc_top];
	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	FDS_node *node = NODEPTR(mp, indx);
	const indx_t ptr = mp->mp_ptrs[indx];
#if FDS_DEBUG
	{
		FDS_val	k2;
		char kbuf2[DKBUF_MAXKEYSIZE*2+1];
		k2.mv_data = NODEKEY(node);
		k2.mv_size = node->mn_ksize;
		DPRINTF(("update key %u (ofs %u) [%s] to [%s] on page %" Yu,
			indx, ptr,
			fds_dkey(&k2, kbuf2),
			DKEY(key),
			mp->mp_pgno));
	}
#endif

	/* Sizes must be 2-byte aligned. */
	const int ksize = EVEN(key->mv_size);
	const int oksize = EVEN(node->mn_ksize);
	const int delta = ksize - oksize;

	/* Shift node contents if EVEN(key length) changed. */
	if (delta) {
		if (delta > 0 && SIZELEFT(mp) < delta) {
			/* not enough space left, do a delete and split */
			DPRINTF(("Not enough room, delta = %d, splitting...", delta));
			const pgno_t pgno = NODEPGNO(node);
			fds_node_del(mc, 0);
			return fds_page_split(mc, key, nullptr, pgno, FDS_SPLIT_REPLACE);
		}

		const indx_t numkeys = NUMKEYS(mp);
		for (indx_t i = 0; i < numkeys; i++) {
			if (mp->mp_ptrs[i] <= ptr)
				mp->mp_ptrs[i] -= delta;
		}

		char *const base = (char *)mp + mp->mp_upper + PAGEBASE;
		const size_t shiftLen = ptr - mp->mp_upper + NODESIZE;
		memmove(base - delta, base, shiftLen);
		mp->mp_upper -= delta;

		node = NODEPTR(mp, indx);
	}

	/* But even if no shift was needed, update ksize */
	if (node->mn_ksize != key->mv_size)
		node->mn_ksize = (unsigned short)key->mv_size;

	if (key->mv_size)
		memcpy(NODEKEY(node), key->mv_data, key->mv_size);

	return FDS_SUCCESS;
}

// Purpose: Move a node from one sibling page to another during B-tree rebalancing operations.
// Public: csrc and cdst are cursors on source and destination pages. fromleft indicates direction.
// Internal: Touches both pages (copy-on-write), extracts node from source, adds to destination.
//   For branch nodes at position 0, finds lowest key in subtree. Updates all cursors tracking
//   affected pages to maintain correct positions after the move.
/** Move a node from csrc to cdst.
 */
int
fds_node_move(FDS_cursor *csrc, FDS_cursor *cdst, int fromleft)
{
	FDS_val key, data;    // Key/data pair being moved (reused across function)
	FDS_cursor mn;        // Temp cursor for separator key updates (reused)

	DKBUF;

	/* Mark src and dst as dirty. */
	int rc = fds_page_touch(csrc);
	if (rc == FDS_SUCCESS)
		rc = fds_page_touch(cdst);
	if (rc != FDS_SUCCESS)
		return rc;

	pgno_t srcpg = 0;
	unsigned short flags = 0;
	FDS_node *srcnode = nullptr;

	if (IS_LEAF2(csrc->mc_pg[csrc->mc_top])) {
		key.mv_size = csrc->mc_db->md_pad;
		key.mv_data = LEAF2KEY(csrc->mc_pg[csrc->mc_top], csrc->mc_ki[csrc->mc_top], key.mv_size);
		data.mv_size = 0;
		data.mv_data = nullptr;
		// srcpg and flags already initialized to 0
	} else {
		srcnode = NODEPTR(csrc->mc_pg[csrc->mc_top], csrc->mc_ki[csrc->mc_top]);
		fds_cassert(csrc, !((size_t)srcnode & 1));
		srcpg = NODEPGNO(srcnode);
		flags = srcnode->mn_flags;
		if (csrc->mc_ki[csrc->mc_top] == 0 && IS_BRANCH(csrc->mc_pg[csrc->mc_top])) {
			unsigned int snum = csrc->mc_snum;
			/* must find the lowest key below src */
			const int searchRc = fds_page_search_lowest(csrc);
			if (searchRc)
				return searchRc;
			if (IS_LEAF2(csrc->mc_pg[csrc->mc_top])) {
				key.mv_size = csrc->mc_db->md_pad;
				key.mv_data = LEAF2KEY(csrc->mc_pg[csrc->mc_top], 0, key.mv_size);
			} else {
				FDS_node *const s2 = NODEPTR(csrc->mc_pg[csrc->mc_top], 0);
				key.mv_size = NODEKSZ(s2);
				key.mv_data = NODEKEY(s2);
			}
			csrc->mc_snum = snum--;
			csrc->mc_top = snum;
		} else {
			key.mv_size = NODEKSZ(srcnode);
			key.mv_data = NODEKEY(srcnode);
		}
		data.mv_size = NODEDSZ(srcnode);
		data.mv_data = NODEDATA(srcnode);
	}
	mn.mc_xcursor = nullptr;
	if (IS_BRANCH(cdst->mc_pg[cdst->mc_top]) && cdst->mc_ki[cdst->mc_top] == 0) {
		unsigned int snum = cdst->mc_snum;
		FDS_val bkey;
		/* must find the lowest key below dst */
		fds_cursor_copy(cdst, &mn);
		const int searchRc = fds_page_search_lowest(&mn);
		if (searchRc)
			return searchRc;
		if (IS_LEAF2(mn.mc_pg[mn.mc_top])) {
			bkey.mv_size = mn.mc_db->md_pad;
			bkey.mv_data = LEAF2KEY(mn.mc_pg[mn.mc_top], 0, bkey.mv_size);
		} else {
			FDS_node *const s2 = NODEPTR(mn.mc_pg[mn.mc_top], 0);
			bkey.mv_size = NODEKSZ(s2);
			bkey.mv_data = NODEKEY(s2);
		}
		mn.mc_snum = snum--;
		mn.mc_top = snum;
		mn.mc_ki[snum] = 0;
		const int updateRc = fds_update_key(&mn, &bkey);
		if (updateRc)
			return updateRc;
	}

	DPRINTF(("moving %s node %u [%s] on page %" Yu" to node %u on page %" Yu,
	    IS_LEAF(csrc->mc_pg[csrc->mc_top]) ? "leaf" : "branch",
	    csrc->mc_ki[csrc->mc_top],
		DKEY(&key),
	    csrc->mc_pg[csrc->mc_top]->mp_pgno,
	    cdst->mc_ki[cdst->mc_top], cdst->mc_pg[cdst->mc_top]->mp_pgno));

	/* Add the node to the destination page.
	 */
	const int addRc = fds_node_add(cdst, cdst->mc_ki[cdst->mc_top], &key, &data, srcpg, flags);
	if (addRc != FDS_SUCCESS)
		return addRc;

	/* Delete the node from the source page.
	 */
	fds_node_del(csrc, (int)key.mv_size);

	{
		/* Adjust other cursors pointing to mp */
		const FDS_tid dbi = csrc->mc_dbi;
		FDS_page *const mps = csrc->mc_pg[csrc->mc_top];
		/* If we're adding on the left, bump others up */
		if (fromleft) {
			FDS_page *const mpd = cdst->mc_pg[csrc->mc_top];
			for (FDS_cursor *m2 = csrc->mc_txn->mt_cursors[dbi]; m2; m2=m2->mc_next) {
				FDS_cursor *m3;
				if (csrc->mc_flags & C_SUB)
					m3 = &m2->mc_xcursor->mx_cursor;
				else
					m3 = m2;
				if (!(m3->mc_flags & C_INITIALIZED) || m3->mc_top < csrc->mc_top)
					continue;
				if (m3 != cdst &&
					m3->mc_pg[csrc->mc_top] == mpd &&
					m3->mc_ki[csrc->mc_top] >= cdst->mc_ki[csrc->mc_top]) {
					m3->mc_ki[csrc->mc_top]++;
				}
				if (m3 !=csrc &&
					m3->mc_pg[csrc->mc_top] == mps &&
					m3->mc_ki[csrc->mc_top] == csrc->mc_ki[csrc->mc_top]) {
					m3->mc_pg[csrc->mc_top] = cdst->mc_pg[cdst->mc_top];
					m3->mc_ki[csrc->mc_top] = cdst->mc_ki[cdst->mc_top];
					m3->mc_ki[csrc->mc_top-1]++;
				}
				if (IS_LEAF(mps))
					XCURSOR_REFRESH(m3, csrc->mc_top, m3->mc_pg[csrc->mc_top]);
			}
		} else
		/* Adding on the right, bump others down */
		{
			for (FDS_cursor *m2 = csrc->mc_txn->mt_cursors[dbi]; m2; m2=m2->mc_next) {
				FDS_cursor *m3;
				if (csrc->mc_flags & C_SUB)
					m3 = &m2->mc_xcursor->mx_cursor;
				else
					m3 = m2;
				if (m3 == csrc) continue;
				if (!(m3->mc_flags & C_INITIALIZED) || m3->mc_top < csrc->mc_top)
					continue;
				if (m3->mc_pg[csrc->mc_top] == mps) {
					if (!m3->mc_ki[csrc->mc_top]) {
						m3->mc_pg[csrc->mc_top] = cdst->mc_pg[cdst->mc_top];
						m3->mc_ki[csrc->mc_top] = cdst->mc_ki[cdst->mc_top];
						m3->mc_ki[csrc->mc_top-1]--;
					} else {
						m3->mc_ki[csrc->mc_top]--;
					}
					if (IS_LEAF(mps))
						XCURSOR_REFRESH(m3, csrc->mc_top, m3->mc_pg[csrc->mc_top]);
				}
			}
		}
	}

	/* Update the parent separators.
	 */
	if (csrc->mc_ki[csrc->mc_top] == 0) {
		if (csrc->mc_ki[csrc->mc_top-1] != 0) {
			if (IS_LEAF2(csrc->mc_pg[csrc->mc_top])) {
				key.mv_data = LEAF2KEY(csrc->mc_pg[csrc->mc_top], 0, key.mv_size);
			} else {
				srcnode = NODEPTR(csrc->mc_pg[csrc->mc_top], 0);
				key.mv_size = NODEKSZ(srcnode);
				key.mv_data = NODEKEY(srcnode);
			}
			DPRINTF(("update separator for source page %" Yu" to [%s]",
				csrc->mc_pg[csrc->mc_top]->mp_pgno, DKEY(&key)));
			fds_cursor_copy(csrc, &mn);
			mn.mc_snum--;
			mn.mc_top--;
			/* We want fds_rebalance to find mn when doing fixups */
			int srcSepRc;
			WITH_CURSOR_TRACKING(mn,
				srcSepRc = fds_update_key(&mn, &key));
			if (srcSepRc)
				return srcSepRc;
		}
		if (IS_BRANCH(csrc->mc_pg[csrc->mc_top])) {
			FDS_val nullkey = {0, nullptr};
			const indx_t ix = csrc->mc_ki[csrc->mc_top];
			csrc->mc_ki[csrc->mc_top] = 0;
			const int nullRc = fds_update_key(csrc, &nullkey);
			csrc->mc_ki[csrc->mc_top] = ix;
			fds_cassert(csrc, nullRc == FDS_SUCCESS);
		}
	}

	if (cdst->mc_ki[cdst->mc_top] == 0) {
		if (cdst->mc_ki[cdst->mc_top-1] != 0) {
			if (IS_LEAF2(csrc->mc_pg[csrc->mc_top])) {
				key.mv_data = LEAF2KEY(cdst->mc_pg[cdst->mc_top], 0, key.mv_size);
			} else {
				srcnode = NODEPTR(cdst->mc_pg[cdst->mc_top], 0);
				key.mv_size = NODEKSZ(srcnode);
				key.mv_data = NODEKEY(srcnode);
			}
			DPRINTF(("update separator for destination page %" Yu" to [%s]",
				cdst->mc_pg[cdst->mc_top]->mp_pgno, DKEY(&key)));
			fds_cursor_copy(cdst, &mn);
			mn.mc_snum--;
			mn.mc_top--;
			/* We want fds_rebalance to find mn when doing fixups */
			int dstSepRc;
			WITH_CURSOR_TRACKING(mn,
				dstSepRc = fds_update_key(&mn, &key));
			if (dstSepRc)
				return dstSepRc;
		}
		if (IS_BRANCH(cdst->mc_pg[cdst->mc_top])) {
			FDS_val nullkey = {0, nullptr};
			const indx_t ix = cdst->mc_ki[cdst->mc_top];
			cdst->mc_ki[cdst->mc_top] = 0;
			const int nullRc = fds_update_key(cdst, &nullkey);
			cdst->mc_ki[cdst->mc_top] = ix;
			fds_cassert(cdst, nullRc == FDS_SUCCESS);
		}
	}

	return FDS_SUCCESS;
}

} // namespace fds::internal
