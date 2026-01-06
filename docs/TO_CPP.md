# LMDB C-to-C++ Conversion — Phase 1

## Goal

Rename LMDB source files from `.c` to `.cpp` and compile as C++. Maintain **functional equivalence**—no behavioral changes, same binary format, same API semantics.

## Scope

**In scope:**
- Add `extern "C"` guards to preserve C calling conventions during transition
- Rename `.c` → `.cpp` one file at a time
- Update build system for C++ compilation
- Fix C/C++ incompatibilities (implicit casts, missing includes, etc.)
- Convert all tools from C to C++
- Remove `extern "C"` guards once all files converted (switch to C++ linkage)
- Verify build, tests, and lint after each step

**Out of scope (future phases):**
- C++ language modernization (`nullptr`, `static_cast`, etc.)
- RAII / smart pointers
- Strong types / `std::span`
- Platform abstraction refactoring
- New C++ API layer

## Current State

| File | Lines | Purpose |
|------|-------|---------|
| `src/mdb.cpp` | ~11,500 | Core implementation (converted from mdb.c) |
| `src/midl.cpp` | ~430 | ID list utilities (converted from midl.c) |
| `src/lmdb.h` | 1,653 | Public API |
| `src/midl.h` | 202 | Internal IDL interface |
| `tools/mdb_copy.cpp` | 85 | Database copy utility (converted) |
| `tools/mdb_drop.cpp` | | Database drop utility (converted) |
| `tools/mdb_dump.cpp` | | Database dump utility (converted) |
| `tools/mdb_load.cpp` | | Database load utility (converted) |
| `tools/mdb_stat.cpp` | | Database statistics utility (converted) |
| `tools/mplay.cpp` | | Playback utility (converted) |

## Constraints

1. **Binary compatibility**: Existing databases must remain readable
2. **API compatibility**: C API preserved during transition via `extern "C"`
3. **All tests pass**: doctest suite + legacy mtest* tests
4. **Lint clean**: `please lint` must pass after each step

## Approach

### Step 1: Add `extern "C"` Guards ✓

Add guards to headers to preserve C calling conventions while files are being converted.

- [x] Add `extern "C"` guards to `src/lmdb.h`
- [x] Add `extern "C"` guards to `src/midl.h`
- [x] Verify: build, test, lint

### Step 2: Convert `midl.c` → `midl.cpp` ✓

Convert the smaller, self-contained file first.

- [x] Rename `src/midl.c` → `src/midl.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities
- [x] Verify: build, test, lint

### Step 3: Convert `mdb.c` → `mdb.cpp` ✓

Convert the main implementation file.

- [x] Rename `src/mdb.c` → `src/mdb.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities
- [x] Verify: build, test, lint

### Step 4: Convert `mdb_copy.c` → `mdb_copy.cpp` ✓

- [x] Rename `tools/mdb_copy.c` → `tools/mdb_copy.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities (none needed)
- [x] Verify: build, test, lint

### Step 5: Convert `mdb_drop.c` → `mdb_drop.cpp` ✓

- [x] Rename `tools/mdb_drop.c` → `tools/mdb_drop.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities (none needed)
- [x] Verify: build, test, lint

### Step 6: Convert `mdb_dump.c` → `mdb_dump.cpp` ✓

- [x] Rename `tools/mdb_dump.c` → `tools/mdb_dump.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities (none needed)
- [x] Verify: build, test, lint

### Step 7: Convert `mdb_load.c` → `mdb_load.cpp` ✓

- [x] Rename `tools/mdb_load.c` → `tools/mdb_load.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities (none needed)
- [x] Verify: build, test, lint

### Step 8: Convert `mdb_stat.c` → `mdb_stat.cpp` ✓

- [x] Rename `tools/mdb_stat.c` → `tools/mdb_stat.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities (none needed)
- [x] Verify: build, test, lint

### Step 9: Convert `mplay.c` → `mplay.cpp` ✓

- [x] Rename `tools/mplay.c` → `tools/mplay.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities (none needed)
- [x] Verify: build, test, lint

### Step 10: Remove `extern "C"` Guards — SKIPPED

**Decision**: Keep `extern "C"` guards permanently.

The guards are required to maintain C ABI compatibility. Removing them causes C++ name mangling,
which breaks linkage between separately compiled translation units expecting C symbols.
This is standard practice for C++ libraries exposing a C API.

- [x] Evaluated removal — causes linker errors due to name mangling
- [x] Decision: guards must remain for C ABI compatibility

## Known C/C++ Incompatibilities to Address

| Issue | Example | Fix |
|-------|---------|-----|
| Implicit `void*` cast | `char *p = malloc(n)` | Add explicit cast |
| Implicit enum conversion | `int x = ENUM_VAL` | May need cast |
| `register` keyword | `register int i` | Remove (deprecated in C++) |
| Flexible array members | `char data[]` | Use `char data[1]` or pointer |
| Designated initializers | `.field = val` | Reorder or use C++20 |
| Compound literals | `(struct X){...}` | Use named variable |

## Progress

| Step | Status | Notes |
|------|--------|-------|
| 1. Add extern "C" guards | Complete | Guards added to lmdb.h and midl.h |
| 2. Convert midl.c | Complete | Renamed to midl.cpp, added explicit casts for malloc/realloc |
| 3. Convert mdb.c | Complete | Renamed to mdb.cpp, added explicit casts for malloc/calloc/realloc |
| 4. Convert mdb_copy.c | Complete | No C++ fixes needed |
| 5. Convert mdb_drop.c | Complete | No C++ fixes needed |
| 6. Convert mdb_dump.c | Complete | No C++ fixes needed |
| 7. Convert mdb_load.c | Complete | No C++ fixes needed |
| 8. Convert mdb_stat.c | Complete | No C++ fixes needed |
| 9. Convert mplay.c | Complete | No C++ fixes needed |
| 10. Remove extern "C" | Skipped | Guards required for C ABI compatibility |
