# Implementation Plan: Remove Using Declarations from cursor.h

## Summary

The task is to remove the using declarations from cursor.h and update all usages to use the `fds::internal::` namespace prefix. However, upon analysis, **cursor.h has only ONE using declaration**, not ~13 as originally estimated.

## Current State Analysis

### Using Declarations in cursor.h

There is exactly **1 using declaration** at line 140:
```cpp
using fds::internal::CursorFlags;
```

The 12 internal cursor functions (`cursor_pop`, `cursor_sibling`, `cursor_next`, etc.) are already declared **inside** `namespace fds::internal {}` blocks, so they don't have separate using declarations. They are naturally scoped within that namespace.

### Locations Using CursorFlags

`CursorFlags` is used in:

1. **cursor.h macros** (global scope):
   - `WITH_CURSOR_TRACKING` (lines 146-147): Uses `CursorFlags::Sub`, `CursorFlags::Initialized`
   - `FDS_CURSOR_UNREF` (line 225): Uses `CursorFlags::Initialized`

2. **xcursor.h macro** (global scope):
   - `XCURSOR_INITED` (line 66): Uses `CursorFlags::Initialized`

3. **internal.h macro** (global scope):
   - `DDBI` (line 431): Uses `CursorFlags::Sub`

4. **Implementation files** (.cpp) - various contexts:
   - Code inside `namespace fds::internal {}` blocks - uses bare `CursorFlags`
   - Global-scope functions (public API) - already uses `fds::internal::CursorFlags`

### Files Using cursor_* Functions

All cursor functions are called either:
1. From within `namespace fds::internal {}` blocks (btree.cpp, cursor.cpp, freelist.cpp, page.cpp, node.cpp, dbi.cpp)
2. After `using namespace fds::internal;` directive (copy.cpp, dbi.cpp, env.cpp)
3. With explicit `fds::internal::` prefix (already done in public API functions)

---

## Implementation Plan

### Step 1: Update cursor.h Macros to Use Qualified Names

**File:** `C:/UnitySrc/fds2/src/cursor.h`

#### Change 1.1: Remove the using declaration (line 140)
```cpp
// Remove this line:
using fds::internal::CursorFlags;
```

#### Change 1.2: Update WITH_CURSOR_TRACKING macro (lines 143-157)
```cpp
// Before:
#define WITH_CURSOR_TRACKING(mn, act) do { \
	FDS_cursor dummy, *tracked, **tp = &(mn).mc_txn->mt_cursors[(mn).mc_dbi]; \
	if ((mn).mc_flags & CursorFlags::Sub) { \
		dummy.mc_flags = static_cast<unsigned>(CursorFlags::Initialized); \
		dummy.mc_xcursor = (fds::internal::FDS_xcursor *)&(mn);	\
		tracked = &dummy; \
	} else { \
		tracked = &(mn); \
	} \
	tracked->mc_next = *tp; \
	*tp = tracked; \
	{ (act); } \
	*tp = tracked->mc_next; \
} while (0)

// After:
#define WITH_CURSOR_TRACKING(mn, act) do { \
	FDS_cursor dummy, *tracked, **tp = &(mn).mc_txn->mt_cursors[(mn).mc_dbi]; \
	if ((mn).mc_flags & fds::internal::CursorFlags::Sub) { \
		dummy.mc_flags = static_cast<unsigned>(fds::internal::CursorFlags::Initialized); \
		dummy.mc_xcursor = (fds::internal::FDS_xcursor *)&(mn);	\
		tracked = &dummy; \
	} else { \
		tracked = &(mn); \
	} \
	tracked->mc_next = *tp; \
	*tp = tracked; \
	{ (act); } \
	*tp = tracked->mc_next; \
} while (0)
```

#### Change 1.3: Update FDS_CURSOR_UNREF macro (lines 223-230)
```cpp
// Before:
#ifdef FDS_VL32
#define FDS_CURSOR_UNREF(mc, force) \
	(((force) || ((mc)->mc_flags & CursorFlags::Initialized)) \
	 ? cursor_unref(mc) \
	 : (void)0)
#else
#define FDS_CURSOR_UNREF(mc, force) ((void)0)
#endif /* FDS_VL32 */

// After:
#ifdef FDS_VL32
#define FDS_CURSOR_UNREF(mc, force) \
	(((force) || ((mc)->mc_flags & fds::internal::CursorFlags::Initialized)) \
	 ? fds::internal::cursor_unref(mc) \
	 : (void)0)
#else
#define FDS_CURSOR_UNREF(mc, force) ((void)0)
#endif /* FDS_VL32 */
```

### Step 2: Update xcursor.h Macro

**File:** `C:/UnitySrc/fds2/src/xcursor.h`

#### Change 2.1: Update XCURSOR_INITED macro (line 66)
```cpp
// Before:
#define XCURSOR_INITED(mc) \
	((mc)->mc_xcursor && ((mc)->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized))

// After:
#define XCURSOR_INITED(mc) \
	((mc)->mc_xcursor && ((mc)->mc_xcursor->mx_cursor.mc_flags & fds::internal::CursorFlags::Initialized))
```

### Step 3: Update internal.h Macro

**File:** `C:/UnitySrc/fds2/src/internal.h`

#### Change 3.1: Update DDBI macro (line 431)
```cpp
// Before:
#define DDBI(mc) \
	(((mc)->mc_flags & CursorFlags::Sub) ? -(int)(mc)->mc_dbi : (int)(mc)->mc_dbi)

// After:
#define DDBI(mc) \
	(((mc)->mc_flags & fds::internal::CursorFlags::Sub) ? -(int)(mc)->mc_dbi : (int)(mc)->mc_dbi)
```

### Step 4: Verify No Other Changes Needed

The following files already use `CursorFlags` correctly:

**Files using `CursorFlags` inside `namespace fds::internal {}` blocks (no changes needed):**
- btree.cpp - All usages are inside namespace block
- cursor.cpp - Internal functions are inside namespace blocks
- page.cpp - All usages are inside namespace block
- node.cpp - All usages are inside namespace block
- freelist.cpp - All usages are inside namespace block
- dbi.cpp - Has `using namespace fds::internal;` directive

**Files using fully qualified `fds::internal::CursorFlags` (no changes needed):**
- cursor.cpp - Global scope public API functions already use full qualification
- copy.cpp - Has `using namespace fds::internal;` directive

---

## Order of Operations

1. **Edit cursor.h**:
   - Remove line 140 (`using fds::internal::CursorFlags;`)
   - Update `WITH_CURSOR_TRACKING` macro to use `fds::internal::CursorFlags`
   - Update `FDS_CURSOR_UNREF` macro to use `fds::internal::CursorFlags` and `fds::internal::cursor_unref`

2. **Edit xcursor.h**:
   - Update `XCURSOR_INITED` macro to use `fds::internal::CursorFlags`

3. **Edit internal.h**:
   - Update `DDBI` macro to use `fds::internal::CursorFlags`

4. **Build and test**:
   - Compile to verify no errors
   - Run tests to verify functionality

---

## Edge Cases and Considerations

### 1. Macro Expansion Contexts

The macros `WITH_CURSOR_TRACKING`, `FDS_CURSOR_UNREF`, `XCURSOR_INITED`, and `DDBI` can be invoked from:
- Inside `namespace fds::internal {}` blocks (would work either way)
- Outside namespace blocks (requires `fds::internal::` prefix)

Using fully qualified names ensures they work in **all contexts**.

### 2. cursor_unref Function

The `FDS_CURSOR_UNREF` macro calls `cursor_unref()`. Since this function is declared in `namespace fds::internal`, the macro must use `fds::internal::cursor_unref()` to work correctly in global scope.

### 3. No Changes to .cpp Files

Since:
- Internal functions are already inside namespace blocks
- Public API functions already use `fds::internal::` prefixes
- Files that use `using namespace fds::internal;` will continue to work

No changes are needed to .cpp files.

### 4. Backward Compatibility Comment

The line 139 comment `// Bring CursorFlags into global scope for backward compatibility` should also be removed when removing the using declaration.

---

## Verification Checklist

After making changes:

- [ ] `using fds::internal::CursorFlags;` removed from cursor.h
- [ ] Comment on line 139 about backward compatibility removed
- [ ] `WITH_CURSOR_TRACKING` macro uses `fds::internal::CursorFlags`
- [ ] `FDS_CURSOR_UNREF` macro uses `fds::internal::CursorFlags` and `fds::internal::cursor_unref`
- [ ] `XCURSOR_INITED` macro uses `fds::internal::CursorFlags`
- [ ] `DDBI` macro uses `fds::internal::CursorFlags`
- [ ] Code compiles without errors
- [ ] All tests pass

---

## Summary of Changes

| File | Line(s) | Change |
|------|---------|--------|
| cursor.h | 139-140 | Remove using declaration and comment |
| cursor.h | 146-147 | Add `fds::internal::` prefix to CursorFlags in macro |
| cursor.h | 225-226 | Add `fds::internal::` prefix to CursorFlags and cursor_unref in macro |
| xcursor.h | 66 | Add `fds::internal::` prefix to CursorFlags in macro |
| internal.h | 431 | Add `fds::internal::` prefix to CursorFlags in macro |

**Total: 4 files, 5 locations**

---

## Note on Original Estimate

The original task description mentioned "~13 using declarations" but the actual count is **1**. The cursor functions are declared within namespace blocks, not exposed via using declarations. This significantly reduces the scope of changes needed.
