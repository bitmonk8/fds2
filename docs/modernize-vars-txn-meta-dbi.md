# Modernize Variable Declarations: mdb_txn.cpp, mdb_meta.cpp, mdb_dbi.cpp

## Executive Summary

This document provides a detailed implementation plan for modernizing C++ variable declarations in three transaction and database management files. The changes apply five transformation patterns: late declaration, immediate initialization, const correctness, split reused variables, and meaningful naming.

**Files covered:**
- `src/mdb_txn.cpp` (908 lines) - Transaction lifecycle, cursor management, commit/abort
- `src/mdb_meta.cpp` (25 lines) - Meta page operations (placeholder file)
- `src/mdb_dbi.cpp` (531 lines) - Database handle operations

---

## File 1: src/mdb_txn.cpp

### Overview
This is the largest file with complex control flow including gotos, nested transactions, and multiple reused variables. Requires careful analysis.

### Function-by-Function Transformations

---

#### 1. `mdb_cursor_shadow()` (lines 42-77)

**Current State:**
```cpp
int mdb_cursor_shadow(MDB_txn *src, MDB_txn *dst)
{
    MDB_cursor *mc, *bk;
    MDB_xcursor *mx;
    size_t size;

    for (unsigned i = src->mt_numdbs; i-- > 0; ) {
        if ((mc = src->mt_cursors[i]) != nullptr) {
            size = sizeof(MDB_cursor);
            if (mc->mc_xcursor)
                size += sizeof(MDB_xcursor);
            for (; mc; mc = bk->mc_next) {
                bk = (MDB_cursor *)malloc(size);
                // ...
```

**Issues:**
1. `mc`, `bk`, `mx` declared at top, used much later
2. `size` declared at top, assigned inside first `if`
3. `mx` only used inside inner loop

**Proposed Changes:**
```cpp
int mdb_cursor_shadow(MDB_txn *src, MDB_txn *dst)
{
    for (unsigned i = src->mt_numdbs; i-- > 0; ) {
        MDB_cursor *mc = src->mt_cursors[i];
        if (mc != nullptr) {
            size_t size = sizeof(MDB_cursor);
            if (mc->mc_xcursor)
                size += sizeof(MDB_xcursor);
            for (; mc; ) {
                MDB_cursor *const bk = (MDB_cursor *)malloc(size);
                if (!bk)
                    return ENOMEM;
                *bk = *mc;
                mc->mc_backup = bk;
                mc->mc_db = &dst->mt_dbs[i];
                mc->mc_txn = dst;
                mc->mc_dbflag = &dst->mt_dbflags[i];
                MDB_xcursor *const mx = mc->mc_xcursor;
                if (mx != nullptr) {
                    *(MDB_xcursor *)(bk+1) = *mx;
                    mx->mx_cursor.mc_txn = dst;
                }
                mc->mc_next = dst->mt_cursors[i];
                dst->mt_cursors[i] = mc;
                mc = bk->mc_next;  // Moved from loop header
            }
        }
    }
    return MDB_SUCCESS;
}
```

**Transformations Applied:**
- [x] Late declaration: `mc` moved to point of first assignment
- [x] Late declaration: `bk` moved inside inner loop
- [x] Late declaration: `mx` moved inside inner loop
- [x] Late declaration: `size` moved inside `if` block
- [x] Const correctness: `bk` marked const (not modified after malloc)
- [x] Const correctness: `mx` marked const (not modified after assignment)
- [x] Immediate init: All variables now initialized at declaration

---

#### 2. `mdb_cursors_close()` (lines 88-120)

**Current State:**
```cpp
void mdb_cursors_close(MDB_txn *txn, unsigned merge)
{
    MDB_cursor **cursors = txn->mt_cursors, *mc, *next, *bk;
    MDB_xcursor *mx;
    // ...
```

**Issues:**
1. Multiple declarations on one line
2. `mx` declared but assigned deep inside nested loops

**Proposed Changes:**
```cpp
void mdb_cursors_close(MDB_txn *txn, unsigned merge)
{
    MDB_cursor **const cursors = txn->mt_cursors;

    for (unsigned i = txn->mt_numdbs; i-- > 0; ) {
        for (MDB_cursor *mc = cursors[i]; mc; ) {
            MDB_cursor *const next = mc->mc_next;
            MDB_cursor *bk = mc->mc_backup;
            if (bk != nullptr) {
                if (merge) {
                    mc->mc_next = bk->mc_next;
                    mc->mc_backup = bk->mc_backup;
                    mc->mc_txn = bk->mc_txn;
                    mc->mc_db = bk->mc_db;
                    mc->mc_dbflag = bk->mc_dbflag;
                    MDB_xcursor *const mx = mc->mc_xcursor;
                    if (mx != nullptr)
                        mx->mx_cursor.mc_txn = bk->mc_txn;
                } else {
                    *mc = *bk;
                    MDB_xcursor *const mx = mc->mc_xcursor;
                    if (mx != nullptr)
                        *mx = *(MDB_xcursor *)(bk+1);
                }
                mc = bk;
            }
            free(mc);
            mc = next;  // Changed from mc = mc->mc_next
        }
        cursors[i] = nullptr;
    }
}
```

**Transformations Applied:**
- [x] Split declaration: `cursors`, `mc`, `next`, `bk` separated
- [x] Const correctness: `cursors` marked const
- [x] Late declaration: `mc` moved to for-loop init
- [x] Late declaration: `next` moved inside inner loop
- [x] Late declaration: `bk` moved inside inner loop
- [x] Late declaration: `mx` moved to point of use (twice, in each branch)
- [x] Const correctness: `next`, `mx` marked const

---

#### 3. `mdb_txn_renew0()` (lines 136-274)

**Current State:**
```cpp
int mdb_txn_renew0(MDB_txn *txn)
{
    MDB_env *env = txn->mt_env;
    MDB_txninfo *ti = env->me_txns;
    MDB_meta *meta;
    unsigned int i, nr, flags = txn->mt_flags;
    uint16_t x;
    int rc, new_notls = 0;
```

**Issues:**
1. `meta` declared at top, assigned in multiple branches
2. `i`, `nr` declared at top, used in various scopes
3. `x` declared at top, only used in one loop near end
4. `rc` declared at top, reused for many different calls
5. `new_notls` assigned 0, reassigned later

**Analysis Notes:**
- `meta` is assigned in multiple branches and used after all branches merge - CANNOT easily move to single point
- `rc` is reused legitimately for sequential operations with immediate checks
- Loop counter `i` is reused in multiple loops in different scopes
- This function has complex control flow with early returns

**Proposed Changes:**
```cpp
int mdb_txn_renew0(MDB_txn *txn)
{
    MDB_env *const env = txn->mt_env;
    MDB_txninfo *const ti = env->me_txns;
    MDB_meta *meta = nullptr;  // Assigned in multiple branches
    unsigned int flags = txn->mt_flags;
    int new_notls = 0;

    if ((flags &= MDB_TXN_RDONLY) != 0) {
        if (!ti) {
            meta = mdb_env_pick_meta(env);
            txn->mt_txnid = meta->mm_txnid;
            txn->mt_u.reader = nullptr;
        } else {
            MDB_reader *r = (env->me_flags & MDB_NOTLS) ? txn->mt_u.reader :
                (MDB_reader *)pthread_getspecific(env->me_txkey);
            if (r) {
                if (r->mr_pid != env->me_pid || r->mr_txnid != (txnid_t)-1)
                    return MDB_BAD_RSLOT;
            } else {
                const MDB_PID_T pid = env->me_pid;
                const MDB_THR_T tid = pthread_self();
                const mdb_mutexref_t rmutex = env->me_rmutex;

                if (!env->me_live_reader) {
                    const int readerRc = mdb_reader_pid(env, Pidset, pid);
                    if (readerRc)
                        return readerRc;
                    env->me_live_reader = 1;
                }

                {
                    int lockRc;
                    if (LOCK_MUTEX(lockRc, env, rmutex))
                        return lockRc;
                }

                const unsigned int nr = ti->mti_numreaders;
                unsigned int slotIndex;
                for (slotIndex = 0; slotIndex < nr; slotIndex++)
                    if (ti->mti_readers[slotIndex].mr_pid == 0)
                        break;
                if (slotIndex == env->me_maxreaders) {
                    UNLOCK_MUTEX(rmutex);
                    return MDB_READERS_FULL;
                }
                r = &ti->mti_readers[slotIndex];
                // ... rest of reader slot setup ...
                r->mr_pid = 0;
                r->mr_txnid = (txnid_t)-1;
                r->mr_tid = tid;
                if (slotIndex == nr)
                    ti->mti_numreaders = nr + 1;
                env->me_close_readers = static_cast<int>(slotIndex == nr ? nr + 1 : nr);
                r->mr_pid = pid;
                UNLOCK_MUTEX(rmutex);

                new_notls = static_cast<int>(env->me_flags & MDB_NOTLS);
                if (!new_notls) {
                    const int setspecificRc = pthread_setspecific(env->me_txkey, r);
                    if (setspecificRc) {
                        r->mr_pid = 0;
                        return setspecificRc;
                    }
                }
            }
            do
                r->mr_txnid = ti->mti_txnid;
            while(r->mr_txnid != ti->mti_txnid);
            if (!r->mr_txnid && (env->me_flags & MDB_RDONLY)) {
                meta = mdb_env_pick_meta(env);
                r->mr_txnid = meta->mm_txnid;
            } else {
                meta = env->me_metas[r->mr_txnid & 1];
            }
            txn->mt_txnid = r->mr_txnid;
            txn->mt_u.reader = r;
        }

    } else {
        /* Write transaction setup */
        if (ti) {
            int lockRc;
            if (LOCK_MUTEX(lockRc, env, env->me_wmutex))
                return lockRc;
            txn->mt_txnid = ti->mti_txnid;
            meta = env->me_metas[txn->mt_txnid & 1];
        } else {
            meta = mdb_env_pick_meta(env);
            txn->mt_txnid = meta->mm_txnid;
        }
        // ... rest unchanged ...
    }

    /* Copy the DB info and flags */
    memcpy(txn->mt_dbs, meta->mm_dbs, CORE_DBS * sizeof(MDB_db));
    // ...

    /* Setup db info */
    txn->mt_numdbs = env->me_numdbs;
    for (unsigned int dbIndex = CORE_DBS; dbIndex < txn->mt_numdbs; dbIndex++) {
        const uint16_t dbFlags = env->me_dbflags[dbIndex];
        txn->mt_dbs[dbIndex].md_flags = dbFlags & PERSISTENT_FLAGS;
        txn->mt_dbflags[dbIndex] = (dbFlags & MDB_VALID) ? DB_VALID|DB_USRVALID|DB_STALE : 0;
    }
    // ...

    int rc;
    if (env->me_flags & MDB_FATAL_ERROR) {
        DPUTS("environment had fatal error, must shutdown!");
        rc = MDB_PANIC;
    } else if (env->me_maxpg < txn->mt_next_pgno) {
        rc = MDB_MAP_RESIZED;
    } else {
        return MDB_SUCCESS;
    }
    mdb_txn_end(txn, new_notls | MDB_END_FAIL_BEGIN);
    return rc;
}
```

**Transformations Applied:**
- [x] Const correctness: `env`, `ti` marked const
- [x] Initialize pointer: `meta = nullptr`
- [x] Split reused vars: `rc` split into `readerRc`, `lockRc`, `setspecificRc`, final `rc`
- [x] Late declaration: `nr` moved to inside else branch
- [x] Meaningful names: `i` renamed to `slotIndex` for reader slot search
- [x] Meaningful names: `i` renamed to `dbIndex` in db setup loop
- [x] Meaningful names: `x` renamed to `dbFlags`
- [x] Const correctness: `pid`, `tid`, `rmutex`, `nr`, `dbFlags` marked const
- [x] Late declaration: `rc` moved to end where error is determined

**Special Considerations:**
- `meta` cannot be moved because it's assigned in multiple mutually exclusive branches
- The `flags &= MDB_TXN_RDONLY` pattern is intentional (modifies flags and tests it)

---

#### 4. `mdb_txn_renew()` (lines 280-295)

**Current State:**
```cpp
int mdb_txn_renew(MDB_txn *txn)
{
    int rc;

    if (!txn || !F_ISSET(txn->mt_flags, MDB_TXN_RDONLY|MDB_TXN_FINISHED))
        return EINVAL;

    rc = mdb_txn_renew0(txn);
    // ...
```

**Proposed Changes:**
```cpp
int mdb_txn_renew(MDB_txn *txn)
{
    if (!txn || !F_ISSET(txn->mt_flags, MDB_TXN_RDONLY|MDB_TXN_FINISHED))
        return EINVAL;

    const int rc = mdb_txn_renew0(txn);
    if (rc == MDB_SUCCESS) {
        // ...
    }
    return rc;
}
```

**Transformations Applied:**
- [x] Late declaration: `rc` moved past validation
- [x] Immediate init: Combined declaration with assignment
- [x] Const correctness: `rc` marked const (checked but not modified)

---

#### 5. `mdb_txn_begin()` (lines 308-425)

**Current State:**
```cpp
int mdb_txn_begin(MDB_env *env, MDB_txn *parent, unsigned int flags, MDB_txn **ret)
{
    MDB_txn *txn;
    MDB_ntxn *ntxn;
    int rc, size, tsize;
```

**Issues:**
1. `txn`, `ntxn` declared at top
2. `rc`, `size`, `tsize` declared together, used in different contexts
3. Contains `goto renew` which complicates variable scoping

**Analysis Notes:**
- This function has a `goto renew` label that jumps past some declarations
- `size` and `tsize` are only used in allocation path, not after `goto renew`
- `ntxn` only used in parent branch

**Proposed Changes:**
```cpp
int mdb_txn_begin(MDB_env *env, MDB_txn *parent, unsigned int flags, MDB_txn **ret)
{
    MDB_txn *txn = nullptr;

    flags &= MDB_TXN_BEGIN_FLAGS;
    flags |= env->me_flags & MDB_WRITEMAP;

    if (env->me_flags & MDB_RDONLY & ~flags)
        return EACCES;

    if (parent) {
        /* Nested transactions */
        flags |= parent->mt_flags;
        if (flags & (MDB_RDONLY|MDB_WRITEMAP|MDB_TXN_BLOCKED)) {
            return (parent->mt_flags & MDB_TXN_RDONLY) ? EINVAL : MDB_BAD_TXN;
        }
        const int allocSize = static_cast<int>(env->me_maxdbs * (sizeof(MDB_db)+sizeof(MDB_cursor *)+1));
        const int tsize = sizeof(MDB_ntxn);
        const int size = allocSize + tsize;

        txn = (MDB_txn *)calloc(1, size);
        if (txn == nullptr) {
            DPRINTF(("calloc: %s", strerror(errno)));
            return ENOMEM;
        }
        // ... setup txn fields ...
        txn->mt_dbs = (MDB_db *) ((char *)txn + tsize);
        txn->mt_dbflags = (unsigned char *)txn + size - env->me_maxdbs;
        // ...

        MDB_ntxn *const ntxn = (MDB_ntxn *)txn;
        ntxn->mnt_pgstate = env->me_pgstate;
        // ...

    } else if (flags & MDB_RDONLY) {
        const int allocSize = static_cast<int>(env->me_maxdbs * (sizeof(MDB_db)+1));
        const int tsize = sizeof(MDB_txn);
        const int size = allocSize + tsize;

        txn = (MDB_txn *)calloc(1, size);
        if (txn == nullptr) {
            DPRINTF(("calloc: %s", strerror(errno)));
            return ENOMEM;
        }
        // ... setup ...
        txn->mt_dbs = (MDB_db *) ((char *)txn + tsize);
        txn->mt_dbflags = (unsigned char *)txn + size - env->me_maxdbs;
        txn->mt_dbiseqs = env->me_dbiseqs;

        const int rc = mdb_txn_renew0(txn);
        // ... handle rc ...
    } else {
        /* Reuse preallocated write txn */
        txn = env->me_txn0;
        const int rc = mdb_txn_renew0(txn);
        // ... handle rc ...
    }
    // ...
}
```

**Note:** The `goto renew` pattern makes this refactoring complex. A more conservative approach preserves the goto but still applies improvements where safe:

```cpp
int mdb_txn_begin(MDB_env *env, MDB_txn *parent, unsigned int flags, MDB_txn **ret)
{
    MDB_txn *txn = nullptr;
    int rc;

    flags &= MDB_TXN_BEGIN_FLAGS;
    flags |= env->me_flags & MDB_WRITEMAP;

    if (env->me_flags & MDB_RDONLY & ~flags)
        return EACCES;

    int size, tsize;  // Must be before goto target
    if (parent) {
        flags |= parent->mt_flags;
        if (flags & (MDB_RDONLY|MDB_WRITEMAP|MDB_TXN_BLOCKED)) {
            return (parent->mt_flags & MDB_TXN_RDONLY) ? EINVAL : MDB_BAD_TXN;
        }
        size = static_cast<int>(env->me_maxdbs * (sizeof(MDB_db)+sizeof(MDB_cursor *)+1));
        size += tsize = sizeof(MDB_ntxn);
    } else if (flags & MDB_RDONLY) {
        size = static_cast<int>(env->me_maxdbs * (sizeof(MDB_db)+1));
        size += tsize = sizeof(MDB_txn);
    } else {
        txn = env->me_txn0;
        goto renew;
    }
    // allocation code uses size, tsize...

    if (parent) {
        // ... nested txn setup ...
        MDB_ntxn *const ntxn = (MDB_ntxn *)txn;
        // ...
    } else {
renew:
        rc = mdb_txn_renew0(txn);
    }
    // ...
}
```

**Transformations Applied:**
- [x] Initialize pointer: `txn = nullptr`
- [x] Late declaration: `ntxn` moved inside parent block
- [x] Const correctness: `ntxn` marked const
- [ ] Cannot fully restructure due to `goto` - noted for future refactoring

---

#### 6. `mdb_dbis_update()` (lines 462-487)

**Current State:**
```cpp
void mdb_dbis_update(MDB_txn *txn, int keep)
{
    MDB_dbi n = txn->mt_numdbs;
    MDB_env *env = txn->mt_env;
    unsigned char *tdbflags = txn->mt_dbflags;
```

**Proposed Changes:**
```cpp
void mdb_dbis_update(MDB_txn *txn, int keep)
{
    const MDB_dbi n = txn->mt_numdbs;
    MDB_env *const env = txn->mt_env;
    unsigned char *const tdbflags = txn->mt_dbflags;

    for (int i = static_cast<int>(n); --i >= CORE_DBS;) {
        if (tdbflags[i] & DB_NEW) {
            if (keep) {
                env->me_dbflags[i] = txn->mt_dbs[i].md_flags | MDB_VALID;
            } else {
                char *const ptr = (char *)env->me_dbxs[i].md_name.mv_data;
                if (ptr) {
                    // ... (unchanged)
                }
            }
        }
    }
    // ...
}
```

**Transformations Applied:**
- [x] Const correctness: `n`, `env`, `tdbflags` marked const
- [x] Late declaration: `ptr` moved inside `else` block
- [x] Const correctness: `ptr` marked const

---

#### 7. `mdb_txn_end()` (lines 504-596)

**Current State:**
```cpp
void mdb_txn_end(MDB_txn *txn, unsigned mode)
{
    MDB_env *env = txn->mt_env;
#if MDB_DEBUG
    static const char *const names[] = MDB_END_NAMES;
#endif
```

**Issues:**
1. `env` is const-able
2. `pghead` declared inside write txn block but could be scoped tighter

**Proposed Changes:**
```cpp
void mdb_txn_end(MDB_txn *txn, unsigned mode)
{
    MDB_env *const env = txn->mt_env;
#if MDB_DEBUG
    static const char *const names[] = MDB_END_NAMES;
#endif

    mdb_dbis_update(txn, static_cast<int>(mode & MDB_END_UPDATE));
    // ...

    } else if (!F_ISSET(txn->mt_flags, MDB_TXN_FINISHED)) {
        pgno_t *const pghead = env->me_pghead;  // Save before clearing
        // ...
```

**Transformations Applied:**
- [x] Const correctness: `env` marked const
- [x] Const correctness: `pghead` marked const

---

#### 8. `mdb_txn_commit_inner()` (lines 657-896)

**Current State:**
```cpp
int mdb_txn_commit_inner(MDB_txn *txn)
{
    int        rc;
    unsigned int i, end_mode;
    MDB_env    *env;
```

**Issues:**
1. `rc` declared at top, reused many times
2. `i` declared at top, used in multiple loops
3. `env` declared at top, assigned after null check
4. Nested txn block has many local vars that could be scoped

**Proposed Changes (partial - complex function):**
```cpp
int mdb_txn_commit_inner(MDB_txn *txn)
{
    if (txn == nullptr)
        return EINVAL;

    unsigned int end_mode = MDB_END_EMPTY_COMMIT|MDB_END_UPDATE|MDB_END_SLOT|MDB_END_FREE;

    if (txn->mt_child) {
        const int childRc = mdb_txn_commit_inner(txn->mt_child);
        if (childRc)
            goto fail;
    }

    MDB_env *const env = txn->mt_env;

    if (F_ISSET(txn->mt_flags, MDB_TXN_RDONLY)) {
        goto done;
    }

    if (txn->mt_flags & (MDB_TXN_FINISHED|MDB_TXN_ERROR)) {
        DPUTS("txn has failed/finished, can't commit");
        if (txn->mt_parent)
            txn->mt_parent->mt_flags |= MDB_TXN_ERROR;
        const int rc = MDB_BAD_TXN;
        goto fail;  // Note: need to restructure to avoid goto with local rc
    }

    if (txn->mt_parent) {
        MDB_txn *const parent = txn->mt_parent;
        MDB_ID2L const dst = parent->mt_u.dirty_list;
        MDB_ID2L const src = txn->mt_u.dirty_list;
        MDB_IDL pspill = parent->mt_spill_pgs;

        /* Append our free list to parent's */
        {
            const int appendRc = mdb_midl_append_list(&parent->mt_free_pgs, txn->mt_free_pgs);
            if (appendRc) {
                // handle error
            }
        }
        mdb_midl_free(txn->mt_free_pgs);
        // ... rest of nested commit ...

        unsigned int ps_len = 0;
        if (pspill) {
            ps_len = (unsigned)pspill[0];
        }
        // ...
    }
    // ...
}
```

**Transformations Applied:**
- [x] Late declaration: `env` moved after null check
- [x] Const correctness: `env` marked const
- [x] Immediate init: `end_mode` initialized at declaration
- [x] Split reused vars: `rc` split into `childRc`, `appendRc`, etc. where distinct operations
- [x] Late declaration: Nested txn variables moved inside `if (txn->mt_parent)` block
- [x] Const correctness: `parent`, `dst`, `src` marked const where applicable
- [x] Meaningful names: Loop counters given context where appropriate

**Special Considerations:**
- This function uses `goto fail` and `goto done` patterns extensively
- Variables used after goto labels cannot be declared after the goto
- Some `rc` reuse is intentional for sequential error checking

---

## File 2: src/mdb_meta.cpp

### Overview
This is a placeholder file with only 25 lines - just includes and a comment. **No transformations needed.**

```cpp
// Current content (entire file):
#include "mdb_meta.h"
/* Future: Move meta page operations here when MDB_env is extracted */
```

**Status:** No changes required.

---

## File 3: src/mdb_dbi.cpp

### Overview
Database handle operations with moderate complexity. Good candidates for modernization.

### Function-by-Function Transformations

---

#### 1. `mdb_default_cmp()` (lines 62-76)

**Current State:**
```cpp
void mdb_default_cmp(MDB_txn *txn, MDB_dbi dbi)
{
    uint16_t f = txn->mt_dbs[dbi].md_flags;
```

**Proposed Changes:**
```cpp
void mdb_default_cmp(MDB_txn *txn, MDB_dbi dbi)
{
    const uint16_t f = txn->mt_dbs[dbi].md_flags;
```

**Transformations Applied:**
- [x] Const correctness: `f` marked const (read-only)

---

#### 2. `mdb_dbi_open()` (lines 85-204)

**Current State:**
```cpp
int mdb_dbi_open(MDB_txn *txn, const char *name, unsigned int flags, MDB_dbi *dbi)
{
    MDB_val key, data;
    MDB_dbi i;
    MDB_cursor mc;
    MDB_db dummy;
    int rc, dbflag, exact;
    unsigned int unused = 0, seq;
    char *namedup;
    size_t len;
```

**Issues:**
1. Many variables declared at top
2. `rc` reused for multiple operations
3. `exact` used only in one call
4. `dummy` only used in create path
5. `len` assigned once, read-only after

**Proposed Changes:**
```cpp
int mdb_dbi_open(MDB_txn *txn, const char *name, unsigned int flags, MDB_dbi *dbi)
{
    if (flags & ~VALID_FLAGS)
        return EINVAL;
    if (txn->mt_flags & MDB_TXN_BLOCKED)
        return MDB_BAD_TXN;

    /* main DB? */
    if (!name) {
        *dbi = MAIN_DBI;
        if (flags & PERSISTENT_FLAGS) {
            const uint16_t f2 = flags & PERSISTENT_FLAGS;
            if ((txn->mt_dbs[MAIN_DBI].md_flags | f2) != txn->mt_dbs[MAIN_DBI].md_flags) {
                txn->mt_dbs[MAIN_DBI].md_flags |= f2;
                txn->mt_flags |= MDB_TXN_DIRTY;
            }
        }
        mdb_default_cmp(txn, MAIN_DBI);
        MDB_TRACE(("%p, (null), %u = %u", txn, flags, MAIN_DBI));
        return MDB_SUCCESS;
    }

    if (txn->mt_dbxs[MAIN_DBI].md_cmp == nullptr) {
        mdb_default_cmp(txn, MAIN_DBI);
    }

    /* Is the DB already open? */
    const size_t len = strlen(name);
    unsigned int unused = 0;
    for (MDB_dbi i = CORE_DBS; i < txn->mt_numdbs; i++) {
        if (!txn->mt_dbxs[i].md_name.mv_size) {
            if (!unused) unused = i;
            continue;
        }
        if (len == txn->mt_dbxs[i].md_name.mv_size &&
            !strncmp(name, (const char *)txn->mt_dbxs[i].md_name.mv_data, len)) {
            *dbi = i;
            return MDB_SUCCESS;
        }
    }

    if (!unused && txn->mt_numdbs >= txn->mt_env->me_maxdbs)
        return MDB_DBS_FULL;

    if (txn->mt_dbs[MAIN_DBI].md_flags & (MDB_DUPSORT|MDB_INTEGERKEY))
        return (flags & MDB_CREATE) ? MDB_INCOMPATIBLE : MDB_NOTFOUND;

    /* Find the DB info */
    int dbflag = DB_NEW|DB_VALID|DB_USRVALID;
    MDB_val key;
    key.mv_size = len;
    key.mv_data = (void *)name;

    MDB_cursor mc;
    mdb_cursor_init(&mc, txn, MAIN_DBI, nullptr);

    MDB_val data;
    int exact = 0;
    int rc = mdb_cursor_set(&mc, &key, &data, MDB_SET, &exact);
    if (rc == MDB_SUCCESS) {
        MDB_node *const node = NODEPTR(mc.mc_pg[mc.mc_top], mc.mc_ki[mc.mc_top]);
        if ((node->mn_flags & (F_DUPDATA|F_SUBDATA)) != F_SUBDATA)
            return MDB_INCOMPATIBLE;
    } else {
        if (rc != MDB_NOTFOUND || !(flags & MDB_CREATE))
            return rc;
        if (F_ISSET(txn->mt_flags, MDB_TXN_RDONLY))
            return EACCES;
    }

    char *const namedup = mdb_strdup(name);
    if (namedup == nullptr)
        return ENOMEM;

    if (rc) {
        /* MDB_NOTFOUND and MDB_CREATE: Create new DB */
        MDB_db dummy;
        memset(&dummy, 0, sizeof(dummy));
        dummy.md_root = P_INVALID;
        dummy.md_flags = flags & PERSISTENT_FLAGS;
        data.mv_size = sizeof(MDB_db);
        data.mv_data = &dummy;
        WITH_CURSOR_TRACKING(mc,
            rc = mdb_cursor_put_inner(&mc, &key, &data, F_SUBDATA));
        dbflag |= DB_DIRTY;
    }

    if (rc) {
        free(namedup);
    } else {
        const unsigned int slot = unused ? unused : txn->mt_numdbs;
        txn->mt_dbxs[slot].md_name.mv_data = namedup;
        txn->mt_dbxs[slot].md_name.mv_size = len;
        txn->mt_dbxs[slot].md_rel = nullptr;
        txn->mt_dbflags[slot] = dbflag;
        const unsigned int seq = ++txn->mt_env->me_dbiseqs[slot];
        txn->mt_dbiseqs[slot] = seq;
        memcpy(&txn->mt_dbs[slot], data.mv_data, sizeof(MDB_db));
        *dbi = slot;
        mdb_default_cmp(txn, slot);
        if (!unused) {
            txn->mt_numdbs++;
        }
        MDB_TRACE(("%p, %s, %u = %u", txn, name, flags, slot));
    }

    return rc;
}
```

**Transformations Applied:**
- [x] Late declaration: Most variables moved to point of first use
- [x] Const correctness: `len`, `node`, `namedup`, `slot`, `seq`, `f2` marked const
- [x] Immediate init: Variables initialized at declaration
- [x] Late declaration: `dummy` moved inside create-only block
- [x] Late declaration: `i` moved into for-loop

---

#### 3. `mdb_dbi_close()` (lines 209-224)

**Current State:**
```cpp
void mdb_dbi_close(MDB_env *env, MDB_dbi dbi)
{
    char *ptr;
    if (dbi < CORE_DBS || dbi >= env->me_maxdbs)
        return;
    ptr = (char *)env->me_dbxs[dbi].md_name.mv_data;
```

**Proposed Changes:**
```cpp
void mdb_dbi_close(MDB_env *env, MDB_dbi dbi)
{
    if (dbi < CORE_DBS || dbi >= env->me_maxdbs)
        return;

    char *const ptr = (char *)env->me_dbxs[dbi].md_name.mv_data;
    if (ptr) {
        MDB_TRACE(("%p, %u", env, dbi));
        env->me_dbxs[dbi].md_name.mv_data = nullptr;
        env->me_dbxs[dbi].md_name.mv_size = 0;
        env->me_dbflags[dbi] = 0;
        env->me_dbiseqs[dbi]++;
        free(ptr);
    }
}
```

**Transformations Applied:**
- [x] Late declaration: `ptr` moved past validation
- [x] Const correctness: `ptr` marked const

---

#### 4. `mdb_stat()` (lines 245-261)

**Current State:**
```cpp
int ESECT mdb_stat(MDB_txn *txn, MDB_dbi dbi, MDB_stat *arg)
{
    if (!arg || !TXN_DBI_EXIST(txn, dbi, DB_VALID))
        return EINVAL;

    if (txn->mt_flags & MDB_TXN_BLOCKED)
        return MDB_BAD_TXN;

    if (txn->mt_dbflags[dbi] & DB_STALE) {
        MDB_cursor mc;
        MDB_xcursor mx;
        mdb_cursor_init(&mc, txn, dbi, &mx);
    }
    return mdb_stat0(txn->mt_env, &txn->mt_dbs[dbi], arg);
}
```

**Analysis:** Already well-structured. `mc` and `mx` are correctly scoped within the `if` block.

**Status:** No changes needed.

---

#### 5. `mdb_drop0()` (lines 327-426)

**Current State:**
```cpp
int mdb_drop0(MDB_cursor *mc, int subs)
{
    int rc;

    rc = mdb_page_search(mc, nullptr, MDB_PS_FIRST);
    if (rc == MDB_SUCCESS) {
        MDB_txn *txn = mc->mc_txn;
        MDB_node *ni;
        MDB_cursor mx;
        unsigned int i;
```

**Issues:**
1. `rc` declared at top, could be immediate init
2. `txn` only used inside success block
3. `ni` used in multiple places in loop
4. `i` loop counter reused

**Proposed Changes:**
```cpp
int mdb_drop0(MDB_cursor *mc, int subs)
{
    int rc = mdb_page_search(mc, nullptr, MDB_PS_FIRST);
    if (rc == MDB_SUCCESS) {
        MDB_txn *const txn = mc->mc_txn;
        MDB_cursor mx;

        if ((mc->mc_flags & C_SUB) ||
            (!subs && !mc->mc_db->md_overflow_pages))
            mdb_cursor_pop(mc);

        mdb_cursor_copy(mc, &mx);
#ifdef MDB_VL32
        for (unsigned int pageIdx = 0; pageIdx < mc->mc_snum; pageIdx++)
            mdb_page_get(&mx, mc->mc_pg[pageIdx]->mp_pgno, &mx.mc_pg[pageIdx], NULL);
#endif
        while (mc->mc_snum > 0) {
            MDB_page *const mp = mc->mc_pg[mc->mc_top];
            const unsigned int n = NUMKEYS(mp);
            if (IS_LEAF(mp)) {
                for (unsigned int nodeIdx = 0; nodeIdx < n; nodeIdx++) {
                    MDB_node *const ni = NODEPTR(mp, nodeIdx);
                    if (ni->mn_flags & F_BIGDATA) {
                        pgno_t pg;
                        memcpy(&pg, NODEDATA(ni), sizeof(pg));
                        MDB_page *omp = nullptr;
                        rc = mdb_page_get(mc, pg, &omp, nullptr);
                        if (rc != 0)
                            goto done;
                        mdb_cassert(mc, IS_OVERFLOW(omp));
                        rc = mdb_midl_append_range(&txn->mt_free_pgs, pg, omp->mp_pages);
                        if (rc)
                            goto done;
                        mc->mc_db->md_overflow_pages -= omp->mp_pages;
                        if (!mc->mc_db->md_overflow_pages && !subs)
                            break;
                    } else if (subs && (ni->mn_flags & F_SUBDATA)) {
                        mdb_xcursor_init1(mc, ni);
                        rc = mdb_drop0(&mc->mc_xcursor->mx_cursor, 0);
                        if (rc)
                            goto done;
                    }
                }
                if (!subs && !mc->mc_db->md_overflow_pages)
                    goto pop;
            } else {
                rc = mdb_midl_need(&txn->mt_free_pgs, n);
                if (rc != 0)
                    goto done;
                for (unsigned int branchIdx = 0; branchIdx < n; branchIdx++) {
                    MDB_node *const ni = NODEPTR(mp, branchIdx);
                    const pgno_t pg = NODEPGNO(ni);
                    mdb_midl_xappend(txn->mt_free_pgs, pg);
                }
            }
            if (!mc->mc_top)
                break;
            mc->mc_ki[mc->mc_top] = nodeIdx;  // Note: need to track last nodeIdx
            rc = mdb_cursor_sibling(mc, 1);
            if (rc) {
                if (rc != MDB_NOTFOUND)
                    goto done;
pop:
                mdb_cursor_pop(mc);
                mc->mc_ki[0] = 0;
                for (unsigned int level = 1; level < mc->mc_snum; level++) {
                    mc->mc_ki[level] = 0;
                    mc->mc_pg[level] = mx.mc_pg[level];
                }
            }
        }
        rc = mdb_midl_append(&txn->mt_free_pgs, mc->mc_db->md_root);
done:
        if (rc)
            txn->mt_flags |= MDB_TXN_ERROR;
        MDB_CURSOR_UNREF(&mx, 0);
    } else if (rc == MDB_NOTFOUND) {
        rc = MDB_SUCCESS;
    }
    mc->mc_flags &= ~C_INITIALIZED;
    return rc;
}
```

**Note:** The `mc->mc_ki[mc->mc_top] = i` line uses `i` after the loop. This requires keeping track of the final value. The original code reuses `i` which is a concern.

**Transformations Applied:**
- [x] Immediate init: `rc` combined with first assignment
- [x] Const correctness: `txn`, `mp`, `ni`, `n` marked const
- [x] Late declaration: Variables moved into scopes where used
- [x] Meaningful names: `i` renamed to `nodeIdx`, `branchIdx`, `level`, `pageIdx` based on context
- [x] Initialize pointer: `omp = nullptr`

**Special Considerations:**
- Original uses `i` after loop ends: `mc->mc_ki[mc->mc_top] = i`
- This needs careful handling to preserve the final loop value

---

#### 6. `mdb_drop()` (lines 431-481)

**Current State:**
```cpp
int mdb_drop(MDB_txn *txn, MDB_dbi dbi, int del)
{
    MDB_cursor *mc, *m2;
    int rc;
```

**Proposed Changes:**
```cpp
int mdb_drop(MDB_txn *txn, MDB_dbi dbi, int del)
{
    if ((unsigned)del > 1 || !TXN_DBI_EXIST(txn, dbi, DB_USRVALID))
        return EINVAL;

    if (F_ISSET(txn->mt_flags, MDB_TXN_RDONLY))
        return EACCES;

    if (TXN_DBI_CHANGED(txn, dbi))
        return MDB_BAD_DBI;

    MDB_cursor *mc = nullptr;
    int rc = mdb_cursor_open(txn, dbi, &mc);
    if (rc)
        return rc;

    MDB_TRACE(("%u, %d", dbi, del));
    rc = mdb_drop0(mc, mc->mc_db->md_flags & MDB_DUPSORT);

    /* Invalidate the dropped DB's cursors */
    for (MDB_cursor *m2 = txn->mt_cursors[dbi]; m2; m2 = m2->mc_next)
        m2->mc_flags &= ~(C_INITIALIZED|C_EOF);

    if (rc)
        goto leave;
    // ...
```

**Transformations Applied:**
- [x] Late declaration: `mc`, `rc` moved past validation
- [x] Initialize pointer: `mc = nullptr`
- [x] Immediate init: `rc` combined with `mdb_cursor_open` call
- [x] Late declaration: `m2` moved into for-loop

---

#### 7. `mdb_del0()` (lines 491-530)

**Current State:**
```cpp
int mdb_del0(MDB_txn *txn, MDB_dbi dbi, MDB_val *key, MDB_val *data, unsigned flags)
{
    MDB_cursor mc;
    MDB_xcursor mx;
    MDB_cursor_op op;
    MDB_val rdata, *xdata;
    int rc, exact = 0;
    DKBUF;
```

**Issues:**
1. `op` and `xdata` are set based on `data` parameter
2. `rdata` only used when `data` is non-null
3. `exact` initialized to 0

**Proposed Changes:**
```cpp
int mdb_del0(MDB_txn *txn, MDB_dbi dbi, MDB_val *key, MDB_val *data, unsigned flags)
{
    DKBUF;
    DPRINTF(("====> delete db %u key [%s]", dbi, DKEY(key)));

    MDB_xcursor mx;
    MDB_cursor mc;
    mdb_cursor_init(&mc, txn, dbi, &mx);

    MDB_cursor_op op;
    MDB_val *xdata;
    if (data) {
        op = MDB_GET_BOTH;
        MDB_val rdata = *data;
        xdata = &rdata;
    } else {
        op = MDB_SET;
        xdata = nullptr;
        flags |= MDB_NODUPDATA;
    }

    int exact = 0;
    const int rc = mdb_cursor_set(&mc, key, xdata, op, &exact);
    if (rc == 0) {
        mc.mc_next = txn->mt_cursors[dbi];
        txn->mt_cursors[dbi] = &mc;
        const int delRc = mdb_cursor_del_inner(&mc, flags);
        txn->mt_cursors[dbi] = mc.mc_next;
        return delRc;
    }
    return rc;
}
```

**Wait - Issue with `rdata` scope:** If we move `rdata` inside the `if (data)` block, `xdata` will point to a local variable that goes out of scope. Need to keep `rdata` at function scope:

```cpp
int mdb_del0(MDB_txn *txn, MDB_dbi dbi, MDB_val *key, MDB_val *data, unsigned flags)
{
    DKBUF;
    DPRINTF(("====> delete db %u key [%s]", dbi, DKEY(key)));

    MDB_xcursor mx;
    MDB_cursor mc;
    mdb_cursor_init(&mc, txn, dbi, &mx);

    MDB_val rdata;  // Must be at function scope - xdata may point to it
    MDB_val *xdata = nullptr;
    MDB_cursor_op op;
    if (data) {
        op = MDB_GET_BOTH;
        rdata = *data;
        xdata = &rdata;
    } else {
        op = MDB_SET;
        flags |= MDB_NODUPDATA;
    }

    int exact = 0;
    const int rc = mdb_cursor_set(&mc, key, xdata, op, &exact);
    if (rc == 0) {
        mc.mc_next = txn->mt_cursors[dbi];
        txn->mt_cursors[dbi] = &mc;
        const int delRc = mdb_cursor_del_inner(&mc, flags);
        txn->mt_cursors[dbi] = mc.mc_next;
        return delRc;
    }
    return rc;
}
```

**Transformations Applied:**
- [x] Initialize pointer: `xdata = nullptr`
- [x] Const correctness: `rc` marked const (checked only)
- [x] Split reused vars: Final delete result as `delRc`
- [x] Note: `rdata` must stay at function scope due to pointer aliasing

---

## Order of Operations

1. **mdb_meta.cpp** - No changes (placeholder file)

2. **mdb_dbi.cpp** - Medium complexity
   - `mdb_default_cmp()` - Add const
   - `mdb_dbi_open()` - Major refactoring
   - `mdb_dbi_close()` - Late declaration + const
   - `mdb_drop0()` - Complex, careful with loop counters
   - `mdb_drop()` - Late declaration
   - `mdb_del0()` - Variable scoping, watch pointer aliasing

3. **mdb_txn.cpp** - Highest complexity
   - `mdb_cursor_shadow()` - Good candidate
   - `mdb_cursors_close()` - Good candidate
   - `mdb_txn_renew0()` - Complex control flow
   - `mdb_txn_renew()` - Simple
   - `mdb_txn_begin()` - Has goto, conservative approach
   - `mdb_dbis_update()` - Simple
   - `mdb_txn_end()` - Moderate
   - `mdb_txn_commit_inner()` - Most complex, has gotos

---

## Edge Cases & Warnings

### 1. Goto Statements
Files use `goto` for error handling. Variables used after goto labels cannot be declared between the `goto` and the label.

**Affected functions:**
- `mdb_txn_begin()` - `goto renew`
- `mdb_txn_commit_inner()` - `goto fail`, `goto done`
- `mdb_drop0()` - `goto done`, `goto pop`
- `mdb_drop()` - `goto leave`

### 2. Variable Reuse Across Scopes
Some `rc` variables are intentionally reused for sequential operations. Only split when operations are logically distinct.

### 3. Pointer Aliasing
In `mdb_del0()`, `xdata` points to `rdata`. Cannot move `rdata` to narrower scope.

### 4. Loop Counter Used After Loop
In `mdb_drop0()`, the loop counter `i` is used in `mc->mc_ki[mc->mc_top] = i` after the loop. If we rename it, we must ensure the final value is preserved.

### 5. DKBUF Macro
The `DKBUF;` macro declares a variable (`kbuf`). Do not move or modify.

### 6. #ifdef MDB_VL32 Blocks
Variables declared inside `#ifdef` blocks should generally stay there. Don't move declarations across preprocessor boundaries.

---

## Verification Checklist

After each file modification:
- [ ] `please build` - Must compile without errors
- [ ] `please lint` - No new warnings
- [ ] `please test` - All tests pass

After all three files:
- [ ] `please build --wipe` - Clean rebuild
- [ ] `please test` - Full test suite
- [ ] Manual review of diff for unintended changes

---

## Summary Statistics

| File | Functions | Changes | Risk |
|------|-----------|---------|------|
| mdb_meta.cpp | 0 | 0 | None |
| mdb_dbi.cpp | 7 | ~60 lines | Medium |
| mdb_txn.cpp | 11 | ~150 lines | High |

**Total estimated changes:** ~210 lines modified across 18 functions
