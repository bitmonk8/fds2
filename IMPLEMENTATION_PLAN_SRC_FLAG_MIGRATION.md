# Implementation Plan: Migrate src/ Flag Macros to Enum Class Values

## Overview

This document provides a detailed implementation plan for migrating all FDS_* flag macro usages in the `src/` directory to their corresponding enum class values (DbFlags, TableFlags, WriteFlags, CopyFlags).

**Key constraint:** The macro definitions in `fds.h` must be kept for now (will be removed by a sibling task after all usages are migrated).

---

## 1. Macro-to-Enum Mapping Reference

### DbFlags (Database Flags)
| Macro | Enum Value | Hex Value |
|-------|------------|-----------|
| `FDS_FIXEDMAP` | `fds::DbFlags::FixedMap` | 0x01 |
| `FDS_NOSUBDIR` | `fds::DbFlags::NoSubDir` | 0x4000 |
| `FDS_NOSYNC` | `fds::DbFlags::NoSync` | 0x10000 |
| `FDS_RDONLY` | `fds::DbFlags::RdOnly` | 0x20000 |
| `FDS_NOMETASYNC` | `fds::DbFlags::NoMetaSync` | 0x40000 |
| `FDS_WRITEMAP` | `fds::DbFlags::WriteMap` | 0x80000 |
| `FDS_MAPASYNC` | `fds::DbFlags::MapAsync` | 0x100000 |
| `FDS_NOTLS` | `fds::DbFlags::NoTls` | 0x200000 |
| `FDS_NOLOCK` | `fds::DbFlags::NoLock` | 0x400000 |
| `FDS_NORDAHEAD` | `fds::DbFlags::NoRdAhead` | 0x800000 |
| `FDS_NOMEMINIT` | `fds::DbFlags::NoMemInit` | 0x1000000 |
| `FDS_PREVSNAPSHOT` | `fds::DbFlags::PrevSnapshot` | 0x2000000 |

### TableFlags (Table Open Flags)
| Macro | Enum Value | Hex Value |
|-------|------------|-----------|
| `FDS_REVERSEKEY` | `fds::TableFlags::ReverseKey` | 0x02 |
| `FDS_DUPSORT` | `fds::TableFlags::DupSort` | 0x04 |
| `FDS_INTEGERKEY` | `fds::TableFlags::IntegerKey` | 0x08 |
| `FDS_DUPFIXED` | `fds::TableFlags::DupFixed` | 0x10 |
| `FDS_INTEGERDUP` | `fds::TableFlags::IntegerDup` | 0x20 |
| `FDS_REVERSEDUP` | `fds::TableFlags::ReverseDup` | 0x40 |
| `FDS_CREATE` | `fds::TableFlags::Create` | 0x40000 |

### WriteFlags (Write Operation Flags)
| Macro | Enum Value | Hex Value |
|-------|------------|-----------|
| `FDS_NOOVERWRITE` | `fds::WriteFlags::NoOverwrite` | 0x10 |
| `FDS_NODUPDATA` | `fds::WriteFlags::NoDupData` | 0x20 |
| `FDS_CURRENT` | `fds::WriteFlags::Current` | 0x40 |
| `FDS_RESERVE` | `fds::WriteFlags::Reserve` | 0x10000 |
| `FDS_APPEND` | `fds::WriteFlags::Append` | 0x20000 |
| `FDS_APPENDDUP` | `fds::WriteFlags::AppendDup` | 0x40000 |
| `FDS_MULTIPLE` | `fds::WriteFlags::Multiple` | 0x80000 |

### CopyFlags
| Macro | Enum Value | Hex Value |
|-------|------------|-----------|
| `FDS_CP_COMPACT` | `fds::CopyFlags::Compact` | 0x01 |

---

## 2. Files to Modify (Ordered by Dependency)

### Phase 1: Header Files (Define Flag Combinations Using Enums)

#### 2.1 `src/env.h` (Lines 197-202)

**Current Code:**
```cpp
// Flags changeable at runtime with fds_db_set_flags()
#define CHANGEABLE  (FDS_NOSYNC|FDS_NOMETASYNC|FDS_MAPASYNC|FDS_NOMEMINIT)

// Flags not changeable at runtime
#define CHANGELESS  (FDS_FIXEDMAP|FDS_NOSUBDIR|FDS_RDONLY| \
    FDS_WRITEMAP|FDS_NOTLS|FDS_NOLOCK|FDS_NORDAHEAD|FDS_PREVSNAPSHOT)
```

**New Code:**
```cpp
// Flags changeable at runtime with fds_db_set_flags()
constexpr unsigned CHANGEABLE = static_cast<unsigned>(
    fds::DbFlags::NoSync | fds::DbFlags::NoMetaSync |
    fds::DbFlags::MapAsync | fds::DbFlags::NoMemInit);

// Flags not changeable at runtime
constexpr unsigned CHANGELESS = static_cast<unsigned>(
    fds::DbFlags::FixedMap | fds::DbFlags::NoSubDir | fds::DbFlags::RdOnly |
    fds::DbFlags::WriteMap | fds::DbFlags::NoTls | fds::DbFlags::NoLock |
    fds::DbFlags::NoRdAhead | fds::DbFlags::PrevSnapshot);
```

**Rationale:** Convert preprocessor macros to `constexpr unsigned` for type safety while maintaining compatibility with existing flag arithmetic operations.

---

#### 2.2 `src/meta.h` (Lines 47-51)

**Current Code:**
```cpp
#define FDS_VALID       0x8000      // DB handle is valid, for me_dbflags
#define PERSISTENT_FLAGS    (0xffff & ~(FDS_VALID))
// fds_table_open() flags
#define VALID_FLAGS (FDS_REVERSEKEY|FDS_DUPSORT|FDS_INTEGERKEY|FDS_DUPFIXED|\
    FDS_INTEGERDUP|FDS_REVERSEDUP|FDS_CREATE)
```

**New Code:**
```cpp
constexpr unsigned FDS_VALID = 0x8000;      // DB handle is valid, for me_dbflags
constexpr unsigned PERSISTENT_FLAGS = (0xffff & ~(FDS_VALID));
// fds_table_open() flags
constexpr unsigned VALID_FLAGS = static_cast<unsigned>(
    fds::TableFlags::ReverseKey | fds::TableFlags::DupSort | fds::TableFlags::IntegerKey |
    fds::TableFlags::DupFixed | fds::TableFlags::IntegerDup | fds::TableFlags::ReverseDup |
    fds::TableFlags::Create);
```

**Note:** `FDS_VALID` is an internal flag not part of any enum class, so keep it as a constant. `PERSISTENT_FLAGS` depends on `FDS_VALID`.

---

#### 2.3 `src/txn.h` (Lines 107-119)

**Current Code:**
```cpp
enum class TxnFlags : unsigned {
    None       = 0,
    BeginFlags = FDS_NOMETASYNC|FDS_NOSYNC|FDS_RDONLY,  // fds_txn_begin() flags - combined mask
    NoMetaSync = FDS_NOMETASYNC,    // don't sync meta for this txn on commit
    NoSync     = FDS_NOSYNC,        // don't sync this txn on commit
    RdOnly     = FDS_RDONLY,        // read-only transaction
    WriteMap   = FDS_WRITEMAP,      // copy of fds::db flag in writers
    Finished   = 0x01,              // txn is finished or never began
    ...
};
```

**New Code:**
```cpp
enum class TxnFlags : unsigned {
    None       = 0,
    BeginFlags = static_cast<unsigned>(fds::DbFlags::NoMetaSync) |
                 static_cast<unsigned>(fds::DbFlags::NoSync) |
                 static_cast<unsigned>(fds::DbFlags::RdOnly),  // fds_txn_begin() flags - combined mask
    NoMetaSync = static_cast<unsigned>(fds::DbFlags::NoMetaSync),    // don't sync meta for this txn on commit
    NoSync     = static_cast<unsigned>(fds::DbFlags::NoSync),        // don't sync this txn on commit
    RdOnly     = static_cast<unsigned>(fds::DbFlags::RdOnly),        // read-only transaction
    WriteMap   = static_cast<unsigned>(fds::DbFlags::WriteMap),      // copy of fds::db flag in writers
    Finished   = 0x01,              // txn is finished or never began
    ...
};
```

---

#### 2.4 `src/txn.h` (Line 256)

**Current Code:**
```cpp
#define FDS_END_SLOT FDS_NOTLS  // release any reader slot if FDS_NOTLS
```

**New Code:**
```cpp
constexpr unsigned FDS_END_SLOT = static_cast<unsigned>(fds::DbFlags::NoTls);  // release any reader slot if NoTls
```

---

### Phase 2: Source Files

#### 2.5 `src/copy.cpp` (Line 595)

**Current Code:**
```cpp
if (flags & FDS_CP_COMPACT)
```

**New Code:**
```cpp
if (flags & static_cast<unsigned>(fds::CopyFlags::Compact))
```

---

## 3. Files With Documentation-Only References (No Code Changes Needed)

The following files contain FDS_* references only in comments or documentation strings, NOT in executable code. These do NOT need changes as part of this task:

- `src/fds.h` - Macro definitions (kept for now) and documentation
- `src/page.cpp` - Comments only (lines 46, 55)
- `src/env.cpp` - Comments only (lines 378, 387, 440, 796, 1203, 1263, 1281, 1322-1323, 1633, 1877, 2085, 2215, 2648)
- `src/txn.cpp` - Comments only (lines 124, 316, 416)
- `src/internal.h` - Comments only (lines 492, 494)
- `src/page.h` - Comments only (lines 37, 38, 97)
- `src/util.h` - Comments only (lines 32, 55)
- `src/node.h` - Comments only (lines 101, 225, 328)
- `src/btree.h` - Comments only (line 41)
- `src/dbi.h` - Comments only (line 95)

---

## 4. Implementation Order

1. **env.h** - Update CHANGEABLE and CHANGELESS constants
2. **meta.h** - Update FDS_VALID, PERSISTENT_FLAGS, VALID_FLAGS constants
3. **txn.h** - Update TxnFlags enum values and FDS_END_SLOT constant
4. **copy.cpp** - Update FDS_CP_COMPACT usage

---

## 5. Verification Steps

After making the changes:

1. **Build Test:**
   ```bash
   meson compile -C builddir
   ```

2. **Unit Test:**
   ```bash
   meson test -C builddir
   ```

3. **Grep Verification:** Ensure no remaining FDS_* macro usages in code (excluding comments and definitions):
   ```bash
   grep -rn "FDS_FIXEDMAP\|FDS_NOSUBDIR\|FDS_NOSYNC\|FDS_RDONLY\|FDS_NOMETASYNC\|FDS_WRITEMAP\|FDS_MAPASYNC\|FDS_NOTLS\|FDS_NOLOCK\|FDS_NORDAHEAD\|FDS_NOMEMINIT\|FDS_PREVSNAPSHOT\|FDS_REVERSEKEY\|FDS_DUPSORT\|FDS_INTEGERKEY\|FDS_DUPFIXED\|FDS_INTEGERDUP\|FDS_REVERSEDUP\|FDS_CREATE\|FDS_NOOVERWRITE\|FDS_NODUPDATA\|FDS_CURRENT\|FDS_RESERVE\|FDS_APPEND\|FDS_APPENDDUP\|FDS_MULTIPLE\|FDS_CP_COMPACT" src/*.cpp src/*.h
   ```

---

## 6. Edge Cases and Considerations

### 6.1 Namespace Context and Qualification

**Important:** Each change location has different namespace context:

| File | Location | Namespace Context | Required Qualification |
|------|----------|-------------------|----------------------|
| `env.h` lines 197-202 | Inside `namespace fds::internal` | `fds::internal` | `fds::DbFlags::*` (parent namespace) |
| `meta.h` lines 47-51 | Global scope (between namespace blocks) | Global | `fds::TableFlags::*` |
| `txn.h` lines 107-119 | Inside `namespace fds::internal` | `fds::internal` | `fds::DbFlags::*` (parent namespace) |
| `txn.h` line 256 | Global scope (macro definition area) | Global | `fds::DbFlags::*` |
| `copy.cpp` line 595 | Inside function in `fds::internal` | `fds::internal` | `fds::CopyFlags::*` |

The enum classes (`DbFlags`, `TableFlags`, `WriteFlags`, `CopyFlags`) are defined in `namespace fds` (at the end of `fds.h`), which is the parent of `fds::internal`. Therefore:
- From `fds::internal`, use `fds::DbFlags::*` (can't use unqualified `DbFlags`)
- From global scope, use `fds::DbFlags::*`, `fds::TableFlags::*`, etc.

### 6.2 Type Safety
- Converting from `enum class` to `unsigned` requires `static_cast<unsigned>()`
- Combining enum values with bitwise OR still requires cast: `static_cast<unsigned>(a | b)`
- Checking flags with bitwise AND requires cast: `flags & static_cast<unsigned>(enum_value)`

### 6.3 Backward Compatibility
- The macro definitions in `fds.h` are kept intact (sibling task will remove them)
- The numeric values are identical between macros and enums
- No ABI changes since we're only changing how values are expressed in code

### 6.4 Internal Flags Not in Enums
The following internal flags are NOT part of the public enum classes and should remain as-is:
- `FDS_VALID` (0x8000) - Internal DB handle validity flag
- `FDS_END_OPMASK`, `FDS_END_UPDATE`, `FDS_END_FREE` - Internal txn_end flags
- `FDS_PS_*` flags in page.cpp - Internal page state flags
- `FDS_SPLIT_REPLACE` in btree.cpp - Internal split flag

---

## 7. Summary of Changes

| File | Type | Changes |
|------|------|---------|
| `src/env.h` | Header | Convert CHANGEABLE, CHANGELESS macros to constexpr |
| `src/meta.h` | Header | Convert FDS_VALID, PERSISTENT_FLAGS, VALID_FLAGS to constexpr |
| `src/txn.h` | Header | Update TxnFlags enum initializers, convert FDS_END_SLOT to constexpr |
| `src/copy.cpp` | Source | Update FDS_CP_COMPACT check |

**Total: 4 files, ~10-15 lines of code changes**

---

## 8. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Build failure | Low | High | Incremental changes, build after each file |
| Numeric value mismatch | Very Low | High | Values are identical in enum definitions |
| Missing usages | Low | Medium | grep search before and after |
| Test failures | Low | Medium | Run full test suite |

---

## 9. Dependencies

- **Prerequisite:** None (this is the first task in the migration)
- **Blocking:** Sibling tasks for tests/ and tools/ migration
- **Blocked by this:** Macro removal task (will run after all usages migrated)

---

## 10. Exact Code Changes (Ready to Apply)

### 10.1 `src/env.h` (Lines 197-202)

**Find:**
```cpp
// Flags changeable at runtime with fds_db_set_flags()
#define	CHANGEABLE	(FDS_NOSYNC|FDS_NOMETASYNC|FDS_MAPASYNC|FDS_NOMEMINIT)

// Flags not changeable at runtime
#define	CHANGELESS	(FDS_FIXEDMAP|FDS_NOSUBDIR|FDS_RDONLY| \
	FDS_WRITEMAP|FDS_NOTLS|FDS_NOLOCK|FDS_NORDAHEAD|FDS_PREVSNAPSHOT)
```

**Replace with:**
```cpp
// Flags changeable at runtime with fds_db_set_flags()
constexpr unsigned CHANGEABLE = static_cast<unsigned>(
	fds::DbFlags::NoSync | fds::DbFlags::NoMetaSync |
	fds::DbFlags::MapAsync | fds::DbFlags::NoMemInit);

// Flags not changeable at runtime
constexpr unsigned CHANGELESS = static_cast<unsigned>(
	fds::DbFlags::FixedMap | fds::DbFlags::NoSubDir | fds::DbFlags::RdOnly |
	fds::DbFlags::WriteMap | fds::DbFlags::NoTls | fds::DbFlags::NoLock |
	fds::DbFlags::NoRdAhead | fds::DbFlags::PrevSnapshot);
```

### 10.2 `src/meta.h` (Lines 47-51)

**Find:**
```cpp
#define FDS_VALID	0x8000		// DB handle is valid, for me_dbflags
#define PERSISTENT_FLAGS	(0xffff & ~(FDS_VALID))
// fds_table_open() flags
#define VALID_FLAGS	(FDS_REVERSEKEY|FDS_DUPSORT|FDS_INTEGERKEY|FDS_DUPFIXED|\
	FDS_INTEGERDUP|FDS_REVERSEDUP|FDS_CREATE)
```

**Replace with:**
```cpp
constexpr unsigned FDS_VALID = 0x8000;		// DB handle is valid, for me_dbflags
constexpr unsigned PERSISTENT_FLAGS = (0xffff & ~FDS_VALID);
// fds_table_open() flags
constexpr unsigned VALID_FLAGS = static_cast<unsigned>(
	fds::TableFlags::ReverseKey | fds::TableFlags::DupSort |
	fds::TableFlags::IntegerKey | fds::TableFlags::DupFixed |
	fds::TableFlags::IntegerDup | fds::TableFlags::ReverseDup |
	fds::TableFlags::Create);
```

### 10.3 `src/txn.h` (Lines 107-119)

**Find:**
```cpp
enum class TxnFlags : unsigned {
	None       = 0,
	BeginFlags = FDS_NOMETASYNC|FDS_NOSYNC|FDS_RDONLY,	// fds_txn_begin() flags - combined mask
	NoMetaSync = FDS_NOMETASYNC,	// don't sync meta for this txn on commit
	NoSync     = FDS_NOSYNC,		// don't sync this txn on commit
	RdOnly     = FDS_RDONLY,		// read-only transaction
	WriteMap   = FDS_WRITEMAP,		// copy of fds::db flag in writers
	Finished   = 0x01,				// txn is finished or never began
	Error      = 0x02,				// txn is unusable after an error
	Dirty      = 0x04,				// must write, even if dirty list is empty
	Spills     = 0x08,				// txn or a parent has spilled pages
	HasChild   = 0x10,				// txn has an fds::txn.mt_child
	Blocked    = 0x01|0x02|0x10		// Finished|Error|HasChild - most ops illegal
};
```

**Replace with:**
```cpp
enum class TxnFlags : unsigned {
	None       = 0,
	BeginFlags = static_cast<unsigned>(fds::DbFlags::NoMetaSync) |
	             static_cast<unsigned>(fds::DbFlags::NoSync) |
	             static_cast<unsigned>(fds::DbFlags::RdOnly),	// fds_txn_begin() flags - combined mask
	NoMetaSync = static_cast<unsigned>(fds::DbFlags::NoMetaSync),	// don't sync meta for this txn on commit
	NoSync     = static_cast<unsigned>(fds::DbFlags::NoSync),		// don't sync this txn on commit
	RdOnly     = static_cast<unsigned>(fds::DbFlags::RdOnly),		// read-only transaction
	WriteMap   = static_cast<unsigned>(fds::DbFlags::WriteMap),		// copy of fds::db flag in writers
	Finished   = 0x01,				// txn is finished or never began
	Error      = 0x02,				// txn is unusable after an error
	Dirty      = 0x04,				// must write, even if dirty list is empty
	Spills     = 0x08,				// txn or a parent has spilled pages
	HasChild   = 0x10,				// txn has an fds::txn.mt_child
	Blocked    = 0x01|0x02|0x10		// Finished|Error|HasChild - most ops illegal
};
```

### 10.4 `src/txn.h` (Line 256)

**Find:**
```cpp
#define FDS_END_SLOT FDS_NOTLS	// release any reader slot if FDS_NOTLS
```

**Replace with:**
```cpp
constexpr unsigned FDS_END_SLOT = static_cast<unsigned>(fds::DbFlags::NoTls);	// release any reader slot if NoTls
```

### 10.5 `src/copy.cpp` (Line 595)

**Find:**
```cpp
	if (flags & FDS_CP_COMPACT)
```

**Replace with:**
```cpp
	if (flags & static_cast<unsigned>(fds::CopyFlags::Compact))
```

---

## 11. Post-Implementation Checklist

- [ ] Build completes without errors
- [ ] All tests pass
- [ ] Grep confirms no remaining FDS_* macro usages in code (except definitions in fds.h)
- [ ] Document any issues encountered for sibling tasks
