# Findings: Add all db method declarations to db_handle (open, close, sync, copy, copyfd, copy2, copyfd2, stat, info, set_flags, get_flags, get_path, get_fd, set_mapsize, set_max_readers, get_max_readers, set_max_tables, get_max_keysize, set_userctx, get_userctx, reader_list, reader_check, table_close) and implement in fds.cpp forwarding to internal db members

## Discoveries During Implementation

The plan specified 23 methods but the actual count is 24 methods - all methods from db struct in env.h (21 methods, with close_env mapped to close) plus 3 freestanding functions (reader_list, reader_check, table_close). The plan also listed set_assert in edge cases but it's actually part of the db struct methods in env.h line 159, so it was included in the implementation.

## Implications
These discoveries were made during implementation and may require plan adjustments.
