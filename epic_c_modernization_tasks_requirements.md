# C Codebase Modernization for Modern C++ Readability

## Why
The codebase currently uses legacy C patterns that reduce readability for developers familiar with modern C++. This modernization effort aims to improve code maintainability by converting C89/C-style patterns to their modern C++ equivalents, making the code easier to read and understand.

## What
Implement all four modernization tasks described in MODERNIZE.md across the src folder:

### 1. Variable Declarations at Point of First Use
- Convert C89-style variable declarations (declared at block start) to C99+ style (declared at point of first use)
- Minimize variable scope by declaring variables where they are first needed
- Apply to all code in the src folder

### 2. Goto-Based Error Handling to RAII
- Replace goto-based cleanup patterns with RAII classes for automatic resource cleanup
- Create a new `scope_exit` class matching the C++23 standard for general-purpose cleanup
- Define local RAII helper classes in files where `scope_exit` is not appropriate
- Retain error codes; do not introduce exceptions
- Apply to all code in the src folder

### 3. Volatile to Atomic (Limited Scope)
- Replace `volatile` with `std::atomic<T>` **only** at these two specific locations:
  - `mdb_copy.h:61` - `mc_error` field
  - `mdb_env.h:59` - `me_close_readers` field
- Do NOT change other volatile usages (they are memory-mapped interprocess structs)

### 4. Typedef Struct Simplification
- Convert `typedef struct Name { ... } Name;` patterns to simple `struct Name { ... };`
- Apply to all code in the src folder

## Success Criteria
- [ ] All variable declarations in src folder are moved to point of first use (no C89-style block-start declarations)
- [ ] A `scope_exit` class matching C++23 standard is implemented and available for use
- [ ] All goto-based error handling patterns in src folder are replaced with RAII-based cleanup
- [ ] `volatile int mc_error` in mdb_copy.h is changed to `std::atomic<int> mc_error`
- [ ] `volatile int me_close_readers` in mdb_env.h is changed to `std::atomic<int> me_close_readers`
- [ ] All typedef struct patterns in src folder are simplified to direct struct definitions
- [ ] Code compiles successfully after all changes
- [ ] All existing tests pass after all changes