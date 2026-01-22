# Epic Granularity Improvements Proposal

## Problem Statement

Epic's current prompts and review criteria provide minimal guidance on implementation task granularity. The best practices document (`EPIC_LEAF_IMPLEMENTATION_TASKS_COMMITS.md`) defines clear principles for ideal commits, but epic doesn't enforce or guide toward these principles effectively.

## Current State Analysis

### What Epic Currently Says

**PLAN_VERIFICATION (prompts.py:306-307)**:
```
4. **Leaf implementation task atomicity**: Each should produce compilable, testable code
5. **Leaf implementation task commit scope**: Each should be a single logical commit
```

**Implementation Prompt (implementation.py:263-266)**:
```
1. Make all necessary code changes
2. Follow existing code conventions
3. Keep changes minimal and focused
4. Do not add unnecessary features or refactoring
```

### What's Missing

The best practices document defines five essential characteristics:
1. **Atomic and Complete** - one logical change, complete within scope
2. **Independently Buildable and Testable** - valid checkpoint at every commit
3. **Delivers Real Progress (Not Scaffolding)** - actual functionality, not preparatory work
4. **Demonstrates Business Value or Technical Enablement** - direct user value or immediate infrastructure use
5. **Self-Documenting and Reversible** - independently understandable, safely revertible

Epic's current prompts lack:
- Vertical slice vs horizontal layer guidance
- Scaffolding anti-pattern warnings
- "Real progress" vs "preparatory work" distinction
- Litmus test questions for task scope validation
- Concrete bad examples to avoid

---

## Proposed Changes

### 1. Enhanced PLAN_PLANNER Prompt

**Location**: `tools/epic/prompts.py` line 207

Add a new section after "Task Types" explaining implementation task granularity principles:

```python
## IMPLEMENTATION TASK GRANULARITY

When creating IMPLEMENTATION tasks, each leaf task must:

1. **Complete a vertical slice**: Implement end-to-end functionality through the stack, not horizontal layers.
   - GOOD: "Add user registration endpoint" (includes route, validation, DB, response)
   - BAD: "Add User class, UserService, UserRepository" (horizontal layer with no user capability)

2. **Deliver real progress**: Add actual functionality, not just scaffolding.
   - GOOD: "Implement password reset with email integration" (email service used immediately)
   - BAD: "Add utility functions for future features" (unused code)

3. **Be independently valuable**: Each commit should be deployable (even if feature-flagged).
   - GOOD: "Add feature flag for new checkout flow"
   - BAD: "WIP: Partial implementation of dashboard"

4. **Avoid premature abstraction**: Don't add infrastructure that sits unused for multiple commits.
   - GOOD: Add database schema in the same task that first queries it
   - BAD: "Add database schema for upcoming recommendation engine" (unused for 5+ commits)

ANTI-PATTERNS TO REJECT:
- Tasks described as "Part 1 of N" or "Phase A"
- Tasks that add code without any consumer in the same commit
- Tasks that "prepare" or "set up" without delivering functionality
- Tasks that separate interface definition from implementation
```

### 2. Enhanced PLAN_VERIFICATION Criteria

**Location**: `tools/epic/prompts.py` line 306-307

Replace criteria 4 and 5 with expanded versions:

```python
4. **Leaf implementation task atomicity**: Each must:
   - Produce compilable, testable code
   - Complete a vertical slice (end-to-end functionality, not horizontal layers)
   - Be independently deployable (even if feature-flagged)
   - Not require subsequent tasks to become useful

5. **Leaf implementation task commit scope**: Each must:
   - Represent a single logical change
   - Deliver real progress (not just scaffolding or preparation)
   - Have all code immediately used (no dead code paths)
   - Be safely revertible without breaking unrelated functionality

6. **No scaffolding anti-patterns**: Reject tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use"
   - Are described as "Part N of M" or "Phase X"
   - Separate interface definition from first implementation
```

(Renumber subsequent criteria 6→7, 7→8, etc.)

### 3. Implementation Task Analysis Prompt Enhancement

**Location**: `tools/epic/tasks/implementation.py` line 226

Add scope validation to the analysis prompt:

```python
prompt = f"""Perform thorough analysis and document the detailed solution.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

SCOPE VALIDATION (check before planning):
Before creating a plan, verify this task meets granularity requirements:
- [ ] Completes a vertical slice (end-to-end functionality)?
- [ ] All code will be immediately used (no scaffolding)?
- [ ] Could be deployed/tested independently?
- [ ] Single logical change that's safely revertible?

If this task violates granularity principles (e.g., adds unused code, is "part 1 of N",
creates horizontal layers without vertical functionality), note this as a FINDING
and implement only what delivers immediate value.

Create a detailed implementation plan:
1. Exact files to create/modify
2. Specific changes in each file
3. Order of operations
4. Edge cases to handle
5. How each requirement will be satisfied

...
```

### 4. Implementation Task Verification Enhancement

**Location**: `tools/epic/tasks/implementation.py` line 350

Add commit quality checks to task verification:

```python
prompt = f"""Verify the implementation satisfies all task requirements.

REQUIREMENTS:
{requirements}

VERIFICATION CRITERIA:
{verification_criteria}

IMPLEMENTATION SUMMARY:
{implementation_summary}

STRICT VERIFICATION PROCESS:

A. REQUIREMENT VERIFICATION:
1. For each requirement, provide SPECIFIC EVIDENCE it is satisfied
2. If verification criteria exist, check outputs or read files to verify
3. Do NOT assume work is complete - VERIFY by reading files or checking outputs
4. If you cannot verify a requirement with evidence, it is NOT satisfied

B. COMMIT QUALITY VERIFICATION:
5. Is all new code immediately used? (no dead code, no "for future use" additions)
6. Does this commit complete a vertical slice? (not just horizontal layers)
7. Could this commit be safely reverted without breaking unrelated functionality?
8. Is this a single logical change? (not multiple unrelated changes bundled)

...

Check each requirement:
1. Is it fully implemented? (cite specific code from files you read)
2. Does the implementation match the requirement exactly?
3. Are there any edge cases not handled?
4. Is there any unused/dead code that should be removed?

RESPONSE FORMAT:
Return a JSON object with:
- "verdict": "VERIFIED" if all requirements AND commit quality checks pass, "FAILED" otherwise
- "reason": Summary of verification result
- "details": Evidence for each requirement, plus any commit quality concerns

...
```

### 5. New: Task Decomposition Examples Reference

**Location**: Add to `tools/epic/prompts.py` or create `tools/epic/prompts_examples.py`

Create a reference of good and bad decomposition patterns that can be included in planner prompts:

```python
DECOMPOSITION_EXAMPLES = """
## GOOD DECOMPOSITION EXAMPLES

✅ "Add user authentication endpoint with JWT validation"
   - Vertical slice: API endpoint + validation + error handling + tests
   - Immediately functional and deployable

✅ "Refactor database connection pool to singleton pattern"
   - Single focused improvement
   - All call sites updated in same commit
   - System functional throughout

✅ "Fix null reference exception in payment processing"
   - Atomic bug fix
   - Includes failing test + fix

## BAD DECOMPOSITION EXAMPLES

❌ "Add utility functions for future features"
   - Introduces unused code
   → Fix: Add utilities when first needed

❌ "Add User class, UserService, UserRepository, UserController"
   - Horizontal layers without vertical capability
   → Fix: "Implement user registration endpoint" (only parts needed for registration)

❌ "Refactor authentication module (part 1 of 4)"
   - System broken across commits
   → Fix: Find atomic steps where each commit improves while maintaining functionality

❌ "Add database schema for upcoming recommendation engine"
   - Schema unused until future work
   → Fix: Add schema when implementing first query that uses it
"""
```

---

## Summary of Changes

| Location | Current | Proposed |
|----------|---------|----------|
| PLAN_PLANNER | No granularity guidance | Add "Implementation Task Granularity" section with principles and anti-patterns |
| PLAN_VERIFICATION criteria 4-5 | 2 brief lines | Expand to detailed multi-point criteria + new criterion 6 for anti-patterns |
| Implementation _analyze | No scope validation | Add granularity litmus test before planning |
| Implementation _verify_task | Requirements only | Add commit quality verification (dead code, vertical slice, revertibility) |
| New reference | None | Add DECOMPOSITION_EXAMPLES for inclusion in planner context |

## Expected Outcomes

1. **Planner produces better-scoped tasks**: Explicit guidance and anti-patterns will prevent common mistakes like horizontal layering and scaffolding tasks.

2. **Verification catches granularity violations**: Both plan verification and implementation verification will reject tasks/commits that don't meet quality standards.

3. **Implementation agents self-correct**: Analysis phase will identify when a task is poorly scoped and flag it rather than implementing scaffolding.

4. **Cleaner commit history**: Each implementation task will produce commits that are atomic, complete, and independently valuable.

## Implementation Priority

1. **PLAN_VERIFICATION criteria expansion** - Highest impact, catches issues at planning time
2. **PLAN_PLANNER granularity section** - Prevents issues from being created
3. **Implementation _verify_task enhancement** - Catches issues at commit time
4. **Implementation _analyze enhancement** - Self-correction during implementation
5. **DECOMPOSITION_EXAMPLES reference** - Supporting documentation

---

## README.md Updates Required

If the proposed changes are implemented, the following sections of `tools/epic/README.md` require updates:

### 1. PLAN Tasks Section (lines 126-133)

**Current text**:
```markdown
**Verification**: Each PLAN output is verified by an independent Opus reviewer before application. The reviewer checks:
1. Structural validity (schema, referenced tasks exist)
2. Design-before-implementation constraint
3. Discovery sequence rule (PLAN after discovery sequences)
4. Task naming quality (no enumeration, concise, no parent repetition)
5. Progress requirement (must do more than just create another PLAN)
6. Specification coverage (makes progress toward requirements)
```

**Updated text**:
```markdown
**Verification**: Each PLAN output is verified by an independent Opus reviewer before application. The reviewer checks:
1. Structural validity (schema, referenced tasks exist)
2. Design-before-implementation constraint
3. Discovery sequence rule (PLAN after discovery sequences)
4. Task naming quality (no enumeration, concise, no parent repetition)
5. Progress requirement (must do more than just create another PLAN)
6. Specification coverage (makes progress toward requirements)
7. Leaf task atomicity (vertical slices, independently deployable)
8. Commit scope (single logical change, no scaffolding)
9. No scaffolding anti-patterns (no unused code, no "part N of M")
```

### 2. Verification Section (line 249)

**Current text**:
```markdown
| Plan | Opus review: 14-point verification criteria (see PLAN Tasks section) |
```

**Updated text**:
```markdown
| Plan | Opus review: 17-point verification criteria (see PLAN Tasks section) |
```

### 3. Verification Section - Implementation Details (lines 251-261)

**Current text**:
```markdown
**Implementation verification loop**:

```
1. Quick build check (fail-fast)
2. Opus requirement verification (independent review against task criteria)
3. Full project verification: please build + please lint + please test
4. If any step fails:
   a. Generate fix with Sonnet (attempt 1) or Opus (attempts 2+)
   b. Retry verification (max 3 attempts total)
5. On success: Haiku generates commit message
```
```

**Updated text**:
```markdown
**Implementation verification loop**:

```
1. Quick build check (fail-fast)
2. Opus requirement verification (independent review against task criteria)
   - Requirement satisfaction (with specific evidence)
   - Commit quality (no dead code, vertical slice, revertible, single logical change)
3. Full project verification: please build + please lint + please test
4. If any step fails:
   a. Generate fix with Sonnet (attempt 1) or Opus (attempts 2+)
   b. Retry verification (max 3 attempts total)
5. On success: Haiku generates commit message
```
```

### 4. FAQ Section (line 533-534)

**Current text**:
```markdown
**How does PLAN verification work?**
Each PLAN output is reviewed by an independent Opus agent against 14 criteria. If rejected, the rejection reason is fed back to the planner for retry. Maximum 10 attempts before epic fails.
```

**Updated text**:
```markdown
**How does PLAN verification work?**
Each PLAN output is reviewed by an independent Opus agent against 17 criteria including task granularity checks (vertical slices, no scaffolding). If rejected, the rejection reason is fed back to the planner for retry. Maximum 10 attempts before epic fails.
```

### 5. New FAQ Entry (add after existing FAQ entries)

**Add**:
```markdown
**What makes a good implementation task?**
Each implementation task should: (1) complete a vertical slice through the stack, (2) deliver real progress (not scaffolding), (3) be independently deployable, (4) have all code immediately used. Tasks described as "Part 1 of N" or that add unused infrastructure are rejected during plan verification.
```

### Summary of README Changes

| Section | Line(s) | Change |
|---------|---------|--------|
| PLAN Tasks verification list | 126-133 | Add 3 new criteria (7, 8, 9) |
| Verification table | 249 | Change "14-point" to "17-point" |
| Implementation verification loop | 251-261 | Add commit quality sub-bullets to step 2 |
| FAQ: PLAN verification | 533-534 | Update criteria count, mention granularity |
| FAQ: New entry | after 543 | Add "What makes a good implementation task?" |

Total: ~20 lines of additions/modifications.

---

## Appendix: Litmus Test from Best Practices

Before each implementation task commits, these questions should all be "yes":

- ✓ Does this build and pass all tests?
- ✓ Can I deploy this commit to production (even if feature-flagged)?
- ✓ Does this commit do something new, or fix something broken?
- ✓ If I revert this tomorrow, will the system still make sense?
- ✓ Is every line of code in this commit actually used or tested?
