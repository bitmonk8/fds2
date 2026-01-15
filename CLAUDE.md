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
- `tests/doctest/` - Doctest-based C++ unit tests (test the C API from C++)
- `tests/legacy/` - Legacy C integration tests

**Adding new tests:**
1. Create `tests/doctest/test_<name>.cpp`
2. Add to `doctest_sources` in `meson.build`
3. Rebuild

## Project Structure

```
fds2/
├── src/                 # Core library source
│   ├── mdb.c            # Main LMDB implementation
│   ├── midl.c           # ID list management
│   ├── midl.h           # Internal header
│   └── fds.h            # Public API header
├── tools/               # Utility programs
│   ├── fds_copy.cpp
│   ├── fds_dump.cpp
│   ├── fds_load.cpp
│   ├── fds_drop.cpp
│   ├── fds_stat.cpp
│   └── mplay.c
├── tests/
│   ├── doctest/         # C++ unit tests
│   │   ├── test_main.cpp
│   │   └── test_fds_basic.cpp
│   └── legacy/          # Legacy C tests
│       └── mtest*.c
├── include/             # Third-party headers
│   └── doctest.h
├── docs/                # Documentation
│   ├── man/             # Man pages
│   └── ...
├── build/               # Build outputs (generated)
├── meson.build          # Build configuration
└── please.py            # Task runner
```

## Build Outputs

Located in `build/`:
- `liblmdb.a` - Static library
- `lmdb-0.dll` / `liblmdb.so` - Shared library
- `fds_copy` - Database copy utility
- `mtest*` - Legacy test executables
- `doctest_runner` - Doctest test executable

## Windows Notes

- Some utilities (fds_stat, fds_dump, fds_load, fds_drop) excluded on MSVC due to missing getopt
- please.py auto-detects MSVC toolchain and fixes PATH to avoid Git's link.exe conflict
