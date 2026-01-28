// util.h
// FDS Utility Functions
//
// Error strings, comparison functions, and debug/assertion helpers.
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

// Compare two items pointing at aligned fds::size_t's
int cmp_long(const fds::val *a, const fds::val *b);

// Compare two items pointing at aligned unsigned int's.
//
// This is also set as FDS_INTEGERDUP|FDS_DUPFIXED's FDS_dbx.md_dcmp,
// but cmp_clong() is called instead if the data type is fds::size_t.
int cmp_int(const fds::val *a, const fds::val *b);

// Compare two items pointing at unsigned ints of unknown alignment.
// Nodes and keys are guaranteed to be 2-byte aligned.
int cmp_cint(const fds::val *a, const fds::val *b);

// Compare two items lexically
int cmp_memn(const fds::val *a, const fds::val *b);

// Compare two items in reverse byte order
int cmp_memnr(const fds::val *a, const fds::val *b);

} // namespace fds::internal

// Compare two items pointing at fds::size_t's of unknown alignment.
#ifdef MISALIGNED_OK
# define cmp_clong fds::internal::cmp_long
#else
# define cmp_clong fds::internal::cmp_cint
#endif

// True if we need cmp_clong() instead of cmp for FDS_INTEGERDUP
#define NEED_CMP_CLONG(cmp, ksize) \
	(UINT_MAX < FDS_SIZE_MAX && \
	 (cmp) == fds::internal::cmp_int && (ksize) == sizeof(fds::size_t))

/*============================================================================
 * Error Strings
 *============================================================================*/

/* strerror() is declared in fds.h as part of the public API */

/*============================================================================
 * Assertion Macros
 *
 * These macros expand to calls to assert_fail() which is defined in
 * env.cpp (because it needs access to the full fds::internal::db struct).
 *============================================================================*/

// assert(3) variant in cursor context
#define fds_cassert(mc, expr)	fds_assert0((mc)->mc_txn->mt_env, expr, #expr)
// assert(3) variant in transaction context
#define fds_tassert(txn, expr)	fds_assert0((txn)->mt_env, expr, #expr)
// assert(3) variant in environment context
#define fds_eassert(env, expr)	fds_assert0(env, expr, #expr)

#ifndef NDEBUG
# define fds_assert0(env, expr, expr_txt) ((expr) ? (void)0 : \
		fds::internal::assert_fail(env, expr_txt, fds_func_, __FILE__, __LINE__))

namespace fds::internal {
// Handle assertion failure.
// env: The environment.
// expr_txt: Text of the failed expression.
// func: Function name where assertion failed.
// file: Source file where assertion failed.
// line: Line number where assertion failed.
//
// This function is defined in env.cpp because it requires access to
// the full fds::internal::db struct definition (for me_assert_func callback).
void assert_fail(fds::internal::db *env, const char *expr_txt,
	const char *func, const char *file, int line);
} // namespace fds::internal
#else
# define fds_assert0(env, expr, expr_txt) ((void) 0)
#endif /* NDEBUG */

