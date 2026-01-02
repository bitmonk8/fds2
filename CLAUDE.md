# FDS2 - LMDB Fork

Fork of LMDB (Lightning Memory-Mapped Database) - a fast, compact key-value store using memory-mapped files.

## Building

```
please build            # Incremental build
please build --wipe     # Clean rebuild
please build --release  # Release build
```

Requires: Python 3, Meson, Ninja, MSVC (Windows) or GCC/Clang (Unix)

## Project Structure

- `mdb.c`, `midl.c` - Core library source
- `lmdb.h` - Public API header
- `mdb_*.c` - Utility programs (mdb_stat, mdb_copy, etc.)
- `mtest*.c` - Test programs
- `meson.build` - Build configuration
- `please.py` - Task runner

## Build Outputs

Located in `build/`:
- `liblmdb.a` - Static library
- `lmdb-0.dll` / `liblmdb.so` - Shared library
- `mdb_copy` - Database copy utility
- `mtest` - Test executables

## Windows Notes

- Some utilities (mdb_stat, mdb_dump, mdb_load, mdb_drop) excluded on MSVC due to missing getopt
- please.py auto-detects MSVC toolchain and fixes PATH to avoid Git's link.exe conflict
