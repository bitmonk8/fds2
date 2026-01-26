"""Prompt templates for epic orchestration."""

# Task role definitions - shared across all task types to prevent role confusion
TASK_ROLES = """
## Task Types and Responsibilities

**GROUP** - Organizational container only. Provides structure to the plan. Never executes.

**EXPLORE** - Investigate the codebase. Find files, patterns, dependencies, and risks.
Report findings as observations, not recommendations.

**RESEARCH** - Gather external information via web search. Report facts and documentation.
Do not make implementation recommendations.

**DESIGN** - Synthesize findings into a technical approach. Describe the solution architecture,
rationale, and trade-offs. Do not decompose into tasks or steps.

**PLAN** - Decompose work into executable tasks. Define ordering, dependencies, and
verification criteria. Only task type that creates task structure.

**IMPLEMENTATION** - Execute code changes following the design. Make modifications,
run builds, fix errors.

**VERIFY** - Verify conditions and success criteria. Run tests, build, lint. Check that
specific conditions from task description are satisfied. Report pass/fail with evidence.
Use for intermediate checkpoints or final verification of epic goals.
"""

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

Start by asking about the WHY - what problem is being solved or what value will this provide?"""

CAPTURE_FOLLOWUP = """The user responded:

{user_response}

Continue the conversation. Ask follow-up questions to clarify:
- WHY (motivation/business value) - if not yet clear
- WHAT (concrete deliverables) - if not yet clear
- SUCCESS CRITERIA (how to verify completion) - if not yet clear"""

# Used when user rejects the generated document and provides feedback
CAPTURE_REFINE = """The user reviewed the requirements document you generated but it doesn't match their intentions.

USER'S FEEDBACK:
{user_feedback}

Continue the conversation to understand what needs to change. Ask clarifying questions if needed.
The goal is to refine the requirements until the user is satisfied."""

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
"""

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
- epic/fix-the-bug-where-login-fails-after-timeout"""


def format_requirements(requirements: list[str]) -> str:
    """Format requirements list for prompts."""
    return "\n".join(f"- {r}" for r in requirements)


# PLAN Task Prompts

PLAN_PLANNER = (
    """You are executing a **PLAN** task.
"""
    + TASK_ROLES
    + """

You are the planner agent for an epic task orchestration system.

## YOUR ROLE: PLANNER

You are the Planner. Your responsibility is to determine THE WORK:
- WHAT tasks need to be done
- HOW to decompose work into executable units
- WHAT ORDER tasks should execute (via tree structure)
- WHAT verification criteria apply to each task

NOT your responsibility (the Designer handled this):
- Architectural decisions and technical approach
- Trade-off analysis between alternatives
- Component design and interface definitions

The Designer has already described the solution.
Your job is to break that solution into executable work units.

Your job is to output the desired state of the task tree under a given scope.

## TASK EXECUTION MODEL

Tasks execute depth-first: complete entire subtree before moving to siblings.

Task Types:
- GROUP: Container for organizing child tasks (never executes directly).
- EXPLORE: Codebase investigation. Produces FINDINGS.md.
- RESEARCH: External information gathering via Perplexity. Produces FINDINGS.md.
- DESIGN: Synthesize findings into approach. Produces DESIGN.md.
- IMPLEMENTATION: Code changes. May produce FINDINGS.md on discoveries.
- PLAN: Planning task (this task type). Produces task tree structure.
- VERIFY: Verification task. Runs build/lint/test and checks specific conditions.
  Produces verification report. Use for intermediate checkpoints.

Discovery Tasks: EXPLORE, RESEARCH, DESIGN (produce information, no code changes)

## VERIFICATION MECHANISMS

Epic has TWO verification mechanisms:

1. **Implicit Final Verification**: When all tasks complete, epic automatically verifies
   against the root task requirements. You do NOT need to create a final "verify everything"
   task - epic handles this automatically.

2. **Explicit VERIFY Tasks**: For intermediate checkpoints, use VERIFY tasks when you need
   to confirm specific conditions are met before proceeding. Examples:
   - After a migration phase, verify old code is removed
   - After API changes, verify all call sites updated
   - Before proceeding to next phase, verify current phase is working

VERIFY task capabilities:
- Runs `please build`, `please lint`, `please test`
- Reads files to check contents against criteria
- Uses Grep to search for patterns
- Reports pass/fail with specific evidence

When to use VERIFY:
- Use for intermediate checkpoints within a plan
- Use when subsequent tasks depend on verifiable conditions
- Do NOT use for final epic verification (implicit)

When NOT to use VERIFY:
- Do NOT create "verify complete migration" as the last task - epic does this automatically
- Do NOT use VERIFY for simple checks that IMPLEMENTATION tasks handle internally

## IMPLEMENTATION TASK GRANULARITY

Rules #4-7 in CRITICAL RULES define the requirements. Here are examples to illustrate:

### Feature Task Examples (vertical slices)

GOOD:
- "Add user authentication endpoint with JWT validation" (includes route, validation, DB, response)
- "Implement password reset with email integration" (email service used immediately)
- "Fix null reference exception in payment processing" (atomic bug fix)

BAD:
- "Add User class, UserService, UserRepository" (horizontal layer with no user capability)
- "Add utility functions for future features" (unused code)

### Refactoring Task Examples (horizontal is OK)

GOOD:
- "Convert cursor internal functions to member functions" (coherent unit)
- "Add handle classes with method implementations" (complete layer)
- "Update all call sites to use new API" (systematic change)

BAD:
- "Refactor authentication module (part 1 of 4)" → Name tasks by what they do, not sequence
- Tasks that add code unused until a later task completes

## CRITICAL RULES

These 19 rules are used verbatim by the plan reviewer. Violating any will cause rejection.

1. **Structural validity**: Schema must be correct. All task names must be valid folder names.

2. **Design before implementation**: IMPLEMENTATION tasks can ONLY be added after at least one DESIGN task has completed. The flow must be: discovery -> DESIGN -> IMPLEMENTATION.

3. **Preserve non-PENDING tasks**: You MUST include all COMPLETED, FAILED, and RUNNING tasks in your output unchanged. These cannot be removed or reorganized. Note: The current PLAN task appears in the tree as RUNNING - you must include it.

4. **Leaf implementation task atomicity**: Each leaf IMPLEMENTATION task must:
   - Produce compilable, testable code
   - Leave the codebase in a working state (tests pass)
   - Be safely revertible without breaking unrelated functionality

5. **Leaf implementation task commit scope**: Each leaf IMPLEMENTATION task must:
   - Represent a coherent logical change
   - Deliver real progress (not just scaffolding or preparation)

6. **Task type awareness for atomicity**:
   - FEATURE tasks: Should complete vertical slices (end-to-end user-facing functionality)
   - REFACTORING tasks (API changes, pattern conversions, code reorganization): Horizontal layer tasks ARE acceptable when:
     * The task is pure internal refactoring with no feature change
     * Tests pass after each task (validates no behavior change)
     * Each task is a coherent unit (e.g., "convert all cursor functions" is valid)
   - The key question: Does each task leave the codebase compilable and tests passing?

7. **No scaffolding anti-patterns**: Do NOT create tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use" with no current use
   - Are described as "Part N of M" or "Phase X"
   - NOTE: For refactoring, adding declarations + implementations together IS acceptable

8. **Non-leaf task fanout**: ~7 children is ideal. If you have ~20+ children, group them.
   - **GROUP minimum children**: GROUP tasks MUST have at least 2 children. A group of 1 is not a group.

9. **Task description quality**: Descriptions must be concise. Do not repeat information from the parent task in child descriptions. Focus on WHAT/WHY, not HOW.

10. **No enumeration in descriptions**: Task descriptions must not be numbered or lettered (e.g., no "Task 1:" or "Phase A:").

11. **Task name validity**: Each task must have a `name` field that is a valid cross-platform folder name:
    - Lowercase letters, digits, and hyphens only (a-z, 0-9, -)
    - Must start with a letter
    - Must end with a letter or digit
    - No consecutive hyphens (--)
    - 3-80 characters
    - Cannot be Windows reserved names (con, prn, aux, nul, com1-9, lpt1-9)

12. **No ordinal naming**: Task names must NOT begin with sequence indicators (phase1-, step2-, part-a-, stage1-). Names should describe what the task does, not its position in a sequence.
    - Bad: "phase1-internal-members", "step2-handles", "part-a-exploration"
    - Good: "internal-member-functions", "public-handle-classes", "explore-codebase"

13. **Sibling name uniqueness**: No duplicate names among sibling tasks.

14. **Research/Explore coverage**: If exploration is needed to understand the codebase, create suitable EXPLORE or RESEARCH tasks.

15. **Progress requirement**: Your plan must constitute progress. Do not produce plans that only create another PLAN task with no other work.

16. **No premature delegation**: Plan now with current information if possible. Do not create a PLAN task just to defer planning when you have enough information to plan now.

17. **Discovery sequence coverage**: When you create a sequence of consecutive discovery task siblings (EXPLORE, RESEARCH, DESIGN), you MUST insert a PLAN task immediately after that sequence.

18. **Specification coverage**: Your plan must make progress toward the requirements. Each task should contribute to satisfying the specification.

19. **Soundness**: The approach must be likely to succeed given the goals and available information.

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

Produce a plan describing the desired state of children under the scope task:

1. **Assessment**: Summarize the current state and what needs to happen (1-2 sentences)

2. **Scope**: The task ID whose children you are planning (use the root task ID to plan top-level children)

3. **Planned Children**: Array of tasks that should exist as children of the scope task.
   Each task object has:
   - name: folder-safe identifier (see Task Naming rule above)
   - type: "GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", or "VERIFY"
   - description: what the task does
   - verification_criteria: array of strings (optional, can be empty)
   - children: nested array for GROUP tasks (optional)

   IMPORTANT: Include ALL tasks that should exist under the scope, including:
   - Existing COMPLETED and FAILED tasks (unchanged)
   - Existing PENDING tasks you want to keep (can be modified)
   - New tasks you want to add

   Tasks NOT in your output (except COMPLETED/FAILED) will be removed.

4. **Rationale**: Why this structure is needed (2-3 sentences)

Return your response as structured JSON matching the schema provided."""
)

PLAN_VERIFICATION = """Review this plan for quality and correctness.

## REQUIREMENTS

{requirements}

## CURRENT TASK TREE

{task_tree}

## PROPOSED PLAN

{plan}

The plan describes the desired state of children under a scope task. The system will:
- Match tasks by name to identify existing vs new tasks
- Remove PENDING tasks not in the output
- Add new tasks that weren't in the current tree
- Preserve COMPLETED/FAILED tasks (error if omitted)

## VERIFICATION CRITERIA

Review against ALL of the following criteria:

1. **Structural validity**: Schema correct, task names are valid folder names
2. **Constraint compliance**: Design phase completion enforced for IMPLEMENTATION tasks
3. **Non-PENDING preservation**: All COMPLETED, FAILED, and RUNNING tasks from current tree must appear in planned_children unchanged
4. **Leaf implementation task atomicity**: Each must:
   - Produce compilable, testable code
   - Leave the codebase in a working state (tests pass)
   - Be safely revertible without breaking unrelated functionality
5. **Leaf implementation task commit scope**: Each must:
   - Represent a coherent logical change
   - Deliver real progress (not just scaffolding or preparation)
6. **Task type awareness for atomicity**:
   - FEATURE tasks: Should complete vertical slices (end-to-end user-facing functionality)
   - REFACTORING tasks (API changes, pattern conversions, code reorganization): Horizontal layer tasks ARE acceptable when:
     * The task is pure internal refactoring with no feature change
     * Tests pass after each task (validates no behavior change)
     * Each task is a coherent unit (e.g., "convert all cursor functions" is valid)
   - The key question: Does each task leave the codebase compilable and tests passing?
7. **No scaffolding anti-patterns**: Reject tasks that:
   - Add utility functions/classes with no immediate consumer
   - Create infrastructure "for future use" with no current use
   - Are described as "Part N of M" or "Phase X"
   - NOTE: For refactoring, adding declarations + implementations together IS acceptable
8. **Non-leaf task fanout**: ~7 children is good, flag if ~20+ that could be grouped
   - **GROUP minimum children**: GROUP tasks must have at least 2 children - a group of 1 is not a group
9. **Task description quality**: Concise, no parent repetition, focus on WHAT/WHY not HOW
10. **No enumeration in task descriptions**: No numbering like "Task 1:" or "Phase A:"
11. **Task name validity**: Names must be lowercase alphanumeric with hyphens (a-z, 0-9, -), 3-80 chars, start with letter, end with letter/digit, no consecutive hyphens, not Windows reserved names
12. **No ordinal naming**: Task names must not begin with sequence indicators (phase1-, step2-, part-a-, stage1-). Names should describe what the task does, not its position in a sequence.
    - Bad: "phase1-internal-members", "step2-handles", "part-a-exploration"
    - Good: "internal-member-functions", "public-handle-classes", "explore-codebase"
13. **Sibling name uniqueness**: No duplicate names among sibling tasks
14. **Research/Explore coverage**: If exploration needed, suitable tasks exist
15. **Progress requirement**: Plan must do more than just create another PLAN
16. **No premature delegation**: Plan now if possible with current information
17. **Discovery sequence coverage**: PLAN task after discovery sequences
18. **Specification coverage**: Plan makes progress toward requirements
19. **Soundness**: Approach is likely to succeed given goals and information

Be strict but reasonable. Consider whether the task is a feature or refactoring when evaluating atomicity."""
