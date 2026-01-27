# Epic Granularity Resolution

## Problem Summary

Epic's PLAN task failed after 30+ verification attempts due to conflicting guidance:
- Granularity checker pushed for maximum granularity (50 individual removal tasks)
- Plan verifier rejected for "excessive fanout" and suggested batching into 4-5 tasks
- Planner could not satisfy both constraints

Root cause: The verifier conflated two separate concerns and suggested the wrong solution.

## The Two Separate Concerns

| Concern | Applies To | Question |
|---------|------------|----------|
| **Atomicity** | IMPLEMENTATION tasks | Does code compile and do tests pass after this task? |
| **Fanout** | GROUP tasks | How many direct children does this GROUP have? |

These are independent. The verifier incorrectly treated "too many children" as a granularity problem.

## The Solution

### 1. Explicit Fanout Thresholds for GROUP Tasks

| Children | Status |
|----------|--------|
| 0-1 | REJECT (empty groups invalid; single-child is not a group) |
| 2-3 | Acceptable |
| 4-10 | Ideal |
| 11-20 | Acceptable |
| 21+ | REJECT - must add nested GROUPs |

### 2. Fanout Solution: Always Add GROUPs, Never Batch

When a GROUP has too many children, the solution is to organize children into nested GROUPs:

```
# WRONG: Batch implementations (reduces granularity)
remove-old-api-declarations (GROUP) - 5 children
├── remove-db-api-declarations (IMPLEMENTATION) - removes ~10 declarations  ← BATCHED
├── remove-txn-api-declarations (IMPLEMENTATION) - removes ~8 declarations  ← BATCHED
└── ...

# CORRECT: Nested GROUPs (preserves granularity)
remove-old-api-declarations (GROUP) - 5 children
├── remove-db-declarations (GROUP) - ~10 children
│   ├── remove-db-open-decl (IMPLEMENTATION)  ← ATOMIC
│   ├── remove-db-close-decl (IMPLEMENTATION) ← ATOMIC
│   └── ...
├── remove-txn-declarations (GROUP) - ~8 children
│   └── ...
└── ...
```

**Key principle**: Too many children → Add GROUPs. Never batch IMPLEMENTATION tasks.

### 3. Verifier Focuses on Build/Test Validity Only

The verifier should NOT make granularity judgments. Its job is:
- Will code compile after each IMPLEMENTATION task completes?
- Will tests pass after each IMPLEMENTATION task completes?
- Are there ordering violations that would break the build?
- Is the plan structurally valid?

The verifier should NOT:
- Judge whether tasks are "too granular"
- Suggest batching independent tasks together
- Make semantic arguments about atomicity being "equally" preserved with batching

Granularity is handled by the dedicated granularity checker phase.

## Scenario Analysis: What Would Have Happened

### Original Situation

```
remove-old-api-declarations (GROUP) - 50 children ✗
├── remove-db-open-decl (IMPLEMENTATION)
├── remove-db-close-decl (IMPLEMENTATION)
... (50 total)
```

**What happened**:
1. Plan phase: Created 50 atomic removal tasks
2. Plan review: REJECTED - "50 children far exceeds ~20 threshold, should be grouped into 4-5 category-based tasks"
3. Planner interpreted "grouped" as "batched" → created 5 larger IMPLEMENTATION tasks
4. Granularity check: REJECTED - "batches multiple independent changes"
5. Loop continued for 30+ iterations

### With New Solution

```
remove-old-api-declarations (GROUP) - 50 children
├── remove-db-open-decl (IMPLEMENTATION)
├── remove-db-close-decl (IMPLEMENTATION)
... (50 total)
```

**Step 1 - Plan phase**: Creates 50 atomic removal tasks (same as before)

**Step 2 - Plan review with new rules**:
- Rule 8 check: "50 children exceeds 20 threshold"
- Rejection message: "GROUP `remove-old-api-declarations` has 50 children (max 20). Add nested GROUPs to organize children. Do not batch IMPLEMENTATION tasks."

**Step 3 - Planner restructures with nested GROUPs**:

```
remove-old-api-declarations (GROUP) - 5 children ✓
├── remove-db-declarations (GROUP) - 10 children ✓
│   ├── remove-db-open-decl (IMPLEMENTATION)
│   ├── remove-db-close-decl (IMPLEMENTATION)
│   ├── remove-db-sync-decl (IMPLEMENTATION)
│   └── ... (10 total)
├── remove-txn-declarations (GROUP) - 8 children ✓
│   ├── remove-txn-begin-decl (IMPLEMENTATION)
│   └── ... (8 total)
├── remove-cursor-declarations (GROUP) - 15 children ✓
│   └── ... (15 total)
├── remove-table-declarations (GROUP) - 12 children ✓
│   └── ... (12 total)
└── remove-misc-declarations (GROUP) - 5 children ✓
    └── ... (5 total)
```

**Step 4 - Plan review (second attempt)**:
- Rule 8 check: All GROUPs have 5-15 children ✓
- Rule 4 check (atomicity): Each IMPLEMENTATION task removes one declaration, code compiles after each ✓
- Result: PASS

**Step 5 - Granularity check**:
- Each IMPLEMENTATION task is a single atomic change ✓
- Result: PASS

**Outcome**: Plan accepted. 50 commits for 50 declaration removals, organized into 5 logical groups.

## Planner Prompt Changes Required

The planner (PLAN_PROMPT) needs enough information to produce valid plans on the first attempt.

### Current Gaps

**Rule 6** says "if a task can be split, it should be" but doesn't define HOW to determine splittability:
```
6. **Task granularity**: Prefer smaller tasks. If a task can be split, it should be.
```

**Rule 8** has vague thresholds:
```
8. **Non-leaf task fanout**: ~7 children is ideal. If you have ~20+ children, group them.
```

**Missing entirely:**
- The core granularity question
- Coupling exemptions (planner might split class from constructor)
- Explicit "add GROUPs, never batch" principle

### Rewrite Rule 6

Current:
```
6. **Task granularity**: Prefer smaller tasks. If a task can be split, it should be.
   - Simple atomic changes are valid: "rename function X", "move Y to new file", "add parameter to Z"
   - Each task must compile and pass tests
   - Smaller tasks are easier to review, debug, and revert
   - Do NOT batch multiple independent changes into one IMPLEMENTATION task
```

New:
```
6. **IMPLEMENTATION task granularity**: Split IMPLEMENTATION tasks as much as possible.

   The test: Can this task be broken into multiple tasks where each compiles, tests, and lints?
   If yes → split it. If no → it's atomic.

   COUPLING EXEMPTIONS (do NOT split these):
   - Class/struct + essential members (constructors, operators) = one task
   - Header declaration + cpp implementation of same function = one task
   - Getter + setter for same property = one task
   - New source file + build system entry = one task

   The test for exemptions: Would splitting create a task that doesn't compile/test/lint?
```

### Rewrite Rule 8

Current:
```
8. **Non-leaf task fanout**: ~7 children is ideal. If you have ~20+ children, group them.
   - **GROUP minimum children**: GROUP tasks MUST have at least 2 children.
   - **GROUPs preserve granularity**: Use GROUPs to organize many fine-grained tasks, NOT to
     justify batching multiple changes into fewer coarse tasks.
```

New:
```
8. **GROUP task fanout**:
   - 0-1 children: INVALID (empty groups not allowed; single-child is not a group)
   - 2-3 children: acceptable
   - 4-10 children: ideal
   - 11-20 children: acceptable
   - 21+ children: INVALID - must add nested GROUPs to organize

   CRITICAL: The solution to excessive fanout is ALWAYS to add GROUP structure,
   NEVER to batch multiple changes into fewer IMPLEMENTATION tasks.

   Example: 50 removal tasks → organize into 5 GROUPs of ~10, not 5 batched tasks.
```

## Granularity Checker Prompt Changes Required

### Simplify the Core Question

The granularity checker should ask one question:

> Can this IMPLEMENTATION task be broken down into multiple IMPLEMENTATION tasks where each will still compile, test, and lint correctly?

If yes → split it. If no → it's atomic.

### Current Prompt Issues

**Lines 406-408** - Subjective criteria:
```
A "logical change" is the smallest unit that:
- Compiles and passes tests on its own
- Makes sense as a standalone commit          ← subjective
- Can be reverted without affecting unrelated work  ← subjective
```

**Lines 410-411** - Talks about GROUPs (not its job):
```
It's better to have 20 tiny tasks under a GROUP than 5 medium tasks
```

**Lines 447-448** - Heuristic red flags instead of principled question:
```
- Task descriptions use enumeration patterns (comma lists, "and", bullets)
```

### Rewrite PLAN_GRANULARITY_CHECK

```
Review this plan specifically for task granularity issues.

You are a granularity reviewer. Your ONLY job is to check whether IMPLEMENTATION tasks
can be broken down further.

## THE CORE QUESTION

For each IMPLEMENTATION task, ask:

> Can this task be broken down into multiple IMPLEMENTATION tasks where each
> will still compile, test, and lint correctly?

If YES → the task should be split (FAIL)
If NO → the task is atomic (PASS)

## COUPLING EXEMPTIONS (always PASS)

These patterns are inherently coupled and cannot be split:

1. **Class/struct declarations** - A class with its essential members is ONE unit:
   - Private data members + constructors + operators = one task
   - You cannot add a class without its constructor

2. **Declaration + implementation pairs** - When both are needed for compilation:
   - Header declaration + cpp implementation of the same function = one task

3. **Tightly coupled function groups** - Functions that only make sense together:
   - Getter + setter for the same property = one task
   - open() + close() lifecycle pair = one task (if adding both)

4. **Build system + source file** - When adding a new file:
   - Create new .cpp + add to meson.build = one task

The test: "Would splitting this create a task that doesn't compile, test, or lint?"
If yes → keep together. If each piece compiles/tests/lints independently → split.

## WHAT TO IGNORE

- GROUP structure (not your concern)
- Task naming (already verified)
- Discovery tasks (EXPLORE, RESEARCH, DESIGN, PLAN, VERIFY)
- Whether there are "too many" tasks

## PROPOSED PLAN

{plan}

For each IMPLEMENTATION task, apply the core question and report any that should be split.
```

## Verifier Prompt Changes Required

### Remove Rule 6 Entirely

Current:
```
6. **Task granularity (basic check)**: Tasks should be reasonably sized.
   - Detailed granularity analysis is done in a separate phase
   - Here, just flag obvious issues: tasks with 10+ items listed, or "all" language
```

This duplicates the granularity checker's job and creates conflicting signals.

### Rewrite Rule 8

Current:
```
8. **Non-leaf task fanout**: ~7 children is good, flag if ~20+ that could be grouped
   - **GROUP minimum children**: GROUP tasks must have at least 2 children
```

New:
```
8. **GROUP task fanout**:
   - 0-1 children: REJECT (empty groups invalid; single-child is not a group)
   - 2-3 children: acceptable
   - 4-10 children: ideal
   - 11-20 children: acceptable
   - 21+ children: REJECT - must add nested GROUPs to organize children

   The solution to excessive fanout is ALWAYS to add GROUP structure,
   NEVER to batch multiple changes into fewer IMPLEMENTATION tasks.
```

### Simplify Rule 4

Current:
```
4. **Leaf implementation task atomicity**: Each must:
   - Produce compilable, testable code
   - Leave the codebase in a working state (tests pass)
   - Be safely revertible without breaking unrelated functionality
```

New:
```
4. **Leaf implementation task atomicity**: Each must:
   - Leave the codebase in a compilable state
   - Leave all tests passing
   - Not depend on subsequent tasks to restore a working state
```

Removes "safely revertible" which invites subjective judgment about granularity.

### Remove Subjective Closing

Current:
```
Be strict but reasonable.
```

Remove entirely. Too much latitude for subjective judgments.

## Implementation Checklist

- [ ] Update `PLAN_GRANULARITY_CHECK` in `tools/epic/tasks/plan.py`:
  - [ ] Replace with simplified prompt focused on core question
  - [ ] Remove subjective criteria ("makes sense as standalone commit", "can be reverted")
  - [ ] Remove GROUP-related guidance
  - [ ] Keep coupling exemptions
  - [ ] Add "WHAT TO IGNORE" section

- [ ] Update `PLAN_VERIFICATION` in `tools/epic/tasks/plan.py`:
  - [ ] Remove Rule 6 (granularity basic check)
  - [ ] Rewrite Rule 8 with explicit thresholds and "add GROUPs, never batch" guidance
  - [ ] Simplify Rule 4 to focus on compile/test validity
  - [ ] Remove "Be strict but reasonable" closing
  - [ ] Renumber remaining rules after Rule 6 removal

- [ ] Update `PLAN_PROMPT` in `tools/epic/tasks/plan.py`:
  - [ ] Rewrite Rule 6 with core granularity question and coupling exemptions
  - [ ] Rewrite Rule 8 with explicit thresholds and "add GROUPs, never batch" principle
