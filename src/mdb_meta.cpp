/** @file mdb_meta.cpp
 *	@brief LMDB Meta Page Operations Implementation
 *
 *	This file currently serves as a compilation unit for the meta module.
 *	Meta-related functions (mdb_env_read_header, mdb_env_pick_meta,
 *	mdb_env_init_meta0, mdb_env_init_meta) will be moved here in a future
 *	phase when MDB_env is extracted to its own header.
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

#include "mdb_meta.h"

/* Future: Move meta page operations here when MDB_env is extracted */
