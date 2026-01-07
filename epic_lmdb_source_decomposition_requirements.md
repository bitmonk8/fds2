# LMDB Source File Decomposition

## Why

The main source file `src/mdb.cpp` is 11,759 lines - far exceeding the 1000-line target.
This makes the code hard to navigate, understand, and maintain.
Decomposing into logical modules improves maintainability and enables better IDE support.

## What

Decompose the monolithic `mdb.cpp` into ~15 focused modules, each under 1000 lines:
- Infrastructure: mdb_internal.h, mdb_platform, mdb_util
- Low-dependency: mdb_lock, mdb_meta, mdb_freelist
- Core: mdb_page, mdb_node, mdb_btree
- High-level: mdb_txn, mdb_cursor, mdb_xcursor, mdb_env
- API layer: mdb_dbi, mdb_data, mdb_copy

## Success Criteria

- [ ] No `.cpp` file in `src/` exceeds 1000 lines
- [ ] Every `.cpp` file in `src/` has a corresponding `.h` file (excluding tools/tests)
- [ ] Every `.h` file in `src/` has a corresponding `.cpp` file (excluding public `lmdb.h`)
- [ ] All existing tests pass (`please test`)
- [ ] Build succeeds (`please build`)
- [ ] Public API (`lmdb.h`) remains unchanged
- [ ] No functional changes to library behavior
- [ ] Each major struct/enum type gets its own `.h/.cpp` pair containing the type definition, function declarations, and implementations
- [ ] Functions not associated with a specific type are grouped logically into separate `.h/.cpp` utility file pairs
- [ ] Build system (`meson.build`) is updated to compile all new source files
