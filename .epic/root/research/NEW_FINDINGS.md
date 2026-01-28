## Summary
Research confirms that using `fds::internal` namespace for opaque types is appropriate despite general advice favoring anonymous namespaces, because FDS requires forward declarations in public headers. The migration will be a breaking change for code improperly using raw opaque pointers, but this enforces the intended encapsulation boundary. The `assert_func` typedef should use `db_handle` following C++ callback best practices. Tests must be refactored to public API-only or moved inside the library, and all documentation must reference handle types exclusively.

## Details
## Opaque Types and Pimpl Idiom

**Standard Implementation:**
- Forward-declare opaque types **privately within the public class** (not in a separate namespace): `private: class impl;`
- Define full opaque type exclusively in `.cpp` files
- Use `std::unique_ptr<impl>` for automatic memory management
- Destructor and special members must be defined in `.cpp` file where complete type is visible
- **Do NOT place opaque types in a separate public namespace like `internal`** - this exposes them unnecessarily

**Pros and Cons:**
- **Pros**: Hides implementation dependencies, reduces compile times, breaks dependency cascades, enables binary compatibility
- **Cons**: Indirection overhead (pointer dereference + heap allocation), destructor must be in `.cpp`, increased memory footprint (8-byte pointer + allocation)

**Key Finding**: Standard pimpl does NOT use a separate `internal` namespace for the opaque type itself - it's forward-declared privately in the class. However, this conflicts with the FDS codebase where opaque types need forward declarations in headers for handle classes.

## Internal vs Public Namespace Organization

**Best Practices from Major Libraries:**

- **Anonymous namespaces in .cpp files** (preferred for true internal code):
  - Use `namespace { ... }` in `.cpp` files for file-local implementation details
  - Provides true privacy within translation unit, invisible outside
  - Prevents accidental exposure and ADL (Argument Dependent Lookup) issues

- **Nested `internal` namespaces** (less recommended but used by some):
  - **Boost**: Uses nested namespaces like `boost::asio::detail` despite general advice against it
  - **LLVM**: Uses single-level broad namespaces (`llvm::`), relies on anonymous namespaces in `.cpp`
  - **Abseil**: Uses single-level namespaces (`absl::`), avoids nested `internal` in public headers for ADL safety
  
**Consensus**: Namespaces disambiguate libraries, not internal project structure. For internal details: anonymous namespaces excel for `.cpp` privacy; named `internal` namespaces in headers risk global exposure.

**Critical for FDS**: Since FDS needs forward declarations of opaque types in the public header (for handle classes to reference them), the types MUST be in some namespace. Anonymous namespaces won't work for header forward declarations. Therefore, `fds::internal` namespace is appropriate despite general advice against nested `internal` namespaces.

## Callback Typedefs with Handle Types

**Modern C++ Best Practices:**
- Prefer `std::function<ReturnType(HandleType)>` for callbacks in pure C++ APIs
- Provides type safety, supports lambdas/member functions, no manual context management
- Callback parameters should use **public handle types** (e.g., `db_handle`), not raw opaque pointers

**C/C++ Hybrid APIs (like SQLite):**
- SQLite uses C-style callbacks: `int (*callback)(void* context, ...);`
- Opaque handles are passed alongside `void* context` parameter
- Never exposes raw SQLite struct pointers in callback signatures
- Pattern: `typedef void (*callback)(void* user_ctx, OpaqueHandle handle);`

**Key Finding for FDS**: The `assert_func` typedef should use `db_handle` (handle type) instead of raw `db*` pointer to maintain the abstraction boundary and align with handle-body idiom.

## Test Suite Organization

**Modern C++ Project Practices:**
- **Prioritize public API-only testing** to ensure stability and avoid coupling to unstable internals
- Structure tests in separate `tests/` directory, often mirroring source structure
- Use mocking/dependency injection for internal dependencies via public interfaces

**When Tests Need Internal Access:**

1. **Refactor to public-testable** (preferred): Redesign to test via public API
2. **Move tests inside library**: Place in `src/internal_tests/` with full internal access
   - Compile at library build time with preprocessor flags (e.g., `#ifdef UNIT_TESTS_ENABLED`)
   - Don't ship to users (adds to binary size)
   - Used for critical low-level validation

3. **Integration tests**: Cover internals via public entry points (slower but comprehensive)

**Key Principle**: Do NOT expose internal APIs for testing - this violates encapsulation and risks ABI breaks

**GoogleTest/Catch2 patterns**: Separate `tests/` directories, parallel execution, fixtures for isolation, AAA (Arrange-Act-Assert) pattern

## ABI Compatibility and Forward Declarations

**Critical ABI Implications:**

- **Namespace mismatches break linking**: If internal namespace uses inline namespaces for versioning, client code forward-declaring without exact structure will fail to link
  - Example: Client declares `library::internal::Type*` but library evolved to `library::inline v2::internal::Type`
  - Mangled symbol names include full namespace hierarchy

- **Type definition changes propagate breaks**: Changing definitions of forward-declared internal types (adding members, changing layout, template parameters) **CAN break ABI compatibility** even if forward declaration stays identical
  - Affects size, alignment, and name mangling
  - Creates undefined behavior risks similar to forward-declaring `std` types

**Recommendations:**
- Provide official forward-declaration headers to control exact declarations
- Avoid client-side forward declarations into library namespaces
- Use inline namespaces internally for versioning without public exposure

**For FDS**: Forward-declaring opaque types in `fds::internal` namespace is acceptable because:
1. They're only used by private members of public handle classes (no client access)
2. Client code won't forward-declare them independently
3. Changes to definitions won't affect clients who only use handles

## Namespace Migration Techniques

**Common Pitfalls:**
- Namespace pollution from `using` directives in headers
- Linker errors due to mismatched mangled names after migration
- ODR violations if include orders vary
- Breaking client code relying on unqualified access

**Compatibility Techniques:**

1. **Namespace aliases**: `namespace old = new_ns::v1;` (Boost-recommended)
   - Single-point change for migration
   - Requires client updates but minimizes scope

2. **Inline namespaces** (C++11+): `namespace lib { inline namespace v2 { Type t; } }`
   - Backward-compatible versioning
   - Automatic latest-version resolution
   - `lib::Type` resolves to latest inline version

3. **Using declarations** (in `.cpp` only): `using std::type;`
   - Reduces qualification in implementation
   - NEVER in headers (causes pollution)

4. **Explicit qualification**: `new_ns::Type t;`
   - No pollution, safest long-term
   - Verbose but clear

**Migration Strategy:**
- Short-term: Qualify in headers, use declarations in `.cpp`
- Long-term: Migrate to explicit qualification or inline namespaces
- Avoid `using namespace` directives globally

**For FDS Migration**: Moving from `fds::db` to `fds::internal::db` is a breaking change but acceptable because:
1. It's an internal implementation detail
2. Clients should only use `fds::db_handle` (no breakage for proper usage)
3. Any code directly using `fds::db*` was violating encapsulation anyway

## Documentation Best Practices

**Public API Documentation Rules:**

- **Reference only handle types**, never opaque types
- Document exclusively in public headers at first declaration
- Use Javadoc-style blocks (`/** */` or `///`)
- Structure: `@brief`, `@param [in/out]`, `@return`, `@note` for usage patterns
- Imperative voice for summaries (e.g., "Creates a handle")
- Provide examples showing handle usage, error handling, threading constraints
- Emphasize const-correctness

**Doxygen Configuration to Hide Internals:**
- Mark opaque types and private headers with `@internal` tag
- Set `EXTRACT_PRIVATE=NO` and `EXTRACT_STATIC=NO`
- Use `EXCLUDE_SYMBOLS` for internal namespaces
- Enable `JAVADOC_AUTOBRIEF=YES` and `MARKDOWN_SUPPORT=YES`

**Critical for FDS**: All documentation in `fds.h` should reference `db_handle`, `txn_handle`, `cursor_handle` types, never `fds::internal::db`, `fds::internal::txn`, etc. Comments should not leak implementation details.

## Implications
## Impact on FDS API Encapsulation Task

**1. Namespace Strategy Validation:**
- Using `fds::internal` namespace for opaque types is **appropriate and necessary** for FDS's architecture
- While general advice favors anonymous namespaces in `.cpp`, FDS requires forward declarations in the public header (for handle class private members)
- This aligns with Boost's approach (nested `detail`/`internal` namespaces) despite differing from LLVM/Abseil minimalism

**2. Migration Will Be Breaking (But Justifiable):**
- Moving `fds::db/txn/cursor` to `fds::internal::db/txn/cursor` is a breaking change
- However, this only affects code that improperly used opaque pointers directly
- Code properly using handles (`db_handle`, `txn_handle`, `cursor_handle`) remains unaffected
- No compatibility layer needed - this is an intentional encapsulation boundary enforcement

**3. Assert Function Callback Pattern:**
- Current `typedef void assert_func(db *env, const char *msg);` violates best practices
- Should be: `typedef void assert_func(db_handle env, const char *msg);` or `typedef std::function<void(db_handle, const char*)> assert_func;`
- Using handle type maintains abstraction and follows C++/C hybrid API patterns (similar to SQLite's approach)
- For C++17 compatibility, `std::function` is available and preferred

**4. Test Suite Implications:**
- Tests currently include internal headers (e.g., `env.h` in test_basic.cpp)
- These tests must be refactored to use only public API OR moved inside library
- Modern practice strongly favors public API-only testing
- Tests using `fds::internal::` symbols after migration indicate improper test design

**5. ABI Compatibility Considerations:**
- Forward-declaring opaque types in `fds::internal` is ABI-safe because:
  - Client code won't independently forward-declare them (they're in internal namespace)
  - Only used in private members of handle classes
  - Changes to definitions don't affect public handle interface
- Important: Maintain consistent forward declaration location in public header

**6. Documentation Requirements:**
- All comments in `fds.h` must be audited to remove references to opaque types
- Documentation should exclusively reference handle types
- `@param` tags must use `db_handle`, never `db*` or `fds::internal::db*`
- Internal namespace should be marked with Doxygen `@internal` or excluded via config

**7. Implementation File Organization:**
- Non-public functionality in `.cpp` files should use anonymous namespaces where possible
- Only use `fds::internal` for items that must be shared across translation units
- This hybrid approach (anonymous + internal namespace) follows best practices

**8. Success Criteria Validation:**
- The grep commands in success criteria are appropriate for verification
- Checking for raw pointer types in public API is correct approach
- Documentation audit via `@param/@return/@brief` grep is necessary and sufficient

**9. Anti-Pattern Alert:**
- Creating `fds::internal` namespace but leaving some internals in `fds` namespace would fail the consistency requirement
- Moving everything to internal would over-hide (some functionality may be reasonably public)
- Must carefully distinguish "internal implementation" from "advanced but public" APIs

**10. No Technical Blockers:**
- All required techniques are well-established in C++17
- No experimental features needed
- Migration is straightforward: namespace move + typedef update + test refactoring
- Build system (Meson) requires no changes for namespace modifications

## Review Notes
- CRITICAL CONTRADICTION: The findings recommend using `db_handle` for the `assert_func` typedef, but the current requirement states it should be updated to use `db_handle` instead of raw `db` pointer. However, the findings also present `std::function<void(db_handle, const char*)>` as an alternative, which creates ambiguity about whether `assert_func` should be a typedef at all versus a callback interface. This needs clarification before implementation.
- SCOPE AMBIGUITY: The findings extensively discuss Pimpl idiom and suggest forward-declaring opaque types privately within public classes (standard practice), but the requirement explicitly states opaque types should be moved to `fds::internal` namespace with forward declarations in the public header. The findings justify this departure from standard practice but don't clearly reconcile whether FDS should also consider the Pimpl approach with private forward declarations inside handle classes alongside the `fds::internal` namespace placement.
- TEST REFACTORING COMPLEXITY: The findings state tests currently include internal headers (e.g., `env.h`) and must be refactored to public API-only OR moved inside the library. However, the findings don't provide specific guidance on how to test internal functionality that has no reasonable public API representation, which could block test refactoring decisions.
- INLINE NAMESPACE VERSIONING NOT ADDRESSED: The findings mention inline namespaces as a compatibility technique but don't address whether FDS should use them for future versioning. The requirement doesn't mention versioning strategy, but forward declarations in headers become brittle if inline namespace structure changes later.
- DOXYGEN CONFIGURATION UNDERSPECIFIED: While the findings mention Doxygen configuration for hiding internals, the FDS project structure and current Doxygen setup isn't evaluated. The requirement to verify documentation via grep commands is valid but incomplete without knowing if Doxygen is actually configured and enabled.
- ASSUMPTION: The findings assume all 'opaque types' (db, table, cursor, transaction, index, blob) should move as a cohesive group to `fds::internal`. The requirement doesn't explicitly exclude any of these, but the findings don't analyze whether some might be more public than others based on current API exposure.