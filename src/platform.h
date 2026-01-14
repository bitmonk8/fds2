/** @file mdb_platform.h
 *	@brief LMDB Platform Abstraction Layer
 *
 *	OS-specific abstractions for Windows NT API, POSIX threading,
 *	mutex implementations, and file I/O operations.
 */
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

/* Forward declarations needed for platform functions */
struct FDS_db;

/*============================================================================
 * Windows NT API Declarations
 *============================================================================*/
/* We use native NT APIs to setup the memory map, so that we can
 * let the DB file grow incrementally instead of always preallocating
 * the full size. These APIs are defined in <wdm.h> and <ntifs.h>
 * but those headers are meant for driver-level development and
 * conflict with the regular user-level headers, so we explicitly
 * declare them here. We get pointers to these functions from
 * NTDLL.DLL at runtime, to avoid buildtime dependencies on any
 * NTDLL import libraries.
 */
#ifdef _WIN32
// Windows NT API for creating memory section objects - loaded dynamically from NTDLL
typedef NTSTATUS (WINAPI NtCreateSectionFunc)
  (OUT PHANDLE sh, IN ACCESS_MASK acc,
  IN void * oa OPTIONAL,
  IN PLARGE_INTEGER ms OPTIONAL,
  IN ULONG pp, IN ULONG aa, IN HANDLE fh OPTIONAL);

extern NtCreateSectionFunc *NtCreateSection;

// Section inheritance mode for NtMapViewOfSection - ViewShare for shared mappings
typedef enum _SECTION_INHERIT {
	ViewShare = 1,
	ViewUnmap = 2
} SECTION_INHERIT;

// Windows NT API for mapping section views - enables incremental file growth
typedef NTSTATUS (WINAPI NtMapViewOfSectionFunc)
  (IN HANDLE sh, IN HANDLE ph,
  IN OUT PVOID *addr, IN ULONG_PTR zbits,
  IN SIZE_T cs, IN OUT PLARGE_INTEGER off OPTIONAL,
  IN OUT PSIZE_T vs, IN SECTION_INHERIT ih,
  IN ULONG at, IN ULONG pp);

extern NtMapViewOfSectionFunc *NtMapViewOfSection;

// Windows NT API for closing section handles
typedef NTSTATUS (WINAPI NtCloseFunc)(HANDLE h);

extern NtCloseFunc *NtClose;
#endif /* _WIN32 */

/*============================================================================
 * Threading Abstractions
 *============================================================================*/
#ifdef _WIN32
#define FDS_USE_HASH	1
#define FDS_PIDLOCK	0
#define THREAD_RET	DWORD
// Windows threading compatibility macros - map pthread API to Windows equivalents
#define pthread_t	HANDLE
#define pthread_mutex_t	HANDLE
#define pthread_cond_t	HANDLE
// Windows mutex handle type - kernel object for cross-process synchronization
namespace fds::internal {
typedef HANDLE fds_mutex_t, fds_mutexref_t;
} // namespace fds::internal
#define pthread_key_t	DWORD
#define pthread_self()	GetCurrentThreadId()
#define pthread_key_create(x,y)	\
	((*(x) = TlsAlloc()) == TLS_OUT_OF_INDEXES ? ErrCode() : 0)
#define pthread_key_delete(x)	TlsFree(x)
#define pthread_getspecific(x)	TlsGetValue(x)
#define pthread_setspecific(x,y)	(TlsSetValue(x,y) ? 0 : ErrCode())
#define pthread_mutex_unlock(x)	ReleaseMutex(*(x))
#define pthread_mutex_lock(x)	WaitForSingleObject(*(x), INFINITE)
#define pthread_cond_signal(x)	SetEvent(*(x))
#define pthread_cond_wait(cond,mutex)	do{SignalObjectAndWait(*(mutex), *(cond), INFINITE, FALSE); WaitForSingleObject(*(mutex), INFINITE);}while(0)
#define THREAD_CREATE(thr,start,arg) \
	(((thr) = CreateThread(NULL, 0, start, arg, 0, NULL)) ? 0 : ErrCode())
#define THREAD_FINISH(thr) \
	(WaitForSingleObject(thr, INFINITE) ? ErrCode() : 0)
#define LOCK_MUTEX0(mutex)		WaitForSingleObject(mutex, INFINITE)
#define UNLOCK_MUTEX(mutex)		ReleaseMutex(mutex)
#define fds_mutex_consistent(mutex)	0
#define getpid()	GetCurrentProcessId()
#define	FDS_FDATASYNC(fd)	(!FlushFileBuffers(fd))
#define	FDS_MSYNC(addr,len,flags)	(!FlushViewOfFile(addr,len))
#define	ErrCode()	GetLastError()
#define GET_PAGESIZE(x) {SYSTEM_INFO si; GetSystemInfo(&si); (x) = si.dwPageSize;}
#define	close(fd)	(CloseHandle(fd) ? 0 : -1)
#define	munmap(ptr,len)	UnmapViewOfFile(ptr)
#ifdef PROCESS_QUERY_LIMITED_INFORMATION
#define FDS_PROCESS_QUERY_LIMITED_INFORMATION PROCESS_QUERY_LIMITED_INFORMATION
#else
#define FDS_PROCESS_QUERY_LIMITED_INFORMATION 0x1000
#endif

#else /* !_WIN32 - POSIX */

#define THREAD_RET	void *
#define THREAD_CREATE(thr,start,arg)	pthread_create(&thr,NULL,start,arg)
#define THREAD_FINISH(thr)	pthread_join(thr,NULL)

	/** For FDS_LOCK_FORMAT: True if readers take a pid lock in the lockfile */
#define FDS_PIDLOCK			1

#ifdef FDS_USE_POSIX_SEM
// POSIX semaphore pointer type - named semaphore for macOS cross-process sync
namespace fds::internal {
typedef sem_t *fds_mutex_t, *fds_mutexref_t;
/** Wait on a POSIX semaphore, handling EINTR */
int fds_sem_wait(sem_t *sem);
} // namespace fds::internal
#define LOCK_MUTEX0(mutex)		fds::internal::fds_sem_wait(mutex)
#define UNLOCK_MUTEX(mutex)		sem_post(mutex)

#elif defined FDS_USE_SYSV_SEM
// SysV semaphore wrapper - tracks semaphore ID, number, and lock state for owner death detection
namespace fds::internal {
struct fds_mutex {
	int semid;
	int semnum;
	int *locked;
};
typedef fds_mutex fds_mutex_t[1];
typedef fds_mutex *fds_mutexref_t;
/** Wait on a SysV semaphore, handling EINTR and owner death */
int fds_sem_wait(fds_mutexref_t sem);
} // namespace fds::internal

#define LOCK_MUTEX0(mutex)		fds::internal::fds_sem_wait(mutex)
#define UNLOCK_MUTEX(mutex)		do { \
	struct sembuf sb = { 0, 1, SEM_UNDO }; \
	sb.sem_num = (mutex)->semnum; \
	*(mutex)->locked = 0; \
	semop((mutex)->semid, &sb, 1); \
} while(0)

#define fds_mutex_consistent(mutex)	0

#else	/* FDS_USE_POSIX_MUTEX: */
	/** Shared mutex/semaphore as the original is stored.
	 *
	 *	Not for copies.  Instead it can be assigned to an #fds_mutexref_t.
	 *	When fds_mutexref_t is a pointer and fds_mutex_t is not, then it
	 *	is array[size 1] so it can be assigned to the pointer.
	 */
// POSIX mutex array type - allows assignment to pointer for consistent API across platforms
namespace fds::internal {
typedef pthread_mutex_t fds_mutex_t[1];
	/** Reference to an #fds_mutex_t */
typedef pthread_mutex_t *fds_mutexref_t;
} // namespace fds::internal
	/** Lock the reader or writer mutex.
	 *	Returns 0 or a code to give #fds_mutex_failed(), as in #LOCK_MUTEX().
	 */
#define LOCK_MUTEX0(mutex)	pthread_mutex_lock(mutex)
	/** Unlock the reader or writer mutex.
	 */
#define UNLOCK_MUTEX(mutex)	pthread_mutex_unlock(mutex)
	/** Mark mutex-protected data as repaired, after death of previous owner.
	 */
#define fds_mutex_consistent(mutex)	pthread_mutex_consistent(mutex)
#endif	/* FDS_USE_POSIX_SEM || FDS_USE_SYSV_SEM */

	/** Get the error code for the last failed system function.
	 */
#define	ErrCode()	errno

	/** An abstraction for a file handle.
	 *	On POSIX systems file handles are small integers. On Windows
	 *	they're opaque pointers.
	 */
#define	HANDLE	int

	/**	A value for an invalid file handle.
	 *	Mainly used to initialize file variables and signify that they are
	 *	unused.
	 */
#define INVALID_HANDLE_VALUE	(-1)

	/** Get the size of a memory page for the system.
	 *	This is the basic size that the platform's memory manager uses, and is
	 *	fundamental to the use of memory-mapped files.
	 */
#define	GET_PAGESIZE(x)	((x) = sysconf(_SC_PAGE_SIZE))
#endif /* _WIN32 */

/*============================================================================
 * LOCK_MUTEX Macro (with robust mutex support)
 *============================================================================*/
#ifdef FDS_ROBUST_SUPPORTED
	/** Lock mutex, handle any error, set rc = result.
	 *	Return 0 on success, nonzero (not rc) on error.
	 */
#define LOCK_MUTEX(rc, env, mutex) \
	(((rc) = LOCK_MUTEX0(mutex)) && \
	 ((rc) = fds::internal::fds_mutex_failed(env, mutex, rc)))
/** Handle #LOCK_MUTEX0() failure.
 * Try to repair the lock file if the mutex owner died.
 * @param[in] env The environment handle.
 * @param[in] mutex LOCK_MUTEX0() mutex.
 * @param[in] rc LOCK_MUTEX0() error (nonzero).
 * @return 0 on success with the mutex locked, or an error code on failure.
 */
namespace fds::internal {
int fds_mutex_failed(FDS_db *env, fds_mutexref_t mutex, int rc);
} // namespace fds::internal
#else
#define LOCK_MUTEX(rc, env, mutex) ((rc) = LOCK_MUTEX0(mutex))
#define fds_mutex_failed(env, mutex, rc) (rc)
#endif

/*============================================================================
 * File I/O Abstractions
 *============================================================================*/
#ifndef _WIN32
/**	A flag for opening a file and requesting synchronous data writes.
 *	This is only used when writing a meta page. It's not strictly needed;
 *	we could just do a normal write and then immediately perform a flush.
 *	But if this flag is available it saves us an extra system call.
 *
 *	@note If O_DSYNC is undefined but exists in /usr/include,
 * preferably set some compiler flag to get the definition.
 */
#ifndef FDS_DSYNC
# ifdef O_DSYNC
# define FDS_DSYNC	O_DSYNC
# else
# define FDS_DSYNC	O_SYNC
# endif
#endif
#endif

/** Function for flushing the data of a file. Define this to fsync
 *	if fdatasync() is not supported.
 */
#ifndef FDS_FDATASYNC
# define FDS_FDATASYNC	fdatasync
#endif

#ifndef FDS_MSYNC
# define FDS_MSYNC(addr,len,flags)	msync(addr,len,flags)
#endif

#ifndef MS_SYNC
#define	MS_SYNC	1
#endif

#ifndef MS_ASYNC
#define	MS_ASYNC	0
#endif

// Bring internal types into scope for backward compatibility during migration
using fds::internal::fds_mutex_t;
using fds::internal::fds_mutexref_t;
#ifdef FDS_USE_SYSV_SEM
using fds::internal::fds_mutex;
#endif
#if defined(FDS_USE_POSIX_SEM) || defined(FDS_USE_SYSV_SEM)
using fds::internal::fds_sem_wait;
#endif
#ifdef FDS_ROBUST_SUPPORTED
using fds::internal::fds_mutex_failed;
#endif
