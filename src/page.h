/** @file mdb_page.h
 *	@brief LMDB Page Structures and Operations
 *
 *	This header contains page flag definitions (PageFlags enum),
 *	page structures (FDS_page, FDS_page2), page macros, and
 *	declarations for page allocation/management functions.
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

namespace fds::internal {

/*============================================================================
 * Page Flags
 *============================================================================*/

/**	@defgroup mdb_page	Page Flags
 *	@ingroup internal
 *	Flags for the page headers.
 *	@{
 */
// Purpose: Identifies page type (Branch/Leaf/Overflow/Meta) and state (Dirty/Loose/Keep)
// for the B-tree storage layer. Combined via bitwise OR in mp_flags field.
enum class PageFlags : uint16_t {
	None     = 0x00,		/**< no flags */
	Branch   = 0x01,		/**< branch page */
	Leaf     = 0x02,		/**< leaf page */
	Overflow = 0x04,		/**< overflow page */
	Meta     = 0x08,		/**< meta page */
	Dirty    = 0x10,		/**< dirty page, also set for subpage pages */
	Leaf2    = 0x20,		/**< for #FDS_DUPFIXED records */
	Subp     = 0x40,		/**< for #FDS_DUPSORT sub-pages */
	Loose    = 0x4000,		/**< page was dirtied then freed, can be reused */
	Keep     = 0x8000		/**< leave this page alone during spill */
};

/** Bitwise OR for PageFlags */
constexpr PageFlags operator|(PageFlags a, PageFlags b) noexcept {
	return static_cast<PageFlags>(static_cast<uint16_t>(a) | static_cast<uint16_t>(b));
}
/** Bitwise AND for PageFlags */
constexpr PageFlags operator&(PageFlags a, PageFlags b) noexcept {
	return static_cast<PageFlags>(static_cast<uint16_t>(a) & static_cast<uint16_t>(b));
}
/** Bitwise XOR for PageFlags */
constexpr PageFlags operator^(PageFlags a, PageFlags b) noexcept {
	return static_cast<PageFlags>(static_cast<uint16_t>(a) ^ static_cast<uint16_t>(b));
}
/** Bitwise NOT for PageFlags */
constexpr PageFlags operator~(PageFlags a) noexcept {
	return static_cast<PageFlags>(~static_cast<uint16_t>(a));
}
/** Bitwise OR-assign for PageFlags */
constexpr PageFlags& operator|=(PageFlags& a, PageFlags b) noexcept {
	return a = a | b;
}
/** Bitwise AND-assign for PageFlags */
constexpr PageFlags& operator&=(PageFlags& a, PageFlags b) noexcept {
	return a = a & b;
}
/** Bitwise XOR-assign for PageFlags */
constexpr PageFlags& operator^=(PageFlags& a, PageFlags b) noexcept {
	return a = a ^ b;
}
/** Test if PageFlags is non-zero (for use in boolean contexts) */
constexpr bool operator!(PageFlags a) noexcept {
	return static_cast<uint16_t>(a) == 0;
}

} // namespace fds::internal

/*============================================================================
 * Backward Compatibility Macros
 *============================================================================*/

#define P_BRANCH   static_cast<uint16_t>(fds::internal::PageFlags::Branch)
#define P_LEAF     static_cast<uint16_t>(fds::internal::PageFlags::Leaf)
#define P_OVERFLOW static_cast<uint16_t>(fds::internal::PageFlags::Overflow)
#define P_META     static_cast<uint16_t>(fds::internal::PageFlags::Meta)
#define P_DIRTY    static_cast<uint16_t>(fds::internal::PageFlags::Dirty)
#define P_LEAF2    static_cast<uint16_t>(fds::internal::PageFlags::Leaf2)
#define P_SUBP     static_cast<uint16_t>(fds::internal::PageFlags::Subp)
#define P_LOOSE    static_cast<uint16_t>(fds::internal::PageFlags::Loose)
#define P_KEEP     static_cast<uint16_t>(fds::internal::PageFlags::Keep)
/** @} */

namespace fds::internal {

/*============================================================================
 * Page Structures
 *============================================================================*/

// Purpose: Common header for all page types in the memory-mapped B-tree storage.
// Public: Access fields via MP_* macros for alignment safety. Check mp_flags for type.
// Internal: Union mp_p holds pgno for disk pages, next pointer for in-memory free list.
//   mp_lower/mp_upper track free space; mp_pages used only for overflow page count.
/** Common header for all page types. The page type depends on #mp_flags.
 *
 * #P_BRANCH and #P_LEAF pages have unsorted '#FDS_node's at the end, with
 * sorted #mp_ptrs[] entries referring to them. Exception: #P_LEAF2 pages
 * omit mp_ptrs and pack sorted #FDS_DUPFIXED values after the page header.
 *
 * #P_OVERFLOW records occupy one or more contiguous pages where only the
 * first has a page header. They hold the real data of #F_BIGDATA nodes.
 *
 * #P_SUBP sub-pages are small leaf "pages" with duplicate data.
 * A node with flag #F_DUPDATA but not #F_SUBDATA contains a sub-page.
 * (Duplicate data can also go in sub-databases, which use normal pages.)
 *
 * #P_META pages contain #FDS_meta, the start point of an LMDB snapshot.
 *
 * Each non-metapage up to #FDS_meta.%mm_last_pg is reachable exactly once
 * in the snapshot: Either used by a database or listed in a freeDB record.
 */
struct FDS_page {
#define	mp_pgno	mp_p.p_pgno
#define	mp_next	mp_p.p_next
	union {
		pgno_t		p_pgno;	/**< page number */
		struct FDS_page *p_next; /**< for in-memory list of freed pages */
	} mp_p;
	uint16_t	mp_pad;			/**< key size if this is a LEAF2 page */
	uint16_t	mp_flags;		/**< @ref mdb_page (PageFlags) */
#define mp_lower	mp_pb.pb.pb_lower
#define mp_upper	mp_pb.pb.pb_upper
#define mp_pages	mp_pb.pb_pages
	union {
		struct {
			indx_t		pb_lower;		/**< lower bound of free space */
			indx_t		pb_upper;		/**< upper bound of free space */
		} pb;
		uint32_t	pb_pages;	/**< number of overflow pages */
	} mp_pb;
	indx_t		mp_ptrs[0];		/**< dynamic size */
};

// Purpose: Alternate page header for safe 2-byte aligned field access on strict-alignment architectures.
// Internal: Use MP_* macros which cast through FDS_page2 to avoid unaligned access faults.
/** Alternate page header, for 2-byte aligned access */
struct FDS_page2 {
	uint16_t	mp2_p[sizeof(pgno_t)/2];
	uint16_t	mp2_pad;
	uint16_t	mp2_flags;
	indx_t		mp2_lower;
	indx_t		mp2_upper;
	indx_t		mp2_ptrs[0];
};

} // namespace fds::internal

/*============================================================================
 * Page Accessor Macros
 *============================================================================*/

#define MP_PGNO(p)	(((fds::internal::FDS_page2 *)(void *)(p))->mp2_p)
#define MP_PAD(p)	(((fds::internal::FDS_page2 *)(void *)(p))->mp2_pad)
#define MP_FLAGS(p)	(((fds::internal::FDS_page2 *)(void *)(p))->mp2_flags)
#define MP_LOWER(p)	(((fds::internal::FDS_page2 *)(void *)(p))->mp2_lower)
#define MP_UPPER(p)	(((fds::internal::FDS_page2 *)(void *)(p))->mp2_upper)
#define MP_PTRS(p)	(((fds::internal::FDS_page2 *)(void *)(p))->mp2_ptrs)

namespace fds::internal {

/*============================================================================
 * Page Size and Structure Constants
 *============================================================================*/

	/** Size of the page header, excluding dynamic data at the end */
constexpr unsigned PAGEHDRSZ = offsetof(FDS_page, mp_ptrs);

	/** Address of first usable data byte in a page, after the header */
inline void* METADATA(const FDS_page* p) noexcept {
	return (void*)((char*)(p) + PAGEHDRSZ);
}

	/** ITS#7713, change PAGEBASE to handle 65536 byte pages */
constexpr unsigned PAGEBASE = (FDS_DEVEL) ? PAGEHDRSZ : 0;

} // namespace fds::internal

	/** Number of nodes on a page */
#define NUMKEYS(p)	 ((MP_LOWER(p) - (fds::internal::PAGEHDRSZ-fds::internal::PAGEBASE)) >> 1)

namespace fds::internal {

	/** The amount of space remaining in the page */
inline indx_t SIZELEFT(const FDS_page* p) noexcept {
	return static_cast<indx_t>(MP_UPPER(p) - MP_LOWER(p));
}

} // namespace fds::internal

	/** The percentage of space used in the page, in tenths of a percent. */
#define PAGEFILL(env, p) (1000L * ((env)->me_psize - fds::internal::PAGEHDRSZ - fds::internal::SIZELEFT(p)) / \
				((env)->me_psize - fds::internal::PAGEHDRSZ))

namespace fds::internal {

	/** The minimum page fill factor, in tenths of a percent.
	 *	Pages emptier than this are candidates for merging.
	 */
constexpr int FILL_THRESHOLD = 250;

/*============================================================================
 * Page Type Test Functions
 *============================================================================*/

	/** Test if a page is a leaf page */
inline bool IS_LEAF(const FDS_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_LEAF);
}
	/** Test if a page is a LEAF2 page */
inline bool IS_LEAF2(const FDS_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_LEAF2);
}
	/** Test if a page is a branch page */
inline bool IS_BRANCH(const FDS_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_BRANCH);
}
	/** Test if a page is an overflow page */
inline bool IS_OVERFLOW(const FDS_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_OVERFLOW);
}
	/** Test if a page is a sub page */
inline bool IS_SUBP(const FDS_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_SUBP);
}

/*============================================================================
 * Overflow Page Helpers
 *============================================================================*/

	/** The number of overflow pages needed to store the given size. */
inline pgno_t OVPAGES(size_t size, unsigned psize) noexcept {
	return static_cast<pgno_t>((PAGEHDRSZ - 1 + size) / psize + 1);
}

} // namespace fds::internal

	/** Link in #FDS_txn.%mt_loose_pgs list.
	 *  Kept outside the page header, which is needed when reusing the page.
	 */
#define NEXT_LOOSE_PAGE(p)		(*(fds::internal::FDS_page **)((p) + 2))

/*============================================================================
 * Page Number Copy Macro
 *============================================================================*/

	/** Copy a page number from src to dst */
#ifdef MISALIGNED_OK
#define COPY_PGNO(dst,src)	dst = src
#undef MP_PGNO
#define MP_PGNO(p)	((p)->mp_pgno)
#else
#if FDS_SIZE_MAX > 0xffffffffU
#define COPY_PGNO(dst,src)	do { \
	unsigned short *s, *d;	\
	s = (unsigned short *)&(src);	\
	d = (unsigned short *)&(dst);	\
	*d++ = *s++;	\
	*d++ = *s++;	\
	*d++ = *s++;	\
	*d = *s;	\
} while (0)
#else
#define COPY_PGNO(dst,src)	do { \
	unsigned short *s, *d;	\
	s = (unsigned short *)&(src);	\
	d = (unsigned short *)&(dst);	\
	*d++ = *s++;	\
	*d = *s;	\
} while (0)
#endif
#endif

/*============================================================================
 * Page Search Flags
 *============================================================================*/

// Purpose: Flags for fds_page_search() controlling traversal behavior
#define FDS_PS_MODIFY	1	// Touch pages for modification (CoW)
#define FDS_PS_ROOTONLY	2	// Only fetch root page, don't descend
#define FDS_PS_FIRST	4	// Navigate to first (leftmost) leaf
#define FDS_PS_LAST		8	// Navigate to last (rightmost) leaf

/*============================================================================
 * Page Split Flag
 *============================================================================*/

// Purpose: Flag for fds_page_split() indicating key replacement rather than insertion
#define FDS_SPLIT_REPLACE	FDS_APPENDDUP	/**< newkey is not new */

/*============================================================================
 * Page Function Declarations
 *============================================================================*/

/* Forward declarations for cursor functions used by page search
 * Note: These are implemented in cursor.cpp
 */
namespace fds::internal {
struct FDS_xcursor;  // Forward declaration

int fds_cursor_push(FDS_cursor *mc, FDS_page *mp);
void fds_cursor_init(FDS_cursor *mc, FDS_txn *txn, FDS_tid dbi, FDS_xcursor *mx);
} // namespace fds::internal

// Backward compatibility using declarations for cursor functions
using fds::internal::FDS_xcursor;
using fds::internal::fds_cursor_push;
using fds::internal::fds_cursor_init;
/* Note: fds_node_search and fds_node_read are declared in mdb_node.h */

namespace fds::internal {

/*----------------------------------------------------------------------------
 * Page Allocation Functions (implemented in core.cpp)
 *----------------------------------------------------------------------------*/

/** Allocate memory for a page.
 * Re-use old malloc'd pages first for singletons, otherwise just malloc.
 * @param[in] txn the transaction handle
 * @param[in] num number of pages to allocate
 * @return Address of allocated page, or NULL on failure.
 */
FDS_page *fds_page_malloc(FDS_txn *txn, unsigned num);

/** Free a single page.
 * @param[in] env the environment handle
 * @param[in] mp the page to free
 */
void fds_page_free(FDS_db *env, FDS_page *mp);

/** Free a dirty page.
 * @param[in] env the environment handle
 * @param[in] dp the dirty page to free
 */
void fds_dpage_free(FDS_db *env, FDS_page *dp);

/** Free all dirty pages in a transaction's dirty list.
 * @param[in] txn the transaction handle
 */
void fds_dlist_free(FDS_txn *txn);

/** Copy a page.
 * @param[in] dst the destination page
 * @param[in] src the source page
 * @param[in] psize the page size
 */
void fds_page_copy(FDS_page *dst, FDS_page *src, unsigned int psize);

/*----------------------------------------------------------------------------
 * Page State Management Functions (implemented in core.cpp)
 *----------------------------------------------------------------------------*/

/** Mark a page as dirty.
 * Add the page to the transaction's dirty list.
 * @param[in] txn the transaction handle
 * @param[in] mp the page to mark dirty
 */
void fds_page_dirty(FDS_txn *txn, FDS_page *mp);

/** Create a new page.
 * Allocate and initialize a new page.
 * @param[in] mc cursor handle identifying the transaction and database
 * @param[in] flags page flags
 * @param[in] num number of overflow pages (1 for regular page)
 * @param[out] mp address of the new page
 * @return 0 on success, non-zero on failure.
 */
int fds_page_new(FDS_cursor *mc, uint32_t flags, int num, FDS_page **mp);

/** Touch a page: make it dirty and re-balance.
 * Set #FDS_TXN_ERROR on failure.
 * @param[in] mc cursor pointing to the page
 * @return 0 on success, non-zero on failure.
 */
int fds_page_touch(FDS_cursor *mc);

/** Return a page to the free list.
 * Mark page as loosely dirty, for reuse in this txn.
 * @param[in] mc cursor pointing to the page
 * @param[in] mp the page to free
 * @return 0 on success, non-zero on failure.
 */
int fds_page_loose(FDS_cursor *mc, FDS_page *mp);

/** Find the address of the page corresponding to a given page number.
 * Set #FDS_TXN_ERROR on failure.
 * @param[in] mc cursor for the page
 * @param[in] pgno the page number
 * @param[out] mp address of the found page
 * @param[out] lvl dirty list level (may be NULL)
 * @return 0 on success, non-zero on failure.
 */
int fds_page_get(FDS_cursor *mc, pgno_t pgno, FDS_page **mp, int *lvl);

/*----------------------------------------------------------------------------
 * Page Spill/Unspill Functions (implemented in core.cpp)
 *----------------------------------------------------------------------------*/

/** Find a page in the spill list and make it writable.
 * @param[in] txn the transaction handle
 * @param[in] mp the spilled page
 * @param[out] ret address of the writable copy
 * @return 0 on success, non-zero on failure.
 */
int fds_page_unspill(FDS_txn *txn, FDS_page *mp, FDS_page **ret);

/** Spill dirty pages to disk when txn's dirty list is too large.
 * Write some dirty pages to disk, and call #fds_pages_xkeep() to keep
 * pages that should remain dirty.
 * @param[in] m0 cursor
 * @param[in] key if non-NULL, key being added
 * @param[in] data if non-NULL, data being added
 * @return 0 on success, non-zero on failure.
 */
int fds_page_spill(FDS_cursor *m0, FDS_val *key, FDS_val *data);

/** Flush (write to disk) a sorted list of dirty pages.
 * @param[in] txn the transaction handle
 * @param[in] keep number of pages to keep in dirty list
 * @return 0 on success, non-zero on failure.
 */
int fds_page_flush(FDS_txn *txn, int keep);

/*----------------------------------------------------------------------------
 * Helper Functions (implemented in core.cpp)
 *----------------------------------------------------------------------------*/

/** Keep or mark pages for spilling.
 * @param[in] mc cursor
 * @param[in] pflags page flags to match
 * @param[in] all if true, mark all matching pages
 * @return 0 on success, non-zero on failure.
 */
int fds_pages_xkeep(FDS_cursor *mc, unsigned pflags, int all);

#ifdef FDS_VL32
/** Unref a page when done with it in VL32 mode.
 * @param[in] txn the transaction handle
 * @param[in] mp the page to unref
 */
void fds_page_unref(FDS_txn *txn, FDS_page *mp);
#endif

/*----------------------------------------------------------------------------
 * Page Search Functions (implemented in page.cpp)
 *----------------------------------------------------------------------------*/

/** Search for the page a given key should be in.
 * @param[in] mc cursor for the page
 * @param[in] key the key to search for (NULL for first/last)
 * @param[in] flags search flags (FDS_PS_*)
 * @return 0 on success, non-zero on failure.
 */
int fds_page_search(FDS_cursor *mc, FDS_val *key, int flags);

/** Search for the lowest key under the current branch page.
 * @param[in] mc cursor for the page
 * @return 0 on success, non-zero on failure.
 */
int fds_page_search_lowest(FDS_cursor *mc);

/** Search for the page a given key should be in, starting at root.
 * @param[in] mc cursor for the page
 * @param[in] key the key to search for
 * @param[in] modify if true, page may be modified
 * @return 0 on success, non-zero on failure.
 */
int fds_page_search_root(FDS_cursor *mc, FDS_val *key, int modify);

} // namespace fds::internal

// Bring page search functions into global scope for backward compatibility
using fds::internal::fds_page_search;
using fds::internal::fds_page_search_lowest;
using fds::internal::fds_page_search_root;

/*----------------------------------------------------------------------------
 * Page Merge/Split Functions
 * Note: fds_page_merge and fds_page_split are declared in btree.h
 *----------------------------------------------------------------------------*/

/*----------------------------------------------------------------------------
 * Cursor Functions (implemented in cursor.cpp)
 *----------------------------------------------------------------------------*/

namespace fds::internal {
/** Unref all pages in cursor's stack.
 * @param[in] mc the cursor
 */
void fds_cursor_unref(FDS_cursor *mc);
} // namespace fds::internal

// Backward compatibility using declaration
using fds::internal::fds_cursor_unref;

/*----------------------------------------------------------------------------
 * VL32 Macro
 *----------------------------------------------------------------------------*/

#ifdef FDS_VL32
#define FDS_PAGE_UNREF(txn, mp)	fds::internal::fds_page_unref(txn, mp)
#else
#define FDS_PAGE_UNREF(txn, mp)	((void)0)
#endif

/*----------------------------------------------------------------------------
 * Debug Helper Functions (implemented in env.cpp)
 * Note: These will be moved to namespace by env.cpp sibling task
 *----------------------------------------------------------------------------*/

#if FDS_DEBUG
/** Return the page number of mp which may be sub-page, for debug output.
 * @param[in] mp the page
 * @return the page number
 */
pgno_t fds_dbg_pgno(FDS_page *mp);

/** Return a string describing the type of a leaf node.
 * @param[in] n the node
 * @return descriptive string
 */
const char *fds_leafnode_type(FDS_node *n);

/** Display a key in hexadecimal and return the address of the result.
 * @param[in] key the key to display
 * @param[in] buf the buffer to write into. Should always be #DKBUF.
 * @return The key in hexadecimal form.
 */
char *fds_dkey(FDS_val *key, char *buf);

/** Display all the keys in the page.
 * Debug function to dump page contents to stderr.
 * @param[in] mp the page to display
 */
void fds_page_list(FDS_page *mp);
#endif /* FDS_DEBUG */

// Backward compatibility - bring internal types into global scope
using fds::internal::PageFlags;
using fds::internal::FDS_page;
using fds::internal::FDS_page2;
using fds::internal::PAGEHDRSZ;
using fds::internal::METADATA;
using fds::internal::PAGEBASE;
using fds::internal::SIZELEFT;
using fds::internal::FILL_THRESHOLD;
using fds::internal::IS_LEAF;
using fds::internal::IS_LEAF2;
using fds::internal::IS_BRANCH;
using fds::internal::IS_OVERFLOW;
using fds::internal::IS_SUBP;
using fds::internal::OVPAGES;

// Bring page functions (implemented in core.cpp) into global scope for backward compatibility
// Note: fds_cursor_push, fds_cursor_init, fds_cursor_unref are implemented in cursor.cpp
// Note: fds_page_search, fds_page_search_lowest, fds_page_search_root are implemented in page.cpp (using declarations above)
using fds::internal::fds_page_malloc;
using fds::internal::fds_page_free;
using fds::internal::fds_dpage_free;
using fds::internal::fds_dlist_free;
using fds::internal::fds_page_copy;
using fds::internal::fds_page_dirty;
using fds::internal::fds_page_new;
using fds::internal::fds_page_touch;
using fds::internal::fds_page_loose;
using fds::internal::fds_page_get;
using fds::internal::fds_page_unspill;
using fds::internal::fds_page_spill;
using fds::internal::fds_page_flush;
using fds::internal::fds_pages_xkeep;
#ifdef FDS_VL32
using fds::internal::fds_page_unref;
#endif
