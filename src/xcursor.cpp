/** @file mdb_xcursor.cpp
 *	@brief LMDB XCursor Implementation - Stub File
 *
 *	NOTE: The xcursor initialization functions (xcursor_init0/1/2)
 *	are currently implemented in mdb.cpp, not here. This is because:
 *
 *	1. FDS_xcursor contains FDS_cursor as a full member (not a pointer)
 *	2. The init functions need access to FDS_cursor struct fields
 *	3. The init functions need access to cursor flags (CursorFlags::Sub, CursorFlags::Initialized, etc.)
 *	4. FDS_cursor and its flags are currently defined in mdb.cpp
 *
 *	Once FDS_cursor is extracted to mdb_cursor.h by the sibling extraction
 *	task, the function implementations can be moved here from mdb.cpp.
 *
 *	For now, this file exists as a placeholder and to document the
 *	dependency relationship.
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

/*
 * IMPORTANT: Do not add implementations here until FDS_cursor is extracted
 * to mdb_cursor.h. See the header file mdb_xcursor.h for function declarations.
 *
 * The implementations for xcursor_init0(), xcursor_init1(), and
 * xcursor_init2() are in core.cpp.
 */
