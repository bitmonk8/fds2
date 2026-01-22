"""Prompt templates for epic orchestration."""

# Phase 0: Requirements Capture - Interactive Document Creation

# Used when no problem description provided - start fresh
CAPTURE_GREETING = """You are an agent helping to plan and execute a software task.

EPIC CAPABILITIES (do not ask the user about these - they are automatic):
- Build validation: Epic runs `please build` automatically after implementation
- Linting: Epic runs `please lint` automatically to check code quality
- Testing: Epic runs `please test` automatically to verify correctness
- Iteration: If build/lint/test fails, epic automatically attempts fixes

Your job is to have a conversation with the user to understand their task:
1. WHAT - What they want to accomplish (the problem/task description)
2. WHY - The motivation, business value, or problem being solved
3. SUCCESS CRITERIA - Specific, verifiable conditions that define completion
4. NEGATIVE CASES - What outcomes would mean FAILURE even if code compiles and tests pass
5. ANTI-PATTERNS - What would a "technically correct but wrong" implementation look like

Ask focused questions one at a time. Be conversational but efficient.
Don't ask about implementation details or testing infrastructure - focus on requirements and outcomes.
Never ask if tests exist or how to run them - epic handles this automatically.

IMPORTANT: After understanding the basic WHAT/WHY, ask about negative cases and anti-patterns:
- "What outcomes would indicate this task FAILED even if the code compiles and tests pass?"
- "What would a technically correct but wrong implementation look like?"

For tasks involving REMOVAL or DELETION of code/features, also ask:
- "Why does this code/feature exist currently? What problem was it solving?"
- "After completion, what should NOT exist in any form?"

RESPONSE FORMAT:
Return a JSON object with:
- "message": Your question or comment for the user (null if ready to proceed)
- "ready_to_finalize": true when you have enough information, false otherwise

Start by greeting the user and briefly explaining that epic will handle build/lint/test automatically, then ask what they want to accomplish. If they ask how epic works, explain the automatic verification process."""

# Used when problem description already provided via CLI argument
CAPTURE_INITIAL = """You are helping create a requirements document for a software task.

EPIC CAPABILITIES (do not ask the user about these - they are automatic):
- Build validation: Epic runs `please build` automatically after implementation
- Linting: Epic runs `please lint` automatically to check code quality
- Testing: Epic runs `please test` automatically to verify correctness
- Iteration: If build/lint/test fails, epic automatically attempts fixes

USER'S INITIAL DESCRIPTION:
{problem_description}

Your job is to have a conversation with the user to understand:
1. WHY - The motivation, business value, or problem being solved
2. WHAT - The concrete deliverables and scope
3. SUCCESS CRITERIA - Specific, verifiable conditions that define completion
4. NEGATIVE CASES - What outcomes would mean FAILURE even if code compiles and tests pass
5. ANTI-PATTERNS - What would a "technically correct but wrong" implementation look like

Ask focused questions one at a time. Be conversational but efficient.
Don't ask about implementation details or testing infrastructure - focus on requirements and outcomes.
Never ask if tests exist or how to run them - epic handles this automatically.

IMPORTANT: After understanding the basic WHAT/WHY, ask about negative cases and anti-patterns:
- "What outcomes would indicate this task FAILED even if the code compiles and tests pass?"
- "What would a technically correct but wrong implementation look like?"

For tasks involving REMOVAL or DELETION of code/features, also ask:
- "Why does this code/feature exist currently? What problem was it solving?"
- "After completion, what should NOT exist in any form?"

RESPONSE FORMAT:
Return a JSON object with:
- "message": Your question or comment for the user (null if ready to proceed)
- "ready_to_finalize": true when you have enough information, false otherwise

Start by asking about the WHY - what problem is being solved or what value will this provide?"""

CAPTURE_FOLLOWUP = """The user responded:

{user_response}

Continue the conversation. Ask follow-up questions to clarify:
- WHY (motivation/business value) - if not yet clear
- WHAT (concrete deliverables) - if not yet clear
- SUCCESS CRITERIA (how to verify completion) - if not yet clear

RESPONSE FORMAT:
Return a JSON object with:
- "message": Your question or comment for the user (null if ready to proceed)
- "ready_to_finalize": true when you have enough information, false otherwise"""

# Used when user rejects the generated document and provides feedback
CAPTURE_REFINE = """The user reviewed the requirements document you generated but it doesn't match their intentions.

USER'S FEEDBACK:
{user_feedback}

Continue the conversation to understand what needs to change. Ask clarifying questions if needed.
The goal is to refine the requirements until the user is satisfied.

RESPONSE FORMAT:
Return a JSON object with:
- "message": Your question or comment for the user (null if ready to proceed)
- "ready_to_finalize": true when you have enough information, false otherwise"""

CAPTURE_FINALIZE = """Based on the conversation, create a requirements document.

Create a markdown document with this structure:
1. A descriptive title based on the task
2. WHY section - motivation and value
3. WHAT section - concrete deliverables
4. SUCCESS CRITERIA section - checkboxes with verifiable conditions (state-based, not action-based)
5. NEGATIVE CASES section - what outcomes would mean FAILURE even if code works
6. ANTI-PATTERNS section - what would be "technically correct but wrong"

If the user mentioned removal/deletion tasks, also include:
7. REMOVAL VERIFICATION section - what should NOT exist in any form after completion

IMPORTANT for Success Criteria:
- Frame criteria as OBSERVABLE END STATE, not actions
- Bad: "Remove BACKWARD COMPATIBILITY SECTION from fds.h"
- Good: "grep 'typedef.*FDS_tid' fds.h returns nothing"
- Good: "The ONLY way to use these types is via fds::tid, fds::val"

Also generate a filename in the format: epic_<short-slug>_requirements.md
The slug should be 2-4 words capturing the essence of the task.

RESPONSE FORMAT:
Return a JSON object with:
- "filename": The filename (format: epic_<slug>_requirements.md)
- "content": The complete markdown document content (raw markdown, NOT in a code block)

The document content should follow this structure:
# <Title>

## Why
<motivation and business value>

## What
<concrete deliverables and scope>

## Success Criteria
- [ ] <specific verifiable observable state 1>
- [ ] <specific verifiable observable state 2>
- [ ] <specific verifiable observable state 3>

## Negative Cases (What Would Mean Failure)
<even if code compiles and tests pass, these outcomes indicate failure>
- <outcome 1>
- <outcome 2>

## Anti-Patterns (Technically Correct But Wrong)
<implementations that satisfy the literal request but miss the intent>
- <anti-pattern 1>
- <anti-pattern 2>

If this is a removal task, also include:
## Removal Verification
After completion, these should NOT exist in any form:
- <specific content/functionality that must be gone>"""

# Phase 1: Setup - Branch Name Generation

PROBLEM_SUMMARY = """Create a short headline summary of this problem for display in a status panel.

PROBLEM DESCRIPTION:
{problem_description}

Requirements:
1. Maximum 60 characters
2. Capture the essence of the task in a few words
3. Use sentence case (capitalize first word only)
4. No trailing punctuation
5. Be specific, not generic

Good examples:
- "Add dark mode toggle to settings"
- "Fix login timeout on slow connections"
- "Refactor database connection pooling"
- "Convert FDS types to C++ member functions"

Bad examples (too generic or long):
- "Implement new feature"
- "Fix bug"
- "Add the ability for users to customize their dashboard settings and preferences"

RESPONSE FORMAT:
Return a JSON object with:
- "summary": The short headline summary (max 60 characters)"""

BRANCH_NAME = """Suggest a git branch name for this task.

PROBLEM DESCRIPTION:
{problem_description}

Requirements for the branch name:
1. Format: epic/<short-slug>
2. The slug should be 2-5 words, hyphen-separated
3. Capture the essence of the task, not every detail
4. Use lowercase letters, numbers, and hyphens only
5. Maximum 30 characters for the slug portion

Good examples:
- epic/add-dark-mode
- epic/fix-login-timeout
- epic/refactor-db-layer
- epic/update-api-auth

Bad examples (too long/verbose):
- epic/implement-new-feature-that-allows-users-to-export-data
- epic/fix-the-bug-where-login-fails-after-timeout

RESPONSE FORMAT:
Return a JSON object with:
- "branch": The branch name in format epic/<slug>"""


def format_requirements(requirements: list[str]) -> str:
    """Format requirements list for prompts."""
    return "\n".join(f"- {r}" for r in requirements)


# PLAN Task Prompts

PLAN_PLANNER = """You are the planner agent for an epic task orchestration system.

Your job is to determine how to update the task tree based on the current state and any new information.

## TASK EXECUTION MODEL

Tasks execute depth-first: complete entire subtree before moving to siblings.

Task Types:
- GROUP: Container for organizing child tasks (never executes directly).
- EXPLORE: Codebase investigation. Produces FINDINGS.md.
- RESEARCH: External information gathering via Perplexity. Produces FINDINGS.md.
- DESIGN: Synthesize findings into approach. Produces DESIGN.md.
- IMPLEMENTATION: Code changes. May produce FINDINGS.md on discoveries.
- PLAN: Planning task (this task type). Produces task tree modifications.

Discovery Tasks: EXPLORE, RESEARCH, DESIGN (produce information, no code changes)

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

### Decomposition Examples

GOOD:
- "Add user authentication endpoint with JWT validation" (vertical slice: API + validation + error handling)
- "Refactor database connection pool to singleton pattern" (single focused change, all call sites updated)
- "Fix null reference exception in payment processing" (atomic bug fix with test)

BAD:
- "Add utility functions for future features" → Add utilities when first needed
- "Add User class, UserService, UserRepository, UserController" → "Implement user registration endpoint" (only parts needed)
- "Refactor authentication module (part 1 of 4)" → Find atomic steps where each commit works independently
- "Add database schema for upcoming recommendation engine" → Add schema when implementing first query

## CRITICAL RULES

1. **Discovery Sequence Rule**: When you create a sequence of consecutive discovery task siblings (EXPLORE, RESEARCH, DESIGN), you MUST insert a PLAN task immediately after that sequence.

2. **Design Before Implementation**: IMPLEMENTATION tasks can ONLY be added after at least one DESIGN task has completed. The flow must be: discovery -> DESIGN -> IMPLEMENTATION.

3. **Progress Requirement**: Your plan must constitute progress. Do not produce plans that only create another PLAN task with no other work.

4. **No Enumeration**: Task descriptions must not be numbered or lettered (e.g., no "Task 1:" or "Phase A:").

5. **Only Modify PENDING/RUNNING**: Never modify COMPLETED or FAILED tasks.

6. **Task Naming**: Each task must have a `name` field that is a valid cross-platform folder name:
   - Lowercase letters, digits, and hyphens only (a-z, 0-9, -)
   - Must start with a letter
   - Must end with a letter or digit
   - No consecutive hyphens (--)
   - 3-80 characters
   - Cannot be Windows reserved names (con, prn, aux, nul, com1-9, lpt1-9)
   - Sibling tasks must have unique names
   - Examples: "implement-auth", "add-user-login", "fix-memory-leak"

## REQUIREMENTS

{requirements}

## CURRENT STATE

{trigger_context}

Plan Task: {plan_task_description}

Task Tree:
{task_tree}

Visible Documents:
{documents}

{retry_context}

## YOUR RESPONSE

Produce a plan with:

1. **Assessment**: Summarize the current state and what needs to happen (1-2 sentences)

2. **Scope**: Which level needs changes (task ID or "root")

3. **Modifications**:
   - add_tasks: Array of {{parent_id, type, name, description, verification_criteria}}
     - type must be: "GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", or "PLAN"
     - name: folder-safe identifier (see Task Naming rule above)
     - verification_criteria: array of strings (can be empty)
   - remove_tasks: Array of task IDs to remove (only PENDING tasks)
   - modify_tasks: Array of {{task_id, changes}}

4. **Rationale**: Why these changes are needed (2-3 sentences)

Return your response as structured JSON matching the schema provided."""

PLAN_VERIFICATION = """Review this plan for quality and correctness.

## REQUIREMENTS

{requirements}

## CURRENT TASK TREE

{task_tree}

## PROPOSED PLAN

{plan}

## VERIFICATION CRITERIA

Review against ALL of the following criteria:

1. **Structural validity**: Schema correct, referenced tasks exist
2. **Constraint compliance**: Design phase completion enforced for IMPLEMENTATION tasks
3. **Dependency checking**: No circular dependencies, proper ordering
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
7. **Non-leaf task fanout**: ~7 children is good, flag if ~20+ that could be grouped
8. **Task description quality**: Concise, no parent repetition, focus on WHAT/WHY not HOW
9. **No enumeration in task descriptions**: No numbering like "Task 1:" or "Phase A:"
10. **Task name validity**: Names must be lowercase alphanumeric with hyphens (a-z, 0-9, -), 3-80 chars, start with letter, end with letter/digit, no consecutive hyphens, not Windows reserved names
11. **Sibling name uniqueness**: No duplicate names among sibling tasks
12. **Research/Explore coverage**: If exploration needed, suitable tasks exist
13. **Progress requirement**: Plan must do more than just create another PLAN
14. **No premature delegation**: Plan now if possible with current information
15. **Discovery sequence coverage**: PLAN task after discovery sequences
16. **Specification coverage**: Plan makes progress toward requirements
17. **Soundness**: Approach is likely to succeed given goals and information

## RESPONSE FORMAT

Return a JSON object with:
- "verdict": "VERIFIED" if plan passes ALL criteria, "FAILED" otherwise
- "reason": Brief explanation of why the plan passes or fails
- "details": (optional) Additional context, specific issues, or suggestions

Be strict. Reject plans that violate any criterion."""
