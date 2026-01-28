## Summary
Of the 5 pending test files (threads.cpp, large.cpp, errors.cpp, edge_cases.cpp, main.cpp), only 2 exist with the test_ prefix convention: test_errors.cpp (requires migration) and test_main.cpp (doctest boilerplate only, no migration needed). The other 3 files never existed in the repository.

## Details
## File Existence Verification

### Files from pending list that DO NOT exist:
1. **tests/doctest/threads.cpp** - Does not exist (neither with nor without `test_` prefix)
2. **tests/doctest/large.cpp** - Does not exist (neither with nor without `test_` prefix)
3. **tests/doctest/edge_cases.cpp** - Does not exist (neither with nor without `test_` prefix)

### Files from pending list that DO exist (with `test_` prefix):
1. **tests/doctest/test_errors.cpp** - EXISTS (511 bytes, 218 lines)
2. **tests/doctest/test_main.cpp** - EXISTS (minimal doctest runner file, 3 lines)

### Complete test file inventory:
All test files in tests/doctest/ follow the `test_*.cpp` naming convention:
- test_backup.cpp
- test_basic.cpp
- test_basic_ops.cpp
- test_comparison.cpp (completed in prior task)
- test_cursor_ops.cpp
- test_cursor_put.cpp
- test_database.cpp
- test_dupfixed.cpp
- test_dupsort.cpp
- test_env_config.cpp
- test_errors.cpp (NEEDS UPDATE)
- test_integerkey.cpp
- test_main.cpp (doctest runner only, no migration needed)
- test_readers.cpp
- test_subdbs.cpp
- test_txn.cpp
- test_write_flags.cpp

### Git history check:
No git history found for threads.cpp, large.cpp, or edge_cases.cpp - these files never existed in the repository.

### test_errors.cpp migration status:
The file still uses freestanding function calls:
- `fds::txn_begin()` - 8 occurrences (lines 25, 37, 70, 96, 123, 130, 147, 156, 176, 193)
- `fds::put()` - 5 occurrences (lines 43, 86, 111, 165, 186)
- `fds::cursor_open()` - 1 occurrence (line 197)

File also uses `.internal_ptr()` accessor for handle-to-raw-pointer conversions (indicating partial migration).

### test_main.cpp content:
```cpp
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"
```
This is a standard doctest runner file with no FDS API calls. No migration needed.

## Implications
## Impact on Epic Plan

1. **Three non-existent files in epic plan**: The epic state contains tasks for threads.cpp, large.cpp, and edge_cases.cpp which never existed. These tasks should be marked as invalid or removed.

2. **Two valid files identified**:
   - **test_errors.cpp**: Requires migration (has freestanding function calls)
   - **test_main.cpp**: No migration needed (doctest boilerplate only)

3. **Naming convention confirmed**: All actual test files use `test_` prefix, not the bare names specified in epic plan.

4. **Migration scope correction needed**: Epic plan references 5 files, but only 1 file (test_errors.cpp) actually exists and needs updating.