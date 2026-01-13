/** @file mdb_dbi.cpp
 *	@brief LMDB Database Handle (DBI) Operations
 *
 *	Implementation of database handle operations: opening/closing databases,
 *	setting comparison functions, retrieving statistics, and dropping databases.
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

#include "mdb_dbi.h"
#include "mdb_scope_exit.h"
#include "mdb_env.h"        /* For FDS_db, fds_table_stat0 */
#include "mdb_txn.h"        /* For FDS_txn, TXN_DBI_EXIST, TXN_DBI_CHANGED */
#include "mdb_cursor.h"     /* For FDS_cursor, cursor functions */
#include "mdb_xcursor.h"    /* For MDB_xcursor, mdb_xcursor_init1 */
#include "mdb_page.h"       /* For MDB_page, mdb_page_search, mdb_page_get */
#include "mdb_node.h"       /* For MDB_node, NODEPTR, F_SUBDATA, etc. */
#include "mdb_meta.h"       /* For MDB_db, MAIN_TID, CORE_DBS, etc. */
#include "mdb_util.h"       /* For comparison functions */
#include "mdb_btree.h"      /* For fds_cursor_copy */
#include "mdb_freelist.h"   /* For mdb_midl_* functions */

#if MDB_DEBUG
/** Format a data item for debug output.
 * Declared in mdb_env.cpp.
 */
char *mdb_dval(FDS_txn *txn, FDS_tid dbi, FDS_val *data, char *buf);
#endif

/*============================================================================
 * Cursor Tracking Macro
 *
 * This macro is used during fds_table_open to track temporary cursors.
 * It's also defined in mdb.cpp for use by mdb_btree.inc.
 *============================================================================*/

/* WITH_CURSOR_TRACKING now defined in mdb_cursor.h */

/*============================================================================
 * Default Comparison Function Setup
 *============================================================================*/

/** Set the default comparison functions for a database.
 * Called immediately after a database is opened to set the defaults.
 * The user can then override them with #fds_set_compare() or
 * #fds_set_dupsort().
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 * @param[in] dbi A database handle returned by #fds_table_open()
 */
// Purpose: Initialize key and data comparison functions based on database flags
// Public: Called automatically by fds_table_open; user can override with fds_set_compare/dupsort
// Internal: Maps REVERSEKEY->fds_cmp_memnr, INTEGERKEY->fds_cmp_cint, default->fds_cmp_memn
void
fds_default_cmp(FDS_txn *txn, FDS_tid dbi)
{
	const uint16_t f = txn->mt_dbs[dbi].md_flags;

	txn->mt_dbxs[dbi].md_cmp =
		(f & MDB_REVERSEKEY) ? fds_cmp_memnr :
		(f & MDB_INTEGERKEY) ? fds_cmp_cint  : fds_cmp_memn;

	txn->mt_dbxs[dbi].md_dcmp =
		!(f & MDB_DUPSORT) ? nullptr :
		((f & MDB_INTEGERDUP)
		 ? ((f & MDB_DUPFIXED)   ? fds_cmp_int   : fds_cmp_cint)
		 : ((f & MDB_REVERSEDUP) ? fds_cmp_memnr : fds_cmp_memn));
}

/*============================================================================
 * Database Open/Close Operations
 *============================================================================*/

// Purpose: Open named database within environment, creating if requested
// Public: Returns MDB_SUCCESS with *dbi set, or MDB_DBS_FULL, MDB_INCOMPATIBLE, MDB_NOTFOUND
// Internal: Searches MAIN_TID for DB record; allocates slot in txn arrays; sets default comparators
int fds_table_open(FDS_txn *txn, const char *name, unsigned int flags, FDS_tid *dbi)
{
	if (flags & ~VALID_FLAGS)
		return EINVAL;
	if (txn->mt_flags & MDB_TXN_BLOCKED)
		return MDB_BAD_TXN;

	/* main DB? */
	if (!name) {
		*dbi = MAIN_TID;
		if (flags & PERSISTENT_FLAGS) {
			const uint16_t f2 = flags & PERSISTENT_FLAGS;
			/* make sure flag changes get committed */
			if ((txn->mt_dbs[MAIN_TID].md_flags | f2) != txn->mt_dbs[MAIN_TID].md_flags) {
				txn->mt_dbs[MAIN_TID].md_flags |= f2;
				txn->mt_flags |= MDB_TXN_DIRTY;
			}
		}
		fds_default_cmp(txn, MAIN_TID);
		MDB_TRACE(("%p, (null), %u = %u", txn, flags, MAIN_TID));
		return MDB_SUCCESS;
	}

	if (txn->mt_dbxs[MAIN_TID].md_cmp == nullptr) {
		fds_default_cmp(txn, MAIN_TID);
	}

	/* Is the DB already open? */
	const size_t len = strlen(name);
	unsigned int unused = 0;
	for (FDS_tid i = CORE_DBS; i < txn->mt_numdbs; i++) {
		if (!txn->mt_dbxs[i].md_name.mv_size) {
			/* Remember this free slot */
			if (!unused) unused = i;
			continue;
		}
		if (len == txn->mt_dbxs[i].md_name.mv_size &&
			!strncmp(name, (const char *)txn->mt_dbxs[i].md_name.mv_data, len)) {
			*dbi = i;
			return MDB_SUCCESS;
		}
	}

	/* If no free slot and max hit, fail */
	if (!unused && txn->mt_numdbs >= txn->mt_env->me_maxdbs)
		return MDB_DBS_FULL;

	/* Cannot mix named databases with some mainDB flags */
	if (txn->mt_dbs[MAIN_TID].md_flags & (MDB_DUPSORT|MDB_INTEGERKEY))
		return (flags & MDB_CREATE) ? MDB_INCOMPATIBLE : MDB_NOTFOUND;

	/* Find the DB info */
	int dbflag = DB_NEW|DB_VALID|DB_USRVALID;
	FDS_val key;
	key.mv_size = len;
	key.mv_data = (void *)name;
	FDS_cursor mc;
	fds_cursor_init(&mc, txn, MAIN_TID, nullptr);
	FDS_val data;
	int exact = 0;
	int rc = fds_cursor_set(&mc, &key, &data, MDB_SET, &exact);
	if (rc == MDB_SUCCESS) {
		/* make sure this is actually a DB */
		MDB_node *const node = NODEPTR(mc.mc_pg[mc.mc_top], mc.mc_ki[mc.mc_top]);
		if ((node->mn_flags & (F_DUPDATA|F_SUBDATA)) != F_SUBDATA)
			return MDB_INCOMPATIBLE;
	} else {
		if (rc != MDB_NOTFOUND || !(flags & MDB_CREATE))
			return rc;
		if (F_ISSET(txn->mt_flags, MDB_TXN_RDONLY))
			return EACCES;
	}

	/* Done here so we cannot fail after creating a new DB */
	char *const namedup = mdb_strdup(name);
	if (namedup == nullptr)
		return ENOMEM;

	if (rc) {
		/* MDB_NOTFOUND and MDB_CREATE: Create new DB */
		MDB_db dummy;
		memset(&dummy, 0, sizeof(dummy));
		dummy.md_root = P_INVALID;
		dummy.md_flags = flags & PERSISTENT_FLAGS;
		data.mv_size = sizeof(MDB_db);
		data.mv_data = &dummy;
		WITH_CURSOR_TRACKING(mc,
			rc = fds_cursor_put_inner(&mc, &key, &data, F_SUBDATA));
		dbflag |= DB_DIRTY;
	}

	if (rc) {
		free(namedup);
	} else {
		/* Got info, register DBI in this txn */
		const unsigned int slot = unused ? unused : txn->mt_numdbs;
		txn->mt_dbxs[slot].md_name.mv_data = namedup;
		txn->mt_dbxs[slot].md_name.mv_size = len;
		txn->mt_dbxs[slot].md_rel = nullptr;
		txn->mt_dbflags[slot] = dbflag;
		/* txn-> and env-> are the same in read txns, use
		 * tmp variable to avoid undefined assignment
		 */
		const unsigned int seq = ++txn->mt_env->me_dbiseqs[slot];
		txn->mt_dbiseqs[slot] = seq;

		memcpy(&txn->mt_dbs[slot], data.mv_data, sizeof(MDB_db));
		*dbi = slot;
		fds_default_cmp(txn, slot);
		if (!unused) {
			txn->mt_numdbs++;
		}
		MDB_TRACE(("%p, %s, %u = %u", txn, name, flags, slot));
	}

	return rc;
}

// Purpose: Close database handle, invalidating it across all transactions
// Public: Only for named DBs (dbi >= CORE_DBS); safe to call multiple times
// Internal: Frees name string, clears dbx entry, increments sequence to invalidate cached handles
void fds_table_close(FDS_db *env, FDS_tid dbi)
{
	if (dbi < CORE_DBS || dbi >= env->me_maxdbs)
		return;
	char *const ptr = (char *)env->me_dbxs[dbi].md_name.mv_data;
	/* If there was no name, this was already closed */
	if (ptr) {
		MDB_TRACE(("%p, %u", env, dbi));
		env->me_dbxs[dbi].md_name.mv_data = nullptr;
		env->me_dbxs[dbi].md_name.mv_size = 0;
		env->me_dbflags[dbi] = 0;
		env->me_dbiseqs[dbi]++;
		free(ptr);
	}
}

// Purpose: Retrieve persistent flags for database (DUPSORT, INTEGERKEY, etc.)
// Public: Returns MDB_SUCCESS with *flags set, or EINVAL if DBI invalid
// Internal: Masks with PERSISTENT_FLAGS to exclude internal-only flags
int fds_table_flags(FDS_txn *txn, FDS_tid dbi, unsigned int *flags)
{
	/* We could return the flags for the FREE_TID too but what's the point? */
	if (!TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;
	*flags = txn->mt_dbs[dbi].md_flags & PERSISTENT_FLAGS;
	return MDB_SUCCESS;
}

/*============================================================================
 * Database Statistics
 *============================================================================*/

// Purpose: Get database statistics (page counts, depth, entry count)
// Public: Returns MDB_SUCCESS with arg populated, or EINVAL/MDB_BAD_TXN
// Internal: Handles stale DBs by re-reading root via cursor; delegates to fds_table_stat0
int ESECT
fds_table_stat(FDS_txn *txn, FDS_tid dbi, FDS_stat *arg)
{
	if (!arg || !TXN_DBI_EXIST(txn, dbi, DB_VALID))
		return EINVAL;

	if (txn->mt_flags & MDB_TXN_BLOCKED)
		return MDB_BAD_TXN;

	if (txn->mt_dbflags[dbi] & DB_STALE) {
		FDS_cursor mc;
		MDB_xcursor mx;
		/* Stale, must read the DB's root. cursor_init does it for us. */
		fds_cursor_init(&mc, txn, dbi, &mx);
	}
	return fds_table_stat0(txn->mt_env, &txn->mt_dbs[dbi], arg);
}

/*============================================================================
 * Comparison Function Setters
 *============================================================================*/

// Purpose: Set custom key comparison function for database
// Public: Returns MDB_SUCCESS or EINVAL; must call before any data access
// Internal: Stores function pointer in txn->mt_dbxs[dbi].md_cmp
int fds_set_compare(FDS_txn *txn, FDS_tid dbi, FDS_cmp_func *cmp)
{
	if (!TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	txn->mt_dbxs[dbi].md_cmp = cmp;
	return MDB_SUCCESS;
}

// Purpose: Set custom duplicate value comparison function for DUPSORT database
// Public: Returns MDB_SUCCESS or EINVAL; only effective for databases with MDB_DUPSORT
// Internal: Stores function pointer in txn->mt_dbxs[dbi].md_dcmp
int fds_set_dupsort(FDS_txn *txn, FDS_tid dbi, FDS_cmp_func *cmp)
{
	if (!TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	txn->mt_dbxs[dbi].md_dcmp = cmp;
	return MDB_SUCCESS;
}

// Purpose: Set relocation callback for fixed-address database items
// Public: Returns MDB_SUCCESS or EINVAL; callback invoked when data moves in memory
// Internal: Stores function pointer in txn->mt_dbxs[dbi].md_rel
int fds_set_relfunc(FDS_txn *txn, FDS_tid dbi, FDS_rel_func *rel)
{
	if (!TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	txn->mt_dbxs[dbi].md_rel = rel;
	return MDB_SUCCESS;
}

// Purpose: Set context pointer passed to relocation callback
// Public: Returns MDB_SUCCESS or EINVAL; used with fds_set_relfunc
// Internal: Stores context pointer in txn->mt_dbxs[dbi].md_relctx
int fds_set_relctx(FDS_txn *txn, FDS_tid dbi, void *ctx)
{
	if (!TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	txn->mt_dbxs[dbi].md_relctx = ctx;
	return MDB_SUCCESS;
}

/*============================================================================
 * Database Drop Operations
 *============================================================================*/

/** Add all the DB's pages to the free list.
 * @param[in] mc Cursor on the DB to free.
 * @param[in] subs non-Zero to check for sub-DBs in this DB.
 * @return 0 on success, non-zero on failure.
 */
// Purpose: Traverse database B-tree and add all pages to free list for reuse
// Public: Returns MDB_SUCCESS or error; used internally by fds_table_drop
// Internal: Handles overflow pages, recursively processes sub-DBs, skips leaves when possible
int
fds_table_drop0(FDS_cursor *mc, int subs)
{
	int rc = mdb_page_search(mc, nullptr, MDB_PS_FIRST);
	if (rc == MDB_SUCCESS) {
		FDS_txn *const txn = mc->mc_txn;
		FDS_cursor mx;

		/* DUPSORT sub-DBs have no ovpages/DBs. Omit scanning leaves.
		 * This also avoids any P_LEAF2 pages, which have no nodes.
		 * Also if the DB doesn't have sub-DBs and has no overflow
		 * pages, omit scanning leaves.
		 */
		if ((mc->mc_flags & C_SUB) ||
			(!subs && !mc->mc_db->md_overflow_pages))
			fds_cursor_pop(mc);

		fds_cursor_copy(mc, &mx);
#ifdef MDB_VL32
		/* bump refcount for mx's pages */
		for (unsigned int refIdx = 0; refIdx < mc->mc_snum; refIdx++)
			mdb_page_get(&mx, mc->mc_pg[refIdx]->mp_pgno, &mx.mc_pg[refIdx], NULL);
#endif
		auto mx_guard = mdb::make_scope_exit([&]{
			/* drop refcount for mx's pages */
			MDB_CURSOR_UNREF(&mx, 0);
		});

		while (mc->mc_snum > 0) {
			MDB_page *const mp = mc->mc_pg[mc->mc_top];
			const unsigned int n = NUMKEYS(mp);
			unsigned int i = 0;
			bool do_pop = false;
			if (IS_LEAF(mp)) {
				for (i = 0; i < n; i++) {
					MDB_node *const ni = NODEPTR(mp, i);
					if (ni->mn_flags & F_BIGDATA) {
						MDB_page *omp = nullptr;
						pgno_t pg;
						memcpy(&pg, NODEDATA(ni), sizeof(pg));
						rc = mdb_page_get(mc, pg, &omp, nullptr);
						if (rc != 0) {
							txn->mt_flags |= MDB_TXN_ERROR;
							mc->mc_flags &= ~C_INITIALIZED;
							return rc;
						}
						mdb_cassert(mc, IS_OVERFLOW(omp));
						rc = mdb_midl_append_range(&txn->mt_free_pgs,
							pg, omp->mp_pages);
						if (rc) {
							txn->mt_flags |= MDB_TXN_ERROR;
							mc->mc_flags &= ~C_INITIALIZED;
							return rc;
						}
						mc->mc_db->md_overflow_pages -= omp->mp_pages;
						if (!mc->mc_db->md_overflow_pages && !subs)
							break;
					} else if (subs && (ni->mn_flags & F_SUBDATA)) {
						mdb_xcursor_init1(mc, ni);
						rc = fds_table_drop0(&mc->mc_xcursor->mx_cursor, 0);
						if (rc) {
							txn->mt_flags |= MDB_TXN_ERROR;
							mc->mc_flags &= ~C_INITIALIZED;
							return rc;
						}
					}
				}
				if (!subs && !mc->mc_db->md_overflow_pages)
					do_pop = true;
			} else {
				rc = mdb_midl_need(&txn->mt_free_pgs, n);
				if (rc != 0) {
					txn->mt_flags |= MDB_TXN_ERROR;
					mc->mc_flags &= ~C_INITIALIZED;
					return rc;
				}
				for (i = 0; i < n; i++) {
					MDB_node *const ni = NODEPTR(mp, i);
					const pgno_t pg = NODEPGNO(ni);
					/* free it */
					mdb_midl_xappend(txn->mt_free_pgs, pg);
				}
			}
			if (!mc->mc_top)
				break;
			if (!do_pop) {
				mc->mc_ki[mc->mc_top] = i;
				rc = fds_cursor_sibling(mc, 1);
				if (rc) {
					if (rc != MDB_NOTFOUND) {
						txn->mt_flags |= MDB_TXN_ERROR;
						mc->mc_flags &= ~C_INITIALIZED;
						return rc;
					}
					/* no more siblings, go back to beginning
					 * of previous level.
					 */
					do_pop = true;
				}
			}
			if (do_pop) {
				fds_cursor_pop(mc);
				mc->mc_ki[0] = 0;
				for (unsigned int level = 1; level < mc->mc_snum; level++) {
					mc->mc_ki[level] = 0;
					mc->mc_pg[level] = mx.mc_pg[level];
				}
			}
		}
		/* free it */
		rc = mdb_midl_append(&txn->mt_free_pgs, mc->mc_db->md_root);
		if (rc)
			txn->mt_flags |= MDB_TXN_ERROR;
	} else if (rc == MDB_NOTFOUND) {
		rc = MDB_SUCCESS;
	}
	mc->mc_flags &= ~C_INITIALIZED;
	return rc;
}

// Purpose: Empty database contents, optionally deleting the database itself
// Public: del=0 empties DB; del=1 empties and removes from environment; returns MDB_SUCCESS or error
// Internal: Opens cursor, calls fds_table_drop0, invalidates cursors; if del=1, removes record from MAIN_TID
int fds_table_drop(FDS_txn *txn, FDS_tid dbi, int del)
{
	if ((unsigned)del > 1 || !TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
		return EINVAL;

	if (F_ISSET(txn->mt_flags, MDB_TXN_RDONLY))
		return EACCES;

	if (TXN_DBI_CHANGED(txn, dbi))
		return MDB_BAD_DBI;

	FDS_cursor *mc = nullptr;
	int rc = fds_cursor_open(txn, dbi, &mc);
	if (rc)
		return rc;

	auto cursor_guard = mdb::make_scope_exit([&]{
		fds_cursor_close(mc);
	});

	MDB_TRACE(("%u, %d", dbi, del));
	rc = fds_table_drop0(mc, mc->mc_db->md_flags & MDB_DUPSORT);
	/* Invalidate the dropped DB's cursors */
	for (FDS_cursor *m2 = txn->mt_cursors[dbi]; m2; m2 = m2->mc_next)
		m2->mc_flags &= ~(C_INITIALIZED|C_EOF);
	if (rc)
		return rc;

	/* Can't delete the main DB */
	if (del && dbi >= CORE_DBS) {
		rc = fds_del0(txn, MAIN_TID, &mc->mc_dbx->md_name, nullptr, F_SUBDATA);
		if (!rc) {
			txn->mt_dbflags[dbi] = DB_STALE;
			fds_table_close(txn->mt_env, dbi);
		} else {
			txn->mt_flags |= MDB_TXN_ERROR;
		}
	} else {
		/* reset the DB record, mark it dirty */
		txn->mt_dbflags[dbi] |= DB_DIRTY;
		txn->mt_dbs[dbi].md_depth = 0;
		txn->mt_dbs[dbi].md_branch_pages = 0;
		txn->mt_dbs[dbi].md_leaf_pages = 0;
		txn->mt_dbs[dbi].md_overflow_pages = 0;
		txn->mt_dbs[dbi].md_entries = 0;
		txn->mt_dbs[dbi].md_root = P_INVALID;

		txn->mt_flags |= MDB_TXN_DIRTY;
	}
	return rc;
}

/*============================================================================
 * Internal Delete Operation
 *============================================================================*/

// Purpose: Internal delete implementation for single key or key+data deletion
// Public: Returns MDB_SUCCESS, MDB_NOTFOUND, or error; used by fds_del and fds_table_drop
// Internal: Creates temporary cursor, searches for item, links cursor for rebalance tracking
int
fds_del0(FDS_txn *txn, FDS_tid dbi,
	FDS_val *key, FDS_val *data, unsigned flags)
{
	DKBUF;
	DPRINTF(("====> delete db %u key [%s]", dbi, DKEY(key)));

	MDB_xcursor mx;
	FDS_cursor mc;
	fds_cursor_init(&mc, txn, dbi, &mx);

	FDS_val rdata;  /* Must be at function scope - xdata may point to it */
	FDS_val *xdata = nullptr;
	FDS_cursor_op op;
	if (data) {
		op = MDB_GET_BOTH;
		rdata = *data;
		xdata = &rdata;
	} else {
		op = MDB_SET;
		flags |= MDB_NODUPDATA;
	}

	int exact = 0;
	const int searchRc = fds_cursor_set(&mc, key, xdata, op, &exact);
	if (searchRc == 0) {
		/* let mdb_page_split know about this cursor if needed:
		 * delete will trigger a rebalance; if it needs to move
		 * a node from one page to another, it will have to
		 * update the parent's separator key(s). If the new sepkey
		 * is larger than the current one, the parent page may
		 * run out of space, triggering a split. We need this
		 * cursor to be consistent until the end of the rebalance.
		 */
		mc.mc_next = txn->mt_cursors[dbi];
		txn->mt_cursors[dbi] = &mc;
		const int delRc = fds_cursor_del_inner(&mc, flags);
		txn->mt_cursors[dbi] = mc.mc_next;
		return delRc;
	}
	return searchRc;
}
