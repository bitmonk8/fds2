/**	@file midl.c
 *	@brief ldap bdb back-end ID List functions */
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

#include <climits>
#include <cstring>
#include <cstdlib>
#include <cerrno>
#include <utility>
#include <sys/types.h>
#include "midl.h"

/** @defgroup internal	LMDB Internals
 *	@{
 */
/** @defgroup idls	ID List Management
 *	@{
 */

namespace fds::internal {

// Purpose: Compare two values for ordering (internal template helper)
// Internal: Returns -1 if x < y, 1 if x > y, 0 if equal; used by search functions
template<typename T>
constexpr int fds_cmp(T x, T y) {
	return (x < y) ? -1 : (x > y);
}

// Purpose: Binary search for an ID in a descending-sorted ID list
// Public: Returns 1-based index; if not found, returns insertion point for sorted order
// Internal: Descending order means "greater than" = numerically smaller; O(log n)
unsigned fds_midl_search( FDS_IDL ids, FDS_ID id )
{
	unsigned base = 0;
	unsigned cursor = 1;
	int val = 0;
	unsigned n = (unsigned)ids[0];

	while( 0 < n ) {
		unsigned pivot = n >> 1;
		cursor = base + pivot + 1;
		val = fds_cmp(ids[cursor], id);

		if( val < 0 ) {
			n = pivot;

		} else if ( val > 0 ) {
			base = cursor;
			n -= pivot + 1;

		} else {
			return cursor;
		}
	}

	if( val > 0 ) {
		++cursor;
	}
	return cursor;
}

#if 0	/* superseded by append/sort */
int fds_midl_insert( FDS_IDL ids, FDS_ID id )
{
	unsigned x, i;

	x = fds_midl_search( ids, id );
	assert( x > 0 );

	if( x < 1 ) {
		/* internal error */
		return -2;
	}

	if ( x <= ids[0] && ids[x] == id ) {
		/* duplicate */
		assert(0);
		return -1;
	}

	if ( ++ids[0] >= FDS_IDL_DB_MAX ) {
		/* no room */
		--ids[0];
		return -2;

	} else {
		/* insert id */
		for (i=ids[0]; i>x; i--)
			ids[i] = ids[i-1];
		ids[x] = id;
	}

	return 0;
}
#endif

// Purpose: Allocate a new ID list with specified capacity
// Public: Returns IDL pointer (ids[0] position) or NULL on failure; capacity stored at ids[-1]
// Internal: Allocates num+2 elements: [capacity][count][data...]; returns pointer to count slot
FDS_IDL fds_midl_alloc(int num)
{
	FDS_IDL ids = (FDS_IDL)malloc((num+2) * sizeof(FDS_ID));
	if (ids) {
		*ids++ = num;
		*ids = 0;
	}
	return ids;
}

// Purpose: Free an ID list allocated by fds_midl_alloc
// Public: Safe to pass NULL; frees the underlying allocation
// Internal: Adjusts pointer back by 1 to reach actual malloc'd address
void fds_midl_free(FDS_IDL ids)
{
	if (ids)
		free(ids-1);
}

// Purpose: Shrink an oversized ID list back to default maximum capacity
// Public: Call after large transactions to reclaim excess memory; no-op if already small
// Internal: Only shrinks if capacity > FDS_IDL_UM_MAX; realloc may fail silently
void fds_midl_shrink( FDS_IDL *idp )
{
	FDS_IDL ids = *idp;
	FDS_IDL idsm1 = ids - 1;
	if (*idsm1 > FDS_IDL_UM_MAX) {
		FDS_IDL newids = (FDS_IDL)realloc(idsm1, (FDS_IDL_UM_MAX+2) * sizeof(FDS_ID));
		if (newids) {
			*newids++ = FDS_IDL_UM_MAX;
			*idp = newids;
		}
	}
}

// Purpose: Grow ID list capacity by specified amount (internal helper)
// Internal: Adds exactly 'num' to capacity; returns ENOMEM on failure
static int fds_midl_grow( FDS_IDL *idp, int num )
{
	FDS_IDL idn = *idp-1;
	/* grow it */
	FDS_IDL newidn = (FDS_IDL)realloc(idn, (*idn + num + 2) * sizeof(FDS_ID));
	if (!newidn)
		return ENOMEM;
	*newidn++ += num;
	*idp = newidn;
	return 0;
}

// Purpose: Ensure ID list has room for 'num' additional elements
// Public: Returns 0 on success, ENOMEM on failure; may reallocate with 25% headroom
// Internal: Rounds up to 256-element boundaries: (needed + needed/4 + 258) & -256
int fds_midl_need( FDS_IDL *idp, unsigned num )
{
	FDS_IDL ids = *idp;
	num += (unsigned)ids[0];
	if (num > ids[-1]) {
		num = (num + num/4 + (256 + 2)) & -256;
		if (!(ids = (FDS_IDL)realloc(ids-1, num * sizeof(FDS_ID))))
			return ENOMEM;
		*ids++ = num - 2;
		*idp = ids;
	}
	return 0;
}

// Purpose: Append a single ID to the list, growing if necessary
// Public: Returns 0 on success, ENOMEM if growth fails; does NOT maintain sort order
// Internal: Grows by FDS_IDL_UM_MAX when capacity exhausted
int fds_midl_append( FDS_IDL *idp, FDS_ID id )
{
	FDS_IDL ids = *idp;
	/* Too big? */
	if (ids[0] >= ids[-1]) {
		if (fds_midl_grow(idp, FDS_IDL_UM_MAX))
			return ENOMEM;
		ids = *idp;
	}
	ids[0]++;
	ids[ids[0]] = id;
	return 0;
}

// Purpose: Append all IDs from another list, growing if necessary
// Public: Returns 0 on success, ENOMEM if growth fails; does NOT maintain sort order
// Internal: Uses memcpy for bulk append; grows by exact amount needed
int fds_midl_append_list( FDS_IDL *idp, FDS_IDL app )
{
	FDS_IDL ids = *idp;
	/* Too big? */
	if (ids[0] + app[0] >= ids[-1]) {
		if (fds_midl_grow(idp, (int)app[0]))
			return ENOMEM;
		ids = *idp;
	}
	memcpy(&ids[ids[0]+1], &app[1], app[0] * sizeof(FDS_ID));
	ids[0] += app[0];
	return 0;
}

// Purpose: Append a contiguous range of IDs (id, id+1, ..., id+n-1)
// Public: Returns 0 on success, ENOMEM if growth fails; used for overflow page ranges
// Internal: Fills in reverse order (ids[len+n]=id, ids[len+n-1]=id+1, etc.)
int fds_midl_append_range( FDS_IDL *idp, FDS_ID id, unsigned n )
{
	FDS_ID *ids = *idp, len = ids[0];
	/* Too big? */
	if (len + n > ids[-1]) {
		if (fds_midl_grow(idp, (int)(n | FDS_IDL_UM_MAX)))
			return ENOMEM;
		ids = *idp;
	}
	ids[0] = len + n;
	ids += len;
	while (n)
		ids[n--] = id++;
	return 0;
}

// Purpose: Merge a sorted list into another sorted list in-place
// Public: Caller must ensure idl has capacity for idl[0] + merge[0] elements
// Internal: Both lists must be descending-sorted; merges from end to avoid overwrites
void fds_midl_xmerge( FDS_IDL idl, FDS_IDL merge )
{
	FDS_ID i = merge[0], j = idl[0], k = i+j;
	const FDS_ID total = k;
	idl[0] = (FDS_ID)-1;		/* delimiter for idl scan below */
	FDS_ID old_id = idl[j];
	while (i) {
		const FDS_ID merge_id = merge[i--];
		for (; old_id < merge_id; old_id = idl[--j])
			idl[k--] = old_id;
		idl[k--] = merge_id;
	}
	idl[0] = total;
}

/* Quicksort + Insertion sort for small arrays */

constexpr int SMALL = 8;

// Purpose: Sort ID list in descending order (largest first)
// Public: In-place sort; required before fds_midl_xmerge or binary search
// Internal: Hybrid quicksort with median-of-3 pivot; insertion sort for n < 8
void
fds_midl_sort( FDS_IDL ids )
{
	/* Max possible depth of int-indexed tree * 2 items/level */
	int istack[sizeof(int)*CHAR_BIT * 2];
	int l = 1;
	int ir = (int)ids[0];
	int jstack = 0;
	for(;;) {
		if (ir - l < SMALL) {	/* Insertion sort */
			for (int j=l+1;j<=ir;j++) {
				FDS_ID a = ids[j];
				int i;
				for (i=j-1;i>=1;i--) {
					if (ids[i] >= a) break;
					ids[i+1] = ids[i];
				}
				ids[i+1] = a;
			}
			if (jstack == 0) break;
			ir = istack[jstack--];
			l = istack[jstack--];
		} else {
			int k = (l + ir) >> 1;	/* Choose median of left, center, right */
			std::swap(ids[k], ids[l+1]);
			if (ids[l] < ids[ir]) {
				std::swap(ids[l], ids[ir]);
			}
			if (ids[l+1] < ids[ir]) {
				std::swap(ids[l+1], ids[ir]);
			}
			if (ids[l] < ids[l+1]) {
				std::swap(ids[l], ids[l+1]);
			}
			int i = l+1;
			int j = ir;
			FDS_ID a = ids[l+1];
			for(;;) {
				do i++; while(ids[i] > a);
				do j--; while(ids[j] < a);
				if (j < i) break;
				std::swap(ids[i], ids[j]);
			}
			ids[l+1] = ids[j];
			ids[j] = a;
			jstack += 2;
			if (ir-i+1 >= j-l) {
				istack[jstack] = ir;
				istack[jstack-1] = i;
				ir = j-1;
			} else {
				istack[jstack] = j-1;
				istack[jstack-1] = l;
				l = i;
			}
		}
	}
}

// Purpose: Binary search for an ID in an ascending-sorted ID2 list
// Public: Returns 1-based index; if not found, returns insertion point for sorted order
// Internal: Ascending order (opposite of FDS_IDL); O(log n) complexity
unsigned fds_mid2l_search( FDS_ID2L ids, FDS_ID id )
{
	unsigned base = 0;
	unsigned cursor = 1;
	int val = 0;
	unsigned n = (unsigned)ids[0].mid;

	while( 0 < n ) {
		unsigned pivot = n >> 1;
		cursor = base + pivot + 1;
		val = fds_cmp(id, ids[cursor].mid);

		if( val < 0 ) {
			n = pivot;

		} else if ( val > 0 ) {
			base = cursor;
			n -= pivot + 1;

		} else {
			return cursor;
		}
	}

	if( val > 0 ) {
		++cursor;
	}
	return cursor;
}

// Purpose: Insert an ID2 pair into sorted position in an ID2 list
// Public: Returns 0 on success, -1 if duplicate mid exists, -2 if list full or error
// Internal: O(n) due to element shifting; maintains ascending order by mid field
int fds_mid2l_insert( FDS_ID2L ids, FDS_ID2 *id )
{
	const unsigned x = fds_mid2l_search( ids, id->mid );

	if( x < 1 ) {
		/* internal error */
		return -2;
	}

	if ( x <= ids[0].mid && ids[x].mid == id->mid ) {
		/* duplicate */
		return -1;
	}

	if ( ids[0].mid >= FDS_IDL_UM_MAX ) {
		/* too big */
		return -2;

	} else {
		/* insert id */
		ids[0].mid++;
		for (unsigned i=(unsigned)ids[0].mid; i>x; i--)
			ids[i] = ids[i-1];
		ids[x] = *id;
	}

	return 0;
}

// Purpose: Append an ID2 pair to end of list without maintaining sort order
// Public: Returns 0 on success, -2 if list full; O(1) but breaks sorted invariant
// Internal: Caller responsible for sort order; used when building list incrementally
int fds_mid2l_append( FDS_ID2L ids, FDS_ID2 *id )
{
	/* Too big? */
	if (ids[0].mid >= FDS_IDL_UM_MAX) {
		return -2;
	}
	ids[0].mid++;
	ids[ids[0].mid] = *id;
	return 0;
}

#ifdef FDS_VL32
// Purpose: Binary search for an ID in an ID3 list (VL32 mode only)
// Public: Returns 1-based index; if not found, returns insertion point
// Internal: Same algorithm as fds_mid2l_search; for 32-bit large database support
unsigned fds_mid3l_search( FDS_ID3L ids, FDS_ID id )
{
	unsigned base = 0;
	unsigned cursor = 1;
	int val = 0;
	unsigned n = (unsigned)ids[0].mid;

	while( 0 < n ) {
		unsigned pivot = n >> 1;
		cursor = base + pivot + 1;
		val = fds_cmp(id, ids[cursor].mid);

		if( val < 0 ) {
			n = pivot;

		} else if ( val > 0 ) {
			base = cursor;
			n -= pivot + 1;

		} else {
			return cursor;
		}
	}

	if( val > 0 ) {
		++cursor;
	}
	return cursor;
}

// Purpose: Insert an ID3 record into sorted position in an ID3 list (VL32 mode only)
// Public: Returns 0 on success, -1 if duplicate, -2 on error
// Internal: Same algorithm as fds_mid2l_insert; for 32-bit large database support
int fds_mid3l_insert( FDS_ID3L ids, FDS_ID3 *id )
{
	const unsigned x = fds_mid3l_search( ids, id->mid );

	if( x < 1 ) {
		/* internal error */
		return -2;
	}

	if ( x <= ids[0].mid && ids[x].mid == id->mid ) {
		/* duplicate */
		return -1;
	}

	/* insert id */
	ids[0].mid++;
	for (unsigned i=(unsigned)ids[0].mid; i>x; i--)
		ids[i] = ids[i-1];
	ids[x] = *id;

	return 0;
}
#endif /* FDS_VL32 */

} // namespace fds::internal

/** @} */
/** @} */
