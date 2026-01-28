## Approach
Move opaque type forward declarations (db, txn, cursor) from `fds` namespace to `fds::internal` namespace in fds.h, placing the internal namespace block before handle class definitions. Handle classes reference internal types using relative qualification (`internal::db*`) in their private member declarations, keeping the encapsulation boundary explicit in the code. Update `assert_func` typedef to use `db_handle` instead of raw `db*`, with no compatibility shim—the breaking change enforces proper API boundaries. Update all internal headers (env.h, txn.h, cursor.h) to define structs in `fds::internal`. Implementation files use anonymous namespaces for file-local helpers and `fds::internal` only for cross-translation-unit sharing. Tests refactor to public API only or move into library source for internal-dependent testing. All documentation comments audit to reference only handle types, never opaque types or internal namespace details.

## Rationale
The `fds::internal` namespace is necessary because handle classes require forward declarations of opaque types in private sections, which cannot use anonymous namespaces in headers. Fully qualifying `internal::db*` in handle private members makes encapsulation explicit—readers immediately see these are internal types. Using `db_handle` in `assert_func` extends the API boundary to callbacks; users implementing callbacks should never receive raw internal pointers. Rejected alternatives: (1) Compatibility shim for assert_func would perpetuate improper access patterns the change aims to eliminate; (2) Deprecation period adds maintenance burden for a straightforward migration (change `db*` to `db_handle`); (3) `std::function` introduces heap allocation overhead and ABI changes. No backward compatibility is provided because code using raw `db*` was already violating encapsulation—this change enforces the boundary that should have always existed.

## Risks
1. **Breaking change for assert_func implementers** - Existing callback implementations must update parameter from `db*` to `db_handle`. Impact is intentional but requires user code changes.

2. **Test refactoring complexity** - Tests including internal headers (env.h) need significant refactoring or relocation into library source. Some internal functionality may have no reasonable public API test path.

3. **Missed internal references** - Risk of leaving opaque type references in public namespace or documentation. Mitigated by systematic grep verification from success criteria.

4. **Build break cascade** - Namespace changes cause compile errors across internal code requiring incremental implementation with frequent compilation.

5. **Over-hiding vs. under-hiding** - Risk of moving to internal something users legitimately need, or leaving internals exposed. Requires careful review of each type/function's intended audience.