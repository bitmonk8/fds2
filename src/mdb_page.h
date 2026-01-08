/** @file mdb_page.h
 *	@brief LMDB Page Structures and Operations
 *
 *	This header contains page flag definitions (PageFlags enum),
 *	page structures (MDB_page, MDB_page2), page macros, and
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

#include "mdb_internal.h"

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
	Leaf2    = 0x20,		/**< for #MDB_DUPFIXED records */
	Subp     = 0x40,		/**< for #MDB_DUPSORT sub-pages */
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

/*============================================================================
 * Backward Compatibility Macros
 *============================================================================*/

#define P_BRANCH   static_cast<uint16_t>(PageFlags::Branch)
#define P_LEAF     static_cast<uint16_t>(PageFlags::Leaf)
#define P_OVERFLOW static_cast<uint16_t>(PageFlags::Overflow)
#define P_META     static_cast<uint16_t>(PageFlags::Meta)
#define P_DIRTY    static_cast<uint16_t>(PageFlags::Dirty)
#define P_LEAF2    static_cast<uint16_t>(PageFlags::Leaf2)
#define P_SUBP     static_cast<uint16_t>(PageFlags::Subp)
#define P_LOOSE    static_cast<uint16_t>(PageFlags::Loose)
#define P_KEEP     static_cast<uint16_t>(PageFlags::Keep)
/** @} */

/*============================================================================
 * Page Structures
 *============================================================================*/

// Purpose: Common header for all page types in the memory-mapped B-tree storage.
// Public: Access fields via MP_* macros for alignment safety. Check mp_flags for type.
// Internal: Union mp_p holds pgno for disk pages, next pointer for in-memory free list.
//   mp_lower/mp_upper track free space; mp_pages used only for overflow page count.
/** Common header for all page types. The page type depends on #mp_flags.
 *
 * #P_BRANCH and #P_LEAF pages have unsorted '#MDB_node's at the end, with
 * sorted #mp_ptrs[] entries referring to them. Exception: #P_LEAF2 pages
 * omit mp_ptrs and pack sorted #MDB_DUPFIXED values after the page header.
 *
 * #P_OVERFLOW records occupy one or more contiguous pages where only the
 * first has a page header. They hold the real data of #F_BIGDATA nodes.
 *
 * #P_SUBP sub-pages are small leaf "pages" with duplicate data.
 * A node with flag #F_DUPDATA but not #F_SUBDATA contains a sub-page.
 * (Duplicate data can also go in sub-databases, which use normal pages.)
 *
 * #P_META pages contain #MDB_meta, the start point of an LMDB snapshot.
 *
 * Each non-metapage up to #MDB_meta.%mm_last_pg is reachable exactly once
 * in the snapshot: Either used by a database or listed in a freeDB record.
 */
typedef struct MDB_page {
#define	mp_pgno	mp_p.p_pgno
#define	mp_next	mp_p.p_next
	union {
		pgno_t		p_pgno;	/**< page number */
		struct MDB_page *p_next; /**< for in-memory list of freed pages */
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
} MDB_page;

// Purpose: Alternate page header for safe 2-byte aligned field access on strict-alignment architectures.
// Internal: Use MP_* macros which cast through MDB_page2 to avoid unaligned access faults.
/** Alternate page header, for 2-byte aligned access */
typedef struct MDB_page2 {
	uint16_t	mp2_p[sizeof(pgno_t)/2];
	uint16_t	mp2_pad;
	uint16_t	mp2_flags;
	indx_t		mp2_lower;
	indx_t		mp2_upper;
	indx_t		mp2_ptrs[0];
} MDB_page2;

/*============================================================================
 * Page Accessor Macros
 *============================================================================*/

#define MP_PGNO(p)	(((MDB_page2 *)(void *)(p))->mp2_p)
#define MP_PAD(p)	(((MDB_page2 *)(void *)(p))->mp2_pad)
#define MP_FLAGS(p)	(((MDB_page2 *)(void *)(p))->mp2_flags)
#define MP_LOWER(p)	(((MDB_page2 *)(void *)(p))->mp2_lower)
#define MP_UPPER(p)	(((MDB_page2 *)(void *)(p))->mp2_upper)
#define MP_PTRS(p)	(((MDB_page2 *)(void *)(p))->mp2_ptrs)

/*============================================================================
 * Page Size and Structure Constants
 *============================================================================*/

	/** Size of the page header, excluding dynamic data at the end */
constexpr unsigned PAGEHDRSZ = offsetof(MDB_page, mp_ptrs);

	/** Address of first usable data byte in a page, after the header */
inline void* METADATA(const MDB_page* p) noexcept {
	return (void*)((char*)(p) + PAGEHDRSZ);
}

	/** ITS#7713, change PAGEBASE to handle 65536 byte pages */
constexpr unsigned PAGEBASE = (MDB_DEVEL) ? PAGEHDRSZ : 0;

	/** Number of nodes on a page */
#define NUMKEYS(p)	 ((MP_LOWER(p) - (PAGEHDRSZ-PAGEBASE)) >> 1)

	/** The amount of space remaining in the page */
inline indx_t SIZELEFT(const MDB_page* p) noexcept {
	return static_cast<indx_t>(MP_UPPER(p) - MP_LOWER(p));
}

	/** The percentage of space used in the page, in tenths of a percent. */
#define PAGEFILL(env, p) (1000L * ((env)->me_psize - PAGEHDRSZ - SIZELEFT(p)) / \
				((env)->me_psize - PAGEHDRSZ))
	/** The minimum page fill factor, in tenths of a percent.
	 *	Pages emptier than this are candidates for merging.
	 */
constexpr int FILL_THRESHOLD = 250;

/*============================================================================
 * Page Type Test Functions
 *============================================================================*/

	/** Test if a page is a leaf page */
inline bool IS_LEAF(const MDB_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_LEAF);
}
	/** Test if a page is a LEAF2 page */
inline bool IS_LEAF2(const MDB_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_LEAF2);
}
	/** Test if a page is a branch page */
inline bool IS_BRANCH(const MDB_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_BRANCH);
}
	/** Test if a page is an overflow page */
inline bool IS_OVERFLOW(const MDB_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_OVERFLOW);
}
	/** Test if a page is a sub page */
inline bool IS_SUBP(const MDB_page* p) noexcept {
	return F_ISSET(MP_FLAGS(p), P_SUBP);
}

/*============================================================================
 * Overflow Page Helpers
 *============================================================================*/

	/** The number of overflow pages needed to store the given size. */
inline pgno_t OVPAGES(size_t size, unsigned psize) noexcept {
	return static_cast<pgno_t>((PAGEHDRSZ - 1 + size) / psize + 1);
}

	/** Link in #MDB_txn.%mt_loose_pgs list.
	 *  Kept outside the page header, which is needed when reusing the page.
	 */
#define NEXT_LOOSE_PAGE(p)		(*(MDB_page **)((p) + 2))

/*============================================================================
 * Page Number Copy Macro
 *============================================================================*/

	/** Copy a page number from src to dst */
#ifdef MISALIGNED_OK
#define COPY_PGNO(dst,src)	dst = src
#undef MP_PGNO
#define MP_PGNO(p)	((p)->mp_pgno)
#else
#if MDB_SIZE_MAX > 0xffffffffU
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

// Purpose: Flags for mdb_page_search() controlling traversal behavior
#define MDB_PS_MODIFY	1	// Touch pages for modification (CoW)
#define MDB_PS_ROOTONLY	2	// Only fetch root page, don't descend
#define MDB_PS_FIRST	4	// Navigate to first (leftmost) leaf
#define MDB_PS_LAST		8	// Navigate to last (rightmost) leaf

/*============================================================================
 * Page Split Flag
 *============================================================================*/

// Purpose: Flag for mdb_page_split() indicating key replacement rather than insertion
#define MDB_SPLIT_REPLACE	MDB_APPENDDUP	/**< newkey is not new */

/*============================================================================
 * Page Function Declarations
 *============================================================================*/

/* Forward declarations - full definitions in mdb.cpp or extracted modules */
struct MDB_txn;
struct MDB_cursor;
struct MDB_env;
struct MDB_val;
struct MDB_xcursor;
struct MDB_node;

/* Forward declarations for cursor functions used by page search */
int mdb_cursor_push(MDB_cursor *mc, MDB_page *mp);
void mdb_cursor_init(MDB_cursor *mc, MDB_txn *txn, MDB_dbi dbi, MDB_xcursor *mx);
/* Note: mdb_node_search and mdb_node_read are declared in mdb_node.h */

/*----------------------------------------------------------------------------
 * Page Allocation Functions
 *----------------------------------------------------------------------------*/

/** Allocate memory for a page.
 * Re-use old malloc'd pages first for singletons, otherwise just malloc.
 * @param[in] txn the transaction handle
 * @param[in] num number of pages to allocate
 * @return Address of allocated page, or NULL on failure.
 */
MDB_page *mdb_page_malloc(MDB_txn *txn, unsigned num);

/** Free a single page.
 * @param[in] env the environment handle
 * @param[in] mp the page to free
 */
void mdb_page_free(MDB_env *env, MDB_page *mp);

/** Free a dirty page.
 * @param[in] env the environment handle
 * @param[in] dp the dirty page to free
 */
void mdb_dpage_free(MDB_env *env, MDB_page *dp);

/** Free all dirty pages in a transaction's dirty list.
 * @param[in] txn the transaction handle
 */
void mdb_dlist_free(MDB_txn *txn);

/** Copy a page.
 * @param[in] dst the destination page
 * @param[in] src the source page
 * @param[in] psize the page size
 */
void mdb_page_copy(MDB_page *dst, MDB_page *src, unsigned int psize);

/*----------------------------------------------------------------------------
 * Page State Management Functions
 *----------------------------------------------------------------------------*/

/** Mark a page as dirty.
 * Add the page to the transaction's dirty list.
 * @param[in] txn the transaction handle
 * @param[in] mp the page to mark dirty
 */
void mdb_page_dirty(MDB_txn *txn, MDB_page *mp);

/** Create a new page.
 * Allocate and initialize a new page.
 * @param[in] mc cursor handle identifying the transaction and database
 * @param[in] flags page flags
 * @param[in] num number of overflow pages (1 for regular page)
 * @param[out] mp address of the new page
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_new(MDB_cursor *mc, uint32_t flags, int num, MDB_page **mp);

/** Touch a page: make it dirty and re-balance.
 * Set #MDB_TXN_ERROR on failure.
 * @param[in] mc cursor pointing to the page
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_touch(MDB_cursor *mc);

/** Return a page to the free list.
 * Mark page as loosely dirty, for reuse in this txn.
 * @param[in] mc cursor pointing to the page
 * @param[in] mp the page to free
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_loose(MDB_cursor *mc, MDB_page *mp);

/** Find the address of the page corresponding to a given page number.
 * Set #MDB_TXN_ERROR on failure.
 * @param[in] mc cursor for the page
 * @param[in] pgno the page number
 * @param[out] mp address of the found page
 * @param[out] lvl dirty list level (may be NULL)
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_get(MDB_cursor *mc, pgno_t pgno, MDB_page **mp, int *lvl);

/*----------------------------------------------------------------------------
 * Page Spill/Unspill Functions
 *----------------------------------------------------------------------------*/

/** Find a page in the spill list and make it writable.
 * @param[in] txn the transaction handle
 * @param[in] mp the spilled page
 * @param[out] ret address of the writable copy
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_unspill(MDB_txn *txn, MDB_page *mp, MDB_page **ret);

/** Spill dirty pages to disk when txn's dirty list is too large.
 * Write some dirty pages to disk, and call #mdb_pages_xkeep() to keep
 * pages that should remain dirty.
 * @param[in] m0 cursor
 * @param[in] key if non-NULL, key being added
 * @param[in] data if non-NULL, data being added
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_spill(MDB_cursor *m0, MDB_val *key, MDB_val *data);

/** Flush (write to disk) a sorted list of dirty pages.
 * @param[in] txn the transaction handle
 * @param[in] keep number of pages to keep in dirty list
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_flush(MDB_txn *txn, int keep);

/*----------------------------------------------------------------------------
 * Page Search Functions
 *----------------------------------------------------------------------------*/

/** Search for the page a given key should be in.
 * @param[in] mc cursor for the page
 * @param[in] key the key to search for (NULL for first/last)
 * @param[in] flags search flags (MDB_PS_*)
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_search(MDB_cursor *mc, MDB_val *key, int flags);

/** Search for the lowest key under the current branch page.
 * @param[in] mc cursor for the page
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_search_lowest(MDB_cursor *mc);

/** Search for the page a given key should be in, starting at root.
 * @param[in] mc cursor for the page
 * @param[in] key the key to search for
 * @param[in] modify if true, page may be modified
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_search_root(MDB_cursor *mc, MDB_val *key, int modify);

/*----------------------------------------------------------------------------
 * Page Merge/Split Functions
 *----------------------------------------------------------------------------*/

/** Merge a page with its neighbor.
 * @param[in] csrc cursor pointing to source page
 * @param[in] cdst cursor pointing to destination page
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_merge(MDB_cursor *csrc, MDB_cursor *cdst);

/** Split a page.
 * @param[in] mc cursor for the page
 * @param[in] newkey the key being inserted
 * @param[in] newdata the data being inserted
 * @param[in] newpgno the page number for branch node
 * @param[in] nflags flags for the new node
 * @return 0 on success, non-zero on failure.
 */
int mdb_page_split(MDB_cursor *mc, MDB_val *newkey, MDB_val *newdata,
				pgno_t newpgno, unsigned int nflags);

/*----------------------------------------------------------------------------
 * Page Reference Management (VL32 mode)
 *----------------------------------------------------------------------------*/

#ifdef MDB_VL32
/** Unref a page when done with it in VL32 mode.
 * @param[in] txn the transaction handle
 * @param[in] mp the page to unref
 */
void mdb_page_unref(MDB_txn *txn, MDB_page *mp);

#define MDB_PAGE_UNREF(txn, mp)	mdb_page_unref(txn, mp)
#else
#define MDB_PAGE_UNREF(txn, mp)	((void)0)
#endif

/** Unref all pages in cursor's stack.
 * @param[in] mc the cursor
 */
void mdb_cursor_unref(MDB_cursor *mc);

/*----------------------------------------------------------------------------
 * Helper Functions
 *----------------------------------------------------------------------------*/

/** Keep or mark pages for spilling.
 * @param[in] mc cursor
 * @param[in] pflags page flags to match
 * @param[in] all if true, mark all matching pages
 * @return 0 on success, non-zero on failure.
 */
int mdb_pages_xkeep(MDB_cursor *mc, unsigned pflags, int all);

/*----------------------------------------------------------------------------
 * Debug Helper Functions
 *----------------------------------------------------------------------------*/

#if MDB_DEBUG
/** Return the page number of mp which may be sub-page, for debug output.
 * @param[in] mp the page
 * @return the page number
 */
pgno_t mdb_dbg_pgno(MDB_page *mp);

/** Return a string describing the type of a leaf node.
 * @param[in] n the node
 * @return descriptive string
 */
const char *mdb_leafnode_type(MDB_node *n);

/** Display a key in hexadecimal and return the address of the result.
 * @param[in] key the key to display
 * @param[in] buf the buffer to write into. Should always be #DKBUF.
 * @return The key in hexadecimal form.
 */
char *mdb_dkey(MDB_val *key, char *buf);

/** Display all the keys in the page.
 * Debug function to dump page contents to stderr.
 * @param[in] mp the page to display
 */
void mdb_page_list(MDB_page *mp);
#endif /* MDB_DEBUG */
