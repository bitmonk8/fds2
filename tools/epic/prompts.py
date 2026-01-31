"""Shared prompt templates for epic orchestration.

Only contains prompts used across multiple modules. Single-use prompts
are co-located with their usage (e.g., in interactive.py, setup.py, tasks/plan.py).
"""

# Task role definitions - shared across all task types to prevent role confusion
TASK_ROLES = """
## Task Types and Responsibilities

**GROUP** - Organizational container only. Provides structure to the plan. Never executes.

**RESEARCH** - Gather information from the codebase and/or external sources.
Has access to codebase tools (Read, Glob, Grep) and web tools (WebSearch, Perplexity).
Uses discovery_scope field to define what to investigate. Produces FINDINGS.md.
Report findings as observations, not recommendations.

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
