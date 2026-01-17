# Implementation Plan: Docs Rename and Meson.build FDS Branding

## Summary

This document details the changes needed to complete the FDS branding for documentation files and meson.build configuration.

---

## Current State Analysis

### 1. Documentation Files Status

| File | Current State | Required Action |
|------|---------------|-----------------|
| `docs/sample-mdb.txt` | **Already renamed** to `docs/sample-fds.txt` | ✅ No action needed |
| `docs/sample-fds.txt` | Exists with correct FDS API usage | ✅ No action needed |
| `docs/sample-bdb.txt` | Contains reference to `sample-mdb.txt` on line 3 | ❌ **Needs update** |

### 2. Meson.build Status

| Item | Expected Value | Current Value | Status |
|------|----------------|---------------|--------|
| Project name | `'fds'` | `'fds'` | ✅ Already correct |
| Static library name | `'fds'` | `'fds'` | ✅ Already correct |
| Shared library name | `'fds'` | `'fds'` | ✅ Already correct |
| Dependency variable | `fds_dep` | `fds_dep` | ✅ Already correct |
| Library variables | `fds_static`, `fds_shared` | `fds_static`, `fds_shared` | ✅ Already correct |

---

## Required Changes

### Change 1: Update sample-bdb.txt Reference

**File:** `docs/sample-bdb.txt`
**Line:** 3
**Change:** Update cross-reference from `sample-mdb.txt` to `sample-fds.txt`

**Before:**
```c
/* sample-bdb.txt - BerkeleyDB toy/sample
 *
 * Do a line-by-line comparison of this and sample-mdb.txt
 */
```

**After:**
```c
/* sample-bdb.txt - BerkeleyDB toy/sample
 *
 * Do a line-by-line comparison of this and sample-fds.txt
 */
```

---

## Files Affected

| File | Type of Change | Lines Changed |
|------|----------------|---------------|
| `docs/sample-bdb.txt` | Update reference | Line 3 only |

**Total files to modify: 1**

---

## Verification Steps

1. **Verify cross-reference is correct:**
   ```bash
   grep -n "sample-mdb" docs/*.txt
   # Should return: No matches found

   grep -n "sample-fds" docs/sample-bdb.txt
   # Should return: line 3 with correct reference
   ```

2. **Verify sample-fds.txt exists and has correct content:**
   ```bash
   ls -la docs/sample-fds.txt
   # Should exist

   grep -c "fds::" docs/sample-fds.txt
   # Should show multiple namespace-qualified API calls
   ```

3. **Verify meson.build has no lmdb references:**
   ```bash
   grep -i "lmdb" meson.build
   # Should return: No matches found
   ```

4. **Build verification:**
   ```bash
   meson setup builddir --wipe
   meson compile -C builddir
   # Should compile successfully with 'fds' named artifacts
   ```

---

## Implementation Order

1. Edit `docs/sample-bdb.txt` line 3: change `sample-mdb.txt` to `sample-fds.txt`
2. Run verification steps

---

## Risks and Mitigations

| Risk | Severity | Mitigation |
|------|----------|------------|
| Missing other mdb references | Low | Comprehensive grep search already done |
| Breaking documentation links | Low | Simple text file with no external links |

---

## Edge Cases

1. **No sample-mdb.txt exists to delete** - Already handled; file was previously renamed
2. **Meson.build already updated** - Confirmed; no changes needed to meson.build

---

## Post-Implementation Checklist

- [x] `docs/sample-bdb.txt` references `sample-fds.txt` not `sample-mdb.txt`
- [x] No files in docs/ reference `sample-mdb.txt`
- [x] `docs/sample-fds.txt` (19 fds:: references) exists with FDS namespace-qualified API
- [x] `meson.build` uses `'fds'` for all project/library names
- [x] `meson.build` uses `fds_dep`, `fds_static`, `fds_shared` variables
- [x] Build completes successfully

---

## Appendix: Current File Contents

### docs/sample-fds.txt (Current - No changes needed)

The file already correctly uses the new FDS namespace-qualified API:
- Uses `#include "fds.h"`
- Uses `fds::db`, `fds::tid`, `fds::val`, `fds::txn`, `fds::cursor` types
- Uses `fds::db_create()`, `fds::db_open()`, etc. namespace-qualified functions
- Uses `fds::DbFlags::RdOnly` and `fds::CursorOp::Next` enum values
- Uses `fds::strerror()` for error messages

### meson.build Key Lines (Current - No changes needed)

```meson
project('fds', 'c', 'cpp',
  version: '0.9.31',
  ...
)

fds_static = static_library('fds',
  lib_sources,
  ...
)

fds_shared = shared_library('fds',
  lib_sources,
  ...
)

fds_dep = declare_dependency(
  link_with: fds_static,
  include_directories: lib_inc,
)
```
