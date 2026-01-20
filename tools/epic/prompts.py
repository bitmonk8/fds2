"""Prompt templates for each phase of epic orchestration."""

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
If you need more information, respond with:
MESSAGE: <your question or comment to the user>

When you have gathered enough information to write a complete requirements document, respond with:
READY_TO_FINALIZE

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
If you need more information, respond with:
MESSAGE: <your question or comment to the user>

When you have gathered enough information to write a complete requirements document, respond with:
READY_TO_FINALIZE

Start by asking about the WHY - what problem is being solved or what value will this provide?"""

CAPTURE_FOLLOWUP = """The user responded:

{user_response}

Continue the conversation. Ask follow-up questions to clarify:
- WHY (motivation/business value) - if not yet clear
- WHAT (concrete deliverables) - if not yet clear
- SUCCESS CRITERIA (how to verify completion) - if not yet clear

RESPONSE FORMAT:
If you need more information, respond with:
MESSAGE: <your question or comment to the user>

When you have gathered enough information to write a complete requirements document, respond with:
READY_TO_FINALIZE"""

# Used when user rejects the generated document and provides feedback
CAPTURE_REFINE = """The user reviewed the requirements document you generated but it doesn't match their intentions.

USER'S FEEDBACK:
{user_feedback}

Continue the conversation to understand what needs to change. Ask clarifying questions if needed.
The goal is to refine the requirements until the user is satisfied.

RESPONSE FORMAT:
If you need more information or want to confirm understanding, respond with:
MESSAGE: <your question or comment to the user>

When you have enough information to regenerate the document with the requested changes, respond with:
READY_TO_FINALIZE"""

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
FILENAME: <filename.md>

```markdown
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
```

If this is a removal task, add:
```markdown
## Removal Verification
After completion, these should NOT exist in any form:
- <specific content/functionality that must be gone>
```"""

# Phase 2: Requirements Extraction

REQUIREMENTS_EXTRACT = """Extract requirements from this requirements document.

DOCUMENT CONTENT:
{document_content}

ORIGINAL PROBLEM DESCRIPTION:
{problem_description}

Extract the key requirements and success criteria from the document.
Focus on actionable, verifiable items.

Also extract:
- WHY (the motivation/intent behind the task)
- NEGATIVE CASES (what would mean failure even if code works)
- ANTI-PATTERNS (technically correct but wrong implementations)
- REMOVAL ITEMS (if applicable - what should NOT exist after completion)

RESPONSE FORMAT:
REQUIREMENTS:
- <requirement 1>
- <requirement 2>
- <requirement 3>
...

WHY:
<the core motivation and intent - this is critical for verifying implementations later>

NEGATIVE_CASES:
- <outcome that would indicate failure 1>
- <outcome that would indicate failure 2>

ANTI_PATTERNS:
- <wrong but technically working approach 1>
- <wrong but technically working approach 2>

REMOVAL_VERIFICATION:
- <what must NOT exist 1>
- <what must NOT exist 2>

Each requirement should be a single, clear statement that can be verified.
If any section is not present in the document, output "(none specified)" for that section."""

# Phase 1: Setup - Branch Name Generation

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
Respond with EXACTLY this format (nothing else):
BRANCH: epic/<your-slug>"""

# Phase 3: Research

RESEARCH_CODEBASE = """Analyze the codebase to understand how to implement this task.

PROBLEM:
{problem_description}

REQUIREMENTS:
{requirements}

Your job is to:
1. Explore the existing codebase structure
2. Identify relevant files and modules
3. Understand existing patterns and conventions
4. Note any dependencies or constraints

Provide a concise summary of your findings. Focus on what's relevant to implementing the requirements."""

RESEARCH_EXTERNAL = """Based on your codebase analysis, determine if external research is needed.

PROBLEM:
{problem_description}

REQUIREMENTS:
{requirements}

CODEBASE ANALYSIS:
{codebase_analysis}

If external research would help (e.g., for third-party library usage, best practices, platform-specific issues):
1. Use the Perplexity MCP tool to research
2. Summarize findings relevant to this task

If no external research is needed, state that clearly.

Provide a concise summary of any external research findings."""

RESEARCH_APPROACH = """Based on all research, document the solution approach.

PROBLEM:
{problem_description}

REQUIREMENTS:
{requirements}

CODEBASE ANALYSIS:
{codebase_analysis}

EXTERNAL RESEARCH:
{external_research}

Provide a high-level solution approach:
1. What changes need to be made
2. Which files will be affected
3. Any risks or concerns
4. Key implementation decisions

Be concise but thorough."""

# Epic execution model context - used in magnitude/decomposition phases
EPIC_EXECUTION_CONTEXT = """
EPIC EXECUTION MODEL (critical for task sizing):

ATOMICITY DEFINITION:
- A task is ATOMIC if: the project is left in a workable state AND all task requirements are met
- SMALL tasks: atomic + single commit
- LARGE tasks: atomic overall, composed of multiple commits (each commit leaves project workable)

EXECUTION MODEL:
- Epic runs build/lint/test automatically AFTER EACH COMMIT
- SMALL subtasks execute as a single commit
- LARGE subtasks are further decomposed into multiple commits
- Each commit MUST leave the codebase in a compilable, testable state
- Do NOT create trivially small subtasks (e.g., "add opening brace", "add closing brace")
- A subtask should represent a coherent, meaningful unit of work
"""

ATOMICITY_EXAMPLES = """
ATOMICITY CONSTRAINT (CRITICAL - READ CAREFULLY):

REMEMBER: Atomicity does NOT mean "single commit". It means the project is left in a workable
state with all task requirements met. LARGE tasks can span multiple commits.

For SMALL subtasks (single commit), mentally simulate:
1. All prior commits completed
2. Execute ONLY this commit
3. Run: please build && please lint && please test
4. If ANY would fail → restructure

For LARGE subtasks (multiple commits), verify:
1. The subtask CAN be decomposed into a sequence of commits
2. Each commit in the sequence leaves the project buildable
3. The final commit satisfies all subtask requirements

VIOLATIONS (these apply to FINAL executed commits, not intermediate decomposition):

❌ VIOLATION: Single commit that breaks the build
   - Commit: "Rename MDB_val to FDS_val in headers only"
   Problem: Usages still reference old name → build fails

✅ CORRECT: Atomic rename in one commit
   - Commit: "Rename MDB_val to FDS_val everywhere"

✅ ALSO CORRECT: Staged rename across commits (for LARGE tasks)
   - Commit 1: "Add FDS_val as alias for MDB_val"
   - Commit 2: "Update usages to FDS_val"
   - Commit 3: "Remove MDB_val alias"
   Each commit builds successfully.

❌ VIOLATION: Interface change before implementation in same commit sequence
   - Commit 1: "Add new parameter to function signature in header"
   - Commit 2: "Update function implementation"
   Problem: After commit 1, declaration/definition mismatch → build fails

✅ CORRECT: Change together in one commit
   - Commit: "Add new parameter to function (header + implementation)"

✅ ALSO CORRECT: Staged with default value (for LARGE tasks)
   - Commit 1: "Add new parameter with default value (header + impl)"
   - Commit 2: "Update callers to pass explicit value"
   - Commit 3: "Remove default value"
   Each commit builds successfully.

GOLDEN RULE: Every commit must leave the project in a buildable state.
LARGE tasks achieve this through careful commit sequencing, not by cramming everything into one commit.
"""

# Phase 3: Magnitude Analysis

MAGNITUDE_ANALYSIS = """Classify this task's magnitude as SMALL or LARGE.
{epic_context}

PROBLEM:
{problem_description}

REQUIREMENTS:
{requirements}

SOLUTION APPROACH:
{solution_approach}

CLASSIFICATION CRITERIA:

SMALL (all must be true):
- Single, focused commit
- Localized changes (few files)
- No complex coordination
- Low implementation risk

LARGE (any is true):
- Multiple logical commits needed
- Changes span multiple subsystems
- Complex coordination required
- High risk or uncertainty

IMPORTANT FOR SUBTASKS:
If this is a subtask of a larger task (indicated by being part of a decomposed problem),
consider whether it STILL needs further breakdown:
- A subtask can be LARGE if it involves multiple files/subsystems
- A subtask should be SMALL if it's truly a single focused change
- Do NOT assume subtasks are automatically SMALL - evaluate objectively

For LARGE tasks, suggest a subtask_count between 2-10 based on complexity.

RESPONSE FORMAT:
You MUST respond using the StructuredOutput tool with this JSON schema:
{{
  "magnitude": "SMALL" or "LARGE",
  "reason": "brief explanation",
  "subtask_count": <number 2-10, only if LARGE>
}}

Do NOT respond with natural language. Use the StructuredOutput tool immediately."""

# Phase 4: Decomposition (LARGE tasks)

DECOMPOSE_TASK = """Break down this LARGE task into subtasks.
{epic_context}
{atomicity_examples}
PROBLEM:
{problem_description}

REQUIREMENTS:
{requirements}

SOLUTION APPROACH:
{solution_approach}

TARGET SUBTASK COUNT: {subtask_count}

Create {subtask_count} subtasks that:
1. Are independently implementable
2. Together fully satisfy all requirements
3. Have clear boundaries and minimal overlap
4. Can each be completed in a single commit
5. Have EXPLICIT verification criteria that can be checked programmatically

SINGLE-COMMIT REQUIREMENT (CRITICAL):
Each subtask must represent ONE atomic operation. If a task description contains multiple
distinct actions, it must be split into separate subtasks.

❌ BAD (compound task - multiple distinct operations):
   "Add member declarations, convert implementations, and update call sites"
   This is 3 separate commits disguised as one task.

✅ GOOD (atomic tasks):
   1. "Add member function declarations to header"
   2. "Convert freestanding implementations to member functions"
   3. "Update call sites to use member functions"

Red flags that indicate a compound task needing split:
- Multiple action verbs joined by "and", "then", or commas
- Phrase "...and update all..." or "...then remove..."
- More than one file type being modified (headers AND implementations AND call sites)

TITLE STYLE (critical for narrow UI display):
- Keep titles under 50 characters
- Use action verbs: "Add", "Fix", "Implement", "Update", "Remove"
- Don't repeat context from the parent problem
- Bad: "Implement the caching layer for the database connection pooling system"
- Good: "Add connection pool cache"

IMPORTANT: Order subtasks so that earlier subtasks do NOT depend on later subtasks being completed.
For example, if task A enables strict error checking and task B fixes errors, task B must come BEFORE task A.

RESPONSE FORMAT:
SUBTASKS:
1. <description> | VERIFY: <how to verify this is complete - must be checkable by running a command or inspecting output>
2. <description> | VERIFY: <verification criteria>
...

Verification criteria examples:
- "Build passes with zero warnings"
- "All tests pass"
- "grep 'TODO' returns no results in src/"
- "lint returns exit code 0"

Each subtask must have verification criteria that does NOT depend on later subtasks."""

# Phase 5: Execution (SMALL tasks)

EXECUTE_ANALYZE = """Perform thorough analysis and document the detailed solution.

{context_section}

PROBLEM:
{problem_description}

REQUIREMENTS:
{requirements}

SOLUTION APPROACH:
{solution_approach}

Create a detailed implementation plan:
1. Exact files to create/modify
2. Specific changes in each file
3. Order of operations
4. Edge cases to handle
5. How each requirement will be satisfied

Be precise and actionable."""

EXECUTE_IMPLEMENT = """Implement the solution according to the plan.

IMPLEMENTATION PLAN:
{solution_document}

Execute the implementation:
1. Make all necessary code changes
2. Follow existing code conventions
3. Keep changes minimal and focused
4. Do not add unnecessary features or refactoring

After implementation, summarize what was done."""

EXECUTE_VERIFY_TASK = """Verify the implementation satisfies all task requirements.

REQUIREMENTS:
{requirements}

VERIFICATION CRITERIA:
{verification_criteria}

IMPLEMENTATION SUMMARY:
{implementation_summary}

STRICT VERIFICATION PROCESS:
1. For each requirement, provide SPECIFIC EVIDENCE it is satisfied
2. If verification criteria exist, check outputs or read files to verify
3. Do NOT assume work is complete - VERIFY by reading files or checking outputs
4. If you cannot verify a requirement with evidence, it is NOT satisfied

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The orchestrator will run build, lint, and test commands automatically AFTER this verification
- You should NOT run `please build`, `please lint`, `please test`, or similar commands
- Focus ONLY on verifying the task requirements through code inspection and file reading

Check each requirement:
1. Is it fully implemented? (cite specific code from files you read)
2. Does the implementation match the requirement exactly?
3. Are there any edge cases not handled?

RESPONSE FORMAT:
If all requirements are verified WITH EVIDENCE:
VERIFIED: All requirements satisfied
EVIDENCE:
- Requirement 1: <specific evidence>
- Requirement 2: <specific evidence>
...

If any requirements are not satisfied OR cannot be verified:
FAILED: <list of unsatisfied/unverified requirements and what's missing>

IMPORTANT: "I believe" or "should work" is NOT verification. Only concrete evidence counts."""

EXECUTE_FIX = """Fix the verification failures.

FAILURE DETAILS:
Read the failure output from: {failures_file}

PREVIOUS IMPLEMENTATION:
{implementation_summary}

Fix the issues:
1. Read the failure file to understand what went wrong
2. Address each failure specifically
3. Do not introduce new issues
4. Keep changes minimal

After fixing, summarize what was changed."""

EXECUTE_COMMIT_MESSAGE = """Generate a commit message for these changes.

PROBLEM:
{problem_description}

IMPLEMENTATION SUMMARY:
{implementation_summary}

Generate a commit message following conventional commit format:
- Start with type: feat, fix, refactor, docs, test, chore
- Brief subject line (max 72 chars)
- Optional body with more details if needed

RESPONSE FORMAT:
COMMIT_MESSAGE:
<the commit message>"""

# Re-planning prompt for when subtask verification fails
REPLAN_SUBTASKS = """A subtask has failed verification and cannot be completed as specified.

ORIGINAL PROBLEM:
{problem_description}

SOLUTION APPROACH:
Read the solution approach from: {solution_approach_file}

FAILED SUBTASK:
{failed_subtask_description}

FAILURE DETAILS:
Read the failure output from: {failure_reason_file}

COMPLETED SUBTASKS (keep these):
{completed_subtasks}

REMAINING SUBTASKS (may need adjustment):
{remaining_subtasks}

Based on the failure reason and your knowledge of the codebase from previous work, create a revised plan.

CRITICAL: You MUST output the REVISED_SUBTASKS section below. Do NOT use tools or investigate further - you have enough context from the failure reason and previous work. Output your response immediately.

REQUIRED RESPONSE FORMAT (output ONLY these two sections, nothing else):

ANALYSIS:
<1-3 sentences explaining why the failure occurred>

REVISED_SUBTASKS:
1. <description> | VERIFY: <verification criteria>
2. <description> | VERIFY: <verification criteria>
...

Rules:
- Output ONLY the ANALYSIS and REVISED_SUBTASKS sections - do not echo or repeat any input
- Only include subtasks that still need to be done
- Do NOT include already-completed subtasks
- You MUST output the REVISED_SUBTASKS section - the system will fail if you don't"""

# Parent verification after all subtasks complete
PARENT_VERIFY = """Verify that the parent task's original objectives have been met.

ORIGINAL PROBLEM:
{problem_description}

ORIGINAL REQUIREMENTS:
{requirements}

SOLUTION APPROACH:
Read the solution approach from: {solution_approach_file}

COMPLETED SUBTASKS:
{completed_subtasks}

VERIFICATION CRITERIA (if specified):
{verification_criteria}

Analyze whether ALL original requirements have been satisfied by the completed subtasks.
For each requirement, determine if it has been:
1. Fully satisfied (cite specific subtask that addressed it)
2. Partially satisfied (explain what's missing)
3. Not addressed (explain gap)

RESPONSE FORMAT:
If all requirements are satisfied:
RESULT: OBJECTIVES_MET
EVIDENCE:
- Requirement 1: <which subtask satisfied it>
- Requirement 2: <which subtask satisfied it>
...

If gaps exist but can be addressed with additional subtasks:
RESULT: GAPS_ADDRESSABLE
GAPS:
- <gap 1: what's missing and why>
ADDITIONAL_SUBTASKS:
1. <description> | VERIFY: <verification criteria>
2. <description> | VERIFY: <verification criteria>
...

If gaps exist that CANNOT be addressed (conflicting requirements, fundamental blocker):
RESULT: GAPS_UNADDRESSABLE
REASON: <explanation of why the parent task cannot be completed>

IMPORTANT:
- Only mark GAPS_UNADDRESSABLE if there is a fundamental blocker
- Prefer GAPS_ADDRESSABLE when additional work could resolve the issue
- Be specific about which requirements are not met"""

# Intent-based verification - runs in separate session to catch semantic drift
VERIFY_AGAINST_INTENT = """You are reviewing work done by another agent.

ORIGINAL USER INTENT (why this work was requested):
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
EVIDENCE:
- <how intent item 1 was fulfilled>
- <how intent item 2 was fulfilled>

If intent may not be fulfilled, you MUST provide actionable fix-up tasks:
INTENT_CONCERN: <specific concern about semantic drift>
EVIDENCE: <what in the implementation suggests drift>
FIX_SUBTASKS:
1. <description of fix needed> | VERIFY: <how to verify fix is complete>
2. <description of fix needed> | VERIFY: <how to verify fix is complete>

Each FIX_SUBTASK must be:
- Specific and actionable (not vague like "review code")
- Independently completable
- Verifiable with a concrete check (grep command, file inspection, etc.)

Example:
INTENT_CONCERN: Documentation comments still reference old function names
EVIDENCE: fds.h contains ~40 comments referencing fds_db_create() instead of db_create()
FIX_SUBTASKS:
1. Update documentation comments in fds.h to use new namespace-qualified names | VERIFY: grep "fds_db_create" src/fds.h returns no matches
2. Update documentation comments in cursor.cpp and txn.cpp | VERIFY: grep "fds_cursor_open" src/cursor.cpp src/txn.cpp returns no matches
"""

# Removal-specific verification prompt
VERIFY_REMOVAL = """This task involved removing functionality.

User stated these should NOT exist after completion:
{should_not_exist}

WHAT WAS IMPLEMENTED:
{implementation_summary}

KEY CHANGES (from git diff):
{diff_summary}

Check the implementation:
1. For each "should not exist" item, is it actually gone?
2. Check for renamed/relocated versions of the same content
3. Check for "replacement" code that serves the same purpose

A removal task FAILS if the FUNCTIONALITY still exists, even under a different name.

RESPONSE FORMAT:
If removal is complete:
REMOVAL_VERIFIED: All specified items have been removed.
EVIDENCE:
- <item 1>: removed from <location>
- <item 2>: removed from <location>

If removal is incomplete:
REMOVAL_INCOMPLETE: <what still exists>
EVIDENCE: <where the content/functionality was found>
FORM: <whether it was renamed, relocated, or replaced>
"""

# Subtask context template

SUBTASK_CONTEXT = """PARENT CONTEXT:
Original problem: {parent_problem}
Research summary: {parent_research}

PARENT INTENT (why this work matters):
{parent_why}

WHAT WOULD BE WRONG (avoid these anti-patterns):
{parent_anti_patterns}

WHAT WOULD MEAN FAILURE (even if code compiles):
{parent_negative_cases}

YOUR SUBTASK:
{subtask_description}

SIBLING TASKS (for context, not your responsibility):
{sibling_tasks}

---

"""


EXECUTE_FEASIBILITY_CHECK = """Based on your analysis, determine if this subtask
can be completed while maintaining a compilable codebase.

SUBTASK:
{problem_description}

YOUR ANALYSIS:
{solution_document}

SIBLING SUBTASKS (for context):
{sibling_tasks}

FEASIBILITY CRITERIA:
1. Can ALL changes be made in a single commit?
2. Will the codebase compile after these changes?
3. Are there dependencies on later subtasks that would break compilation?

RESPONSE FORMAT:

If the subtask CAN be completed independently:
FEASIBILITY: YES
PROCEED: <brief confirmation>

If the subtask CANNOT be completed independently:
FEASIBILITY: NO
BLOCKER: <specific reason why compilation would fail>
DEPENDENCY: <which later subtask this depends on, if applicable>
RECOMMENDATION: <how the parent task should restructure>

Examples of infeasible subtasks:
- "Wrap headers in namespace X" when implementations aren't wrapped until later
- "Rename type A to B in declarations" when usages updated in separate subtask
- "Add parameter to function signature" when implementation updated separately
"""


def format_requirements(requirements: list[str]) -> str:
    """Format requirements list for prompts."""
    return "\n".join(f"- {r}" for r in requirements)


def format_siblings(descriptions: list[str]) -> str:
    """Format sibling task descriptions."""
    if not descriptions:
        return "(none)"
    return "\n".join(f"- {d}" for d in descriptions)


def build_context_section(
    parent_problem: str,
    parent_research: str,
    subtask_description: str,
    sibling_descriptions: list[str],
    parent_why: str = "",
    parent_anti_patterns: str = "",
    parent_negative_cases: str = "",
) -> str:
    """Build context section for subtask prompts."""
    if not parent_problem:
        return ""
    return SUBTASK_CONTEXT.format(
        parent_problem=parent_problem,
        parent_research=parent_research,
        parent_why=parent_why or "(not specified)",
        parent_anti_patterns=parent_anti_patterns or "(not specified)",
        parent_negative_cases=parent_negative_cases or "(not specified)",
        subtask_description=subtask_description,
        sibling_tasks=format_siblings(sibling_descriptions),
    )
