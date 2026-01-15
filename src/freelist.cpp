/** @file mdb_freelist.cpp
 *	@brief LMDB Freelist Management Implementation
 *
 *	This file contains the implementation of freelist and page allocation
 *	functions for managing free pages in the database.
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

#include "freelist.h"
#include "scope_exit.h"
#include "cursor.h"
#include "txn.h"
#include "env.h"
#include "page.h"
#include "midl.h"
#include "node.h"
#include "meta.h"
#include "util.h"

namespace fds::internal {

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
