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
#include "mdb_platform.h"

/*============================================================================
 * Windows NT API Function Pointers
 *============================================================================*/
#ifdef _WIN32
NtCreateSectionFunc *NtCreateSection = nullptr;
NtMapViewOfSectionFunc *NtMapViewOfSection = nullptr;
NtCloseFunc *NtClose = nullptr;
#endif

/*============================================================================
 * POSIX Semaphore Wait Implementations
 *============================================================================*/
#ifndef _WIN32

#ifdef MDB_USE_POSIX_SEM
int
mdb_sem_wait(sem_t *sem)
{
   int rc;
   while ((rc = sem_wait(sem)) && (rc = errno) == EINTR) ;
   return rc;
}
#endif /* MDB_USE_POSIX_SEM */

#ifdef MDB_USE_SYSV_SEM
int
mdb_sem_wait(mdb_mutexref_t sem)
{
	int rc, *locked = sem->locked;
	struct sembuf sb = { 0, -1, SEM_UNDO };
	sb.sem_num = sem->semnum;
	do {
		if (!semop(sem->semid, &sb, 1)) {
			rc = *locked ? MDB_OWNERDEAD : MDB_SUCCESS;
			*locked = 1;
			break;
		}
	} while ((rc = errno) == EINTR);
	return rc;
}
#endif /* MDB_USE_SYSV_SEM */

#endif /* !_WIN32 */
