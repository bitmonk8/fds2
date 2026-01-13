# midl

## Purpose

Provides ID List (IDL) data structures for managing sorted arrays of page numbers used throughout LMDB. The module implements memory allocation, searching, sorting, and merging operations for both simple ID lists (FDS_IDL) and ID-pointer pairs (FDS_ID2L). These structures are fundamental to LMDB's freelist management and dirty page tracking.

## Public

### Data Types

| Type | Description |
|------|-------------|
| `FDS_ID` | Generic unsigned ID (`mdb_size_t`), typically a page number |
| `FDS_IDL` | Sorted array of IDs; `ids[0]` is count, `ids[1..n]` are values (descending order) |
| `FDS_ID2` | ID/pointer pair struct (`mid` = ID, `mptr` = associated pointer) |
| `FDS_ID2L` | Sorted array of ID2s; `ids[0].mid` is count (ascending order by `mid`) |

### Memory Layout

```
FDS_IDL allocation:
  ids[-1] = capacity (max elements)
  ids[0]  = count (current elements)
  ids[1]  = first ID (largest, descending sort)
  ids[n]  = last ID (smallest)

FDS_ID2L allocation:
  ids[0].mid = count
  ids[1..n]  = ID2 pairs (ascending by mid)
```

### Key Functions

| Function | Purpose |
|----------|---------|
| `mdb_midl_alloc(num)` | Allocate IDL with capacity for `num` IDs |
| `mdb_midl_free(ids)` | Free IDL memory |
| `mdb_midl_search(ids, id)` | Binary search; returns insertion point |
| `mdb_midl_append(idp, id)` | Append ID, grow if needed |
| `mdb_midl_append_list(idp, app)` | Append entire list |
| `mdb_midl_append_range(idp, id, n)` | Append contiguous ID range |
| `mdb_midl_sort(ids)` | Sort list in descending order |
| `mdb_midl_xmerge(idl, merge)` | Merge pre-sorted lists in-place |
| `mdb_midl_need(idp, num)` | Ensure capacity for `num` additional IDs |
| `mdb_midl_shrink(idp)` | Reduce oversized list to default capacity |
| `mdb_mid2l_search(ids, id)` | Binary search in ID2 list |
| `mdb_mid2l_insert(ids, id)` | Sorted insertion into ID2 list |
| `mdb_mid2l_append(ids, id)` | Unsorted append to ID2 list |

### Inline Helpers (midl.h)

| Function | Purpose |
|----------|---------|
| `mdb_idl_sizeof(ids)` | Byte size including count element |
| `mdb_idl_is_zero(ids)` | Check if list is empty |
| `mdb_idl_cpy(dst, src)` | Copy entire list |
| `mdb_idl_first(ids)` | Get first (largest) ID |
| `mdb_idl_last(ids)` | Get last (smallest) ID |
| `mdb_idl_alloclen(ids)` | Get allocated capacity |
| `mdb_midl_xappend(idl, id)` | Fast append without capacity check |

### Constraints

- IDLs are sorted **descending** (largest first); ID2Ls are sorted **ascending**
- Caller must ensure capacity before using `mdb_midl_xappend` or `mdb_midl_xmerge`
- `mdb_midl_search` returns insertion point even if ID not found
- Maximum list size: `FDS_IDL_UM_MAX` (131071 elements by default)

## Internal

### Memory Allocation Strategy

```cpp
// mdb_midl_alloc(num) allocates:
//   (num + 2) * sizeof(FDS_ID)
// Layout: [capacity][count][id1][id2]...[idn]
//         ^ids[-1]  ^ids[0] ^ids[1]

// Growth formula in mdb_midl_need():
//   new_capacity = (needed + needed/4 + 258) & -256
// This rounds up to 256-element boundaries with 25% headroom
```

### Sort Algorithm

`mdb_midl_sort()` implements hybrid quicksort:

1. **Partitioning**: Median-of-three pivot selection
2. **Small arrays** (n < 8): Switches to insertion sort
3. **Stack-based**: Non-recursive using explicit stack
4. **Sort order**: Descending (largest first) for efficient page allocation

```cpp
// Stack depth: sizeof(int) * CHAR_BIT * 2
// Handles 2^32 elements on 32-bit systems
```

### Binary Search Details

Both `mdb_midl_search` and `mdb_mid2l_search`:

- Return 1-based index (not 0-based)
- If found: returns exact position
- If not found: returns first position greater than target
- For FDS_IDL (descending): "greater than" means numerically smaller
- For FDS_ID2L (ascending): "greater than" means numerically larger

### Merge Algorithm

`mdb_midl_xmerge()` performs in-place merge:

```cpp
// Precondition: idl has capacity for idl[0] + merge[0] elements
// Both lists must be pre-sorted descending
// Merges from end to avoid overwriting unprocessed elements

idl[0] = -1;  // Sentinel for scan termination
k = total;    // Start at end of combined list
while (merge elements remain) {
    // Copy larger of idl[j] or merge[i] to idl[k--]
}
idl[0] = total;
```

### ID2L Insert vs Append

- `mdb_mid2l_insert`: O(n) - maintains sorted order, shifts elements
- `mdb_mid2l_append`: O(1) - adds to end, caller responsible for order
- Insert returns -1 for duplicates, -2 for capacity exceeded
- Append returns -2 for capacity exceeded

### Capacity Constants

```cpp
FDS_IDL_LOGN   = 16              // Configurable base
FDS_IDL_DB_SIZE = 65536          // 2^16, for on-disk lists
FDS_IDL_UM_SIZE = 131072         // 2^17, for in-memory lists
FDS_IDL_DB_MAX = 65535           // Max on-disk list size
FDS_IDL_UM_MAX = 131071          // Max in-memory list size
```

### Usage in LMDB

| Consumer | List Type | Purpose |
|----------|-----------|---------|
| Freelist (`me_pghead`) | FDS_IDL | Available pages from freeDB |
| Freed pages (`mt_free_pgs`) | FDS_IDL | Pages to free at commit |
| Dirty list (`mt_u.dirty_list`) | FDS_ID2L | Page number -> page pointer mapping |
| Spill list (`mt_spill_pgs`) | FDS_IDL | Pages written during large txns |

### Files

| File | Contents |
|------|----------|
| `midl.h` | Type definitions, inline helpers, function declarations |
| `midl.cpp` | Function implementations |

### Critical Invariants

- `ids[0]` always contains accurate count
- `ids[-1]` (capacity) only valid for `mdb_midl_alloc`'d lists
- FDS_IDL elements in descending order after sort/merge
- FDS_ID2L elements in ascending order by `mid` field
- Never mix sorted and unsorted operations without re-sorting
