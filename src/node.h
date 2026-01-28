// FDS Node Structures and Operations
//
// This header contains node flag definitions (NodeFlags enum),
// node structures (FDS_node), node macros, and declarations
// for node manipulation functions.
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

// Flags for node headers.
// Purpose: Categorizes node content type for leaf nodes in B-tree pages
// Public: Use NodeFlags::BigData for overflow data, SubData for sub-databases, DupData for duplicate keys
// Internal: Branch nodes do not use flags; mn_flags field stores upper bits of pgno on 64-bit systems
enum class NodeFlags : uint16_t {
	None    = 0x00,         // no flags
	BigData = 0x01,         // data put on overflow page
	SubData = 0x02,         // data is a sub-database
	DupData = 0x04          // data has duplicates
};

// Bitwise OR for NodeFlags
constexpr NodeFlags operator|(NodeFlags a, NodeFlags b) noexcept {
	return static_cast<NodeFlags>(static_cast<uint16_t>(a) | static_cast<uint16_t>(b));
}
// Bitwise AND for NodeFlags
constexpr NodeFlags operator&(NodeFlags a, NodeFlags b) noexcept {
	return static_cast<NodeFlags>(static_cast<uint16_t>(a) & static_cast<uint16_t>(b));
}
// Bitwise XOR for NodeFlags
constexpr NodeFlags operator^(NodeFlags a, NodeFlags b) noexcept {
	return static_cast<NodeFlags>(static_cast<uint16_t>(a) ^ static_cast<uint16_t>(b));
}
// Bitwise NOT for NodeFlags
constexpr NodeFlags operator~(NodeFlags a) noexcept {
	return static_cast<NodeFlags>(~static_cast<uint16_t>(a));
}
// Bitwise OR-assign for NodeFlags
constexpr NodeFlags& operator|=(NodeFlags& a, NodeFlags b) noexcept {
	return a = a | b;
}
// Bitwise AND-assign for NodeFlags
constexpr NodeFlags& operator&=(NodeFlags& a, NodeFlags b) noexcept {
	return a = a | b;
}
// Bitwise XOR-assign for NodeFlags
constexpr NodeFlags& operator^=(NodeFlags& a, NodeFlags b) noexcept {
	return a = a ^ b;
}
// Test if NodeFlags is non-zero (for use in boolean contexts)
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

namespace fds::internal {
/*----------------------------------------------------------------------------
 * Node Add Flags Mask
 *----------------------------------------------------------------------------*/

// Purpose: Bitmask for valid flags passed to node_add()
// Public: Extracts NodeFlags (DupData, SubData) plus operation flags (WriteFlags::Reserve, WriteFlags::Append)
// Internal: Used in cursor_put to filter incoming flags before passing to node_add/page_split
constexpr unsigned int NODE_ADD_FLAGS_MASK =
    fromNodeFlags(NodeFlags::DupData | NodeFlags::SubData) | static_cast<unsigned>(fds::WriteFlags::Reserve) | static_cast<unsigned>(fds::WriteFlags::Append);

/*============================================================================
 * Node Structure
 *============================================================================*/

// Purpose: Header for a single key/data pair within a B-tree page (8 bytes)
// Public: Access via NODEKEY(), NODEDATA(), NODEKSZ(), NODEDSZ(), NODEPGNO() macros
// Internal: mn_lo/mn_hi store data size (leaf) or child pgno (branch); layout is endian-dependent
// Note: mn_flags stores NodeFlags for leaf nodes, but upper pgno bits for branch nodes on 64-bit
//
// Used in pages of type P_BRANCH and P_LEAF without P_LEAF2.
// We guarantee 2-byte alignment for FDS_node's.
//
// mn_lo and mn_hi are used for data size on leaf nodes, and for child pgno on branch nodes.
// On 64-bit platforms, mn_flags is also used for pgno (branch nodes have no flags).
// Lo and hi are in host byte order in case some accesses can be optimized to 32-bit word access.
//
// Leaf node flags describe node contents: NodeFlags::BigData means the data part is
// the page number of an overflow page. NodeFlags::DupData and NodeFlags::SubData can be
// combined for duplicate data in sub-page/sub-database, or named databases (just SubData).
struct FDS_node {
	// part of data size or pgno
#if BYTE_ORDER == LITTLE_ENDIAN
	unsigned short	mn_lo, mn_hi;
#else
	unsigned short	mn_hi, mn_lo;
#endif
	// For leaf nodes: NodeFlags (BigData, SubData, DupData)
	// For branch nodes on 64-bit: upper 16 bits of child page number
	unsigned short	mn_flags;
	unsigned short	mn_ksize;       // key size
	char		mn_data[1];         // key and data are appended here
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
inline size_t INDXSIZE(const fds::val* k) noexcept {
	return NODESIZE + (k == nullptr ? 0 : k->mv_size);
}

// Purpose: Calculate bytes needed for a leaf node (header + key + data)
inline size_t LEAFSIZE(const fds::val* k, const fds::val* d) noexcept {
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

// Purpose: Copy node's key size and pointer into fds::val if keyptr is not null
inline void FDS_GET_KEY(const FDS_node* node, fds::val* keyptr) noexcept {
	if (keyptr != nullptr) {
		keyptr->mv_size = NODEKSZ(node);
		keyptr->mv_data = NODEKEY(node);
	}
}

// Purpose: Copy node's key size and pointer into fds::val reference (always sets)
inline void FDS_GET_KEY2(const FDS_node* node, fds::val& key) noexcept {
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
// Public: Equivalent to testing (node->mn_flags & NodeFlags::BigData)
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

namespace fds::internal {

/*============================================================================
 * Node Function Declarations
 *============================================================================*/

/*----------------------------------------------------------------------------
 * Node Search Functions
 *----------------------------------------------------------------------------*/

// Purpose: Search for a key within a B-tree page using binary search
// Public: mc is cursor for operation, key is search key, exactp (out) is 1 if exact match, 0 otherwise
// Returns: The node containing the key, or nullptr if not found. Updates mc->mc_ki with found index.
FDS_node *node_search(fds::internal::cursor *mc, fds::val *key, int *exactp);

// Purpose: Return the data associated with a given node
// Public: mc is cursor, leaf is the node to read, data (out) is updated to point to node's data
// Returns: 0 on success, non-zero on failure. Handles overflow pages transparently.
int node_read(fds::internal::cursor *mc, FDS_node *leaf, fds::val *data);

/*----------------------------------------------------------------------------
 * Node Size Calculation Functions
 *----------------------------------------------------------------------------*/

// Purpose: Calculate the size of a leaf node
// Public: env is environment handle, key and data are for the node
// Returns: Number of bytes needed to store the node (includes indx_t slot, even-aligned)
size_t leaf_size(fds::internal::db *env, fds::val *key, fds::val *data);

// Purpose: Calculate the size of a branch node (no data, just key + child pgno)
// Public: env is environment handle, key is the key for the node
// Returns: Number of bytes needed to store the node (includes indx_t slot)
size_t branch_size(fds::internal::db *env, fds::val *key);

/*----------------------------------------------------------------------------
 * Node Manipulation Functions
 *----------------------------------------------------------------------------*/

// Purpose: Add a node to the page pointed to by the cursor
// Public: mc is cursor, indx is insertion index, key/data are node content, pgno for branch nodes
// Returns: 0 on success. ENOMEM if overflow allocation fails, fds::Error::PageFull if no room (shouldn't happen)
int node_add(fds::internal::cursor *mc, indx_t indx,
    fds::val *key, fds::val *data, pgno_t pgno, unsigned int flags);

// Purpose: Delete the specified node from a page
// Public: mc is cursor pointing to node to delete, ksize is used only for FDS_DUPFIXED databases
void node_del(fds::internal::cursor *mc, int ksize);

// Purpose: Compact the main page after deleting a node on a subpage
// Public: mp is the main page, indx is the index of the subpage on the main page
void node_shrink(FDS_page *mp, indx_t indx);

// Purpose: Move a node from source to destination cursor during B-tree rebalancing
// Public: csrc is source cursor, cdst is destination cursor, fromleft indicates direction
// Returns: 0 on success, non-zero on failure
int node_move(fds::internal::cursor *csrc, fds::internal::cursor *cdst, int fromleft);

// Purpose: Replace the key for a branch node with a new key
// Public: mc is cursor pointing to the node, key is the new key value
// Returns: 0 on success, non-zero on failure. May trigger page split if key is larger.
int update_key(fds::internal::cursor *mc, fds::val *key);

} // namespace fds::internal
