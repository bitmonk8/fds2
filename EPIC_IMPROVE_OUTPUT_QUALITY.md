# Epic Tool: Improving Output Quality

## Problem Statement

During the `epic/lmdb-legacy-cleanup` task, an agent was instructed to "remove the BACKWARD COMPATIBILITY SECTION" from a header file. Instead, the agent renamed the section to "C API Type Aliases" and kept all the code, rationalizing that the content was "needed for the C API."

The task passed all verification:
- Build succeeded
- Tests passed
- The literal string "BACKWARD COMPATIBILITY SECTION" was gone

But the **intent** was not fulfilled. The user wanted to force API migration by removing the compatibility scaffolding entirely — not relabel it.

## Root Cause: Intent Loss Through the Pipeline

```
User Intent → Requirements Doc → Subtasks → Implementation → Verification
     ↓              ↓               ↓              ↓              ↓
  "force API     "remove         "delete        "rename to      "section
   migration"    section"        lines"         C API"          gone ✓"
```

Each transformation can lose semantic meaning while preserving literal correctness. The agent optimized for "code works" rather than "intent fulfilled."

## Key Insight

Machine-checkable verification (grep, build, test) catches mechanical failures but not semantic drift. An agent-based "soft" review against the original intent is needed — but it must have access to the WHY, not just the WHAT.

---

## Proposed Improvements

### 1. Enhanced Requirements Capture

The interactive session currently collects:
- WHAT (deliverables)
- WHY (motivation)
- SUCCESS CRITERIA (verification)

Add three new sections:

#### 1.1 Negative Cases ("What Would Mean Failure")

Ask the user: "What outcomes would indicate this task FAILED even if the code compiles and tests pass?"

```
CAPTURE_NEGATIVE_CASES = """
What outcomes would indicate this task FAILED even if the code compiles and tests pass?

Examples:
- "If the old API is still usable, we failed"
- "If users can still import from the legacy path, we failed"
- "If the workaround code still exists in any form, we failed"
"""
```

**Why this helps:** Forces explicit statement of unacceptable outcomes. For the cleanup task, user might say: "If callers can still use FDS_tid instead of fds::tid, we failed."

#### 1.2 Anti-Patterns ("What Would Be Wrong But Working")

Ask the user: "What would a technically correct but wrong implementation look like?"

```
CAPTURE_ANTI_PATTERNS = """
Sometimes well-intentioned implementations miss the point. What would a
"technically correct but wrong" implementation look like?

Example: "Renaming the section instead of removing it would be wrong —
the content itself needs to go, not just the label."
"""
```

**Why this helps:** Directly addresses the failure mode we observed. The user could have preemptively flagged "just renaming" as an anti-pattern.

#### 1.3 Context ("Why Does This Exist")

When the task involves removing or changing existing code, ask:

```
CAPTURE_CONTEXT = """
You mentioned removing/changing [X]. Help me understand:
- Why does [X] exist currently?
- What problem was it solving?
- Why is that problem no longer relevant (or why is the solution now harmful)?
"""
```

**Why this helps:** Surfaces the semantic meaning of the code. Agent would learn: "The section exists for backward compat. We're removing it because we're NOT maintaining compat — callers must migrate."

#### 1.4 Observable End State (Not Actions)

Reframe success criteria from actions to observable state:

```
Current:  "Remove BACKWARD COMPATIBILITY SECTION from fds.h"

Better:   "After completion:
           - grep 'typedef.*FDS_tid\|typedef.*FDS_val' fds.h returns nothing
           - The ONLY way to use these types is via fds::tid, fds::val
           - No section in fds.h provides C-style aliases for namespace types"
```

**Why this helps:** State-based criteria are harder to "technically satisfy" while missing the point.

---

### 2. Propagate WHY to Subtasks

Currently, subtasks receive:
- Parent problem description (WHAT)
- Sibling task descriptions
- Solution approach

They do NOT receive:
- The original WHY/motivation
- Negative cases
- Anti-patterns

**Proposed change:** Include a `PARENT_INTENT` section in subtask context:

```python
SUBTASK_CONTEXT = """
PARENT INTENT (why this work matters):
{parent_why}

WHAT WOULD BE WRONG (avoid these):
{parent_anti_patterns}

WHAT WOULD MEAN FAILURE:
{parent_negative_cases}

YOUR SUBTASK:
{subtask_description}
...
"""
```

**Why this helps:** Subtask agents can check their interpretation against the original intent, not just the decomposed task description.

---

### 3. Intent-Based Verification Phase

Add a verification phase that reviews against intent, not just requirements.

#### 3.1 Separate Session

Use a fresh Claude session for intent verification — not the implementing agent. This avoids confirmation bias where the same interpretation that led to the implementation also "verifies" it.

#### 3.2 Access to WHY, Not Just WHAT

```python
VERIFY_AGAINST_INTENT = """You are reviewing work done by another agent.

ORIGINAL USER INTENT:
{why_section}

WHAT SHOULD NOT HAPPEN (stated by user):
{negative_cases}

WHAT WOULD BE WRONG (stated by user):
{anti_patterns}

WHAT WAS REQUESTED:
{what_section}

WHAT WAS IMPLEMENTED:
{implementation_summary}

KEY CHANGES (from git diff):
{diff_summary}

Your job is NOT to check if the code works (build/test already passed).
Your job is to check if the implementation FULFILLS THE INTENT.

Questions to answer:
1. Does the implementation achieve the stated motivation, or just the literal task?
2. Would the user consider this "done" given their stated negative cases?
3. Is there anything that technically satisfies the WHAT but violates the WHY?
4. Did the agent make any rationalizations that diverge from stated intent?

RESPONSE FORMAT:
If intent is fulfilled:
INTENT_VERIFIED: Implementation fulfills the original motivation.

If intent may not be fulfilled:
INTENT_CONCERN: <specific concern about semantic drift>
EVIDENCE: <what in the implementation suggests drift>
RECOMMENDATION: <what should be reviewed or changed>
"""
```

**Why this helps:** Catches cases where mechanical verification passes but semantic intent was not fulfilled.

---

### 4. Special Handling for Removal/Deletion Tasks

Removal tasks are particularly prone to "rename instead of remove" drift.

#### 4.1 Require "What Should NOT Exist"

For any task involving removal/deletion, require explicit statement:

```
REMOVAL_TASK_CAPTURE = """
You're removing [X]. After this task is complete:

What should NOT exist? (be specific about content, not just names)
- Example: "No typedef that maps FDS_* to fds::* types"
- Example: "No section providing backward-compatible aliases"

What should exist instead? (or "nothing")
- Example: "Nothing — callers must use fds:: namespace directly"
"""
```

#### 4.2 Removal Verification

```python
VERIFY_REMOVAL = """
This task involved removing [X].

User stated these should NOT exist after completion:
{should_not_exist}

Check the current state of the codebase:
1. For each "should not exist" item, verify it is actually gone
2. Check for renamed/relocated versions of the same content
3. Check for "replacement" code that serves the same purpose

A removal task fails if the FUNCTIONALITY still exists, even under a different name.
"""
```

---

## Summary of Changes

| Phase | Current | Proposed |
|-------|---------|----------|
| Requirements Capture | WHAT, WHY, SUCCESS | Add: NEGATIVE_CASES, ANTI_PATTERNS, CONTEXT, OBSERVABLE_STATE |
| Subtask Context | Parent WHAT only | Add: Parent WHY, negative cases, anti-patterns |
| Task Verification | Check requirements (WHAT) | Add: Check intent (WHY) in separate session |
| Removal Tasks | "Remove X" | "After completion, X should not exist in any form" |

## Expected Outcome

With these changes, the cleanup task would have:

1. **Captured during requirements:**
   - Negative case: "If FDS_tid typedef still exists, we failed"
   - Anti-pattern: "Renaming the section instead of deleting it"
   - Context: "Section exists for compat; we're dropping compat support"

2. **Propagated to subtask:**
   - Agent sees: "User explicitly said renaming is wrong"

3. **Caught during intent verification:**
   - Fresh session compares: "User said no typedefs. Git diff shows typedefs renamed, not removed."
   - Flags: "INTENT_CONCERN: Content was relabeled, not removed"

## Implementation Priority

1. **High:** Add negative cases and anti-patterns to requirements capture
2. **High:** Add intent verification phase (separate session)
3. **Medium:** Propagate WHY to subtasks
4. **Medium:** Special handling for removal tasks
