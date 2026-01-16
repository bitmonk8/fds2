/** @file mdb_cursor.h
 *	@brief LMDB Cursor Structures and Operations
 *
 *	This header contains the FDS_cursor struct definition, CursorFlags
 *	enum class with bitwise operators, cursor macros (MC_OVPG, MC_SET_OVPG,
 *	FDS_CURSOR_UNREF, WITH_CURSOR_TRACKING), and declarations for cursor-related functions.
 *
 *	IMPORTANT: mdb_xcursor.h must be included AFTER this header because
 *	FDS_xcursor contains FDS_cursor as a full member (not a pointer).
 *	This header only forward-declares FDS_xcursor.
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

#include "txn.h"       /* For FDS_txn, FDS_dbx, FDS_dbi, TxnFlags, CURSOR_STACK */

/*============================================================================
 * Forward Declarations
 *============================================================================*/

/* FDS_xcursor forward-declared and imported via txn.h -> fds::internal */
namespace fds::internal { struct FDS_page; }

/*============================================================================
 * Cursor State Flags
 *============================================================================*/

namespace fds::internal {

/** @defgroup mdb_cursor	Cursor Flags
 *	@ingroup internal
 *	Cursor state flags.
 *	@{
 */
// Purpose: Cursor state flags controlling navigation behavior and write semantics
// Public: Use CursorFlags::Initialized to check cursor validity; CursorFlags::Eof signals end of data
// Internal: CursorFlags::Del tracks post-delete state; CursorFlags::Sub marks xcursor sub-cursors
enum class CursorFlags : unsigned {
	None        = 0,
	Initialized = 0x01,						/**< cursor has been initialized and is valid */
	Eof         = 0x02,						/**< No more data */
	Sub         = 0x04,						/**< Cursor is a sub-cursor */
	Del         = 0x08,						/**< last op was a cursor_del */
	Untrack     = 0x40,						/**< Un-track cursor when closing */
	WriteMap    = static_cast<unsigned>(TxnFlags::WriteMap),	/**< Copy of txn flag */
	/** Read-only cursor into the txn's original snapshot in the map.
	 *	Set for read-only txns, and in #page_alloc() for #FREE_TID when
	 *	#FDS_DEVEL & 2. Only implements code which is necessary for this.
	 */
	OrigRdOnly  = static_cast<unsigned>(TxnFlags::RdOnly)
};

/** Bitwise OR for CursorFlags */
constexpr CursorFlags operator|(CursorFlags a, CursorFlags b) noexcept {
	return static_cast<CursorFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
/** Bitwise AND for CursorFlags */
constexpr CursorFlags operator&(CursorFlags a, CursorFlags b) noexcept {
	return static_cast<CursorFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
/** Bitwise XOR for CursorFlags */
constexpr CursorFlags operator^(CursorFlags a, CursorFlags b) noexcept {
	return static_cast<CursorFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
/** Bitwise NOT for CursorFlags */
constexpr CursorFlags operator~(CursorFlags a) noexcept {
	return static_cast<CursorFlags>(~static_cast<unsigned>(a));
}
/** Bitwise OR-assign for CursorFlags */
constexpr CursorFlags& operator|=(CursorFlags& a, CursorFlags b) noexcept {
	return a = a | b;
}
/** Bitwise AND-assign for CursorFlags */
constexpr CursorFlags& operator&=(CursorFlags& a, CursorFlags b) noexcept {
	return a = a & b;
}
/** Bitwise XOR-assign for CursorFlags */
constexpr CursorFlags& operator^=(CursorFlags& a, CursorFlags b) noexcept {
	return a = a ^ b;
}
/** Test if CursorFlags is non-zero (for use in boolean contexts) */
constexpr bool operator!(CursorFlags a) noexcept {
	return static_cast<unsigned>(a) == 0;
}

// Mixed-type operators for unsigned int and CursorFlags
// These enable using CursorFlags enum values with unsigned int flag fields (mc_flags)

/** Bitwise AND: unsigned & CursorFlags -> unsigned */
constexpr unsigned operator&(unsigned a, CursorFlags b) noexcept {
	return a & static_cast<unsigned>(b);
}
/** Bitwise AND: CursorFlags & unsigned -> unsigned */
constexpr unsigned operator&(CursorFlags a, unsigned b) noexcept {
	return static_cast<unsigned>(a) & b;
}
/** Bitwise OR: unsigned | CursorFlags -> unsigned */
constexpr unsigned operator|(unsigned a, CursorFlags b) noexcept {
	return a | static_cast<unsigned>(b);
}
/** Bitwise OR: CursorFlags | unsigned -> unsigned */
constexpr unsigned operator|(CursorFlags a, unsigned b) noexcept {
	return static_cast<unsigned>(a) | b;
}
/** Bitwise XOR: unsigned ^ CursorFlags -> unsigned */
constexpr unsigned operator^(unsigned a, CursorFlags b) noexcept {
	return a ^ static_cast<unsigned>(b);
}
/** Bitwise XOR: CursorFlags ^ unsigned -> unsigned */
constexpr unsigned operator^(CursorFlags a, unsigned b) noexcept {
	return static_cast<unsigned>(a) ^ b;
}
/** Bitwise OR-assign: unsigned |= CursorFlags */
constexpr unsigned& operator|=(unsigned& a, CursorFlags b) noexcept {
	return a = a | static_cast<unsigned>(b);
}
/** Bitwise AND-assign: unsigned &= CursorFlags */
constexpr unsigned& operator&=(unsigned& a, CursorFlags b) noexcept {
	return a = a & static_cast<unsigned>(b);
}
/** Bitwise XOR-assign: unsigned ^= CursorFlags */
constexpr unsigned& operator^=(unsigned& a, CursorFlags b) noexcept {
	return a = a ^ static_cast<unsigned>(b);
}

} // namespace fds::internal

// Bring CursorFlags into global scope for backward compatibility
using fds::internal::CursorFlags;
/** @} */

/** Perform \b act while tracking temporary cursor \b mn */
#define WITH_CURSOR_TRACKING(mn, act) do { \
	FDS_cursor dummy, *tracked, **tp = &(mn).mc_txn->mt_cursors[(mn).mc_dbi]; \
	if ((mn).mc_flags & CursorFlags::Sub) { \
		dummy.mc_flags = static_cast<unsigned>(CursorFlags::Initialized); \
		dummy.mc_xcursor = (fds::internal::FDS_xcursor *)&(mn);	\
		tracked = &dummy; \
	} else { \
		tracked = &(mn); \
	} \
	tracked->mc_next = *tp; \
	*tp = tracked; \
	{ (act); } \
	*tp = tracked->mc_next; \
} while (0)

/*============================================================================
 * Cursor Structure
 *============================================================================*/

	/** Cursors are used for all DB operations.
	 *	A cursor holds a path of (page pointer, key index) from the DB
	 *	root to a position in the DB, plus other state. #FDS_DUPSORT
	 *	cursors include an xcursor to the current data item. Write txns
	 *	track their cursors and keep them up to date when data moves.
	 *	Exception: An xcursor's pointer to a #P_SUBP page can be stale.
	 *	(A node with NodeFlags::DupData but no NodeFlags::SubData contains a subpage).
	 */
// Purpose: Primary data structure for B-tree navigation, holding path from root to current position
// Public: Created via fds_cursor_open(); use mc_txn, mc_dbi for context; mc_flags for state
// Internal: mc_pg/mc_ki stacks track page path; mc_xcursor handles DUPSORT; mc_next links tracked cursors
struct FDS_cursor {
	/** Next cursor on this DB in this txn */
	FDS_cursor	*mc_next;
	/** Backup of the original cursor if this cursor is a shadow */
	FDS_cursor	*mc_backup;
	/** Context used for databases with #FDS_DUPSORT, otherwise NULL */
	struct fds::internal::FDS_xcursor	*mc_xcursor;
	/** The transaction that owns this cursor */
	FDS_txn		*mc_txn;
	/** The database handle this cursor operates on */
	FDS_tid		mc_dbi;
	/** The database record for this cursor */
	FDS_dbi		*mc_db;
	/** The database auxiliary record for this cursor */
	FDS_dbx		*mc_dbx;
	/** The @ref mt_dbflag for this database */
	unsigned char	*mc_dbflag;
	unsigned short 	mc_snum;	/**< number of pushed pages */
	unsigned short	mc_top;		/**< index of top page, normally mc_snum-1 */
	unsigned int	mc_flags;	/**< @ref mdb_cursor */
	fds::internal::FDS_page	*mc_pg[CURSOR_STACK];	/**< stack of pushed pages */
	fds::internal::indx_t		mc_ki[CURSOR_STACK];	/**< stack of page indices */
#ifdef FDS_VL32
	fds::internal::FDS_page	*mc_ovpg;		/**< a referenced overflow page */
#endif
};

/*============================================================================
 * Overflow Page Macros
 *============================================================================*/

/** Get the overflow page from cursor (VL32 only) */
#ifdef FDS_VL32
#	define MC_OVPG(mc)			((mc)->mc_ovpg)
#	define MC_SET_OVPG(mc, pg)	((mc)->mc_ovpg = (pg))
#else
#	define MC_OVPG(mc)			((fds::internal::FDS_page *)0)
#	define MC_SET_OVPG(mc, pg)	((void)0)
#endif

/*============================================================================
 * Cursor Unref Macro
 *============================================================================*/

/** Unref all pages in cursor's stack and reset cursor state.
 * Only has effect when FDS_VL32 is defined.
 * @param mc cursor to unref
 * @param force if true, always unref; if false, only if cursor is initialized
 */
#ifdef FDS_VL32
#define FDS_CURSOR_UNREF(mc, force) \
	(((force) || ((mc)->mc_flags & CursorFlags::Initialized)) \
	 ? cursor_unref(mc) \
	 : (void)0)
#else
#define FDS_CURSOR_UNREF(mc, force) ((void)0)
#endif /* FDS_VL32 */

/*============================================================================
 * Internal Cursor Function Declarations
 *
 * These functions are used internally by LMDB but need to be accessible
 * across multiple compilation units. Public API functions are declared
 * in fds.h.
 *============================================================================*/

namespace fds::internal {

/** Pop a page from the cursor's stack.
 * @param[in] mc cursor to pop from
 */
void cursor_pop(FDS_cursor *mc);

/* cursor_push is declared in page.h */
/* cursor_init is declared in page.h */
/* cursor_unref is declared in page.h */

/** Move to a sibling node.
 * @param[in] mc cursor to move
 * @param[in] move_right if non-zero, move to right sibling; otherwise left
 * @return 0 on success, non-zero on failure
 */
int cursor_sibling(FDS_cursor *mc, int move_right);

/** Move to next item in the database.
 * @param[in] mc cursor to move
 * @param[out] key the next key
 * @param[out] data the next data
 * @param[in] op cursor operation type
 * @return 0 on success, non-zero on failure
 */
int cursor_next(FDS_cursor *mc, FDS_val *key, FDS_val *data, FDS_cursor_op op);

/** Move to previous item in the database.
 * @param[in] mc cursor to move
 * @param[out] key the previous key
 * @param[out] data the previous data
 * @param[in] op cursor operation type
 * @return 0 on success, non-zero on failure
 */
int cursor_prev(FDS_cursor *mc, FDS_val *key, FDS_val *data, FDS_cursor_op op);

/** Set cursor to a specified key.
 * @param[in] mc cursor to position
 * @param[in,out] key the key to search for
 * @param[in,out] data the data for the key
 * @param[in] op cursor operation type
 * @param[out] exactp if non-NULL, set to 1 if exact match, 0 otherwise
 * @return 0 on success, non-zero on failure
 */
int cursor_set(FDS_cursor *mc, FDS_val *key, FDS_val *data, FDS_cursor_op op,
		int *exactp);

/** Move cursor to first item in the database.
 * @param[in] mc cursor to move
 * @param[out] key the first key
 * @param[out] data the first data
 * @return 0 on success, non-zero on failure
 */
int cursor_first(FDS_cursor *mc, FDS_val *key, FDS_val *data);

/** Move cursor to last item in the database.
 * @param[in] mc cursor to move
 * @param[out] key the last key
 * @param[out] data the last data
 * @return 0 on success, non-zero on failure
 */
int cursor_last(FDS_cursor *mc, FDS_val *key, FDS_val *data);

/** Internal implementation of cursor put.
 * @param[in] mc cursor to use
 * @param[in] key the key to store
 * @param[in] data the data to store
 * @param[in] flags put operation flags
 * @return 0 on success, non-zero on failure
 */
int cursor_put_inner(FDS_cursor *mc, FDS_val *key, FDS_val *data, unsigned int flags);

/** Internal implementation of cursor delete.
 * @param[in] mc cursor to use
 * @param[in] flags delete operation flags
 * @return 0 on success, non-zero on failure
 */
int cursor_del_inner(FDS_cursor *mc, unsigned int flags);

/** Delete a key/data pair with cursor positioned at that pair.
 * Handles actual node deletion after all checks are done.
 * @param[in] mc cursor positioned at the item to delete
 * @return 0 on success, non-zero on failure
 */
int cursor_del0(FDS_cursor *mc);

/** Touch all the pages in the cursor stack.
 * Makes all pages in the cursor's stack writable (copies from parent txn if needed).
 * @param[in] mc cursor whose pages to touch
 * @return 0 on success, non-zero on failure
 */
int cursor_touch(FDS_cursor *mc);

#if FDS_DEBUG
/** Check cursor consistency.
 * Debug function to verify cursor stack integrity.
 * @param[in] mc cursor to check
 */
void cursor_chk(FDS_cursor *mc);
#endif

} // namespace fds::internal
