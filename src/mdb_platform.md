# mdb_platform

## Purpose
Provides OS-specific abstractions for threading, synchronization primitives, file I/O, and memory mapping. Enables LMDB to run on Windows and POSIX systems with a unified internal API.

## Public
- **mdb_mutex_t / mdb_mutexref_t**: Platform-agnostic mutex types (Windows HANDLE, POSIX pthread_mutex_t, or semaphores depending on config)
- **LOCK_MUTEX / UNLOCK_MUTEX macros**: Acquire/release mutexes with proper error handling
- **Threading macros**: THREAD_CREATE, THREAD_FINISH, pthread_* wrappers on Windows
- **File I/O**: FDS_FDATASYNC, FDS_MSYNC for durability, HANDLE type abstraction
- **Memory**: GET_PAGESIZE macro, munmap portability

Platform selection is automatic via preprocessor. Users should not need to interact with platform-specific code directly.

## Internal
- **Windows NT API**: NtCreateSection, NtMapViewOfSection, NtClose function pointers loaded at runtime from NTDLL.DLL for incremental file growth (avoids preallocating full map size)
- **Mutex implementations**: Four mutually exclusive options selected at compile time:
  - Windows: Named kernel mutexes
  - FDS_USE_POSIX_SEM: POSIX named semaphores (macOS)
  - FDS_USE_SYSV_SEM: System V semaphores (BSD)
  - FDS_USE_POSIX_MUTEX: pthread robust mutexes (Linux)
- **mdb_sem_wait()**: EINTR-safe semaphore wait with FDS_OWNERDEAD detection for SysV
- **LOCK_MUTEX macro**: Wraps LOCK_MUTEX0 with robust mutex failure recovery via mdb_mutex_failed()
- Relies on mdb_internal.h for platform detection and feature flags (FDS_USE_ROBUST, etc.)
