// dbi.cpp
// FDS Database Handle (DBI) Operations
//
// Implementation of database handle operations: opening/closing databases,
// setting comparison functions, retrieving statistics, and dropping databases.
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

#include "dbi.h"
#include "scope_exit.h"
#include "env.h"        /* For fds::db, table_stat0 */
#include "txn.h"        /* For fds::txn, TXN_DBI_EXIST, TXN_DBI_CHANGED */
#include "cursor.h"     /* For fds::cursor, cursor functions */
#include "xcursor.h"    /* For FDS_xcursor, xcursor_init1 */
#include "page.h"       /* For FDS_page, page_search, page_get */
#include "node.h"       /* For FDS_node, NODEPTR, NodeFlags, etc. */
#include "meta.h"       /* For fds::internal::dbi, MAIN_TID, CORE_DBS, etc. */
#include "util.h"       /* For comparison functions */
#include "btree.h"      /* For cursor_copy */
#include "freelist.h"   /* For midl_* functions */

// Bring internal namespace into scope for implementation
using namespace fds::internal;

#if FDS_DEBUG
// Format a data item for debug output.
// Declared in mdb_env.cpp.
char *dval(fds::txn *txn, fds::tid dbi, fds::val *data, char *buf);
#endif

/*============================================================================
 * Cursor Tracking Macro
 *
 * This macro is used during fds_table_open to track temporary cursors.
 * It's also defined in mdb.cpp for use by mdb_btree.inc.
 *============================================================================*/

/* WITH_CURSOR_TRACKING now defined in mdb_cursor.h */

namespace fds::internal {

/*============================================================================
 * Default Comparison Function Setup
 *============================================================================*/

// Purpose: Initialize key and data comparison functions based on database flags
// Public: Called automatically by fds_table_open; user can override with fds_set_compare/dupsort
// Internal: Maps REVERSEKEY->cmp_memnr, INTEGERKEY->cmp_cint, default->cmp_memn
void
default_cmp(fds::txn *txn, fds::tid dbi)
{
	const uint16_t f = txn->mt_dbs[dbi].md_flags;

	txn->mt_dbxs[dbi].md_cmp =
		(f & static_cast<uint16_t>(fds::TableFlags::ReverseKey)) ? cmp_memnr :
		(f & static_cast<uint16_t>(fds::TableFlags::IntegerKey)) ? cmp_cint  : cmp_memn;

	txn->mt_dbxs[dbi].md_dcmp =
		!(f & static_cast<uint16_t>(fds::TableFlags::DupSort)) ? nullptr :
		((f & static_cast<uint16_t>(fds::TableFlags::IntegerDup))
		 ? ((f & static_cast<uint16_t>(fds::TableFlags::DupFixed))   ? cmp_int   : cmp_cint)
		 : ((f & static_cast<uint16_t>(fds::TableFlags::ReverseDup)) ? cmp_memnr : cmp_memn));
}

} // namespace fds::internal

/*============================================================================
 * Database Open/Close Operations
 *============================================================================*/

namespace fds {

// Purpose: Open named database within environment, creating if requested
// Public: Returns fds::Error::Success with *dbi set, or fds::Error::DbsFull, fds::Error::Incompatible, fds::Error::NotFound
// Internal: Searches MAIN_TID for DB record; allocates slot in txn arrays; sets default comparators
int table_open(txn *txn, const char *name, unsigned int flags, tid *dbi)
{
	if (flags & ~VALID_FLAGS)
		return EINVAL;
	if (txn->mt_flags & static_cast<unsigned>(TxnFlags::Blocked))
		return static_cast<int>(fds::Error::BadTxn);

	/* main DB? */
	if (!name) {
		*dbi = MAIN_TID;
		if (flags & PERSISTENT_FLAGS) {
			const uint16_t f2 = flags & PERSISTENT_FLAGS;
			/* make sure flag changes get committed */
			if ((txn->mt_dbs[MAIN_TID].md_flags | f2) != txn->mt_dbs[MAIN_TID].md_flags) {
				txn->mt_dbs[MAIN_TID].md_flags |= f2;
				txn->mt_flags |= static_cast<unsigned>(TxnFlags::Dirty);
			}
		}
		default_cmp(txn, MAIN_TID);
		FDS_TRACE(("%p, (null), %u = %u", txn, flags, MAIN_TID));
		return static_cast<int>(fds::Error::Success);
	}

	if (txn->mt_dbxs[MAIN_TID].md_cmp == nullptr) {
		default_cmp(txn, MAIN_TID);
	}

	/* Is the DB already open? */
	const size_t len = strlen(name);
	unsigned int unused = 0;
	for (fds::tid i = CORE_DBS; i < txn->mt_numdbs; i++) {
		if (!txn->mt_dbxs[i].md_name.mv_size) {
			/* Remember this free slot */
			if (!unused) unused = i;
			continue;
		}
		if (len == txn->mt_dbxs[i].md_name.mv_size &&
			!strncmp(name, (const char *)txn->mt_dbxs[i].md_name.mv_data, len)) {
			*dbi = i;
			return static_cast<int>(fds::Error::Success);
		}
	}

	/* If no free slot and max hit, fail */
	if (!unused && txn->mt_numdbs >= txn->mt_env->me_maxdbs)
		return static_cast<int>(fds::Error::DbsFull);

	/* Cannot mix named databases with some mainDB flags */
	if (txn->mt_dbs[MAIN_TID].md_flags & (static_cast<uint16_t>(fds::TableFlags::DupSort)|static_cast<uint16_t>(fds::TableFlags::IntegerKey)))
		return (flags & static_cast<unsigned>(fds::TableFlags::Create)) ? static_cast<int>(fds::Error::Incompatible) : static_cast<int>(fds::Error::NotFound);

	/* Find the DB info */
	int dbflag = static_cast<unsigned char>(DbStateFlags::New)|static_cast<unsigned char>(DbStateFlags::Valid)|static_cast<unsigned char>(DbStateFlags::UsrValid);
	fds::val key;
	key.mv_size = len;
	key.mv_data = (void *)name;
	fds::cursor mc;
	fds::internal::cursor_init(&mc, txn, MAIN_TID, nullptr);
	fds::val data;
	int exact = 0;
	int rc = fds::internal::cursor_set(&mc, &key, &data, fds::CursorOp::Set, &exact);
	if (rc == static_cast<int>(fds::Error::Success)) {
		/* make sure this is actually a DB */
		FDS_node *const node = NODEPTR(mc.mc_pg[mc.mc_top], mc.mc_ki[mc.mc_top]);
		if (nodeIsDupData(node) || !nodeIsSubData(node))
			return static_cast<int>(fds::Error::Incompatible);
	} else {
		if (rc != static_cast<int>(fds::Error::NotFound) || !(flags & static_cast<unsigned>(fds::TableFlags::Create)))
			return rc;
		if (F_ISSET(txn->mt_flags, static_cast<unsigned>(TxnFlags::RdOnly)))
			return EACCES;
	}

	/* Done here so we cannot fail after creating a new DB */
	char *const namedup = fds_strdup(name);
	if (namedup == nullptr)
		return ENOMEM;

	if (rc) {
		/* fds::Error::NotFound and TableFlags::Create: Create new DB */
		FDS_dbi dummy;
		memset(&dummy, 0, sizeof(dummy));
		dummy.md_root = P_INVALID;
		dummy.md_flags = flags & PERSISTENT_FLAGS;
		data.mv_size = sizeof(FDS_dbi);
		data.mv_data = &dummy;
		WITH_CURSOR_TRACKING(mc,
			rc = fds::internal::cursor_put_inner(&mc, &key, &data, fromNodeFlags(NodeFlags::SubData)));
		dbflag |= static_cast<unsigned char>(DbStateFlags::Dirty);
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

		memcpy(&txn->mt_dbs[slot], data.mv_data, sizeof(FDS_dbi));
		*dbi = slot;
		default_cmp(txn, slot);
		if (!unused) {
			txn->mt_numdbs++;
		}
		FDS_TRACE(("%p, %s, %u = %u", txn, name, flags, slot));
	}

	return rc;
}

// Purpose: Close database handle, invalidating it across all transactions
// Public: Only for named DBs (dbi >= CORE_DBS); safe to call multiple times
// Internal: Frees name string, clears dbx entry, increments sequence to invalidate cached handles
void table_close(db *env, tid dbi)
{
	if (dbi < CORE_DBS || dbi >= env->me_maxdbs)
		return;
	char *const ptr = (char *)env->me_dbxs[dbi].md_name.mv_data;
	/* If there was no name, this was already closed */
	if (ptr) {
		FDS_TRACE(("%p, %u", env, dbi));
		env->me_dbxs[dbi].md_name.mv_data = nullptr;
		env->me_dbxs[dbi].md_name.mv_size = 0;
		env->me_dbflags[dbi] = 0;
		env->me_dbiseqs[dbi]++;
		free(ptr);
	}
}

// Purpose: Retrieve persistent flags for database (DUPSORT, INTEGERKEY, etc.)
// Public: Returns fds::Error::Success with *flags set, or EINVAL if DBI invalid
// Internal: Masks with PERSISTENT_FLAGS to exclude internal-only flags
int table_flags(txn *txn, tid dbi, unsigned int *flags)
{
	/* We could return the flags for the FREE_TID too but what's the point? */
	if (!TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;
	*flags = txn->mt_dbs[dbi].md_flags & PERSISTENT_FLAGS;
	return static_cast<int>(fds::Error::Success);
}

/*============================================================================
 * Database Statistics
 *============================================================================*/

// Purpose: Get database statistics (page counts, depth, entry count)
// Public: Returns fds::Error::Success with arg populated, or EINVAL/fds::Error::BadTxn
// Internal: Handles stale DBs by re-reading root via cursor; delegates to table_stat0
int ESECT
table_stat(txn *txn, tid dbi, stat *arg)
{
	if (!arg || !TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::Valid)))
		return EINVAL;

	if (txn->mt_flags & static_cast<unsigned>(TxnFlags::Blocked))
		return static_cast<int>(fds::Error::BadTxn);

	if (txn->mt_dbflags[dbi] & static_cast<unsigned char>(DbStateFlags::Stale)) {
		fds::cursor mc;
		fds::internal::FDS_xcursor mx;
		/* Stale, must read the DB's root. cursor_init does it for us. */
		cursor_init(&mc, txn, dbi, &mx);
	}
	return fds::internal::table_stat0(txn->mt_env, &txn->mt_dbs[dbi], arg);
}

/*============================================================================
 * Comparison Function Setters
 *============================================================================*/

// Purpose: Set custom key comparison function for database
// Public: Returns fds::Error::Success or EINVAL; must call before any data access
// Internal: Stores function pointer in txn->mt_dbxs[dbi].md_cmp
int set_compare(txn *txn, tid dbi, cmp_func *cmp)
{
	if (!TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	txn->mt_dbxs[dbi].md_cmp = cmp;
	return static_cast<int>(fds::Error::Success);
}

// Purpose: Set custom duplicate value comparison function for DUPSORT database
// Public: Returns fds::Error::Success or EINVAL; only effective for databases with TableFlags::DupSort
// Internal: Stores function pointer in txn->mt_dbxs[dbi].md_dcmp
int set_dupsort(txn *txn, tid dbi, cmp_func *cmp)
{
	if (!TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	txn->mt_dbxs[dbi].md_dcmp = cmp;
	return static_cast<int>(fds::Error::Success);
}

// Purpose: Set relocation callback for fixed-address database items
// Public: Returns fds::Error::Success or EINVAL; callback invoked when data moves in memory
// Internal: Stores function pointer in txn->mt_dbxs[dbi].md_rel
int set_relfunc(txn *txn, tid dbi, rel_func *rel)
{
	if (!TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	txn->mt_dbxs[dbi].md_rel = rel;
	return static_cast<int>(fds::Error::Success);
}

// Purpose: Set context pointer passed to relocation callback
// Public: Returns fds::Error::Success or EINVAL; used with fds_set_relfunc
// Internal: Stores context pointer in txn->mt_dbxs[dbi].md_relctx
int set_relctx(txn *txn, tid dbi, void *ctx)
{
	if (!TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	txn->mt_dbxs[dbi].md_relctx = ctx;
	return static_cast<int>(fds::Error::Success);
}

} // namespace fds

/*============================================================================
 * Database Drop Operations
 *============================================================================*/

namespace fds::internal {

// Purpose: Traverse database B-tree and add all pages to free list for reuse
// Public: Returns fds::Error::Success or error; used internally by fds_table_drop
// Internal: Handles overflow pages, recursively processes sub-DBs, skips leaves when possible
int
table_drop0(fds::cursor *mc, int subs)
{
	int rc = page_search(mc, nullptr, FDS_PS_FIRST);
	if (rc == static_cast<int>(fds::Error::Success)) {
		fds::txn *const txn = mc->mc_txn;
		fds::cursor mx;

		/* DUPSORT sub-DBs have no ovpages/DBs. Omit scanning leaves.
		 * This also avoids any P_LEAF2 pages, which have no nodes.
		 * Also if the DB doesn't have sub-DBs and has no overflow
		 * pages, omit scanning leaves.
		 */
		if ((mc->mc_flags & CursorFlags::Sub) ||
			(!subs && !mc->mc_db->md_overflow_pages))
			cursor_pop(mc);

		fds::internal::cursor_copy(mc, &mx);
#ifdef FDS_VL32
		/* bump refcount for mx's pages */
		for (unsigned int refIdx = 0; refIdx < mc->mc_snum; refIdx++)
			page_get(&mx, mc->mc_pg[refIdx]->mp_pgno, &mx.mc_pg[refIdx], NULL);
#endif
		auto mx_guard = make_scope_exit([&]{
			/* drop refcount for mx's pages */
			FDS_CURSOR_UNREF(&mx, 0);
		});

		while (mc->mc_snum > 0) {
			FDS_page *const mp = mc->mc_pg[mc->mc_top];
			const unsigned int n = NUMKEYS(mp);
			unsigned int i = 0;
			bool do_pop = false;
			if (IS_LEAF(mp)) {
				for (i = 0; i < n; i++) {
					FDS_node *const ni = NODEPTR(mp, i);
					if (nodeIsBigData(ni)) {
						FDS_page *omp = nullptr;
						pgno_t pg;
						memcpy(&pg, NODEDATA(ni), sizeof(pg));
						rc = page_get(mc, pg, &omp, nullptr);
						if (rc != 0) {
							txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
							mc->mc_flags &= ~CursorFlags::Initialized;
							return rc;
						}
						fds_cassert(mc, IS_OVERFLOW(omp));
						rc = midl_append_range(&txn->mt_free_pgs,
							pg, omp->mp_pages);
						if (rc) {
							txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
							mc->mc_flags &= ~CursorFlags::Initialized;
							return rc;
						}
						mc->mc_db->md_overflow_pages -= omp->mp_pages;
						if (!mc->mc_db->md_overflow_pages && !subs)
							break;
					} else if (subs && nodeIsSubData(ni)) {
						xcursor_init1(mc, ni);
						rc = table_drop0(&mc->mc_xcursor->mx_cursor, 0);
						if (rc) {
							txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
							mc->mc_flags &= ~CursorFlags::Initialized;
							return rc;
						}
					}
				}
				if (!subs && !mc->mc_db->md_overflow_pages)
					do_pop = true;
			} else {
				rc = midl_need(&txn->mt_free_pgs, n);
				if (rc != 0) {
					txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
					mc->mc_flags &= ~CursorFlags::Initialized;
					return rc;
				}
				for (i = 0; i < n; i++) {
					FDS_node *const ni = NODEPTR(mp, i);
					const pgno_t pg = NODEPGNO(ni);
					/* free it */
					midl_xappend(txn->mt_free_pgs, pg);
				}
			}
			if (!mc->mc_top)
				break;
			if (!do_pop) {
				mc->mc_ki[mc->mc_top] = i;
				rc = cursor_sibling(mc, 1);
				if (rc) {
					if (rc != static_cast<int>(fds::Error::NotFound)) {
						txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
						mc->mc_flags &= ~CursorFlags::Initialized;
						return rc;
					}
					/* no more siblings, go back to beginning
					 * of previous level.
					 */
					do_pop = true;
				}
			}
			if (do_pop) {
				cursor_pop(mc);
				mc->mc_ki[0] = 0;
				for (unsigned int level = 1; level < mc->mc_snum; level++) {
					mc->mc_ki[level] = 0;
					mc->mc_pg[level] = mx.mc_pg[level];
				}
			}
		}
		/* free it */
		rc = midl_append(&txn->mt_free_pgs, mc->mc_db->md_root);
		if (rc)
			txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
	} else if (rc == static_cast<int>(fds::Error::NotFound)) {
		rc = static_cast<int>(fds::Error::Success);
	}
	mc->mc_flags &= ~CursorFlags::Initialized;
	return rc;
}

} // namespace fds::internal

namespace fds {

// Purpose: Empty database contents, optionally deleting the database itself
// Public: del=0 empties DB; del=1 empties and removes from environment; returns fds::Error::Success or error
// Internal: Opens cursor, calls table_drop0, invalidates cursors; if del=1, removes record from MAIN_TID
int table_drop(txn *txn, tid dbi, int del)
{
	if ((unsigned)del > 1 || !TXN_DBI_EXIST(txn, dbi, static_cast<unsigned char>(DbStateFlags::UsrValid)))
		return EINVAL;

	if (F_ISSET(txn->mt_flags, static_cast<unsigned>(TxnFlags::RdOnly)))
		return EACCES;

	if (TXN_DBI_CHANGED(txn, dbi))
		return static_cast<int>(fds::Error::BadDbi);

	fds::cursor *mc = nullptr;
	int rc = cursor_open(txn, dbi, &mc);
	if (rc)
		return rc;

	auto cursor_guard = fds::internal::make_scope_exit([&]{
		cursor_close(mc);
	});

	FDS_TRACE(("%u, %d", dbi, del));
	rc = table_drop0(mc, mc->mc_db->md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort));
	/* Invalidate the dropped DB's cursors */
	for (fds::cursor *m2 = txn->mt_cursors[dbi]; m2; m2 = m2->mc_next)
		m2->mc_flags &= ~(CursorFlags::Initialized | CursorFlags::Eof);
	if (rc)
		return rc;

	/* Can't delete the main DB */
	if (del && dbi >= CORE_DBS) {
		rc = del0(txn, MAIN_TID, &mc->mc_dbx->md_name, nullptr, fromNodeFlags(NodeFlags::SubData));
		if (!rc) {
			txn->mt_dbflags[dbi] = static_cast<unsigned char>(DbStateFlags::Stale);
			table_close(txn->mt_env, dbi);
		} else {
			txn->mt_flags |= static_cast<unsigned>(TxnFlags::Error);
		}
	} else {
		/* reset the DB record, mark it dirty */
		txn->mt_dbflags[dbi] |= static_cast<unsigned char>(DbStateFlags::Dirty);
		txn->mt_dbs[dbi].md_depth = 0;
		txn->mt_dbs[dbi].md_branch_pages = 0;
		txn->mt_dbs[dbi].md_leaf_pages = 0;
		txn->mt_dbs[dbi].md_overflow_pages = 0;
		txn->mt_dbs[dbi].md_entries = 0;
		txn->mt_dbs[dbi].md_root = P_INVALID;

		txn->mt_flags |= static_cast<unsigned>(TxnFlags::Dirty);
	}
	return rc;
}

} // namespace fds

/*============================================================================
 * Internal Delete Operation
 *============================================================================*/

namespace fds::internal {

// Purpose: Internal delete implementation for single key or key+data deletion
// Public: Returns fds::Error::Success, fds::Error::NotFound, or error; used by fds_del and fds_table_drop
// Internal: Creates temporary cursor, searches for item, links cursor for rebalance tracking
int
del0(fds::txn *txn, fds::tid dbi,
	fds::val *key, fds::val *data, unsigned flags)
{
	DKBUF;
	DPRINTF(("====> delete db %u key [%s]", dbi, DKEY(key)));

	FDS_xcursor mx;
	fds::cursor mc;
	cursor_init(&mc, txn, dbi, &mx);

	fds::val rdata;  /* Must be at function scope - xdata may point to it */
	fds::val *xdata = nullptr;
	fds::CursorOp op;
	if (data) {
		op = fds::CursorOp::GetBoth;
		rdata = *data;
		xdata = &rdata;
	} else {
		op = fds::CursorOp::Set;
		flags |= static_cast<unsigned>(fds::WriteFlags::NoDupData);
	}

	int exact = 0;
	const int searchRc = cursor_set(&mc, key, xdata, op, &exact);
	if (searchRc == 0) {
		/* let page_split know about this cursor if needed:
		 * delete will trigger a rebalance; if it needs to move
		 * a node from one page to another, it will have to
		 * update the parent's separator key(s). If the new sepkey
		 * is larger than the current one, the parent page may
		 * run out of space, triggering a split. We need this
		 * cursor to be consistent until the end of the rebalance.
		 */
		mc.mc_next = txn->mt_cursors[dbi];
		txn->mt_cursors[dbi] = &mc;
		const int delRc = cursor_del_inner(&mc, flags);
		txn->mt_cursors[dbi] = mc.mc_next;
		return delRc;
	}
	return searchRc;
}

} // namespace fds::internal

// ============================================================================
// Backward-Compatible Wrapper Functions
// ============================================================================

int fds_table_open(fds::txn *txn, const char *name, unsigned int flags, fds::tid *dbi) {
	return fds::table_open(txn, name, flags, dbi);
}

void fds_table_close(fds::db *env, fds::tid dbi) {
	fds::table_close(env, dbi);
}

int fds_table_flags(fds::txn *txn, fds::tid dbi, unsigned int *flags) {
	return fds::table_flags(txn, dbi, flags);
}

int fds_table_stat(fds::txn *txn, fds::tid dbi, fds::stat *arg) {
	return fds::table_stat(txn, dbi, arg);
}

int fds_table_drop(fds::txn *txn, fds::tid dbi, int del) {
	return fds::table_drop(txn, dbi, del);
}

int fds_set_compare(fds::txn *txn, fds::tid dbi, fds::cmp_func *cmp) {
	return fds::set_compare(txn, dbi, cmp);
}

int fds_set_dupsort(fds::txn *txn, fds::tid dbi, fds::cmp_func *cmp) {
	return fds::set_dupsort(txn, dbi, cmp);
}

int fds_set_relfunc(fds::txn *txn, fds::tid dbi, fds::rel_func *rel) {
	return fds::set_relfunc(txn, dbi, rel);
}

int fds_set_relctx(fds::txn *txn, fds::tid dbi, void *ctx) {
	return fds::set_relctx(txn, dbi, ctx);
}
