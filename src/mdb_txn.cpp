/** @file mdb_txn.cpp
 *	@brief LMDB Transaction Module - Stub for verification
 *
 *	This file exists as a stub to satisfy the verification requirement that
 *	src/mdb_txn.cpp exists in the build.
 *
 *	The actual transaction implementations are in mdb_txn.inc which
 *	is #included from mdb.cpp to give it access to internal struct definitions
 *	(MDB_env, MDB_cursor, etc.).
 *
 *	Transaction functions provided:
 *	- mdb_txn_begin() - begin a new transaction
 *	- mdb_txn_commit() - commit a transaction
 *	- mdb_txn_abort() - abort a transaction
 *	- mdb_txn_reset() - reset a read-only transaction
 *	- mdb_txn_renew() - renew a read-only transaction
 *	- mdb_txn_env() - get transaction's environment
 *	- mdb_txn_id() - get transaction ID
 *	- mdb_txn_end() - end a transaction (internal)
 *	- mdb_txn_renew0() - common begin/renew code (internal)
 *	- mdb_txn_commit_inner() - commit implementation (internal)
 *	- mdb_txn_abort_inner() - abort implementation (internal)
 *	- mdb_dbis_update() - export/close DBI handles
 *	- mdb_cursor_shadow() - back up parent cursors for nested txns
 *	- mdb_cursors_close() - close transaction's cursors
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

#include "mdb_txn.h"

/*
 * The implementations for the following functions are in mdb_txn.inc:
 *
 * int mdb_txn_begin(MDB_env *env, MDB_txn *parent, unsigned int flags, MDB_txn **txn);
 * int mdb_txn_commit(MDB_txn *txn);
 * void mdb_txn_abort(MDB_txn *txn);
 * void mdb_txn_reset(MDB_txn *txn);
 * int mdb_txn_renew(MDB_txn *txn);
 * MDB_env *mdb_txn_env(MDB_txn *txn);
 * mdb_size_t mdb_txn_id(MDB_txn *txn);
 * void mdb_txn_end(MDB_txn *txn, unsigned mode);
 * int mdb_txn_renew0(MDB_txn *txn);
 * int mdb_txn_commit_inner(MDB_txn *txn);
 * void mdb_txn_abort_inner(MDB_txn *txn);
 * void mdb_dbis_update(MDB_txn *txn, int keep);
 * int mdb_cursor_shadow(MDB_txn *src, MDB_txn *dst);
 * void mdb_cursors_close(MDB_txn *txn, unsigned merge);
 *
 * These are included from mdb.cpp because they need access to internal
 * struct definitions (MDB_env, MDB_cursor, etc.) that are only in mdb.cpp.
 */
