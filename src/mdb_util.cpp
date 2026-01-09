/** @file mdb_util.cpp
 *	@brief LMDB Utility Functions Implementation
 *
 *	Error strings and comparison functions.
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

#include "mdb_util.h"

/*============================================================================
 * Error Strings
 *============================================================================*/

/** Table of descriptions for LMDB @ref errors */
static const char *const mdb_errstr[] = {
	"MDB_KEYEXIST: Key/data pair already exists",
	"MDB_NOTFOUND: No matching key/data pair found",
	"MDB_PAGE_NOTFOUND: Requested page not found",
	"MDB_CORRUPTED: Located page was wrong type",
	"MDB_PANIC: Update of meta page failed or environment had fatal error",
	"MDB_VERSION_MISMATCH: Database environment version mismatch",
	"MDB_INVALID: File is not an LMDB file",
	"MDB_MAP_FULL: Environment mapsize limit reached",
	"MDB_DBS_FULL: Environment maxdbs limit reached",
	"MDB_READERS_FULL: Environment maxreaders limit reached",
	"MDB_TLS_FULL: Thread-local storage keys full - too many environments open",
	"MDB_TXN_FULL: Transaction has too many dirty pages - transaction too big",
	"MDB_CURSOR_FULL: Internal error - cursor stack limit reached",
	"MDB_PAGE_FULL: Internal error - page has no more space",
	"MDB_MAP_RESIZED: Database contents grew beyond environment mapsize",
	"MDB_INCOMPATIBLE: Operation and DB incompatible, or DB flags changed",
	"MDB_BAD_RSLOT: Invalid reuse of reader locktable slot",
	"MDB_BAD_TXN: Transaction must abort, has a child, or is invalid",
	"MDB_BAD_VALSIZE: Unsupported size of key/DB name/data, or wrong DUPFIXED size",
	"MDB_BAD_DBI: The specified DBI handle was closed/changed unexpectedly",
	"MDB_PROBLEM: Unexpected problem - txn should abort",
};

// Purpose: Convert LMDB or system error code to human-readable string
// Public: Thread-safe on POSIX; Windows uses static buffer (4KB stack padding hack)
// Internal: LMDB errors from mdb_errstr table; system errors via strerror/FormatMessageA
char *
mdb_strerror(int err)
{
#ifdef _WIN32
	/** HACK: pad 4KB on stack over the buf. Return system msgs in buf.
	 *	This works as long as no function between the call to mdb_strerror
	 *	and the actual use of the message uses more than 4K of stack.
	 */
#define MSGSIZE	1024
#define PADSIZE	4096
	static char buf[MSGSIZE+PADSIZE];
	char *const ptr = buf;
#endif
	if (!err)
		return (char *)"Successful return: 0";

	if (err >= MDB_KEYEXIST && err <= MDB_LAST_ERRCODE) {
		const int i = err - MDB_KEYEXIST;
		return (char *)mdb_errstr[i];
	}

#ifdef _WIN32
	/* These are the C-runtime error codes we use. The comment indicates
	 * their numeric value, and the Win32 error they would correspond to
	 * if the error actually came from a Win32 API. A major mess, we should
	 * have used LMDB-specific error codes for everything.
	 */
	switch(err) {
	case ENOENT:	/* 2, FILE_NOT_FOUND */
	case EIO:		/* 5, ACCESS_DENIED */
	case ENOMEM:	/* 12, INVALID_ACCESS */
	case EACCES:	/* 13, INVALID_DATA */
	case EBUSY:		/* 16, CURRENT_DIRECTORY */
	case EINVAL:	/* 22, BAD_COMMAND */
	case ENOSPC:	/* 28, OUT_OF_PAPER */
		strerror_s(buf, sizeof(buf), err);
		return buf;
	default:
		;
	}
	buf[0] = 0;
	FormatMessageA(FORMAT_MESSAGE_FROM_SYSTEM |
		FORMAT_MESSAGE_IGNORE_INSERTS,
		nullptr, err, 0, ptr, MSGSIZE, nullptr);
	return ptr;
#else
	if (err < 0)
		return (char *)"Invalid error code";
	return strerror(err);
#endif
}

/*============================================================================
 * Comparison Functions
 *============================================================================*/

/** Compare two items pointing at aligned #mdb_size_t's */
// Purpose: Compare two aligned mdb_size_t values for B-tree ordering
// Public: Used for MDB_INTEGERKEY databases with sizeof(mdb_size_t) keys
// Internal: Direct pointer dereference; assumes proper alignment
int
mdb_cmp_long(const MDB_val *a, const MDB_val *b)
{
	return (*(mdb_size_t *)a->mv_data < *(mdb_size_t *)b->mv_data) ? -1 :
		*(mdb_size_t *)a->mv_data > *(mdb_size_t *)b->mv_data;
}

/** Compare two items pointing at aligned unsigned int's.
 *
 *	This is also set as #MDB_INTEGERDUP|#MDB_DUPFIXED's #MDB_dbx.%md_dcmp,
 *	but #mdb_cmp_clong() is called instead if the data type is #mdb_size_t.
 */
// Purpose: Compare two aligned unsigned int values for B-tree ordering
// Public: Used for MDB_INTEGERKEY (int-sized) and MDB_INTEGERDUP|MDB_DUPFIXED databases
// Internal: Direct pointer dereference; assumes proper alignment
int
mdb_cmp_int(const MDB_val *a, const MDB_val *b)
{
	return (*(unsigned int *)a->mv_data < *(unsigned int *)b->mv_data) ? -1 :
		*(unsigned int *)a->mv_data > *(unsigned int *)b->mv_data;
}

/** Compare two items pointing at unsigned ints of unknown alignment.
 *	Nodes and keys are guaranteed to be 2-byte aligned.
 */
// Purpose: Compare integers with potentially unknown alignment, safe for 2-byte aligned data
// Public: Used via mdb_cmp_clong macro for MDB_INTEGERKEY when alignment not guaranteed
// Internal: Byte-order dependent; LITTLE_ENDIAN compares from end backward, BIG_ENDIAN from start
int
mdb_cmp_cint(const MDB_val *a, const MDB_val *b)
{
#if BYTE_ORDER == LITTLE_ENDIAN
	unsigned short *u = (unsigned short *) ((char *) a->mv_data + a->mv_size);
	unsigned short *c = (unsigned short *) ((char *) b->mv_data + a->mv_size);
	int x;
	do {
		x = *--u - *--c;
	} while(!x && u > (unsigned short *)a->mv_data);
	return x;
#else
	unsigned short *const end = (unsigned short *) ((char *) a->mv_data + a->mv_size);
	unsigned short *u = (unsigned short *)a->mv_data;
	unsigned short *c = (unsigned short *)b->mv_data;
	int x;
	do {
		x = *u++ - *c++;
	} while(!x && u < end);
	return x;
#endif
}

/** Compare two items lexically */
// Purpose: Lexicographic byte-by-byte comparison for arbitrary data
// Public: Default comparison for non-integer keys; shorter prefix < longer string
// Internal: Uses memcmp on common prefix, then length comparison for tie-breaking
int
mdb_cmp_memn(const MDB_val *a, const MDB_val *b)
{
	unsigned int len = (unsigned int)a->mv_size;
	ssize_t len_diff = (ssize_t) a->mv_size - (ssize_t) b->mv_size;
	if (len_diff > 0) {
		len = (unsigned int)b->mv_size;
		len_diff = 1;
	}

	const int diff = memcmp(a->mv_data, b->mv_data, len);
	return diff ? diff : len_diff<0 ? -1 : (int)len_diff;
}

/** Compare two items in reverse byte order */
// Purpose: Reverse-order lexicographic comparison, comparing from end of buffers
// Public: Used with MDB_REVERSEKEY and MDB_REVERSEDUP database flags
// Internal: Iterates backward from buffer ends; shorter string < longer if prefix matches
int
mdb_cmp_memnr(const MDB_val *a, const MDB_val *b)
{
	const unsigned char *p1_lim = (const unsigned char *)a->mv_data;
	const unsigned char *p1 = (const unsigned char *)a->mv_data + a->mv_size;
	const unsigned char *p2 = (const unsigned char *)b->mv_data + b->mv_size;

	ssize_t len_diff = (ssize_t) a->mv_size - (ssize_t) b->mv_size;
	if (len_diff > 0) {
		p1_lim += len_diff;
		len_diff = 1;
	}

	while (p1 > p1_lim) {
		const int diff = *--p1 - *--p2;
		if (diff)
			return diff;
	}
	return len_diff<0 ? -1 : (int)len_diff;
}

/*============================================================================
 * Assertion Handling
 *
 * mdb_assert_fail() remains in mdb.cpp because it requires access to
 * the full MDB_env struct definition (for me_assert_func callback).
 * The assert macros are defined in mdb_util.h and expand to calls to
 * mdb_assert_fail() which is declared in this header.
 *============================================================================*/
