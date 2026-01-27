// cursor.h - FDS Cursor Structures and Operations
//
// This header contains the fds::cursor struct definition, CursorFlags
// enum class with bitwise operators, cursor macros (MC_OVPG, MC_SET_OVPG,
// FDS_CURSOR_UNREF, WITH_CURSOR_TRACKING), and declarations for cursor-related functions.
//
// IMPORTANT: xcursor.h must be included AFTER this header because
// fds::internal::FDS_xcursor contains fds::cursor as a full member (not a pointer).
// This header only forward-declares FDS_xcursor.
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

#include "txn.h"       /* For fds::txn, FDS_dbx, TxnFlags, CURSOR_STACK */

/*============================================================================
 * Forward Declarations
 *============================================================================*/

/* FDS_xcursor forward-declared and imported via txn.h -> fds::internal */
namespace fds::internal { struct FDS_page; }

/*============================================================================
 * Cursor State Flags
 *============================================================================*/

namespace fds::internal {

// Cursor state flags controlling navigation behavior and write semantics
// Public: Use CursorFlags::Initialized to check cursor validity; CursorFlags::Eof signals end of data
// Internal: CursorFlags::Del tracks post-delete state; CursorFlags::Sub marks xcursor sub-cursors
enum class CursorFlags : unsigned {
	None        = 0,
	Initialized = 0x01,  // cursor has been initialized and is valid
	Eof         = 0x02,  // No more data
	Sub         = 0x04,  // Cursor is a sub-cursor
	Del         = 0x08,  // last op was a cursor_del
	Untrack     = 0x40,  // Un-track cursor when closing
	WriteMap    = static_cast<unsigned>(TxnFlags::WriteMap),  // Copy of txn flag
	// Read-only cursor into the txn's original snapshot in the map.
	// Set for read-only txns, and in page_alloc() for FREE_TID when FDS_DEVEL & 2.
	// Only implements code which is necessary for this.
	OrigRdOnly  = static_cast<unsigned>(TxnFlags::RdOnly)
};

// Bitwise OR for CursorFlags
constexpr CursorFlags operator|(CursorFlags a, CursorFlags b) noexcept {
	return static_cast<CursorFlags>(static_cast<unsigned>(a) | static_cast<unsigned>(b));
}
// Bitwise AND for CursorFlags
constexpr CursorFlags operator&(CursorFlags a, CursorFlags b) noexcept {
	return static_cast<CursorFlags>(static_cast<unsigned>(a) & static_cast<unsigned>(b));
}
// Bitwise XOR for CursorFlags
constexpr CursorFlags operator^(CursorFlags a, CursorFlags b) noexcept {
	return static_cast<CursorFlags>(static_cast<unsigned>(a) ^ static_cast<unsigned>(b));
}
// Bitwise NOT for CursorFlags
constexpr CursorFlags operator~(CursorFlags a) noexcept {
	return static_cast<CursorFlags>(~static_cast<unsigned>(a));
}
// Bitwise OR-assign for CursorFlags
constexpr CursorFlags& operator|=(CursorFlags& a, CursorFlags b) noexcept {
	return a = a | b;
}
// Bitwise AND-assign for CursorFlags
constexpr CursorFlags& operator&=(CursorFlags& a, CursorFlags b) noexcept {
	return a = a & b;
}
// Bitwise XOR-assign for CursorFlags
constexpr CursorFlags& operator^=(CursorFlags& a, CursorFlags b) noexcept {
	return a = a ^ b;
}
// Test if CursorFlags is non-zero (for use in boolean contexts)
constexpr bool operator!(CursorFlags a) noexcept {
	return static_cast<unsigned>(a) == 0;
}

// Mixed-type operators for unsigned int and CursorFlags
// These enable using CursorFlags enum values with unsigned int flag fields (mc_flags)

// Bitwise AND: unsigned & CursorFlags -> unsigned
constexpr unsigned operator&(unsigned a, CursorFlags b) noexcept {
	return a & static_cast<unsigned>(b);
}
// Bitwise AND: CursorFlags & unsigned -> unsigned
constexpr unsigned operator&(CursorFlags a, unsigned b) noexcept {
	return static_cast<unsigned>(a) & b;
}
// Bitwise OR: unsigned | CursorFlags -> unsigned
constexpr unsigned operator|(unsigned a, CursorFlags b) noexcept {
	return a | static_cast<unsigned>(b);
}
// Bitwise OR: CursorFlags | unsigned -> unsigned
constexpr unsigned operator|(CursorFlags a, unsigned b) noexcept {
	return static_cast<unsigned>(a) | b;
}
// Bitwise XOR: unsigned ^ CursorFlags -> unsigned
constexpr unsigned operator^(unsigned a, CursorFlags b) noexcept {
	return a ^ static_cast<unsigned>(b);
}
// Bitwise XOR: CursorFlags ^ unsigned -> unsigned
constexpr unsigned operator^(CursorFlags a, unsigned b) noexcept {
	return static_cast<unsigned>(a) ^ b;
}
// Bitwise OR-assign: unsigned |= CursorFlags
constexpr unsigned& operator|=(unsigned& a, CursorFlags b) noexcept {
	return a = a | static_cast<unsigned>(b);
}
// Bitwise AND-assign: unsigned &= CursorFlags
constexpr unsigned& operator&=(unsigned& a, CursorFlags b) noexcept {
	return a = a & static_cast<unsigned>(b);
}
// Bitwise XOR-assign: unsigned ^= CursorFlags
constexpr unsigned& operator^=(unsigned& a, CursorFlags b) noexcept {
	return a = a ^ static_cast<unsigned>(b);
}

} // namespace fds::internal

// Perform `act` while tracking temporary cursor `mn`
#define WITH_CURSOR_TRACKING(mn, act) do { \
	fds::cursor dummy, *tracked, **tp = &(mn).mc_txn->mt_cursors[(mn).mc_dbi]; \
	if ((mn).mc_flags & fds::internal::CursorFlags::Sub) { \
		dummy.mc_flags = static_cast<unsigned>(fds::internal::CursorFlags::Initialized); \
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

namespace fds {

// Purpose: Primary data structure for B-tree navigation, holding path from root to current position
// Public: Created via cursor_open(); use mc_txn, mc_dbi for context; mc_flags for state
// Internal: mc_pg/mc_ki stacks track page path; mc_xcursor handles DUPSORT; mc_next links tracked cursors
//
// Cursors are used for all DB operations. A cursor holds a path of (page pointer, key index)
// from the DB root to a position in the DB, plus other state. DUPSORT cursors include an
// xcursor to the current data item. Write txns track their cursors and keep them up to date
// when data moves. Exception: An xcursor's pointer to a Subp page can be stale.
// (A node with NodeFlags::DupData but no NodeFlags::SubData contains a subpage).
struct cursor {
	fds::cursor	*mc_next;      // Next cursor on this DB in this txn
	fds::cursor	*mc_backup;    // Backup of the original cursor if this cursor is a shadow
	struct fds::internal::FDS_xcursor	*mc_xcursor;  // Context used for databases with DUPSORT, otherwise NULL
	fds::txn	*mc_txn;       // The transaction that owns this cursor
	fds::tid		mc_dbi;        // The database handle this cursor operates on
	fds::internal::FDS_dbi		*mc_db;   // The database record for this cursor
	FDS_dbx		*mc_dbx;       // The database auxiliary record for this cursor
	unsigned char	*mc_dbflag;    // The mt_dbflag for this database
	unsigned short 	mc_snum;       // number of pushed pages
	unsigned short	mc_top;        // index of top page, normally mc_snum-1
	unsigned int	mc_flags;      // cursor state flags (CursorFlags)
	fds::internal::FDS_page	*mc_pg[CURSOR_STACK];  // stack of pushed pages
	fds::internal::indx_t		mc_ki[CURSOR_STACK];   // stack of page indices
#ifdef FDS_VL32
	fds::internal::FDS_page	*mc_ovpg;  // a referenced overflow page
#endif

	// Member functions for cursor operations
	void pop();
	int sibling(int move_right);
	int next(fds::val *key, fds::val *data, fds::CursorOp op);
	int prev(fds::val *key, fds::val *data, fds::CursorOp op);
	int set(fds::val *key, fds::val *data, fds::CursorOp op, int *exactp);
	int first(fds::val *key, fds::val *data);
	int last(fds::val *key, fds::val *data);
	int touch();
	int put_inner(fds::val *key, fds::val *data, unsigned int flags);
	int del_inner(unsigned int flags);
	int del0();
};

} // namespace fds

/*============================================================================
 * Overflow Page Macros
 *============================================================================*/

// Get the overflow page from cursor (VL32 only)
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

// Unref all pages in cursor's stack and reset cursor state.
// Only has effect when FDS_VL32 is defined.
// mc: cursor to unref
// force: if true, always unref; if false, only if cursor is initialized
#ifdef FDS_VL32
#define FDS_CURSOR_UNREF(mc, force) \
	(((force) || ((mc)->mc_flags & fds::internal::CursorFlags::Initialized)) \
	 ? fds::internal::cursor_unref(mc) \
	 : (void)0)
#else
#define FDS_CURSOR_UNREF(mc, force) ((void)0)
#endif /* FDS_VL32 */

/*============================================================================
 * Internal Cursor Function Declarations
 *
 * These functions are used internally by FDS but need to be accessible
 * across multiple compilation units. Public API functions are declared
 * in fds.h.
 *============================================================================*/

namespace fds::internal {

// cursor_push is declared in page.h
// cursor_init is declared in page.h
// cursor_unref is declared in page.h

// Inline forwarding functions for member functions (for backward compatibility)
// These forward to the corresponding member functions
inline void cursor_pop(fds::cursor *mc) {
	mc->pop();
}

inline int cursor_sibling(fds::cursor *mc, int move_right) {
	return mc->sibling(move_right);
}

inline int cursor_next(fds::cursor *mc, fds::val *key, fds::val *data, fds::CursorOp op) {
	return mc->next(key, data, op);
}

inline int cursor_prev(fds::cursor *mc, fds::val *key, fds::val *data, fds::CursorOp op) {
	return mc->prev(key, data, op);
}

inline int cursor_set(fds::cursor *mc, fds::val *key, fds::val *data, fds::CursorOp op, int *exactp) {
	return mc->set(key, data, op, exactp);
}

inline int cursor_first(fds::cursor *mc, fds::val *key, fds::val *data) {
	return mc->first(key, data);
}

inline int cursor_last(fds::cursor *mc, fds::val *key, fds::val *data) {
	return mc->last(key, data);
}

inline int cursor_touch(fds::cursor *mc) {
	return mc->touch();
}

inline int cursor_put_inner(fds::cursor *mc, fds::val *key, fds::val *data, unsigned int flags) {
	return mc->put_inner(key, data, flags);
}

inline int cursor_del_inner(fds::cursor *mc, unsigned int flags) {
	return mc->del_inner(flags);
}

inline int cursor_del0(fds::cursor *mc) {
	return mc->del0();
}

#if FDS_DEBUG
// Check cursor consistency.
// Debug function to verify cursor stack integrity.
// mc: cursor to check
void cursor_chk(fds::cursor *mc);
#endif

} // namespace fds::internal
