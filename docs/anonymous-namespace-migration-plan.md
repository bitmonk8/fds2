# Detailed Implementation Plan: Move TU-Local Static Functions to Anonymous Namespaces

## Executive Summary

This document provides a detailed implementation plan for migrating TU-local static functions and variables to anonymous namespaces in the following source files:
- `src/env.cpp`
- `src/copy.cpp`
- `src/core.cpp`
- `src/util.cpp`
- `src/midl.cpp`

The migration replaces `static` linkage with anonymous namespace blocks while preserving function signatures and behavior. This is the modern C++ idiom for internal linkage.

---

## File-by-File Analysis and Changes

### 1. src/env.cpp

**Static Functions to Move:**

| Line | Function/Variable | Conditional Compilation | Notes |
|------|------------------|------------------------|-------|
| 146-156 | `fds_dval()` | `#if FDS_DEBUG` | Debug helper for formatting data values |
| 249-293 | `fds_audit()` | `#if (FDS_DEBUG) > 2` | Debug integrity check |
| 375-378 | `fds_name_cpy()` | `#ifdef _WIN32` | Windows-only filename copy |
| 384-387 | `fds_suffixes[2][2]` | None | Filename suffix lookup table |
| 1319-1337 | `fds_tls_callback()` | `#ifdef _WIN32` | Windows TLS thread cleanup |
| 1514-1528 | `fds_hash()` | `#ifdef FDS_USE_HASH` | FNV-1a hash implementation |
| 1544 | `fds_a85[]` | `#ifdef FDS_USE_HASH` | Base85 alphabet constant |
| 1546-1554 | `fds_pack85()` | `#ifdef FDS_USE_HASH` | Base85 encoder |
| 1565-1571 | `fds_db_mname_init()` | `#ifdef FDS_USE_HASH` | Mutex name initialization |
| 2032 | `fds_db_close0()` (fwd decl) | None | Forward declaration |
| 2035 | `fds_db_close1()` (fwd decl) | `#if defined(...)` | Conditional forward declaration |
| 2235-end | `fds_db_close0/1()` (impl) | Conditional | Actual implementation |

**Transformation Strategy for env.cpp:**

Due to the complex conditional compilation, we need **multiple anonymous namespace blocks** within each preprocessor region:

```cpp
// GROUP 1: Debug functions (lines ~146-237)
#if FDS_DEBUG
namespace {
char *
fds_dval(FDS_txn *txn, FDS_tid dbi, FDS_val *data, char *buf)
{
    // ... existing implementation
}
} // namespace
#endif /* FDS_DEBUG */

#if (FDS_DEBUG) > 2
namespace {
void fds_audit(FDS_txn *txn)
{
    // ... existing implementation
}
} // namespace
#endif /* (FDS_DEBUG) > 2 */

// GROUP 2: Filename handling (lines ~375-387)
#ifdef _WIN32
namespace {
void fds_name_cpy(fds_nchar_t *dst, const fds_nchar_t *src) {
    // ... existing implementation
}
} // namespace
#else
# define fds_name_cpy strcpy
#endif

namespace {
const fds_nchar_t *const fds_suffixes[2][2] = {
    { FDS_FNAME("/data.mdb"), FDS_FNAME("")      },
    { FDS_FNAME("/lock.mdb"), FDS_FNAME("-lock") }
};
} // namespace

// GROUP 3: Windows TLS (lines ~1319-1337)
#ifdef _WIN32
namespace {
void NTAPI fds_tls_callback(PVOID module, DWORD reason, PVOID ptr)
{
    // ... existing implementation
}
} // namespace
#endif /* _WIN32 */

// GROUP 4: Hash/encoding (lines ~1474-1573)
#ifdef FDS_USE_HASH
namespace {
fds_hash_t
fds_hash(const void *val, size_t len)
{
    // ... existing implementation
}

const char fds_a85[]= "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";

void ESECT
fds_pack85(unsigned long long l, char *out)
{
    // ... existing implementation
}

void ESECT
fds_db_mname_init(FDS_db *env)
{
    // ... existing implementation
}
} // namespace
#endif /* FDS_USE_HASH */

// GROUP 5: Close functions (lines ~2032-2350)
// Forward declarations and implementations must stay together
namespace {
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED)
void ESECT fds_db_close1(FDS_db *env);
# define fds_db_close0(env, excl) fds_db_close1(env)
#else
void ESECT fds_db_close0(FDS_db *env, int excl);
#endif
} // namespace

// Later implementation:
namespace {
void ESECT
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED)
fds_db_close1(FDS_db *env)
#else
fds_db_close0(FDS_db *env, int excl)
#endif
{
    // ... existing implementation
}
} // namespace
```

---

### 2. src/copy.cpp

**Current State:**
- Already has an anonymous namespace for `CopyfdResources` (lines 145-184)
- Has ONE static function: `fds_db_copythr()` (lines 38-114)

**Static Functions to Move:**

| Line | Function | Conditional Compilation | Notes |
|------|----------|------------------------|-------|
| 38-114 | `fds_db_copythr()` | None (but has internal `#ifdef _WIN32`) | Thread entry point for compacting copy |

**Transformation Strategy for copy.cpp:**

Move `fds_db_copythr` to anonymous namespace BEFORE the existing anonymous namespace block:

```cpp
// NEW: Move static function to anonymous namespace
namespace {
/** Dedicated writer thread for compacting copy. */
THREAD_RET ESECT CALL_CONV
fds_db_copythr(void *arg)
{
    // ... existing implementation unchanged
}
} // namespace

// EXISTING: Keep existing anonymous namespace
namespace {
// RAII helper for fds_db_copyfd1 platform-specific resource cleanup.
struct CopyfdResources {
    // ... unchanged
};
} // anonymous namespace
```

Or merge into a single anonymous namespace block (preferred for cleanliness).

---

### 3. src/core.cpp

**Current State:**
- Already has an anonymous namespace within `#ifdef FDS_VL32` block (lines 1631-1656) containing `MutexGuard` class
- Has ONE static function: `fds_rpage_get()` (lines 1707-1968) which is ALSO within the same `#ifdef FDS_VL32` block

**Static Functions to Move:**

| Line | Function | Conditional Compilation | Notes |
|------|----------|------------------------|-------|
| 1707-1968 | `fds_rpage_get()` | `#ifdef FDS_VL32` (lines 1629-1969) | Maps overflow pages for 32-bit large DB support |

**Transformation Strategy for core.cpp:**

The function is within the `#ifdef FDS_VL32` region (lines 1629-1969). There's already an anonymous namespace in this block for `MutexGuard`. We can either:

1. **Option A (Preferred):** Create a separate anonymous namespace block just before `fds_rpage_get`
2. **Option B:** Extend the existing anonymous namespace to include `fds_rpage_get`

Option A (simpler, less invasive):
```cpp
#ifdef FDS_VL32
/** RAII guard for pthread_mutex_t... */
namespace {
class MutexGuard {
    // ... existing implementation
};
} // anonymous namespace

namespace {
/** Map a read-only page... */
int
fds_rpage_get(FDS_txn *txn, pgno_t pg0, FDS_page **ret)
{
    // ... existing implementation unchanged
}
} // namespace
#endif
```

---

### 4. src/util.cpp

**Static Variables to Move:**

| Line | Variable | Conditional Compilation | Notes |
|------|----------|------------------------|-------|
| 26-48 | `fds_errstr[]` | None | Error message string table |

**Transformation Strategy for util.cpp:**

Simple case - single static variable:

```cpp
namespace {
/** Table of descriptions for LMDB @ref errors */
const char *const fds_errstr[] = {
    "FDS_KEYEXIST: Key/data pair already exists",
    // ... all entries unchanged
    "FDS_PROBLEM: Unexpected problem - txn should abort",
};
} // namespace
```

---

### 5. src/midl.cpp

**Static Functions/Variables to Move:**

| Line | Item | Conditional Compilation | Notes |
|------|------|------------------------|-------|
| 149-159 | `fds_midl_grow()` | None | Internal ID list growth helper |
| 251 | `SMALL` constant | None | Quicksort threshold |

**Transformation Strategy for midl.cpp:**

```cpp
namespace {
/** Grow an IDL by the specified amount */
int fds_midl_grow( FDS_IDL *idp, int num )
{
    // ... existing implementation unchanged
}

/* Quicksort + Insertion sort for small arrays */
constexpr int SMALL = 8;
} // namespace
```

---

## Order of Operations

Execute changes in this order to minimize build breakage:

### Phase 1: Low-Risk Files First

1. **util.cpp** - Single variable, no conditional compilation
2. **midl.cpp** - Two items, no conditional compilation

### Phase 2: Medium Complexity

3. **copy.cpp** - Single function, already has anonymous namespace to merge with

### Phase 3: Complex Files

4. **core.cpp** - Single function but with FDS_VL32 conditional
5. **env.cpp** - Multiple groups with complex conditional compilation

---

## Detailed Change Specifications

### env.cpp Specific Changes

#### Change 1: Debug functions (FDS_DEBUG region)

**Location:** Lines 143-156 (within `#if FDS_DEBUG` block)

**Before:**
```cpp
#if FDS_DEBUG
// ... fds_dkey function ...

// Purpose: Format a data value for debug output...
static char *
fds_dval(FDS_txn *txn, FDS_tid dbi, FDS_val *data, char *buf)
{
    // implementation
}
```

**After:**
```cpp
#if FDS_DEBUG
// ... fds_dkey function ...

namespace {
// Purpose: Format a data value for debug output...
char *
fds_dval(FDS_txn *txn, FDS_tid dbi, FDS_val *data, char *buf)
{
    // implementation unchanged
}
} // namespace
```

#### Change 2: Audit function (FDS_DEBUG > 2 region)

**Location:** Lines 249-293 (within `#if (FDS_DEBUG) > 2` block)

**Before:**
```cpp
#if (FDS_DEBUG) > 2
// Purpose: Verify database integrity...
static void fds_audit(FDS_txn *txn)
{
    // implementation
}
#endif /* (FDS_DEBUG) > 2 */
```

**After:**
```cpp
#if (FDS_DEBUG) > 2
namespace {
// Purpose: Verify database integrity...
void fds_audit(FDS_txn *txn)
{
    // implementation unchanged
}
} // namespace
#endif /* (FDS_DEBUG) > 2 */
```

#### Change 3: Windows filename copy function

**Location:** Lines 372-381 (within `#ifdef _WIN32` block)

**Before:**
```cpp
#ifdef _WIN32
// Purpose: Copy a wide-character filename string (Windows-only).
static void fds_name_cpy(fds_nchar_t *dst, const fds_nchar_t *src) {
    const size_t len = wcslen(src) + 1;
    wmemcpy(dst, src, len);
}
#else
# define fds_name_cpy	strcpy
#endif
```

**After:**
```cpp
#ifdef _WIN32
namespace {
// Purpose: Copy a wide-character filename string (Windows-only).
void fds_name_cpy(fds_nchar_t *dst, const fds_nchar_t *src) {
    const size_t len = wcslen(src) + 1;
    wmemcpy(dst, src, len);
}
} // namespace
#else
# define fds_name_cpy	strcpy
#endif
```

#### Change 4: Filename suffixes table

**Location:** Lines 383-387

**Before:**
```cpp
/** Filename suffixes [datafile,lockfile][without,with FDS_NOSUBDIR] */
static const fds_nchar_t *const fds_suffixes[2][2] = {
    { FDS_FNAME("/data.mdb"), FDS_FNAME("")      },
    { FDS_FNAME("/lock.mdb"), FDS_FNAME("-lock") }
};
```

**After:**
```cpp
namespace {
/** Filename suffixes [datafile,lockfile][without,with FDS_NOSUBDIR] */
const fds_nchar_t *const fds_suffixes[2][2] = {
    { FDS_FNAME("/data.mdb"), FDS_FNAME("")      },
    { FDS_FNAME("/lock.mdb"), FDS_FNAME("-lock") }
};
} // namespace
```

#### Change 5: Windows TLS callback

**Location:** Lines 1319-1337 (within `#ifdef _WIN32` block)

**Before:**
```cpp
#ifdef _WIN32
// Purpose: Windows TLS callback...
static void NTAPI fds_tls_callback(PVOID module, DWORD reason, PVOID ptr)
{
    // implementation
}
// linker pragmas reference fds_tls_callback...
#endif /* _WIN32 */
```

**After:**
```cpp
#ifdef _WIN32
namespace {
// Purpose: Windows TLS callback...
void NTAPI fds_tls_callback(PVOID module, DWORD reason, PVOID ptr)
{
    // implementation unchanged
}
} // namespace
// linker pragmas reference fds_tls_callback...
#endif /* _WIN32 */
```

**CRITICAL NOTE:** The linker pragma references (`fds_tls_cbp = fds_tls_callback`) at lines 1340-1360 come AFTER the function definition. The function MUST be visible at those points. Anonymous namespaces have internal linkage but symbols are still available within the TU, so the pragma references will work correctly.

#### Change 6: Hash/encoding functions group

**Location:** Lines 1474-1573 (within `#ifdef FDS_USE_HASH` block)

**Before:**
```cpp
#ifdef FDS_USE_HASH
// ... leading comments ...

static fds_hash_t
fds_hash(const void *val, size_t len)
{
    // implementation
}

// ... comments ...
static const char fds_a85[]= "0123456789...";

static void ESECT
fds_pack85(unsigned long long l, char *out)
{
    // implementation
}

// ... comments ...
static void ESECT
fds_db_mname_init(FDS_db *env)
{
    // implementation
}

#endif /* FDS_USE_HASH */
```

**After:**
```cpp
#ifdef FDS_USE_HASH

namespace {
// ... leading comments ...

fds_hash_t
fds_hash(const void *val, size_t len)
{
    // implementation unchanged
}

// ... comments ...
const char fds_a85[]= "0123456789...";

void ESECT
fds_pack85(unsigned long long l, char *out)
{
    // implementation unchanged
}

// ... comments ...
void ESECT
fds_db_mname_init(FDS_db *env)
{
    // implementation unchanged
}
} // namespace

#endif /* FDS_USE_HASH */
```

#### Change 7: Close function declarations and implementations

**Location:** Lines 2031-2036 (forward declarations) and 2235+ (implementation)

This is complex due to conditional macro definition. The forward declaration and implementation must be handled carefully:

**Before (forward declarations ~2031-2036):**
```cpp
/* Forward declaration for fds_db_close0, used by fds_db_open on error cleanup */
static void ESECT fds_db_close0(FDS_db *env, int excl);
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED) /* Drop unused excl arg */
# define fds_db_close0(env, excl) fds_db_close1(env)
static void ESECT fds_db_close1(FDS_db *env);
#endif
```

**After (forward declarations):**
```cpp
/* Forward declaration for fds_db_close0, used by fds_db_open on error cleanup */
namespace {
void ESECT fds_db_close0(FDS_db *env, int excl);
} // namespace
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED) /* Drop unused excl arg */
# define fds_db_close0(env, excl) fds_db_close1(env)
namespace {
void ESECT fds_db_close1(FDS_db *env);
} // namespace
#endif
```

**Before (implementation ~2235+):**
```cpp
/** Destroy resources from fds_db_open(), clear our readers & DBIs */
static void ESECT
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED)
fds_db_close1(FDS_db *env)
#else
fds_db_close0(FDS_db *env, int excl)
#endif
{
    // implementation
}
```

**After (implementation):**
```cpp
namespace {
/** Destroy resources from fds_db_open(), clear our readers & DBIs */
void ESECT
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED)
fds_db_close1(FDS_db *env)
#else
fds_db_close0(FDS_db *env, int excl)
#endif
{
    // implementation unchanged
}
} // namespace
```

---

### copy.cpp Specific Changes

**Location:** Lines 37-114

**Before:**
```cpp
// Purpose: Dedicated writer thread for compacting copy...
	/** Dedicated writer thread for compacting copy. */
static THREAD_RET ESECT CALL_CONV
fds_db_copythr(void *arg)
{
    // implementation
}
```

**After:**
```cpp
namespace {
// Purpose: Dedicated writer thread for compacting copy...
	/** Dedicated writer thread for compacting copy. */
THREAD_RET ESECT CALL_CONV
fds_db_copythr(void *arg)
{
    // implementation unchanged
}
} // namespace
```

**Alternative:** Merge with existing anonymous namespace at line 145. Would require moving the function down or extending the namespace up.

---

### core.cpp Specific Changes

Need to first verify the `#ifdef FDS_VL32` boundary around `fds_rpage_get`:

**Location:** ~Line 1707 onwards

**Before:**
```cpp
static int
fds_rpage_get(FDS_txn *txn, pgno_t pg0, FDS_page **ret)
{
    // implementation
}
```

**After:**
```cpp
namespace {
int
fds_rpage_get(FDS_txn *txn, pgno_t pg0, FDS_page **ret)
{
    // implementation unchanged
}
} // namespace
```

---

### util.cpp Specific Changes

**Location:** Lines 25-48

**Before:**
```cpp
/** Table of descriptions for LMDB @ref errors */
static const char *const fds_errstr[] = {
    "FDS_KEYEXIST: Key/data pair already exists",
    // ... entries ...
    "FDS_PROBLEM: Unexpected problem - txn should abort",
};
```

**After:**
```cpp
namespace {
/** Table of descriptions for LMDB @ref errors */
const char *const fds_errstr[] = {
    "FDS_KEYEXIST: Key/data pair already exists",
    // ... entries unchanged ...
    "FDS_PROBLEM: Unexpected problem - txn should abort",
};
} // namespace
```

---

### midl.cpp Specific Changes

#### Change 1: fds_midl_grow function

**Location:** Lines 147-159

**Before:**
```cpp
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
```

**After:**
```cpp
namespace {
// Purpose: Grow ID list capacity by specified amount (internal helper)
// Internal: Adds exactly 'num' to capacity; returns ENOMEM on failure
int fds_midl_grow( FDS_IDL *idp, int num )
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
} // namespace
```

#### Change 2: SMALL constant

**Location:** Line 251

**Note:** `constexpr` variables at namespace scope already have internal linkage by default in C++. However, for consistency with our migration approach and to make the internal linkage intent explicit, we still wrap it in an anonymous namespace.

**Before:**
```cpp
/* Quicksort + Insertion sort for small arrays */

constexpr int SMALL = 8;
```

**After:**
```cpp
namespace {
/* Quicksort + Insertion sort for small arrays */
constexpr int SMALL = 8;
} // namespace
```

**Alternative:** Group both together in a single anonymous namespace block if they're close enough (they're ~100 lines apart, so separate blocks make more sense).

---

## Edge Cases and Special Considerations

### 1. Windows TLS Callback Reference

The `fds_tls_callback` function is referenced by linker pragmas that place a pointer to it in a special PE section (`.CRT$XLB`). These references:
- `fds_tls_cbp __attribute__((section (".CRT$XLB"))) = fds_tls_callback;` (GCC)
- `PIMAGE_TLS_CALLBACK fds_tls_cbp = fds_tls_callback;` (MSVC)

This works because:
1. Anonymous namespaces give internal linkage, but symbols are still available within the TU
2. The variable `fds_tls_cbp` is at file scope (not in the anonymous namespace), so it has external linkage
3. The address of `fds_tls_callback` is taken within the same TU where it's defined

**No special handling needed** - the transformation is safe.

### 2. Conditional Macro Definitions

The `fds_db_close0`/`fds_db_close1` pair uses a macro to redirect calls:
```cpp
#define fds_db_close0(env, excl) fds_db_close1(env)
```

This macro definition is at file scope and should remain outside any namespace. The forward declarations and implementations that it references can be in anonymous namespaces.

### 3. POSIX Macro Override for fds_name_cpy

On non-Windows platforms:
```cpp
#define fds_name_cpy strcpy
```

This remains unchanged as it's a macro, not a function definition.

### 4. Multiple Anonymous Namespace Blocks

C++ allows multiple anonymous namespace blocks in the same TU. They all contribute to the same unnamed namespace for that TU. This is useful for conditional compilation:

```cpp
#ifdef CONDITION_A
namespace {
// stuff for A
} // namespace
#endif

#ifdef CONDITION_B
namespace {
// stuff for B
} // namespace
#endif
```

Both namespaces are effectively the same unnamed namespace.

### 5. ESECT and CALL_CONV Macros

Function attribute macros like `ESECT` (probably `__attribute__((section(...)))`) and `CALL_CONV` (calling convention) should remain in the function signatures, just remove the `static` keyword.

---

## Verification Steps

After each file modification:

1. **Compile test:** `meson compile -C build`
2. **Run tests:** `meson test -C build`
3. **Symbol verification:** Check that moved symbols don't appear in exported symbol tables:
   - Windows: `dumpbin /symbols build\libfds2.a | findstr fds_dval` (should show internal linkage)
   - Linux: `nm build/libfds2.a | grep fds_dval` (should show lowercase 't' for local text)

---

## Summary: Total Changes

| File | Static Functions | Static Variables | Existing Anonymous NS | Anonymous Namespace Blocks to Add |
|------|-----------------|------------------|----------------------|----------------------------------|
| env.cpp | 8 (incl. fwd decls) | 2 | None | 7 (respecting conditional compilation boundaries) |
| copy.cpp | 1 | 0 | 1 (CopyfdResources) | 1 (can merge with existing) |
| core.cpp | 1 | 0 | 1 (MutexGuard in VL32) | 1 (within VL32 block) |
| util.cpp | 0 | 1 | None | 1 |
| midl.cpp | 1 | 1 (constexpr) | None | 2 |
| **TOTAL** | **11** | **4** | **2** | **12** |

**Detailed env.cpp breakdown:**
- `fds_dval()` - within `#if FDS_DEBUG`
- `fds_audit()` - within `#if (FDS_DEBUG) > 2`
- `fds_name_cpy()` - within `#ifdef _WIN32`
- `fds_suffixes[]` - unconditional
- `fds_tls_callback()` - within `#ifdef _WIN32`
- `fds_hash()`, `fds_a85[]`, `fds_pack85()`, `fds_db_mname_init()` - within `#ifdef FDS_USE_HASH`
- `fds_db_close0()` / `fds_db_close1()` - conditional with macro redirect

---

## Requirement Satisfaction

| Requirement | How Satisfied |
|-------------|---------------|
| Move TU-local static functions to anonymous namespaces | Replace `static` with `namespace { }` wrapper for each function |
| Move TU-local static variables to anonymous namespaces | Replace `static` with `namespace { }` wrapper for each variable |
| Preserve function signatures | Only remove `static` keyword, keep all other modifiers (ESECT, CALL_CONV, return type, parameters) |
| Target files: env.cpp, copy.cpp, core.cpp, util.cpp, midl.cpp | All five files analyzed and changes specified |
| Respect conditional compilation | Multiple anonymous namespace blocks within each conditional region |
