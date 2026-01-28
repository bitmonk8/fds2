## Summary
The files tests/doctest/dupsort.cpp and tests/doctest/compare.cpp do not exist. The actual files are test_dupsort.cpp and test_comparison.cpp, both of which still require migration to handle types and member function syntax.

## Details
## File Existence Verification

### Non-existent Files Referenced in Epic Tasks:
- **tests/doctest/dupsort.cpp** - DOES NOT EXIST
- **tests/doctest/compare.cpp** - DOES NOT EXIST

### Actual Files That Do Exist:
- **tests/doctest/test_dupsort.cpp** - EXISTS (403 lines)
- **tests/doctest/test_comparison.cpp** - EXISTS (341 lines)

### Complete List of Test Files in tests/doctest/:
1. test_main.cpp
2. test_comparison.cpp
3. test_dupfixed.cpp
4. test_dupsort.cpp
5. test_errors.cpp
6. test_integerkey.cpp
7. test_subdbs.cpp
8. test_basic.cpp
9. test_basic_ops.cpp
10. test_cursor_put.cpp
11. test_cursor_ops.cpp
12. test_txn.cpp
13. test_database.cpp
14. test_env_config.cpp
15. test_readers.cpp
16. test_backup.cpp
17. test_write_flags.cpp

Total: 17 test files, all prefixed with "test_"

### Migration Status of Actual Files:

**test_dupsort.cpp:**
- Contains 31 uses of `.internal_ptr()` (accessing raw pointers from handles)
- Contains 42 uses of freestanding functions: `fds::put()`, `fds::del()`, `fds::table_stat()`, `fds::cursor_open()`, `fds::txn_begin()`, `fds::cmp()`, `fds::dcmp()`
- Uses handle types (`fds::txn_handle`, `fds::cursor_handle`) but still calls freestanding functions with `.internal_ptr()`
- **STATUS: NEEDS MIGRATION** - must convert freestanding function calls to member function syntax

**test_comparison.cpp:**
- Contains 38 uses of `.internal_ptr()` 
- Contains 48 uses of freestanding functions: `fds::put()`, `fds::cmp()`, `fds::dcmp()`, `fds::table_stat()`, `fds::cursor_open()`, `fds::txn_begin()`
- Uses handle types but still calls freestanding functions with `.internal_ptr()`
- **STATUS: NEEDS MIGRATION** - must convert freestanding function calls to member function syntax

### Pattern Confirmed:
The epic task descriptions contain incorrect file names missing the "test_" prefix. This is consistent with previous findings for stat.cpp (should be test_stat.cpp but doesn't exist) and flags.cpp (should be test_write_flags.cpp).

## Implications
## Impact on Planning

1. **File naming error is systemic**: All epic tasks referencing tests/doctest/ files are using incorrect names without the "test_" prefix. Task descriptions should reference:
   - `test_dupsort.cpp` (not `dupsort.cpp`)
   - `test_comparison.cpp` (not `compare.cpp`)

2. **Both files DO exist and DO need migration**: Unlike stat.cpp and flags.cpp which truly don't exist, test_dupsort.cpp and test_comparison.cpp are real files that require actual implementation work.

3. **Migration work required**: Both files use the intermediate pattern where handle types are adopted but freestanding function calls with `.internal_ptr()` are still present. They need conversion to pure member function syntax.

4. **No phantom tasks**: The work items for dupsort and comparison functionality are legitimate - only the file names in task descriptions are wrong. The actual test files covering this functionality exist and need updating.