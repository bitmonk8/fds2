/** @file mdb_util.h
 *	@brief LMDB Utility Functions
 *
 *	Error strings, comparison functions, and debug/assertion helpers.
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
 * Comparison Functions
 *============================================================================*/

/** @brief Compare two items pointing at aligned #mdb_size_t's */
int mdb_cmp_long(const MDB_val *a, const MDB_val *b);

/** @brief Compare two items pointing at aligned unsigned int's.
 *
 *	This is also set as #MDB_INTEGERDUP|#MDB_DUPFIXED's #MDB_dbx.%md_dcmp,
 *	but #mdb_cmp_clong() is called instead if the data type is #mdb_size_t.
 */
int mdb_cmp_int(const MDB_val *a, const MDB_val *b);

/** @brief Compare two items pointing at unsigned ints of unknown alignment.
 *	Nodes and keys are guaranteed to be 2-byte aligned.
 */
int mdb_cmp_cint(const MDB_val *a, const MDB_val *b);

/** @brief Compare two items lexically */
int mdb_cmp_memn(const MDB_val *a, const MDB_val *b);

/** @brief Compare two items in reverse byte order */
int mdb_cmp_memnr(const MDB_val *a, const MDB_val *b);

/** Compare two items pointing at '#mdb_size_t's of unknown alignment. */
#ifdef MISALIGNED_OK
# define mdb_cmp_clong mdb_cmp_long
#else
# define mdb_cmp_clong mdb_cmp_cint
#endif

/** True if we need #mdb_cmp_clong() instead of \b cmp for #MDB_INTEGERDUP */
#define NEED_CMP_CLONG(cmp, ksize) \
	(UINT_MAX < MDB_SIZE_MAX && \
	 (cmp) == mdb_cmp_int && (ksize) == sizeof(mdb_size_t))

/*============================================================================
 * Error Strings
 *============================================================================*/

/* mdb_strerror() is declared in lmdb.h as part of the public API */

/*============================================================================
 * Assertion Macros
 *
 * These macros expand to calls to mdb_assert_fail() which is defined in
 * mdb.cpp (because it needs access to the full MDB_env struct).
 *============================================================================*/

/** assert(3) variant in cursor context */
#define mdb_cassert(mc, expr)	mdb_assert0((mc)->mc_txn->mt_env, expr, #expr)
/** assert(3) variant in transaction context */
#define mdb_tassert(txn, expr)	mdb_assert0((txn)->mt_env, expr, #expr)
/** assert(3) variant in environment context */
#define mdb_eassert(env, expr)	mdb_assert0(env, expr, #expr)

#ifndef NDEBUG
# define mdb_assert0(env, expr, expr_txt) ((expr) ? (void)0 : \
		mdb_assert_fail(env, expr_txt, mdb_func_, __FILE__, __LINE__))

/** @brief Handle assertion failure.
 *	@param[in] env The environment.
 *	@param[in] expr_txt Text of the failed expression.
 *	@param[in] func Function name where assertion failed.
 *	@param[in] file Source file where assertion failed.
 *	@param[in] line Line number where assertion failed.
 *
 *	This function is defined in mdb.cpp because it requires access to
 *	the full MDB_env struct definition (for me_assert_func callback).
 */
void mdb_assert_fail(MDB_env *env, const char *expr_txt,
	const char *func, const char *file, int line);
#else
# define mdb_assert0(env, expr, expr_txt) ((void) 0)
#endif /* NDEBUG */
