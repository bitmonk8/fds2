# MDB_node Module Extraction - Detailed Implementation Plan

## 1. Overview

Extract node-related code from `mdb.cpp` to create `mdb_node.h` and `mdb_node.cpp`. This module handles B-tree node operations including searching, reading, adding, deleting, shrinking, and moving nodes within pages.

## 2. Files to Create/Modify

### 2.1 New Files
- `src/mdb_node.h` - Header with node struct, flags, macros, and function declarations
- `src/mdb_node.cpp` - Implementation of node operations

### 2.2 Modified Files
- `meson.build` - Add `mdb_node.cpp` to lib_sources
- `src/mdb.cpp` - Remove extracted code, add `#include "mdb_node.h"`
- `src/mdb_page.h` - Update forward declarations (some may move to mdb_node.h)

## 3. Code to Extract from mdb.cpp

### 3.1 NodeFlags Enum and Operators (Lines 50-97)

```cpp
// Lines 50-88: NodeFlags enum class and operators
enum class NodeFlags : uint16_t {
    None    = 0x00,
    BigData = 0x01,
    SubData = 0x02,
    DupData = 0x04
};
// Plus all bitwise operators (|, &, ^, ~, |=, &=, ^=, !)

// Lines 90-96: Backward compatibility macros
#define F_BIGDATA  static_cast<uint16_t>(NodeFlags::BigData)
#define F_SUBDATA  static_cast<uint16_t>(NodeFlags::SubData)
#define F_DUPDATA  static_cast<uint16_t>(NodeFlags::DupData)
#define NODE_ADD_FLAGS (F_DUPDATA|F_SUBDATA|MDB_RESERVE|MDB_APPEND)
```

### 3.2 MDB_node Struct (Lines 99-125)

```cpp
typedef struct MDB_node {
#if BYTE_ORDER == LITTLE_ENDIAN
    unsigned short mn_lo, mn_hi;
#else
    unsigned short mn_hi, mn_lo;
#endif
    unsigned short mn_flags;
    unsigned short mn_ksize;
    char mn_data[1];
} MDB_node;
```

### 3.3 Node Macros and Inline Functions (Lines 127-230)

| Identifier | Type | Lines | Description |
|------------|------|-------|-------------|
| `NODESIZE` | macro | 128 | `offsetof(MDB_node, mn_data)` |
| `PGNO_TOPWORD` | constexpr | 131 | Bit position for 64-bit page numbers |
| `INDXSIZE()` | inline func | 136-138 | Size of branch node with key |
| `LEAFSIZE()` | inline func | 143-145 | Size of leaf node with key+data |
| `NODEPTR()` | inline func | 148-150 | Address of node i in page |
| `NODEKEY()` | inline func | 153-155 | Address of node's key |
| `NODEDATA()` | inline func | 158-160 | Address of node's data |
| `NODEPGNO()` | inline func | 163-166 | Get page number from branch node |
| `SETPGNO()` | macro | 168-170 | Set page number in branch node |
| `NODEDSZ()` | inline func | 173-175 | Get data size from leaf node |
| `SETDSZ()` | macro | 177-178 | Set data size in leaf node |
| `NODEKSZ()` | inline func | 180-182 | Get key size from node |
| `LEAF2KEY()` | inline func | 214-216 | Address of key in LEAF2 page |
| `MDB_GET_KEY()` | inline func | 219-224 | Extract key from node |
| `MDB_GET_KEY2()` | inline func | 227-230 | Extract key from node (reference version) |

**Note:** COPY_PGNO (lines 184-209) should remain in mdb_page.h or mdb_internal.h as it's also used for page operations.

### 3.4 Node Functions to Extract

| Function | Lines | Visibility | Description |
|----------|-------|------------|-------------|
| `mdb_node_search` | 4940-5028 | public | Binary search for key in page |
| `mdb_node_read` | 5533-5561 | public | Read data from node (handles overflow) |
| `mdb_leaf_size` | 7044-7055 | internal | Calculate leaf node size |
| `mdb_branch_size` | 7068-7080 | internal | Calculate branch node size |
| `mdb_node_add` | 7099-7218 | internal | Add node to page |
| `mdb_node_del` | 7226-7275 | internal | Delete node from page |
| `mdb_node_shrink` | 7282-7320 | internal | Compact page after subpage deletion |
| `mdb_update_key` | 7592-7658 | internal | Update branch node key |
| `mdb_node_move` | 7682-7900 | internal | Move node between pages |

### 3.5 Supporting Code to Extract

**WITH_CURSOR_TRACKING macro (Lines 7664-7677):**
```cpp
#define WITH_CURSOR_TRACKING(mn, act) do { \
    MDB_cursor dummy, *tracked, **tp = &(mn).mc_txn->mt_cursors[(mn).mc_dbi]; \
    if ((mn).mc_flags & C_SUB) { \
        dummy.mc_flags = C_INITIALIZED; \
        dummy.mc_xcursor = (MDB_xcursor *)&(mn); \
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

## 4. Dependencies

### 4.1 Headers Required by mdb_node.h
```cpp
#include "mdb_internal.h"  // Forward declarations, basic types
#include "mdb_page.h"      // MDB_page, PageFlags, page macros
```

### 4.2 Headers Required by mdb_node.cpp
```cpp
#include "mdb_node.h"
#include "mdb_util.h"      // mdb_cmp_*, mdb_cassert
```

### 4.3 External Functions Called by Node Functions

| Function | Defined In | Used By |
|----------|------------|---------|
| `mdb_page_get` | mdb_page.cpp | mdb_node_read |
| `mdb_page_new` | mdb_page.cpp | mdb_node_add |
| `mdb_page_touch` | mdb_page.cpp | mdb_node_move |
| `mdb_page_split` | mdb_btree.cpp | mdb_update_key |
| `mdb_page_search_lowest` | mdb_page.cpp | mdb_node_move |
| `mdb_cmp_cint` | mdb_util.cpp | mdb_node_search |
| `mdb_cmp_long` | mdb_util.cpp | mdb_node_search |
| `mdb_cmp_int` | mdb_util.cpp | mdb_node_search |
| `mdb_cursor_copy` | mdb.cpp | mdb_node_move |

### 4.4 Macros/Constants Required (from other modules)

From `mdb_page.h`:
- `PAGEHDRSZ`, `PAGEBASE`
- `MP_PTRS`, `MP_LOWER`, `MP_UPPER`, `MP_FLAGS`, `MP_PGNO`
- `NUMKEYS`, `SIZELEFT`
- `IS_LEAF`, `IS_LEAF2`, `IS_BRANCH`, `IS_SUBP`, `IS_OVERFLOW`
- `METADATA`, `OVPAGES`
- `COPY_PGNO`
- `MDB_PAGE_UNREF`
- `P_OVERFLOW`

From `mdb_internal.h`:
- `pgno_t`, `indx_t`, `txnid_t`
- `EVEN`
- `F_ISSET`
- Debug macros: `DPRINTF`, `DKEY`, `DKBUF`, etc.

From `mdb.cpp` (need to declare/expose):
- `mdb_dbg_pgno` (debug only)
- `MC_OVPG`, `MC_SET_OVPG`
- `C_SUB`, `C_INITIALIZED`, `C_ORIG_RDONLY`, `C_WRITEMAP`
- `XCURSOR_REFRESH`
- `MDB_TXN_ERROR`

## 5. Implementation Steps

### Step 1: Create mdb_node.h

```cpp
/** @file mdb_node.h
 *  @brief LMDB Node Structures and Operations
 */
#pragma once

#include "mdb_internal.h"
#include "mdb_page.h"

/*============================================================================
 * Node Flags
 *============================================================================*/

/** @defgroup mdb_node Node Flags
 *  Flags for node headers.
 *  @{
 */
enum class NodeFlags : uint16_t { ... };
// Bitwise operators
// Backward compatibility macros (F_BIGDATA, F_SUBDATA, F_DUPDATA)
#define NODE_ADD_FLAGS (F_DUPDATA|F_SUBDATA|MDB_RESERVE|MDB_APPEND)
/** @} */

/*============================================================================
 * Node Structure
 *============================================================================*/

typedef struct MDB_node { ... } MDB_node;

/*============================================================================
 * Node Accessor Macros and Inline Functions
 *============================================================================*/

#define NODESIZE offsetof(MDB_node, mn_data)
constexpr int PGNO_TOPWORD = ...;

inline size_t INDXSIZE(const MDB_val* k) noexcept;
inline size_t LEAFSIZE(const MDB_val* k, const MDB_val* d) noexcept;
inline MDB_node* NODEPTR(const MDB_page* p, unsigned i) noexcept;
inline void* NODEKEY(const MDB_node* node) noexcept;
inline void* NODEDATA(const MDB_node* node) noexcept;
inline pgno_t NODEPGNO(const MDB_node* node) noexcept;
#define SETPGNO(node,pgno) ...
inline unsigned NODEDSZ(const MDB_node* node) noexcept;
#define SETDSZ(node,size) ...
inline unsigned short NODEKSZ(const MDB_node* node) noexcept;
inline char* LEAF2KEY(const MDB_page* p, size_t i, size_t ks) noexcept;
inline void MDB_GET_KEY(const MDB_node* node, MDB_val* keyptr) noexcept;
inline void MDB_GET_KEY2(const MDB_node* node, MDB_val& key) noexcept;

/*============================================================================
 * Node Function Declarations
 *============================================================================*/

// Node search functions
MDB_node *mdb_node_search(MDB_cursor *mc, MDB_val *key, int *exactp);
int mdb_node_read(MDB_cursor *mc, MDB_node *leaf, MDB_val *data);

// Node size calculation
size_t mdb_leaf_size(MDB_env *env, MDB_val *key, MDB_val *data);
size_t mdb_branch_size(MDB_env *env, MDB_val *key);

// Node manipulation
int mdb_node_add(MDB_cursor *mc, indx_t indx, MDB_val *key, MDB_val *data,
                 pgno_t pgno, unsigned int flags);
void mdb_node_del(MDB_cursor *mc, int ksize);
void mdb_node_shrink(MDB_page *mp, indx_t indx);
int mdb_node_move(MDB_cursor *csrc, MDB_cursor *cdst, int fromleft);
int mdb_update_key(MDB_cursor *mc, MDB_val *key);
```

### Step 2: Create mdb_node.cpp

```cpp
/** @file mdb_node.cpp
 *  @brief LMDB Node Operations Implementation
 */

#include "mdb_node.h"
#include "mdb_util.h"

// Forward declarations for external functions
int mdb_page_get(MDB_cursor *mc, pgno_t pgno, MDB_page **mp, int *lvl);
int mdb_page_new(MDB_cursor *mc, uint32_t flags, int num, MDB_page **mp);
int mdb_page_touch(MDB_cursor *mc);
int mdb_page_split(MDB_cursor *mc, MDB_val *newkey, MDB_val *newdata,
                   pgno_t newpgno, unsigned int nflags);
int mdb_page_search_lowest(MDB_cursor *mc);
void mdb_cursor_copy(const MDB_cursor *csrc, MDB_cursor *cdst);

// WITH_CURSOR_TRACKING macro

// Implementation of all node functions
// - mdb_node_search
// - mdb_node_read
// - mdb_leaf_size
// - mdb_branch_size
// - mdb_node_add
// - mdb_node_del
// - mdb_node_shrink
// - mdb_update_key
// - mdb_node_move
```

### Step 3: Update meson.build

```meson
lib_sources = files(
  src_dir / 'mdb_platform.cpp',
  src_dir / 'mdb_util.cpp',
  src_dir / 'mdb_lock.cpp',
  src_dir / 'mdb_meta.cpp',
  src_dir / 'mdb_freelist.cpp',
  src_dir / 'mdb_page.cpp',
  src_dir / 'mdb_node.cpp',    # ADD THIS LINE
  src_dir / 'mdb.cpp',
  src_dir / 'midl.cpp',
)
```

### Step 4: Update mdb_page.h

Remove or update forward declarations for node functions that are now declared in mdb_node.h:
- Line 290-291: `mdb_node_search` and `mdb_node_read` declarations should move to or be included from mdb_node.h

### Step 5: Update mdb.cpp

1. Add include at top:
   ```cpp
   #include "mdb_node.h"
   ```

2. Remove the following code sections:
   - Lines 50-97: NodeFlags enum, operators, and macros (move to mdb_node.h)
   - Lines 99-125: MDB_node struct (move to mdb_node.h)
   - Lines 127-230: Node macros and inline functions (move to mdb_node.h)
   - Lines 743-751: Static function declarations for node functions
   - Lines 754: mdb_update_key declaration
   - Lines 4940-5028: mdb_node_search implementation
   - Lines 5533-5561: mdb_node_read implementation
   - Lines 7044-7055: mdb_leaf_size implementation
   - Lines 7068-7080: mdb_branch_size implementation
   - Lines 7099-7218: mdb_node_add implementation
   - Lines 7226-7275: mdb_node_del implementation
   - Lines 7282-7320: mdb_node_shrink implementation
   - Lines 7592-7658: mdb_update_key implementation
   - Lines 7664-7677: WITH_CURSOR_TRACKING macro
   - Lines 7682-7900: mdb_node_move implementation

3. Keep forward declaration for `mdb_cursor_copy` (or make it non-static and declare in a header)

## 6. Edge Cases and Considerations

### 6.1 Circular Dependencies
- `mdb_node.h` includes `mdb_page.h` for page structures
- `mdb_page.h` has forward declaration for `MDB_node` - this should work
- `mdb_node.cpp` needs functions from `mdb_page.cpp` (declared in `mdb_page.h`)
- `mdb_node.cpp` needs `mdb_page_split` which is in `mdb_btree` (sibling task)

### 6.2 Function Visibility Changes
Functions changing from `static` to non-static:
- `mdb_node_add`
- `mdb_node_del`
- `mdb_node_shrink`
- `mdb_node_move`
- `mdb_update_key`
- `mdb_leaf_size`
- `mdb_branch_size`

### 6.3 COPY_PGNO Macro Location
The `COPY_PGNO` macro (lines 184-209) is used by both page and node operations. It should:
- Stay in `mdb_page.h` (current location after page extraction), OR
- Move to `mdb_internal.h` for shared access

Since it's already handled by the mdb_page sibling task, we'll assume it's in mdb_page.h.

### 6.4 mdb_cursor_copy Function
This function (declared at line 7661, defined elsewhere in mdb.cpp) is needed by `mdb_node_move`. Options:
1. Keep in mdb.cpp and add forward declaration in mdb_node.cpp
2. Move to a cursor module later
3. Declare in a shared header

For now, use option 1 with a forward declaration in mdb_node.cpp.

### 6.5 WITH_CURSOR_TRACKING Macro
This macro is only used by `mdb_node_move`. Move it to mdb_node.cpp as a local macro.

### 6.6 Debug Function Dependencies
- `mdb_dbg_pgno()` is used in debug output - needs forward declaration or include
- `DPRINTF`, `DKEY`, `DKBUF` macros are in `mdb_internal.h`

## 7. Validation Criteria

After implementation:
- [ ] `please build` succeeds with no errors
- [ ] `please test` passes all tests
- [ ] `mdb_node.h` exists and compiles independently
- [ ] `mdb_node.cpp` is under 700 lines
- [ ] No duplicate definitions between mdb.cpp and mdb_node.*
- [ ] All node macros (NODEKSZ, NODEDSZ, etc.) work correctly
- [ ] All node functions are callable from mdb.cpp

## 8. Estimated Line Counts

| File | Estimated Lines | Content |
|------|-----------------|---------|
| mdb_node.h | ~180 | Struct, enum, macros, declarations |
| mdb_node.cpp | ~600 | All function implementations |
| **Total** | ~780 | |

Lines removed from mdb.cpp: ~780 lines

## 9. Risk Mitigation

| Risk | Mitigation |
|------|------------|
| Missing dependencies | Compile after each step, fix includes |
| Function signature changes | Keep exact signatures from original |
| Debug code breaks | Test with MDB_DEBUG enabled |
| Circular includes | Use forward declarations in headers |
| Static function conflicts | Change to non-static, declare in header |
