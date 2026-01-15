/**	@file midl.h
 *	@brief LMDB ID List header file.
 *
 *	This file was originally part of back-bdb but has been
 *	modified for use in libmdb. Most of the macros defined
 *	in this file are unused, just left over from the original.
 *
 *	This file is only used internally in libmdb and its definitions
 *	are not exposed publicly.
 */
/* $OpenLDAP$ */
/* This work is part of OpenLDAP Software <http://www.openldap.org/>.
 *
 * Copyright 2000-2021 The OpenLDAP Foundation.
 * Portions Copyright 2001-2021 Howard Chu, Symas Corp.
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

#ifndef _FDS_MIDL_H_
#define _FDS_MIDL_H_

#include "fds.h"

#include <cstring>

/** @defgroup internal	LMDB Internals
 *	@{
 */

/** @defgroup idls	ID List Management
 *	@{
 */

namespace fds::internal {

	/** A generic unsigned ID number. These were entryIDs in back-bdb.
	 *	Preferably it should have the same size as a pointer.
	 */
typedef fds::size_t FDS_ID;

	/** An IDL is an ID List, a sorted array of IDs. The first
	 * element of the array is a counter for how many actual
	 * IDs are in the list. In the original back-bdb code, IDLs are
	 * sorted in ascending order. For libmdb IDLs are sorted in
	 * descending order.
	 */
typedef FDS_ID *FDS_IDL;

/* IDL sizes - likely should be even bigger
 *   limiting factors: sizeof(ID), thread stack size
 */
#ifndef FDS_IDL_LOGN
constexpr int FDS_IDL_LOGN = 16;  // DB_SIZE is 2^16, UM_SIZE is 2^17
#endif
constexpr int FDS_IDL_DB_SIZE = 1 << FDS_IDL_LOGN;
constexpr int FDS_IDL_UM_SIZE = 1 << (FDS_IDL_LOGN + 1);

constexpr int FDS_IDL_DB_MAX = FDS_IDL_DB_SIZE - 1;
constexpr int FDS_IDL_UM_MAX = FDS_IDL_UM_SIZE - 1;

/** Size in bytes of an IDL including the count element */
inline size_t fds_idl_sizeof(FDS_IDL ids) {
	return (static_cast<size_t>(ids[0]) + 1) * sizeof(FDS_ID);
}

/** Check if IDL is empty */
inline bool fds_idl_is_zero(FDS_IDL ids) {
	return ids[0] == 0;
}

/** Copy an IDL */
inline void fds_idl_cpy(FDS_IDL dst, FDS_IDL src) {
	memcpy(dst, src, fds_idl_sizeof(src));
}

/** Get first ID in IDL */
inline FDS_ID fds_idl_first(FDS_IDL ids) {
	return ids[1];
}

/** Get last ID in IDL */
inline FDS_ID fds_idl_last(FDS_IDL ids) {
	return ids[ids[0]];
}

/** Current max length of an #fds_midl_alloc()ed IDL */
inline FDS_ID fds_idl_alloclen(FDS_IDL ids) {
	return ids[-1];
}

/** Append ID to IDL. The IDL must be big enough. */
inline void fds_midl_xappend(FDS_IDL idl, FDS_ID id) {
	const FDS_ID len = ++idl[0];
	idl[len] = id;
}

// Backward compatibility macros
#define FDS_IDL_SIZEOF(ids)      fds_idl_sizeof(ids)
#define FDS_IDL_IS_ZERO(ids)     fds_idl_is_zero(ids)
#define FDS_IDL_CPY(dst, src)    fds_idl_cpy(dst, src)
#define FDS_IDL_FIRST(ids)       fds_idl_first(ids)
#define FDS_IDL_LAST(ids)        fds_idl_last(ids)
#define FDS_IDL_ALLOCLEN(ids)    fds_idl_alloclen(ids)

	/** Search for an ID in an IDL.
	 * @param[in] ids	The IDL to search.
	 * @param[in] id	The ID to search for.
	 * @return	The index of the first ID greater than or equal to \b id.
	 */
unsigned fds_midl_search( FDS_IDL ids, FDS_ID id );

	/** Allocate an IDL.
	 * Allocates memory for an IDL of the given size.
	 * @return	IDL on success, NULL on failure.
	 */
FDS_IDL fds_midl_alloc(int num);

	/** Free an IDL.
	 * @param[in] ids	The IDL to free.
	 */
void fds_midl_free(FDS_IDL ids);

	/** Shrink an IDL.
	 * Return the IDL to the default size if it has grown larger.
	 * @param[in,out] idp	Address of the IDL to shrink.
	 */
void fds_midl_shrink(FDS_IDL *idp);

	/** Make room for num additional elements in an IDL.
	 * @param[in,out] idp	Address of the IDL.
	 * @param[in] num	Number of elements to make room for.
	 * @return	0 on success, ENOMEM on failure.
	 */
int fds_midl_need(FDS_IDL *idp, unsigned num);

	/** Append an ID onto an IDL.
	 * @param[in,out] idp	Address of the IDL to append to.
	 * @param[in] id	The ID to append.
	 * @return	0 on success, ENOMEM if the IDL is too large.
	 */
int fds_midl_append( FDS_IDL *idp, FDS_ID id );

	/** Append an IDL onto an IDL.
	 * @param[in,out] idp	Address of the IDL to append to.
	 * @param[in] app	The IDL to append.
	 * @return	0 on success, ENOMEM if the IDL is too large.
	 */
int fds_midl_append_list( FDS_IDL *idp, FDS_IDL app );

	/** Append an ID range onto an IDL.
	 * @param[in,out] idp	Address of the IDL to append to.
	 * @param[in] id	The lowest ID to append.
	 * @param[in] n		Number of IDs to append.
	 * @return	0 on success, ENOMEM if the IDL is too large.
	 */
int fds_midl_append_range( FDS_IDL *idp, FDS_ID id, unsigned n );

	/** Merge an IDL onto an IDL. The destination IDL must be big enough.
	 * @param[in] idl	The IDL to merge into.
	 * @param[in] merge	The IDL to merge.
	 */
void fds_midl_xmerge( FDS_IDL idl, FDS_IDL merge );

	/** Sort an IDL.
	 * @param[in,out] ids	The IDL to sort.
	 */
void fds_midl_sort( FDS_IDL ids );

	/** An ID2 is an ID/pointer pair.
	 */
struct FDS_ID2 {
	FDS_ID mid;		/**< The ID */
	void *mptr;		/**< The pointer */
};

	/** An ID2L is an ID2 List, a sorted array of ID2s.
	 * The first element's \b mid member is a count of how many actual
	 * elements are in the array. The \b mptr member of the first element is unused.
	 * The array is sorted in ascending order by \b mid.
	 */
typedef FDS_ID2 *FDS_ID2L;

	/** Search for an ID in an ID2L.
	 * @param[in] ids	The ID2L to search.
	 * @param[in] id	The ID to search for.
	 * @return	The index of the first ID2 whose \b mid member is greater than or equal to \b id.
	 */
unsigned fds_mid2l_search( FDS_ID2L ids, FDS_ID id );


	/** Insert an ID2 into a ID2L.
	 * @param[in,out] ids	The ID2L to insert into.
	 * @param[in] id	The ID2 to insert.
	 * @return	0 on success, -1 if the ID was already present in the ID2L.
	 */
int fds_mid2l_insert( FDS_ID2L ids, FDS_ID2 *id );

	/** Append an ID2 into a ID2L.
	 * @param[in,out] ids	The ID2L to append into.
	 * @param[in] id	The ID2 to append.
	 * @return	0 on success, -2 if the ID2L is too big.
	 */
int fds_mid2l_append( FDS_ID2L ids, FDS_ID2 *id );

#ifdef FDS_VL32
struct FDS_ID3 {
	FDS_ID mid;		/**< The ID */
	void *mptr;		/**< The pointer */
	unsigned int mcnt;		/**< Number of pages */
	unsigned int mref;		/**< Refcounter */
};

typedef FDS_ID3 *FDS_ID3L;

unsigned fds_mid3l_search( FDS_ID3L ids, FDS_ID id );
int fds_mid3l_insert( FDS_ID3L ids, FDS_ID3 *id );

#endif /* FDS_VL32 */

} // namespace fds::internal

// Bring internal types into scope for backward compatibility during migration
using fds::internal::FDS_ID;
using fds::internal::FDS_IDL;
using fds::internal::FDS_ID2;
using fds::internal::FDS_ID2L;
using fds::internal::FDS_IDL_LOGN;
using fds::internal::FDS_IDL_DB_SIZE;
using fds::internal::FDS_IDL_UM_SIZE;
using fds::internal::FDS_IDL_DB_MAX;
using fds::internal::FDS_IDL_UM_MAX;
using fds::internal::fds_idl_sizeof;
using fds::internal::fds_idl_is_zero;
using fds::internal::fds_idl_cpy;
using fds::internal::fds_idl_first;
using fds::internal::fds_idl_last;
using fds::internal::fds_idl_alloclen;
using fds::internal::fds_midl_xappend;
using fds::internal::fds_midl_search;
using fds::internal::fds_midl_alloc;
using fds::internal::fds_midl_free;
using fds::internal::fds_midl_shrink;
using fds::internal::fds_midl_need;
using fds::internal::fds_midl_append;
using fds::internal::fds_midl_append_list;
using fds::internal::fds_midl_append_range;
using fds::internal::fds_midl_xmerge;
using fds::internal::fds_midl_sort;
using fds::internal::fds_mid2l_search;
using fds::internal::fds_mid2l_insert;
using fds::internal::fds_mid2l_append;
#ifdef FDS_VL32
using fds::internal::FDS_ID3;
using fds::internal::FDS_ID3L;
using fds::internal::fds_mid3l_search;
using fds::internal::fds_mid3l_insert;
#endif

/** @} */
/** @} */

#endif	/* _FDS_MIDL_H_ */
