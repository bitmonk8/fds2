// lock.h - LMDB lock structures and definitions
//
// This header contains the reader lock table structures,
// lock format definitions, and related macros.
/*
 * Copyright 2011-2021 Howard Chu, Symas Corp.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted only as authorized by the OpenLDAP
 * Public License.
 *
 * A copy of this license is available in the file LICENSE in the
 * top-level directory of the distribution or, alternatively, at
 * <http://www.OpenLDAP.org/license.html>.
 */
#pragma once

#include "internal.h"
#include "platform.h"

// --- Lock Structures ---
// Structures used for the reader lock table.

namespace fds::internal {

// Reader slot body - records which transaction version a reader is using
// Stores transaction ID plus process/thread IDs to detect stale readers
// (threads or processes that exited without cleaning up their slots).
// Note: We currently don't check for stale records; we re-init the table
// when we know we're the only process opening the lock file.
// Volatile fields ensure cross-process visibility without explicit memory barriers
struct FDS_rxbody {
	// Current Transaction ID when this transaction began, or (txnid_t)-1.
	// Multiple readers starting simultaneously may share the same ID.
	// We only need to know which DB version they started from to avoid
	// overwriting data used by that version.
	volatile txnid_t		mrb_txnid;
	// The process ID of the process owning this reader txn.
	volatile FDS_PID_T	mrb_pid;
	// The thread ID of the thread owning this txn.
	volatile FDS_THR_T	mrb_tid;
};

// Cache-aligned reader slot - prevents false sharing between reader threads
// Each slot is owned by exactly one thread; no locking needed for slot access
struct FDS_reader {
	union {
		FDS_rxbody mrx;
		// shorthand for mrb_txnid
#define	mr_txnid	mru.mrx.mrb_txnid
#define	mr_pid	mru.mrx.mrb_pid
#define	mr_tid	mru.mrx.mrb_tid
		// cache line alignment
		char pad[(sizeof(FDS_rxbody)+CACHELINE-1) & ~(CACHELINE-1)];
	} mru;
};

// Lock file header body - contains magic, version, and synchronization primitives
// The table resides in a memory-mapped file (separate from the main database).
//
// For POSIX, mutexes reside in shared memory of this mapped file.
// On Windows and macOS (using named semaphores), mutexes are named kernel objects;
// we store the mutex names in this file so other processes can access them.
// The object name is derived from a 64-bit FNV hash of the environment pathname,
// making naming collisions extremely unlikely (but unpredictable if they occur).
// Layout varies by platform: POSIX embeds mutex, Windows/macOS store mutex name hash
struct FDS_txbody {
	// Stamp identifying this as an LMDB file. Must be FDS_MAGIC.
	uint32_t	mtb_magic;
	// Format of this lock file. Must be FDS_LOCK_FORMAT.
	uint32_t	mtb_format;
	// Last committed transaction ID - cached for convenience.
	// Can always be determined by reading the main database meta pages.
	volatile txnid_t		mtb_txnid;
	// High-water mark of reader table slots used (never decremented).
	volatile unsigned	mtb_numreaders;
#if defined(_WIN32) || defined(FDS_USE_POSIX_SEM)
	// Binary form of mutex/semaphore names (hash of env path)
	fds_hash_t			mtb_mutexid;
#elif defined(FDS_USE_SYSV_SEM)
	int 	mtb_semid;
	int		mtb_rlocked;
#else
	// Mutex protecting access to this table (used with LOCK_MUTEX)
	fds_mutex_t	mtb_rmutex;
#endif
};

// Complete lock file structure - header plus variable-length reader table
// Memory-mapped and shared across all processes accessing the database
struct FDS_txninfo {
	union {
		FDS_txbody mtb;
#define mti_magic	mt1.mtb.mtb_magic
#define mti_format	mt1.mtb.mtb_format
#define mti_rmutex	mt1.mtb.mtb_rmutex
#define mti_txnid	mt1.mtb.mtb_txnid
#define mti_numreaders	mt1.mtb.mtb_numreaders
#define mti_mutexid	mt1.mtb.mtb_mutexid
#ifdef FDS_USE_SYSV_SEM
#define	mti_semid	mt1.mtb.mtb_semid
#define	mti_rlocked	mt1.mtb.mtb_rlocked
#endif
		char pad[(sizeof(FDS_txbody)+CACHELINE-1) & ~(CACHELINE-1)];
	} mt1;
#if !(defined(_WIN32) || defined(FDS_USE_POSIX_SEM))
	union {
#ifdef FDS_USE_SYSV_SEM
		int mt2_wlocked;
#define mti_wlocked	mt2.mt2_wlocked
#else
		fds_mutex_t	mt2_wmutex;
#define mti_wmutex	mt2.mt2_wmutex
#endif
		char pad[(MNAME_LEN+CACHELINE-1) & ~(CACHELINE-1)];
	} mt2;
#endif
	FDS_reader	mti_readers[1];
};

} // namespace fds::internal

// Lock file format signature - encodes version and structural layout for compatibility checking
#define FDS_LOCK_FORMAT \
	((uint32_t)         \
	 (((FDS_LOCK_VERSION) % (1U << FDS_LOCK_VERSION_BITS)) \
	  + fds::internal::FDS_lock_desc * (1U << FDS_LOCK_VERSION_BITS)))

// Lock type and layout. Values 0-119. _WIN32 implies FDS_PIDLOCK.
// Some low values are reserved for future tweaks.
#ifdef _WIN32
# define FDS_LOCK_TYPE	(0 + ALIGNOF2(fds::internal::fds_hash_t)/8 % 2)
#elif defined FDS_USE_POSIX_SEM
# define FDS_LOCK_TYPE	(4 + ALIGNOF2(fds::internal::fds_hash_t)/8 % 2)
#elif defined FDS_USE_SYSV_SEM
# define FDS_LOCK_TYPE	(8)
#elif defined FDS_USE_POSIX_MUTEX
// We do not know the inside of a POSIX mutex and how to check if mutexes
// used by two executables are compatible. Just check alignment and size.
# define FDS_LOCK_TYPE	(10 + \
		LOG2_MOD(ALIGNOF2(pthread_mutex_t), 5) + \
		sizeof(pthread_mutex_t) / 4U % 22 * 5)
#endif

namespace fds::internal {

// Lock descriptor bitmask - encodes all structural parameters that must match between processes
// Different values indicate incompatible lock file layouts (mutex type, sizes, alignment)
//
// This attempts to stop liblmdb variants compiled with conflicting options from using
// the lockfile simultaneously. It describes locking types, sizes, and sometimes alignment
// of the various lockfile items. The detected ranges are mostly guesswork or based on
// how big they could be without using more bits. Can tweak when updating FDS_LOCK_VERSION.
enum {
	FDS_lock_desc =
	// Default CACHELINE=64 vs. other values (have seen mention of 32-256)
	(CACHELINE==64 ? 0 : 1 + LOG2_MOD(CACHELINE >> (int)(CACHELINE>64), 5))
	+ 6  * (sizeof(FDS_PID_T)/4 % 3)    // legacy(2) to word(4/8)?
	+ 18 * (sizeof(pthread_t)/4 % 5)    // can be struct{id, active data}
	+ 90 * (sizeof(FDS_txbody) / CACHELINE % 3)
	+ 270 * (FDS_LOCK_TYPE % 120)
	// The above is < 270*120 < 2**15
	+ ((int)(sizeof(txnid_t) == 8) << 15)    // 32bit/64bit
	+ ((int)(sizeof(FDS_reader) > CACHELINE) << 16)
	// Not really needed - implied by FDS_LOCK_TYPE != (_WIN32 locking)
	+ (((FDS_PIDLOCK) != 0)   << 17)
	// 18 bits total: Must be <= (32 - FDS_LOCK_VERSION_BITS).
};

} // namespace fds::internal
