"""Prompt templates for each phase of epic orchestration."""

# Phase 1: Requirements Gathering

REQUIREMENTS_INITIAL = """You are helping gather requirements for a software task.

USER'S PROBLEM DESCRIPTION:
{problem_description}

Your job is to:
1. Understand what the user wants to accomplish
2. Identify any ambiguities or missing information
3. Either ask a clarifying question OR confirm the requirements

RESPONSE FORMAT:
If you need clarification, respond with EXACTLY this format:
QUESTION: <your single clarifying question>

If requirements are clear and complete, respond with EXACTLY this format:
APPROVED
REQUIREMENTS:
- <requirement 1>
- <requirement 2>
...

Be thorough but concise. Focus on functional requirements that can be verified."""

REQUIREMENTS_FOLLOWUP = """The user responded to your question:

USER'S RESPONSE:
{user_response}

Continue gathering requirements. Either ask another clarifying question or approve the requirements.

RESPONSE FORMAT:
If you need more clarification, respond with EXACTLY this format:
QUESTION: <your single clarifying question>

If requirements are now clear and complete, respond with EXACTLY this format:
APPROVED
REQUIREMENTS:
- <requirement 1>
- <requirement 2>
..."""

# Phase 2: Research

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

# Phase 3: Magnitude Analysis

MAGNITUDE_ANALYSIS = """Analyze the magnitude of this task.

PROBLEM:
{problem_description}

REQUIREMENTS:
{requirements}

SOLUTION APPROACH:
{solution_approach}

Classify this task as SMALL or LARGE:

SMALL criteria (all must be true):
- Can be completed in a single, focused commit
- Changes are localized (few files affected)
- No complex coordination between components
- Straightforward implementation with low risk

LARGE criteria (any is true):
- Requires multiple logical commits
- Changes span multiple subsystems
- Complex coordination needed
- High implementation risk or uncertainty

RESPONSE FORMAT:
Respond with EXACTLY one of these two formats:

MAGNITUDE: SMALL
REASON: <brief explanation>

OR

MAGNITUDE: LARGE
REASON: <brief explanation>
SUBTASK_COUNT: <number between 2-10>"""

# Phase 4: Decomposition (LARGE tasks)

DECOMPOSE_TASK = """Break down this LARGE task into subtasks.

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

RESPONSE FORMAT:
SUBTASKS:
1. <concise description of subtask 1>
2. <concise description of subtask 2>
...

Each subtask description should be self-contained enough to implement without referring back to other subtasks."""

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

IMPLEMENTATION SUMMARY:
{implementation_summary}

Check each requirement:
1. Is it fully implemented?
2. Does the implementation match the requirement?
3. Are there any edge cases not handled?

RESPONSE FORMAT:
If all requirements are satisfied:
VERIFIED: All requirements satisfied

If any requirements are not satisfied:
FAILED: <list of unsatisfied requirements and what's missing>"""

EXECUTE_FIX = """Fix the verification failures.

FAILURES:
{failures}

PREVIOUS IMPLEMENTATION:
{implementation_summary}

Fix the issues:
1. Address each failure specifically
2. Do not introduce new issues
3. Keep changes minimal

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

# Subtask context template

SUBTASK_CONTEXT = """PARENT CONTEXT:
Original problem: {parent_problem}
Research summary: {parent_research}

YOUR SUBTASK:
{subtask_description}

SIBLING TASKS (for context, not your responsibility):
{sibling_tasks}

---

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
) -> str:
    """Build context section for subtask prompts."""
    if not parent_problem:
        return ""
    return SUBTASK_CONTEXT.format(
        parent_problem=parent_problem,
        parent_research=parent_research,
        subtask_description=subtask_description,
        sibling_tasks=format_siblings(sibling_descriptions),
    )
