# C Modernization Opportunities

Legacy C patterns in the codebase and their modern counterparts.

---

## 1. Variable Declarations at Block Start

### Pattern
Variables declared at start of block, used later (C89 style).

### Modern Alternative
Declare at point of first use, minimizing scope (C99+).

### Examples

**mdb_cursor.cpp** - Loop counter declared before loop:
```cpp
// Current
unsigned int i = 0;
for (i = 0; i < count; i++) { ... }

// Modern
for (unsigned int i = 0; i < count; ++i) { ... }
```

**mdb_env.cpp** - Variables at function start:
```cpp
// Current
int rc;
MDB_txn *txn;
// ... 50 lines later
rc = mdb_txn_begin(...);

// Modern
int rc = mdb_txn_begin(...);
```

---

## 2. Goto-Based Error Handling

### Pattern
`goto` labels for cleanup on error paths. 25+ instances in mdb_btree.cpp, mdb_copy.cpp, mdb_cursor.cpp.

### Modern Alternative
RAII classes for automatic cleanup with early returns. Error codes retained, no exceptions.

### Example

**mdb_btree.cpp:429-690**:
```cpp
// Current
int rc = 0;
MDB_page *mp = NULL;

rc = mdb_page_get(..., &mp, ...);
if (rc)
    goto done;

rc = mdb_node_add(...);
if (rc)
    goto done;

done:
    if (mp)
        mdb_page_free(..., mp);
    return rc;
```

```cpp
// Modern (RAII)
struct PageGuard {
    MDB_env* env;
    MDB_page* page = nullptr;
    ~PageGuard() { if (page) mdb_page_free(env, page); }
};

int func(MDB_env* env) {
    PageGuard guard{env};

    int rc = mdb_page_get(..., &guard.page, ...);
    if (rc) return rc;

    rc = mdb_node_add(...);
    if (rc) return rc;  // guard cleans up automatically

    return 0;
}
```

---

## 3. Volatile to Atomic (Trivial Cases)

### Pattern
`volatile` for inter-thread visibility within a single process.

### Modern Alternative
`std::atomic<T>` - proper synchronization semantics.

### Examples

**mdb_copy.h:61** - Error flag between copy threads:
```cpp
// Current
volatile int mc_error;

// Modern
std::atomic<int> mc_error;
```

**mdb_env.h:59** - Per-process reader tracking:
```cpp
// Current
volatile int me_close_readers;

// Modern
std::atomic<int> me_close_readers;
```

Both are single-process, inter-thread fields. Direct replacement.

---

## 4. Typedef Struct Pattern

### Pattern
`typedef struct Name { ... } Name;` - redundant in C++.

### Modern Alternative
Direct `struct Name { ... };` definitions.

### Examples

**lmdb.h:296-299**:
```cpp
// Current
typedef struct MDB_val {
    size_t   mv_size;
    void    *mv_data;
} MDB_val;

// Modern
struct MDB_val {
    size_t mv_size;
    void* mv_data;
};
```

**mdb_lock.h:39,57,85,118** - Similar typedef patterns.

