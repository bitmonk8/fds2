/** @file mdb_page.cpp
 *	@brief LMDB Page Module - Page search implementations
 *
 *	This file contains page search implementations for LMDB:
 *	- page_search_root() - B-tree traversal from root to leaf
 *	- page_search_lowest() - Navigate to leftmost leaf
 *	- page_search() - Main entry point for page search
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
#include "scope_exit.h"
#include "freelist.h"
#include "midl.h"
#include "xcursor.h"

namespace fds::internal {

	/** max number of pages to commit in one writev() call */
#define FDS_COMMIT_PAGES	 64
#if defined(IOV_MAX) && IOV_MAX < FDS_COMMIT_PAGES
#undef FDS_COMMIT_PAGES
#define FDS_COMMIT_PAGES	IOV_MAX
#endif

	/** max bytes to write in one call */
#define MAX_WRITE		(0x40000000U >> (int)(sizeof(ssize_t) == 4))

// Purpose: Allocate memory buffer for page(s); reuses cached single pages from me_dpages.
// Public: Returns page-sized memory. For num=1, may return cached page. num>1 for overflow.
// Internal: Initializes memory unless FDS_NOMEMINIT. Sets TxnFlags::Error on malloc failure.
/** Allocate memory for a page.
 * Re-use old malloc'd pages first for singletons, otherwise just malloc.
 * Set TxnFlags::Error on failure.
 */
FDS_page *
page_malloc(FDS_txn *txn, unsigned num)
{
	FDS_db *const env = txn->mt_env;
	FDS_page *ret = env->me_dpages;
	size_t psize = env->me_psize;
	size_t sz = psize;
	size_t off = 0;
	/* For ! #FDS_NOMEMINIT, psize counts how much to init.
	 * For a single page alloc, we init everything after the page header.
	 * For multi-page, we init the final page; if the caller needed that
	 * many pages they will be filling in at least up to the last page.
	 */
	if (num == 1) {
		if (ret) {
			VGMEMP_ALLOC(env, ret, sz);
			VGMEMP_DEFINED(ret, sizeof(ret->mp_next));
			env->me_dpages = ret->mp_next;
			return ret;
		}
		psize -= off = PAGEHDRSZ;
	} else {
		sz *= num;
		off = sz - psize;
	}
	if ((ret = (FDS_page *)malloc(sz)) != nullptr) {
		VGMEMP_ALLOC(env, ret, sz);
		if (!(env->me_flags & FDS_NOMEMINIT)) {
			memset((char *)ret + off, 0, psize);
			ret->mp_pad = 0;
		}
	} else {
		txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
	}
	return ret;
}
// Purpose: Return single-page memory to the cached page pool for reuse.
// Public: Only for single pages; overflow pages use dpage_free() instead.
// Internal: Links page into me_dpages list via mp_next pointer.
/** Free a single page.
 * Saves single pages to a list, for future reuse.
 * (This is not used for multi-page overflow pages.)
 */
void
page_free(FDS_db *env, FDS_page *mp)
{
	mp->mp_next = env->me_dpages;
	VGMEMP_FREE(env, mp);
	env->me_dpages = mp;
}

// Purpose: Free a dirty page's memory; handles both single and overflow pages.
// Public: Called during transaction cleanup. Single pages go to cache, overflow freed directly.
// Internal: Checks IS_OVERFLOW and mp_pages to determine handling.
/** Free a dirty page */
void
dpage_free(FDS_db *env, FDS_page *dp)
{
	if (!IS_OVERFLOW(dp) || dp->mp_pages == 1) {
		page_free(env, dp);
	} else {
		/* large pages just get freed directly */
		VGMEMP_FREE(env, dp);
		free(dp);
	}
}

// Purpose: Free all pages in transaction's dirty list during abort or cleanup.
// Public: Called by fds_txn_abort() and after commit. Resets dirty list to empty.
// Internal: Iterates dirty_list, calling dpage_free() for each entry.
/**	Return all dirty pages to dpage list */
void
dlist_free(FDS_txn *txn)
{
	FDS_db *const env = txn->mt_env;
	const FDS_ID2L dl = txn->mt_u.dirty_list;
	const unsigned n = (unsigned)dl[0].mid;

	for (unsigned i = 1; i <= n; i++) {
		dpage_free(env, (FDS_page *)dl[i].mptr);
	}
	dl[0].mid = 0;
}

// Purpose: Mark a freed page as "loose" for immediate reuse within same transaction.
// Public: Called when deleting nodes. Loose pages bypass freeDB for faster reallocation.
// Internal: If page was dirtied in this txn, add to mt_loose_pgs. Otherwise add to mt_free_pgs.
//   Nested txns check dirty_list ownership. Returns FDS_PROBLEM on cursor/page mismatch.
/** Loosen or free a single page.
 * Saves single pages to a list for future reuse
 * in this same txn. It has been pulled from the freeDB
 * and already resides on the dirty list, but has been
 * deleted. Use these pages first before pulling again
 * from the freeDB.
 *
 * If the page wasn't dirtied in this txn, just add it
 * to this txn's free list.
 */
int
page_loose(FDS_cursor *mc, FDS_page *mp)
{
	int loose = 0;
	const pgno_t pgno = mp->mp_pgno;
	FDS_txn *const txn = mc->mc_txn;

	if ((mp->mp_flags & to_uint16(PageFlags::Dirty)) && mc->mc_dbi != FREE_TID) {
		if (txn->mt_parent) {
			FDS_ID2 *const dl = txn->mt_u.dirty_list;
			/* If txn has a parent, make sure the page is in our
			 * dirty list.
			 */
			if (dl[0].mid) {
				const unsigned x = mid2l_search(dl, pgno);
				if (x <= dl[0].mid && dl[x].mid == pgno) {
					if (mp != dl[x].mptr) { /* bad cursor? */
						mc->mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
						txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
						return FDS_PROBLEM;
					}
					/* ok, it's ours */
					loose = 1;
				}
			}
		} else {
			/* no parent txn, so it's just ours */
			loose = 1;
		}
	}
	if (loose) {
		DPRINTF(("loosen db %d page %" Yu, DDBI(mc), mp->mp_pgno));
		NEXT_LOOSE_PAGE(mp) = txn->mt_loose_pgs;
		txn->mt_loose_pgs = mp;
		txn->mt_loose_count++;
		mp->mp_flags |= to_uint16(PageFlags::Loose);
	} else {
		const int rc = midl_append(&txn->mt_free_pgs, pgno);
		if (rc)
			return rc;
	}

	return FDS_SUCCESS;
}

// Purpose: Toggle P_KEEP flag on dirty pages tracked by cursors to preserve them during spill operations.
// Public: Pass P_DIRTY to set P_KEEP, P_DIRTY|P_KEEP to clear it. Returns 0 on success.
// Internal: Iterates all cursors in txn, marks their current pages. When all=1, also marks dirty DB root pages.
/** Set or clear P_KEEP in dirty, non-overflow, non-sub pages watched by txn.
 * @param[in] mc A cursor handle for the current operation.
 * @param[in] pflags Flags of the pages to update:
 * P_DIRTY to set P_KEEP, P_DIRTY|P_KEEP to clear it.
 * @param[in] all No shortcuts. Needed except after a full #page_flush().
 * @return 0 on success, non-zero on failure.
 */
int
pages_xkeep(FDS_cursor *mc, unsigned pflags, int all)
{
	constexpr uint16_t Mask = to_uint16(PageFlags::Subp | PageFlags::Dirty | PageFlags::Loose | PageFlags::Keep);
	FDS_txn *const txn = mc->mc_txn;
	FDS_cursor *const m0 = mc;
	int rc = FDS_SUCCESS;

	/* Mark pages seen by cursors: First m0, then tracked cursors */
	bool done_marking = false;
	for (unsigned i = txn->mt_numdbs; !done_marking; ) {
		if (mc->mc_flags & CursorFlags::Initialized) {
			FDS_xcursor* mx = nullptr;
			for (FDS_cursor* m3 = mc;; m3 = &mx->mx_cursor) {
				FDS_page* mp = nullptr;
				unsigned j = 0;
				for (; j < m3->mc_snum; j++) {
					mp = m3->mc_pg[j];
					if ((mp->mp_flags & Mask) == pflags)
						mp->mp_flags ^= to_uint16(PageFlags::Keep);
				}
				mx = m3->mc_xcursor;
				/* Proceed to mx if it is at a sub-database */
				if (!(mx && (mx->mx_cursor.mc_flags & CursorFlags::Initialized)))
					break;
				if (!(mp && (mp->mp_flags & to_uint16(PageFlags::Leaf))))
					break;
				FDS_node *const leaf = NODEPTR(mp, m3->mc_ki[j-1]);
				if (!nodeIsSubData(leaf))
					break;
			}
		}
		mc = mc->mc_next;
		for (; !mc || mc == m0; mc = txn->mt_cursors[--i]) {
			if (i == 0) {
				done_marking = true;
				break;
			}
		}
	}

	if (all) {
		/* Mark dirty root pages */
		for (unsigned i = 0; i < txn->mt_numdbs; i++) {
			if (txn->mt_dbflags[i] & static_cast<unsigned char>(DbStateFlags::Dirty)) {
				const pgno_t pgno = txn->mt_dbs[i].md_root;
				if (pgno == P_INVALID)
					continue;
				FDS_page* dp = nullptr;
				int level = 0;
				if ((rc = page_get(m0, pgno, &dp, &level)) != FDS_SUCCESS)
					break;
				if ((dp->mp_flags & Mask) == pflags && level <= 1)
					dp->mp_flags ^= to_uint16(PageFlags::Keep);
			}
		}
	}

	return rc;
}

// Purpose: Write dirty pages to disk to prevent FDS_TXN_FULL errors during large transactions.
// Public: Called automatically before operations that may need space. Returns 0 on success.
// Internal: Estimates needed space, spills 1/8th of dirty pages (empirically optimal tradeoff).
//   Skips pages in use by cursors (P_KEEP), root pages, and pages already spilled in parent txn.
//   Marks txn with TxnFlags::Spills flag on success, TxnFlags::Error on failure.
/**	Spill pages from the dirty list back to disk.
 * This is intended to prevent running into #FDS_TXN_FULL situations,
 * but note that they may still occur in a few cases:
 *	1) our estimate of the txn size could be too small. Currently this
 *	 seems unlikely, except with a large number of #FDS_MULTIPLE items.
 *	2) child txns may run out of space if their parents dirtied a
 *	 lot of pages and never spilled them. TODO: we probably should do
 *	 a preemptive spill during #fds_txn_begin() of a child txn, if
 *	 the parent's dirty_room is below a given threshold.
 *
 * Otherwise, if not using nested txns, it is expected that apps will
 * not run into #FDS_TXN_FULL any more. The pages are flushed to disk
 * the same way as for a txn commit, e.g. their P_DIRTY flag is cleared.
 * If the txn never references them again, they can be left alone.
 * If the txn only reads them, they can be used without any fuss.
 * If the txn writes them again, they can be dirtied immediately without
 * going thru all of the work of #page_touch(). Such references are
 * handled by #page_unspill().
 *
 * Also note, we never spill DB root pages, nor pages of active cursors,
 * because we'll need these back again soon anyway. And in nested txns,
 * we can't spill a page in a child txn if it was already spilled in a
 * parent txn. That would alter the parent txns' data even though
 * the child hasn't committed yet, and we'd have no way to undo it if
 * the child aborted.
 *
 * @param[in] m0 cursor A cursor handle identifying the transaction and
 *	database for which we are checking space.
 * @param[in] key For a put operation, the key being stored.
 * @param[in] data For a put operation, the data being stored.
 * @return 0 on success, non-zero on failure.
 */
int
page_spill(FDS_cursor *m0, FDS_val *key, FDS_val *data)
{
	FDS_txn *const txn = m0->mc_txn;

	if (m0->mc_flags & CursorFlags::Sub)
		return FDS_SUCCESS;

	/* Estimate how much space this op will take */
	unsigned i = m0->mc_db->md_depth;
	/* Named DBs also dirty the main DB */
	if (m0->mc_dbi >= CORE_DBS)
		i += txn->mt_dbs[MAIN_TID].md_depth;
	/* For puts, roughly factor in the key+data size */
	if (key)
		i += (unsigned)((LEAFSIZE(key, data) + txn->mt_env->me_psize) / txn->mt_env->me_psize);
	i += i;	/* double it for good measure */
	unsigned need = i;

	if (txn->mt_dirty_room > i)
		return FDS_SUCCESS;

	if (!txn->mt_spill_pgs) {
		txn->mt_spill_pgs = midl_alloc(FDS_IDL_UM_MAX);
		if (!txn->mt_spill_pgs)
			return ENOMEM;
	} else {
		/* purge deleted slots */
		FDS_IDL sl = txn->mt_spill_pgs;
		const unsigned int num = (unsigned int)sl[0];
		unsigned int purgeIdx = 0;
		for (unsigned j = 1; j <= num; j++) {
			if (!(sl[j] & 1))
				sl[++purgeIdx] = sl[j];
		}
		sl[0] = purgeIdx;
	}

	/* Set transaction flags on any exit path from this point */
	int rc = FDS_SUCCESS;
	auto flag_guard = make_scope_exit([&]{
		txn->mt_flags |= rc ? static_cast<unsigned>(TxnFlags::Error) : static_cast<unsigned>(TxnFlags::Spills);
	});

	/* Preserve pages which may soon be dirtied again */
	rc = pages_xkeep(m0, to_uint16(PageFlags::Dirty), 1);
	if (rc != FDS_SUCCESS)
		return rc;

	/* Less aggressive spill - we originally spilled the entire dirty list,
	 * with a few exceptions for cursor pages and DB root pages. But this
	 * turns out to be a lot of wasted effort because in a large txn many
	 * of those pages will need to be used again. So now we spill only 1/8th
	 * of the dirty pages. Testing revealed this to be a good tradeoff,
	 * better than 1/2, 1/4, or 1/10.
	 */
	if (need < FDS_IDL_UM_MAX / 8)
		need = FDS_IDL_UM_MAX / 8;

	/* Save the page IDs of all the pages we're flushing */
	/* flush from the tail forward, this saves a lot of shifting later on. */
	const FDS_ID2L dl = txn->mt_u.dirty_list;
	for (i = (unsigned)dl[0].mid; i && need; i--) {
		const FDS_ID pn = dl[i].mid << 1;
		FDS_page *const dp = (FDS_page *)dl[i].mptr;
		if (dp->mp_flags & to_uint16(PageFlags::Loose | PageFlags::Keep))
			continue;
		/* Can't spill twice, make sure it's not already in a parent's
		 * spill list.
		 */
		if (txn->mt_parent) {
			FDS_txn* tx2 = nullptr;
			for (tx2 = txn->mt_parent; tx2; tx2 = tx2->mt_parent) {
				if (tx2->mt_spill_pgs) {
					const unsigned int searchIdx = midl_search(tx2->mt_spill_pgs, pn);
					if (searchIdx <= tx2->mt_spill_pgs[0] && tx2->mt_spill_pgs[searchIdx] == pn) {
						dp->mp_flags |= to_uint16(PageFlags::Keep);
						break;
					}
				}
			}
			if (tx2)
				continue;
		}
		rc = midl_append(&txn->mt_spill_pgs, pn);
		if (rc)
			return rc;
		need--;
	}
	midl_sort(txn->mt_spill_pgs);

	/* Flush the spilled part of dirty list */
	rc = page_flush(txn, static_cast<int>(i));
	if (rc != FDS_SUCCESS)
		return rc;

	/* Reset any dirty pages we kept that page_flush didn't see */
	rc = pages_xkeep(m0, to_uint16(PageFlags::Dirty | PageFlags::Keep), static_cast<int>(i));
	return rc;
}

// Purpose: Register a page in the transaction's dirty list for commit-time write.
// Public: Called after CoW copy or new allocation. Page must not already be in list.
// Internal: Uses sorted insert on Windows, append with writemap. Decrements dirty_room.
/** Add a page to the txn's dirty list */
void
page_dirty(FDS_txn *txn, FDS_page *mp)
{
	int (*insert)(FDS_ID2L, FDS_ID2 *);
#ifdef _WIN32	/* With Windows we always write dirty pages with WriteFile,
				 * so we always want them ordered */
	insert = mid2l_insert;
#else			/* but otherwise with writemaps, we just use msync, we
				 * don't need the ordering and just append */
	if (txn->mt_flags & static_cast<unsigned>(TxnFlags::WriteMap))
		insert = mid2l_append;
	else
		insert = mid2l_insert;
#endif
	FDS_ID2 mid;
	mid.mid = mp->mp_pgno;
	mid.mptr = mp;
	const int rc = insert(txn->mt_u.dirty_list, &mid);
	fds_tassert(txn, rc == 0);
	txn->mt_dirty_room--;
}

// Purpose: Efficiently copy a non-overflow page, copying only the used portions for performance.
// Public: dst and src must be valid page pointers; psize is the page size from env->me_psize.
// Internal: For non-full pages, copies header + keys and data regions separately, skipping free space.
//   Uses pgno_t alignment to enable word-sized memcpy. LEAF2 pages are copied contiguously.
/** Copy the used portions of a non-overflow page.
 * @param[in] dst page to copy into
 * @param[in] src page to copy from
 * @param[in] psize size of a page
 */
void
page_copy(FDS_page *dst, FDS_page *src, unsigned int psize)
{
	enum { Align = sizeof(pgno_t) };
	const indx_t upper = src->mp_upper;
	const indx_t lower = src->mp_lower;
	indx_t unused = upper - lower;

	/* If page isn't full, just copy the used portion. Adjust
	 * alignment so memcpy may copy words instead of bytes.
	 */
	if ((unused &= -Align) && !IS_LEAF2(src)) {
		const indx_t alignedUpper = (upper + PAGEBASE) & -Align;
		memcpy(dst, src, (lower + PAGEBASE + (Align-1)) & -Align);
		memcpy((pgno_t *)((char *)dst + alignedUpper), (pgno_t *)((char *)src + alignedUpper),
			psize - alignedUpper);
	} else {
		memcpy(dst, src, psize - unused);
	}
}

// Purpose: Retrieve a previously spilled page and make it dirty/writable again for modification.
// Public: mp is the read-only spilled page; *ret receives writable copy if found. Returns 0 on success.
// Internal: Searches current and parent txn spill lists. For non-writemap mode, allocates new page
//   and copies content. Marks page in spill list as unspilled (LSB=1) in current txn only.
/** Pull a page off the txn's spill list, if present.
 * If a page being referenced was spilled to disk in this txn, bring
 * it back and make it dirty/writable again.
 * @param[in] txn the transaction handle.
 * @param[in] mp the page being referenced. It must not be dirty.
 * @param[out] ret the writable page, if any. ret is unchanged if
 * mp wasn't spilled.
 */
int
page_unspill(FDS_txn *txn, FDS_page *mp, FDS_page **ret)
{
	FDS_db *const env = txn->mt_env;
	const pgno_t pgno = mp->mp_pgno;
	const pgno_t pn = pgno << 1;

	for (const FDS_txn *tx2 = txn; tx2; tx2 = tx2->mt_parent) {
		if (!tx2->mt_spill_pgs)
			continue;
		const unsigned x = midl_search(tx2->mt_spill_pgs, pn);
		if (x <= tx2->mt_spill_pgs[0] && tx2->mt_spill_pgs[x] == pn) {
			if (txn->mt_dirty_room == 0)
				return FDS_TXN_FULL;
			const int num = IS_OVERFLOW(mp) ? static_cast<int>(mp->mp_pages) : 1;
			FDS_page *np = nullptr;
			if (env->me_flags & FDS_WRITEMAP) {
				np = mp;
			} else {
				np = page_malloc(txn, num);
				if (!np)
					return ENOMEM;
				if (num > 1)
					memcpy(np, mp, num * env->me_psize);
				else
					page_copy(np, mp, env->me_psize);
			}
			if (tx2 == txn) {
				/* If in current txn, this page is no longer spilled.
				 * If it happens to be the last page, truncate the spill list.
				 * Otherwise mark it as deleted by setting the LSB.
				 */
				if (x == txn->mt_spill_pgs[0])
					txn->mt_spill_pgs[0]--;
				else
					txn->mt_spill_pgs[x] |= 1;
			}	/* otherwise, if belonging to a parent txn, the
				 * page remains spilled until child commits
				 */

			page_dirty(txn, np);
			np->mp_flags |= to_uint16(PageFlags::Dirty);
			*ret = np;
			break;
		}
	}
	return FDS_SUCCESS;
}

// Purpose: Implement copy-on-write for a page; makes it writable for modification.
// Public: Call before modifying any page. Returns with cursor pointing to dirty copy.
// Internal: If clean: allocates new page, copies content, adds old pgno to mt_free_pgs.
//   If already dirty in parent txn: copies to child's dirty list. Updates all cursors on page.
/** Touch a page: make it dirty and re-insert into tree with updated pgno.
 * Set TxnFlags::Error on failure.
 * @param[in] mc cursor pointing to the page to be touched
 * @return 0 on success, non-zero on failure.
 */
int
page_touch(FDS_cursor *mc)
{
	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	FDS_txn *const txn = mc->mc_txn;
	FDS_page *np = nullptr;
	pgno_t pgno = 0;
	int rc = 0;
	FDS_cursor *m2 = nullptr;

	if (!(MP_FLAGS(mp) & to_uint16(PageFlags::Dirty))) {
		if (txn->mt_flags & static_cast<unsigned>(TxnFlags::Spills)) {
			rc = page_unspill(txn, mp, &np);
			if (rc)
				goto fail;
			if (np)
				goto done;
		}
		if ((rc = midl_need(&txn->mt_free_pgs, 1)) ||
			(rc = page_alloc(mc, 1, &np)))
			goto fail;
		pgno = np->mp_pgno;
		DPRINTF(("touched db %d page %" Yu" -> %" Yu, DDBI(mc),
			mp->mp_pgno, pgno));
		fds_cassert(mc, mp->mp_pgno != pgno);
		midl_xappend(txn->mt_free_pgs, mp->mp_pgno);
		/* Update the parent page, if any, to point to the new page */
		if (mc->mc_top) {
			FDS_page *const parent = mc->mc_pg[mc->mc_top - 1];
			FDS_node *const node = NODEPTR(parent, mc->mc_ki[mc->mc_top - 1]);
			SETPGNO(node, pgno);
		} else {
			mc->mc_db->md_root = pgno;
		}
	} else if (txn->mt_parent && !IS_SUBP(mp)) {
		FDS_ID2 *const dl = txn->mt_u.dirty_list;
		pgno = mp->mp_pgno;
		/* If txn has a parent, make sure the page is in our
		 * dirty list.
		 */
		if (dl[0].mid) {
			const unsigned x = mid2l_search(dl, pgno);
			if (x <= dl[0].mid && dl[x].mid == pgno) {
				if (mp != dl[x].mptr) { /* bad cursor? */
					mc->mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
					txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
					return FDS_PROBLEM;
				}
				return 0;
			}
		}
		fds_cassert(mc, dl[0].mid < FDS_IDL_UM_MAX);
		/* No - copy it */
		np = page_malloc(txn, 1);
		if (!np)
			return ENOMEM;
		FDS_ID2 mid;
		mid.mid = pgno;
		mid.mptr = np;
		const int insertRc = mid2l_insert(dl, &mid);
		fds_cassert(mc, insertRc == 0);
	} else {
		return 0;
	}

	page_copy(np, mp, txn->mt_env->me_psize);
	np->mp_pgno = pgno;
	np->mp_flags |= to_uint16(PageFlags::Dirty);

done:
	/* Adjust cursors pointing to mp */
	mc->mc_pg[mc->mc_top] = np;
	m2 = txn->mt_cursors[mc->mc_dbi];
	if (mc->mc_flags & CursorFlags::Sub) {
		for (; m2; m2 = m2->mc_next) {
			FDS_cursor *const m3 = &m2->mc_xcursor->mx_cursor;
			if (m3->mc_snum < mc->mc_snum) continue;
			if (m3->mc_pg[mc->mc_top] == mp)
				m3->mc_pg[mc->mc_top] = np;
		}
	} else {
		for (; m2; m2 = m2->mc_next) {
			if (m2->mc_snum < mc->mc_snum) continue;
			if (m2 == mc) continue;
			if (m2->mc_pg[mc->mc_top] == mp) {
				m2->mc_pg[mc->mc_top] = np;
				if (IS_LEAF(np))
					XCURSOR_REFRESH(m2, mc->mc_top, np);
			}
		}
	}
	FDS_PAGE_UNREF(mc->mc_txn, mp);
	return 0;

fail:
	txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
	return rc;
}

/** Flush (some) dirty pages to the map, after clearing their dirty flag.
 * @param[in] txn the transaction that's being committed
 * @param[in] keep number of initial pages in dirty_list to keep dirty.
 * @return 0 on success, non-zero on failure.
 */
int
page_flush(FDS_txn *txn, int keep)
{
	FDS_db *const env = txn->mt_env;
	FDS_ID2L const dl = txn->mt_u.dirty_list;
	const unsigned psize = env->me_psize;
	unsigned j;
	int i;
	const int pagecount = (int)dl[0].mid;
	int rc;
	size_t size = 0;
	FDS_OFF_T pos = 0;
	pgno_t pgno = 0;
	FDS_page *dp = nullptr;
#ifdef _WIN32
	OVERLAPPED *ov = env->ov;
	FDS_page *wdp = nullptr;
	int async_i = 0;
	HANDLE const fd = (env->me_flags & FDS_NOSYNC) ? env->me_fd : env->me_ovfd;
#else
	struct iovec iov[FDS_COMMIT_PAGES];
	HANDLE const fd = env->me_fd;
	ssize_t wres;
#endif
	ssize_t wsize = 0;
	FDS_OFF_T wpos = 0, next_pos = 1; /* impossible pos, so pos != next_pos */
	int n = 0;

	j = i = keep;
	if (env->me_flags & FDS_WRITEMAP
#ifdef _WIN32
		/* In windows, we still do writes to the file (with write-through enabled in sync mode),
		 * as this is faster than FlushViewOfFile/FlushFileBuffers */
		&& (env->me_flags & FDS_NOSYNC)
#endif
		) {
		/* Clear dirty flags */
		while (++i <= pagecount) {
			dp = (FDS_page *)dl[i].mptr;
			/* Don't flush this page yet */
			if (dp->mp_flags & to_uint16(PageFlags::Loose | PageFlags::Keep)) {
				dp->mp_flags &= ~to_uint16(PageFlags::Keep);
				dl[++j] = dl[i];
				continue;
			}
			dp->mp_flags &= ~to_uint16(PageFlags::Dirty);
		}
		goto done;
	}

#ifdef _WIN32
	if (pagecount - keep >= env->ovs) {
		/* ran out of room in ov array, and re-malloc, copy handles and free previous */
		const int ovs = (int)((pagecount - keep) * 1.5); /* provide extra padding to reduce number of re-allocations */
		const int new_size = static_cast<int>(ovs * sizeof(OVERLAPPED));
		ov = (OVERLAPPED *)malloc(new_size);
		if (ov == nullptr)
			return ENOMEM;
		const int previous_size = static_cast<int>(env->ovs * sizeof(OVERLAPPED));
		memcpy(ov, env->ov, previous_size); /* Copy previous OVERLAPPED data to retain event handles */
		/* And clear rest of memory */
		memset(&ov[env->ovs], 0, new_size - previous_size);
		if (env->ovs > 0) {
			free(env->ov); /* release previous allocation */
		}

		env->ov = ov;
		env->ovs = ovs;
	}
#endif

	/* Write the pages */
	for (;;) {
		if (++i <= pagecount) {
			dp = (FDS_page *)dl[i].mptr;
			/* Don't flush this page yet */
			if (dp->mp_flags & to_uint16(PageFlags::Loose | PageFlags::Keep)) {
				dp->mp_flags &= ~to_uint16(PageFlags::Keep);
				dl[i].mid = 0;
				continue;
			}
			pgno = dl[i].mid;
			/* clear dirty flag */
			dp->mp_flags &= ~to_uint16(PageFlags::Dirty);
			pos = static_cast<FDS_OFF_T>(pgno * psize);
			size = psize;
			if (IS_OVERFLOW(dp)) size *= dp->mp_pages;
		}
		/* Write up to FDS_COMMIT_PAGES dirty pages at a time. */
		if (pos!=next_pos || n==FDS_COMMIT_PAGES || wsize+size>MAX_WRITE
#ifdef _WIN32
			/* If writemap is enabled, consecutive page positions infer
			 * contiguous (mapped) memory.
			 * Otherwise force write pages one at a time.
			 * Windows actually supports scatter/gather I/O, but only on
			 * unbuffered file handles. Since we're relying on the OS page
			 * cache for all our data, that's self-defeating. So we just
			 * write pages one at a time. We use the ov structure to set
			 * the write offset, to at least save the overhead of a Seek
			 * system call.
			 */
			|| !(env->me_flags & FDS_WRITEMAP)
#endif
			) {
			if (n) {
#ifndef _WIN32
retry_write:
#endif
				/* Write previous page(s) */
				DPRINTF(("committing page %" Z "u", pgno));
#ifdef _WIN32
				OVERLAPPED *const this_ov = &ov[async_i];
				/* Clear status, and keep hEvent, we reuse that */
				this_ov->Internal = 0;
				this_ov->Offset = (DWORD)(wpos & 0xffffffff);
				this_ov->OffsetHigh = (DWORD)(wpos >> 16 >> 16);
				if (!F_ISSET(env->me_flags, FDS_NOSYNC) && !this_ov->hEvent) {
					HANDLE const event = CreateEvent(nullptr, FALSE, FALSE, nullptr);
					if (!event) {
						rc = ErrCode();
						DPRINTF(("CreateEvent: %s", strerror(rc)));
						return rc;
					}
					this_ov->hEvent = event;
				}
				if (!WriteFile(fd, wdp, (DWORD)wsize, nullptr, this_ov)) {
					rc = ErrCode();
					if (rc != ERROR_IO_PENDING) {
						DPRINTF(("WriteFile: %d", rc));
						return rc;
					}
				}
				async_i++;
#else
#ifdef FDS_USE_PWRITEV
				wres = pwritev(fd, iov, n, wpos);
#else
				if (n == 1) {
					wres = pwrite(fd, iov[0].iov_base, wsize, wpos);
				} else {
retry_seek:
					if (lseek(fd, wpos, SEEK_SET) == -1) {
						rc = ErrCode();
						if (rc == EINTR)
							goto retry_seek;
						DPRINTF(("lseek: %s", strerror(rc)));
						return rc;
					}
					wres = writev(fd, iov, n);
				}
#endif
				if (wres != wsize) {
					if (wres < 0) {
						rc = ErrCode();
						if (rc == EINTR)
							goto retry_write;
						DPRINTF(("Write error: %s", strerror(rc)));
					} else {
						rc = EIO; /* TODO: Use which error code? */
						DPUTS("short write, filesystem full?");
					}
					return rc;
				}
#endif /* _WIN32 */
				n = 0;
			}
			if (i > pagecount)
				break;
			wpos = pos;
			wsize = 0;
#ifdef _WIN32
			wdp = dp;
		}
#else
		}
		iov[n].iov_len = size;
		iov[n].iov_base = (char *)dp;
#endif	/* _WIN32 */
		DPRINTF(("committing page %" Yu, pgno));
		next_pos = pos + static_cast<FDS_OFF_T>(size);
		wsize += static_cast<ssize_t>(size);
		n++;
	}
#ifdef FDS_VL32
	if (pgno > txn->mt_last_pgno)
		txn->mt_last_pgno = pgno;
#endif

#ifdef _WIN32
	if (!F_ISSET(env->me_flags, FDS_NOSYNC)) {
		/* Now wait for all the asynchronous/overlapped sync/write-through writes to complete.
		* We start with the last one so that all the others should already be complete and
		* we reduce thread suspend/resuming (in practice, typically about 99.5% of writes are
		* done after the last write is done) */
		rc = 0;
		while (--async_i >= 0) {
			if (ov[async_i].hEvent) {
				DWORD temp_wres;
				if (!GetOverlappedResult(fd, &ov[async_i], &temp_wres, TRUE)) {
					rc = ErrCode(); /* Continue on so that all the event signals are reset */
				}
				(void)temp_wres;
			}
		}
		if (rc) { /* any error on GetOverlappedResult, exit now */
			return rc;
		}
	}
#endif	/* _WIN32 */

	if (!(env->me_flags & FDS_WRITEMAP)) {
		/* Don't free pages when using writemap (can only get here in NOSYNC mode in Windows)
		 * MIPS has cache coherency issues, this is a no-op everywhere else
		 * Note: for any size >= on-chip cache size, entire on-chip cache is
		 * flushed.
		 */
		CACHEFLUSH(env->me_map, txn->mt_next_pgno * env->me_psize, DCACHE);

		for (i = keep; ++i <= pagecount; ) {
			dp = (FDS_page *)dl[i].mptr;
			/* This is a page we skipped above */
			if (!dl[i].mid) {
				dl[++j] = dl[i];
				dl[j].mid = dp->mp_pgno;
				continue;
			}
			dpage_free(env, dp);
		}
	}

done:
	i--;
	txn->mt_dirty_room += i - j;
	dl[0].mid = j;
	return FDS_SUCCESS;
}

// Purpose: Find a page by page number; searches dirty list, spill list, or memory map.
// Public: mc->mc_txn identifies transaction context. *ret receives page pointer. Returns 0 on success.
// Internal: Checks dirty_list first (parent chain for nested txns), then spill_pgs, finally me_map.
//   lvl output indicates where found (0=mmap, >0=dirty list level). Validates pgno bounds.
/** Find the address of the page corresponding to a given page number.
 * Set TxnFlags::Error on failure.
 * @param[in] mc the cursor accessing the page.
 * @param[in] pgno the page number for the page to retrieve.
 * @param[out] ret address of a pointer where the page's address will be stored.
 * @param[out] lvl dirty_list inheritance level of found page. 1=current txn, 0=mapped page.
 * @return 0 on success, non-zero on failure.
 */
int
page_get(FDS_cursor *mc, pgno_t pgno, FDS_page **ret, int *lvl)
{
	FDS_txn *const txn = mc->mc_txn;
	FDS_page *p = nullptr;
	int level = 0;
	bool load_from_map = false;

	if (!(mc->mc_flags & (CursorFlags::OrigRdOnly | CursorFlags::WriteMap))) {
		FDS_txn *tx2 = txn;
		level = 1;
		bool found = false;
		do {
			FDS_ID2L const dl = tx2->mt_u.dirty_list;
			/* Spilled pages were dirtied in this txn and flushed
			 * because the dirty list got full. Bring this page
			 * back in from the map (but don't unspill it here,
			 * leave that unless page_touch happens again).
			 */
			if (tx2->mt_spill_pgs) {
				const FDS_ID pn = pgno << 1;
				unsigned x = midl_search(tx2->mt_spill_pgs, pn);
				if (x <= tx2->mt_spill_pgs[0] && tx2->mt_spill_pgs[x] == pn) {
					load_from_map = true;
					found = true;
					break;
				}
			}
			if (dl[0].mid) {
				const unsigned x = mid2l_search(dl, pgno);
				if (x <= dl[0].mid && dl[x].mid == pgno) {
					p = (FDS_page *)dl[x].mptr;
					found = true;
					break;
				}
			}
			level++;
		} while ((tx2 = tx2->mt_parent) != nullptr);

		/* If found in dirty list (not spilled), return directly */
		if (found && !load_from_map) {
			*ret = p;
			if (lvl)
				*lvl = level;
			return FDS_SUCCESS;
		}
	}

	/* Either not found in dirty lists, or found in spill list (load_from_map) */
	if (!load_from_map && pgno >= txn->mt_next_pgno) {
		DPRINTF(("page %" Yu" not found", pgno));
		txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
		return FDS_PAGE_NOTFOUND;
	}

	if (!load_from_map) {
		level = 0;
	}

	/* Load page from mmap */
#ifdef FDS_VL32
	{
		int rc = rpage_get(txn, pgno, &p);
		if (rc) {
			txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
			return rc;
		}
	}
#else
	{
		FDS_db *const env = txn->mt_env;
		p = (FDS_page *)(env->me_map + env->me_psize * pgno);
	}
#endif

	*ret = p;
	if (lvl)
		*lvl = level;
	return FDS_SUCCESS;
}

// Purpose: Allocate and initialize a new page for B-tree operations.
// Public: Wrapper around page_alloc() that sets page type flags and initializes header. (page_alloc is in freelist.cpp)
// Internal: Sets mp_flags to flags|P_DIRTY, initializes mp_lower/mp_upper for free space tracking.
//   For overflow pages, sets mp_pages count. Updates database page counts.
/** Allocate and initialize new pages for a database.
 * Set TxnFlags::Error on failure.
 * @param[in] mc a cursor on the database being added to.
 * @param[in] flags flags defining what type of page is being allocated.
 * @param[in] num the number of pages to allocate. This is usually 1,
 * unless allocating overflow pages for a large record.
 * @param[out] mp Address of a page, or NULL on failure.
 * @return 0 on success, non-zero on failure.
 */
int
page_new(FDS_cursor *mc, uint32_t flags, int num, FDS_page **mp)
{
	FDS_page *np = nullptr;
	const int rc = page_alloc(mc, num, &np);
	if (rc)
		return rc;
	DPRINTF(("allocated new mpage %" Yu", page size %u",
	    np->mp_pgno, mc->mc_txn->mt_env->me_psize));
	np->mp_flags = static_cast<uint16_t>(flags) | to_uint16(PageFlags::Dirty);
	np->mp_lower = (PAGEHDRSZ-PAGEBASE);
	np->mp_upper = mc->mc_txn->mt_env->me_psize - PAGEBASE;

	if (IS_BRANCH(np))
		mc->mc_db->md_branch_pages++;
	else if (IS_LEAF(np))
		mc->mc_db->md_leaf_pages++;
	else if (IS_OVERFLOW(np)) {
		mc->mc_db->md_overflow_pages += num;
		np->mp_pages = num;
	}
	*mp = np;

	return 0;
}

// Purpose: Complete B-tree traversal from root to leaf page, building cursor stack.
// Public: Called by page_search() after root is loaded. Cursor stack built on success.
// Internal: Binary searches each branch page, descends to child. Touches pages if FDS_PS_MODIFY.
//   FDS_PS_FIRST/LAST optimize for min/max key access. Returns FDS_CORRUPTED if leaf not found.
/** Finish #page_search() / #page_search_lowest().
 *	The cursor is at the root page, set up the rest of it.
 */
int
page_search_root(FDS_cursor *mc, FDS_val *key, int flags)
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
				if (mc->mc_flags & CursorFlags::Initialized) {
					if (mc->mc_ki[mc->mc_top] == i) {
						mc->mc_top = mc->mc_snum++;
						mp = mc->mc_pg[mc->mc_top];
						goto ready;
					}
				}
			}
		} else {
			int exact = 0;
			node = node_search(mc, key, &exact);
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
			const int rc = page_get(mc, NODEPGNO(node), &mp, nullptr);
			if (rc != 0)
				return rc;
		}

		mc->mc_ki[mc->mc_top] = i;
		{
			const int rc = cursor_push(mc, mp);
			if (rc)
				return rc;
		}

ready:
		if (flags & FDS_PS_MODIFY) {
			const int rc = page_touch(mc);
			if (rc != 0)
				return rc;
			mp = mc->mc_pg[mc->mc_top];
		}
	}

	if (!IS_LEAF(mp)) {
		DPRINTF(("internal error, index points to a %02X page!?",
		    mp->mp_flags));
		mc->mc_txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
		return FDS_CORRUPTED;
	}

	DPRINTF(("found leaf page %" Yu" for key [%s]", mp->mp_pgno,
	    key ? DKEY(key) : "null"));
	mc->mc_flags |= CursorFlags::Initialized;
	mc->mc_flags &= ~CursorFlags::Eof;

	return FDS_SUCCESS;
}

// Purpose: Navigate to leftmost leaf under current branch page (for rebalancing operations).
// Public: Cursor must be on a branch page. Updates cursor to point to leftmost leaf.
// Internal: Bypasses NUMKEYS validation since callers know page is underfilled during rebalance.
/** Search for the lowest key under the current branch page.
 * This just bypasses a NUMKEYS check in the current page
 * before calling page_search_root(), because the callers
 * are all in situations where the current page is known to
 * be underfilled.
 */
int
page_search_lowest(FDS_cursor *mc)
{
	FDS_page	*mp = mc->mc_pg[mc->mc_top];
	FDS_node *const node = NODEPTR(mp, 0);

	{
		const int rc = page_get(mc, NODEPGNO(node), &mp, nullptr);
		if (rc != 0)
			return rc;
	}

	mc->mc_ki[mc->mc_top] = 0;
	{
		const int rc = cursor_push(mc, mp);
		if (rc)
			return rc;
	}
	return page_search_root(mc, nullptr, FDS_PS_FIRST);
}

// Purpose: Main entry point for B-tree page search; initializes cursor and finds target leaf.
// Public: Call with cursor, key (or NULL for first/last), and FDS_PS_* flags. Builds cursor stack.
// Internal: Validates txn, refreshes stale DB root from MAIN_TID, loads root page, then calls
//   page_search_root() for traversal. Returns FDS_NOTFOUND for empty tree, FDS_BAD_TXN if blocked.
/** Search for the page a given key should be in.
 * Push it and its parent pages on the cursor stack.
 * @param[in,out] mc the cursor for this operation.
 * @param[in] key the key to search for, or NULL for first/last page.
 * @param[in] flags If FDS_PS_MODIFY is set, visited pages in the DB
 *   are touched (updated with new page numbers).
 *   If FDS_PS_FIRST or FDS_PS_LAST is set, find first or last leaf.
 *   This is used by #cursor_first() and #cursor_last().
 *   If FDS_PS_ROOTONLY set, just fetch root node, no further lookups.
 * @return 0 on success, non-zero on failure.
 */
int
page_search(FDS_cursor *mc, FDS_val *key, int flags)
{
	/* Make sure the txn is still viable, then find the root from
	 * the txn's db table and set it as the root of the cursor's stack.
	 */
	if (mc->mc_txn->mt_flags & static_cast<unsigned>(TxnFlags::Blocked)) {
		DPUTS("transaction may not be used now");
		return FDS_BAD_TXN;
	} else {
		/* Make sure we're using an up-to-date root */
		if (*mc->mc_dbflag & static_cast<unsigned char>(DbStateFlags::Stale)) {
				FDS_cursor mc2;
				if (TXN_DBI_CHANGED(mc->mc_txn, mc->mc_dbi))
					return FDS_BAD_DBI;
				cursor_init(&mc2, mc->mc_txn, MAIN_TID, nullptr);
				const int searchRc = page_search(&mc2, &mc->mc_dbx->md_name, 0);
				if (searchRc)
					return searchRc;
				{
					FDS_val data;
					int exact = 0;
					FDS_node *const leaf = node_search(&mc2,
						&mc->mc_dbx->md_name, &exact);
					if (!exact)
						return FDS_BAD_DBI;
					if (nodeIsDupData(leaf) || !nodeIsSubData(leaf))
						return FDS_INCOMPATIBLE; /* not a named DB */
					const int readRc = node_read(&mc2, leaf, &data);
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
				*mc->mc_dbflag &= ~static_cast<unsigned char>(DbStateFlags::Stale);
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
			const int getRc = page_get(mc, root, &mc->mc_pg[0], nullptr);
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
			const int touchRc = page_touch(mc);
			if (touchRc)
				return touchRc;
		}

		if (flags & FDS_PS_ROOTONLY)
			return FDS_SUCCESS;

		return page_search_root(mc, key, flags);
	}
}

} // namespace fds::internal
