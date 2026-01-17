// mdb_core.cpp - Lightning memory-mapped database library - Core functions
//
// A Btree-based database management library modeled loosely on the
// BerkeleyDB API, but much simplified.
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
/* Transaction-related definitions (fds::txn, fds::internal::ntxn, etc.) now in mdb_txn.h */

/* FDS_metabuf union now in mdb_env.h */

/* fds::internal::dbx struct now in mdb_txn.h */
/* DbStateFlags enum now in mdb_txn.h */
/* TxnFlags enum now in mdb_txn.h */
/* fds::txn struct now in mdb_txn.h */
/* CURSOR_STACK constant now in mdb_txn.h */
/* FDS_xcursor forward declaration now in mdb_txn.h */

/* CursorFlags enum, fds::cursor struct, cursor macros now in mdb_cursor.h */

/* FDS_xcursor struct and macros now in mdb_xcursor.h */
#include "xcursor.h"

// Bring internal namespace types into scope for implementation.
// Types like pgno_t, txnid_t, FDS_page, FDS_node, etc. are defined in
// fds::internal namespace. Public API functions (fds_cmp, fds_get, fds_put,
// fds_del, etc.) remain at global scope as they are part of the public interface.
using namespace fds::internal;

namespace fds::internal {

/* FDS_pgstate struct now in mdb_txn.h */

/* fds::db struct now in env.h */

/* fds::internal::ntxn struct now in mdb_txn.h */

/* FDS_COMMIT_PAGES and MAX_WRITE macros now in mdb_page.cpp */

/* TXN_DBI_EXIST and TXN_DBI_CHANGED macros now in mdb_txn.h */

/* fds_page_alloc declared in mdb_freelist.h */
/* fds_page_new now declared in mdb_page.h */
/* fds_page_touch now declared in mdb_page.h */

/* FDS_END_* constants and enum now in mdb_txn.h */
/* fds_txn_end declared in mdb_txn.h */

/* fds_page_get now declared in mdb_page.h */
/* page_search_root now declared in mdb_page.h */
/* FDS_PS_* macros now in mdb_page.h */
/* page_search now declared in mdb_page.h */
/* page_merge now declared in btree.h */
/* FDS_SPLIT_REPLACE now in mdb_page.h */
/* page_split now declared in btree.h */

/* fds_db_write_meta now in mdb_env.cpp */
/* db_open2, fds_db_open, db_close0, fds_db_close now in mdb_env.cpp */

/* Node function declarations are in mdb_node.h */

/* rebalance now declared in btree.h */

/* cursor function declarations now in mdb_cursor.h */

/* del0, table_drop0, default_cmp now in dbi.cpp */
/* cursor_init now declared in mdb_page.h */
/* xcursor_init0/1/2 now declared in xcursor.h */
/* reader_check0 now in mdb_env.cpp */

/* Comparison functions are in mdb_util.h/cpp */

/* Windows security globals (fds_null_sd, fds_all_sa, fds_sec_inited) now in mdb_env.cpp */

/* fds_version() now in mdb_env.cpp */

/* Error strings and fds_strerror() are in mdb_util.cpp */

/* Assert macros are in mdb_util.h */
/* assert_fail() now in mdb_env.cpp */

/* Debug functions (dbg_pgno, dkey, dval, leafnode_type, page_list) now in mdb_env.cpp */
/* audit() now in mdb_env.cpp */

} // namespace fds::internal

namespace fds {

// Purpose: Compare two key values using the database's configured key comparison function.
// Public: Returns <0 if a<b, 0 if a==b, >0 if a>b. Uses custom comparator set via fds_set_compare() or default.
// Internal: Direct delegation to md_cmp stored in mt_dbxs. No validation - caller must ensure valid dbi.
int
cmp(txn *txn, tid dbi, const val *a, const val *b)
{
	return txn->mt_dbxs[dbi].md_cmp(a, b);
}

// Purpose: Compare two data values using the database's configured data comparison function.
// Public: Returns <0 if a<b, 0 if a==b, >0 if a>b. Database must have TableFlags::DupSort flag. Uses custom comparator
//   set via fds_set_dupsort() or default lexicographic.
// Internal: Special handling for TableFlags::IntegerDup: switches to cmp_clong when data size equals fds::size_t
//   to handle platform-specific integer sizes correctly. NEED_CMP_CLONG macro determines when switch needed.
int
dcmp(txn *txn, tid dbi, const val *a, const val *b)
{
	cmp_func *dcmp = txn->mt_dbxs[dbi].md_dcmp;
	if (NEED_CMP_CLONG(dcmp, a->mv_size))
		dcmp = cmp_clong;
	return dcmp(a, b);
}

} // namespace fds

// Backward-compatible wrappers
int fds_cmp(fds::txn *txn, fds::tid dbi, const fds::val *a, const fds::val *b) {
	return fds::cmp(txn, dbi, a, b);
}

int fds_dcmp(fds::txn *txn, fds::tid dbi, const fds::val *a, const fds::val *b) {
	return fds::dcmp(txn, dbi, a, b);
}

namespace fds::internal {

#ifdef FDS_VL32
void
page_unref(fds::txn *txn, FDS_page *mp)
{
	const FDS_ID3L tl = txn->mt_rpages;
	if (mp->mp_flags & to_uint16(PageFlags::Subp | PageFlags::Dirty))
		return;
	const unsigned rem = mp->mp_pgno & (FDS_RPAGE_CHUNK-1);
	const pgno_t pgno = mp->mp_pgno ^ rem;
	unsigned x = mid3l_search(tl, pgno);
	if (x != tl[0].mid && tl[x+1].mid == mp->mp_pgno)
		x++;
	if (tl[x].mref)
		tl[x].mref--;
}
#endif /* FDS_VL32 */
/* FDS_CURSOR_UNREF macro now in mdb_cursor.h */
/* fds_find_oldest now in freelist.cpp */
/* fds_page_alloc now in freelist.cpp */

/* fds_db_sync0 now in mdb_env.cpp */
/* fds_db_sync now in mdb_env.cpp */

/* cursor_shadow now in mdb_txn.cpp */
/* fds_cursors_close now in mdb_txn.cpp */

/* Pidlock_op enum and reader_pid() now in mdb_env.h/cpp */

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
/* fds_freelist_save now in freelist.cpp */

/* fds_txn_commit_inner now in mdb_txn.cpp */
/* fds_txn_commit now in mdb_txn.cpp */

/* fds_db_read_header now in mdb_env.cpp */
/* fds_db_init_meta0 now in mdb_env.cpp */
/* fds_db_init_meta now in mdb_env.cpp */
/* fds_db_write_meta now in mdb_env.cpp */
/* fds_db_pick_meta now in mdb_env.cpp */

/* Comparison function implementations are in mdb_util.cpp */

/* node_search now in node.cpp */

#if 0
void
cursor_adjust(fds::cursor *mc, func)
{
	fds::cursor *m2;

	for (m2 = mc->mc_txn->mt_cursors[mc->mc_dbi]; m2; m2=m2->mc_next) {
		if (m2->mc_pg[m2->mc_top] == mc->mc_pg[mc->mc_top]) {
			func(mc, m2);
		}
	}
}
#endif


#ifdef FDS_VL32
// RAII guard for pthread_mutex_t to ensure proper unlock on scope exit.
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

// Purpose: Map a read-only page for FDS_VL32 mode (32-bit value page access).
// Public: Returns 0 on success, fds::Error::TxnFull if txn page list full, fds::Error::MapFull if env list full.
//   Returned page pointer valid until purge or txn end - caller must copy data if needed later.
// Internal: Two-level page tracking (per-txn for speed, per-env for global reuse with locking).
//   Pages cached with refcnt; unmapped on purge when refcnt=0. Chunks of 16 pages mapped at a time,
//   extended for overflow pages. Overflow pages stored in mc_ovpg field (one per cursor max).
//
//   When the per-txn list gets full, all pages with refcnt=0 are purged from the
//   list and their refcnts in the per-env list are decremented.
//
//   When the per-env list gets full, all pages with refcnt=0 are purged from the
//   list and their pages are unmapped.
//
//   "Full" means the list has reached its respective rpcheck threshold.
//   This threshold slowly raises if no pages could be purged on a given check,
//   and returns to its original value when enough pages were purged.
//
//   Reference tracking in a txn is imperfect, pages can linger with non-zero
//   refcnt even without active references. It was deemed to be too invasive
//   to add unrefs in every required location. However, all pages are unref'd
//   at the end of the transaction. This guarantees that no stale references
//   linger in the per-env list.
//
//   Chunk handling means we cannot guarantee that a data item returned from
//   the DB will stay alive for the duration of the transaction:
//   - We unref pages as soon as a cursor moves away from the page
//   - A subsequent op may cause a purge, which may unmap any unref'd chunks
//   The caller must copy the data if it must be used later in the same txn.
//
//   Also - our reference counting revolves around cursors, but overflow pages
//   aren't pointed to by a cursor's page stack. We have to remember them
//   explicitly, in the added mc_ovpg field. A single cursor can only hold a
//   reference to one overflow page at a time.
namespace {
int
rpage_get(fds::txn *txn, pgno_t pg0, FDS_page **ret)
{
	fds::db *const env = txn->mt_env;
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
		len, &off, &len, ViewUnmap, (env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) ? 0 : MEM_RESERVE, PAGE_READONLY); \
	if (rc) rc = nt2win32(rc)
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
	unsigned x = mid3l_search(tl, pgno);

	/* Helper to compute final page pointer and return success */
	auto return_success = [&]() -> int {
		FDS_page* p = (FDS_page *)((char *)id3.mptr + rem * env->me_psize);
#if FDS_DEBUG	/* we don't need this check any more */
		if (IS_OVERFLOW(p)) {
			fds_tassert(txn, p->mp_pages + rem <= id3.mcnt);
		}
#endif
		*ret = p;
		return 0;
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
					unsigned i = mid3l_search(el, tl[x].mid);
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
				x = mid3l_search(el, tl[i].mid);
				el[x].mref--;
			}
		}
		guard.unlock();

		if (!y) {
			/* we didn't find any unref'd chunks.
			 * if we're out of room, fail.
			 */
			if (tl[0].mid >= FDS_TRPAGE_MAX)
				return static_cast<int>(fds::Error::TxnFull);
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
			mid3l_insert(tl, &id3);
			return return_success();
		}

		/* don't map past last written page in read-only envs */
		if ((env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) && pgno + FDS_RPAGE_CHUNK-1 > txn->mt_last_pgno)
			id3.mcnt = txn->mt_last_pgno + 1 - pgno;
		else
			id3.mcnt = FDS_RPAGE_CHUNK;
		len = id3.mcnt * env->me_psize;
		id3.mid = pgno;

		/* search for page in env */
		MutexGuard guard(&env->me_rpmutex);
		guard.lock();

		x = mid3l_search(el, pgno);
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
					mid3l_insert(tl, &id3);
					return return_success();
				}
			}
			el[x].mref++;
			guard.unlock();
			mid3l_insert(tl, &id3);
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
						return static_cast<int>(fds::Error::MapFull);  /* guard auto-unlocks */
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
		mid3l_insert(el, &id3);
		guard.unlock();

		mid3l_insert(tl, &id3);
		return return_success();
	} else {
		return static_cast<int>(fds::Error::TxnFull);
	}
}
} // anonymous namespace
#endif

/* fds_page_get now in mdb_page.cpp */
/* fds_ovpage_free now in freelist.cpp */

/* node_read now in node.cpp */

} // namespace fds::internal

namespace fds {

// Purpose: Retrieve the data associated with a key from a database.
// Public: Returns fds::Error::Success on success, fds::Error::NotFound if key absent, EINVAL for invalid params,
//   fds::Error::BadTxn if txn blocked. For DUPSORT databases, returns the first duplicate data item.
//   Returned data pointer is owned by database - valid until next update or txn end.
// Internal: Uses temporary cursor with cursor_set(CursorOp::Set). Cursor is stack-allocated with xcursor
//   for dupsort support. FDS_CURSOR_UNREF releases page references for FDS_VL32 mode.
int
get(txn *txn, tid dbi, val *key, val *data)
{
	DKBUF;

	DPRINTF(("===> get db %u key [%s]", dbi, DKEY(key)));

	if (!key || !data || !TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	if (txn->mt_flags & static_cast<unsigned>(TxnFlags::Blocked))
		return static_cast<int>(fds::Error::BadTxn);

	fds::cursor mc;
	FDS_xcursor mx;
	fds::internal::cursor_init(&mc, txn, dbi, &mx);
	int exact = 0;
	const int rc = fds::internal::cursor_set(&mc, key, data, CursorOp::Set, &exact);
	/* unref all the pages when FDS_VL32 - caller must copy the data
	 * before doing anything else
	 */
	FDS_CURSOR_UNREF(&mc, 1);
	return rc;
}

} // namespace fds

// Backward-compatible wrapper
int fds_get(fds::txn *txn, fds::tid dbi, fds::val *key, fds::val *data) {
	return fds::get(txn, dbi, key, data);
}

namespace fds::internal {

/* fds_page_new now in mdb_page.cpp */

/* fds_leaf_size now in node.cpp */
/* fds_branch_size now in node.cpp */
/* node_add now in node.cpp */
/* node_del now in node.cpp */
/* node_shrink now in node.cpp */

// Purpose: Perform initial one-time setup of a sub-cursor for sorted duplicate (DUPSORT) access.
// Public: mc must have an allocated mc_xcursor. Sets fields that depend only on parent DB.
// Internal: Copies txn, dbi, flags from parent cursor. Sets md_cmp to parent's md_dcmp for
//   duplicate comparison. Sub-cursor is marked CursorFlags::Sub to distinguish from main cursors.
//
// Initial setup of a sorted-dups cursor.
// Sorted duplicates are implemented as a sub-database for the given key.
// The duplicate data items are actually keys of the sub-database.
// Operations on the duplicate data items are performed using a sub-cursor
// initialized when the sub-database is first accessed. This function does
// the preliminary setup of the sub-cursor, filling in the fields that
// depend only on the parent DB.
//
// NOTE: This function is declared in mdb_xcursor.h but implemented here
// because it requires access to fds::cursor struct and cursor flags.
void
xcursor_init0(fds::cursor *mc)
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
	mx->mx_cursor.mc_flags = CursorFlags::Sub | (mc->mc_flags & (CursorFlags::OrigRdOnly | CursorFlags::WriteMap));
	mx->mx_dbx.md_name.mv_size = 0;
	mx->mx_dbx.md_name.mv_data = nullptr;
	mx->mx_dbx.md_cmp = mc->mc_dbx->md_dcmp;
	mx->mx_dbx.md_dcmp = nullptr;
	mx->mx_dbx.md_rel = mc->mc_dbx->md_rel;
}

// Purpose: Complete sub-cursor initialization with data from the current leaf node's duplicate set.
// Public: node contains either NodeFlags::SubData (nested DB) or inline subpage with duplicate keys.
// Internal: For NodeFlags::SubData, copies fds::internal::dbi metadata and leaves sub-cursor unpositioned.
//   For inline subpage, sets up single-page sub-database with page pointer and entry count.
//   Handles DUPFIXED/INTEGERDUP flags and adjusts comparator for large keys if needed.
//
// Final setup of a sorted-dups cursor.
// Sets up the fields that depend on the data from the main cursor.
//
// NOTE: This function is declared in mdb_xcursor.h but implemented here
// because it requires access to fds::cursor struct and cursor flags.
void
xcursor_init1(fds::cursor *mc, FDS_node *node)
{
	FDS_xcursor *const mx = mc->mc_xcursor;

	mx->mx_cursor.mc_flags &= CursorFlags::Sub | CursorFlags::OrigRdOnly | CursorFlags::WriteMap;
	if (nodeIsSubData(node)) {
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
		mx->mx_cursor.mc_flags |= CursorFlags::Initialized;
		mx->mx_cursor.mc_pg[0] = fp;
		mx->mx_cursor.mc_ki[0] = 0;
		if (mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupFixed)) {
			mx->mx_db.md_flags = static_cast<uint16_t>(fds::TableFlags::DupFixed);
			mx->mx_db.md_pad = fp->mp_pad;
			if (mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::IntegerDup))
				mx->mx_db.md_flags |= static_cast<uint16_t>(fds::TableFlags::IntegerKey);
		}
	}
	DPRINTF(("Sub-db -%u root page %" Yu, mx->mx_cursor.mc_dbi,
		mx->mx_db.md_root));
	mx->mx_dbflag = static_cast<unsigned char>(DbStateFlags::Valid)|static_cast<unsigned char>(DbStateFlags::UsrValid)|static_cast<unsigned char>(DbStateFlags::DupData);
	if (NEED_CMP_CLONG(mx->mx_dbx.md_cmp, mx->mx_db.md_pad))
		mx->mx_dbx.md_cmp = cmp_clong;
}


// Purpose: Update a sub-cursor's state from another cursor after the underlying data changed.
// Public: src_mx provides current sub-DB state; new_dupdata indicates conversion from non-DUPSORT.
// Internal: If new_dupdata, initializes cursor stack for first-time use. Copies mx_db and root
//   page pointer from source. Used when cursors share sub-database after modifications.
//
// Fixup a sorted-dups cursor due to underlying update.
// Sets up some fields that depend on the data from the main cursor.
// Almost the same as init1, but skips initialization steps if the
// xcursor had already been used.
//
// NOTE: This function is declared in mdb_xcursor.h but implemented here
// because it requires access to fds::cursor struct and cursor flags.
void
xcursor_init2(fds::cursor *mc, FDS_xcursor *src_mx, int new_dupdata)
{
	FDS_xcursor *const mx = mc->mc_xcursor;

	if (new_dupdata) {
		mx->mx_cursor.mc_snum = 1;
		mx->mx_cursor.mc_top = 0;
		mx->mx_cursor.mc_flags |= CursorFlags::Initialized;
		mx->mx_cursor.mc_ki[0] = 0;
		mx->mx_dbflag = static_cast<unsigned char>(DbStateFlags::Valid)|static_cast<unsigned char>(DbStateFlags::UsrValid)|static_cast<unsigned char>(DbStateFlags::DupData);
#if UINT_MAX < FDS_SIZE_MAX	/* matches xcursor_init1:NEED_CMP_CLONG() */
		mx->mx_dbx.md_cmp = src_mx->mx_dbx.md_cmp;
#endif
	} else if (!(mx->mx_cursor.mc_flags & CursorFlags::Initialized)) {
		return;
	}
	mx->mx_db = src_mx->mx_db;
	mx->mx_cursor.mc_pg[0] = src_mx->mx_cursor.mc_pg[0];
	DPRINTF(("Sub-db -%u root page %" Yu, mx->mx_cursor.mc_dbi,
		mx->mx_db.md_root));
}

/* fds_update_key now in node.cpp */
/* node_move now in node.cpp */

} // namespace fds::internal

namespace fds {

// Purpose: Delete a key/data pair from a database.
// Public: Returns fds::Error::Success on success, fds::Error::NotFound if key/data not found, EINVAL for invalid params,
//   EACCES for read-only txn, fds::Error::BadTxn if txn blocked. For non-DUPSORT databases, data param is ignored.
//   For DUPSORT: if data is NULL, deletes all duplicates for key; if non-NULL, deletes specific data item.
// Internal: Validates params and txn state, then delegates to del0. For non-DUPSORT, forces data=nullptr
//   to ensure data param is ignored regardless of what caller passed.
int
del(txn *txn, tid dbi, val *key, val *data)
{
	DKBUF;
	DDBUF;
	if (!key || !TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	if (txn->mt_flags & (static_cast<unsigned>(TxnFlags::RdOnly)|static_cast<unsigned>(TxnFlags::Blocked)))
		return (txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : static_cast<int>(fds::Error::BadTxn);

	if (!F_ISSET(txn->mt_dbs[dbi].md_flags, static_cast<uint16_t>(fds::TableFlags::DupSort))) {
		/* must ignore any data */
		data = nullptr;
	}

	FDS_TRACE(("%p, %u, %" Z "u[%s], %" Z "u%s",
		txn, dbi, key ? key->mv_size:0, DKEY(key), data ? data->mv_size:0,
		data ? dval(txn, dbi, data, dbuf):""));
	return del0(txn, dbi, key, data, 0);
}

// Purpose: Store a key/data pair in a database.
// Public: Returns fds::Error::Success on success, fds::Error::KeyExist if key exists with NoOverwrite/NoDupData,
//   fds::Error::MapFull if database full, fds::Error::TxnFull if too many dirty pages, EACCES for read-only txn,
//   EINVAL for invalid params. Flags: WriteFlags::NoOverwrite (don't overwrite existing key),
//   WriteFlags::NoDupData (don't add duplicate data in DUPSORT db), WriteFlags::Reserve (allocate space, return pointer),
//   WriteFlags::Append/WriteFlags::AppendDup (fast bulk loading when keys/data are pre-sorted).
// Internal: Creates temporary cursor, links it into txn->mt_cursors list for proper page tracking,
//   delegates to cursor_put_inner, then unlinks cursor. Stack-allocated cursor with xcursor for dupsort.
int
put(txn *txn, tid dbi, val *key, val *data, unsigned int flags)
{
	fds::cursor mc;
	FDS_xcursor mx;
	DKBUF;
	DDBUF;

	if (!key || !data || !TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	if (flags & ~static_cast<unsigned>(fds::WriteFlags::NoOverwrite | fds::WriteFlags::NoDupData | fds::WriteFlags::Reserve | fds::WriteFlags::Append | fds::WriteFlags::AppendDup))
		return EINVAL;

	if (txn->mt_flags & (static_cast<unsigned>(TxnFlags::RdOnly)|static_cast<unsigned>(TxnFlags::Blocked)))
		return (txn->mt_flags & static_cast<unsigned>(TxnFlags::RdOnly)) ? EACCES : static_cast<int>(fds::Error::BadTxn);

	FDS_TRACE(("%p, %u, %" Z "u[%s], %" Z "u%s, %u",
		txn, dbi, key ? key->mv_size:0, DKEY(key), data->mv_size, dval(txn, dbi, data, dbuf), flags));
	fds::internal::cursor_init(&mc, txn, dbi, &mx);
	mc.mc_next = txn->mt_cursors[dbi];
	txn->mt_cursors[dbi] = &mc;
	const int rc = fds::internal::cursor_put_inner(&mc, key, data, flags);
	txn->mt_cursors[dbi] = mc.mc_next;
	return rc;
}

} // namespace fds

// Backward-compatible wrappers
int fds_del(fds::txn *txn, fds::tid dbi, fds::val *key, fds::val *data) {
	return fds::del(txn, dbi, key, data);
}

int fds_put(fds::txn *txn, fds::tid dbi, fds::val *key, fds::val *data, unsigned int flags) {
	return fds::put(txn, dbi, key, data, flags);
}

/* Copy functions (fds_copy struct, db_copythr, db_cthr_toggle,
 * db_cwalk, db_copyfd1, db_copyfd0, fds_db_copyfd2,
 * fds_db_copyfd, fds_db_copy2, fds_db_copy) now in mdb_copy.cpp */

/* table_stat0, fds_db_stat, fds_db_info now in mdb_env.cpp */

/* DBI functions (default_cmp, fds_table_open, fds_table_stat, fds_table_close,
 * fds_table_flags, table_drop0, fds_table_drop, fds_set_compare, fds_set_dupsort,
 * fds_set_relfunc, fds_set_relctx) now in dbi.cpp */

/* Reader management functions (fds_reader_list, pid_insert, fds_reader_check,
 * reader_check0, mutex_failed) now in mdb_env.cpp */
