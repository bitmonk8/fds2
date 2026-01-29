// dbi.h
// FDS Database Handle (DBI) Operations
//
// This header contains declarations for database handle operations:
// opening/closing databases, setting comparison functions, retrieving
// statistics, and dropping databases.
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

/*============================================================================
 * Forward Declarations
 *============================================================================*/

// Note: fds::internal::txn, fds::internal::db, fds::internal::cursor types are defined in fds.h (included via internal.h).

/*============================================================================
 * Public DBI Function Declarations
 *
 * These functions are also declared in fds.h as part of the public API.
 * They are redeclared here for internal use within the library.
 *============================================================================*/

namespace fds {

// Close a database handle.
// See fds.h for full documentation.
void table_close(db_handle& env, tid dbi);

// Set a custom key comparison function for a database.
// See fds.h for full documentation.
int set_compare(internal::txn *txn, tid dbi, cmp_func *cmp);

// Set a custom duplicate sort function for a database.
// See fds.h for full documentation.
int set_dupsort(internal::txn *txn, tid dbi, cmp_func *cmp);

// Set a relocation function for a database.
// See fds.h for full documentation.
int set_relfunc(internal::txn *txn, tid dbi, rel_func *rel);

// Set a context pointer for the relocation function.
// See fds.h for full documentation.
int set_relctx(internal::txn *txn, tid dbi, void *ctx);

namespace internal {
	// Compare two data items according to a particular table's key ordering.
	// See fds.h for full documentation.
	int cmp(txn *txn, tid dbi, const val *a, const val *b);

	// Compare two data items according to a particular table's data ordering.
	// See fds.h for full documentation.
	int dcmp(txn *txn, tid dbi, const val *a, const val *b);
}

} // namespace fds

/*============================================================================
 * Internal DBI Function Declarations
 *============================================================================*/

namespace fds::internal {

// Open a database in the environment.
// See fds.h for full documentation.
int table_open(txn *txn, const char *name, unsigned int flags, tid *dbi);

// Retrieve the DB flags for a database handle.
// See fds.h for full documentation.
int table_flags(txn *txn, tid dbi, unsigned int *flags);

// Empty or delete+close a database.
// See fds.h for full documentation.
int table_drop(txn *txn, tid dbi, int del);

// Retrieve statistics for a database.
// See fds.h for full documentation.
int table_stat(txn *txn, tid dbi, stat *arg);

// Add all the DB's pages to the free list.
// mc: Cursor on the DB to free.
// subs: non-Zero to check for sub-DBs in this DB.
// Returns: 0 on success, non-zero on failure.
int table_drop0(fds::internal::cursor *mc, int subs);

// Set default comparison functions for a database.
// Called after database is opened to set defaults based on database flags.
// The user can then override them with set_compare() or set_dupsort().
// txn: A transaction handle returned by txn_begin()
// dbi: A database handle returned by table_open()
void default_cmp(fds::internal::txn *txn, fds::tid dbi);

// Internal delete operation.
// txn: A transaction handle.
// dbi: A database handle.
// key: The key to delete.
// data: Optional data value for FDS_DUPSORT databases.
// flags: Delete operation flags.
// Returns: 0 on success, non-zero on failure.
int del0(fds::internal::txn *txn, fds::tid dbi, fds::val *key, fds::val *data, unsigned flags);

// Internal table_close for use within FDS library when only db* is available
void table_close_internal(fds::internal::db *env, fds::tid dbi);

} // namespace fds::internal

