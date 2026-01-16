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

// Note: fds::txn, fds::db, fds::cursor types are defined in fds.h (included via internal.h).

/*============================================================================
 * Public DBI Function Declarations
 *
 * These functions are also declared in fds.h as part of the public API.
 * They are redeclared here for internal use within the library.
 *============================================================================*/

// Open a database in the environment.
// See fds.h for full documentation.
int fds_table_open(fds::txn *txn, const char *name, unsigned int flags, fds::tid *dbi);

// Close a database handle.
// See fds.h for full documentation.
void fds_table_close(fds::db *env, fds::tid dbi);

// Retrieve the DB flags for a database handle.
// See fds.h for full documentation.
int fds_table_flags(fds::txn *txn, fds::tid dbi, unsigned int *flags);

// Set a custom key comparison function for a database.
// See fds.h for full documentation.
int fds_set_compare(fds::txn *txn, fds::tid dbi, fds::cmp_func *cmp);

// Set a custom duplicate sort function for a database.
// See fds.h for full documentation.
int fds_set_dupsort(fds::txn *txn, fds::tid dbi, fds::cmp_func *cmp);

// Set a relocation function for a database.
// See fds.h for full documentation.
int fds_set_relfunc(fds::txn *txn, fds::tid dbi, fds::rel_func *rel);

// Set a context pointer for the relocation function.
// See fds.h for full documentation.
int fds_set_relctx(fds::txn *txn, fds::tid dbi, void *ctx);

// Empty or delete+close a database.
// See fds.h for full documentation.
int fds_table_drop(fds::txn *txn, fds::tid dbi, int del);

// Retrieve statistics for a database.
// See fds.h for full documentation.
int fds_table_stat(fds::txn *txn, fds::tid dbi, fds::stat *arg);

/*============================================================================
 * Internal DBI Function Declarations
 *============================================================================*/

namespace fds::internal {

// Add all the DB's pages to the free list.
// mc: Cursor on the DB to free.
// subs: non-Zero to check for sub-DBs in this DB.
// Returns: 0 on success, non-zero on failure.
int table_drop0(fds::cursor *mc, int subs);

// Set default comparison functions for a database.
// Called after database is opened to set defaults based on database flags.
// The user can then override them with fds_set_compare() or fds_set_dupsort().
// txn: A transaction handle returned by fds_txn_begin()
// dbi: A database handle returned by fds_table_open()
void default_cmp(fds::txn *txn, fds::tid dbi);

// Internal delete operation.
// txn: A transaction handle.
// dbi: A database handle.
// key: The key to delete.
// data: Optional data value for FDS_DUPSORT databases.
// flags: Delete operation flags.
// Returns: 0 on success, non-zero on failure.
int del0(fds::txn *txn, fds::tid dbi, fds::val *key, fds::val *data, unsigned flags);

} // namespace fds::internal

