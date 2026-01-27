// FDS Transaction Structures and Operations
//
// This header contains the transaction structures (fds::txn, FDS_ntxn),
// transaction state flags (DbStateFlags, TxnFlags), the auxiliary
// database info structure (FDS_dbx), transaction end constants,
// and declarations for all transaction-related functions.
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
#pragma once

#include "internal.h"
#include "lock.h"
#include "meta.h"

/*============================================================================
 * Forward Declarations
 *============================================================================*/

// fds::cursor and fds::db are the primary types (forward-declared in fds.h)
// The actual struct definitions are in cursor.h and env.h respectively.

// Internal forward declaration for xcursor (not part of public API)
namespace fds::internal { struct FDS_xcursor; }

// Note: pgno_t, txnid_t, FDS_reader, FDS_dbi are in fds::internal namespace
// Use fds::internal:: prefix when referencing them in fds::txn and FDS_pgstate

/*============================================================================
 * Auxiliary Database Info Structure
 *============================================================================*/

// Static per-database metadata shared across all transactions: name, comparators, relocation callback
struct FDS_dbx {
	fds::val		md_name;		// name of the database
	fds::cmp_func	*md_cmp;	// function for comparing keys
	fds::cmp_func	*md_dcmp;	// function for comparing data items
	fds::rel_func	*md_rel;	// user relocate function
	void		*md_relctx;		// user-provided context for md_rel
};

/*============================================================================
 * Database State Flags
 *============================================================================*/

namespace fds::internal {

// Tracks per-DB state within a transaction: dirty (modified), stale (needs refresh),
// new (handle opened this txn), valid (handle usable). Stored in mt_dbflags array.
enum class DbStateFlags : unsigned char {
	None     = 0x00,		// no flags
	Dirty    = 0x01,		// DB was written in this txn
	Stale    = 0x02,		// Named-DB record is older than txnID
	New      = 0x04,		// Named-DB handle opened in this txn
	Valid    = 0x08,		// DB handle is valid, see also FDS_VALID
	UsrValid = 0x10,		// As DB_VALID, but not set for FREE_TID
	DupData  = 0x20			// DB is FDS_DUPSORT data
};

// Bitwise operators for DbStateFlags: enable combining, testing, and toggling flags
constexpr DbStateFlags operator|(DbStateFlags a, DbStateFlags b) noexcept {
	return static_cast<DbStateFlags>(static_cast<unsigned char>(a) | static_cast<unsigned char>(b));
}
constexpr DbStateFlags operator&(DbStateFlags a, DbStateFlags b) noexcept {
	return static_cast<DbStateFlags>(static_cast<unsigned char>(a) & static_cast<unsigned char>(b));
}
constexpr DbStateFlags operator^(DbStateFlags a, DbStateFlags b) noexcept {
	return static_cast<DbStateFlags>(static_cast<unsigned char>(a) ^ static_cast<unsigned char>(b));
}
constexpr DbStateFlags operator~(DbStateFlags a) noexcept {
	return static_cast<DbStateFlags>(~static_cast<unsigned char>(a));
}
constexpr DbStateFlags& operator|=(DbStateFlags& a, DbStateFlags b) noexcept {
	return a = a | b;
}
constexpr DbStateFlags& operator&=(DbStateFlags& a, DbStateFlags b) noexcept {
	return a = a & b;
}
constexpr DbStateFlags& operator^=(DbStateFlags& a, DbStateFlags b) noexcept {
	return a = a ^ b;
}
constexpr bool operator!(DbStateFlags a) noexcept {
	return static_cast<unsigned char>(a) == 0;
}

} // namespace fds::internal

// Note: DbStateFlags remains in fds::internal namespace - use fds::internal::DbStateFlags

/*============================================================================
 * Transaction Flags
 *============================================================================*/

namespace fds::internal {

// Transaction state and behavior flags: read-only mode, sync options, error/finished state,
// dirty/spill tracking, and nested transaction status. Stored in mt_flags.
enum class TxnFlags : unsigned {
	None       = 0,
	BeginFlags = static_cast<unsigned>(fds::DbFlags::NoMetaSync) |
	             static_cast<unsigned>(fds::DbFlags::NoSync) |
	             static_cast<unsigned>(fds::DbFlags::RdOnly),	// txn_begin() flags - combined mask
	NoMetaSync = static_cast<unsigned>(fds::DbFlags::NoMetaSync),	// don't sync meta for this txn on commit
	NoSync     = static_cast<unsigned>(fds::DbFlags::NoSync),		// don't sync this txn on commit
	RdOnly     = static_cast<unsigned>(fds::DbFlags::RdOnly),		// read-only transaction
	WriteMap   = static_cast<unsigned>(fds::DbFlags::WriteMap),		// copy of fds::db flag in writers
	Finished   = 0x01,				// txn is finished or never began
	Error      = 0x02,				// txn is unusable after an error
	Dirty      = 0x04,				// must write, even if dirty list is empty
	Spills     = 0x08,				// txn or a parent has spilled pages
	HasChild   = 0x10,				// txn has an fds::txn.mt_child
	Blocked    = 0x01|0x02|0x10		// Finished|Error|HasChild - most ops illegal
};

// Bitwise operators for TxnFlags: enable combining, testing, and toggling flags
constexpr TxnFlags operator|(TxnFlags a, TxnFlags b) noexcept {
	return static_cast<TxnFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
constexpr TxnFlags operator&(TxnFlags a, TxnFlags b) noexcept {
	return static_cast<TxnFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
constexpr TxnFlags operator^(TxnFlags a, TxnFlags b) noexcept {
	return static_cast<TxnFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
constexpr TxnFlags operator~(TxnFlags a) noexcept {
	return static_cast<TxnFlags>(~static_cast<unsigned>(a));
}
constexpr TxnFlags& operator|=(TxnFlags& a, TxnFlags b) noexcept {
	return a = a | b;
}
constexpr TxnFlags& operator&=(TxnFlags& a, TxnFlags b) noexcept {
	return a = a & b;
}
constexpr TxnFlags& operator^=(TxnFlags& a, TxnFlags b) noexcept {
	return a = a ^ b;
}
constexpr bool operator!(TxnFlags a) noexcept {
	return static_cast<unsigned>(a) == 0;
}

} // namespace fds::internal

// Note: TxnFlags remains in fds::internal namespace - use fds::internal::TxnFlags

/*============================================================================
 * Transaction Structure
 *============================================================================*/

namespace fds {

// Main transaction handle: tracks txn ID, environment, dirty/free pages, DB state arrays,
// cursors, and nested transaction linkage. Read txns hold reader slot; write txns hold dirty list.
struct txn {
	fds::txn	*mt_parent;		// parent of a nested txn
	fds::txn	*mt_child;		// nested txn under this txn (set with TxnFlags::HasChild)
	fds::internal::pgno_t		mt_next_pgno;	// next unallocated page
#ifdef FDS_VL32
	fds::internal::pgno_t		mt_last_pgno;	// last written page
#endif
	// Transaction ID - integers incrementing from 1. Only committed write txns increment.
	// Aborted txn's ID may be reused by next writer.
	fds::internal::txnid_t		mt_txnid;
	fds::db		*mt_env;		// the DB environment
	fds::internal::FDS_IDL		mt_free_pgs;	// pages that became unused during this txn
	// Loose pages: unused pages that may be reused in this txn (linked via NEXT_LOOSE_PAGE)
	fds::internal::FDS_page	*mt_loose_pgs;
	int			mt_loose_count;	// number of loose pages
	// Spill pages: sorted dirty pages temporarily written to disk (pgnos shifted left by 1,
	// deleted slots have LSB set)
	fds::internal::FDS_IDL		mt_spill_pgs;
	union {
		fds::internal::FDS_ID2L	dirty_list;		// write txns: modified pages (sorted if !WRITEMAP)
		fds::internal::FDS_reader	*reader;	// read txns: reader table slot, or NULL
	} mt_u;
	FDS_dbx		*mt_dbxs;		// array of records for each DB known in env
	fds::internal::FDS_dbi		*mt_dbs;	// array of FDS_dbi records for each known DB
	unsigned int	*mt_dbiseqs;	// array of sequence numbers for each DB handle
	fds::cursor	**mt_cursors;	// write txns: array of cursors for each DB
	unsigned char	*mt_dbflags;	// array of flags for each DB
#ifdef FDS_VL32
	fds::internal::FDS_ID3L	mt_rpages;	// list of read-only pages (actually chunks)
	// We map chunks of 16 pages. Windows uses 4KB pages but mappings must begin on 64KB
	// boundaries, so we round all pgnos to chunk boundary. Same on Linux for symmetry.
#define FDS_RPAGE_CHUNK	16
#define FDS_TRPAGE_SIZE	4096			// size of mt_rpages array of chunks
#define FDS_TRPAGE_MAX	(FDS_TRPAGE_SIZE-1)	// maximum chunk index
	unsigned int mt_rpcheck;	// threshold for reclaiming unref'd chunks
#endif
	// Number of DB records in use, or 0 when txn is finished.
	// Only increments until txn finishes; not decremented when DB handles close.
	fds::tid		mt_numdbs;

	unsigned int	mt_flags;		// transaction flags (TxnFlags)
	// dirty_list room: array size minus dirty pages visible to this txn.
	// Includes ancestor txns' dirty pages not hidden by other txns' dirty/spilled pages.
	unsigned int	mt_dirty_room;

	// Public API member functions
	int commit();
	void abort();
	void reset();
	int renew();
	db *db();
	size_t id();

	// Internal member functions
	void end(unsigned mode);
	int renew0();
	int commit_inner();
	void abort_inner();
	void cursors_close(unsigned merge);
	void dbis_update(int keep);
};

} // namespace fds

/*============================================================================
 * Cursor Stack Constant
 *============================================================================*/

// Maximum B-tree depth for cursor traversal stack; 32 supports 2^32 nodes minimum
// (at 4 keys/node, enough for 2^64 nodes)
constexpr int CURSOR_STACK = 32;

/*============================================================================
 * Page State Structure (for nested transactions)
 *============================================================================*/

// Saved freelist state for nested transaction rollback: reclaimed pages and last-used ID
struct FDS_pgstate {
	fds::internal::pgno_t		*mf_pghead;	// reclaimed freeDB pages, or NULL before use
	fds::internal::txnid_t		mf_pglast;	// ID of last used record, or 0 if !mf_pghead
};

/*============================================================================
 * Nested Transaction Structure
 *============================================================================*/

// Nested transaction wrapper: contains fds::txn plus saved parent freelist state for rollback
struct FDS_ntxn {
	fds::txn	mnt_txn;		// the transaction
	FDS_pgstate	mnt_pgstate;	// parent transaction's saved freestate
};

/*============================================================================
 * Transaction End Constants
 *============================================================================*/

// Operation codes and flags for txn_end(): how and why to end a transaction

// Names for txn_end() modes (for debug logging)
#define FDS_END_NAMES {"committed", "empty-commit", "abort", "reset", \
	"reset-tmp", "fail-begin", "fail-beginchild"}

// txn_end() operation codes
enum {
	/* txn_end operation number, for logging */
	FDS_END_COMMITTED, FDS_END_EMPTY_COMMIT, FDS_END_ABORT, FDS_END_RESET,
	FDS_END_RESET_TMP, FDS_END_FAIL_BEGIN, FDS_END_FAIL_BEGINCHILD
};

#define FDS_END_OPMASK	0x0F	// mask for txn_end() operation number
#define FDS_END_UPDATE	0x10	// update env state (DBIs)
#define FDS_END_FREE	0x20	// free txn unless it is fds::db.me_txn0
constexpr unsigned FDS_END_SLOT = static_cast<unsigned>(fds::DbFlags::NoTls);	// release any reader slot if NoTls

/*============================================================================
 * Transaction DBI Macros
 *============================================================================*/

// Validation macros for checking DBI handles within transaction context

// Check txn and dbi arguments to a function
#define TXN_DBI_EXIST(txn, dbi, validity) \
	((txn) && (dbi)<(txn)->mt_numdbs && ((txn)->mt_dbflags[dbi] & (validity)))

// Check for misused dbi handles
#define TXN_DBI_CHANGED(txn, dbi) \
	((txn)->mt_dbiseqs[dbi] != (txn)->mt_env->me_dbiseqs[dbi])

/*============================================================================
 * Transaction Function Declarations
 *============================================================================*/

/*----------------------------------------------------------------------------
 * Public Transaction Functions (declared in fds.h, defined in txn.cpp)
 *----------------------------------------------------------------------------*/

namespace fds {

// Create a transaction for use with the environment
int txn_begin(db *env, txn *parent, unsigned int flags, txn **ret);

// Public API wrappers are defined in txn.cpp (not inline here) to satisfy
// the declarations in fds.h for code that only includes fds.h.
// These are: txn_commit, txn_abort, txn_reset, txn_renew, txn_db, txn_id

} // namespace fds

/*----------------------------------------------------------------------------
 * Internal Transaction Functions
 *----------------------------------------------------------------------------*/

namespace fds::internal {

// End a transaction (may be called twice for readonly txns: reset, then abort)
inline void txn_end(fds::txn *txn, unsigned mode) { txn->end(mode); }

// Common code for txn_begin() and txn_renew()
inline int txn_renew0(fds::txn *txn) { return txn->renew0(); }

// Internal implementation of txn_commit()
inline int txn_commit_inner(fds::txn *txn) { return txn ? txn->commit_inner() : EINVAL; }

// Internal implementation of txn_abort()
inline void txn_abort_inner(fds::txn *txn) { if (txn) txn->abort_inner(); }

/*----------------------------------------------------------------------------
 * Database Handle Update Functions
 *----------------------------------------------------------------------------*/

// Export or close DBI handles opened in this txn
inline void dbis_update(fds::txn *txn, int keep) { txn->dbis_update(keep); }

/*----------------------------------------------------------------------------
 * Cursor Management Functions (for transactions)
 *----------------------------------------------------------------------------*/

// Back up parent txn's cursors, then grab the originals for tracking
int cursor_shadow(fds::txn *src, fds::txn *dst);

// Close this write txn's cursors, give parent txn's cursors back to parent
inline void cursors_close(fds::txn *txn, unsigned merge) { txn->cursors_close(merge); }

} // namespace fds::internal

// Note: Internal transaction functions remain in fds::internal namespace
// Use fds::internal::txn_end, fds::internal::txn_renew0, etc.
