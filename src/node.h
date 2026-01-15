/** @file mdb_node.h
 *	@brief LMDB Node Structures and Operations
 *
 *	This header contains node flag definitions (NodeFlags enum),
 *	node structures (FDS_node), node macros, and declarations
 *	for node manipulation functions.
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
#include "page.h"

namespace fds::internal {

/*============================================================================
 * Node Flags
 *============================================================================*/

/** @defgroup mdb_node Node Flags
 *	@ingroup internal
 *	Flags for node headers.
 *	@{
 */
// Purpose: Categorizes node content type for leaf nodes in B-tree pages
// Public: Use NodeFlags::BigData for overflow data, SubData for sub-databases, DupData for duplicate keys
// Internal: Branch nodes do not use flags; mn_flags field stores upper bits of pgno on 64-bit systems
enum class NodeFlags : uint16_t {
	None    = 0x00,			/**< no flags */
	BigData = 0x01,			/**< data put on overflow page */
	SubData = 0x02,			/**< data is a sub-database */
	DupData = 0x04			/**< data has duplicates */
};

/** Bitwise OR for NodeFlags */
constexpr NodeFlags operator|(NodeFlags a, NodeFlags b) noexcept {
	return static_cast<NodeFlags>(static_cast<uint16_t>(a) | static_cast<uint16_t>(b));
}
/** Bitwise AND for NodeFlags */
constexpr NodeFlags operator&(NodeFlags a, NodeFlags b) noexcept {
	return static_cast<NodeFlags>(static_cast<uint16_t>(a) & static_cast<uint16_t>(b));
}
/** Bitwise XOR for NodeFlags */
constexpr NodeFlags operator^(NodeFlags a, NodeFlags b) noexcept {
	return static_cast<NodeFlags>(static_cast<uint16_t>(a) ^ static_cast<uint16_t>(b));
}
/** Bitwise NOT for NodeFlags */
constexpr NodeFlags operator~(NodeFlags a) noexcept {
	return static_cast<NodeFlags>(~static_cast<uint16_t>(a));
}
/** Bitwise OR-assign for NodeFlags */
constexpr NodeFlags& operator|=(NodeFlags& a, NodeFlags b) noexcept {
	return a = a | b;
}
/** Bitwise AND-assign for NodeFlags */
constexpr NodeFlags& operator&=(NodeFlags& a, NodeFlags b) noexcept {
	return a = a | b;
}
/** Bitwise XOR-assign for NodeFlags */
constexpr NodeFlags& operator^=(NodeFlags& a, NodeFlags b) noexcept {
	return a = a ^ b;
}
/** Test if NodeFlags is non-zero (for use in boolean contexts) */
constexpr bool operator!(NodeFlags a) noexcept {
	return static_cast<uint16_t>(a) == 0;
}

/*----------------------------------------------------------------------------
 * NodeFlags Helper Functions
 *----------------------------------------------------------------------------*/

// Purpose: Test if a specific flag is set in NodeFlags
// Public: Returns true if flag is present, false otherwise
constexpr bool hasFlag(NodeFlags flags, NodeFlags flag) noexcept {
	return (flags & flag) != NodeFlags::None;
}

// Purpose: Test if a specific flag is set in a raw uint16_t value
// Public: Allows testing raw mn_flags values against NodeFlags enum values
constexpr bool hasNodeFlag(uint16_t raw, NodeFlags flag) noexcept {
	return (raw & static_cast<uint16_t>(flag)) != 0;
}

// Purpose: Convert raw uint16_t to NodeFlags (extracts only valid flag bits)
// Public: Masks to valid NodeFlags bits (0x07 = BigData|SubData|DupData)
constexpr NodeFlags toNodeFlags(uint16_t raw) noexcept {
	return static_cast<NodeFlags>(raw & 0x07);
}

// Purpose: Convert NodeFlags to uint16_t for storage
// Public: Used when assigning to mn_flags field
constexpr uint16_t fromNodeFlags(NodeFlags flags) noexcept {
	return static_cast<uint16_t>(flags);
}

// Purpose: Extract NodeFlags from unsigned int flags (strips FDS_RESERVE, FDS_APPEND, etc.)
// Public: Used in node_add to extract node flags from combined operation flags
constexpr NodeFlags extractNodeFlags(unsigned int flags) noexcept {
	return static_cast<NodeFlags>(flags & 0x07);
}

} // namespace fds::internal

/*============================================================================
 * Backward Compatibility Macros
 *============================================================================*/

#define F_BIGDATA  static_cast<uint16_t>(fds::internal::NodeFlags::BigData)
#define F_SUBDATA  static_cast<uint16_t>(fds::internal::NodeFlags::SubData)
#define F_DUPDATA  static_cast<uint16_t>(fds::internal::NodeFlags::DupData)

/** valid flags for #node_add() */
#define	NODE_ADD_FLAGS	(F_DUPDATA|F_SUBDATA|FDS_RESERVE|FDS_APPEND)
/** @} */

namespace fds::internal {
/*----------------------------------------------------------------------------
 * Node Add Flags Mask
 *----------------------------------------------------------------------------*/

// Purpose: Bitmask for valid flags passed to node_add()
// Public: Extracts NodeFlags (DupData, SubData) plus operation flags (FDS_RESERVE, FDS_APPEND)
// Internal: Used in cursor_put to filter incoming flags before passing to node_add/page_split
constexpr unsigned int NODE_ADD_FLAGS_MASK =
    fromNodeFlags(NodeFlags::DupData | NodeFlags::SubData) | FDS_RESERVE | FDS_APPEND;

/*============================================================================
 * Node Structure
 *============================================================================*/

	/** Header for a single key/data pair within a page.
	 * Used in pages of type #P_BRANCH and #P_LEAF without #P_LEAF2.
	 * We guarantee 2-byte alignment for 'FDS_node's.
	 *
	 * #mn_lo and #mn_hi are used for data size on leaf nodes, and for child
	 * pgno on branch nodes.  On 64 bit platforms, #mn_flags is also used
	 * for pgno.  (Branch nodes have no flags).  Lo and hi are in host byte
	 * order in case some accesses can be optimized to 32-bit word access.
	 *
	 * Leaf node flags describe node contents.  #F_BIGDATA says the node's
	 * data part is the page number of an overflow page with actual data.
	 * #F_DUPDATA and #F_SUBDATA can be combined giving duplicate data in
	 * a sub-page/sub-database, and named databases (just #F_SUBDATA).
	 */
// Purpose: Header for a single key/data pair within a B-tree page (8 bytes)
// Public: Access via NODEKEY(), NODEDATA(), NODEKSZ(), NODEDSZ(), NODEPGNO() macros
// Internal: mn_lo/mn_hi store data size (leaf) or child pgno (branch); layout is endian-dependent
// Note: mn_flags stores NodeFlags for leaf nodes, but upper pgno bits for branch nodes on 64-bit
struct FDS_node {
	/** part of data size or pgno
	 *	@{ */
#if BYTE_ORDER == LITTLE_ENDIAN
	unsigned short	mn_lo, mn_hi;
#else
	unsigned short	mn_hi, mn_lo;
#endif
	/** @} */
	// For leaf nodes: NodeFlags (BigData, SubData, DupData)
	// For branch nodes on 64-bit: upper 16 bits of child page number
	unsigned short	mn_flags;
	unsigned short	mn_ksize;		/**< key size */
	char		mn_data[1];			/**< key and data are appended here */
};

} // namespace fds::internal

/*============================================================================
 * Node Accessor Macros and Inline Functions
 *============================================================================*/

// Purpose: Size of node header in bytes (8), excludes key and data
#define NODESIZE	 offsetof(fds::internal::FDS_node, mn_data)

namespace fds::internal {

// Purpose: Bit position for upper 32 bits of 64-bit page numbers (0 on 32-bit systems)
constexpr int PGNO_TOPWORD = (static_cast<pgno_t>(-1) > 0xffffffffu) ? 32 : 0;

// Purpose: Calculate bytes needed for a branch node (header + key, no data)
inline size_t INDXSIZE(const FDS_val* k) noexcept {
	return NODESIZE + (k == nullptr ? 0 : k->mv_size);
}

// Purpose: Calculate bytes needed for a leaf node (header + key + data)
inline size_t LEAFSIZE(const FDS_val* k, const FDS_val* d) noexcept {
	return NODESIZE + k->mv_size + d->mv_size;
}

// Purpose: Get pointer to node at index i within page p
inline FDS_node* NODEPTR(const FDS_page* p, unsigned i) noexcept {
	return (FDS_node*)((char*)(p) + MP_PTRS(p)[i] + PAGEBASE);
}

// Purpose: Get pointer to the key data stored in node (starts at mn_data)
inline void* NODEKEY(const FDS_node* node) noexcept {
	return (void*)(node->mn_data);
}

// Purpose: Get pointer to the value data in a leaf node (follows key)
inline void* NODEDATA(const FDS_node* node) noexcept {
	return (void*)((char*)(node->mn_data) + node->mn_ksize);
}

// Purpose: Extract child page number from a branch node (mn_lo, mn_hi, and mn_flags on 64-bit)
inline pgno_t NODEPGNO(const FDS_node* node) noexcept {
	return node->mn_lo | (static_cast<pgno_t>(node->mn_hi) << 16) |
	       (PGNO_TOPWORD ? (static_cast<pgno_t>(node->mn_flags) << PGNO_TOPWORD) : 0);
}

} // namespace fds::internal

// Purpose: Store child page number into branch node fields
#define SETPGNO(node,pgno)	do { \
	(node)->mn_lo = (unsigned short)((pgno) & 0xffff); (node)->mn_hi = (unsigned short)((pgno) >> 16); \
	if (fds::internal::PGNO_TOPWORD) (node)->mn_flags = (unsigned short)((pgno) >> fds::internal::PGNO_TOPWORD); } while(0)

namespace fds::internal {

// Purpose: Get data size from a leaf node (stored in mn_lo and mn_hi)
inline unsigned NODEDSZ(const FDS_node* node) noexcept {
	return node->mn_lo | (static_cast<unsigned>(node->mn_hi) << 16);
}

} // namespace fds::internal

// Purpose: Store data size into leaf node fields (mn_lo and mn_hi)
#define SETDSZ(node,size)	do { \
	(node)->mn_lo = (unsigned)(size) & 0xffff; (node)->mn_hi = (unsigned)(size) >> 16;} while(0)

namespace fds::internal {

// Purpose: Get key size from node header (mn_ksize field)
inline unsigned short NODEKSZ(const FDS_node* node) noexcept {
	return node->mn_ksize;
}

// Purpose: Get key pointer in LEAF2 page (FDS_DUPFIXED, no node headers, contiguous fixed-size keys)
inline char* LEAF2KEY(const FDS_page* p, size_t i, size_t ks) noexcept {
	return (char*)(p) + PAGEHDRSZ + (i * ks);
}

// Purpose: Copy node's key size and pointer into FDS_val if keyptr is not null
inline void FDS_GET_KEY(const FDS_node* node, FDS_val* keyptr) noexcept {
	if (keyptr != nullptr) {
		keyptr->mv_size = NODEKSZ(node);
		keyptr->mv_data = NODEKEY(node);
	}
}

// Purpose: Copy node's key size and pointer into FDS_val reference (always sets)
inline void FDS_GET_KEY2(const FDS_node* node, FDS_val& key) noexcept {
	key.mv_size = NODEKSZ(node);
	key.mv_data = NODEKEY(node);
}

/*----------------------------------------------------------------------------
 * Node Flag Convenience Functions
 *----------------------------------------------------------------------------*/

// Purpose: Get NodeFlags from a leaf node
// Public: Only valid for leaf nodes; branch nodes store pgno bits in mn_flags
inline NodeFlags getNodeFlags(const FDS_node* node) noexcept {
	return toNodeFlags(node->mn_flags);
}

// Purpose: Set NodeFlags on a leaf node
// Public: Only valid for leaf nodes
inline void setNodeFlags(FDS_node* node, NodeFlags flags) noexcept {
	node->mn_flags = static_cast<unsigned short>(flags);
}

// Purpose: Test if a leaf node has a specific flag
// Public: Equivalent to F_ISSET(node->mn_flags, F_BIGDATA) etc.
inline bool nodeHasFlag(const FDS_node* node, NodeFlags flag) noexcept {
	return hasNodeFlag(node->mn_flags, flag);
}

// Purpose: Test if node data is on overflow page
inline bool nodeIsBigData(const FDS_node* node) noexcept {
	return hasNodeFlag(node->mn_flags, NodeFlags::BigData);
}

// Purpose: Test if node contains a sub-database
inline bool nodeIsSubData(const FDS_node* node) noexcept {
	return hasNodeFlag(node->mn_flags, NodeFlags::SubData);
}

// Purpose: Test if node has duplicate data
inline bool nodeIsDupData(const FDS_node* node) noexcept {
	return hasNodeFlag(node->mn_flags, NodeFlags::DupData);
}

} // namespace fds::internal

// Backward compatibility - bring internal types into global scope
using fds::internal::NodeFlags;
using fds::internal::FDS_node;
using fds::internal::PGNO_TOPWORD;
using fds::internal::INDXSIZE;
using fds::internal::LEAFSIZE;
using fds::internal::NODEPTR;
using fds::internal::NODEKEY;
using fds::internal::NODEDATA;
using fds::internal::NODEPGNO;
using fds::internal::NODEDSZ;
using fds::internal::NODEKSZ;
using fds::internal::LEAF2KEY;
using fds::internal::FDS_GET_KEY;
using fds::internal::FDS_GET_KEY2;

// NodeFlags helper functions
using fds::internal::hasFlag;
using fds::internal::hasNodeFlag;
using fds::internal::toNodeFlags;
using fds::internal::fromNodeFlags;
using fds::internal::extractNodeFlags;
using fds::internal::NODE_ADD_FLAGS_MASK;
using fds::internal::getNodeFlags;
using fds::internal::setNodeFlags;
using fds::internal::nodeHasFlag;
using fds::internal::nodeIsBigData;
using fds::internal::nodeIsSubData;
using fds::internal::nodeIsDupData;

namespace fds::internal {

/*============================================================================
 * Node Function Declarations
 *============================================================================*/

/*----------------------------------------------------------------------------
 * Node Search Functions
 *----------------------------------------------------------------------------*/

/** Search for the page a given key should be in.
 * Searches the node entries in a B-tree page, finding the position
 * where a key should be, and returning the node if an exact match exists.
 * @param[in] mc The cursor for this operation.
 * @param[in] key The key to search for.
 * @param[out] exactp Set to 1 if an exact match was found, 0 otherwise.
 * @return The node containing the key, or nullptr if not found.
 */
FDS_node *node_search(FDS_cursor *mc, FDS_val *key, int *exactp);

/** Return the data associated with a given node.
 * @param[in] mc The cursor for this operation.
 * @param[in] leaf The node being read.
 * @param[out] data Updated to point to the node's data.
 * @return 0 on success, non-zero on failure.
 */
int node_read(FDS_cursor *mc, FDS_node *leaf, FDS_val *data);

/*----------------------------------------------------------------------------
 * Node Size Calculation Functions
 *----------------------------------------------------------------------------*/

/** Calculate the size of a leaf node.
 * @param[in] env The environment handle.
 * @param[in] key The key for the node.
 * @param[in] data The data for the node.
 * @return The number of bytes needed to store the node.
 */
size_t leaf_size(FDS_db *env, FDS_val *key, FDS_val *data);

/** Calculate the size of a branch node.
 * @param[in] env The environment handle.
 * @param[in] key The key for the node.
 * @return The number of bytes needed to store the node.
 */
size_t branch_size(FDS_db *env, FDS_val *key);

/*----------------------------------------------------------------------------
 * Node Manipulation Functions
 *----------------------------------------------------------------------------*/

/** Add a node to the page pointed to by the cursor.
 * @param[in] mc The cursor for this operation.
 * @param[in] indx The index on the page where the new node should be added.
 * @param[in] key The key for the new node.
 * @param[in] data The data for the new node, if any.
 * @param[in] pgno The page number, if adding a branch node.
 * @param[in] flags Flags for the node.
 * @return 0 on success, non-zero on failure.
 */
int node_add(FDS_cursor *mc, indx_t indx,
    FDS_val *key, FDS_val *data, pgno_t pgno, unsigned int flags);

/** Delete the specified node from a page.
 * @param[in] mc Cursor pointing to the node to delete.
 * @param[in] ksize The size of a node. Only used if the page is
 * part of a #FDS_DUPFIXED database.
 */
void node_del(FDS_cursor *mc, int ksize);

/** Compact the main page after deleting a node on a subpage.
 * @param[in] mp The main page to operate on.
 * @param[in] indx The index of the subpage on the main page.
 */
void node_shrink(FDS_page *mp, indx_t indx);

/** Move a node from csrc to cdst.
 * @param[in] csrc Cursor pointing to the source node.
 * @param[in] cdst Cursor pointing to the destination.
 * @param[in] fromleft True if moving from left sibling.
 * @return 0 on success, non-zero on failure.
 */
int node_move(FDS_cursor *csrc, FDS_cursor *cdst, int fromleft);

/** Replace the key for a branch node with a new key.
 * @param[in] mc Cursor pointing to the node to operate on.
 * @param[in] key The new key to use.
 * @return 0 on success, non-zero on failure.
 */
int update_key(FDS_cursor *mc, FDS_val *key);

} // namespace fds::internal

// Backward compatibility - bring node functions into global scope
using fds::internal::node_search;
using fds::internal::node_read;
using fds::internal::leaf_size;
using fds::internal::branch_size;
using fds::internal::node_add;
using fds::internal::node_del;
using fds::internal::node_shrink;
using fds::internal::node_move;
using fds::internal::update_key;
