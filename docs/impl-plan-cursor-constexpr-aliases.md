# Implementation Plan: Remove Cursor Operation constexpr Aliases

## Executive Summary

**Status: ALREADY COMPLETE - NO CODE CHANGES REQUIRED**

The cursor operation constexpr aliases (`FDS_FIRST`, `FDS_NEXT`, etc.) referenced in the original task description (lines 1684-1702 of fds.h) **do not exist** in the current codebase. This subtask requires **no code changes**.

## Analysis Results

### 1. Original Task Description Analysis

The original task referenced:
> "Remove cursor operation constexpr aliases (FDS_FIRST, FDS_NEXT, etc.) from fds.h lines 1684-1702"

However, lines 1684-1702 in the current `src/fds.h` contain function declarations:
```cpp
1684: int fds_db_copy(fds::db* env, const char* path);
1685: int fds_db_copyfd(fds::db* env, fds::filehandle_t fd);
...
1702: void* fds_db_get_userctx(fds::db* env);
```

These are **not** cursor operation aliases - they are API function declarations.

### 2. Verification: constexpr Aliases Do Not Exist

**Search performed:**
```bash
grep -n "constexpr.*CursorOp\|constexpr.*cursor_op\|constexpr.*=.*First\|constexpr.*=.*Next" src/fds.h
# Result: No matches found
```

**Search for FDS_FIRST, FDS_NEXT pattern:**
```bash
grep -n "FDS_FIRST\|FDS_NEXT\|FDS_PREV\|FDS_SET\|FDS_LAST\|FDS_GET" src/fds.h
# Result: Only found FDS_PREVSNAPSHOT (a different flag) and FDS_LAST_ERRCODE_VAL (error code)
```

### 3. Current CursorOp Implementation

The `CursorOp` enum is already defined with PascalCase values in `src/fds.h` (lines 388-430):

```cpp
enum class CursorOp {
    First,          // Position at first key/data item
    FirstDup,       // Position at first data item of current key (DUPSORT)
    GetBoth,        // Position at key/data pair (DUPSORT)
    GetBothRange,   // Position at key, nearest data (DUPSORT)
    GetCurrent,     // Return key/data at current cursor position
    GetMultiple,    // Return page of duplicate data items (DUPFIXED)
    Last,           // Position at last key/data item
    LastDup,        // Position at last data item of current key (DUPSORT)
    Next,           // Position at next data item
    NextDup,        // Position at next data item of current key (DUPSORT)
    NextMultiple,   // Return page of duplicate data items (DUPFIXED)
    NextNodup,      // Position at first data item of next key
    Prev,           // Position at previous data item
    PrevDup,        // Position at previous data item of current key (DUPSORT)
    PrevNodup,      // Position at last data item of previous key
    Set,            // Position at specified key
    SetKey,         // Position at specified key, return key + data
    SetRange,       // Position at first key >= specified key
    PrevMultiple    // Position at previous page of duplicate data (DUPFIXED)
};
```

### 4. All Usages Already Use CursorOp::*

All code in src/, tests/, and tools/ already uses the modern `fds::CursorOp::*` syntax:

| Directory | Files Using CursorOp | Example Usage |
|-----------|---------------------|---------------|
| src/ | cursor.cpp, freelist.cpp, dbi.cpp, copy.cpp, env.cpp, core.cpp | `fds::CursorOp::Next` |
| tests/ | 11 test files | `fds::CursorOp::First` |
| tools/ | dump.cpp, fds_stat.cpp, load.cpp | `fds::CursorOp::NextNodup` |

**No files use the old-style aliases:**
```bash
grep -rn "fds::FIRST\|fds::NEXT\|fds::PREV\|fds::SET\|fds::LAST" src/ tests/ tools/
# Result: No matches found
```

## Documentation Updates Needed (Optional)

The only remaining references to old-style cursor operations are in **documentation**:

### File: docs/intro.doc (Doxygen source)

| Line | Current | Should Be |
|------|---------|-----------|
| 78 | `#FDS_FIRST` | `#fds::CursorOp::First` or `CursorOp::First` |
| 79 | `#FDS_NEXT` | `#fds::CursorOp::Next` or `CursorOp::Next` |
| 81 | `#FDS_SET` | `#fds::CursorOp::Set` or `CursorOp::Set` |
| 85 | `#FDS_CURRENT` | `#fds::CursorOp::GetCurrent` or just update the text |

**Note:** These are Doxygen references that may or may not render correctly depending on the Doxygen configuration. The `#` syntax is used for Doxygen linking.

### File: src/fds.h (comment references - already updated per sibling task analysis)

The fds.h comments at lines 1443-1445 have already been updated to reference `CursorOp::Next` and `CursorOp::GetCurrent`.

## Files Affected

### No Code Changes Required
The constexpr aliases do not exist; all usages are already migrated.

### Optional Documentation Updates (1 file)
1. `docs/intro.doc` - Update 4 Doxygen references from `#FDS_FIRST`, `#FDS_NEXT`, `#FDS_SET`, `#FDS_CURRENT` to modern syntax

## Relationship to Sibling Tasks

This subtask's work has already been completed. Related sibling tasks:

1. **"Convert cursor_op enum values to PascalCase (FIRST->First, NEXT->Next, etc.)"**
   - Already complete - enum class CursorOp uses PascalCase values

2. **"Rename enums to PascalCase (cursor_op->CursorOp)"**
   - Already complete - enum is named `CursorOp`

## What Would Have Been Done (Historical Context)

If the constexpr aliases **had existed**, they would have looked like this (from CLEANUP2.md planning doc):

```cpp
// These would have been removed:
constexpr fds::cursor_op FDS_FIRST = fds::FIRST;
constexpr fds::cursor_op FDS_FIRST_DUP = fds::FIRST_DUP;
constexpr fds::cursor_op FDS_GET_BOTH = fds::GET_BOTH;
// ... etc.
```

And code would have been updated from:
```cpp
fds_cursor_get(cursor, &key, &data, FDS_FIRST);  // Old
```

To:
```cpp
fds_cursor_get(cursor, &key, &data, fds::CursorOp::First);  // New (already done)
```

## Conclusion

**No implementation work is required for this subtask.**

The cursor operation constexpr aliases (`FDS_FIRST`, `FDS_NEXT`, etc.) referenced in the original task:
- Do **not exist** in the current codebase
- Were either never added, or were removed in a previous cleanup phase
- All code already uses `fds::CursorOp::*` enum class values

The only optional follow-up is updating documentation references in `docs/intro.doc`.

## Verification Commands

To verify the current state:

```bash
# Confirm no constexpr aliases exist
grep -rn "constexpr.*FDS_FIRST\|constexpr.*FDS_NEXT\|constexpr.*FDS_PREV" src/

# Confirm no old-style usages exist in source code
grep -rn "FDS_FIRST[^_]\|FDS_NEXT[^_]\|FDS_PREV[^_]" src/ tests/ tools/

# Confirm CursorOp enum exists with PascalCase
grep -A30 "enum class CursorOp" src/fds.h

# Confirm modern usages are in place
grep -c "fds::CursorOp::" src/*.cpp tests/doctest/*.cpp tools/*.cpp
```

All commands should return no matches for old-style code and show the modern enum definition.

## Important Clarifications

### FDS_GET_KEY vs FDS_GET_CURRENT (Cursor Operation)

The codebase contains `FDS_GET_KEY` and `FDS_GET_KEY2` which are **NOT** cursor operations. These are internal functions for extracting keys from B-tree nodes (defined in `src/node.h`):

```cpp
// These are B-tree node key extraction functions, NOT cursor operations
inline void FDS_GET_KEY(const FDS_node* node, fds::val* keyptr) noexcept;
inline void FDS_GET_KEY2(const FDS_node* node, fds::val& key) noexcept;
```

The cursor operation for getting the current position is `fds::CursorOp::GetCurrent`.

### FDS_PREVSNAPSHOT vs FDS_PREV (Cursor Operation)

`FDS_PREVSNAPSHOT` is an environment flag for opening a database with the previous snapshot - it is **NOT** a cursor operation. The cursor operation for moving to the previous position is `fds::CursorOp::Prev`.

## Summary Table

| Item | Status | Notes |
|------|--------|-------|
| constexpr aliases in fds.h | Not Present | Never existed or already removed |
| FDS_FIRST, FDS_NEXT etc. in source | Not Present | All use fds::CursorOp::* |
| CursorOp enum | Already PascalCase | Lines 388-430 of fds.h |
| Comments in fds.h | Already Updated | Lines 1444-1445 use CursorOp::Next |
| docs/intro.doc references | Outdated | Optional: update Doxygen refs |

## Required Actions

**None** - This subtask is complete. No code changes are needed.
