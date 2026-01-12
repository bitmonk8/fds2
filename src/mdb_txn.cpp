/** @file mdb_txn.cpp
 *	@brief LMDB Transaction Operations
 *
 *	This file contains all transaction-related function implementations:
 *	- Transaction lifecycle: begin, commit, abort, reset, renew
 *	- Transaction info: env, id
 *	- Internal helpers: renew0, end, commit_inner, abort_inner
 *	- Cursor management: cursor_shadow, cursors_close
 *	- DBI updates: dbis_update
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

#include "mdb_txn.h"
#include "mdb_cursor.h"
#include "mdb_env.h"
#include "mdb_xcursor.h"
#include "mdb_freelist.h"
#include "mdb_dbi.h"
#include "mdb_util.h"

/*============================================================================
 * Cursor Management Functions (for transactions)
 *============================================================================*/

// Purpose: Back up parent transaction's cursors and transfer originals to child transaction
// Public: Called internally when creating nested transactions; not a public API
// Internal: Allocates shadow copies of each cursor, stores in mc_backup. Original cursors
//           are redirected to point to child txn's DB state. Shadows preserve parent state
//           for rollback if child aborts.
/** Back up parent txn's cursors, then grab the originals for tracking */
int
mdb_cursor_shadow(MDB_txn *src, MDB_txn *dst)
{
	for (unsigned i = src->mt_numdbs; i-- > 0; ) {
		MDB_cursor *mc = src->mt_cursors[i];
		if (mc != nullptr) {
			size_t size = sizeof(MDB_cursor);
			if (mc->mc_xcursor)
				size += sizeof(MDB_xcursor);
			while (mc) {
				MDB_cursor *const bk = (MDB_cursor *)malloc(size);
				if (!bk)
					return ENOMEM;
				*bk = *mc;
				mc->mc_backup = bk;
				mc->mc_db = &dst->mt_dbs[i];
				/* Kill pointers into src to reduce abuse: The
				 * user may not use mc until dst ends. But we need a valid
				 * txn pointer here for cursor fixups to keep working.
				 */
				mc->mc_txn    = dst;
				mc->mc_dbflag = &dst->mt_dbflags[i];
				MDB_xcursor *const mx = mc->mc_xcursor;
				if (mx != nullptr) {
					*(MDB_xcursor *)(bk+1) = *mx;
					mx->mx_cursor.mc_txn = dst;
				}
				mc->mc_next = dst->mt_cursors[i];
				dst->mt_cursors[i] = mc;
				mc = bk->mc_next;
			}
		}
	}
	return MDB_SUCCESS;
}

// Purpose: Close transaction's cursors and restore parent's cursors if nested
// Public: merge=1 on commit (preserve cursor positions), merge=0 on abort (restore originals)
// Internal: Frees shadow cursor copies. If merge=1, cursor keeps child's position in parent.
//           If merge=0, cursor reverts to shadow's saved state. Clears mt_cursors array.
/** Close this write txn's cursors, give parent txn's cursors back to parent.
 * @param[in] txn the transaction handle.
 * @param[in] merge true to keep changes to parent cursors, false to revert.
 * @return 0 on success, non-zero on failure.
 */
void
mdb_cursors_close(MDB_txn *txn, unsigned merge)
{
	MDB_cursor **const cursors = txn->mt_cursors;

	for (unsigned i = txn->mt_numdbs; i-- > 0; ) {
		for (MDB_cursor *mc = cursors[i]; mc; ) {
			MDB_cursor *const next = mc->mc_next;
			MDB_cursor *bk = mc->mc_backup;
			if (bk != nullptr) {
				if (merge) {
					/* Commit changes to parent txn */
					mc->mc_next = bk->mc_next;
					mc->mc_backup = bk->mc_backup;
					mc->mc_txn = bk->mc_txn;
					mc->mc_db = bk->mc_db;
					mc->mc_dbflag = bk->mc_dbflag;
					MDB_xcursor *const mx = mc->mc_xcursor;
					if (mx != nullptr)
						mx->mx_cursor.mc_txn = bk->mc_txn;
				} else {
					/* Abort nested txn */
					*mc = *bk;
					MDB_xcursor *const mx = mc->mc_xcursor;
					if (mx != nullptr)
						*mx = *(MDB_xcursor *)(bk+1);
				}
				mc = bk;
			}
			/* Only malloced cursors are permanently tracked. */
			free(mc);
			mc = next;
		}
		cursors[i] = nullptr;
	}
}

/*============================================================================
 * Transaction Initialization
 *============================================================================*/

// Purpose: Initialize transaction state - shared code for mdb_txn_begin() and mdb_txn_renew()
// Public: Internal function, not part of public API
// Internal: For read txns: acquires reader slot from mti_readers[], handles MDB_NOTLS mode.
//           For write txns: acquires write mutex, increments txn ID, sets up dirty list.
//           Both: copies DB metadata from current meta page, initializes per-DB state arrays.
//           Returns error and calls mdb_txn_end() on failure.
/** Common code for #mdb_txn_begin() and #mdb_txn_renew().
 * @param[in] txn the transaction handle to initialize
 * @return 0 on success, non-zero on failure.
 */
int
mdb_txn_renew0(MDB_txn *txn)
{
	MDB_env *const env = txn->mt_env;
	MDB_txninfo *const ti = env->me_txns;
	MDB_meta *meta = nullptr;
	unsigned int flags = txn->mt_flags;
	int new_notls = 0;

	if ((flags &= MDB_TXN_RDONLY) != 0) {
		if (!ti) {
			meta = mdb_env_pick_meta(env);
			txn->mt_txnid = meta->mm_txnid;
			txn->mt_u.reader = nullptr;
		} else {
			MDB_reader *r = (env->me_flags & MDB_NOTLS) ? txn->mt_u.reader :
				(MDB_reader *)pthread_getspecific(env->me_txkey);
			if (r) {
				if (r->mr_pid != env->me_pid || r->mr_txnid != (txnid_t)-1)
					return MDB_BAD_RSLOT;
			} else {
				const MDB_PID_T pid = env->me_pid;
				const MDB_THR_T tid = pthread_self();
				const mdb_mutexref_t rmutex = env->me_rmutex;

				if (!env->me_live_reader) {
					const int readerRc = mdb_reader_pid(env, Pidset, pid);
					if (readerRc)
						return readerRc;
					env->me_live_reader = 1;
				}

				int lockRc;
				if (LOCK_MUTEX(lockRc, env, rmutex))
					return lockRc;
				const unsigned int nr = ti->mti_numreaders;
				unsigned int slotIdx;
				for (slotIdx = 0; slotIdx < nr; slotIdx++)
					if (ti->mti_readers[slotIdx].mr_pid == 0)
						break;
				if (slotIdx == env->me_maxreaders) {
					UNLOCK_MUTEX(rmutex);
					return MDB_READERS_FULL;
				}
				r = &ti->mti_readers[slotIdx];
				/* Claim the reader slot, carefully since other code
				 * uses the reader table un-mutexed: First reset the
				 * slot, next publish it in mti_numreaders.  After
				 * that, it is safe for mdb_env_close() to touch it.
				 * When it will be closed, we can finally claim it.
				 */
				r->mr_pid = 0;
				r->mr_txnid = (txnid_t)-1;
				r->mr_tid = tid;
				unsigned int newNr = nr;
				if (slotIdx == nr)
					newNr = ++ti->mti_numreaders;
				env->me_close_readers.store(static_cast<int>(newNr), std::memory_order_relaxed);
				r->mr_pid = pid;
				UNLOCK_MUTEX(rmutex);

				new_notls = static_cast<int>(env->me_flags & MDB_NOTLS);
				if (!new_notls) {
					const int setspecificRc = pthread_setspecific(env->me_txkey, r);
					if (setspecificRc) {
						r->mr_pid = 0;
						return setspecificRc;
					}
				}
			}
			do /* LY: Retry on a race, ITS#7970. */
				r->mr_txnid = ti->mti_txnid;
			while(r->mr_txnid != ti->mti_txnid);
			if (!r->mr_txnid && (env->me_flags & MDB_RDONLY)) {
				meta = mdb_env_pick_meta(env);
				r->mr_txnid = meta->mm_txnid;
			} else {
				meta = env->me_metas[r->mr_txnid & 1];
			}
			txn->mt_txnid = r->mr_txnid;
			txn->mt_u.reader = r;
		}

	} else {
		/* Not yet touching txn == env->me_txn0, it may be active */
		if (ti) {
			int writeLockRc;
			if (LOCK_MUTEX(writeLockRc, env, env->me_wmutex))
				return writeLockRc;
			txn->mt_txnid = ti->mti_txnid;
			meta = env->me_metas[txn->mt_txnid & 1];
		} else {
			meta = mdb_env_pick_meta(env);
			txn->mt_txnid = meta->mm_txnid;
		}
		txn->mt_txnid++;
#if MDB_DEBUG
		if (txn->mt_txnid == mdb_debug_start)
			mdb_debug = MDB_DBG_INFO;
#endif
		txn->mt_child = nullptr;
		txn->mt_loose_pgs = nullptr;
		txn->mt_loose_count = 0;
		txn->mt_dirty_room = MDB_IDL_UM_MAX;
		txn->mt_u.dirty_list = env->me_dirty_list;
		txn->mt_u.dirty_list[0].mid = 0;
		txn->mt_free_pgs = env->me_free_pgs;
		txn->mt_free_pgs[0] = 0;
		txn->mt_spill_pgs = nullptr;
		env->me_txn = txn;
		memcpy(txn->mt_dbiseqs, env->me_dbiseqs, env->me_maxdbs * sizeof(unsigned int));
	}

	/* Copy the DB info and flags */
	memcpy(txn->mt_dbs, meta->mm_dbs, CORE_DBS * sizeof(MDB_db));

	/* Moved to here to avoid a data race in read TXNs */
	txn->mt_next_pgno = meta->mm_last_pg+1;
#ifdef MDB_VL32
	txn->mt_last_pgno = txn->mt_next_pgno - 1;
#endif

	txn->mt_flags = flags;

	/* Setup db info */
	txn->mt_numdbs = env->me_numdbs;
	for (unsigned int dbIdx = CORE_DBS; dbIdx < txn->mt_numdbs; dbIdx++) {
		const uint16_t dbFlags = env->me_dbflags[dbIdx];
		txn->mt_dbs[dbIdx].md_flags = dbFlags & PERSISTENT_FLAGS;
		txn->mt_dbflags[dbIdx] = (dbFlags & MDB_VALID) ? DB_VALID|DB_USRVALID|DB_STALE : 0;
	}
	txn->mt_dbflags[MAIN_DBI] = DB_VALID|DB_USRVALID;
	txn->mt_dbflags[FREE_DBI] = DB_VALID;

	int rc;
	if (env->me_flags & MDB_FATAL_ERROR) {
		DPUTS("environment had fatal error, must shutdown!");
		rc = MDB_PANIC;
	} else if (env->me_maxpg < txn->mt_next_pgno) {
		rc = MDB_MAP_RESIZED;
	} else {
		return MDB_SUCCESS;
	}
	mdb_txn_end(txn, new_notls /*0 or MDB_END_SLOT*/ | MDB_END_FAIL_BEGIN);
	return rc;
}

// Purpose: Reactivate a previously reset read-only transaction
// Public: Only valid for read-only transactions that were reset with mdb_txn_reset().
//         Returns 0 on success, EINVAL if txn is NULL or not a reset read-only txn.
// Internal: Validates txn state flags, then delegates to mdb_txn_renew0() for reinitialization.
int
mdb_txn_renew(MDB_txn *txn)
{
	if (!txn || !F_ISSET(txn->mt_flags, MDB_TXN_RDONLY|MDB_TXN_FINISHED))
		return EINVAL;

	const int rc = mdb_txn_renew0(txn);
	if (rc == MDB_SUCCESS) {
		DPRINTF(("renew txn %" Yu"%c %p on mdbenv %p, root page %" Yu,
			txn->mt_txnid, (txn->mt_flags & MDB_TXN_RDONLY) ? 'r' : 'w',
			(void *)txn, (void *)txn->mt_env, txn->mt_dbs[MAIN_DBI].md_root));
	}
	return rc;
}

/*============================================================================
 * Transaction Begin
 *============================================================================*/

// Purpose: Create a new transaction for database operations
// Public: parent=NULL for top-level txn, non-NULL for nested. flags: MDB_RDONLY for read-only.
//         Returns 0 on success, EACCES for write txn in RDONLY env, EINVAL/MDB_BAD_TXN for
//         invalid nested txn attempts, ENOMEM on allocation failure.
// Internal: Top-level write txns reuse preallocated env->me_txn0. Nested txns allocate MDB_ntxn,
//           save parent's freelist state, copy parent's me_pghead, and shadow parent's cursors.
//           Read-only txns allocate smaller struct (no cursors/dirty list).
int
mdb_txn_begin(MDB_env *env, MDB_txn *parent, unsigned int flags, MDB_txn **ret)
{
	MDB_txn *txn = nullptr;
	int rc, size, tsize;  /* size, tsize must be before goto renew */

	flags &= MDB_TXN_BEGIN_FLAGS;
	flags |= env->me_flags & MDB_WRITEMAP;

	if (env->me_flags & MDB_RDONLY & ~flags) /* write txn in RDONLY env */
		return EACCES;

	if (parent) {
		/* Nested transactions: Max 1 child, write txns only, no writemap */
		flags |= parent->mt_flags;
		if (flags & (MDB_RDONLY|MDB_WRITEMAP|MDB_TXN_BLOCKED)) {
			return (parent->mt_flags & MDB_TXN_RDONLY) ? EINVAL : MDB_BAD_TXN;
		}
		/* Child txns save MDB_pgstate and use own copy of cursors */
		size = static_cast<int>(env->me_maxdbs * (sizeof(MDB_db)+sizeof(MDB_cursor *)+1));
		size += tsize = sizeof(MDB_ntxn);
	} else if (flags & MDB_RDONLY) {
		size = static_cast<int>(env->me_maxdbs * (sizeof(MDB_db)+1));
		size += tsize = sizeof(MDB_txn);
	} else {
		/* Reuse preallocated write txn. However, do not touch it until
		 * mdb_txn_renew0() succeeds, since it currently may be active.
		 */
		txn = env->me_txn0;
		goto renew;
	}
	if ((txn = (MDB_txn *)calloc(1, size)) == nullptr) {
		DPRINTF(("calloc: %s", strerror(errno)));
		return ENOMEM;
	}
#ifdef MDB_VL32
	if (!parent) {
		txn->mt_rpages = malloc(MDB_TRPAGE_SIZE * sizeof(MDB_ID3));
		if (!txn->mt_rpages) {
			free(txn);
			return ENOMEM;
		}
		txn->mt_rpages[0].mid = 0;
		txn->mt_rpcheck = MDB_TRPAGE_SIZE/2;
	}
#endif
	txn->mt_dbxs = env->me_dbxs;	/* static */
	txn->mt_dbs = (MDB_db *) ((char *)txn + tsize);
	txn->mt_dbflags = (unsigned char *)txn + size - env->me_maxdbs;
	txn->mt_flags = flags;
	txn->mt_env = env;

	if (parent) {
		txn->mt_cursors = (MDB_cursor **)(txn->mt_dbs + env->me_maxdbs);
		txn->mt_dbiseqs = parent->mt_dbiseqs;
		txn->mt_u.dirty_list = (MDB_ID2L)malloc(sizeof(MDB_ID2)*MDB_IDL_UM_SIZE);
		if (!txn->mt_u.dirty_list ||
			!(txn->mt_free_pgs = mdb_midl_alloc(MDB_IDL_UM_MAX)))
		{
			free(txn->mt_u.dirty_list);
			free(txn);
			return ENOMEM;
		}
		txn->mt_txnid = parent->mt_txnid;
		txn->mt_dirty_room = parent->mt_dirty_room;
		txn->mt_u.dirty_list[0].mid = 0;
		txn->mt_spill_pgs = nullptr;
		txn->mt_next_pgno = parent->mt_next_pgno;
		parent->mt_flags |= MDB_TXN_HAS_CHILD;
		parent->mt_child = txn;
		txn->mt_parent = parent;
		txn->mt_numdbs = parent->mt_numdbs;
#ifdef MDB_VL32
		txn->mt_rpages = parent->mt_rpages;
#endif
		memcpy(txn->mt_dbs, parent->mt_dbs, txn->mt_numdbs * sizeof(MDB_db));
		/* Copy parent's mt_dbflags, but clear DB_NEW */
		for (unsigned int dbIdx = 0; dbIdx < txn->mt_numdbs; dbIdx++)
			txn->mt_dbflags[dbIdx] = parent->mt_dbflags[dbIdx] & ~DB_NEW;
		rc = 0;
		MDB_ntxn *const ntxn = (MDB_ntxn *)txn;
		ntxn->mnt_pgstate = env->me_pgstate; /* save parent me_pghead & co */
		if (env->me_pghead) {
			const int pgheadSize = (int)MDB_IDL_SIZEOF(env->me_pghead);
			env->me_pghead = mdb_midl_alloc((int)env->me_pghead[0]);
			if (env->me_pghead)
				memcpy(env->me_pghead, ntxn->mnt_pgstate.mf_pghead, pgheadSize);
			else
				rc = ENOMEM;
		}
		if (!rc)
			rc = mdb_cursor_shadow(parent, txn);
		if (rc)
			mdb_txn_end(txn, MDB_END_FAIL_BEGINCHILD);
	} else { /* MDB_RDONLY */
		txn->mt_dbiseqs = env->me_dbiseqs;
renew:
		rc = mdb_txn_renew0(txn);
	}
	if (rc) {
		if (txn != env->me_txn0) {
			/* mt_rpages is owned by parent */
			free(txn->mt_u.dirty_list);
			free(txn);
		}
	} else {
		txn->mt_flags |= flags;	/* could not change txn=me_txn0 earlier */
		*ret = txn;
		DPRINTF(("begin txn %" Yu"%c %p on mdbenv %p, root page %" Yu,
			txn->mt_txnid, (flags & MDB_RDONLY) ? 'r' : 'w',
			(void *) txn, (void *) env, txn->mt_dbs[MAIN_DBI].md_root));
	}
	MDB_TRACE(("%p, %p, %u = %p", env, parent, flags, txn));

	return rc;
}

/*============================================================================
 * Transaction Info
 *============================================================================*/

// Purpose: Get the environment handle associated with a transaction
// Public: Returns NULL if txn is NULL, otherwise returns txn->mt_env
// Internal: Simple accessor with null check
MDB_env *
mdb_txn_env(MDB_txn *txn)
{
	if(!txn) return nullptr;
	return txn->mt_env;
}

// Purpose: Get the transaction ID
// Public: Returns 0 if txn is NULL. For read txns, this is the snapshot ID (may be shared).
//         For write txns, this is unique and increments on each successful commit.
// Internal: Simple accessor with null check
mdb_size_t
mdb_txn_id(MDB_txn *txn)
{
    if(!txn) return 0;
    return txn->mt_txnid;
}

/*============================================================================
 * DBI Handle Management
 *============================================================================*/

// Purpose: Export or close DBI handles that were opened during this transaction
// Public: Internal function called by mdb_txn_end(). keep=1 on commit (export to env),
//         keep=0 on abort (close handles, free names, invalidate).
// Internal: Iterates mt_dbflags looking for DB_NEW flag. On commit, copies flags to env.
//           On abort, clears env's dbx entry, frees name string, bumps sequence number.
/** Export or close DBI handles opened in this txn. */
void
mdb_dbis_update(MDB_txn *txn, int keep)
{
	const MDB_dbi n = txn->mt_numdbs;
	MDB_env *const env = txn->mt_env;
	unsigned char *const tdbflags = txn->mt_dbflags;

	for (int i = static_cast<int>(n); --i >= CORE_DBS;) {
		if (tdbflags[i] & DB_NEW) {
			if (keep) {
				env->me_dbflags[i] = txn->mt_dbs[i].md_flags | MDB_VALID;
			} else {
				char *const ptr = (char *)env->me_dbxs[i].md_name.mv_data;
				if (ptr) {
					env->me_dbxs[i].md_name.mv_data = nullptr;
					env->me_dbxs[i].md_name.mv_size = 0;
					env->me_dbflags[i] = 0;
					env->me_dbiseqs[i]++;
					free(ptr);
				}
			}
		}
	}
	if (keep && env->me_numdbs < n)
		env->me_numdbs = n;
}

/*============================================================================
 * Transaction End/Cleanup
 *============================================================================*/

// Purpose: End a transaction with specified cleanup mode
// Public: Internal function. mode contains operation code (MDB_END_COMMITTED, MDB_END_ABORT, etc.)
//         plus flags (MDB_END_UPDATE, MDB_END_FREE, MDB_END_SLOT).
// Internal: Calls mdb_dbis_update() first. For read txns: releases reader slot. For write txns:
//           closes cursors, frees dirty list (non-WRITEMAP), frees spill list, restores parent
//           state if nested, releases write mutex if root txn. Frees txn struct unless me_txn0.
/** End a transaction, except successful commit of a nested transaction.
 * May be called twice for readonly txns: First reset it, then abort.
 * @param[in] txn the transaction handle to end
 * @param[in] mode why and how to end the transaction
 */
void
mdb_txn_end(MDB_txn *txn, unsigned mode)
{
	MDB_env	*const env = txn->mt_env;
#if MDB_DEBUG
	static const char *const names[] = MDB_END_NAMES;
#endif

	/* Export or close DBI handles opened in this txn */
	mdb_dbis_update(txn, static_cast<int>(mode & MDB_END_UPDATE));

	DPRINTF(("%s txn %" Yu"%c %p on mdbenv %p, root page %" Yu,
		names[mode & MDB_END_OPMASK],
		txn->mt_txnid, (txn->mt_flags & MDB_TXN_RDONLY) ? 'r' : 'w',
		(void *) txn, (void *)env, txn->mt_dbs[MAIN_DBI].md_root));

	if (F_ISSET(txn->mt_flags, MDB_TXN_RDONLY)) {
		if (txn->mt_u.reader) {
			txn->mt_u.reader->mr_txnid = (txnid_t)-1;
			if (!(env->me_flags & MDB_NOTLS)) {
				txn->mt_u.reader = nullptr; /* txn does not own reader */
			} else if (mode & MDB_END_SLOT) {
				txn->mt_u.reader->mr_pid = 0;
				txn->mt_u.reader = nullptr;
			} /* else txn owns the slot until it does MDB_END_SLOT */
		}
		txn->mt_numdbs = 0;		/* prevent further DBI activity */
		txn->mt_flags |= MDB_TXN_FINISHED;

	} else if (!F_ISSET(txn->mt_flags, MDB_TXN_FINISHED)) {
		pgno_t *const pghead = env->me_pghead;

		if (!(mode & MDB_END_UPDATE)) /* !(already closed cursors) */
			mdb_cursors_close(txn, 0);
		if (!(env->me_flags & MDB_WRITEMAP)) {
			mdb_dlist_free(txn);
		}

		txn->mt_numdbs = 0;
		txn->mt_flags = MDB_TXN_FINISHED;
		mdb_midl_free(txn->mt_spill_pgs);

		if (!txn->mt_parent) {
			mdb_midl_shrink(&txn->mt_free_pgs);
			env->me_free_pgs = txn->mt_free_pgs;
			/* me_pgstate: */
			env->me_pghead = nullptr;
			env->me_pglast = 0;

			env->me_txn = nullptr;
			mode = 0;	/* txn == env->me_txn0, do not free() it */

			/* The writer mutex was locked in mdb_txn_begin. */
			if (env->me_txns)
				UNLOCK_MUTEX(env->me_wmutex);
		} else {
			txn->mt_parent->mt_child = nullptr;
			txn->mt_parent->mt_flags &= ~MDB_TXN_HAS_CHILD;
			env->me_pgstate = ((MDB_ntxn *)txn)->mnt_pgstate;
			mdb_midl_free(txn->mt_free_pgs);
			free(txn->mt_u.dirty_list);
		}

		mdb_midl_free(pghead);
	}
#ifdef MDB_VL32
	if (!txn->mt_parent) {
		MDB_ID3L const el = env->me_rpages;
		MDB_ID3L const tl = txn->mt_rpages;
		const unsigned int pageCount = tl[0].mid;
		pthread_mutex_lock(&env->me_rpmutex);
		for (unsigned int pageIdx = 1; pageIdx <= pageCount; pageIdx++) {
			if (tl[pageIdx].mid & (MDB_RPAGE_CHUNK-1)) {
				/* tmp overflow pages that we didn't share in env */
				munmap(tl[pageIdx].mptr, tl[pageIdx].mcnt * env->me_psize);
			} else {
				const unsigned int searchIdx = mdb_mid3l_search(el, tl[pageIdx].mid);
				if (tl[pageIdx].mptr == el[searchIdx].mptr) {
					el[searchIdx].mref--;
				} else {
					/* another tmp overflow page */
					munmap(tl[pageIdx].mptr, tl[pageIdx].mcnt * env->me_psize);
				}
			}
		}
		pthread_mutex_unlock(&env->me_rpmutex);
		tl[0].mid = 0;
		if (mode & MDB_END_FREE)
			free(tl);
	}
#endif
	if (mode & MDB_END_FREE)
		free(txn);
}

// Purpose: Reset a read-only transaction, releasing reader slot but keeping handle for reuse
// Public: Only valid for read-only transactions. After reset, use mdb_txn_renew() to reactivate.
//         No-op if txn is NULL or not read-only.
// Internal: Calls mdb_txn_end() with MDB_END_RESET mode, which releases reader lock but
//           doesn't free the txn struct.
void
mdb_txn_reset(MDB_txn *txn)
{
	if (txn == nullptr)
		return;

	/* This call is only valid for read-only txns */
	if (!(txn->mt_flags & MDB_TXN_RDONLY))
		return;

	mdb_txn_end(txn, MDB_END_RESET);
}

/*============================================================================
 * Transaction Abort
 *============================================================================*/

// Purpose: Internal abort implementation that recursively aborts child transactions first
// Public: Internal function called by mdb_txn_abort()
// Internal: If txn has a child, recursively aborts it first. Then calls mdb_txn_end() with
//           abort flags to release resources, slots, and free the txn struct.
void
mdb_txn_abort_inner(MDB_txn *txn)
{
	if (txn == nullptr)
		return;

	if (txn->mt_child)
		mdb_txn_abort_inner(txn->mt_child);

	mdb_txn_end(txn, MDB_END_ABORT|MDB_END_SLOT|MDB_END_FREE);
}

// Purpose: Abort a transaction, discarding all changes
// Public: Safe to call with NULL txn. Recursively aborts any nested child transactions.
//         After abort, the txn handle is invalid and must not be reused.
// Internal: Wrapper that adds tracing, then delegates to mdb_txn_abort_inner().
void
mdb_txn_abort(MDB_txn *txn)
{
	MDB_TRACE(("%p", txn));
	mdb_txn_abort_inner(txn);
}

/*============================================================================
 * Transaction Commit
 *============================================================================*/

// Purpose: Internal commit implementation - persist transaction changes to database
// Public: Internal function called by mdb_txn_commit()
// Internal: For nested txns: merges dirty list, free pages, cursors, and DB state to parent,
//           then frees child. For root write txns: closes cursors, updates DB roots in MAIN_DBI,
//           saves freelist, flushes dirty pages to disk, syncs if required, writes new meta page.
//           Read-only txns just end with no persistence. Calls mdb_txn_abort_inner() on failure.
int
mdb_txn_commit_inner(MDB_txn *txn)
{
	if (txn == nullptr)
		return EINVAL;

	/* mdb_txn_end() mode for a commit which writes nothing */
	unsigned int end_mode = MDB_END_EMPTY_COMMIT|MDB_END_UPDATE|MDB_END_SLOT|MDB_END_FREE;

	if (txn->mt_child) {
		int rc = mdb_txn_commit_inner(txn->mt_child);
		if (rc) {
			mdb_txn_abort_inner(txn);
			return rc;
		}
	}

	MDB_env* env = txn->mt_env;

	if (F_ISSET(txn->mt_flags, MDB_TXN_RDONLY)) {
		mdb_txn_end(txn, end_mode);
		return MDB_SUCCESS;
	}

	if (txn->mt_flags & (MDB_TXN_FINISHED|MDB_TXN_ERROR)) {
		DPUTS("txn has failed/finished, can't commit");
		if (txn->mt_parent)
			txn->mt_parent->mt_flags |= MDB_TXN_ERROR;
		mdb_txn_abort_inner(txn);
		return MDB_BAD_TXN;
	}

	if (txn->mt_parent) {
		MDB_txn *const parent = txn->mt_parent;
		MDB_ID2L const dst = parent->mt_u.dirty_list;
		MDB_ID2L const src = txn->mt_u.dirty_list;

		/* Append our free list to parent's */
		int rc = mdb_midl_append_list(&parent->mt_free_pgs, txn->mt_free_pgs);
		if (rc) {
			mdb_txn_abort_inner(txn);
			return rc;
		}
		mdb_midl_free(txn->mt_free_pgs);
		/* Failures after this must either undo the changes
		 * to the parent or set MDB_TXN_ERROR in the parent.
		 */

		parent->mt_next_pgno = txn->mt_next_pgno;
		parent->mt_flags = txn->mt_flags;

		/* Merge our cursors into parent's and close them */
		mdb_cursors_close(txn, 1);

		/* Update parent's DB table. */
		memcpy(parent->mt_dbs, txn->mt_dbs, txn->mt_numdbs * sizeof(MDB_db));
		parent->mt_numdbs = txn->mt_numdbs;
		parent->mt_dbflags[FREE_DBI] = txn->mt_dbflags[FREE_DBI];
		parent->mt_dbflags[MAIN_DBI] = txn->mt_dbflags[MAIN_DBI];
		for (unsigned int dbIdx = CORE_DBS; dbIdx < txn->mt_numdbs; dbIdx++) {
			/* preserve parent's DB_NEW status */
			const unsigned int preservedNew = parent->mt_dbflags[dbIdx] & DB_NEW;
			parent->mt_dbflags[dbIdx] = txn->mt_dbflags[dbIdx] | preservedNew;
		}

		/* Variables for dirty/spill list merging - complex interdependencies */
		unsigned x, y, len, ps_len;
		MDB_IDL pspill;

		/* Remove anything in our dirty list from parent's spill list */
		if ((pspill = parent->mt_spill_pgs) && (ps_len = (unsigned)pspill[0])) {
			x = y = ps_len;
			pspill[0] = (pgno_t)-1;
			/* Mark our dirty pages as deleted in parent spill list */
			unsigned int srcLen = (unsigned)src[0].mid;
			for (unsigned int srcIdx = 1; srcIdx <= srcLen; srcIdx++) {
				const MDB_ID pn = src[srcIdx].mid << 1;
				while (pn > pspill[x])
					x--;
				if (pn == pspill[x]) {
					pspill[x] = 1;
					y = --x;
				}
			}
			/* Squash deleted pagenums if we deleted any */
			for (x=y; ++x <= ps_len; )
				if (!(pspill[x] & 1))
					pspill[++y] = pspill[x];
			pspill[0] = y;
		}

		/* Remove anything in our spill list from parent's dirty list */
		if (txn->mt_spill_pgs && txn->mt_spill_pgs[0]) {
			for (unsigned int spillIdx = 1; spillIdx <= txn->mt_spill_pgs[0]; spillIdx++) {
				MDB_ID pn = txn->mt_spill_pgs[spillIdx];
				if (pn & 1)
					continue;	/* deleted spillpg */
				pn >>= 1;
				unsigned int dstIdx = mdb_mid2l_search(dst, pn);
				if (dstIdx <= dst[0].mid && dst[dstIdx].mid == pn) {
					free(dst[dstIdx].mptr);
					while (dstIdx < dst[0].mid) {
						dst[dstIdx] = dst[dstIdx+1];
						dstIdx++;
					}
					dst[0].mid--;
				}
			}
		}

		/* Find len = length of merging our dirty list with parent's */
		x = (unsigned)dst[0].mid;
		dst[0].mid = 0;		/* simplify loops */
		if (parent->mt_parent) {
			len = x + (unsigned)src[0].mid;
			y = mdb_mid2l_search(src, dst[x].mid + 1) - 1;
			for (unsigned int mergeIdx = x; y && mergeIdx; y--) {
				const pgno_t yp = src[y].mid;
				while (yp < dst[mergeIdx].mid)
					mergeIdx--;
				if (yp == dst[mergeIdx].mid) {
					mergeIdx--;
					len--;
				}
			}
		} else { /* Simplify the above for single-ancestor case */
			len = MDB_IDL_UM_MAX - txn->mt_dirty_room;
		}
		/* Merge our dirty list with parent's */
		y = (unsigned)src[0].mid;
		unsigned int i = len;
		for (; y; dst[i--] = src[y--]) {
			const pgno_t yp = src[y].mid;
			while (yp < dst[x].mid)
				dst[i--] = dst[x--];
			if (yp == dst[x].mid)
				free(dst[x--].mptr);
		}
		mdb_tassert(txn, i == x);
		dst[0].mid = len;
		free(txn->mt_u.dirty_list);
		parent->mt_dirty_room = txn->mt_dirty_room;
		if (txn->mt_spill_pgs) {
			if (parent->mt_spill_pgs) {
				/* TODO: Prevent failure here, so parent does not fail */
				rc = mdb_midl_append_list(&parent->mt_spill_pgs, txn->mt_spill_pgs);
				if (rc)
					parent->mt_flags |= MDB_TXN_ERROR;
				mdb_midl_free(txn->mt_spill_pgs);
				mdb_midl_sort(parent->mt_spill_pgs);
			} else {
				parent->mt_spill_pgs = txn->mt_spill_pgs;
			}
		}

		/* Append our loose page list to parent's */
		MDB_page** lp;
		for (lp = &parent->mt_loose_pgs; *lp; lp = &NEXT_LOOSE_PAGE(*lp))
			;
		*lp = txn->mt_loose_pgs;
		parent->mt_loose_count += txn->mt_loose_count;

		parent->mt_child = nullptr;
		mdb_midl_free(((MDB_ntxn *)txn)->mnt_pgstate.mf_pghead);
		free(txn);
		return rc;
	}

	if (txn != env->me_txn) {
		DPUTS("attempt to commit unknown transaction");
		mdb_txn_abort_inner(txn);
		return EINVAL;
	}

	mdb_cursors_close(txn, 0);

	if (!txn->mt_u.dirty_list[0].mid &&
		!(txn->mt_flags & (MDB_TXN_DIRTY|MDB_TXN_SPILLS))) {
		mdb_txn_end(txn, end_mode);
		return MDB_SUCCESS;
	}

	DPRINTF(("committing txn %" Yu" %p on mdbenv %p, root page %" Yu,
	    txn->mt_txnid, (void*)txn, (void*)env, txn->mt_dbs[MAIN_DBI].md_root));

	/* Update DB root pointers */
	if (txn->mt_numdbs > CORE_DBS) {
		MDB_cursor mc;
		mdb_cursor_init(&mc, txn, MAIN_DBI, nullptr);
		MDB_val data;
		data.mv_size = sizeof(MDB_db);
		for (MDB_dbi dbi = CORE_DBS; dbi < txn->mt_numdbs; dbi++) {
			if (txn->mt_dbflags[dbi] & DB_DIRTY) {
				if (TXN_DBI_CHANGED(txn, dbi)) {
					mdb_txn_abort_inner(txn);
					return MDB_BAD_DBI;
				}
				data.mv_data = &txn->mt_dbs[dbi];
				int rc = mdb_cursor_put(&mc, &txn->mt_dbxs[dbi].md_name, &data,
					F_SUBDATA);
				if (rc) {
					mdb_txn_abort_inner(txn);
					return rc;
				}
			}
		}
	}

	{
		int rc = mdb_freelist_save(txn);
		if (rc) {
			mdb_txn_abort_inner(txn);
			return rc;
		}
	}

	mdb_midl_free(env->me_pghead);
	env->me_pghead = nullptr;
	mdb_midl_shrink(&txn->mt_free_pgs);

#if (MDB_DEBUG) > 2
	mdb_audit(txn);
#endif

	{
		int rc = mdb_page_flush(txn, 0);
		if (rc) {
			mdb_txn_abort_inner(txn);
			return rc;
		}
	}

	if (!F_ISSET(txn->mt_flags, MDB_TXN_NOSYNC)) {
		int rc = mdb_env_sync0(env, 0, txn->mt_next_pgno);
		if (rc) {
			mdb_txn_abort_inner(txn);
			return rc;
		}
	}

	{
		int rc = mdb_env_write_meta(txn);
		if (rc) {
			mdb_txn_abort_inner(txn);
			return rc;
		}
	}

	end_mode = MDB_END_COMMITTED|MDB_END_UPDATE;
	if (env->me_flags & MDB_PREVSNAPSHOT) {
		if (!(env->me_flags & MDB_NOLOCK)) {
			int excl;
			int rc = mdb_env_share_locks(env, &excl);
			if (rc) {
				mdb_txn_abort_inner(txn);
				return rc;
			}
		}
		env->me_flags ^= MDB_PREVSNAPSHOT;
	}

	mdb_txn_end(txn, end_mode);
	return MDB_SUCCESS;
}

// Purpose: Commit a transaction, persisting all changes to the database
// Public: Returns 0 on success. For read-only txns, equivalent to abort (no changes to persist).
//         For write txns, flushes to disk and updates meta page. After commit, txn handle is invalid.
// Internal: Wrapper that adds tracing, then delegates to mdb_txn_commit_inner().
int
mdb_txn_commit(MDB_txn *txn)
{
	MDB_TRACE(("%p", txn));
	return mdb_txn_commit_inner(txn);
}
