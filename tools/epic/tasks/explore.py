"""ExploreTask: Codebase investigation via Claude Code tools."""

from __future__ import annotations

from ..documents import DocumentType
from .discovery_base import DiscoveryTask


class ExploreTask(DiscoveryTask):
    """Explore codebase to gather context and understanding.

    Uses Claude Code tools to investigate existing code structure,
    patterns, and constraints. Produces NEW_FINDINGS.md with
    structured findings.
    """

    execute_model = "sonnet"
    verification_model = "sonnet"
    document_type = DocumentType.NEW_FINDINGS
    task_verb = "Exploring"
    document_title = "Findings"
    structure_markers = ("## Summary", "# Findings")

    # Read-only tools for codebase exploration - no editing allowed
    execute_allowed_tools = ["Read", "Glob", "Grep", "LSP", "Task"]
    # Verification uses no tools (inherited default)

    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for exploration session."""
        docs_section = self._format_visible_docs(visible_docs)
        requirements_section = self._format_requirements(requirements)

        return f"""Explore the codebase to gather information needed for this task.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

Your job is to:
1. Explore the existing codebase structure
2. Identify relevant files and modules
3. Understand existing patterns and conventions
4. Note any dependencies or constraints
5. Identify potential risks or concerns

AVAILABLE TOOLS:
- Read, Glob, Grep: File reading and searching
- LSP: Language server for code navigation
- Task: Delegate sub-explorations

IMPORTANT:
- Focus on what's relevant to the task requirements
- Stop when you have sufficient context (don't over-explore)
- Produce structured findings, not stream-of-consciousness notes
- If you discover something that invalidates the current plan, note it clearly
- Preceding discovery task output is shown in VISIBLE CONTEXT above - reference it as needed

After exploration, provide your findings in this format:

FINDINGS:
## Summary
<1-2 sentence summary of key findings>

## Details
<structured findings from investigation>

## Implications
<how these findings affect the plan or implementation>

Begin exploration now."""

    def _build_verification_prompt(self, output: str) -> str:
        """Build prompt for verifying findings."""
        return f"""Review these exploration findings for completeness and usefulness.

TASK:
{self.task.description}

FINDINGS:
{output}

VERIFICATION CRITERIA:
1. Are the findings specific and actionable?
2. Is there sufficient context to inform design/implementation?
3. Are risks and constraints identified?
4. Are patterns and conventions documented?

RESPONSE FORMAT:
Return a JSON object with:
- "verdict": "VERIFIED" if findings are sufficient and useful, "FAILED" otherwise
- "reason": Brief explanation of why the findings pass or fail verification
- "details": (optional) What was covered, or what additional information is required
"""
