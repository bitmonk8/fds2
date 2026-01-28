## Summary
Two test files (test_basic.cpp, test_utils.h) unnecessarily include env.h but don't use it. Two other test files (test_txn.cpp, test_cursor_ops.cpp) use public API methods get_db() and get_txn() that return internal types for identity comparison testing. The public API intentionally exposes internal types via these getters marked "useful for testing/diagnostics", creating a design tension with the requirement that tests use only public API.

## Details
## Test Files Including Internal Headers

**Files with direct internal header includes:**
1. **tests/doctest/test_basic.cpp:3** - `#include "env.h"`
   - Actual usage: NONE - the file only uses public API (db_handle, lib_version, errstr)
   - Status: Unnecessary include, can be safely removed

2. **tests/doctest/test_utils.h:16** - `#include "env.h"`
   - Actual usage: NONE - the file only uses public API (db_handle, txn_handle, tid)
   - Status: Unnecessary include, can be safely removed

## Test Files Using Internal Types via Public API

**Files accessing fds::internal types through public getter methods:**

1. **tests/doctest/test_txn.cpp** (lines 25, 37, 194, 195, 274-276)
   - Uses: `txn_handle::get_db()` which returns `fds::internal::db*`
   - Usage pattern: Comparing returned internal pointer to db_handle using`operator==(const internal::db*)`
   - Purpose: Testing that `txn.get_db()` returns the correct environment handle
   - Lines:
     - 25: `fds::internal::db *const txn_env = txn.get_db();`
     - 26: `CHECK(tenv.env == txn_env);`
     - Similar patterns at lines 37-38, 194-195, 274-276

2. **tests/doctest/test_cursor_ops.cpp** (lines 33, 50, 105)
   - Uses: `cursor_handle::get_txn()` which returns `fds::internal::txn*`
   - Uses: `cursor_handle::get_tid()` which returns `fds::tid` (public type, not internal)
   - Usage pattern: 
     - Line 33: `fds::internal::txn *const returned_txn = cursor.get_txn();`
     - Line 34: `CHECK(txn == returned_txn);` (using txn_handle's `operator==(const internal::txn*)`)
     - Line 105: `CHECK(txn2 == cursor.get_txn());` (direct comparison)
   - Purpose: Testing cursor-txn relationship

## Public API Methods Exposing Internal Types

From src/fds.h analysis:

1. **txn_handle::get_db()** (line 861)
   - Returns: `internal::db*`
   - Documented as public API method

2. **cursor_handle::get_txn()** (line 1073)
   - Returns: `internal::txn*`
   - Documented as public API method

3. **cursor_handle::renew(internal::txn*)** (line 1070)
   - Parameter: `internal::txn*`
   - Has convenience overload accepting `txn_handle&` at line 1072

4. **Comparison operators** (lines 891-892, 1150-1151)
   - `txn_handle::operator==(const internal::txn* other)`
   - `db_handle::operator==(const internal::db* other)`
   - Explicitly marked with comment "useful for testing/diagnostics"

## Total Test Files Count

- Total .cpp test files: 17
- Total .h test files: 1 (test_utils.h)
- Files including internal headers: 2 (test_basic.cpp, test_utils.h)
- Files using internal types: 2 (test_txn.cpp, test_cursor_ops.cpp)
- Files needing refactoring: 4 total (2 with includes + 2 with usage)

## Dependencies and Constraints

1. **Public API currently exposes internal types** - The handle classes have getter methods (get_db, get_txn) that return raw internal pointers
2. **Comparison operators depend on internal types** - Handle comparison with raw pointers requires internal type visibility
3. **Test coverage depends on internal access** - Tests verify handle-internal pointer relationships (e.g., "txn returns correct environment")
4. **No actual internal implementation access** - Tests don't access internal struct members, only use returned pointers for identity comparison

## Implications
## Key Findings Affecting Refactoring Strategy

**1. Minimal Direct Internal Header Usage**
- Only 2 files include internal headers (test_basic.cpp, test_utils.h)
- Both includes are UNNECESSARY - neither file uses anything from env.h
- Quick fix: Simply remove the #include "env.h" lines

**2. Public API Already Exposes Internal Types**
- The handle classes intentionally expose internal pointers via getter methods
- Comparison operators are explicitly designed for "testing/diagnostics" use
- This creates a design tension: the public API explicitly provides test-oriented features that leak internal types

**3. Tests Are Using Documented Public API**
- `get_db()` and `get_txn()` are public methods, not private/friend access
- Tests using these methods are technically following public API contracts
- The question becomes: Should these getter methods exist in public API at all?

**4. Three Possible Refactoring Approaches**

**Option A: Remove getter methods from public API**
- Remove `get_db()`, `get_txn()` methods
- Remove raw pointer comparison operators
- Tests would fail to compile
- Requires alternative test approach (move tests to library or test differently)
- Most consistent with "tests only use public API" goal

**Option B: Keep getters but change return type to handle**
- Change `get_db()` to return `db_handle` instead of `internal::db*`
- Change `get_txn()` to return `txn_handle` instead of `internal::txn*`
- Tests would need minimal changes (remove explicit internal:: type declarations)
- Maintains test coverage without exposing internal namespace
- Still allows identity comparisons via handle-to-handle comparison

**Option C: Move tests using internal types into library**
- Keep getter methods as-is (internal type returns)
- Move test_txn.cpp and test_cursor_ops.cpp into src/ with #ifdef UNIT_TESTS_ENABLED
- Tests compile with full internal access
- Public header still exposes internal types via getters
- Doesn't solve the "public API leaking internal types" problem

**5. Design Inconsistency Detected**
- Requirements state "tests only use public API"
- But public API explicitly provides methods returning internal types "for testing/diagnostics"
- This contradiction needs resolution: Either internal-returning methods are acceptable public API, or they should be removed/changed

**6. cursor_handle::renew() Already Has Good Pattern**
- Has both `renew(internal::txn*)` AND convenience overload `renew(txn_handle&)`
- This dual-signature pattern could be applied to other methods
- Allows backward compatibility while preferring handle types

**7. Compilation Will Not Break Immediately**
- Tests currently include "env.h" but fds.h already has forward declarations of internal types
- Removing env.h includes won't break compilation for getter method usage
- Tests will still see `fds::internal::db*` type via fds.h forward declarations
- Breaking change only occurs if getter methods are removed or signatures changed