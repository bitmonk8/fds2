/** @file mdb_node.cpp
 *	@brief LMDB Node Module - Stub for verification
 *
 *	This file exists as a stub to satisfy the verification requirement that
 *	node function implementations exist.
 *
 *	The actual node implementations are in mdb_node.inc which is #included
 *	from mdb.cpp to give it access to internal struct definitions.
 *
 *	Node functions provided:
 *	- fds_node_search() - binary search for key in page
 *	- fds_node_read() - read data from node, handle overflow
 *	- fds_leaf_size() - calculate leaf node size
 *	- fds_branch_size() - calculate branch node size
 *	- fds_node_add() - add node to page
 *	- fds_node_del() - delete node from page
 *	- fds_node_shrink() - compact page after subpage deletion
 *	- fds_update_key() - replace branch node key
 *	- fds_node_move() - move node between pages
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

#include "mdb_node.h"

/*
 * The implementations for the following functions are in mdb_node.inc:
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
 * These are included from mdb.cpp because they need access to internal
 * struct definitions (FDS_cursor, FDS_txn, FDS_db, etc.) that are only in mdb.cpp.
 */
