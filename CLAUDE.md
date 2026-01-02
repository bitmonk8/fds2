# FDS2 - LMDB Fork

Fork of LMDB (Lightning Memory-Mapped Database) - a fast, compact key-value store using memory-mapped files.

## Building

```
please build            # Incremental build
please build --wipe     # Clean rebuild
please build --release  # Release build
```

Requires: Python 3, Meson, Ninja, MSVC (Windows) or GCC/Clang (Unix)

## Linting

```
please lint                   # Run clang-tidy on all sources
please lint --fix             # Apply suggested fixes
```

Requires: clang-tidy in PATH (part of LLVM)

Configuration: `.clang-tidy`

## Testing

```
please test                   # Run all tests
please test doctest           # Run doctest suite only
please test -v                # Verbose output
please test --list            # List available tests
```

**Test locations:**
- `tests/` - Doctest-based C++ unit tests (test the C API from C++)
- `mtest*.c` - Legacy C integration tests (root directory)

**Adding new tests:**
1. Create `tests/test_<name>.cpp`
2. Add to `doctest_sources` in `meson.build`
3. Rebuild

## Project Structure

- `mdb.c`, `midl.c` - Core library source
- `lmdb.h` - Public API header
- `mdb_*.c` - Utility programs (mdb_stat, mdb_copy, etc.)
- `mtest*.c` - Legacy C test programs
- `tests/` - Doctest C++ unit tests
- `include/` - Headers (doctest.h)
- `meson.build` - Build configuration
- `please.py` - Task runner

## Build Outputs

Located in `build/`:
- `liblmdb.a` - Static library
- `lmdb-0.dll` / `liblmdb.so` - Shared library
- `mdb_copy` - Database copy utility
- `mtest*` - Legacy test executables
- `doctest_runner` - Doctest test executable

## Windows Notes

- Some utilities (mdb_stat, mdb_dump, mdb_load, mdb_drop) excluded on MSVC due to missing getopt
- please.py auto-detects MSVC toolchain and fixes PATH to avoid Git's link.exe conflict
