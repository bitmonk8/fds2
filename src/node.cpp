/** @file node.cpp
 *	@brief FDS Node Module - Stub for documentation
 *
 *	This file exists as a stub for module documentation purposes.
 *	The actual node function implementations are in core.cpp within
 *	namespace fds::internal{}.
 *
 *	Node functions provided (declared in node.h, defined in core.cpp):
 *	- fds_node_search() - binary search for key in page
 *	- fds_node_read() - read data from node, handle overflow
 *	- fds_leaf_size() - calculate leaf node size
 *	- fds_branch_size() - calculate branch node size
 *	- fds_node_add() - add node to page
 *	- fds_node_del() - delete node from page
 *	- fds_node_shrink() - compact page after subpage deletion
 *	- fds_update_key() - replace branch node key
 *	- fds_node_move() - move node between pages
 *
 *	All functions are in namespace fds::internal with backward-compatible
 *	using declarations at global scope in node.h.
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

#include "node.h"

/*
 * The implementations for the following functions are in core.cpp
 * within namespace fds::internal{}:
 *
 * FDS_node *fds_node_search(FDS_cursor *mc, FDS_val *key, int *exactp);
 * int fds_node_read(FDS_cursor *mc, FDS_node *leaf, FDS_val *data);
 * size_t fds_leaf_size(FDS_db *env, FDS_val *key, FDS_val *data);
 * size_t fds_branch_size(FDS_db *env, FDS_val *key);
 * int fds_node_add(FDS_cursor *mc, indx_t indx, FDS_val *key, FDS_val *data,
 *                  pgno_t pgno, unsigned int flags);
 * void fds_node_del(FDS_cursor *mc, int ksize);
 * void fds_node_shrink(FDS_page *mp, indx_t indx);
 * int fds_update_key(FDS_cursor *mc, FDS_val *key);
 * int fds_node_move(FDS_cursor *csrc, FDS_cursor *cdst, int fromleft);
 *
 * These are implemented in core.cpp because they need access to internal
 * struct definitions (FDS_cursor, FDS_txn, FDS_db, etc.).
 */
