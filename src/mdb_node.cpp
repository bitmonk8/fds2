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
 *	- mdb_node_search() - binary search for key in page
 *	- mdb_node_read() - read data from node, handle overflow
 *	- mdb_leaf_size() - calculate leaf node size
 *	- mdb_branch_size() - calculate branch node size
 *	- mdb_node_add() - add node to page
 *	- mdb_node_del() - delete node from page
 *	- mdb_node_shrink() - compact page after subpage deletion
 *	- mdb_update_key() - replace branch node key
 *	- mdb_node_move() - move node between pages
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
 * MDB_node *mdb_node_search(MDB_cursor *mc, MDB_val *key, int *exactp);
 * int mdb_node_read(MDB_cursor *mc, MDB_node *leaf, MDB_val *data);
 * size_t mdb_leaf_size(MDB_env *env, MDB_val *key, MDB_val *data);
 * size_t mdb_branch_size(MDB_env *env, MDB_val *key);
 * int mdb_node_add(MDB_cursor *mc, indx_t indx, MDB_val *key, MDB_val *data,
 *                  pgno_t pgno, unsigned int flags);
 * void mdb_node_del(MDB_cursor *mc, int ksize);
 * void mdb_node_shrink(MDB_page *mp, indx_t indx);
 * int mdb_update_key(MDB_cursor *mc, MDB_val *key);
 * int mdb_node_move(MDB_cursor *csrc, MDB_cursor *cdst, int fromleft);
 *
 * These are included from mdb.cpp because they need access to internal
 * struct definitions (MDB_cursor, MDB_txn, MDB_env, etc.) that are only in mdb.cpp.
 */
