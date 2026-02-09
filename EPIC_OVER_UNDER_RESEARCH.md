# Epic Research Task Calibration

## Objective

Define a mechanism for the research task to perform an appropriate amount of research—enough to populate the document store with useful findings, but not so much that it wastes time and resources on tangential questions.

## Current Problem

### Observed Behavior (2026-02-09)

The `task.research` selftest generates excessive questions for a trivial task:

| Metric | Expected | Actual |
|--------|----------|--------|
| Questions generated | 3-5 | 12 |
| Total queries | ~6 | 36+ |
| Duration | ~109s | 6+ min (killed) |
| API cost | ~$0.15 | ~$0.50+ |

For the task "Research how to add two numbers in Python", Sonnet generated 12 questions:
1. Function name
2. Input parameters and types
3. Two vs multiple integers
4. Return type
5. Error handling for non-integers
6. Edge cases (None, negatives, large integers)
7. File path and module organization
8. Coding standards
9. Type hints
10. Docstring format
11. Testing requirements
12. Performance constraints

Most of these are implementation details, not research questions. The task scope ("Adding integers in Python") does not warrant this level of investigation.

### Root Cause

The Problem 7 fix (2026-02-09) removed the `_initialize()` method that created a FINDINGS.md template with predefined sections. This template implicitly constrained question generation:

**Before fix:**
- Template created with ~5 sections based on scope
- Question generator asked "what's missing from each section?"
- Result: bounded, focused questions

**After fix:**
- No template structure
- Question generator asked "what questions need answering?"
- Result: unbounded, expansive questions

The fix was architecturally correct (document store should have naming discretion), but removed a constraint that kept question count bounded.

### Historical Context

Previous test run (2026-02-08) with template:
```
=== Query Count ===
6

=== Query Durations ===
[19:36:40.667] CLAUDE_COMPLETED: model=haiku cost=$0.0293 duration=13254ms
[19:36:52.413] CLAUDE_COMPLETED: model=sonnet cost=$0.0448 duration=9347ms
[19:37:32.629] CLAUDE_COMPLETED: model=haiku cost=$0.0497 duration=37777ms
[19:37:38.680] CLAUDE_COMPLETED: model=haiku cost=$0.0111 duration=3646ms
[19:37:56.379] CLAUDE_COMPLETED: model=haiku cost=$0.0291 duration=15331ms
[19:38:14.075] CLAUDE_COMPLETED: model=sonnet cost=$0.0451 duration=15337ms
```

Current test run (2026-02-09) without template:
```
=== Query Count ===
13+ (killed before completion)

=== Query Durations ===
[16:03:40.402] CLAUDE_COMPLETED: model=sonnet cost=$0.0795 duration=33906ms
[16:05:46.225] CLAUDE_COMPLETED: model=sonnet cost=$0.2108 duration=109091ms
[16:07:33.344] CLAUDE_COMPLETED: model=sonnet cost=$0.1447 duration=88765ms
... (and more)
```

## The Calibration Problem

Research must be calibrated to the task scope:

| Scope | Appropriate Research |
|-------|---------------------|
| "Add two numbers in Python" | Minimal: function signature, basic type handling |
| "Design authentication system" | Moderate: security patterns, session management, token formats |
| "Migrate legacy codebase to new framework" | Extensive: dependency analysis, breaking changes, migration patterns |

The current implementation has no mechanism to calibrate research depth to scope complexity.

## Constraints

Any solution must:

1. **Preserve document store discretion** - The librarian decides document names and structure
2. **Scale with scope complexity** - Simple tasks get shallow research, complex tasks get deep research
3. **Bound worst-case behavior** - Even complex tasks should not generate unbounded questions
4. **Maintain convergence** - Research should terminate, not loop indefinitely

## Approaches to Evaluate

### Approach 1: Explicit Question Limit

Add a hard limit to the question generation prompt:

```
Generate 3-5 key questions maximum. Focus on questions that block implementation.
```

**Pros:** Simple, immediate fix
**Cons:** Arbitrary limit may under-research complex tasks

### Approach 2: Scope Complexity Assessment

First query assesses scope complexity, then sets research depth:

```python
complexity = await assess_complexity(scope, requirements)
max_questions = {
    "trivial": 2,
    "simple": 4,
    "moderate": 8,
    "complex": 12,
}[complexity]
```

**Pros:** Adapts to task complexity
**Cons:** Additional query, complexity assessment may be unreliable

### Approach 3: Question Prioritization

Generate questions with priority, only explore top N:

```python
class Question(BaseModel):
    question: str
    topic: str
    priority: Literal["blocking", "important", "nice-to-have"]
```

Then filter to only "blocking" questions in first round.

**Pros:** Captures full question set, prioritizes what matters
**Cons:** Model may not prioritize correctly

### Approach 4: Progressive Deepening

Start with minimal research, deepen only if review requests it:

1. Round 1: Answer 2-3 core questions
2. Review: "Is this sufficient for implementation?"
3. If no: generate 2-3 more targeted questions
4. Repeat until sufficient or max rounds

**Pros:** Naturally calibrates to actual need
**Cons:** May require more rounds for complex tasks

### Approach 5: Template Categories

Provide template categories (not specific document names) to bound question generation:

```
Consider these topic areas when generating questions:
- Core functionality (required for implementation)
- Error handling (if complexity warrants)
- Integration points (if interacting with other systems)

Generate 1-2 questions per relevant area. Skip areas not relevant to scope.
```

**Pros:** Provides structure without hardcoding document names
**Cons:** Template categories may not fit all scopes

## Evaluation Criteria

| Criterion | Weight | Description |
|-----------|--------|-------------|
| Correctness | High | Research produces findings needed for implementation |
| Efficiency | High | Minimal queries to achieve sufficient coverage |
| Adaptability | Medium | Works for trivial and complex tasks |
| Simplicity | Medium | Implementation and maintenance burden |
| Predictability | Low | Consistent behavior across similar tasks |

## Next Steps

1. Prototype most promising approach(es)
2. Run selftests with each approach
3. Measure: question count, query count, duration, findings quality
4. Select approach with best balance of correctness and efficiency
