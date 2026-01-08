# mdb_util

## Purpose
Provides common utility functions for LMDB: error code to string conversion and comparison functions for B-tree key/data ordering. The comparison functions are the foundation for all database search and insertion operations, while mdb_strerror provides human-readable error messages for the public API.

## Public
**Error Handling:**
- `mdb_strerror(err)`: Convert error code to descriptive string
  - Returns static string for LMDB errors (MDB_KEYEXIST through MDB_PROBLEM)
  - Delegates to strerror/FormatMessageA for system errors
  - Thread-safe on POSIX; Windows uses static buffer with 4KB stack padding

**Comparison Functions (used via mdb_set_compare/mdb_set_dupsort):**
- `mdb_cmp_long(a, b)`: Compare aligned `mdb_size_t` values
- `mdb_cmp_int(a, b)`: Compare aligned `unsigned int` values
- `mdb_cmp_cint(a, b)`: Compare integers with unknown alignment (safe for 2-byte aligned data)
- `mdb_cmp_memn(a, b)`: Lexicographic byte comparison (default for string keys)
- `mdb_cmp_memnr(a, b)`: Reverse-order byte comparison (MDB_REVERSEKEY/MDB_REVERSEDUP)

**Comparison Macros (mdb_util.h):**
- `mdb_cmp_clong`: Aliases to `mdb_cmp_long` or `mdb_cmp_cint` based on MISALIGNED_OK
- `NEED_CMP_CLONG(cmp, ksize)`: True if `mdb_cmp_clong` needed instead of `cmp` for MDB_INTEGERDUP

**Assertion Macros (mdb_util.h):**
- `mdb_cassert(mc, expr)`: Assert in cursor context
- `mdb_tassert(txn, expr)`: Assert in transaction context
- `mdb_eassert(env, expr)`: Assert in environment context
- All expand to `mdb_assert_fail()` (defined in mdb_core.cpp) on failure

## Internal
**Error String Table:**
```cpp
static const char *const mdb_errstr[] = { ... };
```
- Maps MDB error codes (MDB_KEYEXIST=−30799 through MDB_PROBLEM=−30779) to descriptions
- Index calculated as `err - MDB_KEYEXIST`

**mdb_strerror() Platform Differences:**
- POSIX: Simply calls `strerror()` for system errors
- Windows: Complex handling due to C-runtime vs Win32 error code mapping
  - Static buffer with 4KB stack padding hack (relies on caller not using >4KB stack)
  - Uses `strerror_s()` for known C-runtime errors (ENOENT, EIO, ENOMEM, EACCES, EBUSY, EINVAL, ENOSPC)
  - Uses `FormatMessageA()` for other Win32 errors

**Comparison Function Semantics:**
All return: negative if a<b, zero if a==b, positive if a>b

| Function | Data Type | Alignment Requirement | Used By |
|----------|-----------|----------------------|---------|
| `mdb_cmp_long` | `mdb_size_t` | Aligned | INTEGERKEY (size_t) |
| `mdb_cmp_int` | `unsigned int` | Aligned | INTEGERKEY (int), INTEGERDUP+DUPFIXED |
| `mdb_cmp_cint` | variable | 2-byte | INTEGERKEY unaligned, via `mdb_cmp_clong` |
| `mdb_cmp_memn` | bytes | None | Default key/data comparison |
| `mdb_cmp_memnr` | bytes | None | REVERSEKEY, REVERSEDUP |

**mdb_cmp_cint() Byte Order Handling:**
- LITTLE_ENDIAN: Compares from end of buffer backward (MSB first for numeric comparison)
- BIG_ENDIAN: Compares from start forward
- Uses 2-byte (`unsigned short`) increments; nodes/keys guaranteed 2-byte aligned

**mdb_cmp_memn() Algorithm:**
1. Compare common prefix with `memcmp()`
2. If equal, shorter string < longer string (prefix ordering)

**mdb_cmp_memnr() Algorithm:**
1. Compare from end of both buffers backward
2. Stops at length difference offset
3. Shorter string < longer string if all compared bytes equal

**Key Invariants:**
- Comparison functions must be deterministic and consistent
- Same comparison function must be used for all operations on a database
- Mismatched comparators cause undefined behavior (data corruption)
