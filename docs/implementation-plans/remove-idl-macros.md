# Implementation Plan: Remove IDL Macros from midl.h

## Summary

Remove 6 backward compatibility macros (`FDS_IDL_SIZEOF`, `FDS_IDL_IS_ZERO`, `FDS_IDL_CPY`, `FDS_IDL_FIRST`, `FDS_IDL_LAST`, `FDS_IDL_ALLOCLEN`) from `midl.h` and update all usages to call the inline functions directly (`idl_sizeof`, `idl_is_zero`, `idl_cpy`, `idl_first`, `idl_last`, `idl_alloclen`).

## Current State Analysis

### Macro Definitions (midl.h lines 105-111)

```cpp
// Backward compatibility macros
#define FDS_IDL_SIZEOF(ids)      idl_sizeof(ids)
#define FDS_IDL_IS_ZERO(ids)     idl_is_zero(ids)
#define FDS_IDL_CPY(dst, src)    idl_cpy(dst, src)
#define FDS_IDL_FIRST(ids)       idl_first(ids)
#define FDS_IDL_LAST(ids)        idl_last(ids)
#define FDS_IDL_ALLOCLEN(ids)    idl_alloclen(ids)
```

### Corresponding Inline Functions (midl.h lines 69-97)

| Macro | Inline Function | Signature | Purpose |
|-------|-----------------|-----------|---------|
| `FDS_IDL_SIZEOF(ids)` | `idl_sizeof(ids)` | `size_t idl_sizeof(FDS_IDL ids)` | Returns byte size including count element |
| `FDS_IDL_IS_ZERO(ids)` | `idl_is_zero(ids)` | `bool idl_is_zero(FDS_IDL ids)` | Checks if IDL is empty |
| `FDS_IDL_CPY(dst, src)` | `idl_cpy(dst, src)` | `void idl_cpy(FDS_IDL dst, FDS_IDL src)` | Copies IDL from src to dst |
| `FDS_IDL_FIRST(ids)` | `idl_first(ids)` | `FDS_ID idl_first(FDS_IDL ids)` | Gets first ID (index 1) |
| `FDS_IDL_LAST(ids)` | `idl_last(ids)` | `FDS_ID idl_last(FDS_IDL ids)` | Gets last ID |
| `FDS_IDL_ALLOCLEN(ids)` | `idl_alloclen(ids)` | `FDS_ID idl_alloclen(FDS_IDL ids)` | Gets allocated capacity (index -1) |

### Current Macro Usages (3 total in 2 files)

| File | Line | Current Code | Replacement |
|------|------|--------------|-------------|
| `freelist.cpp` | 404 | `data.mv_size = FDS_IDL_SIZEOF(free_pgs);` | `data.mv_size = idl_sizeof(free_pgs);` |
| `freelist.cpp` | 477 | `loose = mop + FDS_IDL_ALLOCLEN(mop) - count;` | `loose = mop + idl_alloclen(mop) - count;` |
| `txn.cpp` | 406 | `const int pgheadSize = (int)FDS_IDL_SIZEOF(env->me_pghead);` | `const int pgheadSize = (int)idl_sizeof(env->me_pghead);` |

**Note:** The inline functions are already exported to global namespace via `using` declarations (lines 240-245), so no namespace qualification is needed.

---

## Files to Modify

### 1. src/midl.h

**Changes:**
- Delete lines 105-111 (the backward compatibility comment and 6 macro definitions)

**Before:**
```cpp
// Backward compatibility macros
#define FDS_IDL_SIZEOF(ids)      idl_sizeof(ids)
#define FDS_IDL_IS_ZERO(ids)     idl_is_zero(ids)
#define FDS_IDL_CPY(dst, src)    idl_cpy(dst, src)
#define FDS_IDL_FIRST(ids)       idl_first(ids)
#define FDS_IDL_LAST(ids)        idl_last(ids)
#define FDS_IDL_ALLOCLEN(ids)    idl_alloclen(ids)
```

**After:**
(Section completely removed)

### 2. src/freelist.cpp

**Change 1 (line 404):**
```cpp
// Before:
data.mv_size = FDS_IDL_SIZEOF(free_pgs);

// After:
data.mv_size = idl_sizeof(free_pgs);
```

**Change 2 (line 477):**
```cpp
// Before:
loose = mop + FDS_IDL_ALLOCLEN(mop) - count;

// After:
loose = mop + idl_alloclen(mop) - count;
```

### 3. src/txn.cpp

**Change (line 406):**
```cpp
// Before:
const int pgheadSize = (int)FDS_IDL_SIZEOF(env->me_pghead);

// After:
const int pgheadSize = (int)idl_sizeof(env->me_pghead);
```

---

## Order of Operations

1. **Update usages first** - Modify `freelist.cpp` and `txn.cpp` to use inline functions directly
2. **Remove macro definitions** - Delete the macro definitions from `midl.h`
3. **Verify compilation** - Build to ensure no compilation errors
4. **Run tests** - Execute test suite to verify functionality

**Rationale:** By updating usages before removing macros, we ensure that any missed usages would still compile (macros still exist). After updating all usages, removing the macros becomes safe.

---

## Edge Cases and Considerations

### 1. Namespace Resolution

The inline functions are already exported to global namespace via `using` declarations:
```cpp
using fds::internal::idl_sizeof;
using fds::internal::idl_is_zero;
using fds::internal::idl_cpy;
using fds::internal::idl_first;
using fds::internal::idl_last;
using fds::internal::idl_alloclen;
```

This means existing code can call `idl_sizeof()` without namespace qualification. No changes needed for namespace handling.

### 2. Unused Macros

The following macros have **zero usages** in the codebase:
- `FDS_IDL_IS_ZERO`
- `FDS_IDL_CPY`
- `FDS_IDL_FIRST`
- `FDS_IDL_LAST`

These can be safely removed without any code changes elsewhere.

### 3. Return Type Consistency

The inline functions return the correct types:
- `idl_sizeof()` returns `size_t` - matches `mv_size` assignment
- `idl_alloclen()` returns `FDS_ID` (which is `fds::size_t`) - used in pointer arithmetic

No type casting issues expected.

### 4. Include Dependencies

Both `freelist.cpp` and `txn.cpp` already include `midl.h` (directly or transitively), so the inline functions are accessible.

### 5. Future Using Declaration Removal

The using declarations for these inline functions (lines 240-245) are **out of scope** for this task. They will be addressed in Phase 5 of the overall cleanup plan.

---

## Verification Checklist

- [ ] All 3 macro usages replaced with inline function calls
- [ ] All 6 macro definitions removed from midl.h
- [ ] Comment "// Backward compatibility macros" removed
- [ ] Code compiles without errors
- [ ] All tests pass
- [ ] `grep -r "FDS_IDL_SIZEOF\|FDS_IDL_IS_ZERO\|FDS_IDL_CPY\|FDS_IDL_FIRST\|FDS_IDL_LAST\|FDS_IDL_ALLOCLEN" src/` returns only matches in documentation (if any)

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Missed macro usage | Very Low | Low | Grep verification after changes; compiler will catch |
| Namespace issues | None | N/A | Using declarations already export functions |
| Type mismatches | None | N/A | Inline functions have same signatures as macros |
| Test failures | Very Low | Medium | Run full test suite after changes |

**Overall Risk: Very Low** - This is a straightforward mechanical transformation. The inline functions already exist and are already exposed via using declarations, making the macros truly redundant wrappers.

---

## Implementation Commands

```bash
# Step 1: Verify current usages (before changes)
grep -rn "FDS_IDL_SIZEOF\|FDS_IDL_IS_ZERO\|FDS_IDL_CPY\|FDS_IDL_FIRST\|FDS_IDL_LAST\|FDS_IDL_ALLOCLEN" src/

# Step 2: Make code changes (manual edits to 3 files)
# - src/freelist.cpp (2 changes)
# - src/txn.cpp (1 change)
# - src/midl.h (remove 7 lines)

# Step 3: Verify no remaining usages
grep -rn "FDS_IDL_SIZEOF\|FDS_IDL_IS_ZERO\|FDS_IDL_CPY\|FDS_IDL_FIRST\|FDS_IDL_LAST\|FDS_IDL_ALLOCLEN" src/
# Should return empty (no matches)

# Step 4: Build
meson compile -C build

# Step 5: Test
meson test -C build
```

---

## Summary Table

| Item | Count |
|------|-------|
| Macros to remove | 6 |
| Files with usage changes | 2 |
| Total usage replacements | 3 |
| Lines to delete from midl.h | 7 (including comment) |
| New code to write | 0 (using existing inline functions) |
