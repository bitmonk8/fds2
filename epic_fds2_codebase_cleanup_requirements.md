# FDS2 Codebase Cleanup - LMDB Legacy Removal and Standardization

## Why
The FDS2 codebase needs to be cleaned up to follow standard practices, making it easier to work with for both human developers and AI agents. This cleanup removes legacy LMDB naming, backward compatibility scaffolding, and inconsistent code organization to establish FDS2 as a clean, well-structured codebase.

## What
Implement all requirements specified in CLEANUP.md:

### 1. Header File Renaming
- Rename `src/lmdb.h` → `src/fds.h`
- Rename `src/lmdb.md` → `src/fds.md`
- Update all references throughout the codebase

### 2. Internal Function Prefix Removal
- Remove `fds_` prefix from 135 internal functions across 9 files (env.cpp, cursor.cpp, midl.cpp, txn.cpp, copy.cpp, util.cpp, btree.cpp, page.cpp, platform.cpp)
- Only functions in `namespace fds::internal` or anonymous namespaces should lose the prefix
- Public API functions in `namespace fds` retain `fds_` prefix for C linkage

### 3. Backward Compatibility Code Removal
- Remove 174 `using fds::internal::*` declarations across 16 header files
- Remove C macro shims exposing enum values (F_BIGDATA, C_INITIALIZED, DB_DIRTY, P_BRANCH, FDS_IDL_SIZEOF, etc.)
- Remove LMDB legacy defaults (max key size 511 "for backwards compat" in internal.h)
- Remove entire "BACKWARD COMPATIBILITY SECTION" from lmdb.h (lines 1886-1942)

### 4. Module Organization Fixes
- Move misplaced function definitions from core.cpp to their proper modules:
  - freelist.h functions → freelist.cpp
  - node.h functions → node.cpp
  - page.h functions → page.cpp
  - meta.h functions → meta.cpp (or env.cpp as appropriate)

### 5. Doxygen Comment Conversion
- Convert ~192 Doxygen `/** */` comment blocks to structured `//` comments across 20 files
- Use the format from src/CLAUDE.md:
  - Functions: `// Purpose:`, `// Public:`, `// Internal:` sections
  - Types/Fields/Globals: Single-line `//` description
- Delete `docs/Doxyfile`

## Success Criteria
- [ ] No files named `lmdb.*` exist in the codebase (renamed to `fds.*`)
- [ ] No functions in `namespace fds::internal` or anonymous namespaces have `fds_` prefix
- [ ] No `using fds::internal::*` declarations exist at file scope
- [ ] No C preprocessor macros exposing enum values (F_BIGDATA, C_INITIALIZED, DB_DIRTY, P_BRANCH, FDS_IDL_SIZEOF, etc.)
- [ ] No backward compatibility section exists in fds.h (formerly lmdb.h)
- [ ] No "backwards compat" comments or legacy defaults in internal.h
- [ ] Functions declared in freelist.h, node.h, page.h, and meta.h are defined in their corresponding .cpp files (not core.cpp)
- [ ] No `/** */` Doxygen-style comment blocks remain in any source file
- [ ] `docs/Doxyfile` is deleted
- [ ] All new comments follow the structured `//` format per src/CLAUDE.md
- [ ] Code compiles successfully (verified by epic's automatic build)
- [ ] All tests pass (verified by epic's automatic test run)