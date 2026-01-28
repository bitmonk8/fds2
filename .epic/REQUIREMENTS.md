# FDS API Encapsulation and Internal Namespace Cleanup

## Why
Establish clear API boundaries to improve clarity for both users and library developers. This separation of responsibility makes it obvious what's public API (stable, supported) versus internal implementation details (subject to change). Users get a cleaner interface to work with, while maintainers gain freedom to refactor internals without breaking contracts.

## What
1. **Public Header Cleanup (fds.h)**:
   - Move opaque types from `fds` namespace to `fds::internal` namespace
   - Allow forward declarations of internal types in `fds::internal` namespace (used only by private parts of public types)
   - Update `assert_func` typedef to use `db_handle` instead of raw `db` pointer
   - Update all public documentation/comments to reference handle types, never opaque types
   - Ensure all public functions/typedefs use handle types consistently

2. **Internal Implementation Cleanup**:
   - Move all non-public functionality to `fds::internal` namespace or anonymous namespaces (for .cpp-local code)
   - Review all internal files for proper encapsulation

3. **Test Suite Review**:
   - Ensure tests only use public API
   - For tests using internal functionality, either:
     - Move test into fds library (using doctest)
     - Promote the API to public if it's reasonable to expose (following public API conventions)

## Success Criteria
- [ ] `grep -r "namespace fds {" fds.h` shows no opaque type declarations in `fds` namespace (only in `fds::internal`)
- [ ] All forward declarations of opaque types in fds.h are in `fds::internal` namespace
- [ ] `grep "assert_func" fds.h` shows it uses `db_handle` (or equivalent handle type), not raw `db*`
- [ ] `grep -E "(db|table|cursor|transaction|index|blob)\\*" fds.h` (excluding comments) only appears in `fds::internal` context, never in public API signatures
- [ ] All documentation comments in fds.h reference only handle types (`db_handle`, `table_handle`, etc.), verified by `grep -E "@(param|return|brief)" fds.h` containing no raw opaque type names
- [ ] All non-public functionality in .cpp files is either in `fds::internal` namespace or anonymous namespaces
- [ ] All tests compile using only public API (no `fds::internal` usage) OR have been moved into fds library OR the used functionality has been promoted to public API
- [ ] All public functions/typedefs consistently use handle types in their signatures

## Negative Cases (What Would Mean Failure)
Even if code compiles and tests pass, these outcomes indicate failure:
- A user examining fds.h could still easily access or discover internal opaque types in the `fds` namespace
- Comments or documentation in fds.h still leak implementation details or mention internal types
- The boundary between public/internal is unclear or applied inconsistently (some internals marked, others not)
- Tests still directly access `fds::internal` symbols without justification

## Anti-Patterns (Technically Correct But Wrong)
Implementations that satisfy the literal request but miss the intent:
- Moving things to `fds::internal` that should actually be public API (over-hiding useful functionality)
- Making the internal namespace boundaries correct but leaving confusing/inconsistent naming conventions
- Creating proper encapsulation in headers but leaving .cpp implementation scattered and disorganized