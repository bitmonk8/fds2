# DE_MACROFY: Preprocessor Macro Modernization

## Overview

This document tracks the conversion of C preprocessor macros to modern C++ equivalents as part of the LMDB-to-C++ modernization effort.

**Goal:** Replace preprocessor macros with type-safe C++ constructs (constexpr, inline functions, enums) while preserving configuration/platform macros.

**Scope:** `src/mdb.cpp`, `src/midl.cpp`, `src/midl.h`, `src/lmdb.h`

---

## Macro Categories

### KEEP (Configuration/Platform)
Platform detection, feature flags, include guards - these remain as preprocessor directives.

### CONVERT
- **Value macros** → `constexpr` variables
- **Flag sets** → `enum class` with underlying type
- **Function-like macros** → `inline` or `constexpr` functions
- **Type aliases** → `using` declarations

---

## Macros to Convert

### 1. Error Codes → `enum class MdbError : int`

| Macro | Value | Location |
|-------|-------|----------|
| `MDB_SUCCESS` | 0 | lmdb.h:435 |
| `MDB_KEYEXIST` | -30799 | lmdb.h:437 |
| `MDB_NOTFOUND` | -30798 | lmdb.h:439 |
| `MDB_PAGE_NOTFOUND` | -30797 | lmdb.h:441 |
| `MDB_CORRUPTED` | -30796 | lmdb.h:443 |
| `MDB_PANIC` | -30795 | lmdb.h:445 |
| `MDB_VERSION_MISMATCH` | -30794 | lmdb.h:447 |
| `MDB_INVALID` | -30793 | lmdb.h:449 |
| `MDB_MAP_FULL` | -30792 | lmdb.h:451 |
| `MDB_DBS_FULL` | -30791 | lmdb.h:453 |
| `MDB_READERS_FULL` | -30790 | lmdb.h:455 |
| `MDB_TLS_FULL` | -30789 | lmdb.h:457 |
| `MDB_TXN_FULL` | -30788 | lmdb.h:459 |
| `MDB_CURSOR_FULL` | -30787 | lmdb.h:461 |
| `MDB_PAGE_FULL` | -30786 | lmdb.h:463 |
| `MDB_MAP_RESIZED` | -30785 | lmdb.h:465 |
| `MDB_INCOMPATIBLE` | -30784 | lmdb.h:467 |
| `MDB_BAD_RSLOT` | -30783 | lmdb.h:469 |
| `MDB_BAD_TXN` | -30782 | lmdb.h:471 |
| `MDB_BAD_VALSIZE` | -30781 | lmdb.h:473 |
| `MDB_BAD_DBI` | -30780 | lmdb.h:475 |
| `MDB_PROBLEM` | -30779 | lmdb.h:477 |
| `MDB_LAST_ERRCODE` | -30779 | lmdb.h:479 |

### 2. Environment Flags → `enum class MdbEnvFlags : unsigned`

| Macro | Value | Location |
|-------|-------|----------|
| `MDB_FIXEDMAP` | 0x01 | lmdb.h:314 |
| `MDB_NOSUBDIR` | 0x4000 | lmdb.h:316 |
| `MDB_NOSYNC` | 0x10000 | lmdb.h:318 |
| `MDB_RDONLY` | 0x20000 | lmdb.h:320 |
| `MDB_NOMETASYNC` | 0x40000 | lmdb.h:322 |
| `MDB_WRITEMAP` | 0x80000 | lmdb.h:324 |
| `MDB_MAPASYNC` | 0x100000 | lmdb.h:326 |
| `MDB_NOTLS` | 0x200000 | lmdb.h:328 |
| `MDB_NOLOCK` | 0x400000 | lmdb.h:330 |
| `MDB_NORDAHEAD` | 0x800000 | lmdb.h:332 |
| `MDB_NOMEMINIT` | 0x1000000 | lmdb.h:334 |
| `MDB_PREVMETA` | 0x2000000 | lmdb.h:336 |

### 3. Database Flags → `enum class MdbDbFlags : unsigned`

| Macro | Value | Location |
|-------|-------|----------|
| `MDB_REVERSEKEY` | 0x02 | lmdb.h:343 |
| `MDB_DUPSORT` | 0x04 | lmdb.h:345 |
| `MDB_INTEGERKEY` | 0x08 | lmdb.h:347 |
| `MDB_DUPFIXED` | 0x10 | lmdb.h:349 |
| `MDB_INTEGERDUP` | 0x20 | lmdb.h:351 |
| `MDB_REVERSEDUP` | 0x40 | lmdb.h:353 |
| `MDB_CREATE` | 0x40000 | lmdb.h:355 |

### 4. Write Flags → `enum class MdbWriteFlags : unsigned`

| Macro | Value | Location |
|-------|-------|----------|
| `MDB_NOOVERWRITE` | 0x10 | lmdb.h:364 |
| `MDB_NODUPDATA` | 0x20 | lmdb.h:366 |
| `MDB_CURRENT` | 0x40 | lmdb.h:368 |
| `MDB_RESERVE` | 0x10000 | lmdb.h:370 |
| `MDB_APPEND` | 0x20000 | lmdb.h:372 |
| `MDB_APPENDDUP` | 0x40000 | lmdb.h:374 |
| `MDB_MULTIPLE` | 0x80000 | lmdb.h:376 |

### 5. Page Flags → `enum class PageFlags : uint16_t`

| Macro | Value | Location |
|-------|-------|----------|
| `P_BRANCH` | 0x01 | mdb.cpp:1017 |
| `P_LEAF` | 0x02 | mdb.cpp:1018 |
| `P_OVERFLOW` | 0x04 | mdb.cpp:1019 |
| `P_META` | 0x08 | mdb.cpp:1020 |
| `P_DIRTY` | 0x10 | mdb.cpp:1021 |
| `P_LEAF2` | 0x20 | mdb.cpp:1022 |
| `P_SUBP` | 0x40 | mdb.cpp:1023 |
| `P_LOOSE` | 0x4000 | mdb.cpp:1024 |
| `P_KEEP` | 0x8000 | mdb.cpp:1025 |

### 6. Node Flags → `enum class NodeFlags : uint16_t`

| Macro | Value | Location |
|-------|-------|----------|
| `F_BIGDATA` | 0x01 | mdb.cpp:1128 |
| `F_SUBDATA` | 0x02 | mdb.cpp:1129 |
| `F_DUPDATA` | 0x04 | mdb.cpp:1130 |

### 7. Cursor Flags → `enum class CursorFlags : unsigned`

| Macro | Value | Location |
|-------|-------|----------|
| `C_INITIALIZED` | 0x01 | mdb.cpp:1452 |
| `C_EOF` | 0x02 | mdb.cpp:1454 |
| `C_SUB` | 0x04 | mdb.cpp:1456 |
| `C_DEL` | 0x08 | mdb.cpp:1458 |
| `C_UNTRACK` | 0x40 | mdb.cpp:1460 |
| `C_WRITEMAP` | 0x80 (MDB_TXN_WRITEMAP) | mdb.cpp:1462 |

### 8. DB State Flags → `enum class DbStateFlags : unsigned`

| Macro | Value | Location |
|-------|-------|----------|
| `DB_DIRTY` | 0x01 | mdb.cpp:1354 |
| `DB_STALE` | 0x02 | mdb.cpp:1355 |
| `DB_NEW` | 0x04 | mdb.cpp:1356 |
| `DB_VALID` | 0x08 | mdb.cpp:1357 |
| `DB_USRVALID` | 0x10 | mdb.cpp:1358 |
| `DB_DUPDATA` | 0x20 | mdb.cpp:1359 |

### 9. Transaction Flags → `enum class TxnFlags : unsigned`

| Macro | Value | Location |
|-------|-------|----------|
| `MDB_TXN_RDONLY` | MDB_RDONLY | mdb.cpp:1390 |
| `MDB_TXN_WRITEMAP` | MDB_WRITEMAP | mdb.cpp:1391 |
| `MDB_TXN_FINISHED` | 0x01 | mdb.cpp:1393 |
| `MDB_TXN_ERROR` | 0x02 | mdb.cpp:1395 |
| `MDB_TXN_DIRTY` | 0x04 | mdb.cpp:1397 |
| `MDB_TXN_SPILLS` | 0x08 | mdb.cpp:1399 |
| `MDB_TXN_HAS_CHILD` | 0x10 | mdb.cpp:1401 |

### 10. Version Constants → `constexpr`

| Macro | Value | Location | Target |
|-------|-------|----------|--------|
| `MDB_VERSION_MAJOR` | 0 | lmdb.h:228 | `constexpr int` |
| `MDB_VERSION_MINOR` | 9 | lmdb.h:230 | `constexpr int` |
| `MDB_VERSION_PATCH` | 70 | lmdb.h:232 | `constexpr int` |
| `MDB_VERSION_DATE` | "December 19, 2015" | lmdb.h:242 | `constexpr const char*` |

### 11. Size/Limit Constants → `constexpr`

| Macro | Value | Location | Target |
|-------|-------|----------|--------|
| `DEFAULT_MAPSIZE` | 1048576 | mdb.cpp:766 | `constexpr size_t` |
| `DEFAULT_READERS` | 126 | mdb.cpp:812 | `constexpr unsigned` |
| `CACHELINE` | 64 | mdb.cpp:820 | `constexpr int` |
| `MDB_MINKEYS` | 2 | mdb.cpp:650 | `constexpr int` |
| `MDB_MAGIC` | 0xBEEFC0DE | mdb.cpp:656 | `constexpr uint32_t` |
| `MAXDATASIZE` | 0xffffffffUL | mdb.cpp:698 | `constexpr size_t` |
| `P_INVALID` | ~(pgno_t)0 | mdb.cpp:729 | `constexpr pgno_t` |
| `FILL_THRESHOLD` | 250 | mdb.cpp:1079 | `constexpr int` |
| `FREE_DBI` | 0 | mdb.cpp:1241 | `constexpr MDB_dbi` |
| `MAIN_DBI` | 1 | mdb.cpp:1243 | `constexpr MDB_dbi` |
| `CORE_DBS` | 2 | mdb.cpp:1245 | `constexpr int` |
| `NUM_METAS` | 2 | mdb.cpp:1248 | `constexpr int` |
| `CURSOR_STACK` | 32 | mdb.cpp:1416 | `constexpr int` |
| `MDB_WBUF` | 1048576 | mdb.cpp:10208 | `constexpr size_t` |
| `MDB_SUFFLEN` | 9 | mdb.cpp:4778 | `constexpr int` |

### 12. IDL Constants (midl.h) → `constexpr`

| Macro | Value | Location | Target |
|-------|-------|----------|--------|
| `MDB_IDL_LOGN` | 16 | midl.h:60 | `constexpr int` |
| `MDB_IDL_DB_SIZE` | 1 << MDB_IDL_LOGN | midl.h:62 | `constexpr int` |
| `MDB_IDL_UM_SIZE` | 1 << (MDB_IDL_LOGN+1) | midl.h:63 | `constexpr int` |
| `MDB_IDL_DB_MAX` | MDB_IDL_DB_SIZE - 1 | midl.h:65 | `constexpr int` |
| `MDB_IDL_UM_MAX` | MDB_IDL_UM_SIZE - 1 | midl.h:66 | `constexpr int` |

### 13. Function-like Macros → `inline` Functions

| Macro | Location | Suggested Signature |
|-------|----------|---------------------|
| `F_ISSET(w, f)` | mdb.cpp:732 | `inline bool f_isset(unsigned w, unsigned f)` |
| `EVEN(n)` | mdb.cpp:735 | `inline size_t even(size_t n)` |
| `NUMKEYS(p)` | mdb.cpp:1068 | `inline unsigned numkeys(MDB_page2* p)` |
| `SIZELEFT(p)` | mdb.cpp:1071 | `inline indx_t sizeleft(MDB_page2* p)` |
| `PAGEFILL(env, p)` | mdb.cpp:1074 | `inline unsigned pagefill(MDB_env* env, MDB_page2* p)` |
| `IS_LEAF(p)` | mdb.cpp:1082 | `inline bool is_leaf(MDB_page2* p)` |
| `IS_BRANCH(p)` | mdb.cpp:1084 | `inline bool is_branch(MDB_page2* p)` |
| `IS_OVERFLOW(p)` | mdb.cpp:1086 | `inline bool is_overflow(MDB_page2* p)` |
| `IS_SUBP(p)` | mdb.cpp:1088 | `inline bool is_subp(MDB_page2* p)` |
| `OVPAGES(size, psize)` | mdb.cpp:1093 | `inline unsigned ovpages(size_t size, size_t psize)` |
| `NODEPTR(p, i)` | mdb.cpp:1158 | `inline MDB_node* nodeptr(MDB_page2* p, unsigned i)` |
| `NODEKEY(node)` | mdb.cpp:1161 | `inline void* nodekey(MDB_node* node)` |
| `NODEDATA(node)` | mdb.cpp:1164 | `inline void* nodedata(MDB_node* node)` |
| `NODEPGNO(node)` | mdb.cpp:1167 | `inline pgno_t nodepgno(MDB_node* node)` |
| `NODEDSZ(node)` | mdb.cpp:1176 | `inline unsigned nodedsz(MDB_node* node)` |
| `NODEKSZ(node)` | mdb.cpp:1181 | `inline unsigned nodeksz(MDB_node* node)` |
| `LEAF2KEY(p, i, ks)` | mdb.cpp:1213 | `inline char* leaf2key(MDB_page* p, unsigned i, size_t ks)` |
| `MDB_GET_KEY(node, keyptr)` | mdb.cpp:1216 | `inline void mdb_get_key(MDB_node* node, MDB_val* keyptr)` |
| `METADATA(p)` | mdb.cpp:1062 | `inline void* metadata(MDB_page* p)` |
| `INDXSIZE(k)` | mdb.cpp:1150 | `inline size_t indxsize(const MDB_val* k)` |
| `LEAFSIZE(k, d)` | mdb.cpp:1155 | `inline size_t leafsize(const MDB_val* k, const MDB_val* d)` |
| `ENV_MAXKEY(env)` | mdb.cpp:689 | `inline size_t env_maxkey(MDB_env* env)` |

### 14. IDL Function Macros (midl.h) → `inline` Functions

| Macro | Location | Suggested Signature |
|-------|----------|---------------------|
| `MDB_IDL_SIZEOF(ids)` | midl.h:68 | `inline size_t mdb_idl_sizeof(MDB_IDL ids)` |
| `MDB_IDL_IS_ZERO(ids)` | midl.h:69 | `inline bool mdb_idl_is_zero(MDB_IDL ids)` |
| `MDB_IDL_CPY(dst, src)` | midl.h:70 | `inline void mdb_idl_cpy(MDB_IDL dst, MDB_IDL src)` |
| `MDB_IDL_FIRST(ids)` | midl.h:71 | `inline MDB_ID mdb_idl_first(MDB_IDL ids)` |
| `MDB_IDL_LAST(ids)` | midl.h:72 | `inline MDB_ID mdb_idl_last(MDB_IDL ids)` |
| `MDB_IDL_ALLOCLEN(ids)` | midl.h:75 | `inline size_t mdb_idl_alloclen(MDB_IDL ids)` |
| `mdb_midl_xappend(idl, id)` | midl.h:78 | `inline void mdb_midl_xappend(MDB_IDL idl, MDB_ID id)` |

### 15. Internal Helper Macros (midl.cpp) → `inline` Functions

| Macro | Location | Suggested Signature |
|-------|----------|---------------------|
| `CMP(x, y)` | midl.cpp:32 | `inline int cmp(auto x, auto y)` |
| `SMALL` | midl.cpp:220 | `constexpr int SMALL = 8;` |

---

## Macros to KEEP (Platform/Config)

These macros handle platform differences or configuration and should remain:

- Include guards: `_LMDB_H_`, `_MDB_MIDL_H_`
- Platform detection: `_WIN32`, `_MSC_VER`, `__linux`, `__APPLE__`, etc.
- Feature flags: `MDB_DEBUG`, `MDB_DEVEL`, `MDB_VL32`, `USE_VALGRIND`
- Platform abstractions: `LOCK_MUTEX`, `UNLOCK_MUTEX`, `MDB_FDATASYNC`, `MDB_MSYNC`
- Thread compatibility (Windows): `pthread_*` wrappers
- Debug macros: `DPRINTF`, `DPUTS` (consider replacing with logging later)
- Type aliases for platform portability: `MDB_PID_T`, `MDB_THR_T`, `MDB_OFF_T`
- Preprocessor-conditional macros: `MDB_MAXKEYSIZE` (used in `#if MDB_MAXKEYSIZE`)

---

## Progress Tracking

| Category | Total | Converted | Remaining |
|----------|-------|-----------|-----------|
| Error codes | 23 | 0 | 23 |
| Environment flags | 12 | 0 | 12 |
| Database flags | 7 | 0 | 7 |
| Write flags | 7 | 0 | 7 |
| Page flags | 9 | 0 | 9 |
| Node flags | 3 | 0 | 3 |
| Cursor flags | 6 | 0 | 6 |
| DB state flags | 6 | 0 | 6 |
| Transaction flags | 7 | 0 | 7 |
| Version constants | 4 | 4 | 0 |
| Size/limit constants | 15 | 15 | 0 |
| IDL constants | 5 | 0 | 5 |
| Function-like (mdb.cpp) | 21 | 0 | 21 |
| Function-like (midl) | 9 | 0 | 9 |
| **TOTAL** | **134** | **19** | **115** |

---

## Implementation Notes

1. **Public API stability**: Macros in `lmdb.h` are public API. Consider backward compatibility shims.

2. **Enum operators**: Flag enums need bitwise operators:
   ```cpp
   constexpr MdbEnvFlags operator|(MdbEnvFlags a, MdbEnvFlags b) {
       return static_cast<MdbEnvFlags>(
           static_cast<unsigned>(a) | static_cast<unsigned>(b)
       );
   }
   ```

3. **Header organization**: New types should go in appropriate headers, potentially a new `mdb_types.h`.

4. **Testing**: Each conversion should be validated by `please test`.
