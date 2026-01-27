## Summary
Research gathered comprehensive best practices for C-to-C++ member function migration covering ABI compatibility, handle class design patterns, namespace management, verification strategies, and real-world examples from LMDB and modern C++ libraries.

## Details
# External Research Findings: C++ Member Function Migration Best Practices

## 1. ABI Compatibility During API Refactoring

### Safe Changes
- Adding non-virtual member functions to exported classes preserves ABI (no vtable/layout changes)
- Using return codes instead of exceptions maintains ABI stability (exceptions depend on fragile unwinding mechanisms)
- Out-of-line definitions in .cpp files prevent inline function versioning issues

### Breaking Changes to Avoid
- Adding virtual functions alters vtable layout
- Changing function signatures (return types, parameters, CV-qualifiers)
- Modifying class layout (member order, types, alignment)
- Exposing raw pointer types with platform-dependent layouts

**Sources**: [KDE Binary Compatibility Guidelines](https://community.kde.org/Policies/Binary_Compatibility_Issues_With_C++), [C++ ABI Stability](https://www.murrayc.com/permalink/2007/03/12/abi-stability-of-c-libraries/), [Itanium C++ ABI](https://itanium-cxx-abi.github.io/cxx-abi/abi.html)

## 2. Handle Class Design Patterns

### Opaque Handle Best Practices
**From C++ Core Guidelines and Modern Libraries:**
- Prefer handle types over raw pointers in public APIs to hide implementation details
- Handles should wrap opaque pointers internally but present value-like semantics externally
- Use forward-declared opaque types to avoid exposing internal structure

### LMDB API Pattern (Real-World Example)
**Opaque Types**: `MDB_env*`, `MDB_txn*`, `MDB_cursor*`, `MDB_dbi`
**Design**: Factory functions create handles, clients never access struct internals
**Data Exchange**: `MDB_val` structure for keys/data with library-managed lifetime

**C++ Wrapper Pattern (lmdb++):**
```
C Handle        →  C++ Wrapper
MDB_env*        →  lmdb::env (RAII)
MDB_txn*        →  lmdb::txn (RAII)
MDB_cursor*     →  lmdb::cursor (RAII)
```

**Key Design Features:**
- RAII wrappers ensure automatic cleanup via destructors
- Exception-based error handling converts C return codes
- Const-correctness added where C API lacks it
- Namespace isolation prevents collisions

**Sources**: [NCBI LMDB API Documentation](https://www.ncbi.nlm.nih.gov/IEB/ToolBox/CPP_DOC/doxyhtml/group__mdb.html), [lmdb++ C++11 Wrapper](https://github.com/drycpp/lmdbxx)

## 3. Non-Owning Handle Class Implementation

### Requirements for Non-RAII Handles
When handles must be non-owning (as per task requirements):
- No destructors that free resources
- No move semantics or unique ownership
- Public default/copy constructors for value semantics
- Private constructor from raw pointer
- Pointer-like comparison operators
- Explicit bool conversion

### Private Constructor Access Control

**Friend Declaration Approach (Traditional):**
- Make constructor `private`, declare internal code as `friend`
- **Drawbacks**: Breaks encapsulation, increases coupling, affects ABI if friends in public headers
- Friend declarations in public APIs become part of ABI signature
- Non-transitive friendship limits flexibility

**Passkey Idiom (Modern Alternative):**
```cpp
class Widget {
  class Token {
   private:
    explicit Token() = default;
    friend Widget;
  };
 public:
  static std::unique_ptr<Widget> Make() {
    return std::make_unique<Widget>(Token{}, GenerateId());
  }
  Widget(Token, int id) : id_(id) {}  // Public but requires token
};
```

**Passkey Benefits:**
- Works with `std::make_unique`/`std::make_shared` without friending them
- Scales better than friend declarations
- Prevents transitivity issues
- Empty class optimizes away at runtime

**Sources**: [Abseil Tip #134: make_unique and Private Constructors](https://abseil.io/tips/134), [Passkey Idiom](https://playfulprogramming.com/posts/a-forgotten-idiom-revisited-pass-key), [Chromium Passkey Pattern](https://chromium.googlesource.com/chromium/src/+/HEAD/docs/patterns/passkey.md)

## 4. Namespace Management for Member Functions

### Critical C2888 Error Prevention
**Problem**: Defining member functions inside nested namespaces causes "undeclared member" errors

**Wrong Pattern:**
```cpp
namespace fds::internal {
    void fds::cursor::pop() { ... }  // ERROR: C2888
}
```

**Correct Patterns:**
```cpp
// Option 1: Fully qualified outside nested namespace
void fds::cursor::pop() { ... }

// Option 2: Inside parent namespace
namespace fds {
    void cursor::pop() { ... }
}
```

**Best Practices:**
- Use full namespace qualification in .cpp definitions
- `using namespace` directives don't affect member definition scope
- Never use `using namespace` in public headers (causes pollution)
- Prefer C++17 nested namespace syntax: `namespace fds::internal { }`

**Source**: [Microsoft C++ Namespaces Documentation](https://learn.microsoft.com/en-us/cpp/cpp/namespaces-cpp?view=msvc-170)

## 5. Common Refactoring Pitfalls

### Namespace Issues
- Using directives in headers force namespace choices on clients
- Global scope pollution from C-style APIs
- Forward declaration mismatches when converting opaque types

### Implementation Detail Leakage
- Returning internal types by const reference risks dangling references
- Exposing PIMPL internals breaks ABI on changes
- Missing `= delete` on copy constructors allows unintended copies

### C/C++ Interop Issues
- **Name Mangling**: C++ mangles function names (e.g., `foo(int)` → `_Z3fooi`), incompatible with C linkage
- **Solution**: Use `extern "C"` blocks around C APIs
- **Header Guards**: Wrap C headers with:
```cpp
#ifdef __cplusplus
extern "C" {
#endif
// C declarations
#ifdef __cplusplus
}
#endif
```

### Type Safety Issues
- Single-arg constructors allow implicit conversions (use `explicit`)
- Non-const parameters force unnecessary copies (use `const T&`)
- Default arguments in headers break binary compatibility (prefer overloads)

**Sources**: [Top 25 C++ API Design Mistakes](https://acodersjourney.com/top-25-cplusplus-api-design-mistakes-and-how-to-avoid-them/), [C/C++ Interop](https://www.embeddedrelated.com/showarticle/1551.php)

## 6. Factory Function Patterns

### Output Parameters vs Return Values

**Modern C++ Preference (C++ Core Guidelines F.20):**
- Return values over output parameters for clarity and composability
- Old C pattern: `db_create(db** out)` requires pre-allocation
- Modern pattern: `std::unique_ptr<DB> DB::create()` or `std::expected<T, E>`

**Rationale:**
- Self-documenting: return type shows intent immediately
- Composable: enables chaining `process(create())`
- Type-safe: use `std::optional<T>` for missing values
- No copy penalty: NRVO/RVO + move semantics in modern compilers

**When Output Parameters Acceptable:**
- Multiple return values (but prefer `std::tuple` + structured bindings)
- Expensive-to-move objects (rare exception in F.20)

**Modern Library Examples:**
- STL: `std::make_unique<T>()`, `vector::emplace_back()` return references
- Abseil: Returns by value for composability
- Use `std::expected<T, Error>` for factory functions with error states

**Sources**: [Abseil Tip #176: Prefer Return Values](https://abseil.io/tips/176), [C++ Core Guidelines F.20](https://www.modernescpp.com/index.php/c-core-guidelines-how-to-pass-function-parameters/)

## 7. Performance Implications

### Non-Owning Handle Overhead
**Compiler Optimization:**
- Modern compilers optimize away wrapper overhead in release builds with optimization enabled
- `unique_ptr`/`shared_ptr` time overhead eliminated with `-O2`/`-O3`
- Non-owning handles (single pointer) equivalent to raw pointer performance
- `weak_ptr` remains slower even optimized (requires `.lock()` copy)

**Memory Overhead:**
- Non-owning handle: single pointer (8 bytes on 64-bit)
- `shared_ptr`: additional control block for reference counting
- Empty passkey classes optimize away (empty base optimization)

**Source**: [UCL Research Computing: Smart Pointer Performance](https://github-pages.ucl.ac.uk/research-computing-with-cpp/02cpp1/sec05Pointers.html)

## 8. Verification Strategies

### Automated Completeness Checking

**Grep-Based Verification:**
```bash
# Find remaining old function patterns
grep -rE '(cursor_|txn_|db_)[a-z_]+\(' src/*.cpp src/*.h

# Verify no raw pointer usage in public API
grep -E '(db|txn|cursor) *\*' src/fds.h

# Exclude forward declarations and private members
grep -E '(db|txn|cursor) *\*' src/fds.h | grep -v 'struct' | grep -v 'private'
```

**Static Analysis Tools:**
- Language-specific: ESLint, Pylint, SonarQube
- Pattern matching: Semgrep with custom rules for old signatures
- Compiler strictness: Enable all warnings, treat as errors

**Incremental Verification:**
- Update callers via "Inline Method" refactoring
- Test after each module conversion
- Use version control for rollback safety
- Enable CI/CD pipeline for regression detection

### Behavioral Equivalence Testing

**Strategies:**
1. **Comprehensive Unit Testing**: Test all inputs/outputs before and after refactoring
2. **Regression Test Suites**: Existing C testbenches run on both versions
3. **Co-Simulation**: Run original C and refactored C++ side-by-side, compare outputs
4. **Incremental Compilation**: Build after each step, catch linkage/casting errors
5. **Coverage Analysis**: Aim for >90% code coverage on critical paths

**Testing Workflow:**
- Run full test suite after each refactoring step
- Compare outputs with identical testbenches
- Profile runtime performance equivalence
- Test edge cases for undefined behavior differences

**Sources**: [Refactoring Verification Strategies](https://www.augmentcode.com/guides/12-essential-code-refactoring-techniques), [C to C++ Conversion Testing](https://www.embeddedrelated.com/showarticle/1551.php)

## 9. Migration Order Recommendations

### Internal Types First (Simpler)
1. Start with most isolated type (cursor)
2. Move to dependent types (txn, db)
3. No handle wrapper needed—direct member functions
4. Update call sites from `cursor_pop(mc)` → `mc->pop()`

### Public API Second (Complex)
1. Create handle classes in public header
2. Implement handle methods in new .cpp file
3. Handle methods forward to internal implementations
4. Update all public API consumers

### Incremental Strategy
- One function pattern at a time
- Compile and test after each change
- Use `#ifdef` temporarily for parallel testing
- Remove old declarations completely when verified

## 10. Key Risk Mitigation

### Medium Risks
- Namespace errors (C2888): Use fully qualified names outside nested namespaces
- Handle design: Carefully implement non-owning semantics without RAII
- Call site updates: Systematic search-replace with verification

### High Risks
- Incomplete pattern conversion: Use grep to verify all matches converted
- Behavior changes: Comprehensive test suite with co-simulation
- ABI instability: Avoid virtual functions, maintain return code style

### Testing Requirements
- All 17 test files must pass without modification to test logic
- Only API call syntax changes (function calls → member calls)
- Zero behavioral differences allowed

## Implications
## Implications for FDS2 Migration Task

### 1. Handle Class Design Decision
The task requires **non-owning handles** without RAII, which differs from typical modern C++ practice (LMDB++ uses RAII). This is appropriate because:
- FDS2 maintains explicit resource management (user calls close/commit/abort)
- Aligns with task constraint: "No RAII, no automatic resource management"
- Performance equivalent to raw pointers when optimized

**Implementation approach**: Private constructors + friend declarations are acceptable for this use case, despite modern preference for passkey idiom, because:
- Friends only in internal implementation, not exposing to users
- Simpler than passkey for non-RAII semantics
- LMDB C API uses similar pattern (factory functions + opaque pointers)

### 2. Critical Namespace Issue
The METHODS.md warning about C2888 errors is well-founded in research. **Must ensure**:
- Close `namespace fds::internal { }` blocks before defining member functions
- Use fully qualified names: `void fds::cursor::pop() { ... }`
- Never define members inside `fds::internal` namespace scope

### 3. Factory Function Pattern
Task uses output parameters (`db_create(db_handle& out)`), which is acceptable despite modern preference for return values because:
- Maintains consistency with existing C-style API patterns
- Avoids breaking change for root creation functions
- Research shows output params acceptable for "expensive-to-move objects" (though modern compilers optimize this)

**Alternative consideration**: Could use `std::expected<db_handle, int>` for modern error handling, but task explicitly requires "no exceptions" and return codes, so current approach is correct.

### 4. Verification Strategy Must Be Comprehensive
Research confirms grep-based verification is standard practice:
```bash
# Task success criteria directly maps to research-backed verification
grep -E '(cursor_|txn_|db_)[a-z_]+\(' src/*.cpp src/*.h
grep -E '(db|txn|cursor) *\*' src/fds.h
```

**Testing requirements:**
- All 17 test files must demonstrate behavioral equivalence
- Co-simulation approach: run tests before/after, compare outputs
- Incremental verification after each function conversion

### 5. ABI Compatibility Is Not a Concern
Task explicitly states "no backwards compatibility: clean break, consumers must update their code." This simplifies:
- No need for dual APIs or deprecation period
- Can remove old freestanding functions completely
- No version namespacing required
- Research on ABI stability is informational but not constraining

### 6. Migration Order Validated
Research supports METHODS.md recommendation:
1. **Internal types first** (cursor → txn → db)
   - Simpler: no handle wrappers needed
   - Lower risk: contained within implementation
   - Validates pattern before public API changes

2. **Public API second** (requires new fds.cpp)
   - More complex: needs handle class design
   - Higher risk: affects all consumers
   - Benefits from lessons learned in internal migration

### 7. Common Pitfalls Apply to FDS2
Research-identified risks map directly to task:
- ✅ **Name mangling**: Not an issue (pure C++ refactor, no C interop)
- ⚠️ **Namespace pollution**: Avoid `using namespace` in fds.h
- ⚠️ **Forward declarations**: Handle classes must be complete types for users
- ⚠️ **Incomplete conversion**: grep verification critical
- 🔴 **Over-conversion**: Only convert `type_operation(type* ptr, ...)` pattern

### 8. Performance Is Not a Concern
Research confirms non-owning handle wrappers optimize to raw pointer performance, so handle class design will not impact FDS2 runtime performance in optimized builds.

### 9. Testing Strategy Needs Definition
Research validates requirement for behavioral equivalence testing. FDS2 implementation phase must:
- Run all 17 test files before migration (establish baseline)
- Run after each incremental change
- Verify identical outputs (no behavior changes allowed)
- Profile if performance differences suspected (though research suggests none)

### 10. Documentation Anti-Pattern Confirmed
Task requirement "no code comments referencing migration, old API, or 'things used to be' patterns" aligns with research best practices—clean refactoring should remove all traces of old API, not document the transition in code.

## Review Notes
- LMDB++ wrapper pattern uses RAII with destructors and smart pointers, contradicting task requirement for 'non-owning (no RAII, no automatic resource management)' handles. Research documents this as 'best practice' but explicitly violates stated constraints.
- Factory function pattern research (Section 6) recommends return values over output parameters (C++ Core Guidelines F.20), contradicting task requirement to keep root creation functions with output parameters like 'db_create(db_handle& out)'. Research documents this as 'modern preference' but task explicitly rejects it.
- Passkey idiom presented as 'modern alternative' to private constructors with friend declarations, but task explicitly allows friend declarations and doesn't mention passkey. Research indicates passkey is preferred but research also notes 'friend declarations in public APIs become part of ABI signature' which may not apply here since friends are internal only.
- ABI stability discussion (Section 1) is informational only—task explicitly states 'no backwards compatibility: clean break, consumers must update their code,' so ABI concerns are not actually constraints for this project.
- Research Section 3 describes RAII-based ownership patterns from modern C++ as best practice, but task explicitly prohibits this. The 'Implications' section correctly notes this is intentional ('maintains explicit resource management'), but represents a deliberate departure from modern C++ idioms that research presents as standard.