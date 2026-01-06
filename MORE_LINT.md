# Additional Linting Configuration

## Current State

### clang-tidy (.clang-tidy)
```
Checks: bugprone-*, misc-unused-*
Disabled: bugprone-easily-swappable-parameters, bugprone-assignment-in-if-condition,
          bugprone-casting-through-void, bugprone-reserved-identifier,
          bugprone-narrowing-conversions, bugprone-implicit-widening-of-multiplication-result,
          bugprone-branch-clone, bugprone-tagged-union-member-count
WarningsAsErrors: bugprone-*, misc-unused-*
HeaderFilterRegex: '.*\\(src|tools|tests)\\.*'  ← BROKEN (see below)
```

### Compiler Warnings (meson.build)
```
warning_level=2  →  -Wall -Wextra
werror=true
cpp_std=c++17
```

### Files Currently Linted

**Source files (24 .cpp files):** All compiled files via `compile_commands.json`
- `src/mdb.cpp`, `src/midl.cpp`
- `tests/doctest/test_*.cpp` (17 files)
- `tools/mdb_copy.cpp`, `mdb_drop.cpp`, `mdb_dump.cpp`, `mdb_load.cpp`, `mdb_stat.cpp`

**Not linted:**
- `tools/mplay.cpp` - Unix-only, not in Windows build (acceptable)

**Headers NOT linted (BUG):**
- `src/lmdb.h`, `src/midl.h`
- `tools/getopt_compat.h`
- `tests/doctest/test_utils.h`

### HeaderFilterRegex Bug

The current regex `'.*\\(src|tools|tests)\\.*'` is broken:
- `\\(` and `\\)` match literal parentheses, not regex grouping
- The regex matches paths containing literal `(src` or `tools` or `tests)` with a literal `.`
- This matches **nothing** in our codebase

**Fix:** Change to `'.*(src|tools|tests)[/\\\\].*'` for cross-platform support.

**Exclusion:** `include/doctest.h` should remain excluded (third-party)

---

## Recommended New Checks

### Priority 1: Bug Prevention (High Value, Fast)

| Check | Auto-fix | Notes |
|-------|----------|-------|
| `modernize-use-nullptr` | ✅ | Replace NULL/0 with nullptr |
| `modernize-use-override` | ✅ | Add missing override specifiers |
| `modernize-use-emplace` | ✅ | Use emplace instead of push_back |
| `modernize-deprecated-headers` | ✅ | Replace C headers with C++ versions |
| `performance-unnecessary-copy-initialization` | ✅ | Avoid unnecessary copies |
| `performance-for-range-copy` | ✅ | Use references in range-for |
| `performance-move-const-arg` | ✅ | Don't std::move const args |
| `readability-container-size-empty` | ✅ | Use empty() instead of size()==0 |
| `readability-redundant-string-cstr` | ✅ | Remove unnecessary c_str() |
| `readability-simplify-boolean-expr` | ✅ | Simplify boolean expressions |

### Priority 2: Code Quality (Medium Value, Fast)

| Check | Auto-fix | Notes |
|-------|----------|-------|
| `modernize-use-auto` | ✅ | Use auto where appropriate |
| `modernize-use-using` | ✅ | Replace typedef with using |
| `modernize-loop-convert` | ✅ | Convert to range-for loops |
| `modernize-make-unique` | ✅ | Use make_unique |
| `modernize-make-shared` | ✅ | Use make_shared |
| `modernize-redundant-void-arg` | ✅ | Remove void from f(void) |
| `performance-inefficient-string-concatenation` | ❌ | Detect += in loops |
| `performance-inefficient-vector-operation` | ❌ | Suggest reserve() |
| `readability-redundant-smartptr-get` | ✅ | Remove unnecessary .get() |
| `readability-string-compare` | ✅ | Use compare() correctly |

### Priority 3: Modernization (Lower Priority, Fast)

| Check | Auto-fix | Notes |
|-------|----------|-------|
| `modernize-use-equals-default` | ✅ | Use = default |
| `modernize-use-equals-delete` | ✅ | Use = delete |
| `modernize-use-noexcept` | ✅ | Replace throw() with noexcept |
| `modernize-use-nodiscard` | ✅ | Add [[nodiscard]] |
| `modernize-use-default-member-init` | ✅ | Initialize members in-class |
| `performance-noexcept-move-constructor` | ✅ | Add noexcept to moves |
| `performance-noexcept-swap` | ❌ | Add noexcept to swap |
| `readability-redundant-member-init` | ✅ | Remove redundant init |
| `readability-uppercase-literal-suffix` | ✅ | Use 1UL not 1ul |

---

## Opinionated/Controversial Checks

These checks are divisive; enable only if team agrees:

| Check | Controversy |
|-------|-------------|
| `readability-identifier-naming` | Enforces naming conventions. Team must agree on style. Does not rename usages correctly in all cases. |
| `readability-braces-around-statements` | Forces braces on single-line if/for/while. Some prefer brevity. |
| `readability-magic-numbers` | Flags all numeric literals. Very noisy in practice. |
| `readability-function-cognitive-complexity` | Subjective thresholds. May flag legitimate complex functions. |
| `readability-identifier-length` | Flags short names like `i`, `n`. Many consider these acceptable. |
| `modernize-use-trailing-return-type` | Converts `int f()` to `auto f() -> int`. Polarizing style choice. |
| `modernize-avoid-c-arrays` | Flags C arrays. May conflict with low-level code. |
| `readability-implicit-bool-conversion` | Flags `if (ptr)`. Some prefer explicit `if (ptr != nullptr)`. |
| `readability-else-after-return` | Suggests removing else after return. Style preference. |

---

## Slow Checks to Avoid

These checks significantly impact CI performance:

| Check | Issue |
|-------|-------|
| `misc-const-correctness` | **Catastrophically slow** (>10x reparse). Blocked in clangd by default. |
| `clang-analyzer-*` | Static analysis checks. Up to 180x slower than compilation. |
| `bugprone-unchecked-optional-access` | User-reported slowness. |
| `bugprone-exception-escape` | Can be slow on complex code. |

---

## Compiler Warning Improvements

### Option 1: Increase warning_level to 3
```meson
warning_level=3  →  -Wall -Wextra -Wpedantic
```
Adds `-Wpedantic` which catches:
- Non-standard extensions
- Missing return statements in some cases
- Flexible array member issues

### Option 2: Add specific warnings manually
```meson
cpp_args += [
  '-Wshadow',              # Variable shadowing
  '-Wconversion',          # Type conversions (noisy but catches bugs)
  '-Wsign-conversion',     # Signed/unsigned conversions
  '-Wold-style-cast',      # C-style casts in C++
  '-Wcast-align',          # Alignment issues in casts
  '-Wdouble-promotion',    # float promoted to double
  '-Wformat=2',            # printf format issues
  '-Wnull-dereference',    # Potential null derefs (GCC)
  '-Wduplicated-cond',     # Duplicated if conditions (GCC)
  '-Wduplicated-branches', # Duplicated if/else branches (GCC)
  '-Wlogical-op',          # Suspicious logical ops (GCC)
]
```

**Note**: `-Wconversion` is noisy. Consider using only on new code or with selective suppression.

---

## Recommended .clang-tidy Configuration

```yaml
Checks: >
  -*,
  bugprone-*,
  misc-unused-*,
  modernize-use-nullptr,
  modernize-use-override,
  modernize-use-emplace,
  modernize-deprecated-headers,
  modernize-redundant-void-arg,
  modernize-use-using,
  modernize-make-unique,
  modernize-make-shared,
  performance-*,
  readability-container-size-empty,
  readability-redundant-string-cstr,
  readability-redundant-smartptr-get,
  readability-simplify-boolean-expr,
  readability-string-compare,
  -bugprone-easily-swappable-parameters,
  -bugprone-assignment-in-if-condition,
  -bugprone-casting-through-void,
  -bugprone-reserved-identifier,
  -bugprone-narrowing-conversions,
  -bugprone-implicit-widening-of-multiplication-result,
  -bugprone-branch-clone,
  -bugprone-tagged-union-member-count,
  -bugprone-unchecked-optional-access,
  -performance-move-const-arg,
  -clang-diagnostic-*

WarningsAsErrors: '*'
HeaderFilterRegex: '.*(src|tools|tests)[/\\].*'
FormatStyle: none
```

---

## Implementation Plan

Gradual rollout: one change at a time, measure impact, fix issues before proceeding.

### How to Measure Lint Time

```bash
# Full lint timing
time please lint 2>&1 | tail -5

# Or with explicit timing
powershell -Command "Measure-Command { please lint 2>&1 } | Select-Object TotalSeconds"
```

---

### Pre-requisite: Fix Header Linting

Before adding new checks, fix the broken HeaderFilterRegex so headers are linted.

- [x] **P.1** Fix `HeaderFilterRegex` in `.clang-tidy`
  - Change: `'.*\\(src|tools|tests)\\.*'` → `'.*(src|tools|tests)[/\\].*'`
  - This enables linting of:
    - `src/lmdb.h`, `src/midl.h`
    - `tools/getopt_compat.h`
    - `tests/doctest/test_utils.h`
  - Excludes: `include/doctest.h` (third-party)
  - Issues fixed: 1 (bugprone-signed-char-misuse in getopt_compat.h)

- [x] **P.2** Verify headers are now being checked
  - Run `please lint` and confirm header warnings appear
  - Lint time after fix: 13 seconds

---

### Phase 0: Baseline

- [x] **0.1** Measure current lint time with existing checks (after P.1/P.2)
  - Time: 13 seconds
  - Issues: 0 (header issue fixed)

---

### Phase 1: Compiler Warnings

- [ ] **1.1** Increase `warning_level` from 2 to 3 in `meson.build`
  - Change: `'warning_level=2'` → `'warning_level=3'`
  - Adds: `-Wpedantic`
  - Build time: ___ seconds
  - Issues fixed: ___

- [ ] **1.2** Add `-Wshadow` warning
  - Build time: ___ seconds
  - Issues fixed: ___

- [ ] **1.3** Add `-Wold-style-cast` warning
  - Build time: ___ seconds
  - Issues fixed: ___

- [ ] **1.4** Add `-Wformat=2` warning
  - Build time: ___ seconds
  - Issues fixed: ___

---

### Phase 2: High-Value Modernize Checks

- [x] **2.1** Enable `modernize-use-nullptr`
  - Lint time: 14 seconds (delta: +1)
  - Auto-fix: `please lint --fix`
  - Issues: 217 (all auto-fixed)

- [x] **2.2** Enable `modernize-use-override`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: `please lint --fix`
  - Issues: 0

- [x] **2.3** Enable `modernize-deprecated-headers`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: `please lint --fix`
  - Issues: 32 (all auto-fixed)

- [x] **2.4** Enable `modernize-redundant-void-arg`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: `please lint --fix`
  - Issues: 9 (all auto-fixed)

- [x] **2.5** Enable `modernize-use-emplace`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: `please lint --fix`
  - Issues: 0

---

### Phase 3: Performance Checks

- [x] **3.1** Enable `performance-unnecessary-copy-initialization`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **3.2** Enable `performance-for-range-copy`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **3.3** Enable `performance-inefficient-string-concatenation`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: no (manual)
  - Issues: 0

- [x] **3.4** Enable `performance-inefficient-vector-operation`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: no (manual)
  - Issues: 0

- [x] **3.5** Enable `performance-noexcept-move-constructor`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **3.6** Enable `performance-noexcept-swap`
  - Lint time: 14 seconds (delta: +0)
  - Auto-fix: no (manual)
  - Issues: 0

---

### Phase 4: Readability Checks

- [x] **4.1** Enable `readability-container-size-empty`
  - Lint time: 15 seconds (delta: +1)
  - Auto-fix: yes
  - Issues: 0

- [x] **4.2** Enable `readability-redundant-string-cstr`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **4.3** Enable `readability-redundant-smartptr-get`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **4.4** Enable `readability-simplify-boolean-expr`
  - **DISABLED** - False positives with TXN_DBI_EXIST macro (12 issues)
  - The check applies DeMorgan's theorem to `!TXN_DBI_EXIST(...)` which expands to
    `!((txn) && (dbi)<(txn)->mt_numdbs && ...)`. The suggested transformation makes
    code less readable, not more.
  - Issues: 12 (all false positives from macro expansion)

- [x] **4.5** Enable `readability-string-compare`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

---

### Phase 5: Additional Modernize Checks

- [x] **5.1** Enable `modernize-use-using`
  - **DISABLED** - Auto-fix breaks function pointer typedefs
  - The check incorrectly transforms `typedef int (MDB_cmp_func)(...)` to
    `using MDB_cmp_func = int ()(...);` which is invalid C++ syntax.
  - This codebase has many C-style function pointer typedefs inherited from LMDB.
  - Issues: 77 (cannot use auto-fix safely)

- [x] **5.2** Enable `modernize-make-unique`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **5.3** Enable `modernize-make-shared`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **5.4** Enable `modernize-use-equals-default`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **5.5** Enable `modernize-use-noexcept`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

- [x] **5.6** Enable `modernize-use-nodiscard`
  - Lint time: 15 seconds (delta: +0)
  - Auto-fix: yes
  - Issues: 0

---

### Phase 6: Re-evaluate Disabled Checks

Review currently disabled bugprone checks to see if any should be re-enabled:

- [ ] **6.1** `bugprone-narrowing-conversions` - evaluate false positive rate
- [ ] **6.2** `bugprone-branch-clone` - evaluate noise level
- [ ] **6.3** `bugprone-assignment-in-if-condition` - evaluate codebase patterns

---

## Timing Summary

| Phase | Check/Warning | Time (s) | Delta (s) | Issues |
|-------|---------------|----------|-----------|--------|
| P.1 | Fix HeaderFilterRegex | - | - | bugprone-signed-char-misuse in getopt_compat.h |
| P.2 | Verify headers linted | - | - | Headers now linted (lmdb.h, midl.h, test_utils.h, getopt_compat.h) |
| 0.1 | Baseline | 13 | - | 0 (header issue fixed) |
| 1.1 | warning_level=3 | | | |
| 1.2 | -Wshadow | | | |
| 1.3 | -Wold-style-cast | | | |
| 1.4 | -Wformat=2 | | | |
| 2.1 | modernize-use-nullptr | 14 | +1 | 217 |
| 2.2 | modernize-use-override | 14 | +0 | 0 |
| 2.3 | modernize-deprecated-headers | 14 | +0 | 32 |
| 2.4 | modernize-redundant-void-arg | 14 | +0 | 9 |
| 2.5 | modernize-use-emplace | 14 | +0 | 0 |
| 3.1 | perf-unnecessary-copy-init | 14 | +0 | 0 |
| 3.2 | perf-for-range-copy | 14 | +0 | 0 |
| 3.3 | perf-inefficient-string-concat | 14 | +0 | 0 |
| 3.4 | perf-inefficient-vector-op | 14 | +0 | 0 |
| 3.5 | perf-noexcept-move-ctor | 14 | +0 | 0 |
| 3.6 | perf-noexcept-swap | 14 | +0 | 0 |
| 4.1 | read-container-size-empty | 15 | +1 | 0 |
| 4.2 | read-redundant-string-cstr | 15 | +0 | 0 |
| 4.3 | read-redundant-smartptr-get | 15 | +0 | 0 |
| 4.4 | read-simplify-boolean-expr | - | - | DISABLED (12 false positives from TXN_DBI_EXIST macro) |
| 4.5 | read-string-compare | 15 | +0 | 0 |
| 5.1 | modernize-use-using | - | - | DISABLED (77 issues, auto-fix breaks function pointer typedefs) |
| 5.2 | modernize-make-unique | 15 | +0 | 0 |
| 5.3 | modernize-make-shared | 15 | +0 | 0 |
| 5.4 | modernize-use-equals-default | 15 | +0 | 0 |
| 5.5 | modernize-use-noexcept | 15 | +0 | 0 |
| 5.6 | modernize-use-nodiscard | 15 | +0 | 0 |
