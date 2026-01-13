# mdb_freelist

## Purpose

Manages the free page list (freeDB) that tracks pages available for reuse in LMDB. When pages are freed during transactions, they cannot be immediately reused because older read transactions may still reference them. The freelist module maintains a B-tree database (`FREE_TID`) that records which pages were freed by which transaction, enabling safe page recycling once all readers have moved past the freeing transaction.

## Public

### Key Functions

| Function | Purpose |
|----------|---------|
| `mdb_page_alloc()` | Allocate pages from freelist or extend file |
| `mdb_freelist_save()` | Commit freelist changes during transaction commit |
| `mdb_ovpage_free()` | Return overflow pages to freelist |
| `mdb_find_oldest()` | Find oldest transaction ID still in use by readers |

### Usage Patterns

```cpp
// Allocating pages (internal, called by mdb_page_new)
FDS_page *np;
rc = mdb_page_alloc(mc, 1, &np);  // Single page
rc = mdb_page_alloc(mc, num, &np); // Overflow pages (contiguous)

// Finding reusable page range
txnid_t oldest = mdb_find_oldest(txn);
// Pages freed before 'oldest' can be reused

// During commit - save accumulated free pages
rc = mdb_freelist_save(txn);
```

### Constraints

- Pages freed in transaction T can only be reused after all transactions < T complete
- The freelist itself uses pages; saving it may require allocating more pages
- `mdb_freelist_save()` iterates until the freelist stabilizes
- Overflow pages must be freed as a contiguous unit

## Internal

### FreeDB Structure

The free page database (`FREE_TID`, index 0) is a B-tree where:
- **Key**: Transaction ID (`txnid_t`) that freed the pages
- **Value**: ID list (`FDS_IDL`) of freed page numbers

```
FreeDB Entry:
  Key:   txnid_t (transaction that freed these pages)
  Value: [count, pgno1, pgno2, ..., pgnoN]  (FDS_IDL format)
```

### Page Allocation Algorithm

`mdb_page_alloc()` priority order:

1. **Loose pages** (`mt_loose_pgs`): Pages dirtied then freed in current txn
2. **Environment page head** (`me_pghead`): Pre-loaded free pages from freeDB
3. **FreeDB records**: Read older txn records until enough pages found
4. **Extend file**: Increment `mt_next_pgno`, grow file if needed

```cpp
// Simplified allocation flow
if (loose_page_available && num == 1) {
    return loose_page;
}
if (me_pghead has enough contiguous pages) {
    return pages from me_pghead;
}
while (freeDB has more records) {
    if (record.txnid < oldest_reader) {
        merge record.pages into me_pghead;
        if (me_pghead sufficient) break;
    }
}
if (still not enough) {
    return pages from mt_next_pgno;  // Extend file
}
```

### Freelist Save Algorithm

`mdb_freelist_save()` persists freed pages during commit:

1. **Collect loose pages**: Move `mt_loose_pgs` to `mt_free_pgs`
2. **Determine cleanup range**: Pages freed by txns < `me_pgoldest` are truly free
3. **Iterate until stable**:
   - Delete old freeDB records (txn < `me_pgoldest`)
   - Write new record for current txn's freed pages
   - If this required page allocation, repeat
4. **Handle edge cases**:
   - May need to split large lists across records
   - Must reserve space for the record itself

The iteration handles the "freelist paradox": writing the freelist may allocate pages, which changes what needs to be written.

### Overflow Page Freeing

`mdb_ovpage_free()` handles multi-page overflow records:

1. Check if pages were allocated in current txn (in dirty list)
2. If from current txn: add to `mt_loose_pgs` for immediate reuse
3. If from previous txn: add to `mt_free_pgs` for commit-time save
4. Must add all overflow pages as contiguous range

### Transaction Age Tracking

`mdb_find_oldest()` scans reader table:
- Iterates `mti_readers[]` array
- Returns minimum active `mr_txnid`
- Used to determine which freeDB records can be recycled

```cpp
// Reader table scan
oldest = txn->mt_txnid - 1;
for (reader in readers) {
    if (reader.mr_txnid && reader.mr_txnid < oldest)
        oldest = reader.mr_txnid;
}
return oldest;
```

### Data Structures

**Transaction fields**:
- `mt_free_pgs` - Pages to free at commit (FDS_IDL)
- `mt_loose_pgs` - Loose pages for immediate reuse (linked list)
- `mt_loose_count` - Count of loose pages
- `mt_next_pgno` - Next page number if file must grow

**Environment fields**:
- `me_pghead` - Page numbers available from freeDB (FDS_IDL)
- `me_pglast` - Last txnid read from freeDB
- `me_pgoldest` - Oldest txnid still referenced by readers

### Files

| File | Contents |
|------|----------|
| `mdb_freelist.h` | Function declarations |
| `mdb_freelist.cpp` | Stub (implementations in `mdb_core.cpp`) |
| `mdb_core.cpp` | `mdb_page_alloc()`, `mdb_freelist_save()`, `mdb_ovpage_free()`, `mdb_find_oldest()` |

### Critical Invariants

- FreeDB keys are transaction IDs in ascending order
- Pages in `me_pghead` are sorted in descending order (largest first)
- A page number appears in at most one location: freeDB OR dirty list OR in-use
- `me_pgoldest` monotonically increases (readers only move forward)
- Loose pages must be consumed or migrated to `mt_free_pgs` before commit

### Performance Considerations

- Large `me_pghead` reduces freeDB reads but uses memory
- Frequent `mdb_find_oldest()` calls are expensive; cached in `me_pgoldest`
- Contiguous page allocation scans `me_pghead` for runs
- `FDS_NOSYNC` mode may accumulate large freelists

### Interaction with Nested Transactions

- Child txn inherits parent's `mt_free_pgs` and `me_pghead`
- Child's freed pages go to child's `mt_free_pgs`
- On child abort: child's `mt_free_pgs` discarded
- On child commit: merged back to parent's `mt_free_pgs`
