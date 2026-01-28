// XCursor Implementation - Stub File
//
// NOTE: The xcursor initialization functions (xcursor_init0/1/2)
// are currently implemented in core.cpp, not here. This is because:
//
// 1. FDS_xcursor contains fds::internal::cursor as a full member (not a pointer)
// 2. The init functions need access to fds::internal::cursor struct fields
// 3. The init functions need access to cursor flags (CursorFlags::Sub, CursorFlags::Initialized, etc.)
// 4. fds::internal::cursor and its flags are currently defined in core.cpp
//
// Once fds::internal::cursor is extracted to cursor.h by the sibling extraction
// task, the function implementations can be moved here from core.cpp.
//
// For now, this file exists as a placeholder and to document the
// dependency relationship.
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

// IMPORTANT: Do not add implementations here until fds::internal::cursor is extracted
// to cursor.h. See the header file xcursor.h for function declarations.
//
// The implementations for xcursor_init0(), xcursor_init1(), and
// xcursor_init2() are in core.cpp.
