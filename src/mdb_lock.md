# mdb_lock

## Purpose
Defines the memory-mapped lock file structures used for multi-process reader coordination. Provides the reader table, transaction info header, and lock format versioning for MVCC.

## Public
- **MDB_reader**: Reader table slot recording txnid/pid/tid of active read transactions
- **MDB_txninfo**: Lock file header containing mutexes, reader count, and reader table
- **MDB_LOCK_FORMAT**: Version signature for lockfile compatibility checking

Applications don't interact with these directly - they're used internally by mdb_env_open() to memory-map the lock file and coordinate readers across processes.

## Internal
- **MDB_rxbody**: Core reader slot data (txnid, pid, tid) with volatile fields for cross-process visibility. Wrapped in MDB_reader with CACHELINE padding to prevent false sharing.
- **MDB_txbody**: Lock file header with magic, format version, last txnid, reader count. Contains either embedded POSIX mutex, semaphore ID (SysV), or mutex name hash (Windows/macOS).
- **MDB_txninfo layout**: Two cache-aligned unions (mt1 for reader mutex, mt2 for writer mutex) followed by reader table. Platform-specific: Windows/POSIX_SEM use named objects (hash stored in mtb_mutexid), SysV stores semid, POSIX_MUTEX embeds actual pthread_mutex_t.
- **MDB_lock_desc**: Complex bitmask encoding CACHELINE, type sizes, lock type, and txnid width to detect incompatible lockfile layouts between library builds.
- **MDB_LOCK_TYPE**: Values 0-119 encoding which sync primitive is in use (Windows=0-1, POSIX_SEM=4-5, SYSV=8, POSIX_MUTEX=10+).
- Depends on mdb_platform.h for mdb_mutex_t type and MNAME_LEN sizing.
