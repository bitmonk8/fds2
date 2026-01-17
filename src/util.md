# mdb_util

## Purpose
Provides common utility functions for LMDB: error code to string conversion and comparison functions for B-tree key/data ordering. The comparison functions are the foundation for all database search and insertion operations, while fds_strerror provides human-readable error messages for the public API.

## Public
**Error Handling:**
- `fds_strerror(err)`: Convert error code to descriptive string
  - Returns static string for LMDB errors (fds::Error::KeyExist through fds::Error::Problem)
  - Delegates to strerror/FormatMessageA for system errors
  - Thread-safe on POSIX; Windows uses static buffer with 4KB stack padding

**Comparison Functions (used via fds_set_compare/fds_set_dupsort):**
- `fds_cmp_long(a, b)`: Compare aligned `fds_size_t` values
- `fds_cmp_int(a, b)`: Compare aligned `unsigned int` values
- `fds_cmp_cint(a, b)`: Compare integers with unknown alignment (safe for 2-byte aligned data)
- `fds_cmp_memn(a, b)`: Lexicographic byte comparison (default for string keys)
- `fds_cmp_memnr(a, b)`: Reverse-order byte comparison (FDS_REVERSEKEY/FDS_REVERSEDUP)

**Comparison Macros (mdb_util.h):**
- `fds_cmp_clong`: Aliases to `fds_cmp_long` or `fds_cmp_cint` based on MISALIGNED_OK
- `NEED_CMP_CLONG(cmp, ksize)`: True if `fds_cmp_clong` needed instead of `cmp` for FDS_INTEGERDUP

**Assertion Macros (mdb_util.h):**
- `fds_cassert(mc, expr)`: Assert in cursor context
- `fds_tassert(txn, expr)`: Assert in transaction context
- `fds_eassert(env, expr)`: Assert in environment context
- All expand to `assert_fail()` (defined in mdb_core.cpp) on failure

## Internal
**Error String Table:**
```cpp
static const char *const fds_errstr[] = { ... };
```
- Maps FDS error codes (fds::Error::KeyExist=−30799 through fds::Error::Problem=−30779) to descriptions
- Index calculated as `err - static_cast<int>(fds::Error::KeyExist)`

**fds_strerror() Platform Differences:**
- POSIX: Simply calls `strerror()` for system errors
- Windows: Complex handling due to C-runtime vs Win32 error code mapping
  - Static buffer with 4KB stack padding hack (relies on caller not using >4KB stack)
  - Uses `strerror_s()` for known C-runtime errors (ENOENT, EIO, ENOMEM, EACCES, EBUSY, EINVAL, ENOSPC)
  - Uses `FormatMessageA()` for other Win32 errors

**Comparison Function Semantics:**
All return: negative if a<b, zero if a==b, positive if a>b

| Function | Data Type | Alignment Requirement | Used By |
|----------|-----------|----------------------|---------|
| `fds_cmp_long` | `fds_size_t` | Aligned | INTEGERKEY (size_t) |
| `fds_cmp_int` | `unsigned int` | Aligned | INTEGERKEY (int), INTEGERDUP+DUPFIXED |
| `fds_cmp_cint` | variable | 2-byte | INTEGERKEY unaligned, via `fds_cmp_clong` |
| `fds_cmp_memn` | bytes | None | Default key/data comparison |
| `fds_cmp_memnr` | bytes | None | REVERSEKEY, REVERSEDUP |

**fds_cmp_cint() Byte Order Handling:**
- LITTLE_ENDIAN: Compares from end of buffer backward (MSB first for numeric comparison)
- BIG_ENDIAN: Compares from start forward
- Uses 2-byte (`unsigned short`) increments; nodes/keys guaranteed 2-byte aligned

**fds_cmp_memn() Algorithm:**
1. Compare common prefix with `memcmp()`
2. If equal, shorter string < longer string (prefix ordering)

**fds_cmp_memnr() Algorithm:**
1. Compare from end of both buffers backward
2. Stops at length difference offset
3. Shorter string < longer string if all compared bytes equal

**Key Invariants:**
- Comparison functions must be deterministic and consistent
- Same comparison function must be used for all operations on a database
- Mismatched comparators cause undefined behavior (data corruption)
