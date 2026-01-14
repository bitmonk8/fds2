/** @file mdb_core.cpp
 *	@brief Lightning memory-mapped database library - Core functions
 *
 *	A Btree-based database management library modeled loosely on the
 *	BerkeleyDB API, but much simplified.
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
 *
 * This code is derived from btree.c written by Martin Hedenfalk.
 *
 * Copyright (c) 2009, 2010 Martin Hedenfalk <martin@bzero.se>
 *
 * Permission to use, copy, modify, and distribute this software for any
 * purpose with or without fee is hereby granted, provided that the above
 * copyright notice and this permission notice appear in all copies.
 *
 * THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
 * WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
 * MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
 * ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
 * WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
 * ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
 * OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
 */
#include "internal.h"
#include "platform.h"
#include "util.h"
#include "lock.h"
#include "meta.h"
#include "freelist.h"
#include "page.h"
#include "node.h"
#include "btree.h"
#include "txn.h"

#include "cursor.h"
#include "env.h"
#include "dbi.h"
#include "scope_exit.h"
/* Page-related definitions (PageFlags, FDS_page, etc.) now in mdb_page.h */
/* Transaction-related definitions (FDS_txn, FDS_ntxn, etc.) now in mdb_txn.h */

/* FDS_metabuf union now in mdb_env.h */

/* FDS_dbx struct now in mdb_txn.h */
/* DbStateFlags enum now in mdb_txn.h */
/* TxnFlags enum now in mdb_txn.h */
/* FDS_txn struct now in mdb_txn.h */
/* CURSOR_STACK constant now in mdb_txn.h */
/* FDS_xcursor forward declaration now in mdb_txn.h */

/* CursorFlags enum, FDS_cursor struct, cursor macros now in mdb_cursor.h */

/* FDS_xcursor struct and macros now in mdb_xcursor.h */
#include "xcursor.h"

// Bring internal namespace types into scope for implementation.
// Types like pgno_t, txnid_t, FDS_page, FDS_node, etc. are defined in
// fds::internal namespace. Public API functions (fds_cmp, fds_get, fds_put,
// fds_del, etc.) remain at global scope as they are part of the public interface.
using namespace fds::internal;

namespace fds::internal {

/* FDS_pgstate struct now in mdb_txn.h */

/* FDS_db struct now in mdb_env.h */

/* FDS_ntxn struct now in mdb_txn.h */

	/** max number of pages to commit in one writev() call */
#define FDS_COMMIT_PAGES	 64
#if defined(IOV_MAX) && IOV_MAX < FDS_COMMIT_PAGES
#undef FDS_COMMIT_PAGES
#define FDS_COMMIT_PAGES	IOV_MAX
#endif

	/** max bytes to write in one call */
#define MAX_WRITE		(0x40000000U >> (int)(sizeof(ssize_t) == 4))

/* TXN_DBI_EXIST and TXN_DBI_CHANGED macros now in mdb_txn.h */

/* fds_page_alloc declared in mdb_freelist.h */
/* fds_page_new now declared in mdb_page.h */
/* fds_page_touch now declared in mdb_page.h */

/* FDS_END_* constants and enum now in mdb_txn.h */
/* fds_txn_end declared in mdb_txn.h */

/* fds_page_get now declared in mdb_page.h */
/* fds_page_search_root now declared in mdb_page.h */
/* FDS_PS_* macros now in mdb_page.h */
/* fds_page_search now declared in mdb_page.h */
/* fds_page_merge now declared in mdb_page.h */
/* FDS_SPLIT_REPLACE now in mdb_page.h */
/* fds_page_split now declared in mdb_page.h */

/* fds_db_write_meta now in mdb_env.cpp */
/* fds_db_open2, fds_db_open, fds_db_close0, fds_db_close now in mdb_env.cpp */

/* Node function declarations are in mdb_node.h */

/* fds_rebalance now declared in mdb_btree.h */

/* cursor function declarations now in mdb_cursor.h */

/* fds_del0, fds_table_drop0, fds_default_cmp now in mdb_dbi.cpp */
/* fds_cursor_init now declared in mdb_page.h */
/* fds_xcursor_init0/1/2 now declared in mdb_xcursor.h */
/* fds_reader_check0 now in mdb_env.cpp */

/* Comparison functions are in mdb_util.h/cpp */

/* Windows security globals (fds_null_sd, fds_all_sa, fds_sec_inited) now in mdb_env.cpp */

/* fds_version() now in mdb_env.cpp */

/* Error strings and fds_strerror() are in mdb_util.cpp */

/* Assert macros are in mdb_util.h */
/* fds_assert_fail() now in mdb_env.cpp */

/* Debug functions (fds_dbg_pgno, fds_dkey, fds_dval, fds_leafnode_type, fds_page_list) now in mdb_env.cpp */
/* fds_audit() now in mdb_env.cpp */

} // namespace fds::internal

// Purpose: Compare two key values using the database's configured key comparison function.
// Public: Returns <0 if a<b, 0 if a==b, >0 if a>b. Uses custom comparator set via fds_set_compare() or default.
// Internal: Direct delegation to md_cmp stored in mt_dbxs. No validation - caller must ensure valid dbi.
int
fds_cmp(FDS_txn *txn, FDS_tid dbi, const FDS_val *a, const FDS_val *b)
{
	return txn->mt_dbxs[dbi].md_cmp(a, b);
}

// Purpose: Compare two data values using the database's configured data comparison function.
// Public: Returns <0 if a<b, 0 if a==b, >0 if a>b. Database must have FDS_DUPSORT flag. Uses custom comparator
//   set via fds_set_dupsort() or default lexicographic.
// Internal: Special handling for FDS_INTEGERDUP: switches to fds_cmp_clong when data size equals fds_size_t
//   to handle platform-specific integer sizes correctly. NEED_CMP_CLONG macro determines when switch needed.
int
fds_dcmp(FDS_txn *txn, FDS_tid dbi, const FDS_val *a, const FDS_val *b)
{
	FDS_cmp_func *dcmp = txn->mt_dbxs[dbi].md_dcmp;
	if (NEED_CMP_CLONG(dcmp, a->mv_size))
		dcmp = fds_cmp_clong;
	return dcmp(a, b);
}

namespace fds::internal {

// Purpose: Allocate memory buffer for page(s); reuses cached single pages from me_dpages.
// Public: Returns page-sized memory. For num=1, may return cached page. num>1 for overflow.
// Internal: Initializes memory unless FDS_NOMEMINIT. Sets FDS_TXN_ERROR on malloc failure.
/** Allocate memory for a page.
 * Re-use old malloc'd pages first for singletons, otherwise just malloc.
 * Set #FDS_TXN_ERROR on failure.
 */
FDS_page *
fds_page_malloc(FDS_txn *txn, unsigned num)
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
		txn->mt_flags |= FDS_TXN_ERROR;
	}
	return ret;
}
// Purpose: Return single-page memory to the cached page pool for reuse.
// Public: Only for single pages; overflow pages use fds_dpage_free() instead.
// Internal: Links page into me_dpages list via mp_next pointer.
/** Free a single page.
 * Saves single pages to a list, for future reuse.
 * (This is not used for multi-page overflow pages.)
 */
void
fds_page_free(FDS_db *env, FDS_page *mp)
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
fds_dpage_free(FDS_db *env, FDS_page *dp)
{
	if (!IS_OVERFLOW(dp) || dp->mp_pages == 1) {
		fds_page_free(env, dp);
	} else {
		/* large pages just get freed directly */
		VGMEMP_FREE(env, dp);
		free(dp);
	}
}

// Purpose: Free all pages in transaction's dirty list during abort or cleanup.
// Public: Called by fds_txn_abort() and after commit. Resets dirty list to empty.
// Internal: Iterates dirty_list, calling fds_dpage_free() for each entry.
/**	Return all dirty pages to dpage list */
void
fds_dlist_free(FDS_txn *txn)
{
	FDS_db *const env = txn->mt_env;
	const FDS_ID2L dl = txn->mt_u.dirty_list;
	const unsigned n = (unsigned)dl[0].mid;

	for (unsigned i = 1; i <= n; i++) {
		fds_dpage_free(env, (FDS_page *)dl[i].mptr);
	}
	dl[0].mid = 0;
}

#ifdef FDS_VL32
void
fds_page_unref(FDS_txn *txn, FDS_page *mp)
{
	const FDS_ID3L tl = txn->mt_rpages;
	if (mp->mp_flags & (P_SUBP|P_DIRTY))
		return;
	const unsigned rem = mp->mp_pgno & (FDS_RPAGE_CHUNK-1);
	const pgno_t pgno = mp->mp_pgno ^ rem;
	unsigned x = fds_mid3l_search(tl, pgno);
	if (x != tl[0].mid && tl[x+1].mid == mp->mp_pgno)
		x++;
	if (tl[x].mref)
		tl[x].mref--;
}
#endif /* FDS_VL32 */
/* FDS_CURSOR_UNREF macro now in mdb_cursor.h */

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
fds_page_loose(FDS_cursor *mc, FDS_page *mp)
{
	int loose = 0;
	const pgno_t pgno = mp->mp_pgno;
	FDS_txn *const txn = mc->mc_txn;

	if ((mp->mp_flags & P_DIRTY) && mc->mc_dbi != FREE_TID) {
		if (txn->mt_parent) {
			FDS_ID2 *const dl = txn->mt_u.dirty_list;
			/* If txn has a parent, make sure the page is in our
			 * dirty list.
			 */
			if (dl[0].mid) {
				const unsigned x = fds_mid2l_search(dl, pgno);
				if (x <= dl[0].mid && dl[x].mid == pgno) {
					if (mp != dl[x].mptr) { /* bad cursor? */
						mc->mc_flags &= ~(C_INITIALIZED|C_EOF);
						txn->mt_flags |= FDS_TXN_ERROR;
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
		mp->mp_flags |= P_LOOSE;
	} else {
		const int rc = fds_midl_append(&txn->mt_free_pgs, pgno);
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
 * @param[in] all No shortcuts. Needed except after a full #fds_page_flush().
 * @return 0 on success, non-zero on failure.
 */
int
fds_pages_xkeep(FDS_cursor *mc, unsigned pflags, int all)
{
	enum { Mask = P_SUBP|P_DIRTY|P_LOOSE|P_KEEP };
	FDS_txn *const txn = mc->mc_txn;
	FDS_cursor *const m0 = mc;
	int rc = FDS_SUCCESS;

	/* Mark pages seen by cursors: First m0, then tracked cursors */
	bool done_marking = false;
	for (unsigned i = txn->mt_numdbs; !done_marking; ) {
		if (mc->mc_flags & C_INITIALIZED) {
			FDS_xcursor* mx = nullptr;
			for (FDS_cursor* m3 = mc;; m3 = &mx->mx_cursor) {
				FDS_page* mp = nullptr;
				unsigned j = 0;
				for (; j < m3->mc_snum; j++) {
					mp = m3->mc_pg[j];
					if ((mp->mp_flags & Mask) == pflags)
						mp->mp_flags ^= P_KEEP;
				}
				mx = m3->mc_xcursor;
				/* Proceed to mx if it is at a sub-database */
				if (!(mx && (mx->mx_cursor.mc_flags & C_INITIALIZED)))
					break;
				if (!(mp && (mp->mp_flags & P_LEAF)))
					break;
				FDS_node *const leaf = NODEPTR(mp, m3->mc_ki[j-1]);
				if (!(leaf->mn_flags & F_SUBDATA))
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
			if (txn->mt_dbflags[i] & DB_DIRTY) {
				const pgno_t pgno = txn->mt_dbs[i].md_root;
				if (pgno == P_INVALID)
					continue;
				FDS_page* dp = nullptr;
				int level = 0;
				if ((rc = fds_page_get(m0, pgno, &dp, &level)) != FDS_SUCCESS)
					break;
				if ((dp->mp_flags & Mask) == pflags && level <= 1)
					dp->mp_flags ^= P_KEEP;
			}
		}
	}

	return rc;
}

/* fds_page_flush forward declaration now in mdb_page.h */

// Purpose: Write dirty pages to disk to prevent FDS_TXN_FULL errors during large transactions.
// Public: Called automatically before operations that may need space. Returns 0 on success.
// Internal: Estimates needed space, spills 1/8th of dirty pages (empirically optimal tradeoff).
//   Skips pages in use by cursors (P_KEEP), root pages, and pages already spilled in parent txn.
//   Marks txn with FDS_TXN_SPILLS flag on success, FDS_TXN_ERROR on failure.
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
 * going thru all of the work of #fds_page_touch(). Such references are
 * handled by #fds_page_unspill().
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
fds_page_spill(FDS_cursor *m0, FDS_val *key, FDS_val *data)
{
	FDS_txn *const txn = m0->mc_txn;

	if (m0->mc_flags & C_SUB)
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
		txn->mt_spill_pgs = fds_midl_alloc(FDS_IDL_UM_MAX);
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
		txn->mt_flags |= rc ? FDS_TXN_ERROR : FDS_TXN_SPILLS;
	});

	/* Preserve pages which may soon be dirtied again */
	rc = fds_pages_xkeep(m0, P_DIRTY, 1);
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
		if (dp->mp_flags & (P_LOOSE|P_KEEP))
			continue;
		/* Can't spill twice, make sure it's not already in a parent's
		 * spill list.
		 */
		if (txn->mt_parent) {
			FDS_txn* tx2 = nullptr;
			for (tx2 = txn->mt_parent; tx2; tx2 = tx2->mt_parent) {
				if (tx2->mt_spill_pgs) {
					const unsigned int searchIdx = fds_midl_search(tx2->mt_spill_pgs, pn);
					if (searchIdx <= tx2->mt_spill_pgs[0] && tx2->mt_spill_pgs[searchIdx] == pn) {
						dp->mp_flags |= P_KEEP;
						break;
					}
				}
			}
			if (tx2)
				continue;
		}
		rc = fds_midl_append(&txn->mt_spill_pgs, pn);
		if (rc)
			return rc;
		need--;
	}
	fds_midl_sort(txn->mt_spill_pgs);

	/* Flush the spilled part of dirty list */
	rc = fds_page_flush(txn, static_cast<int>(i));
	if (rc != FDS_SUCCESS)
		return rc;

	/* Reset any dirty pages we kept that page_flush didn't see */
	rc = fds_pages_xkeep(m0, P_DIRTY|P_KEEP, static_cast<int>(i));
	return rc;
}

// Purpose: Scan reader table to find minimum active transaction ID for page recycling.
// Public: Returns oldest txnid still in use. Pages freed before this can be reused.
// Internal: Iterates mti_readers[], checking mr_pid != 0 for active readers.
/** Find oldest txnid still referenced. Expects txn->mt_txnid > 0. */
txnid_t
fds_find_oldest(FDS_txn *txn)
{
	txnid_t oldest = txn->mt_txnid - 1;
	if (txn->mt_env->me_txns) {
		FDS_reader *const r = txn->mt_env->me_txns->mti_readers;
		for (unsigned i = txn->mt_env->me_txns->mti_numreaders; i-- > 0; ) {
			if (r[i].mr_pid) {
				const txnid_t mr = r[i].mr_txnid;
				if (oldest > mr)
					oldest = mr;
			}
		}
	}
	return oldest;
}

// Purpose: Register a page in the transaction's dirty list for commit-time write.
// Public: Called after CoW copy or new allocation. Page must not already be in list.
// Internal: Uses sorted insert on Windows, append with writemap. Decrements dirty_room.
/** Add a page to the txn's dirty list */
void
fds_page_dirty(FDS_txn *txn, FDS_page *mp)
{
	int (*insert)(FDS_ID2L, FDS_ID2 *);
#ifdef _WIN32	/* With Windows we always write dirty pages with WriteFile,
				 * so we always want them ordered */
	insert = fds_mid2l_insert;
#else			/* but otherwise with writemaps, we just use msync, we
				 * don't need the ordering and just append */
	if (txn->mt_flags & FDS_TXN_WRITEMAP)
		insert = fds_mid2l_append;
	else
		insert = fds_mid2l_insert;
#endif
	FDS_ID2 mid;
	mid.mid = mp->mp_pgno;
	mid.mptr = mp;
	const int rc = insert(txn->mt_u.dirty_list, &mid);
	fds_tassert(txn, rc == 0);
	txn->mt_dirty_room--;
}

// Purpose: Allocate page(s) from freelist or extend database file. Core page allocation.
// Public: Cursor identifies txn. Returns contiguous pages in *mp. num > 1 for overflow.
// Internal: Priority: loose pages > me_pghead > freeDB scan > mt_next_pgno extension.
//   Maintains me_pglast cursor. FDS_TXN_FULL if dirty_room exhausted. FDS_MAP_FULL if file at limit.
/** Allocate page numbers and memory for writing.  Maintain me_pglast,
 * me_pghead and mt_next_pgno.  Set #FDS_TXN_ERROR on failure.
 *
 * If there are free pages available from older transactions, they
 * are re-used first. Otherwise allocate a new page at mt_next_pgno.
 * Do not modify the freedB, just merge freeDB records into me_pghead[]
 * and move me_pglast to say which records were consumed.  Only this
 * function can create me_pghead and move me_pglast/mt_next_pgno.
 * When #FDS_DEVEL & 2, it is not affected by #fds_freelist_save(): it
 * then uses the transaction's original snapshot of the freeDB.
 * @param[in] mc cursor A cursor handle identifying the transaction and
 *	database for which we are allocating.
 * @param[in] num the number of pages to allocate.
 * @param[out] mp Address of the allocated page(s). Requests for multiple pages
 *  will always be satisfied by a single contiguous chunk of memory.
 * @return 0 on success, non-zero on failure.
 */
int
fds_page_alloc(FDS_cursor* mc, int num, FDS_page** mp)
{
#ifdef FDS_PARANOID	/* Seems like we can ignore this now */
	/* Get at most <Max_retries> more freeDB records once me_pghead
	 * has enough pages.  If not enough, use new pages from the map.
	 * If <Paranoid> and mc is updating the freeDB, only get new
	 * records if me_pghead is empty. Then the freelist cannot play
	 * catch-up with itself by growing while trying to save it.
	 */
	enum { Paranoid = 1, Max_retries = 500 };
#else
	enum { Paranoid = 0, Max_retries = INT_MAX /*infinite*/ };
#endif

	FDS_txn* const txn = mc->mc_txn;
	FDS_db* const env = txn->mt_env;

	/* RAII guard: set TXN_ERROR flag on any early return (released on success) */
	auto error_guard = make_scope_exit([txn]{
		txn->mt_flags |= FDS_TXN_ERROR;
	});

	int retry = num * 60;
	pgno_t* mop = env->me_pghead;
	unsigned mop_len = mop ? static_cast<unsigned>(mop[0]) : 0;
	const unsigned n2 = num - 1;

	/* If there are any loose pages, just use them */
	if (num == 1 && txn->mt_loose_pgs) {
		FDS_page* const loosePage = txn->mt_loose_pgs;
		txn->mt_loose_pgs = NEXT_LOOSE_PAGE(loosePage);
		txn->mt_loose_count--;
		DPRINTF(("db %d use loose page %" Yu, DDBI(mc), loosePage->mp_pgno));
		*mp = loosePage;
		error_guard.release();
		return FDS_SUCCESS;
	}

	*mp = nullptr;

	/* If our dirty list is already full, we can't do anything */
	if (txn->mt_dirty_room == 0) {
		return FDS_TXN_FULL;
	}

	/* Track whether we found pages in freelist */
	bool found_in_freelist = false;
	unsigned freelist_index = 0;
	pgno_t alloc_pgno = 0;

	/* Variables for loop (declared before first use) */
	txnid_t oldest = 0;
	bool found_old = false;
	txnid_t last = env->me_pglast;
	FDS_cursor m2;

	for (FDS_cursor_op op = FDS_FIRST;; op = FDS_NEXT) {
		FDS_val key, data;

		/* Seek a big enough contiguous page range. Prefer
		 * pages at the tail, just truncating the list.
		 */
		if (mop_len > n2) {
			unsigned i = mop_len;
			do {
				pgno_t pgno = mop[i];
				if (mop[i - n2] == pgno + n2) {
					found_in_freelist = true;
					freelist_index = i;
					alloc_pgno = pgno;
					break;
				}
			} while (--i > n2);

			if (found_in_freelist)
				break;

			if (--retry < 0)
				break;
		}

		if (op == FDS_FIRST) {	/* 1st iteration */
			/* Prepare to fetch more and coalesce */
			oldest = env->me_pgoldest;
			fds_cursor_init(&m2, txn, FREE_TID, nullptr);
#if (FDS_DEVEL) & 2	/* "& 2" so FDS_DEVEL=1 won't hide bugs breaking freeDB */
			/* Use original snapshot. TODO: Should need less care in code
			 * which modifies the database. Maybe we can delete some code?
			 */
			m2.mc_flags |= C_ORIG_RDONLY;
			m2.mc_db = &env->me_metas[(txn->mt_txnid-1) & 1]->mm_dbs[FREE_TID];
			m2.mc_dbflag = (unsigned char *)""; /* probably unnecessary */
#endif
			if (last) {
				op = FDS_SET_RANGE;
				key.mv_data = &last; /* will look up last+1 */
				key.mv_size = sizeof(last);
			}
			if (Paranoid && mc->mc_dbi == FREE_TID)
				retry = -1;
		}
		if (Paranoid && retry < 0 && mop_len)
			break;

		last++;
		/* Do not fetch more if the record will be too recent */
		if (oldest <= last) {
			if (!found_old) {
				oldest = fds_find_oldest(txn);
				env->me_pgoldest = oldest;
				found_old = true;
			}
			if (oldest <= last)
				break;
		}
		const int cursorRc = fds_cursor_get(&m2, &key, nullptr, op);
		if (cursorRc) {
			if (cursorRc == FDS_NOTFOUND)
				break;
			return cursorRc;
		}
		last = *static_cast<txnid_t*>(key.mv_data);
		if (oldest <= last) {
			if (!found_old) {
				oldest = fds_find_oldest(txn);
				env->me_pgoldest = oldest;
				found_old = true;
			}
			if (oldest <= last)
				break;
		}
		FDS_page* const cursorPage = m2.mc_pg[m2.mc_top];
		FDS_node* const leaf = NODEPTR(cursorPage, m2.mc_ki[m2.mc_top]);
		const int readRc = fds_node_read(&m2, leaf, &data);
		if (readRc != FDS_SUCCESS) {
			return readRc;
		}

		pgno_t* const idl = static_cast<FDS_ID*>(data.mv_data);
		const unsigned idlCount = static_cast<unsigned>(idl[0]);
		if (!mop) {
			env->me_pghead = fds_midl_alloc(static_cast<int>(idlCount));
			if (!env->me_pghead) {
				return ENOMEM;
			}
			mop = env->me_pghead;
		} else {
			const int needRc = fds_midl_need(&env->me_pghead, idlCount);
			if (needRc != 0) {
				return needRc;
			}
			mop = env->me_pghead;
		}
		env->me_pglast = last;
#if (FDS_DEBUG) > 1
		DPRINTF(("IDL read txn %" Yu" root %" Yu" num %u",
			last, txn->mt_dbs[FREE_TID].md_root, idlCount));
		for (unsigned debugJ = idlCount; debugJ; debugJ--)
			DPRINTF(("IDL %" Yu, idl[debugJ]));
#endif
		/* Merge in descending sorted order */
		fds_midl_xmerge(mop, idl);
		mop_len = static_cast<unsigned>(mop[0]);
	}

	/* If not found in freelist, allocate from end of database */
	if (!found_in_freelist) {
		alloc_pgno = txn->mt_next_pgno;
		if (alloc_pgno + num >= env->me_maxpg) {
			DPUTS("DB size maxed out");
			return FDS_MAP_FULL;
		}
#if defined(_WIN32) && !defined(FDS_VL32)
		if (!(env->me_flags & FDS_RDONLY)) {
			void* p = reinterpret_cast<FDS_page*>(env->me_map + env->me_psize * alloc_pgno);
			p = VirtualAlloc(p, env->me_psize * num, MEM_COMMIT,
				(env->me_flags & FDS_WRITEMAP) ? PAGE_READWRITE : PAGE_READONLY);
			if (!p) {
				DPUTS("VirtualAlloc failed");
				return ErrCode();
			}
		}
#endif
	}

	FDS_page* np = nullptr;
	if (env->me_flags & FDS_WRITEMAP) {
		np = reinterpret_cast<FDS_page*>(env->me_map + env->me_psize * alloc_pgno);
	} else {
		np = fds_page_malloc(txn, num);
		if (!np) {
			return ENOMEM;
		}
	}
	if (found_in_freelist) {
		mop[0] = mop_len -= num;
		/* Move any stragglers down */
		for (unsigned j = freelist_index - num; j < mop_len; )
			mop[++j] = mop[++freelist_index];
	} else {
		txn->mt_next_pgno = alloc_pgno + num;
	}
	np->mp_pgno = alloc_pgno;
	fds_page_dirty(txn, np);
	*mp = np;

	error_guard.release();
	return FDS_SUCCESS;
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
fds_page_copy(FDS_page *dst, FDS_page *src, unsigned int psize)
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
fds_page_unspill(FDS_txn *txn, FDS_page *mp, FDS_page **ret)
{
	FDS_db *const env = txn->mt_env;
	const pgno_t pgno = mp->mp_pgno;
	const pgno_t pn = pgno << 1;

	for (const FDS_txn *tx2 = txn; tx2; tx2 = tx2->mt_parent) {
		if (!tx2->mt_spill_pgs)
			continue;
		const unsigned x = fds_midl_search(tx2->mt_spill_pgs, pn);
		if (x <= tx2->mt_spill_pgs[0] && tx2->mt_spill_pgs[x] == pn) {
			if (txn->mt_dirty_room == 0)
				return FDS_TXN_FULL;
			const int num = IS_OVERFLOW(mp) ? static_cast<int>(mp->mp_pages) : 1;
			FDS_page *np = nullptr;
			if (env->me_flags & FDS_WRITEMAP) {
				np = mp;
			} else {
				np = fds_page_malloc(txn, num);
				if (!np)
					return ENOMEM;
				if (num > 1)
					memcpy(np, mp, num * env->me_psize);
				else
					fds_page_copy(np, mp, env->me_psize);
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

			fds_page_dirty(txn, np);
			np->mp_flags |= P_DIRTY;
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
 * Set #FDS_TXN_ERROR on failure.
 * @param[in] mc cursor pointing to the page to be touched
 * @return 0 on success, non-zero on failure.
 */
int
fds_page_touch(FDS_cursor *mc)
{
	FDS_page *const mp = mc->mc_pg[mc->mc_top];
	FDS_txn *const txn = mc->mc_txn;
	FDS_page *np = nullptr;
	pgno_t pgno = 0;
	int rc = 0;
	FDS_cursor *m2 = nullptr;

	if (!F_ISSET(MP_FLAGS(mp), P_DIRTY)) {
		if (txn->mt_flags & FDS_TXN_SPILLS) {
			rc = fds_page_unspill(txn, mp, &np);
			if (rc)
				goto fail;
			if (np)
				goto done;
		}
		if ((rc = fds_midl_need(&txn->mt_free_pgs, 1)) ||
			(rc = fds_page_alloc(mc, 1, &np)))
			goto fail;
		pgno = np->mp_pgno;
		DPRINTF(("touched db %d page %" Yu" -> %" Yu, DDBI(mc),
			mp->mp_pgno, pgno));
		fds_cassert(mc, mp->mp_pgno != pgno);
		fds_midl_xappend(txn->mt_free_pgs, mp->mp_pgno);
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
			const unsigned x = fds_mid2l_search(dl, pgno);
			if (x <= dl[0].mid && dl[x].mid == pgno) {
				if (mp != dl[x].mptr) { /* bad cursor? */
					mc->mc_flags &= ~(C_INITIALIZED|C_EOF);
					txn->mt_flags |= FDS_TXN_ERROR;
					return FDS_PROBLEM;
				}
				return 0;
			}
		}
		fds_cassert(mc, dl[0].mid < FDS_IDL_UM_MAX);
		/* No - copy it */
		np = fds_page_malloc(txn, 1);
		if (!np)
			return ENOMEM;
		FDS_ID2 mid;
		mid.mid = pgno;
		mid.mptr = np;
		const int insertRc = fds_mid2l_insert(dl, &mid);
		fds_cassert(mc, insertRc == 0);
	} else {
		return 0;
	}

	fds_page_copy(np, mp, txn->mt_env->me_psize);
	np->mp_pgno = pgno;
	np->mp_flags |= P_DIRTY;

done:
	/* Adjust cursors pointing to mp */
	mc->mc_pg[mc->mc_top] = np;
	m2 = txn->mt_cursors[mc->mc_dbi];
	if (mc->mc_flags & C_SUB) {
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
	txn->mt_flags |= FDS_TXN_ERROR;
	return rc;
}

/* fds_db_sync0 now in mdb_env.cpp */
/* fds_db_sync now in mdb_env.cpp */

/* fds_cursor_shadow now in mdb_txn.cpp */
/* fds_cursors_close now in mdb_txn.cpp */

/* Pidlock_op enum and fds_reader_pid() now in mdb_env.h/cpp */

/* fds_txn_renew0 now in mdb_txn.cpp */
/* fds_txn_renew now in mdb_txn.cpp */
/* fds_txn_begin now in mdb_txn.cpp */
/* fds_txn_db now in mdb_txn.cpp */
/* fds_txn_id now in mdb_txn.cpp */
/* fds_dbis_update now in mdb_txn.cpp */
/* fds_txn_end now in mdb_txn.cpp */
/* fds_txn_reset now in mdb_txn.cpp */
/* fds_txn_abort_inner now in mdb_txn.cpp */
/* fds_txn_abort now in mdb_txn.cpp */

// Purpose: Persist transaction's freed pages to the freeDB during commit.
// Public: Called by fds_txn_commit(). Must complete before meta page update.
// Internal: Iterates until stable (writing may require page allocation which changes freelist).
//   Handles loose pages, mt_free_pgs, and me_pghead. Deletes consumed freeDB records.
/** Save the freelist as of this transaction to the freeDB.
 * This changes the freelist. Keep trying until it stabilizes.
 *
 * When (FDS_DEVEL) & 2, the changes do not affect #fds_page_alloc(),
 * it then uses the transaction's original snapshot of the freeDB.
 */
int
fds_freelist_save(FDS_txn *txn)
{
	/* env->me_pghead[] can grow and shrink during this call.
	 * env->me_pglast and txn->mt_free_pgs[] can only grow.
	 * Page numbers cannot disappear from txn->mt_free_pgs[].
	 */
	FDS_cursor mc;
	FDS_db *const env = txn->mt_env;
	int rc;
	const int maxfree_1pg = env->me_maxfree_1pg;
	int more = 1;
	txnid_t pglast = 0, head_id = 0;
	pgno_t freecnt = 0, *mop;
	ssize_t head_room = 0, total_room = 0, mop_len;

	fds_cursor_init(&mc, txn, FREE_TID, nullptr);

	if (env->me_pghead) {
		/* Make sure first page of freeDB is touched and on freelist */
		rc = fds_page_search(&mc, nullptr, FDS_PS_FIRST|FDS_PS_MODIFY);
		if (rc && rc != FDS_NOTFOUND)
			return rc;
	}

	if (!env->me_pghead && txn->mt_loose_pgs) {
		/* Put loose page numbers in mt_free_pgs, since
		 * we may be unable to return them to me_pghead.
		 */
		FDS_page *mp = txn->mt_loose_pgs;
		FDS_ID2 *const dl = txn->mt_u.dirty_list;
		unsigned x;
		if ((rc = fds_midl_need(&txn->mt_free_pgs, txn->mt_loose_count)) != 0)
			return rc;
		for (; mp; mp = NEXT_LOOSE_PAGE(mp)) {
			fds_midl_xappend(txn->mt_free_pgs, mp->mp_pgno);
			/* must also remove from dirty list */
			if (txn->mt_flags & FDS_TXN_WRITEMAP) {
				for (x=1; x<=dl[0].mid; x++)
					if (dl[x].mid == mp->mp_pgno)
						break;
				fds_tassert(txn, x <= dl[0].mid);
			} else {
				x = fds_mid2l_search(dl, mp->mp_pgno);
				fds_tassert(txn, dl[x].mid == mp->mp_pgno);
				fds_dpage_free(env, mp);
			}
			dl[x].mptr = nullptr;
		}
		{
			/* squash freed slots out of the dirty list */
			unsigned y = 1;
			for (; dl[y].mptr && y <= dl[0].mid; y++);
			if (y <= dl[0].mid) {
				for(x=y, y++;;) {
					while (!dl[y].mptr && y <= dl[0].mid) y++;
					if (y > dl[0].mid) break;
					dl[x++] = dl[y++];
				}
				dl[0].mid = x-1;
			} else {
				/* all slots freed */
				dl[0].mid = 0;
			}
		}
		txn->mt_loose_pgs = nullptr;
		txn->mt_loose_count = 0;
	}

	/* FDS_RESERVE cancels meminit in ovpage malloc (when no WRITEMAP) */
	const ssize_t clean_limit = (env->me_flags & (FDS_NOMEMINIT|FDS_WRITEMAP))
		? SSIZE_MAX : maxfree_1pg;

	for (;;) {
		/* Come back here after each Put() in case freelist changed */
		FDS_val key, data;
		pgno_t *pgs;
		ssize_t j;

		/* If using records from freeDB which we have not yet
		 * deleted, delete them and any we reserved for me_pghead.
		 */
		while (pglast < env->me_pglast) {
			rc = fds_cursor_first(&mc, &key, nullptr);
			if (rc)
				return rc;
			pglast = head_id = *(txnid_t *)key.mv_data;
			total_room = head_room = 0;
			fds_tassert(txn, pglast <= env->me_pglast);
			rc = fds_cursor_del_inner(&mc, 0);
			if (rc)
				return rc;
		}

		/* Save the IDL of pages freed by this txn, to a single record */
		if (freecnt < txn->mt_free_pgs[0]) {
			if (!freecnt) {
				/* Make sure last page of freeDB is touched and on freelist */
				rc = fds_page_search(&mc, nullptr, FDS_PS_LAST|FDS_PS_MODIFY);
				if (rc && rc != FDS_NOTFOUND)
					return rc;
			}
			pgno_t *free_pgs = txn->mt_free_pgs;
			/* Write to last page of freeDB */
			key.mv_size = sizeof(txn->mt_txnid);
			key.mv_data = &txn->mt_txnid;
			do {
				freecnt = free_pgs[0];
				data.mv_size = FDS_IDL_SIZEOF(free_pgs);
				rc = fds_cursor_put_inner(&mc, &key, &data, FDS_RESERVE);
				if (rc)
					return rc;
				/* Retry if mt_free_pgs[] grew during the Put() */
				free_pgs = txn->mt_free_pgs;
			} while (freecnt < free_pgs[0]);
			fds_midl_sort(free_pgs);
			memcpy(data.mv_data, free_pgs, data.mv_size);
#if (FDS_DEBUG) > 1
			{
				unsigned int i = free_pgs[0];
				DPRINTF(("IDL write txn %" Yu" root %" Yu" num %u",
					txn->mt_txnid, txn->mt_dbs[FREE_TID].md_root, i));
				for (; i; i--)
					DPRINTF(("IDL %" Yu, free_pgs[i]));
			}
#endif
			continue;
		}

		mop = env->me_pghead;
		mop_len = static_cast<ssize_t>(mop ? mop[0] : 0) + txn->mt_loose_count;

		/* Reserve records for me_pghead[]. Split it if multi-page,
		 * to avoid searching freeDB for a page range. Use keys in
		 * range [1,me_pglast]: Smaller than txnid of oldest reader.
		 */
		if (total_room >= mop_len) {
			if (total_room == mop_len || --more < 0)
				break;
		} else if (head_room >= maxfree_1pg && head_id > 1) {
			/* Keep current record (overflow page), add a new one */
			head_id--;
			head_room = 0;
		}
		/* (Re)write {key = head_id, IDL length = head_room} */
		total_room -= head_room;
		head_room = mop_len - total_room;
		if (head_room > maxfree_1pg && head_id > 1) {
			/* Overflow multi-page for part of me_pghead */
			head_room /= static_cast<ssize_t>(head_id); /* amortize page sizes */
			head_room += maxfree_1pg - head_room % (maxfree_1pg + 1);
		} else if (head_room < 0) {
			/* Rare case, not bothering to delete this record */
			head_room = 0;
		}
		key.mv_size = sizeof(head_id);
		key.mv_data = &head_id;
		data.mv_size = (head_room + 1) * sizeof(pgno_t);
		rc = fds_cursor_put_inner(&mc, &key, &data, FDS_RESERVE);
		if (rc)
			return rc;
		/* IDL is initially empty, zero out at least the length */
		pgs = (pgno_t *)data.mv_data;
		j = head_room > clean_limit ? head_room : 0;
		do {
			pgs[j] = 0;
		} while (--j >= 0);
		total_room += head_room;
	}

	/* Return loose page numbers to me_pghead, though usually none are
	 * left at this point.  The pages themselves remain in dirty_list.
	 */
	if (txn->mt_loose_pgs) {
		FDS_page *mp = txn->mt_loose_pgs;
		unsigned count = txn->mt_loose_count;
		FDS_IDL loose;
		/* Room for loose pages + temp IDL with same */
		if ((rc = fds_midl_need(&env->me_pghead, 2*count+1)) != 0)
			return rc;
		mop = env->me_pghead;
		loose = mop + FDS_IDL_ALLOCLEN(mop) - count;
		for (count = 0; mp; mp = NEXT_LOOSE_PAGE(mp))
			loose[ ++count ] = mp->mp_pgno;
		loose[0] = count;
		fds_midl_sort(loose);
		fds_midl_xmerge(mop, loose);
		txn->mt_loose_pgs = nullptr;
		txn->mt_loose_count = 0;
		mop_len = static_cast<ssize_t>(mop[0]);
	}

	/* Fill in the reserved me_pghead records */
	rc = FDS_SUCCESS;
	if (mop_len) {
		FDS_val key, data;

		mop += mop_len;
		rc = fds_cursor_first(&mc, &key, &data);
		for (; !rc; rc = fds_cursor_next(&mc, &key, &data, FDS_NEXT)) {
			txnid_t id = *(txnid_t *)key.mv_data;
			ssize_t	len = (ssize_t)(data.mv_size / sizeof(FDS_ID)) - 1;
			FDS_ID save;

			fds_tassert(txn, len >= 0 && id <= env->me_pglast);
			key.mv_data = &id;
			if (len > mop_len) {
				len = mop_len;
				data.mv_size = (len + 1) * sizeof(FDS_ID);
			}
			data.mv_data = mop -= len;
			save = mop[0];
			mop[0] = len;
			rc = fds_cursor_put_inner(&mc, &key, &data, FDS_CURRENT);
			mop[0] = save;
			if (rc || !(mop_len -= len))
				break;
		}
	}
	return rc;
}

/** Flush (some) dirty pages to the map, after clearing their dirty flag.
 * @param[in] txn the transaction that's being committed
 * @param[in] keep number of initial pages in dirty_list to keep dirty.
 * @return 0 on success, non-zero on failure.
 */
int
fds_page_flush(FDS_txn *txn, int keep)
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
			if (dp->mp_flags & (P_LOOSE|P_KEEP)) {
				dp->mp_flags &= ~P_KEEP;
				dl[++j] = dl[i];
				continue;
			}
			dp->mp_flags &= ~P_DIRTY;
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
			if (dp->mp_flags & (P_LOOSE|P_KEEP)) {
				dp->mp_flags &= ~P_KEEP;
				dl[i].mid = 0;
				continue;
			}
			pgno = dl[i].mid;
			/* clear dirty flag */
			dp->mp_flags &= ~P_DIRTY;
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
			fds_dpage_free(env, dp);
		}
	}

done:
	i--;
	txn->mt_dirty_room += i - j;
	dl[0].mid = j;
	return FDS_SUCCESS;
}


/* fds_txn_commit_inner now in mdb_txn.cpp */
/* fds_txn_commit now in mdb_txn.cpp */

/* fds_db_read_header now in mdb_env.cpp */
/* fds_db_init_meta0 now in mdb_env.cpp */
/* fds_db_init_meta now in mdb_env.cpp */
/* fds_db_write_meta now in mdb_env.cpp */
/* fds_db_pick_meta now in mdb_env.cpp */

/* Comparison function implementations are in mdb_util.cpp */

} // namespace fds::internal

// ============================================================================
// fds_node_search and fds_node_read (declared at global scope in node.h)
// These will be moved to namespace by node.h sibling task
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
		if (NODEPTR(mp, 1)->mn_ksize == sizeof(fds_size_t))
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

#if 0
void
fds_cursor_adjust(FDS_cursor *mc, func)
{
	FDS_cursor *m2;

	for (m2 = mc->mc_txn->mt_cursors[mc->mc_dbi]; m2; m2=m2->mc_next) {
		if (m2->mc_pg[m2->mc_top] == mc->mc_pg[mc->mc_top]) {
			func(mc, m2);
		}
	}
}
#endif


#ifdef FDS_VL32
/** RAII guard for pthread_mutex_t to ensure proper unlock on scope exit. */
namespace {
class MutexGuard {
	pthread_mutex_t* mutex_;
	bool locked_;
public:
	explicit MutexGuard(pthread_mutex_t* m) noexcept
		: mutex_(m), locked_(false) {}

	void lock() noexcept {
		pthread_mutex_lock(mutex_);
		locked_ = true;
	}

	void unlock() noexcept {
		if (locked_) {
			pthread_mutex_unlock(mutex_);
			locked_ = false;
		}
	}

	~MutexGuard() { unlock(); }

	MutexGuard(const MutexGuard&) = delete;
	MutexGuard& operator=(const MutexGuard&) = delete;
};
} // anonymous namespace

/** Map a read-only page.
 * There are two levels of tracking in use, a per-txn list and a per-env list.
 * ref'ing and unref'ing the per-txn list is faster since it requires no
 * locking. Pages are cached in the per-env list for global reuse, and a lock
 * is required. Pages are not immediately unmapped when their refcnt goes to
 * zero; they hang around in case they will be reused again soon.
 *
 * When the per-txn list gets full, all pages with refcnt=0 are purged from the
 * list and their refcnts in the per-env list are decremented.
 *
 * When the per-env list gets full, all pages with refcnt=0 are purged from the
 * list and their pages are unmapped.
 *
 * @note "full" means the list has reached its respective rpcheck threshold.
 * This threshold slowly raises if no pages could be purged on a given check,
 * and returns to its original value when enough pages were purged.
 *
 * If purging doesn't free any slots, filling the per-txn list will return
 * FDS_TXN_FULL, and filling the per-env list returns FDS_MAP_FULL.
 *
 * Reference tracking in a txn is imperfect, pages can linger with non-zero
 * refcnt even without active references. It was deemed to be too invasive
 * to add unrefs in every required location. However, all pages are unref'd
 * at the end of the transaction. This guarantees that no stale references
 * linger in the per-env list.
 *
 * Usually we map chunks of 16 pages at a time, but if an overflow page begins
 * at the tail of the chunk we extend the chunk to include the entire overflow
 * page. Unfortunately, pages can be turned into overflow pages after their
 * chunk was already mapped. In that case we must remap the chunk if the
 * overflow page is referenced. If the chunk's refcnt is 0 we can just remap
 * it, otherwise we temporarily map a new chunk just for the overflow page.
 *
 * @note this chunk handling means we cannot guarantee that a data item
 * returned from the DB will stay alive for the duration of the transaction:
 *   We unref pages as soon as a cursor moves away from the page
 *   A subsequent op may cause a purge, which may unmap any unref'd chunks
 * The caller must copy the data if it must be used later in the same txn.
 *
 * Also - our reference counting revolves around cursors, but overflow pages
 * aren't pointed to by a cursor's page stack. We have to remember them
 * explicitly, in the added mc_ovpg field. A single cursor can only hold a
 * reference to one overflow page at a time.
 *
 * @param[in] txn the transaction for this access.
 * @param[in] pgno the page number for the page to retrieve.
 * @param[out] ret address of a pointer where the page's address will be stored.
 * @return 0 on success, non-zero on failure.
 */
static int
fds_rpage_get(FDS_txn *txn, pgno_t pg0, FDS_page **ret)
{
	FDS_db *const env = txn->mt_env;
	FDS_ID3L const tl = txn->mt_rpages;
	FDS_ID3L const el = env->me_rpages;
	int retries = 1;
#ifdef _WIN32
	LARGE_INTEGER off;
	SIZE_T len;
#define SET_OFF(off,val)	off.QuadPart = val
#define MAP(rc,env,addr,len,off)	\
	addr = NULL; \
	rc = NtMapViewOfSection(env->me_fmh, GetCurrentProcess(), &addr, 0, \
		len, &off, &len, ViewUnmap, (env->me_flags & FDS_RDONLY) ? 0 : MEM_RESERVE, PAGE_READONLY); \
	if (rc) rc = fds_nt2win32(rc)
#else
	off_t off;
	size_t len;
#define SET_OFF(off,val)	off = val
#define MAP(rc,env,addr,len,off)	\
	addr = mmap(NULL, len, PROT_READ, MAP_SHARED, env->me_fd, off); \
	rc = (addr == MAP_FAILED) ? errno : 0
#endif

	/* remember the offset of the actual page number, so we can
	 * return the correct pointer at the end.
	 */
	const unsigned rem = pg0 & (FDS_RPAGE_CHUNK-1);
	pgno_t pgno = pg0 ^ rem;

	FDS_ID3 id3;
	id3.mid = 0;
	unsigned x = fds_mid3l_search(tl, pgno);

	/* Helper to compute final page pointer and return success */
	auto return_success = [&]() -> int {
		FDS_page* p = (FDS_page *)((char *)id3.mptr + rem * env->me_psize);
#if FDS_DEBUG	/* we don't need this check any more */
		if (IS_OVERFLOW(p)) {
			fds_tassert(txn, p->mp_pages + rem <= id3.mcnt);
		}
#endif
		*ret = p;
		return FDS_SUCCESS;
	};

	/* Check if found in local txn page list */
	if (x <= tl[0].mid && tl[x].mid == pgno) {
		if (x != tl[0].mid && tl[x+1].mid == pg0)
			x++;
		/* check for overflow size */
		FDS_page* p = (FDS_page *)((char *)tl[x].mptr + rem * env->me_psize);
		if (IS_OVERFLOW(p) && p->mp_pages + rem > tl[x].mcnt) {
			id3.mcnt = p->mp_pages + rem;
			len = id3.mcnt * env->me_psize;
			SET_OFF(off, pgno * env->me_psize);
			int rc;
			MAP(rc, env, id3.mptr, len, off);
			if (rc)
				return rc;
			/* check for local-only page */
			if (rem) {
				fds_tassert(txn, tl[x].mid != pg0);
				/* hope there's room to insert this locally.
				 * setting mid here tells later code to just insert
				 * this id3 instead of searching for a match.
				 */
				id3.mid = pg0;
				/* Fall through to notlocal section below */
			} else {
				/* ignore the mapping we got from env, use new one */
				tl[x].mptr = id3.mptr;
				tl[x].mcnt = id3.mcnt;
				/* if no active ref, see if we can replace in env */
				if (!tl[x].mref) {
					MutexGuard guard(&env->me_rpmutex);
					guard.lock();
					unsigned i = fds_mid3l_search(el, tl[x].mid);
					if (el[i].mref == 1) {
						/* just us, replace it */
						munmap(el[i].mptr, el[i].mcnt * env->me_psize);
						el[i].mptr = tl[x].mptr;
						el[i].mcnt = tl[x].mcnt;
					} else {
						/* there are others, remove ourself */
						el[i].mref--;
					}
					/* guard unlocks automatically */
				}
				/* Success path - update id3 and return */
				id3.mptr = tl[x].mptr;
				id3.mcnt = tl[x].mcnt;
				tl[x].mref++;
				return return_success();
			}
		} else {
			/* No overflow remapping needed - success path */
			id3.mptr = tl[x].mptr;
			id3.mcnt = tl[x].mcnt;
			tl[x].mref++;
			return return_success();
		}
	}

	/* notlocal section: purge and search */
	if (tl[0].mid >= FDS_TRPAGE_MAX - txn->mt_rpcheck) {
		/* purge unref'd pages from our list and unref in env */
		MutexGuard guard(&env->me_rpmutex);
		guard.lock();

		unsigned y = 0;
		for (unsigned i = 1; i <= tl[0].mid; i++) {
			if (!tl[i].mref) {
				if (!y) y = i;
				/* tmp overflow pages don't go to env */
				if (tl[i].mid & (FDS_RPAGE_CHUNK-1)) {
					munmap(tl[i].mptr, tl[i].mcnt * env->me_psize);
					continue;
				}
				x = fds_mid3l_search(el, tl[i].mid);
				el[x].mref--;
			}
		}
		guard.unlock();

		if (!y) {
			/* we didn't find any unref'd chunks.
			 * if we're out of room, fail.
			 */
			if (tl[0].mid >= FDS_TRPAGE_MAX)
				return FDS_TXN_FULL;
			/* otherwise, raise threshold for next time around
			 * and let this go.
			 */
			txn->mt_rpcheck /= 2;
		} else {
			/* we found some unused; consolidate the list */
			for (unsigned i = y + 1; i <= tl[0].mid; i++)
				if (tl[i].mref)
					tl[y++] = tl[i];
			tl[0].mid = y-1;
			/* decrease the check threshold toward its original value */
			if (!txn->mt_rpcheck)
				txn->mt_rpcheck = 1;
			while (txn->mt_rpcheck < tl[0].mid && txn->mt_rpcheck < FDS_TRPAGE_SIZE/2)
				txn->mt_rpcheck *= 2;
		}
	}

	if (tl[0].mid < FDS_TRPAGE_SIZE) {
		id3.mref = 1;
		if (id3.mid) {
			/* Already have id3.mid set from overflow handling above */
			fds_mid3l_insert(tl, &id3);
			return return_success();
		}

		/* don't map past last written page in read-only envs */
		if ((env->me_flags & FDS_RDONLY) && pgno + FDS_RPAGE_CHUNK-1 > txn->mt_last_pgno)
			id3.mcnt = txn->mt_last_pgno + 1 - pgno;
		else
			id3.mcnt = FDS_RPAGE_CHUNK;
		len = id3.mcnt * env->me_psize;
		id3.mid = pgno;

		/* search for page in env */
		MutexGuard guard(&env->me_rpmutex);
		guard.lock();

		x = fds_mid3l_search(el, pgno);
		if (x <= el[0].mid && el[x].mid == pgno) {
			id3.mptr = el[x].mptr;
			id3.mcnt = el[x].mcnt;
			/* check for overflow size */
			FDS_page* p = (FDS_page *)((char *)id3.mptr + rem * env->me_psize);
			if (IS_OVERFLOW(p) && p->mp_pages + rem > id3.mcnt) {
				id3.mcnt = p->mp_pages + rem;
				len = id3.mcnt * env->me_psize;
				SET_OFF(off, pgno * env->me_psize);
				int rc;
				MAP(rc, env, id3.mptr, len, off);
				if (rc)
					return rc;  /* guard auto-unlocks */
				if (!el[x].mref) {
					munmap(el[x].mptr, env->me_psize * el[x].mcnt);
					el[x].mptr = id3.mptr;
					el[x].mcnt = id3.mcnt;
				} else {
					id3.mid = pg0;
					guard.unlock();
					fds_mid3l_insert(tl, &id3);
					return return_success();
				}
			}
			el[x].mref++;
			guard.unlock();
			fds_mid3l_insert(tl, &id3);
			return return_success();
		}

		/* Retry loop for purging env pages */
		for (;;) {
			if (el[0].mid >= FDS_ERPAGE_MAX - env->me_rpcheck) {
				/* purge unref'd pages */
				unsigned y = 0;
				for (unsigned i = 1; i <= el[0].mid; i++) {
					if (!el[i].mref) {
						if (!y) y = i;
						munmap(el[i].mptr, env->me_psize * el[i].mcnt);
					}
				}
				if (!y) {
					if (retries) {
						/* see if we can unref some local pages */
						retries--;
						id3.mid = 0;
						continue;  /* retry loop */
					}
					if (el[0].mid >= FDS_ERPAGE_MAX) {
						return FDS_MAP_FULL;  /* guard auto-unlocks */
					}
					env->me_rpcheck /= 2;
				} else {
					for (unsigned i = y + 1; i <= el[0].mid; i++)
						if (el[i].mref)
							el[y++] = el[i];
					el[0].mid = y-1;
					if (!env->me_rpcheck)
						env->me_rpcheck = 1;
					while (env->me_rpcheck < el[0].mid && env->me_rpcheck < FDS_ERPAGE_SIZE/2)
						env->me_rpcheck *= 2;
				}
			}
			break;  /* exit retry loop */
		}

		SET_OFF(off, pgno * env->me_psize);
		int rc;
		MAP(rc, env, id3.mptr, len, off);
		if (rc)
			return rc;  /* guard auto-unlocks */

		/* check for overflow size */
		FDS_page* p = (FDS_page *)((char *)id3.mptr + rem * env->me_psize);
		if (IS_OVERFLOW(p) && p->mp_pages + rem > id3.mcnt) {
			id3.mcnt = p->mp_pages + rem;
			munmap(id3.mptr, len);
			len = id3.mcnt * env->me_psize;
			MAP(rc, env, id3.mptr, len, off);
			if (rc)
				return rc;  /* guard auto-unlocks */
		}
		fds_mid3l_insert(el, &id3);
		guard.unlock();

		fds_mid3l_insert(tl, &id3);
		return return_success();
	} else {
		return FDS_TXN_FULL;
	}
}
#endif

namespace fds::internal {

// Purpose: Retrieve page address by page number; resolves dirty, spilled, or mapped pages.
// Public: Primary page lookup for cursor operations. Returns pointer in *ret.
// Internal: Search order: current txn dirty list > parent txn dirty lists > spill lists > mmap.
//   lvl output indicates where found (0=mmap, >0=dirty list level). Validates pgno bounds.
/** Find the address of the page corresponding to a given page number.
 * Set #FDS_TXN_ERROR on failure.
 * @param[in] mc the cursor accessing the page.
 * @param[in] pgno the page number for the page to retrieve.
 * @param[out] ret address of a pointer where the page's address will be stored.
 * @param[out] lvl dirty_list inheritance level of found page. 1=current txn, 0=mapped page.
 * @return 0 on success, non-zero on failure.
 */
int
fds_page_get(FDS_cursor *mc, pgno_t pgno, FDS_page **ret, int *lvl)
{
	FDS_txn *const txn = mc->mc_txn;
	FDS_page *p = nullptr;
	int level = 0;
	bool load_from_map = false;

	if (!(mc->mc_flags & (C_ORIG_RDONLY|C_WRITEMAP))) {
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
				unsigned x = fds_midl_search(tx2->mt_spill_pgs, pn);
				if (x <= tx2->mt_spill_pgs[0] && tx2->mt_spill_pgs[x] == pn) {
					load_from_map = true;
					found = true;
					break;
				}
			}
			if (dl[0].mid) {
				const unsigned x = fds_mid2l_search(dl, pgno);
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
		txn->mt_flags |= FDS_TXN_ERROR;
		return FDS_PAGE_NOTFOUND;
	}

	if (!load_from_map) {
		level = 0;
	}

	/* Load page from mmap */
#ifdef FDS_VL32
	{
		int rc = fds_rpage_get(txn, pgno, &p);
		if (rc) {
			txn->mt_flags |= FDS_TXN_ERROR;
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

// Purpose: Return overflow page(s) to the free page pool when deleting large data.
// Public: mp must be an overflow page header. All pages in chain are freed together.
// Internal: If dirty/spilled in current txn: return to me_pghead for immediate reuse.
//   Otherwise: add range to mt_free_pgs for commit-time persistence to freeDB.
int
fds_ovpage_free(FDS_cursor *mc, FDS_page *mp)
{
	FDS_txn *const txn = mc->mc_txn;
	const pgno_t pg = mp->mp_pgno;
	const unsigned ovpages = mp->mp_pages;
	FDS_db *const env = txn->mt_env;
	const FDS_IDL sl = txn->mt_spill_pgs;
	const FDS_ID pn = pg << 1;

	DPRINTF(("free ov page %" Yu" (%d)", pg, ovpages));
	/* If the page is dirty or on the spill list we just acquired it,
	 * so we should give it back to our current free list, if any.
	 * Otherwise put it onto the list of pages we freed in this txn.
	 *
	 * Won't create me_pghead: me_pglast must be inited along with it.
	 * Unsupported in nested txns: They would need to hide the page
	 * range in ancestor txns' dirty and spilled lists.
	 */
	unsigned x = 0;
	if (env->me_pghead &&
		!txn->mt_parent &&
		((mp->mp_flags & P_DIRTY) ||
		 (sl && (x = fds_midl_search(sl, pn)) <= sl[0] && sl[x] == pn)))
	{
		int needRc = fds_midl_need(&env->me_pghead, ovpages);
		if (needRc)
			return needRc;

		/* Helper lambda to insert pages into me_pghead */
		auto insert_into_pghead = [&]() {
			pgno_t page = pg;
			pgno_t* mop = env->me_pghead;
			unsigned j = (unsigned)mop[0] + ovpages;
			unsigned i;
			for (i = (unsigned)mop[0]; i && mop[i] < pg; i--)
				mop[j--] = mop[i];
			while (j > i)
				mop[j--] = page++;
			mop[0] += ovpages;
		};

		if (!(mp->mp_flags & P_DIRTY)) {
			/* This page is no longer spilled */
			if (x == sl[0])
				sl[0]--;
			else
				sl[x] |= 1;
			insert_into_pghead();
		} else {
			/* Remove from dirty list */
			FDS_ID2* dl = txn->mt_u.dirty_list;
			x = (unsigned)dl[0].mid--;
			FDS_ID2 ix = dl[x];
			for (; ix.mptr != mp; ) {
				if (x > 1) {
					x--;
					FDS_ID2 iy = dl[x];
					dl[x] = ix;
					ix = iy;
				} else {
					fds_cassert(mc, x > 1);
					unsigned j = (unsigned)++(dl[0].mid);
					dl[j] = ix;		/* Unsorted. OK when FDS_TXN_ERROR. */
					txn->mt_flags |= FDS_TXN_ERROR;
					return FDS_PROBLEM;
				}
			}
			txn->mt_dirty_room++;
			if (!(env->me_flags & FDS_WRITEMAP))
				fds_dpage_free(env, mp);
			insert_into_pghead();
		}
	} else {
		int appendRc = fds_midl_append_range(&txn->mt_free_pgs, pg, ovpages);
		if (appendRc)
			return appendRc;
	}
#ifdef FDS_VL32
	if (mc->mc_ovpg == mp)
		mc->mc_ovpg = NULL;
#endif
	mc->mc_db->md_overflow_pages -= ovpages;
	return 0;
}

} // namespace fds::internal

// fds_node_read declared at global scope in node.h - will be wrapped by node.h sibling task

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

// End of fds_node_read - no namespace reopen here, fds_get is PUBLIC API

// Purpose: Retrieve the data associated with a key from a database.
// Public: Returns FDS_SUCCESS on success, FDS_NOTFOUND if key absent, EINVAL for invalid params,
//   FDS_BAD_TXN if txn blocked. For DUPSORT databases, returns the first duplicate data item.
//   Returned data pointer is owned by database - valid until next update or txn end.
// Internal: Uses temporary cursor with fds_cursor_set(FDS_SET). Cursor is stack-allocated with xcursor
//   for dupsort support. FDS_CURSOR_UNREF releases page references for FDS_VL32 mode.
int
fds_get(FDS_txn *txn, FDS_tid dbi,
    FDS_val *key, FDS_val *data)
{
	DKBUF;

	DPRINTF(("===> get db %u key [%s]", dbi, DKEY(key)));

	if (!key || !data || !TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	if (txn->mt_flags & FDS_TXN_BLOCKED)
		return FDS_BAD_TXN;

	FDS_cursor mc;
	FDS_xcursor mx;
	fds_cursor_init(&mc, txn, dbi, &mx);
	int exact = 0;
	const int rc = fds_cursor_set(&mc, key, data, FDS_SET, &exact);
	/* unref all the pages when FDS_VL32 - caller must copy the data
	 * before doing anything else
	 */
	FDS_CURSOR_UNREF(&mc, 1);
	return rc;
}

namespace fds::internal {

// Purpose: Allocate and initialize a new page for B-tree operations.
// Public: Wrapper around fds_page_alloc() that sets page type flags and initializes header.
// Internal: Sets mp_flags to flags|P_DIRTY, initializes mp_lower/mp_upper for free space tracking.
//   For overflow pages, sets mp_pages count. Updates database page counts.
/** Allocate and initialize new pages for a database.
 * Set #FDS_TXN_ERROR on failure.
 * @param[in] mc a cursor on the database being added to.
 * @param[in] flags flags defining what type of page is being allocated.
 * @param[in] num the number of pages to allocate. This is usually 1,
 * unless allocating overflow pages for a large record.
 * @param[out] mp Address of a page, or NULL on failure.
 * @return 0 on success, non-zero on failure.
 */
int
fds_page_new(FDS_cursor *mc, uint32_t flags, int num, FDS_page **mp)
{
	FDS_page *np = nullptr;
	const int rc = fds_page_alloc(mc, num, &np);
	if (rc)
		return rc;
	DPRINTF(("allocated new mpage %" Yu", page size %u",
	    np->mp_pgno, mc->mc_txn->mt_env->me_psize));
	np->mp_flags = flags | P_DIRTY;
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

} // namespace fds::internal

// ============================================================================
// Node Functions (declared in node.h, will be wrapped by node.h sibling task)
// These remain at global scope until node.h migration is complete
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

namespace fds::internal {

// Purpose: Perform initial one-time setup of a sub-cursor for sorted duplicate (DUPSORT) access.
// Public: mc must have an allocated mc_xcursor. Sets fields that depend only on parent DB.
// Internal: Copies txn, dbi, flags from parent cursor. Sets md_cmp to parent's md_dcmp for
//   duplicate comparison. Sub-cursor is marked C_SUB to distinguish from main cursors.
/** Initial setup of a sorted-dups cursor.
 * Sorted duplicates are implemented as a sub-database for the given key.
 * The duplicate data items are actually keys of the sub-database.
 * Operations on the duplicate data items are performed using a sub-cursor
 * initialized when the sub-database is first accessed. This function does
 * the preliminary setup of the sub-cursor, filling in the fields that
 * depend only on the parent DB.
 * @param[in] mc The main cursor whose sorted-dups cursor is to be initialized.
 *
 * NOTE: This function is declared in mdb_xcursor.h but implemented here
 * because it requires access to FDS_cursor struct and cursor flags.
 */
void
fds_xcursor_init0(FDS_cursor *mc)
{
	FDS_xcursor *const mx = mc->mc_xcursor;

	mx->mx_cursor.mc_xcursor = nullptr;
	mx->mx_cursor.mc_txn = mc->mc_txn;
	mx->mx_cursor.mc_db = &mx->mx_db;
	mx->mx_cursor.mc_dbx = &mx->mx_dbx;
	mx->mx_cursor.mc_dbi = mc->mc_dbi;
	mx->mx_cursor.mc_dbflag = &mx->mx_dbflag;
	mx->mx_cursor.mc_snum = 0;
	mx->mx_cursor.mc_top = 0;
	MC_SET_OVPG(&mx->mx_cursor, NULL);
	mx->mx_cursor.mc_flags = C_SUB | (mc->mc_flags & (C_ORIG_RDONLY|C_WRITEMAP));
	mx->mx_dbx.md_name.mv_size = 0;
	mx->mx_dbx.md_name.mv_data = nullptr;
	mx->mx_dbx.md_cmp = mc->mc_dbx->md_dcmp;
	mx->mx_dbx.md_dcmp = nullptr;
	mx->mx_dbx.md_rel = mc->mc_dbx->md_rel;
}

// Purpose: Complete sub-cursor initialization with data from the current leaf node's duplicate set.
// Public: node contains either F_SUBDATA (nested DB) or inline subpage with duplicate keys.
// Internal: For F_SUBDATA, copies FDS_dbi metadata and leaves sub-cursor unpositioned.
//   For inline subpage, sets up single-page sub-database with page pointer and entry count.
//   Handles DUPFIXED/INTEGERDUP flags and adjusts comparator for large keys if needed.
/** Final setup of a sorted-dups cursor.
 *	Sets up the fields that depend on the data from the main cursor.
 * @param[in] mc The main cursor whose sorted-dups cursor is to be initialized.
 * @param[in] node The data containing the #FDS_dbi record for the
 * sorted-dup database.
 *
 * NOTE: This function is declared in mdb_xcursor.h but implemented here
 * because it requires access to FDS_cursor struct and cursor flags.
 */
void
fds_xcursor_init1(FDS_cursor *mc, FDS_node *node)
{
	FDS_xcursor *const mx = mc->mc_xcursor;

	mx->mx_cursor.mc_flags &= C_SUB|C_ORIG_RDONLY|C_WRITEMAP;
	if (node->mn_flags & F_SUBDATA) {
		memcpy(&mx->mx_db, NODEDATA(node), sizeof(FDS_dbi));
		mx->mx_cursor.mc_pg[0] = nullptr;
		mx->mx_cursor.mc_snum = 0;
		mx->mx_cursor.mc_top = 0;
	} else {
		FDS_page *const fp = (FDS_page *)NODEDATA(node);
		mx->mx_db.md_pad = 0;
		mx->mx_db.md_flags = 0;
		mx->mx_db.md_depth = 1;
		mx->mx_db.md_branch_pages = 0;
		mx->mx_db.md_leaf_pages = 1;
		mx->mx_db.md_overflow_pages = 0;
		mx->mx_db.md_entries = NUMKEYS(fp);
		COPY_PGNO(mx->mx_db.md_root, MP_PGNO(fp));
		mx->mx_cursor.mc_snum = 1;
		mx->mx_cursor.mc_top = 0;
		mx->mx_cursor.mc_flags |= C_INITIALIZED;
		mx->mx_cursor.mc_pg[0] = fp;
		mx->mx_cursor.mc_ki[0] = 0;
		if (mc->mc_db->md_flags & FDS_DUPFIXED) {
			mx->mx_db.md_flags = FDS_DUPFIXED;
			mx->mx_db.md_pad = fp->mp_pad;
			if (mc->mc_db->md_flags & FDS_INTEGERDUP)
				mx->mx_db.md_flags |= FDS_INTEGERKEY;
		}
	}
	DPRINTF(("Sub-db -%u root page %" Yu, mx->mx_cursor.mc_dbi,
		mx->mx_db.md_root));
	mx->mx_dbflag = DB_VALID|DB_USRVALID|DB_DUPDATA;
	if (NEED_CMP_CLONG(mx->mx_dbx.md_cmp, mx->mx_db.md_pad))
		mx->mx_dbx.md_cmp = fds_cmp_clong;
}


// Purpose: Update a sub-cursor's state from another cursor after the underlying data changed.
// Public: src_mx provides current sub-DB state; new_dupdata indicates conversion from non-DUPSORT.
// Internal: If new_dupdata, initializes cursor stack for first-time use. Copies mx_db and root
//   page pointer from source. Used when cursors share sub-database after modifications.
/** Fixup a sorted-dups cursor due to underlying update.
 *	Sets up some fields that depend on the data from the main cursor.
 *	Almost the same as init1, but skips initialization steps if the
 *	xcursor had already been used.
 * @param[in] mc The main cursor whose sorted-dups cursor is to be fixed up.
 * @param[in] src_mx The xcursor of an up-to-date cursor.
 * @param[in] new_dupdata True if converting from a non-#F_DUPDATA item.
 *
 * NOTE: This function is declared in mdb_xcursor.h but implemented here
 * because it requires access to FDS_cursor struct and cursor flags.
 */
void
fds_xcursor_init2(FDS_cursor *mc, FDS_xcursor *src_mx, int new_dupdata)
{
	FDS_xcursor *const mx = mc->mc_xcursor;

	if (new_dupdata) {
		mx->mx_cursor.mc_snum = 1;
		mx->mx_cursor.mc_top = 0;
		mx->mx_cursor.mc_flags |= C_INITIALIZED;
		mx->mx_cursor.mc_ki[0] = 0;
		mx->mx_dbflag = DB_VALID|DB_USRVALID|DB_DUPDATA;
#if UINT_MAX < FDS_SIZE_MAX	/* matches fds_xcursor_init1:NEED_CMP_CLONG() */
		mx->mx_dbx.md_cmp = src_mx->mx_dbx.md_cmp;
#endif
	} else if (!(mx->mx_cursor.mc_flags & C_INITIALIZED)) {
		return;
	}
	mx->mx_db = src_mx->mx_db;
	mx->mx_cursor.mc_pg[0] = src_mx->mx_cursor.mc_pg[0];
	DPRINTF(("Sub-db -%u root page %" Yu, mx->mx_cursor.mc_dbi,
		mx->mx_db.md_root));
}

} // namespace fds::internal

// ============================================================================
// More Node Functions (declared in node.h, will be wrapped by node.h sibling task)
// ============================================================================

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

/* fds_cursor_copy now declared in mdb_btree.h */
/* WITH_CURSOR_TRACKING now defined in mdb_cursor.h */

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

// End of node functions - namespace is already closed before node section

// Purpose: Delete a key/data pair from a database.
// Public: Returns FDS_SUCCESS on success, FDS_NOTFOUND if key/data not found, EINVAL for invalid params,
//   EACCES for read-only txn, FDS_BAD_TXN if txn blocked. For non-DUPSORT databases, data param is ignored.
//   For DUPSORT: if data is NULL, deletes all duplicates for key; if non-NULL, deletes specific data item.
// Internal: Validates params and txn state, then delegates to fds_del0. For non-DUPSORT, forces data=nullptr
//   to ensure data param is ignored regardless of what caller passed.
int
fds_del(FDS_txn *txn, FDS_tid dbi,
    FDS_val *key, FDS_val *data)
{
	DKBUF;
	DDBUF;
	if (!key || !TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	if (txn->mt_flags & (FDS_TXN_RDONLY|FDS_TXN_BLOCKED))
		return (txn->mt_flags & FDS_TXN_RDONLY) ? EACCES : FDS_BAD_TXN;

	if (!F_ISSET(txn->mt_dbs[dbi].md_flags, FDS_DUPSORT)) {
		/* must ignore any data */
		data = nullptr;
	}

	FDS_TRACE(("%p, %u, %" Z "u[%s], %" Z "u%s",
		txn, dbi, key ? key->mv_size:0, DKEY(key), data ? data->mv_size:0,
		data ? fds_dval(txn, dbi, data, dbuf):""));
	return fds_del0(txn, dbi, key, data, 0);
}

/* fds_del0 now in mdb_dbi.cpp */

// Purpose: Store a key/data pair in a database.
// Public: Returns FDS_SUCCESS on success, FDS_KEYEXIST if key exists with NOOVERWRITE/NODUPDATA,
//   FDS_MAP_FULL if database full, FDS_TXN_FULL if too many dirty pages, EACCES for read-only txn,
//   EINVAL for invalid params. Flags: FDS_NOOVERWRITE (don't overwrite existing key),
//   FDS_NODUPDATA (don't add duplicate data in DUPSORT db), FDS_RESERVE (allocate space, return pointer),
//   FDS_APPEND/FDS_APPENDDUP (fast bulk loading when keys/data are pre-sorted).
// Internal: Creates temporary cursor, links it into txn->mt_cursors list for proper page tracking,
//   delegates to fds_cursor_put_inner, then unlinks cursor. Stack-allocated cursor with xcursor for dupsort.
int
fds_put(FDS_txn *txn, FDS_tid dbi,
    FDS_val *key, FDS_val *data, unsigned int flags)
{
	FDS_cursor mc;
	FDS_xcursor mx;
	DKBUF;
	DDBUF;

	if (!key || !data || !TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	if (flags & ~(FDS_NOOVERWRITE|FDS_NODUPDATA|FDS_RESERVE|FDS_APPEND|FDS_APPENDDUP))
		return EINVAL;

	if (txn->mt_flags & (FDS_TXN_RDONLY|FDS_TXN_BLOCKED))
		return (txn->mt_flags & FDS_TXN_RDONLY) ? EACCES : FDS_BAD_TXN;

	FDS_TRACE(("%p, %u, %" Z "u[%s], %" Z "u%s, %u",
		txn, dbi, key ? key->mv_size:0, DKEY(key), data->mv_size, fds_dval(txn, dbi, data, dbuf), flags));
	fds_cursor_init(&mc, txn, dbi, &mx);
	mc.mc_next = txn->mt_cursors[dbi];
	txn->mt_cursors[dbi] = &mc;
	const int rc = fds_cursor_put_inner(&mc, key, data, flags);
	txn->mt_cursors[dbi] = mc.mc_next;
	return rc;
}

/* Copy functions (fds_copy struct, fds_db_copythr, fds_db_cthr_toggle,
 * fds_db_cwalk, fds_db_copyfd1, fds_db_copyfd0, fds_db_copyfd2,
 * fds_db_copyfd, fds_db_copy2, fds_db_copy) now in mdb_copy.cpp */

/* fds_table_stat0, fds_db_stat, fds_db_info now in mdb_env.cpp */

/* DBI functions (fds_default_cmp, fds_table_open, fds_table_stat, fds_table_close,
 * fds_table_flags, fds_table_drop0, fds_table_drop, fds_set_compare, fds_set_dupsort,
 * fds_set_relfunc, fds_set_relctx) now in mdb_dbi.cpp */

/* Reader management functions (fds_reader_list, fds_pid_insert, fds_reader_check,
 * fds_reader_check0, fds_mutex_failed) now in mdb_env.cpp */

/** @} */
