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

#include "mdb_internal.h"

/*============================================================================
 * Forward Declarations
 *============================================================================*/

struct MDB_txn;
struct MDB_env;
struct MDB_cursor;

/*============================================================================
 * Public DBI Function Declarations
 *
 * These functions are also declared in lmdb.h as part of the public API.
 * They are redeclared here for internal use within the library.
 *============================================================================*/

/** Open a database in the environment.
 * See lmdb.h for full documentation.
 */
int mdb_dbi_open(MDB_txn *txn, const char *name, unsigned int flags, MDB_dbi *dbi);

/** Close a database handle.
 * See lmdb.h for full documentation.
 */
void mdb_dbi_close(MDB_env *env, MDB_dbi dbi);

/** Retrieve the DB flags for a database handle.
 * See lmdb.h for full documentation.
 */
int mdb_dbi_flags(MDB_txn *txn, MDB_dbi dbi, unsigned int *flags);

/** Set a custom key comparison function for a database.
 * See lmdb.h for full documentation.
 */
int mdb_set_compare(MDB_txn *txn, MDB_dbi dbi, MDB_cmp_func *cmp);

/** Set a custom duplicate sort function for a database.
 * See lmdb.h for full documentation.
 */
int mdb_set_dupsort(MDB_txn *txn, MDB_dbi dbi, MDB_cmp_func *cmp);

/** Set a relocation function for a database.
 * See lmdb.h for full documentation.
 */
int mdb_set_relfunc(MDB_txn *txn, MDB_dbi dbi, MDB_rel_func *rel);

/** Set a context pointer for the relocation function.
 * See lmdb.h for full documentation.
 */
int mdb_set_relctx(MDB_txn *txn, MDB_dbi dbi, void *ctx);

/** Empty or delete+close a database.
 * See lmdb.h for full documentation.
 */
int fds_table_drop(MDB_txn *txn, MDB_dbi dbi, int del);

/** Retrieve statistics for a database.
 * See lmdb.h for full documentation.
 */
int fds_table_stat(MDB_txn *txn, MDB_dbi dbi, MDB_stat *arg);

/*============================================================================
 * Internal DBI Function Declarations
 *============================================================================*/

/** Add all the DB's pages to the free list.
 * @param[in] mc Cursor on the DB to free.
 * @param[in] subs non-Zero to check for sub-DBs in this DB.
 * @return 0 on success, non-zero on failure.
 */
int fds_table_drop0(MDB_cursor *mc, int subs);

/** Set default comparison functions for a database.
 * Called after database is opened to set defaults based on database flags.
 * The user can then override them with #mdb_set_compare() or
 * #mdb_set_dupsort().
 * @param[in] txn A transaction handle returned by #mdb_txn_begin()
 * @param[in] dbi A database handle returned by #mdb_dbi_open()
 */
void mdb_default_cmp(MDB_txn *txn, MDB_dbi dbi);

/** Internal delete operation.
 * @param[in] txn A transaction handle.
 * @param[in] dbi A database handle.
 * @param[in] key The key to delete.
 * @param[in] data Optional data value for MDB_DUPSORT databases.
 * @param[in] flags Delete operation flags.
 * @return 0 on success, non-zero on failure.
 */
int mdb_del0(MDB_txn *txn, MDB_dbi dbi, MDB_val *key, MDB_val *data, unsigned flags);
