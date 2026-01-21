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


def format_requirements(requirements: list[str]) -> str:
    """Format requirements list for prompts."""
    return "\n".join(f"- {r}" for r in requirements)
