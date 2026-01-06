# LMDB C-to-C++ Conversion — Phase 1

## Goal

Rename LMDB source files from `.c` to `.cpp` and compile as C++. Maintain **functional equivalence**—no behavioral changes, same binary format, same API semantics.

## Scope

**In scope:**
- Add `extern "C"` guards to preserve C calling conventions during transition
- Rename `.c` → `.cpp` one file at a time
- Update build system for C++ compilation
- Fix C/C++ incompatibilities (implicit casts, missing includes, etc.)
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

## Constraints

1. **Binary compatibility**: Existing databases must remain readable
2. **API compatibility**: C API preserved during transition via `extern "C"`
3. **All tests pass**: doctest suite + legacy mtest* tests
4. **Lint clean**: `please lint` must pass after each step

## Approach

### Step 1: Add `extern "C"` Guards

Add guards to headers to preserve C calling conventions while files are being converted.

- [x] Add `extern "C"` guards to `src/lmdb.h`
- [x] Add `extern "C"` guards to `src/midl.h`
- [x] Verify: build, test, lint

### Step 2: Convert `midl.c` → `midl.cpp`

Convert the smaller, self-contained file first.

- [x] Rename `src/midl.c` → `src/midl.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities
- [x] Verify: build, test, lint

### Step 3: Convert `mdb.c` → `mdb.cpp`

Convert the main implementation file.

- [x] Rename `src/mdb.c` → `src/mdb.cpp`
- [x] Update `meson.build`
- [x] Fix any C/C++ incompatibilities
- [x] Verify: build, test, lint

### Step 4: Remove `extern "C"` Guards

Switch to C++ linkage now that all source files are C++.

- [x] Remove `extern "C"` guards from `src/lmdb.h`
- [x] Remove `extern "C"` guards from `src/midl.h`
- [x] Verify: build, test, lint

### Done

All source files compiled as C++ with C++ linkage.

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
| 4. Remove extern "C" | Complete | Guards removed, all consumers now C++ |
