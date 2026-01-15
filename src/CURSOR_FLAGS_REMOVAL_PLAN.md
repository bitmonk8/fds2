# Detailed Implementation Plan: Remove CursorFlags Macros

## Executive Summary

This document details the complete plan for removing the C macro shims for CursorFlags (C_INITIALIZED, C_EOF, C_SUB, C_DEL, C_UNTRACK, C_WRITEMAP, C_ORIG_RDONLY) from cursor.h and updating all usages across the codebase to use `CursorFlags` enum class values directly.

---

## Current State Analysis

### Macro Definitions (cursor.h lines 104-110)
```cpp
#define C_INITIALIZED   static_cast<unsigned>(CursorFlags::Initialized)
#define C_EOF           static_cast<unsigned>(CursorFlags::Eof)
#define C_SUB           static_cast<unsigned>(CursorFlags::Sub)
#define C_DEL           static_cast<unsigned>(CursorFlags::Del)
#define C_UNTRACK       static_cast<unsigned>(CursorFlags::Untrack)
#define C_WRITEMAP      static_cast<unsigned>(CursorFlags::WriteMap)
#define C_ORIG_RDONLY   static_cast<unsigned>(CursorFlags::OrigRdOnly)
```

### Flag Storage Field (cursor.h line 163)
```cpp
unsigned int    mc_flags;   /**< @ref mdb_cursor */
```

### Key Insight
The `mc_flags` field is `unsigned int`, NOT `CursorFlags`. The existing bitwise operators in cursor.h only work for `CursorFlags` with `CursorFlags`. To enable direct enum usage with `unsigned int`, we need **mixed-type operators**.

---

## Implementation Strategy

### Phase 1: Add Mixed-Type Operators to cursor.h

Add these operator overloads to enable `unsigned int` operations with `CursorFlags`:

```cpp
// Mixed operators for unsigned int and CursorFlags
// These enable using CursorFlags enum values with unsigned int flag fields

/** Bitwise AND: unsigned & CursorFlags -> unsigned */
constexpr unsigned operator&(unsigned a, CursorFlags b) noexcept {
    return a & static_cast<unsigned>(b);
}

/** Bitwise AND: CursorFlags & unsigned -> unsigned */
constexpr unsigned operator&(CursorFlags a, unsigned b) noexcept {
    return static_cast<unsigned>(a) & b;
}

/** Bitwise OR: unsigned | CursorFlags -> unsigned */
constexpr unsigned operator|(unsigned a, CursorFlags b) noexcept {
    return a | static_cast<unsigned>(b);
}

/** Bitwise OR: CursorFlags | unsigned -> unsigned */
constexpr unsigned operator|(CursorFlags a, unsigned b) noexcept {
    return static_cast<unsigned>(a) | b;
}

/** Bitwise XOR: unsigned ^ CursorFlags -> unsigned */
constexpr unsigned operator^(unsigned a, CursorFlags b) noexcept {
    return a ^ static_cast<unsigned>(b);
}

/** Bitwise XOR: CursorFlags ^ unsigned -> unsigned */
constexpr unsigned operator^(CursorFlags a, unsigned b) noexcept {
    return static_cast<unsigned>(a) ^ b;
}

/** Bitwise OR-assign: unsigned |= CursorFlags */
constexpr unsigned& operator|=(unsigned& a, CursorFlags b) noexcept {
    return a = a | static_cast<unsigned>(b);
}

/** Bitwise AND-assign: unsigned &= CursorFlags */
constexpr unsigned& operator&=(unsigned& a, CursorFlags b) noexcept {
    return a = a & static_cast<unsigned>(b);
}

/** Bitwise XOR-assign: unsigned ^= CursorFlags */
constexpr unsigned& operator^=(unsigned& a, CursorFlags b) noexcept {
    return a = a ^ static_cast<unsigned>(b);
}
```

### Phase 2: Update All Usages by File

---

## File-by-File Change Specification

### 1. src/cursor.h

**Location:** Lines 104-110
**Action:** DELETE the macro definitions block

```cpp
// DELETE THESE LINES:
#define C_INITIALIZED   static_cast<unsigned>(CursorFlags::Initialized)
#define C_EOF           static_cast<unsigned>(CursorFlags::Eof)
#define C_SUB           static_cast<unsigned>(CursorFlags::Sub)
#define C_DEL           static_cast<unsigned>(CursorFlags::Del)
#define C_UNTRACK       static_cast<unsigned>(CursorFlags::Untrack)
#define C_WRITEMAP      static_cast<unsigned>(CursorFlags::WriteMap)
#define C_ORIG_RDONLY   static_cast<unsigned>(CursorFlags::OrigRdOnly)
```

**Location:** Lines 116-117 (WITH_CURSOR_TRACKING macro)
**Action:** Update macro body

```cpp
// BEFORE:
if ((mn).mc_flags & C_SUB) { \
    dummy.mc_flags =  C_INITIALIZED; \

// AFTER:
if ((mn).mc_flags & CursorFlags::Sub) { \
    dummy.mc_flags = static_cast<unsigned>(CursorFlags::Initialized); \
```

**Location:** Line 195 (FDS_CURSOR_UNREF macro)
**Action:** Update macro body

```cpp
// BEFORE:
(((force) || ((mc)->mc_flags & C_INITIALIZED)) \

// AFTER:
(((force) || ((mc)->mc_flags & CursorFlags::Initialized)) \
```

**Location:** Lines 5-6, 48-49 (comments)
**Action:** Update documentation comments to reference enum values instead of macro names

---

### 2. src/xcursor.h

**Location:** Line 27
**Action:** Update include comment
```cpp
// BEFORE:
#include "cursor.h"    /* For FDS_cursor, CursorFlags, C_INITIALIZED */

// AFTER:
#include "cursor.h"    /* For FDS_cursor, CursorFlags */
```

**Location:** Line 66 (XCURSOR_INITED macro)
**Action:** Update macro
```cpp
// BEFORE:
((mc)->mc_xcursor && ((mc)->mc_xcursor->mx_cursor.mc_flags & C_INITIALIZED))

// AFTER:
((mc)->mc_xcursor && ((mc)->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized))
```

---

### 3. src/internal.h

**Location:** Line 431 (DDBI macro)
**Action:** Update macro
```cpp
// BEFORE:
(((mc)->mc_flags & C_SUB) ? -(int)(mc)->mc_dbi : (int)(mc)->mc_dbi)

// AFTER:
(((mc)->mc_flags & CursorFlags::Sub) ? -(int)(mc)->mc_dbi : (int)(mc)->mc_dbi)
```

---

### 4. src/cursor.cpp (67 changes)

| Line | Before | After |
|------|--------|-------|
| 97 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 120 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 205 | `mc->mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 223 | `if ((mc->mc_flags & C_DEL && op == FDS_NEXT_DUP))` | `if ((mc->mc_flags & CursorFlags::Del) && op == FDS_NEXT_DUP)` |
| 226 | `if (!(mc->mc_flags & C_INITIALIZED))` | `if (!(mc->mc_flags & CursorFlags::Initialized))` |
| 231 | `if (mc->mc_flags & C_EOF)` | `if (mc->mc_flags & CursorFlags::Eof)` |
| 234 | `mc->mc_flags ^= C_EOF;` | `mc->mc_flags ^= CursorFlags::Eof;` |
| 252 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 260 | `if (mc->mc_flags & C_DEL)` | `if (mc->mc_flags & CursorFlags::Del)` |
| 261 | `mc->mc_flags ^= C_DEL;` | `mc->mc_flags ^= CursorFlags::Del;` |
| 269 | `mc->mc_flags \|= C_EOF;` | `mc->mc_flags \|= CursorFlags::Eof;` |
| 312 | `if (!(mc->mc_flags & C_INITIALIZED))` | `if (!(mc->mc_flags & CursorFlags::Initialized))` |
| 330 | `mc->mc_flags &= ~C_EOF;` | `mc->mc_flags &= ~CursorFlags::Eof;` |
| 339 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 348 | `mc->mc_flags &= ~(C_EOF\|C_DEL);` | `mc->mc_flags &= ~(CursorFlags::Eof \| CursorFlags::Del);` |
| 408 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 413 | `if (mc->mc_flags & C_INITIALIZED)` | `if (mc->mc_flags & CursorFlags::Initialized)` |
| 475 | `mc->mc_flags &= ~C_EOF;` | `mc->mc_flags &= ~CursorFlags::Eof;` |
| 523 | `mc->mc_flags \|= C_EOF;` | `mc->mc_flags \|= CursorFlags::Eof;` |
| 532 | `mc->mc_flags \|= C_INITIALIZED;` | `mc->mc_flags \|= CursorFlags::Initialized;` |
| 533 | `mc->mc_flags &= ~C_EOF;` | `mc->mc_flags &= ~CursorFlags::Eof;` |
| 572 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 595 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 598 | `if (!(mc->mc_flags & C_INITIALIZED) \|\| mc->mc_top)` | `if (!(mc->mc_flags & CursorFlags::Initialized) \|\| mc->mc_top)` |
| 606 | `mc->mc_flags \|= C_INITIALIZED;` | `mc->mc_flags \|= CursorFlags::Initialized;` |
| 607 | `mc->mc_flags &= ~C_EOF;` | `mc->mc_flags &= ~CursorFlags::Eof;` |
| 643 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 646 | `if (!(mc->mc_flags & C_INITIALIZED) \|\| mc->mc_top)` | `if (!(mc->mc_flags & CursorFlags::Initialized) \|\| mc->mc_top)` |
| 654 | `mc->mc_flags \|= C_INITIALIZED\|C_EOF;` | `mc->mc_flags \|= CursorFlags::Initialized \| CursorFlags::Eof;` |
| 705 | `if (!(mc->mc_flags & C_INITIALIZED))` | `if (!(mc->mc_flags & CursorFlags::Initialized))` |
| 754 | `!(mc->mc_flags & C_INITIALIZED)` | `!(mc->mc_flags & CursorFlags::Initialized)` |
| 763 | `!(mc->mc_xcursor->mx_cursor.mc_flags & C_INITIALIZED)` | `!(mc->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized)` |
| 764 | `(mc->mc_xcursor->mx_cursor.mc_flags & C_EOF)` | `(mc->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Eof)` |
| 778 | `if (mc->mc_xcursor->mx_cursor.mc_flags & C_INITIALIZED)` | `if (mc->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized)` |
| 800 | `if (!(mc->mc_flags & C_INITIALIZED))` | `if (!(mc->mc_flags & CursorFlags::Initialized))` |
| 806 | `if (mx->mc_flags & C_INITIALIZED)` | `if (mx->mc_flags & CursorFlags::Initialized)` |
| 831 | `!(mc->mc_flags & C_INITIALIZED)` | `!(mc->mc_flags & CursorFlags::Initialized)` |
| 853 | `!(mc->mc_xcursor->mx_cursor.mc_flags & C_INITIALIZED)` | `!(mc->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized)` |
| 871 | `if (mc->mc_flags & C_DEL)` | `if (mc->mc_flags & CursorFlags::Del)` |
| 872 | `mc->mc_flags ^= C_DEL;` | `mc->mc_flags ^= CursorFlags::Del;` |
| 844 | `mc->mc_flags &= ~C_EOF;` | `mc->mc_flags &= ~CursorFlags::Eof;` |
| 979 | `if (!(mc->mc_flags & C_INITIALIZED))` | `if (!(mc->mc_flags & CursorFlags::Initialized))` |
| 986 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 1016 | `if (mc->mc_flags & C_DEL)` | `if (mc->mc_flags & CursorFlags::Del)` |
| 1017 | `mc->mc_flags ^= C_DEL;` | `mc->mc_flags ^= CursorFlags::Del;` |
| 1045 | `mc->mc_flags \|= C_INITIALIZED;` | `mc->mc_flags \|= CursorFlags::Initialized;` |
| 1315 | `else if (!(mc->mc_flags & C_SUB))` | `else if (!(mc->mc_flags & CursorFlags::Sub))` |
| 1351 | `if (mc->mc_flags & C_SUB)` | `if (mc->mc_flags & CursorFlags::Sub)` |
| 1404 | `if (!(m2->mc_flags & C_INITIALIZED)) continue;` | `if (!(m2->mc_flags & CursorFlags::Initialized)) continue;` |
| 1434 | `mc->mc_flags \|= C_INITIALIZED;` | `mc->mc_flags \|= CursorFlags::Initialized;` |
| 1490 | `if (!(mc->mc_flags & C_INITIALIZED))` | `if (!(mc->mc_flags & CursorFlags::Initialized))` |
| 1516 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~C_INITIALIZED;` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~CursorFlags::Initialized;` |
| 1538 | `if (!(m2->mc_flags & C_INITIALIZED)) continue;` | `if (!(m2->mc_flags & CursorFlags::Initialized)) continue;` |
| 1547 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~C_INITIALIZED;` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~CursorFlags::Initialized;` |
| 1617 | `(mc->mc_flags & C_SUB)` | `(mc->mc_flags & CursorFlags::Sub)` |
| 1618 | `!(m2->mc_flags & m3->mc_flags & C_INITIALIZED)` | `!(m2->mc_flags & m3->mc_flags & CursorFlags::Initialized)` |
| 1624 | `m3->mc_flags \|= C_DEL;` | `m3->mc_flags \|= CursorFlags::Del;` |
| 1627 | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_xcursor->mx_cursor.mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 1648 | `mc->mc_flags \|= C_EOF;` | `mc->mc_flags \|= CursorFlags::Eof;` |
| 1657 | `(mc->mc_flags & C_SUB)` | `(mc->mc_flags & CursorFlags::Sub)` |
| 1658 | `!(m2->mc_flags & m3->mc_flags & C_INITIALIZED)` | `!(m2->mc_flags & m3->mc_flags & CursorFlags::Initialized)` |
| 1668 | `m3->mc_flags \|= C_EOF;` | `m3->mc_flags \|= CursorFlags::Eof;` |
| 1677 | `!(m3->mc_flags & C_EOF)` | `!(m3->mc_flags & CursorFlags::Eof)` |
| 1686 | `if (m3->mc_xcursor->mx_cursor.mc_flags & C_INITIALIZED)` | `if (m3->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized)` |
| 1698 | `m3->mc_xcursor->mx_cursor.mc_flags \|= C_DEL;` | `m3->mc_xcursor->mx_cursor.mc_flags \|= CursorFlags::Del;` |
| 1703 | `mc->mc_flags \|= C_DEL;` | `mc->mc_flags \|= CursorFlags::Del;` |
| 1730 | `mc->mc_flags = txn->mt_flags & (C_ORIG_RDONLY\|C_WRITEMAP);` | `mc->mc_flags = txn->mt_flags & (CursorFlags::OrigRdOnly \| CursorFlags::WriteMap);` |
| 1771 | `mc->mc_flags \|= C_UNTRACK;` | `mc->mc_flags \|= CursorFlags::Untrack;` |
| 1792 | `if ((mc->mc_flags & C_UNTRACK) \|\| txn->mt_cursors)` | `if ((mc->mc_flags & CursorFlags::Untrack) \|\| txn->mt_cursors)` |
| 1818 | `if (!(mc->mc_flags & C_INITIALIZED))` | `if (!(mc->mc_flags & CursorFlags::Initialized))` |
| 1824 | `if (mc->mc_flags & C_EOF)` | `if (mc->mc_flags & CursorFlags::Eof)` |
| 1827 | `mc->mc_flags ^= C_EOF;` | `mc->mc_flags ^= CursorFlags::Eof;` |
| 1834 | `!(mc->mc_xcursor->mx_cursor.mc_flags & C_INITIALIZED)` | `!(mc->mc_xcursor->mx_cursor.mc_flags & CursorFlags::Initialized)` |
| 1857 | `if ((mc->mc_flags & C_UNTRACK) && mc->mc_txn->mt_cursors)` | `if ((mc->mc_flags & CursorFlags::Untrack) && mc->mc_txn->mt_cursors)` |
| 1895 | `!(mc->mc_flags & C_INITIALIZED)` | `!(mc->mc_flags & CursorFlags::Initialized)` |

---

### 5. src/btree.cpp (10 changes)

| Line | Before | After |
|------|--------|-------|
| 168 | `if (csrc->mc_flags & C_SUB)` | `if (csrc->mc_flags & CursorFlags::Sub)` |
| 245 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 251 | `if (mc->mc_flags & C_SUB)` | `if (mc->mc_flags & CursorFlags::Sub)` |
| 255 | `if (!(m3->mc_flags & C_INITIALIZED) \|\| ...)` | `if (!(m3->mc_flags & CursorFlags::Initialized) \|\| ...)` |
| 260 | `m3->mc_flags &= ~C_INITIALIZED;` | `m3->mc_flags &= ~CursorFlags::Initialized;` |
| 286 | `if (mc->mc_flags & C_SUB)` | `if (mc->mc_flags & CursorFlags::Sub)` |
| 291 | `if (!(m3->mc_flags & C_INITIALIZED))` | `if (!(m3->mc_flags & CursorFlags::Initialized))` |
| 378 | `mc->mc_flags &= ~C_EOF;` | `mc->mc_flags &= ~CursorFlags::Eof;` |
| 774 | `if (mc->mc_flags & C_SUB)` | `if (mc->mc_flags & CursorFlags::Sub)` |
| 780 | `if (!(m2->mc_flags & m3->mc_flags & C_INITIALIZED))` | `if (!(m2->mc_flags & m3->mc_flags & CursorFlags::Initialized))` |

---

### 6. src/dbi.cpp (8 changes)

| Line | Before | After |
|------|--------|-------|
| 343 | `if ((mc->mc_flags & C_SUB) \|\|` | `if ((mc->mc_flags & CursorFlags::Sub) \|\|` |
| 373 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 381 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 392 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 403 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 421 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 446 | `mc->mc_flags &= ~C_INITIALIZED;` | `mc->mc_flags &= ~CursorFlags::Initialized;` |
| 479 | `m2->mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `m2->mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |

---

### 7. src/page.cpp (9 changes)

| Line | Before | After |
|------|--------|-------|
| 168 | `mc->mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 217 | `if (mc->mc_flags & C_INITIALIZED)` | `if (mc->mc_flags & CursorFlags::Initialized)` |
| 229 | `if (!(mx && (mx->mx_cursor.mc_flags & C_INITIALIZED)))` | `if (!(mx && (mx->mx_cursor.mc_flags & CursorFlags::Initialized)))` |
| 309 | `if (m0->mc_flags & C_SUB)` | `if (m0->mc_flags & CursorFlags::Sub)` |
| 575 | `mc->mc_flags &= ~(C_INITIALIZED\|C_EOF);` | `mc->mc_flags &= ~(CursorFlags::Initialized \| CursorFlags::Eof);` |
| 604 | `if (mc->mc_flags & C_SUB)` | `if (mc->mc_flags & CursorFlags::Sub)` |
| 892 | `if (!(mc->mc_flags & (C_ORIG_RDONLY\|C_WRITEMAP)))` | `if (!(mc->mc_flags & (CursorFlags::OrigRdOnly \| CursorFlags::WriteMap)))` |
| 1034 | `if (mc->mc_flags & C_INITIALIZED)` | `if (mc->mc_flags & CursorFlags::Initialized)` |
| 1091 | `mc->mc_flags \|= C_INITIALIZED;` | `mc->mc_flags \|= CursorFlags::Initialized;` |
| 1092 | `mc->mc_flags &= ~C_EOF;` | `mc->mc_flags &= ~CursorFlags::Eof;` |

---

### 8. src/node.cpp (4 changes)

| Line | Before | After |
|------|--------|-------|
| 693 | `if (csrc->mc_flags & C_SUB)` | `if (csrc->mc_flags & CursorFlags::Sub)` |
| 697 | `if (!(m3->mc_flags & C_INITIALIZED) \|\| ...)` | `if (!(m3->mc_flags & CursorFlags::Initialized) \|\| ...)` |
| 719 | `if (csrc->mc_flags & C_SUB)` | `if (csrc->mc_flags & CursorFlags::Sub)` |
| 724 | `if (!(m3->mc_flags & C_INITIALIZED) \|\| ...)` | `if (!(m3->mc_flags & CursorFlags::Initialized) \|\| ...)` |

---

### 9. src/core.cpp (6 changes)

| Line | Before | After |
|------|--------|-------|
| 646 | `mx->mx_cursor.mc_flags = C_SUB \| (mc->mc_flags & (C_ORIG_RDONLY\|C_WRITEMAP));` | `mx->mx_cursor.mc_flags = static_cast<unsigned>(CursorFlags::Sub) \| (mc->mc_flags & (CursorFlags::OrigRdOnly \| CursorFlags::WriteMap));` |
| 673 | `mx->mx_cursor.mc_flags &= C_SUB\|C_ORIG_RDONLY\|C_WRITEMAP;` | `mx->mx_cursor.mc_flags &= CursorFlags::Sub \| CursorFlags::OrigRdOnly \| CursorFlags::WriteMap;` |
| 691 | `mx->mx_cursor.mc_flags \|= C_INITIALIZED;` | `mx->mx_cursor.mc_flags \|= CursorFlags::Initialized;` |
| 732 | `mx->mx_cursor.mc_flags \|= C_INITIALIZED;` | `mx->mx_cursor.mc_flags \|= CursorFlags::Initialized;` |
| 738 | `else if (!(mx->mx_cursor.mc_flags & C_INITIALIZED))` | `else if (!(mx->mx_cursor.mc_flags & CursorFlags::Initialized))` |

---

### 10. src/copy.cpp (1 change)

| Line | Before | After |
|------|--------|-------|
| 210 | `mc.mc_flags = my->mc_txn->mt_flags & (C_ORIG_RDONLY\|C_WRITEMAP);` | `mc.mc_flags = my->mc_txn->mt_flags & (CursorFlags::OrigRdOnly \| CursorFlags::WriteMap);` |

---

### 11. src/freelist.cpp (1 change)

| Line | Before | After |
|------|--------|-------|
| 165 | `m2.mc_flags \|= C_ORIG_RDONLY;` | `m2.mc_flags \|= CursorFlags::OrigRdOnly;` |

---

## Special Cases Requiring Attention

### Case 1: Assignment to mc_flags (cursor.h line 117, core.cpp line 646)
When assigning a single flag to `mc_flags`, use `static_cast<unsigned>()`:
```cpp
// BEFORE:
dummy.mc_flags = C_INITIALIZED;

// AFTER:
dummy.mc_flags = static_cast<unsigned>(CursorFlags::Initialized);
```

### Case 2: Multi-Flag AND Mask (core.cpp line 673)
For AND operations used as a mask to preserve specific flags:
```cpp
// BEFORE:
mx->mx_cursor.mc_flags &= C_SUB|C_ORIG_RDONLY|C_WRITEMAP;

// AFTER (Option A - using mixed operators):
mx->mx_cursor.mc_flags &= CursorFlags::Sub | CursorFlags::OrigRdOnly | CursorFlags::WriteMap;

// Note: CursorFlags | CursorFlags returns CursorFlags, then unsigned &= CursorFlags works
```

### Case 3: Chained AND Operations (cursor.cpp lines 1618, 1658, btree.cpp line 780)
Pattern: `m2->mc_flags & m3->mc_flags & C_INITIALIZED`
```cpp
// BEFORE:
if (!(m2->mc_flags & m3->mc_flags & C_INITIALIZED))

// AFTER:
if (!(m2->mc_flags & m3->mc_flags & CursorFlags::Initialized))
// Evaluation: (m2->mc_flags & m3->mc_flags) -> unsigned, then unsigned & CursorFlags -> unsigned
```

### Case 4: Cross-Enum Flag Extraction (cursor.cpp line 1730, copy.cpp line 210)
When extracting TxnFlags values into mc_flags:
```cpp
// BEFORE:
mc->mc_flags = txn->mt_flags & (C_ORIG_RDONLY|C_WRITEMAP);

// AFTER:
mc->mc_flags = txn->mt_flags & (CursorFlags::OrigRdOnly | CursorFlags::WriteMap);
// Note: CursorFlags::OrigRdOnly and WriteMap have same values as TxnFlags::RdOnly and WriteMap
```

---

## Implementation Order

1. **Add mixed-type operators to cursor.h** (Phase 1)
   - Insert new operator overloads after existing CursorFlags operators
   - Place before the `using` declaration for CursorFlags

2. **Update header files** (cursor.h, xcursor.h, internal.h)
   - These define macros used by other files

3. **Update source files in dependency order:**
   - core.cpp (xcursor_init functions)
   - cursor.cpp (main cursor operations)
   - btree.cpp, dbi.cpp, page.cpp, node.cpp, copy.cpp, freelist.cpp

4. **Delete macro definitions** from cursor.h (lines 104-110)

5. **Update documentation comments** referencing old macro names

6. **Build and test**

---

## Verification Checklist

- [ ] All 7 macro definitions removed from cursor.h
- [ ] Mixed-type operators added to cursor.h
- [ ] cursor.h: WITH_CURSOR_TRACKING macro updated
- [ ] cursor.h: FDS_CURSOR_UNREF macro updated
- [ ] xcursor.h: XCURSOR_INITED macro updated
- [ ] internal.h: DDBI macro updated
- [ ] cursor.cpp: All 67 usages updated
- [ ] btree.cpp: All 10 usages updated
- [ ] dbi.cpp: All 8 usages updated
- [ ] page.cpp: All 9 usages updated
- [ ] node.cpp: All 4 usages updated
- [ ] core.cpp: All 6 usages updated
- [ ] copy.cpp: 1 usage updated
- [ ] freelist.cpp: 1 usage updated
- [ ] No remaining usages of C_INITIALIZED, C_EOF, C_SUB, C_DEL, C_UNTRACK, C_WRITEMAP, C_ORIG_RDONLY
- [ ] Code compiles without errors
- [ ] All tests pass

---

## Risk Assessment

| Risk | Severity | Mitigation |
|------|----------|------------|
| Missing usage | High | Use grep to verify no macro usages remain after changes |
| Operator precedence issues | Medium | Add explicit parentheses where needed |
| Type conversion issues | Medium | Test each pattern type individually |
| Build failures | Low | Incremental changes with frequent builds |

---

## Total Change Summary

| Category | Count |
|----------|-------|
| Macros to remove | 7 |
| New operators to add | 9 |
| Header macro updates | 4 |
| Source file line changes | 106 |
| **Total usages to update** | **110** |
| Files affected | 11 |
