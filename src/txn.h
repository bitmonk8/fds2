/** @file mdb_txn.h
 *	@brief LMDB Transaction Structures and Operations
 *
 *	This header contains the transaction structures (FDS_txn, FDS_ntxn),
 *	transaction state flags (DbStateFlags, TxnFlags), the auxiliary
 *	database info structure (FDS_dbx), transaction end constants,
 *	and declarations for all transaction-related functions.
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
#pragma once

#include "internal.h"
#include "lock.h"
#include "meta.h"

/*============================================================================
 * Forward Declarations
 *============================================================================*/

struct FDS_cursor;
namespace fds::internal { struct FDS_xcursor; }
using fds::internal::FDS_xcursor;
struct FDS_page;
struct FDS_db;

/*============================================================================
 * Auxiliary Database Info Structure
 *============================================================================*/

// Static per-database metadata shared across all transactions: name, comparators, relocation callback
	/** Auxiliary DB info.
	 *	The information here is mostly static/read-only. There is
	 *	only a single copy of this record in the environment.
	 */
struct FDS_dbx {
	FDS_val		md_name;		/**< name of the database */
	FDS_cmp_func	*md_cmp;	/**< function for comparing keys */
	FDS_cmp_func	*md_dcmp;	/**< function for comparing data items */
	FDS_rel_func	*md_rel;	/**< user relocate function */
	void		*md_relctx;		/**< user-provided context for md_rel */
};

/*============================================================================
 * Database State Flags
 *============================================================================*/

namespace fds::internal {

// Tracks per-DB state within a transaction: dirty (modified), stale (needs refresh),
// new (handle opened this txn), valid (handle usable). Stored in mt_dbflags array.
/** @defgroup mt_dbflag	Transaction DB Flags
 *	@ingroup internal
 * @{
 */
enum class DbStateFlags : unsigned char {
	None     = 0x00,		/**< no flags */
	Dirty    = 0x01,		/**< DB was written in this txn */
	Stale    = 0x02,		/**< Named-DB record is older than txnID */
	New      = 0x04,		/**< Named-DB handle opened in this txn */
	Valid    = 0x08,		/**< DB handle is valid, see also #FDS_VALID */
	UsrValid = 0x10,		/**< As #DB_VALID, but not set for #FREE_TID */
	DupData  = 0x20			/**< DB is #FDS_DUPSORT data */
};

// Bitwise operators for DbStateFlags: enable combining, testing, and toggling flags
/** Bitwise OR for DbStateFlags */
constexpr DbStateFlags operator|(DbStateFlags a, DbStateFlags b) noexcept {
	return static_cast<DbStateFlags>(static_cast<unsigned char>(a) | static_cast<unsigned char>(b));
}
/** Bitwise AND for DbStateFlags */
constexpr DbStateFlags operator&(DbStateFlags a, DbStateFlags b) noexcept {
	return static_cast<DbStateFlags>(static_cast<unsigned char>(a) & static_cast<unsigned char>(b));
}
/** Bitwise XOR for DbStateFlags */
constexpr DbStateFlags operator^(DbStateFlags a, DbStateFlags b) noexcept {
	return static_cast<DbStateFlags>(static_cast<unsigned char>(a) ^ static_cast<unsigned char>(b));
}
/** Bitwise NOT for DbStateFlags */
constexpr DbStateFlags operator~(DbStateFlags a) noexcept {
	return static_cast<DbStateFlags>(~static_cast<unsigned char>(a));
}
/** Bitwise OR-assign for DbStateFlags */
constexpr DbStateFlags& operator|=(DbStateFlags& a, DbStateFlags b) noexcept {
	return a = a | b;
}
/** Bitwise AND-assign for DbStateFlags */
constexpr DbStateFlags& operator&=(DbStateFlags& a, DbStateFlags b) noexcept {
	return a = a & b;
}
/** Bitwise XOR-assign for DbStateFlags */
constexpr DbStateFlags& operator^=(DbStateFlags& a, DbStateFlags b) noexcept {
	return a = a ^ b;
}
/** Test if DbStateFlags is non-zero (for use in boolean contexts) */
constexpr bool operator!(DbStateFlags a) noexcept {
	return static_cast<unsigned char>(a) == 0;
}

} // namespace fds::internal

// Bring DbStateFlags into global scope for backward compatibility
using fds::internal::DbStateFlags;

/** Backward compatibility macros */
#define DB_DIRTY	static_cast<unsigned char>(DbStateFlags::Dirty)
#define DB_STALE	static_cast<unsigned char>(DbStateFlags::Stale)
#define DB_NEW		static_cast<unsigned char>(DbStateFlags::New)
#define DB_VALID	static_cast<unsigned char>(DbStateFlags::Valid)
#define DB_USRVALID	static_cast<unsigned char>(DbStateFlags::UsrValid)
#define DB_DUPDATA	static_cast<unsigned char>(DbStateFlags::DupData)
/** @} */

/*============================================================================
 * Transaction Flags
 *============================================================================*/

namespace fds::internal {

// Transaction state and behavior flags: read-only mode, sync options, error/finished state,
// dirty/spill tracking, and nested transaction status. Stored in mt_flags.
/** @defgroup mdb_txn	Transaction Flags
 *	@ingroup internal
 *	@{
 */
enum class TxnFlags : unsigned {
	None       = 0,
	/** #fds_txn_begin() flags - combined mask */
	BeginFlags = FDS_NOMETASYNC|FDS_NOSYNC|FDS_RDONLY,
	NoMetaSync = FDS_NOMETASYNC,	/**< don't sync meta for this txn on commit */
	NoSync     = FDS_NOSYNC,		/**< don't sync this txn on commit */
	RdOnly     = FDS_RDONLY,		/**< read-only transaction */
	WriteMap   = FDS_WRITEMAP,		/**< copy of #FDS_db flag in writers */
	Finished   = 0x01,				/**< txn is finished or never began */
	Error      = 0x02,				/**< txn is unusable after an error */
	Dirty      = 0x04,				/**< must write, even if dirty list is empty */
	Spills     = 0x08,				/**< txn or a parent has spilled pages */
	HasChild   = 0x10,				/**< txn has an #FDS_txn.%mt_child */
	/** most operations on the txn are currently illegal */
	Blocked    = 0x01|0x02|0x10		/**< Finished|Error|HasChild */
};

// Bitwise operators for TxnFlags: enable combining, testing, and toggling flags
/** Bitwise OR for TxnFlags */
constexpr TxnFlags operator|(TxnFlags a, TxnFlags b) noexcept {
	return static_cast<TxnFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
/** Bitwise AND for TxnFlags */
constexpr TxnFlags operator&(TxnFlags a, TxnFlags b) noexcept {
	return static_cast<TxnFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
/** Bitwise XOR for TxnFlags */
constexpr TxnFlags operator^(TxnFlags a, TxnFlags b) noexcept {
	return static_cast<TxnFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
/** Bitwise NOT for TxnFlags */
constexpr TxnFlags operator~(TxnFlags a) noexcept {
	return static_cast<TxnFlags>(~static_cast<unsigned>(a));
}
/** Bitwise OR-assign for TxnFlags */
constexpr TxnFlags& operator|=(TxnFlags& a, TxnFlags b) noexcept {
	return a = a | b;
}
/** Bitwise AND-assign for TxnFlags */
constexpr TxnFlags& operator&=(TxnFlags& a, TxnFlags b) noexcept {
	return a = a & b;
}
/** Bitwise XOR-assign for TxnFlags */
constexpr TxnFlags& operator^=(TxnFlags& a, TxnFlags b) noexcept {
	return a = a ^ b;
}
/** Test if TxnFlags is non-zero (for use in boolean contexts) */
constexpr bool operator!(TxnFlags a) noexcept {
	return static_cast<unsigned>(a) == 0;
}

} // namespace fds::internal

// Bring TxnFlags into global scope for backward compatibility
using fds::internal::TxnFlags;

/** Backward compatibility macros */
#define FDS_TXN_BEGIN_FLAGS	static_cast<unsigned>(TxnFlags::BeginFlags)
#define FDS_TXN_NOMETASYNC	static_cast<unsigned>(TxnFlags::NoMetaSync)
#define FDS_TXN_NOSYNC		static_cast<unsigned>(TxnFlags::NoSync)
#define FDS_TXN_RDONLY		static_cast<unsigned>(TxnFlags::RdOnly)
#define FDS_TXN_WRITEMAP	static_cast<unsigned>(TxnFlags::WriteMap)
#define FDS_TXN_FINISHED	static_cast<unsigned>(TxnFlags::Finished)
#define FDS_TXN_ERROR		static_cast<unsigned>(TxnFlags::Error)
#define FDS_TXN_DIRTY		static_cast<unsigned>(TxnFlags::Dirty)
#define FDS_TXN_SPILLS		static_cast<unsigned>(TxnFlags::Spills)
#define FDS_TXN_HAS_CHILD	static_cast<unsigned>(TxnFlags::HasChild)
#define FDS_TXN_BLOCKED		static_cast<unsigned>(TxnFlags::Blocked)
/** @} */

/*============================================================================
 * Transaction Structure
 *============================================================================*/

// Main transaction handle: tracks txn ID, environment, dirty/free pages, DB state arrays,
// cursors, and nested transaction linkage. Read txns hold reader slot; write txns hold dirty list.
	/** A database transaction.
	 *	Every operation requires a transaction handle.
	 */
struct FDS_txn {
	FDS_txn		*mt_parent;		/**< parent of a nested txn */
	/** Nested txn under this txn, set together with flag #FDS_TXN_HAS_CHILD */
	FDS_txn		*mt_child;
	pgno_t		mt_next_pgno;	/**< next unallocated page */
#ifdef FDS_VL32
	pgno_t		mt_last_pgno;	/**< last written page */
#endif
	/** The ID of this transaction. IDs are integers incrementing from 1.
	 *	Only committed write transactions increment the ID. If a transaction
	 *	aborts, the ID may be re-used by the next writer.
	 */
	txnid_t		mt_txnid;
	FDS_db		*mt_env;		/**< the DB environment */
	/** The list of pages that became unused during this transaction.
	 */
	FDS_IDL		mt_free_pgs;
	/** The list of loose pages that became unused and may be reused
	 *	in this transaction, linked through #NEXT_LOOSE_PAGE(page).
	 */
	FDS_page	*mt_loose_pgs;
	/** Number of loose pages (#mt_loose_pgs) */
	int			mt_loose_count;
	/** The sorted list of dirty pages we temporarily wrote to disk
	 *	because the dirty list was full. page numbers in here are
	 *	shifted left by 1, deleted slots have the LSB set.
	 */
	FDS_IDL		mt_spill_pgs;
	union {
		/** For write txns: Modified pages. Sorted when not FDS_WRITEMAP. */
		FDS_ID2L	dirty_list;
		/** For read txns: This thread/txn's reader table slot, or NULL. */
		FDS_reader	*reader;
	} mt_u;
	/** Array of records for each DB known in the environment. */
	FDS_dbx		*mt_dbxs;
	/** Array of FDS_dbi records for each known DB */
	FDS_dbi		*mt_dbs;
	/** Array of sequence numbers for each DB handle */
	unsigned int	*mt_dbiseqs;
	/** In write txns, array of cursors for each DB */
	FDS_cursor	**mt_cursors;
	/** Array of flags for each DB */
	unsigned char	*mt_dbflags;
#ifdef FDS_VL32
	/** List of read-only pages (actually chunks) */
	FDS_ID3L	mt_rpages;
	/** We map chunks of 16 pages. Even though Windows uses 4KB pages, all
	 * mappings must begin on 64KB boundaries. So we round off all pgnos to
	 * a chunk boundary. We do the same on Linux for symmetry, and also to
	 * reduce the frequency of mmap/munmap calls.
	 */
#define FDS_RPAGE_CHUNK	16
#define FDS_TRPAGE_SIZE	4096	/**< size of #mt_rpages array of chunks */
#define FDS_TRPAGE_MAX	(FDS_TRPAGE_SIZE-1)	/**< maximum chunk index */
	unsigned int mt_rpcheck;	/**< threshold for reclaiming unref'd chunks */
#endif
	/**	Number of DB records in use, or 0 when the txn is finished.
	 *	This number only ever increments until the txn finishes; we
	 *	don't decrement it when individual DB handles are closed.
	 */
	FDS_tid		mt_numdbs;

	unsigned int	mt_flags;		/**< @ref mdb_txn */
	/** #dirty_list room: Array size - \#dirty pages visible to this txn.
	 *	Includes ancestor txns' dirty pages not hidden by other txns'
	 *	dirty/spilled pages. Thus commit(nested txn) has room to merge
	 *	dirty_list into mt_parent after freeing hidden mt_parent pages.
	 */
	unsigned int	mt_dirty_room;
};

/*============================================================================
 * Cursor Stack Constant
 *============================================================================*/

// Maximum B-tree depth for cursor traversal stack; 32 supports 2^32 nodes minimum
/** Enough space for 2^32 nodes with minimum of 2 keys per node. I.e., plenty.
 * At 4 keys per node, enough for 2^64 nodes, so there's probably no need to
 * raise this on a 64 bit machine.
 */
constexpr int CURSOR_STACK = 32;

/*============================================================================
 * Page State Structure (for nested transactions)
 *============================================================================*/

// Saved freelist state for nested transaction rollback: reclaimed pages and last-used ID
	/** State of FreeDB old pages, stored in the FDS_db */
struct FDS_pgstate {
	pgno_t		*mf_pghead;	/**< Reclaimed freeDB pages, or NULL before use */
	txnid_t		mf_pglast;	/**< ID of last used record, or 0 if !mf_pghead */
};

/*============================================================================
 * Nested Transaction Structure
 *============================================================================*/

// Nested transaction wrapper: contains FDS_txn plus saved parent freelist state for rollback
	/** Nested transaction */
struct FDS_ntxn {
	FDS_txn		mnt_txn;		/**< the transaction */
	FDS_pgstate	mnt_pgstate;	/**< parent transaction's saved freestate */
};

/*============================================================================
 * Transaction End Constants
 *============================================================================*/

// Operation codes and flags for fds_txn_end(): how and why to end a transaction
/** Names for fds_txn_end() modes (for debug logging) */
#define FDS_END_NAMES {"committed", "empty-commit", "abort", "reset", \
	"reset-tmp", "fail-begin", "fail-beginchild"}

/** fds_txn_end() operation codes */
enum {
	/* fds_txn_end operation number, for logging */
	FDS_END_COMMITTED, FDS_END_EMPTY_COMMIT, FDS_END_ABORT, FDS_END_RESET,
	FDS_END_RESET_TMP, FDS_END_FAIL_BEGIN, FDS_END_FAIL_BEGINCHILD
};

#define FDS_END_OPMASK	0x0F	/**< mask for #fds_txn_end() operation number */
#define FDS_END_UPDATE	0x10	/**< update env state (DBIs) */
#define FDS_END_FREE	0x20	/**< free txn unless it is #FDS_db.%me_txn0 */
#define FDS_END_SLOT FDS_NOTLS	/**< release any reader slot if #FDS_NOTLS */

/*============================================================================
 * Transaction DBI Macros
 *============================================================================*/

// Validation macros for checking DBI handles within transaction context
	/** Check \b txn and \b dbi arguments to a function */
#define TXN_DBI_EXIST(txn, dbi, validity) \
	((txn) && (dbi)<(txn)->mt_numdbs && ((txn)->mt_dbflags[dbi] & (validity)))

	/** Check for misused \b dbi handles */
#define TXN_DBI_CHANGED(txn, dbi) \
	((txn)->mt_dbiseqs[dbi] != (txn)->mt_env->me_dbiseqs[dbi])

/*============================================================================
 * Transaction Function Declarations
 *============================================================================*/

/*----------------------------------------------------------------------------
 * Public Transaction Functions (declared in fds.h, defined here for linking)
 *----------------------------------------------------------------------------*/

/** @brief Create a transaction for use with the environment.
 *
 * The transaction handle may be discarded using #fds_txn_abort() or #fds_txn_commit().
 * @note A transaction and its cursors must only be used by a single
 * thread, and a thread may only have a single transaction at a time.
 * @note If you want to use a cursor in a nested transaction, make sure
 * you start a transaction in the parent before starting a transaction
 * in a child.
 * @note Cursors may not span transactions.
 * @param[in] env An environment handle returned by #fds_db_create()
 * @param[in] parent If this parameter is non-NULL, the new transaction
 * will be a nested transaction, with the transaction indicated by \b parent
 * as its parent. Transactions may be nested to any level. A parent
 * transaction and its cursors may not issue any other operations than
 * fds_txn_commit and fds_txn_abort while it has active child transactions.
 * @param[in] flags Special options for this transaction. This parameter
 * must be set to 0 or by bitwise OR'ing together one or more of the
 * values described here.
 * @param[out] txn Address where the new #FDS_txn handle will be stored
 * @return A non-zero error value on failure and 0 on success.
 */
int fds_txn_begin(FDS_db *env, FDS_txn *parent, unsigned int flags, FDS_txn **txn);

/** @brief Commit all the operations of a transaction into the database.
 *
 * The transaction handle is freed. It and its cursors must not be used
 * again after this call, except with #fds_cursor_renew().
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 * @return A non-zero error value on failure and 0 on success.
 */
int fds_txn_commit(FDS_txn *txn);

/** @brief Abandon all the operations of the transaction instead of saving them.
 *
 * The transaction handle is freed. It and its cursors must not be used
 * again after this call, except with #fds_cursor_renew().
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 */
void fds_txn_abort(FDS_txn *txn);

/** @brief Reset a read-only transaction.
 *
 * Abort the transaction like #fds_txn_abort(), but keep the transaction
 * handle. #fds_txn_renew() may reuse the handle. This saves allocation
 * overhead if the process will start a new read-only transaction soon,
 * and also locking overhead if #FDS_NOTLS is in use. The reader table
 * lock is released, but the table slot stays tied to its thread or
 * #FDS_txn. Use #fds_txn_abort() to discard a reset handle, and to free
 * its lock table slot if FDS_NOTLS is in use.
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 */
void fds_txn_reset(FDS_txn *txn);

/** @brief Renew a read-only transaction.
 *
 * This acquires a new reader lock for a transaction handle that had been
 * released by #fds_txn_reset(). It must be called before a reset transaction
 * may be used again.
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 * @return A non-zero error value on failure and 0 on success.
 */
int fds_txn_renew(FDS_txn *txn);

/** @brief Return the transaction's #FDS_db
 *
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 * @return The environment handle.
 */
FDS_db *fds_txn_db(FDS_txn *txn);

/** @brief Return the transaction's ID.
 *
 * This returns the identifier associated with this transaction. For a
 * read-only transaction, this corresponds to the snapshot being read;
 * concurrent readers will frequently have the same transaction ID.
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 * @return A transaction ID, valid if input is an active transaction.
 */
fds::size_t fds_txn_id(FDS_txn *txn);

/*----------------------------------------------------------------------------
 * Internal Transaction Functions
 *----------------------------------------------------------------------------*/

namespace fds::internal {

/** End a transaction, except successful commit of a nested transaction.
 * May be called twice for readonly txns: First reset it, then abort.
 * @param[in] txn the transaction handle to end
 * @param[in] mode mode flags (#FDS_END_OPMASK with #FDS_END_UPDATE, etc.)
 */
void fds_txn_end(FDS_txn *txn, unsigned mode);

/** Common code for fds_txn_begin() and fds_txn_renew().
 * @param[in] txn the transaction handle
 * @return 0 on success, non-zero on failure.
 */
int fds_txn_renew0(FDS_txn *txn);

/** Internal implementation of fds_txn_commit().
 * @param[in] txn the transaction handle
 * @return 0 on success, non-zero on failure.
 */
int fds_txn_commit_inner(FDS_txn *txn);

/** Internal implementation of fds_txn_abort().
 * @param[in] txn the transaction handle
 */
void fds_txn_abort_inner(FDS_txn *txn);

/*----------------------------------------------------------------------------
 * Database Handle Update Functions
 *----------------------------------------------------------------------------*/

/** Export or close DBI handles opened in this txn.
 * @param[in] txn the transaction handle
 * @param[in] keep if non-zero, export handles; if zero, close them
 */
void fds_dbis_update(FDS_txn *txn, int keep);

/*----------------------------------------------------------------------------
 * Cursor Management Functions (for transactions)
 *----------------------------------------------------------------------------*/

/** Back up parent txn's cursors, then grab the originals for tracking.
 * @param[in] src parent transaction (source)
 * @param[in] dst child transaction (destination)
 * @return 0 on success, non-zero on failure.
 */
int fds_cursor_shadow(FDS_txn *src, FDS_txn *dst);

/** Close this write txn's cursors, give parent txn's cursors back to parent.
 * @param[in] txn the transaction handle
 * @param[in] merge if non-zero, merge cursor state back to parent
 */
void fds_cursors_close(FDS_txn *txn, unsigned merge);

} // namespace fds::internal

// Bring internal transaction functions into global scope for backward compatibility
using fds::internal::fds_txn_end;
using fds::internal::fds_txn_renew0;
using fds::internal::fds_txn_commit_inner;
using fds::internal::fds_txn_abort_inner;
using fds::internal::fds_dbis_update;
using fds::internal::fds_cursor_shadow;
using fds::internal::fds_cursors_close;
