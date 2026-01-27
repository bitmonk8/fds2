# Migrate FDS2 from Freestanding Functions to C++ Member Functions

## Why
Improve C++ code idiomaticity and developer ergonomics. Member functions enable better IDE tooling (code completion, navigation), clearer ownership semantics, and align with modern C++ conventions. This makes the codebase more maintainable and easier to work with.

## What
Refactor FDS2 API from freestanding functions in the `fds::` namespace to member functions on C++ classes, following the patterns described in METHODS.md:

### Public API (Opaque Types)
- Introduce handle classes (`db_handle`, `txn_handle`, `cursor_handle`) in `fds.h`
- Handle classes wrap pointers to opaque types (`db*`, `txn*`, `cursor*`)
- Create `src/fds.cpp` with handle method implementations that forward to internal code
- Convert all functions matching pattern `type_operation(type* ptr, ...)` to member functions on handles
- Root creation functions (e.g., `db_create`) remain freestanding but take handle references as output parameters
- All public API uses handle types exclusively—no raw pointer usage for opaque types

### Internal Code (Internal Types)
- Convert internal functions matching pattern `type_operation(type* ptr, ...)` to member functions on raw types
- Add member function declarations directly to structs in internal headers (`cursor.h`, `txn.h`, `env.h`)
- Update implementations in `.cpp` files to use member function syntax
- Update all call sites to use member syntax: `ptr->method()` instead of `type_method(ptr)`

### Handle Class Design
- Non-owning (no RAII, no automatic resource management)
- Private constructor from raw pointer (only internal code via `friend` can construct)
- Public default constructor, copy constructor, copy assignment
- Pointer-like comparison operators (`==`, `!=`, `<`, etc.)
- Explicit `bool` conversion operator
- No public access to underlying raw pointer
- Handle classes visible only to FDS internals via friendship, never expose implementation details to users

### Constraints
- **Pure refactoring**: No functionality changes, no behavior changes
- **No exceptions**: Continue using return codes for error handling
- **No callback modernization**: Keep existing function pointer types
- **No backwards compatibility**: Clean break, consumers must update their code
- **Pattern-based conversion only**: Only convert functions matching `type_operation(type* ptr, ...)` pattern

## Success Criteria
- [ ] All functions matching pattern `type_operation(type* ptr, ...)` for opaque types (`db`, `txn`, `cursor`) are member functions on handle classes in public API
- [ ] All functions matching pattern `type_operation(type* ptr, ...)` for internal types are member functions on raw types
- [ ] Public header `fds.h` contains handle class declarations (`db_handle`, `txn_handle`, `cursor_handle`) with all public methods
- [ ] File `src/fds.cpp` exists and contains handle method implementations
- [ ] `grep -E '(db|txn|cursor) *\*' src/fds.h` shows no raw pointer usage for opaque types in public API (except in forward declarations and private handle members)
- [ ] Handle classes have private constructors from raw pointers with appropriate `friend` declarations
- [ ] Handle classes have no public `get()`, `operator->()`, or raw pointer access methods
- [ ] Handle classes are non-owning (no destructors that free resources, no move semantics, no unique_ptr-like semantics)
- [ ] Internal headers (`cursor.h`, `txn.h`, `env.h`) have member function declarations added to their struct definitions
- [ ] Internal `.cpp` files use member function syntax (`ptr->method()`) not freestanding (`type_method(ptr)`)
- [ ] No code comments referencing migration, old API, or "things used to be" patterns
- [ ] `grep -E '(cursor_|txn_|db_)[a-z_]+\(' src/*.cpp src/*.h` returns only functions that DON'T match the conversion pattern
- [ ] All existing tests pass with no behavior changes

## Negative Cases (What Would Mean Failure)
Even if code compiles and tests pass, these outcomes indicate FAILURE:
- **Incomplete pattern conversion**: Functions matching `type_operation(type* ptr, ...)` still exist as freestanding instead of members
- **Mixed public API**: Public API exposes both raw pointers AND handles for same opaque type
- **Leaked implementation details**: Users including only `fds.h` can see internal structure of opaque types (beyond what friendship allows)
- **Accidental ownership**: Handle classes have destructors that free resources, move constructors, or unique ownership semantics
- **Behavior changes**: Any observable difference in functionality compared to pre-refactoring code
- **Migration artifacts**: Comments like "this used to be here" or backwards compatibility shims
- **Partial conversions**: A function is converted but its old freestanding declaration still exists
- **Inconsistent internal code**: Some internal call sites still use old freestanding function names instead of member syntax

## Anti-Patterns (Technically Correct But Wrong)
Implementations that satisfy literal requirements but miss the intent:
- **Over-conversion**: Converting functions that don't match the `type_operation(type* ptr, ...)` pattern
- **Under-conversion**: Missing functions that do match the pattern
- **RAII introduction**: Adding smart ownership, destructors, or move semantics to handles (violates "non-owning" requirement)
- **Exception handling**: Using C++ exceptions instead of return codes (violates "no exceptions" requirement)
- **Callback modernization**: Converting function pointers to `std::function` or lambdas (violates "don't modernize callbacks")
- **Feature additions**: Adding new functionality, helper methods, or utilities beyond pure API refactoring
- **Backwards compatibility**: Keeping old freestanding functions with deprecation warnings, or maintaining dual APIs
- **Migration comments**: Code comments explaining what changed or how things used to work
- **Public raw pointer access**: Adding `get()` or similar methods to handle classes
- **Non-private handle construction**: Allowing users to construct handles from raw pointers directly

## Removal Verification
After completion, these should NOT exist in any form:
- Freestanding function declarations matching `type_operation(type* ptr, ...)` pattern for opaque types in `fds.h`
- Freestanding function declarations matching `type_operation(type* ptr, ...)` pattern for internal types in internal headers
- Freestanding function implementations matching the conversion pattern in `.cpp` files
- Call sites using old freestanding syntax (e.g., `db_open(env, ...)` instead of `env->open(...)`)
- Comments referencing "old API", "migration", "used to be", "backwards compatibility", or "deprecated"
- Any backwards compatibility shims or wrapper functions