/** @file mdb_dbi.h
 *	@brief LMDB Database Handle (DBI) Operations
 *
 *	This header contains declarations for database handle operations:
 *	opening/closing databases, setting comparison functions, retrieving
 *	statistics, and dropping databases.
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

/*============================================================================
 * Forward Declarations
 *============================================================================*/

struct FDS_txn;
struct FDS_db;
struct FDS_cursor;

/*============================================================================
 * Public DBI Function Declarations
 *
 * These functions are also declared in lmdb.h as part of the public API.
 * They are redeclared here for internal use within the library.
 *============================================================================*/

/** Open a database in the environment.
 * See lmdb.h for full documentation.
 */
int fds_table_open(FDS_txn *txn, const char *name, unsigned int flags, FDS_tid *dbi);

/** Close a database handle.
 * See lmdb.h for full documentation.
 */
void fds_table_close(FDS_db *env, FDS_tid dbi);

/** Retrieve the DB flags for a database handle.
 * See lmdb.h for full documentation.
 */
int fds_table_flags(FDS_txn *txn, FDS_tid dbi, unsigned int *flags);

/** Set a custom key comparison function for a database.
 * See lmdb.h for full documentation.
 */
int fds_set_compare(FDS_txn *txn, FDS_tid dbi, FDS_cmp_func *cmp);

/** Set a custom duplicate sort function for a database.
 * See lmdb.h for full documentation.
 */
int fds_set_dupsort(FDS_txn *txn, FDS_tid dbi, FDS_cmp_func *cmp);

/** Set a relocation function for a database.
 * See lmdb.h for full documentation.
 */
int fds_set_relfunc(FDS_txn *txn, FDS_tid dbi, FDS_rel_func *rel);

/** Set a context pointer for the relocation function.
 * See lmdb.h for full documentation.
 */
int fds_set_relctx(FDS_txn *txn, FDS_tid dbi, void *ctx);

/** Empty or delete+close a database.
 * See lmdb.h for full documentation.
 */
int fds_table_drop(FDS_txn *txn, FDS_tid dbi, int del);

/** Retrieve statistics for a database.
 * See lmdb.h for full documentation.
 */
int fds_table_stat(FDS_txn *txn, FDS_tid dbi, FDS_stat *arg);

/*============================================================================
 * Internal DBI Function Declarations
 *============================================================================*/

namespace fds::internal {

/** Add all the DB's pages to the free list.
 * @param[in] mc Cursor on the DB to free.
 * @param[in] subs non-Zero to check for sub-DBs in this DB.
 * @return 0 on success, non-zero on failure.
 */
int fds_table_drop0(FDS_cursor *mc, int subs);

/** Set default comparison functions for a database.
 * Called after database is opened to set defaults based on database flags.
 * The user can then override them with #fds_set_compare() or
 * #fds_set_dupsort().
 * @param[in] txn A transaction handle returned by #fds_txn_begin()
 * @param[in] dbi A database handle returned by #fds_table_open()
 */
void fds_default_cmp(FDS_txn *txn, FDS_tid dbi);

/** Internal delete operation.
 * @param[in] txn A transaction handle.
 * @param[in] dbi A database handle.
 * @param[in] key The key to delete.
 * @param[in] data Optional data value for FDS_DUPSORT databases.
 * @param[in] flags Delete operation flags.
 * @return 0 on success, non-zero on failure.
 */
int fds_del0(FDS_txn *txn, FDS_tid dbi, FDS_val *key, FDS_val *data, unsigned flags);

} // namespace fds::internal

// Global scope declarations for backward compatibility with existing implementations
// TODO: Remove these once dbi.cpp is wrapped in namespace fds::internal
int fds_table_drop0(FDS_cursor *mc, int subs);
void fds_default_cmp(FDS_txn *txn, FDS_tid dbi);
int fds_del0(FDS_txn *txn, FDS_tid dbi, FDS_val *key, FDS_val *data, unsigned flags);
