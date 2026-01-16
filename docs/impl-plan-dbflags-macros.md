# Implementation Plan: Replace DbFlags Macros with fds::DbFlags Enum Equivalents

## Executive Summary

This document provides a detailed implementation plan for replacing DbFlags macro usages (`FDS_RDONLY`, `FDS_WRITEMAP`, `FDS_NOSYNC`, etc.) with their `fds::DbFlags` enum class equivalents in all `src/*.cpp` files.

**Scope:** ~87 macro usages across 7 files
**Files Affected:** env.cpp, txn.cpp, page.cpp, freelist.cpp, copy.cpp, cursor.cpp

---

## 1. Current State Analysis

### 1.1 Macro Definitions (from fds.h, lines 315-337)

```cpp
#define FDS_FIXEDMAP      0x01
#define FDS_NOSUBDIR      0x4000
#define FDS_NOSYNC        0x10000
#define FDS_RDONLY        0x20000
#define FDS_NOMETASYNC    0x40000
#define FDS_WRITEMAP      0x80000
#define FDS_MAPASYNC      0x100000
#define FDS_NOTLS         0x200000
#define FDS_NOLOCK        0x400000
#define FDS_NORDAHEAD     0x800000
#define FDS_NOMEMINIT     0x1000000
#define FDS_PREVSNAPSHOT  0x2000000
```

### 1.2 Enum Class Definition (from fds.h, lines 1531-1545)

```cpp
enum class DbFlags : unsigned int {
    None         = 0,
    FixedMap     = 0x01,
    NoSubDir     = 0x4000,
    NoSync       = 0x10000,
    RdOnly       = 0x20000,
    NoMetaSync   = 0x40000,
    WriteMap     = 0x80000,
    MapAsync     = 0x100000,
    NoTls        = 0x200000,
    NoLock       = 0x400000,
    NoRdAhead    = 0x800000,
    NoMemInit    = 0x1000000,
    PrevSnapshot = 0x2000000
};
```

### 1.3 Mapping Table

| Macro | Enum Equivalent | Value |
|-------|-----------------|-------|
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

---

## 2. Detailed Changes by File

### 2.1 env.cpp (~45 usages)

#### Line 378 (Comment)
```cpp
// Before:
// Filename suffixes [datafile,lockfile][without,with FDS_NOSUBDIR]

// After:
// Filename suffixes [datafile,lockfile][without,with DbFlags::NoSubDir]
```

#### Line 387 (Comment)
```cpp
// Before:
// Internal: With FDS_NOSUBDIR|FDS_NOLOCK, uses path directly

// After:
// Internal: With DbFlags::NoSubDir|DbFlags::NoLock, uses path directly
```

#### Line 392
```cpp
// Before:
const int no_suffix = F_ISSET(envflags, FDS_NOSUBDIR|FDS_NOLOCK);

// After:
const int no_suffix = F_ISSET(envflags, static_cast<unsigned>(fds::DbFlags::NoSubDir) | static_cast<unsigned>(fds::DbFlags::NoLock));
```

#### Line 440 (Comment)
```cpp
// Before:
// Internal: Appends appropriate suffix to fname (data.mdb or lock.mdb based on FDS_NOSUBDIR).

// After:
// Internal: Appends appropriate suffix to fname (data.mdb or lock.mdb based on DbFlags::NoSubDir).
```

#### Line 461
```cpp
// Before:
fds_suffixes[which==fds::internal::FDS_O_LOCKS][F_ISSET(env->me_flags, FDS_NOSUBDIR)]);

// After:
fds_suffixes[which==fds::internal::FDS_O_LOCKS][F_ISSET(env->me_flags, static_cast<unsigned>(fds::DbFlags::NoSubDir))]);
```

#### Line 608
```cpp
// Before:
if (flags & FDS_WRITEMAP) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
```

#### Line 612
```cpp
// Before:
if (flags & FDS_RDONLY) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) {
```

#### Line 652
```cpp
// Before:
if (flags & FDS_NOSYNC)

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::NoSync))
```

#### Line 664
```cpp
// Before:
if (flags & FDS_WRITEMAP) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
```

#### Line 676
```cpp
// Before:
if (flags & FDS_NORDAHEAD) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::NoRdAhead)) {
```

#### Line 741
```cpp
// Before:
void *const old = (env->me_flags & FDS_FIXEDMAP) ? env->me_map : nullptr;

// After:
void *const old = (env->me_flags & static_cast<unsigned>(fds::DbFlags::FixedMap)) ? env->me_map : nullptr;
```

#### Line 796 (Comment)
```cpp
// Before:
// Changeable flags: FDS_NOSYNC, FDS_NOMETASYNC, FDS_MAPASYNC, FDS_NOMEMINIT.

// After:
// Changeable flags: DbFlags::NoSync, DbFlags::NoMetaSync, DbFlags::MapAsync, DbFlags::NoMemInit.
```

#### Line 1159
```cpp
// Before:
if (flags & FDS_WRITEMAP) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
```

#### Line 1170
```cpp
// Before:
if (!(flags & (FDS_NOMETASYNC|FDS_NOSYNC))) {

// After:
if (!(flags & (static_cast<unsigned>(fds::DbFlags::NoMetaSync) | static_cast<unsigned>(fds::DbFlags::NoSync)))) {
```

#### Line 1172
```cpp
// Before:
int sync_flags = (env->me_flags & FDS_MAPASYNC) ? MS_ASYNC : MS_SYNC;

// After:
int sync_flags = (env->me_flags & static_cast<unsigned>(fds::DbFlags::MapAsync)) ? MS_ASYNC : MS_SYNC;
```

#### Line 1203 (Comment)
```cpp
// Before:
/* Write to the SYNC fd unless FDS_NOSYNC/FDS_NOMETASYNC.

// After:
/* Write to the SYNC fd unless DbFlags::NoSync/DbFlags::NoMetaSync.
```

#### Line 1207
```cpp
// Before:
const HANDLE mfd = (flags & (FDS_NOSYNC|FDS_NOMETASYNC)) ? env->me_fd : env->me_mfd;

// After:
const HANDLE mfd = (flags & (static_cast<unsigned>(fds::DbFlags::NoSync) | static_cast<unsigned>(fds::DbFlags::NoMetaSync))) ? env->me_fd : env->me_mfd;
```

#### Line 1263 (Comment)
```cpp
// Before:
// Internal: Compares mm_txnid of both meta pages. FDS_PREVSNAPSHOT flag inverts selection

// After:
// Internal: Compares mm_txnid of both meta pages. DbFlags::PrevSnapshot flag inverts selection
```

#### Line 1270
```cpp
// Before:
((env->me_flags & FDS_PREVSNAPSHOT) != 0) ];

// After:
((env->me_flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot)) != 0) ];
```

#### Line 1281 (Comment)
```cpp
// Before:
// Internal: WRITEMAP uses msync (MS_ASYNC if FDS_MAPASYNC and !force, else MS_SYNC).

// After:
// Internal: WRITEMAP uses msync (MS_ASYNC if DbFlags::MapAsync and !force, else MS_SYNC).
```

#### Line 1287
```cpp
// Before:
if (env->me_flags & FDS_RDONLY)

// After:
if (env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly))
```

#### Line 1291
```cpp
// Before:
|| !(env->me_flags & FDS_NOSYNC)

// After:
|| !(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoSync))
```

#### Line 1294
```cpp
// Before:
if (env->me_flags & FDS_WRITEMAP) {

// After:
if (env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
```

#### Line 1295
```cpp
// Before:
const int flags = ((env->me_flags & FDS_MAPASYNC) && !force)

// After:
const int flags = ((env->me_flags & static_cast<unsigned>(fds::DbFlags::MapAsync)) && !force)
```

#### Line 1322-1323 (Comments)
```cpp
// Before:
// Public: API function. force=1 always syncs; force=0 syncs only if FDS_NOSYNC not set.
//         Returns 0 on success, EACCES if read-only. Call after commits if using FDS_NOSYNC.

// After:
// Public: API function. force=1 always syncs; force=0 syncs only if DbFlags::NoSync not set.
//         Returns 0 on success, EACCES if read-only. Call after commits if using DbFlags::NoSync.
```

#### Line 1633 (Comment)
```cpp
// Before:
//   2. Creates TLS key for reader slot cleanup (unless FDS_NOTLS)

// After:
//   2. Creates TLS key for reader slot cleanup (unless DbFlags::NoTls)
```

#### Line 1657
```cpp
// Before:
if (rc == FDS_ERRCODE_ROFS && (env->me_flags & FDS_RDONLY)) {

// After:
if (rc == FDS_ERRCODE_ROFS && (env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly))) {
```

#### Line 1663
```cpp
// Before:
if (!(env->me_flags & FDS_NOTLS)) {

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoTls))) {
```

#### Line 1877 (Comment)
```cpp
// Before:
// Public: Called from fds_db_open after db_setup_locks. prev=1 for FDS_PREVSNAPSHOT recovery mode.

// After:
// Public: Called from fds_db_open after db_setup_locks. prev=1 for DbFlags::PrevSnapshot recovery mode.
```

#### Line 1996
```cpp
// Before:
if (newenv && !(flags & FDS_FIXEDMAP)) {

// After:
if (newenv && !(flags & static_cast<unsigned>(fds::DbFlags::FixedMap))) {
```

#### Line 2021
```cpp
// Before:
rc = db_map(env, (flags & FDS_FIXEDMAP) ? meta.mm_address : nullptr);

// After:
rc = db_map(env, (flags & static_cast<unsigned>(fds::DbFlags::FixedMap)) ? meta.mm_address : nullptr);
```

#### Line 2026
```cpp
// Before:
if (flags & FDS_FIXEDMAP)

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::FixedMap))
```

#### Line 2085 (Comment)
```cpp
// Before:
//         flags: FDS_RDONLY, FDS_NOLOCK, FDS_NOSYNC, FDS_WRITEMAP, FDS_PREVSNAPSHOT, etc.

// After:
//         flags: DbFlags::RdOnly, DbFlags::NoLock, DbFlags::NoSync, DbFlags::WriteMap, DbFlags::PrevSnapshot, etc.
```

#### Line 2106
```cpp
// Before:
if (flags & FDS_WRITEMAP) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
```

#### Line 2108
```cpp
// Before:
flags ^= FDS_WRITEMAP;

// After:
flags ^= static_cast<unsigned>(fds::DbFlags::WriteMap);
```

#### Line 2110
```cpp
// Before:
if (flags & FDS_FIXEDMAP) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::FixedMap)) {
```

#### Line 2147
```cpp
// Before:
if (flags & FDS_RDONLY) {

// After:
if (flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) {
```

#### Line 2149
```cpp
// Before:
flags &= ~FDS_WRITEMAP;

// After:
flags &= ~static_cast<unsigned>(fds::DbFlags::WriteMap);
```

#### Line 2183
```cpp
// Before:
if (!(flags & (FDS_RDONLY|FDS_NOLOCK))) {

// After:
if (!(flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::NoLock)))) {
```

#### Line 2187
```cpp
// Before:
if ((flags & FDS_PREVSNAPSHOT) && !excl) {

// After:
if ((flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot)) && !excl) {
```

#### Line 2194
```cpp
// Before:
(flags & FDS_RDONLY) ? fds::internal::FDS_O_RDONLY : fds::internal::FDS_O_RDWR,

// After:
(flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) ? fds::internal::FDS_O_RDONLY : fds::internal::FDS_O_RDWR,
```

#### Line 2204
```cpp
// Before:
if ((flags & (FDS_RDONLY|FDS_NOLOCK)) == FDS_RDONLY) {

// After:
if ((flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::NoLock))) == static_cast<unsigned>(fds::DbFlags::RdOnly)) {
```

#### Line 2210
```cpp
// Before:
rc = db_open2(env, static_cast<int>(flags & FDS_PREVSNAPSHOT));

// After:
rc = db_open2(env, static_cast<int>(flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot)));
```

#### Line 2215 (Comment)
```cpp
// Before:
 * FDS_NOSYNC/FDS_NOMETASYNC, in case these get reset.

// After:
 * DbFlags::NoSync/DbFlags::NoMetaSync, in case these get reset.
```

#### Line 2217
```cpp
// Before:
if (!(flags & (FDS_RDONLY|FDS_WRITEMAP))) {

// After:
if (!(flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::WriteMap)))) {
```

#### Line 2223
```cpp
// Before:
if (excl > 0 && !(flags & FDS_PREVSNAPSHOT)) {

// After:
if (excl > 0 && !(flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot))) {
```

#### Line 2228
```cpp
// Before:
if (!(flags & FDS_RDONLY)) {

// After:
if (!(flags & static_cast<unsigned>(fds::DbFlags::RdOnly))) {
```

#### Line 2648 (Comment)
```cpp
// Before:
//           if no lock region (FDS_NOLOCK mode).

// After:
//           if no lock region (DbFlags::NoLock mode).
```

---

### 2.2 txn.cpp (~17 usages)

#### Line 143
```cpp
// Before:
FDS_reader *r = (env->me_flags & FDS_NOTLS) ? txn->mt_u.reader :

// After:
FDS_reader *r = (env->me_flags & static_cast<unsigned>(fds::DbFlags::NoTls)) ? txn->mt_u.reader :
```

#### Line 189
```cpp
// Before:
new_notls = static_cast<int>(env->me_flags & FDS_NOTLS);

// After:
new_notls = static_cast<int>(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoTls));
```

#### Line 201
```cpp
// Before:
if (!r->mr_txnid && (env->me_flags & FDS_RDONLY)) {

// After:
if (!r->mr_txnid && (env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly))) {
```

#### Line 329
```cpp
// Before:
flags |= env->me_flags & FDS_WRITEMAP;

// After:
flags |= env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap);
```

#### Line 331
```cpp
// Before:
if (env->me_flags & FDS_RDONLY & ~flags) /* write txn in RDONLY env */

// After:
if (env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly) & ~flags) /* write txn in RDONLY env */
```

#### Line 337
```cpp
// Before:
if (flags & (FDS_RDONLY|FDS_WRITEMAP|static_cast<unsigned>(fds::internal::TxnFlags::Blocked))) {

// After:
if (flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::WriteMap) | static_cast<unsigned>(fds::internal::TxnFlags::Blocked))) {
```

#### Line 343
```cpp
// Before:
} else if (flags & FDS_RDONLY) {

// After:
} else if (flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) {
```

#### Line 416 (Comment)
```cpp
// Before:
} else { /* FDS_RDONLY */

// After:
} else { /* DbFlags::RdOnly */
```

#### Line 431
```cpp
// Before:
txn->mt_txnid, (flags & FDS_RDONLY) ? 'r' : 'w',

// After:
txn->mt_txnid, (flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) ? 'r' : 'w',
```

#### Line 546
```cpp
// Before:
if (!(env->me_flags & FDS_NOTLS)) {

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoTls))) {
```

#### Line 561
```cpp
// Before:
if (!(env->me_flags & FDS_WRITEMAP)) {

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap))) {
```

#### Line 964
```cpp
// Before:
if (env->me_flags & FDS_PREVSNAPSHOT) {

// After:
if (env->me_flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot)) {
```

#### Line 965
```cpp
// Before:
if (!(env->me_flags & FDS_NOLOCK)) {

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoLock))) {
```

#### Line 973
```cpp
// Before:
env->me_flags ^= FDS_PREVSNAPSHOT;

// After:
env->me_flags ^= static_cast<unsigned>(fds::DbFlags::PrevSnapshot);
```

---

### 2.3 copy.cpp (~4 usages)

#### Line 403
```cpp
// Before:
rc = fds::txn_begin(env, nullptr, FDS_RDONLY, &txn);

// After:
rc = fds::txn_begin(env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn);
```

#### Line 490
```cpp
// Before:
int rc = fds::txn_begin(env, nullptr, FDS_RDONLY, &txn);

// After:
int rc = fds::txn_begin(env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn);
```

#### Line 619
```cpp
// Before:
int rc = fds::internal::fname_init(path, env->me_flags | FDS_NOLOCK, &fname);

// After:
int rc = fds::internal::fname_init(path, env->me_flags | static_cast<unsigned>(fds::DbFlags::NoLock), &fname);
```

---

### 2.4 page.cpp (~9 usages)

#### Line 46 (Comment)
```cpp
// Before:
// Internal: Initializes memory unless FDS_NOMEMINIT.

// After:
// Internal: Initializes memory unless DbFlags::NoMemInit.
```

#### Line 55 (Comment)
```cpp
// Before:
/* For ! #FDS_NOMEMINIT, psize counts how much to init.

// After:
/* For ! #DbFlags::NoMemInit, psize counts how much to init.
```

#### Line 74
```cpp
// Before:
if (!(env->me_flags & FDS_NOMEMINIT)) {

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoMemInit))) {
```

#### Line 414
```cpp
// Before:
if (env->me_flags & FDS_WRITEMAP) {

// After:
if (env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
```

#### Line 571
```cpp
// Before:
HANDLE const fd = (env->me_flags & FDS_NOSYNC) ? env->me_fd : env->me_ovfd;

// After:
HANDLE const fd = (env->me_flags & static_cast<unsigned>(fds::DbFlags::NoSync)) ? env->me_fd : env->me_ovfd;
```

#### Line 582-586
```cpp
// Before:
if (env->me_flags & FDS_WRITEMAP
...
&& (env->me_flags & FDS_NOSYNC)

// After:
if (env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap)
...
&& (env->me_flags & static_cast<unsigned>(fds::DbFlags::NoSync))
```

#### Line 654
```cpp
// Before:
|| !(env->me_flags & FDS_WRITEMAP)

// After:
|| !(env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap))
```

#### Line 669
```cpp
// Before:
if (!F_ISSET(env->me_flags, FDS_NOSYNC) && !this_ov->hEvent) {

// After:
if (!F_ISSET(env->me_flags, static_cast<unsigned>(fds::DbFlags::NoSync)) && !this_ov->hEvent) {
```

#### Line 742
```cpp
// Before:
if (!F_ISSET(env->me_flags, FDS_NOSYNC)) {

// After:
if (!F_ISSET(env->me_flags, static_cast<unsigned>(fds::DbFlags::NoSync))) {
```

#### Line 763
```cpp
// Before:
if (!(env->me_flags & FDS_WRITEMAP)) {

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap))) {
```

---

### 2.5 freelist.cpp (~5 usages)

#### Line 229
```cpp
// Before:
if (!(env->me_flags & FDS_RDONLY)) {

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly))) {
```

#### Line 232
```cpp
// Before:
(env->me_flags & FDS_WRITEMAP) ? PAGE_READWRITE : PAGE_READONLY);

// After:
(env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) ? PAGE_READWRITE : PAGE_READONLY);
```

#### Line 242
```cpp
// Before:
if (env->me_flags & FDS_WRITEMAP) {

// After:
if (env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
```

#### Line 340
```cpp
// Before:
const ssize_t clean_limit = (env->me_flags & (FDS_NOMEMINIT|FDS_WRITEMAP))

// After:
const ssize_t clean_limit = (env->me_flags & (static_cast<unsigned>(fds::DbFlags::NoMemInit) | static_cast<unsigned>(fds::DbFlags::WriteMap)))
```

#### Line 565
```cpp
// Before:
if (!(env->me_flags & FDS_WRITEMAP))

// After:
if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap)))
```

---

### 2.6 cursor.cpp (~1 usage)

#### Line 1256
```cpp
// Before:
(level || (env->me_flags & FDS_WRITEMAP)))

// After:
(level || (env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap))))
```

---

## 3. Implementation Strategy

### 3.1 Helper Macro for Cleaner Code (Optional)

To reduce verbosity, consider adding a helper macro or using statement at the top of each file:

```cpp
// Option A: Namespace alias
namespace DbF = fds::DbFlags;
// Usage: static_cast<unsigned>(DbF::WriteMap)

// Option B: Using declaration (if within fds::internal namespace)
using fds::DbFlags;
// Usage: static_cast<unsigned>(DbFlags::WriteMap)

// Option C: Helper function (add to util.h)
constexpr unsigned toUnsigned(fds::DbFlags flag) noexcept {
    return static_cast<unsigned>(flag);
}
// Usage: toUnsigned(fds::DbFlags::WriteMap)
```

### 3.2 Order of Implementation

1. **env.cpp** - Largest file, most usages (~45)
2. **txn.cpp** - Second largest (~17 usages)
3. **page.cpp** - (~9 usages)
4. **freelist.cpp** - (~5 usages)
5. **copy.cpp** - (~4 usages)
6. **cursor.cpp** - (~1 usage)

### 3.3 Build Verification

After each file modification:
```bash
# Compile to catch any syntax errors
meson compile -C build

# Run tests to verify behavior
meson test -C build
```

---

## 4. Edge Cases and Considerations

### 4.1 Bitwise Operations

The enum class has bitwise operators defined (lines 1547-1567), so these patterns work:
```cpp
// These work with fds::DbFlags
DbFlags::RdOnly | DbFlags::NoLock  // OK - returns DbFlags
```

However, when combining with `unsigned int` variables (like `flags` or `env->me_flags`), explicit casts are needed:
```cpp
// Must cast to unsigned for comparison with unsigned int
flags & static_cast<unsigned>(fds::DbFlags::RdOnly)
```

### 4.2 F_ISSET Macro Compatibility

The `F_ISSET` macro expects unsigned int arguments:
```cpp
#define F_ISSET(flags, test) (((flags) & (test)) != 0)
```

So all uses with enum values need the cast:
```cpp
F_ISSET(env->me_flags, static_cast<unsigned>(fds::DbFlags::NoSubDir))
```

### 4.3 Assignment Operations

XOR and AND-NOT assignments require care:
```cpp
// Before:
flags ^= FDS_WRITEMAP;

// After:
flags ^= static_cast<unsigned>(fds::DbFlags::WriteMap);
```

### 4.4 Combined Flag Tests

When testing multiple flags, cast each one:
```cpp
// Before:
if (flags & (FDS_RDONLY|FDS_NOLOCK))

// After:
if (flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::NoLock)))
```

---

## 5. Verification Checklist

- [ ] All 45 usages in env.cpp converted
- [ ] All 17 usages in txn.cpp converted
- [ ] All 9 usages in page.cpp converted
- [ ] All 5 usages in freelist.cpp converted
- [ ] All 4 usages in copy.cpp converted
- [ ] All 1 usage in cursor.cpp converted
- [ ] Code compiles without errors
- [ ] All tests pass
- [ ] Comments updated to reference enum names

---

## 6. Rollback Plan

If issues arise:
1. Git revert the commits
2. Alternatively, keep the macros defined for backward compatibility

---

## 7. Future Considerations

After this migration is complete:
1. The macro definitions in fds.h (lines 315-337) can be marked as deprecated
2. Eventually remove the macros entirely in a future major version
3. Consider adding `[[deprecated]]` attribute to macros during transition period
