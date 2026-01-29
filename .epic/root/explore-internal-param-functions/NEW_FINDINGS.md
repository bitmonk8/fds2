## Summary
All functions in fds.h with internal namespace types in public signatures have been identified. These are low-level implementation functions with handle-based convenience wrappers. The pattern is: raw internal::txn* versions are friend functions that forward to txn member functions, with inline txn_handle& overloads for public use.

## Details
## Complete List of Functions with internal:: Types in Public Signatures

### Functions with internal::txn* parameters (14 total):

1. **txn_begin** (line 630): `int txn_begin(db_handle& env, internal::txn *parent, unsigned int flags, txn_handle& txn);`
   - Has inline overload at line 896: `int txn_begin(db_handle& env, txn_handle* parent, ...)`
   - Special case: parent parameter (not the main txn parameter)

2. **table_open** (line 671): `int table_open(internal::txn *txn, const char *name, unsigned int flags, tid *dbi);`
   - Has inline overload at line 923: `inline int table_open(txn_handle& txn, ...)`

3. **table_stat** (line 681): `int table_stat(internal::txn *txn, tid dbi, stat *stat);`
   - Has inline overload at line 927: `inline int table_stat(txn_handle& txn, ...)`

4. **table_flags** (line 690): `int table_flags(internal::txn *txn, tid dbi, unsigned int *flags);`
   - Has inline overload at line 931: `inline int table_flags(txn_handle& txn, ...)`

5. **table_drop** (line 717): `int table_drop(internal::txn *txn, tid dbi, int del);`
   - Has inline overload at line 935: `inline int table_drop(txn_handle& txn, ...)`

6. **set_compare** (line 737): `int set_compare(internal::txn *txn, tid dbi, cmp_func *cmp);`
   - Has inline overload at line 907: `inline int set_compare(txn_handle& txn, ...)`

7. **set_dupsort** (line 758): `int set_dupsort(internal::txn *txn, tid dbi, cmp_func *cmp);`
   - Has inline overload at line 911: `inline int set_dupsort(txn_handle& txn, ...)`

8. **set_relfunc** (line 777): `int set_relfunc(internal::txn *txn, tid dbi, rel_func *rel);`
   - Has inline overload at line 915: `inline int set_relfunc(txn_handle& txn, ...)`

9. **set_relctx** (line 790): `int set_relctx(internal::txn *txn, tid dbi, void *ctx);`
   - Has inline overload at line 919: `inline int set_relctx(txn_handle& txn, ...)`

10. **get** (line 961): `int get(internal::txn *txn, tid dbi, val *key, val *data);`
    - Has inline overload at line 1180: `inline int get(txn_handle& txn, ...)`

11. **put** (line 988): `int put(internal::txn *txn, tid dbi, val *key, val *data, unsigned int flags);`
    - Has inline overload at line 1184: `inline int put(txn_handle& txn, ...)`

12. **del** (line 1008): `int del(internal::txn *txn, tid dbi, val *key, val *data);`
    - Has inline overload at line 1188: `inline int del(txn_handle& txn, ...)`

13. **cmp** (line 1164): `int cmp(internal::txn *txn, tid dbi, const val *a, const val *b);`
    - Has inline overload at line 1192: `inline int cmp(txn_handle& txn, ...)`

14. **dcmp** (line 1177): `int dcmp(internal::txn *txn, tid dbi, const val *a, const val *b);`
    - Has inline overload at line 1196: `inline int dcmp(txn_handle& txn, ...)`

### Member Functions with internal:: Types:

15. **cursor_handle::renew** (line 1066): `int renew(internal::txn* t);`
    - Has inline overload at line 1068: `int renew(txn_handle& t)`

### Implementation Pattern Analysis:

**File: src/fds.cpp (lines 305-339)**
All 13 freestanding functions (excluding txn_begin and cursor_handle::renew) follow this pattern:
```cpp
int function_name(internal::txn *t, ...) {
    return t ? t->function_name(...) : EINVAL;
}
```

These are **thin wrappers** that:
- Check for null pointer
- Forward to the corresponding txn member function
- Declared as friend functions in txn_handle class (lines 815-827)

**File: src/dbi.cpp and src/core.cpp**
The actual implementations are txn member functions:
- txn::table_open (dbi.cpp:86)
- txn::table_stat (dbi.cpp:262)
- txn::table_flags (dbi.cpp:245)
- txn::table_drop (dbi.cpp:473)
- txn::get (core.cpp:569)
- txn::put (core.cpp:773)
- txn::del (core.cpp:743)
- txn::cmp (core.cpp:134)
- txn::dcmp (core.cpp:145)

**File: src/dbi.cpp (lines 290-339)**
Functions set_compare, set_dupsort, set_relfunc, set_relctx are in fds namespace and modify txn internals.

### Classification: Truly Public API vs Implementation Details

**IMPLEMENTATION DETAILS (should be moved to internal or made private):**
All 14 functions with `internal::txn*` parameters are low-level implementation functions:
1. They exist only to support the inline handle-based wrappers
2. They are declared as friend functions of txn_handle (lines 815-827)
3. They forward to internal txn member functions
4. Public API users should use the txn_handle& overloads instead

**Evidence:**
- Comment at line 905: "Convenience overloads that accept txn_handle& instead of txn*"
- The inline overloads are the intended public API
- The internal::txn* versions exist for:
  1. Friend access to txn_handle::ptr_
  2. Implementation delegation to txn member functions
  3. Special case: txn_begin's parent parameter (to support nested transactions)

**Special Case: txn_begin**
- txn_begin is partially public (parent parameter can be internal::txn* for low-level control)
- Has convenience overload accepting txn_handle* parent
- Rationale: Nested transaction creation needs raw pointer access for internal library use

### Files Declaring These Functions:

**Public Header (fds.h):**
- Lines 630, 671, 681, 690, 717, 737, 758, 777, 790, 961, 988, 1008, 1164, 1177
- Lines 896-903 (txn_begin overloads)
- Lines 907-937 (table/setting function overloads)
- Lines 1180-1198 (data operation overloads)
- Line 1066, 1068 (cursor_handle::renew)

**Internal Header (dbi.h):**
- Lines 40, 48, 52, 56, 60, 64, 68, 72
- Redeclares 8 functions "for internal use within the library"
- Comment: "These functions are also declared in fds.h as part of the public API"

### Documentation Analysis:

All 14 functions have full public API documentation (Purpose/Public/Parameters/Returns comments).
However, the comments reference "A transaction handle returned by txn_begin()" which would be a txn_handle, creating inconsistency with the internal::txn* parameter type.

Example (lines 655-656):
```
//   Parameters:
//     txn   - A transaction handle returned by txn_begin()
```
But the function signature uses `internal::txn *txn` not `txn_handle`.

This documentation mismatch suggests these functions were originally intended to be called directly but are now superseded by the handle-based wrappers.

## Implications
## Implications for Task Requirements

### Primary Finding:
The verification failure "Documentation references only handle types - PARTIAL FAIL" is correct. The public API contains 14 freestanding functions and 1 member function with `internal::txn*` in their signatures, despite having inline handle-based wrappers as the intended public API.

### Why These Functions Exist:
1. **Friend Function Pattern**: These functions need friend access to txn_handle::ptr_ to extract the raw pointer
2. **Implementation Delegation**: They forward calls to txn member functions (txn::table_open, txn::get, etc.)
3. **Inline Wrapper Support**: The inline handle-based wrappers call these friend functions with extracted ptr_

### Classification Decision Required:

**Option 1: Move to fds::internal namespace**
- These are implementation details supporting the handle pattern
- Public users should use handle-based overloads
- Moving to internal would make the encapsulation boundary clear

**Option 2: Keep in fds namespace but document as low-level API**
- Some users might need raw pointer access for performance or legacy compatibility
- The pattern (raw + handle overload) is common in C++ wrapper libraries
- Documentation should clearly mark these as "advanced/low-level" API

**Option 3: Remove from public header entirely**
- Inline wrappers could be defined differently (as static free functions with friend access)
- Requires architectural refactoring
- Most invasive but cleanest separation

### Evidence for Option 1 (Move to Internal):

1. **dbi.h already redeclares them**: Lines 40-72 say "redeclared here for internal use within the library"
2. **No external usage pattern**: Tests use handle-based versions exclusively (from verification findings)
3. **Documentation mismatch**: Docs say "txn handle" but signature uses internal::txn*
4. **Friend declarations**: Lines 815-827 show they're tightly coupled to handle internals
5. **Comment context**: Line 905 calls handle overloads "convenience" implying raw versions are base/internal

### Impact on Requirements:

**Success Criteria Currently Failing:**
- "Documentation references only handle types" - PARTIAL FAIL
- Functions at lines 630, 671, 681, 690, 717, 737, 758, 777, 790, 961, 988, 1008, 1164, 1177 expose internal::txn* in public fds namespace

**Required Actions to Pass:**
1. Move these 14 functions to fds::internal namespace OR
2. Justify them as legitimate public API with updated documentation OR
3. Refactor to eliminate them entirely (use alternative implementation pattern)

### Negative Cases Check:
Current state matches failure condition: "A user examining fds.h could still easily access or discover internal opaque types in the fds namespace" - TRUE, via function parameters like `internal::txn *txn`

### Risk Assessment:
**Breaking Change:** Moving these to internal would break any code calling them directly
**Mitigation:** Tests show no direct usage (only handle wrappers used)
**Unknown Risk:** External users may depend on raw pointer versions for advanced use cases