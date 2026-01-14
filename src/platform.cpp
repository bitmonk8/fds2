/** @file mdb_platform.cpp
 *	@brief LMDB Platform Abstraction Layer Implementation
 *
 *	Implementation of OS-specific platform abstractions.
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
#include "platform.h"

/*============================================================================
 * Windows NT API Function Pointers
 *============================================================================*/
#ifdef _WIN32
// Windows NT native API function pointers - loaded at runtime from NTDLL.DLL
// to enable memory section creation without driver SDK dependencies
NtCreateSectionFunc *NtCreateSection = nullptr;
NtMapViewOfSectionFunc *NtMapViewOfSection = nullptr;
NtCloseFunc *NtClose = nullptr;
#endif

/*============================================================================
 * POSIX Semaphore Wait Implementations
 *============================================================================*/
#ifndef _WIN32

namespace fds::internal {

#ifdef FDS_USE_POSIX_SEM
// Purpose: Wait on POSIX semaphore with EINTR retry loop
// Public: Returns 0 on success, errno on failure; caller must hold no locks
// Internal: Spins on EINTR which can occur from signal delivery
int
fds_sem_wait(sem_t *sem)
{
   int rc;
   while ((rc = sem_wait(sem)) && (rc = errno) == EINTR) ;
   return rc;
}
#endif /* FDS_USE_POSIX_SEM */

#ifdef FDS_USE_SYSV_SEM
// Purpose: Wait on SysV semaphore with owner death detection
// Public: Returns 0 on success, FDS_OWNERDEAD if previous owner died, errno on error
// Internal: Uses SEM_UNDO for automatic release on process death; tracks lock state
//           in shared memory to detect orphaned locks
int
fds_sem_wait(fds_mutexref_t sem)
{
	int *const locked = sem->locked;
	struct sembuf sb = { 0, -1, SEM_UNDO };
	sb.sem_num = sem->semnum;
	int rc;
	do {
		if (!semop(sem->semid, &sb, 1)) {
			rc = *locked ? FDS_OWNERDEAD : FDS_SUCCESS;
			*locked = 1;
			break;
		}
	} while ((rc = errno) == EINTR);
	return rc;
}
#endif /* FDS_USE_SYSV_SEM */

} // namespace fds::internal

#endif /* !_WIN32 */
