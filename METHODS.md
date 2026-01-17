# C++ Freestanding Functions to Member Functions Migration

## Overview

This document discusses migrating FDS2 from freestanding functions in the `fds::` namespace to member functions on C++ classes.

## Current State

The existing API uses freestanding functions in the `fds::` namespace:
```cpp
fds::db_create(fds::db **env);
fds::db_open(fds::db *env, const char *path, unsigned int flags, fds::mode_t mode);
fds::txn_begin(fds::db *env, fds::txn *parent, unsigned int flags, fds::txn **txn);
fds::get(fds::txn *txn, fds::tid dbi, fds::val *key, fds::val *data);
fds::put(fds::txn *txn, fds::tid dbi, fds::val *key, fds::val *data, unsigned int flags);
fds::cursor_open(fds::txn *txn, fds::tid dbi, fds::cursor **cursor);
```

## Target State

Member functions on C++ classes:
```cpp
fds::db env;  // or: auto env = fds::db::create();
env.open(path, flags, mode);
auto txn = env.begin_txn(parent, flags);
txn.get(dbi, key, data);
txn.put(dbi, key, data, flags);
auto cursor = txn.open_cursor(dbi);
```

## Type Categories

### 1. Opaque Types (forward-declared in fds.h, defined internally)

These structs are declared but not defined in the public header:

| Type | Declaration | Definition | Related Functions |
|------|-------------|------------|-------------------|
| `fds::db` | `fds.h` | `env.h` | `db_create`, `db_open`, `db_close`, `db_copy`, `db_sync`, `db_stat`, `db_info`, `db_set_*`, `db_get_*`, `table_close`, `reader_list`, `reader_check` |
| `fds::txn` | `fds.h` | `txn.h` | `txn_begin`, `txn_commit`, `txn_abort`, `txn_reset`, `txn_renew`, `txn_db`, `txn_id`, `table_open`, `table_stat`, `table_flags`, `table_drop`, `set_compare`, `set_dupsort`, `set_relfunc`, `set_relctx`, `get`, `put`, `del`, `cmp`, `dcmp` |
| `fds::cursor` | `fds.h` | `cursor.h` | `cursor_open`, `cursor_close`, `cursor_renew`, `cursor_txn`, `cursor_tid`, `cursor_get`, `cursor_put`, `cursor_del`, `cursor_count` |

**Challenge**: Member functions require the class definition to be visible. Users including only `fds.h` cannot call member functions on opaque types.

**Solution**: Introduce handle classes that wrap pointers to the opaque types.

```cpp
// In fds.h - handle class wraps pointer to opaque type
namespace fds {

struct db;  // forward declaration (existing)

class db_handle {
    db* ptr_;
public:
    // Member functions declared here
    int open(const char* path, unsigned int flags, mode_t mode);
    int close();
    int sync(int force);
    txn_handle begin_txn(txn_handle* parent, unsigned int flags);
    // ...
};

}  // namespace fds
```

```cpp
// In fds.cpp (new file) - implementations forward to freestanding functions
#include "fds.h"
#include "env.h"  // internal: provides db definition

namespace fds {

int db_handle::open(const char* path, unsigned int flags, mode_t mode) {
    return db_open(ptr_, path, flags, mode);
}

int db_handle::close() {
    db_close(ptr_);
    ptr_ = nullptr;
    return 0;
}

// ...

}  // namespace fds
```

**Benefits**:
- Users include only `fds.h`, call member functions
- Opaque types remain opaque
- Implementation details stay in internal headers

**Design Decisions**:

| Aspect | Decision | Rationale |
|--------|----------|-----------|
| Naming | `db_handle`, `txn_handle`, `cursor_handle` | `_handle` suffix makes it clear these are lightweight wrappers, reduces confusion with internal types |
| Ownership | Non-owning (user calls close explicitly) | RAII not yet implemented in FDS; revisit when RAII is in place |
| Return style | Output references (e.g., `begin_txn(..., txn_handle& out)`) | Error codes still used; required params use references not pointers |
| Freestanding functions | Remove entirely | Clean break, no deprecated API maintenance burden |
| Callbacks | Keep existing function pointer types | Modernization (std::function etc.) is a separate project |

**Handle Class Semantics**:

```cpp
class db_handle {
    db* ptr_ = nullptr;

    // Private: only FDS internals can construct from raw pointer
    explicit db_handle(db* p) : ptr_(p) {}
    friend struct db;  // internal code can access

public:
    // Users can:
    db_handle() = default;                              // default construct (null state)
    db_handle(const db_handle&) = default;              // copy construct
    db_handle& operator=(const db_handle&) = default;   // copy assign

    // Pointer-like behavior:
    explicit operator bool() const { return ptr_ != nullptr; }
    bool operator==(const db_handle& o) const { return ptr_ == o.ptr_; }
    bool operator!=(const db_handle& o) const { return ptr_ != o.ptr_; }
    bool operator<(const db_handle& o) const { return ptr_ < o.ptr_; }
    // ... other comparison operators

    // Users cannot:
    // - Construct from raw pointer (private constructor)
    // - Access underlying pointer (no get() or operator->)
    // - Move (not needed, non-owning)
};
```

**Creation Pattern**:

Functions that take a handle as their first parameter become members of that handle class. Only the root creation function remains freestanding:

```cpp
// Freestanding: only db_create (no existing handle to call it on)
int db_create(db_handle& env);

// Members: take handle as first param → become members
// db_handle::begin_txn()   - was txn_begin(db*, ...)
// txn_handle::open_cursor() - was cursor_open(txn*, ...)
// txn_handle::open_table()  - was table_open(txn*, ...)

// Usage:
db_handle env;
int rc = db_create(env);                    // freestanding (root)
rc = env.open(path, flags, mode);           // member

txn_handle txn;
rc = env.begin_txn(nullptr, 0, txn);        // member of db_handle

cursor_handle cur;
rc = txn.open_cursor(dbi, cur);             // member of txn_handle
```

**API Boundary Rules**:

| Context | Rule |
|---------|------|
| Public API returns | Handles only, never raw pointers |
| Public API parameters | Handles only, never raw pointers |
| Internal code | Converts handle → raw pointer immediately at boundary |
| Internal code | Can construct handles from raw pointers (via friendship) |

**Handle Classes to Introduce**:

| Handle Class | Wraps | Key Methods |
|--------------|-------|-------------|
| `db_handle` | `db*` | `create`, `open`, `close`, `sync`, `copy`, `stat`, `info`, `set_mapsize`, `set_max_readers`, `set_max_tables`, `get_max_keysize`, `begin_txn` |
| `txn_handle` | `txn*` | `commit`, `abort`, `reset`, `renew`, `db`, `id`, `open_table`, `get`, `put`, `del`, `open_cursor` |
| `cursor_handle` | `cursor*` | `close`, `renew`, `txn`, `tid`, `get`, `put`, `del`, `count` |

### 2. Non-Opaque Types (fully defined in fds.h)

These types are fully visible to users:

| Type | Kind | Related Functions |
|------|------|-------------------|
| `fds::val` | struct | None currently |
| `fds::stat` | struct | Filled by `db_stat`, `table_stat` |
| `fds::dbinfo` | struct | Filled by `db_info` |
| `fds::tid` | typedef (`unsigned int`) | Used as parameter, not a class |
| `fds::CursorOp` | enum class | Used as parameter |
| `fds::Error` | enum class | Returned by functions |
| `fds::DbFlags`, `fds::TableFlags`, `fds::WriteFlags`, `fds::CopyFlags` | enum classes | Used as parameters |

**Opportunity**: `fds::val` could gain utility member functions (e.g., `data()`, `size()`, construction helpers).

---

## Resolved Questions

| Question | Decision |
|----------|----------|
| Backward compatibility | Remove freestanding functions entirely |
| Naming convention | snake_case (e.g., `begin_txn`, `open_table`) |
| Resource management | Non-owning handles for now; RAII deferred |
| Header organization | Handle classes in `fds.h`, implementations in new `fds.cpp` |

## Open Questions

1. **Error handling**: Continue with return codes, or adopt exceptions/std::expected? (Deferred)
2. **`fds::val` improvements**: Add member functions like `data()`, `size()`, constructors?

## Migration Strategy

1. Create `src/fds.cpp` (new file)
2. Add `db_handle` class to `fds.h` with method declarations
3. Implement `db_handle` methods in `fds.cpp` (forwarding to freestanding functions)
4. Update tests/tools to use `db_handle`
5. Remove freestanding `db_*` functions from `fds.h`
6. Repeat for `txn_handle`
7. Repeat for `cursor_handle`
8. Clean up: remove orphaned function declarations

## Notes

- Internal code can continue using `db*`, `txn*`, `cursor*` directly
- Handle classes are purely a public API concern
- Future RAII work will modify handle classes to own their pointers
