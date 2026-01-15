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

#include "internal.h"

namespace fds::internal {

/*============================================================================
 * Comparison Functions
 *============================================================================*/

/** @brief Compare two items pointing at aligned #fds::size_t's */
int fds_cmp_long(const FDS_val *a, const FDS_val *b);

/** @brief Compare two items pointing at aligned unsigned int's.
 *
 *	This is also set as #FDS_INTEGERDUP|#FDS_DUPFIXED's #FDS_dbx.%md_dcmp,
 *	but #fds_cmp_clong() is called instead if the data type is #fds::size_t.
 */
int fds_cmp_int(const FDS_val *a, const FDS_val *b);

/** @brief Compare two items pointing at unsigned ints of unknown alignment.
 *	Nodes and keys are guaranteed to be 2-byte aligned.
 */
int fds_cmp_cint(const FDS_val *a, const FDS_val *b);

/** @brief Compare two items lexically */
int fds_cmp_memn(const FDS_val *a, const FDS_val *b);

/** @brief Compare two items in reverse byte order */
int fds_cmp_memnr(const FDS_val *a, const FDS_val *b);

} // namespace fds::internal

/** Compare two items pointing at '#fds::size_t's of unknown alignment. */
#ifdef MISALIGNED_OK
# define fds_cmp_clong fds::internal::fds_cmp_long
#else
# define fds_cmp_clong fds::internal::fds_cmp_cint
#endif

/** True if we need #fds_cmp_clong() instead of \b cmp for #FDS_INTEGERDUP */
#define NEED_CMP_CLONG(cmp, ksize) \
	(UINT_MAX < FDS_SIZE_MAX && \
	 (cmp) == fds::internal::fds_cmp_int && (ksize) == sizeof(fds::size_t))

/*============================================================================
 * Error Strings
 *============================================================================*/

/* fds_strerror() is declared in fds.h as part of the public API */

/*============================================================================
 * Assertion Macros
 *
 * These macros expand to calls to fds_assert_fail() which is defined in
 * mdb.cpp (because it needs access to the full FDS_db struct).
 *============================================================================*/

/** assert(3) variant in cursor context */
#define fds_cassert(mc, expr)	fds_assert0((mc)->mc_txn->mt_env, expr, #expr)
/** assert(3) variant in transaction context */
#define fds_tassert(txn, expr)	fds_assert0((txn)->mt_env, expr, #expr)
/** assert(3) variant in environment context */
#define fds_eassert(env, expr)	fds_assert0(env, expr, #expr)

#ifndef NDEBUG
# define fds_assert0(env, expr, expr_txt) ((expr) ? (void)0 : \
		fds::internal::fds_assert_fail(env, expr_txt, fds_func_, __FILE__, __LINE__))

namespace fds::internal {
/** @brief Handle assertion failure.
 *	@param[in] env The environment.
 *	@param[in] expr_txt Text of the failed expression.
 *	@param[in] func Function name where assertion failed.
 *	@param[in] file Source file where assertion failed.
 *	@param[in] line Line number where assertion failed.
 *
 *	This function is defined in mdb.cpp because it requires access to
 *	the full FDS_db struct definition (for me_assert_func callback).
 */
void fds_assert_fail(FDS_db *env, const char *expr_txt,
	const char *func, const char *file, int line);
} // namespace fds::internal
#else
# define fds_assert0(env, expr, expr_txt) ((void) 0)
#endif /* NDEBUG */

// Bring internal comparison functions into scope for backward compatibility
using fds::internal::fds_cmp_long;
using fds::internal::fds_cmp_int;
using fds::internal::fds_cmp_cint;
using fds::internal::fds_cmp_memn;
using fds::internal::fds_cmp_memnr;
