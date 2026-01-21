"""ExploreTask: Codebase investigation via Claude Code tools."""

from __future__ import annotations

from .discovery_base import DiscoveryTask
from ..documents import DocumentType


class ExploreTask(DiscoveryTask):
    """Explore codebase to gather context and understanding.

    Uses Claude Code tools to investigate existing code structure,
    patterns, and constraints. Produces NEW_FINDINGS.md with
    structured findings.
    """

    execute_model = "sonnet"
    verify_model = "sonnet"
    document_type = DocumentType.NEW_FINDINGS
    task_verb = "Exploring"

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

IMPORTANT:
- Focus on what's relevant to the task requirements
- Stop when you have sufficient context (don't over-explore)
- Produce structured findings, not stream-of-consciousness notes
- If you discover something that invalidates the current plan, note it clearly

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
If findings are sufficient and useful:
FINDINGS_VERIFIED: Findings are complete and useful.
DETAILS: <brief confirmation of what was covered>

If findings are insufficient or not useful:
FINDINGS_INSUFFICIENT: <specific gap or issue>
NEEDED: <what additional information is required>
"""

    def _format_output(self, raw_output: str) -> str:
        """Format findings into NEW_FINDINGS.md structure."""
        # If findings already have proper structure, use as-is
        if "## Summary" in raw_output or "# Findings" in raw_output:
            return raw_output

        # Otherwise, wrap in template
        return f"""# Findings: {self.task.description}

{raw_output}
"""
