/** @file mdb_btree.cpp
 *	@brief LMDB B-tree Module - Stub for verification
 *
 *	This file exists as a stub. The actual btree implementations are in
 *	mdb_btree.inc which is #included from mdb.cpp to give it access to
 *	internal struct definitions.
 *
 *	B-tree functions provided:
 *	- mdb_page_merge() - merge two pages during rebalancing
 *	- mdb_rebalance() - rebalance tree after deletion
 *	- mdb_page_split() - split full page during insertion
 *	- mdb_cursor_copy() - copy cursor state (helper function)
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

#include "mdb_btree.h"

/*
 * The implementations for the following functions are in mdb_btree.inc:
 *
 * int mdb_page_merge(MDB_cursor *csrc, MDB_cursor *cdst);
 * int mdb_rebalance(MDB_cursor *mc);
 * int mdb_page_split(MDB_cursor *mc, MDB_val *newkey, MDB_val *newdata,
 *                    pgno_t newpgno, unsigned int nflags);
 * void mdb_cursor_copy(const MDB_cursor *csrc, MDB_cursor *cdst);
 *
 * These are included from mdb.cpp because they need access to internal
 * struct definitions (MDB_cursor, MDB_txn, MDB_env, etc.) that are only in mdb.cpp.
 */
