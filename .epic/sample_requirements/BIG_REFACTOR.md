# FDS Codebase Modernization: Remove Legacy Support and Enforce Modern C++ Practices

## Why
The FDS codebase contains legacy features and patterns that reduce code quality, maintainability, and clarity:
- Big endian support adds complexity for a platform that will never be used
- Macros reduce type safety and debuggability compared to modern C++ alternatives
- `FDS_` prefixes on types are redundant noise when using namespaces
- Symbols polluting the global namespace create collision risks and violate encapsulation
- Redundant namespace open/close blocks hurt readability

Removing these legacy patterns will result in cleaner, more maintainable, type-safe code that fully embraces modern C++ practices and namespaces.

## What
This task delivers a comprehensively modernized FDS codebase with the following changes:

1. **Big Endian Removal**: Complete elimination of all big endian support code, leaving only little endian implementation
   - Remove all big endian code paths, conditional compilation, and runtime detection
   - Remove tests that verify big endian behavior
   - Code should appear as if big endian was never supported

2. **Macro Conversion**: Convert C preprocessor macros to modern C++ where possible
   - Constants: Convert to `constexpr` variables
   - Functions: Convert to `inline` functions
   - Retain macros only when necessary for conditional compilation (`#ifdef` patterns)
   - Leave macros that cannot be converted to constexpr/inline

3. **Type Prefix Removal**: Remove `FDS_` prefix from all types
   - Rename all types from `FDS_TypeName` to `TypeName`
   - No deprecated aliases or backward compatibility shims
   - Clean break - users will update their code

4. **Namespace Organization**: Enforce strict namespace discipline
   - Public API: `fds::` namespace only
   - Internal non-public symbols: `fds::internal::` namespace
   - .cpp file locals: anonymous namespace
   - Zero symbols in global namespace (except macros, which aren't affected by namespaces)
   - Client/test code: NOT in `fds::` or `fds::internal::`, free to choose their own namespace

5. **Namespace Cleanup**: Eliminate redundant namespace open/close patterns
   - Remove instances where the same namespace is closed then immediately reopened in a single file
   - Each namespace should have minimal, consolidated declaration blocks per file

## Success Criteria
- [ ] `git grep -i "big.*endian\|endian.*big" -- '*.cpp' '*.h'` returns no results (or only comments explaining little-endian assumption)
- [ ] `git grep "BYTE_ORDER\|BIG_ENDIAN\|LITTLE_ENDIAN" -- '*.cpp' '*.h'` returns no conditional compilation based on endianness
- [ ] `git grep "#define [A-Z_]*" -- '*.h' '*.cpp' | grep -v "#ifdef\|#ifndef\|#endif"` shows only macros used for conditional compilation or macros that cannot be converted
- [ ] `git grep "constexpr\|inline" -- '*.h'` shows modern C++ replacements for former macro constants/functions
- [ ] `git grep "typedef.*FDS_\|struct FDS_\|class FDS_\|enum FDS_" -- '*.h' '*.cpp'` returns nothing
- [ ] `git grep "using FDS_.*=\|typedef.*FDS_" -- '*.h' '*.cpp'` returns nothing (no deprecated aliases)
- [ ] All public types are accessible as `fds::TypeName` (not `FDS_TypeName`)
- [ ] `git grep "^[^/]*\(class\|struct\|enum\|typedef\|using\).*[^:]$" -- '*.h' | grep -v "namespace"` returns no type definitions in global namespace
- [ ] `git grep "^[^/]*\(void\|int\|bool\|auto\|static\|inline\|constexpr\).*(" -- '*.h' | grep -v "::"` returns no functions in global namespace (excluding macros)
- [ ] No `.cpp` or `.h` file contains the same namespace being closed and immediately reopened (e.g., `} // namespace fds::internal` followed by `namespace fds::internal {`)
- [ ] All test code resides outside `fds::` and `fds::internal::` namespaces
- [ ] Static analysis confirms: global namespace contains only macros, everything else is properly namespaced

## Negative Cases (What Would Mean Failure)
Even if code compiles and tests pass, these outcomes indicate failure:
- Any big endian code paths remain (even if unreachable)
- Macros converted to inline functions that should have been `constexpr`, or vice versa
- Types with `FDS_` prefix still exist anywhere in the codebase
- Backward compatibility aliases like `using FDS_OldName = fds::NewName`
- Non-macro symbols (types, functions, variables) in the global namespace
- Internal implementation details in the public `fds::` namespace instead of `fds::internal::`
- Public `.cpp` file-local helpers not in anonymous namespace
- Client or test code placed in `fds::` or `fds::internal::` namespaces
- Same namespace opened multiple times in a single file when it could be consolidated
- Comments like "TODO: remove deprecated FDS_ types" or "legacy compatibility"

## Anti-Patterns (Technically Correct But Wrong)
Implementations that satisfy the literal request but miss the intent:
- Keeping big endian code but `#ifdef`-ing it out with disabled flags (should be deleted entirely)
- Converting macros to `const` instead of `constexpr` (loses compile-time evaluation guarantees)
- Renaming `FDS_Type` to `Type` but leaving it in global namespace instead of `fds::`
- Creating `fds::public_api::` and `fds::private_api::` instead of using `fds::` and `fds::internal::`
- Putting `.cpp` file locals in `fds::internal::` instead of anonymous namespace
- Adding comments explaining removed features instead of just deleting them
- Leaving "dead" namespace blocks like `namespace fds { /* nothing here */ }`
- Creating new inconsistencies while fixing old ones (e.g., some internal symbols in `fds::internal::`, others in anonymous namespace without clear rationale)

## Removal Verification
After completion, these should NOT exist in any form:
- Big endian support code, conditional compilation, or runtime endianness detection
- Tests verifying big endian behavior or endianness-agnostic behavior
- Type names prefixed with `FDS_` (e.g., `FDS_tid`, `FDS_SomeType`)
- Backward compatibility aliases for renamed types
- Any non-macro symbols in the global namespace
- Redundant namespace close/open patterns within single files
- Comments referencing removed big endian support or deprecated `FDS_` prefixed types
