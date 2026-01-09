# Modernize C++ Variable Declaration Style

## Why
The codebase was originally written in C and later converted to C++, leaving behind outdated variable declaration conventions. This legacy style is causing two key problems:

1. **Onboarding friction**: New team members find the code harder to understand and work with
2. **Refactoring difficulty**: Variable reuse creates hidden dependencies that entangle code, making changes risky and time-consuming

Modernizing the variable style will improve code clarity, reduce coupling, and make future refactoring safer and easier.

## What
Refactor all local variable declarations in `.cpp` and `.h` files within the `src/`, `tests/`, and `tools/` directories to follow modern C++ conventions:

- **Late declaration**: Introduce variables as close as possible to their first use
- **Immediate initialization**: Initialize variables at the point of declaration
- **Const correctness**: Mark variables `const` whenever they don't need to be modified after initialization
- **Single assignment**: Prefer variables that are assigned once rather than mutated
- **No variable reuse**: Eliminate "scratch" variables that are reused for unrelated purposes; split them into separate, purpose-specific variables
- **Meaningful naming**: Give all variables (both new and existing) clear, descriptive names that reflect their purpose

## Success Criteria
- [ ] All local variables in scope are declared at the narrowest possible scope (closest to first use)
- [ ] All local variables are initialized at the point of declaration (no declare-then-assign patterns)
- [ ] All variables that are not modified after initialization are marked `const`
- [ ] No local variables are reused for multipleunrelated purposes within a function
- [ ] All variables have meaningful, purpose-reflecting names (no generic names like `tmp`, `temp`, `x` unless contextually appropriate)
- [ ] Changes applied to all `.cpp` and `.h` files in `src/`, `tests/`, and `tools/` directories