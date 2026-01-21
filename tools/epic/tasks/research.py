"""ResearchTask: External information gathering via Perplexity."""

from __future__ import annotations

from .discovery_base import DiscoveryTask
from ..documents import DocumentType


class ResearchTask(DiscoveryTask):
    """Gather external information via Perplexity MCP.

    Uses Perplexity to research third-party libraries, best practices,
    platform-specific issues, or other external knowledge needed for
    the task. Produces NEW_FINDINGS.md with research results.
    """

    execute_model = "haiku"
    verify_model = "haiku"
    document_type = DocumentType.NEW_FINDINGS
    task_verb = "Researching"

    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for research session."""
        docs_section = self._format_visible_docs(visible_docs)
        requirements_section = self._format_requirements(requirements)

        return f"""Conduct external research to gather information needed for this task.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

Your job is to:
1. Use the Perplexity MCP tool to research relevant information
2. Focus on authoritative sources and best practices
3. Gather version-specific information where relevant
4. Identify potential pitfalls or gotchas
5. Document alternatives and trade-offs

IMPORTANT:
- Formulate specific queries (not vague "tell me about X")
- Focus on information relevant to the task requirements
- Stop when you have sufficient information
- If research reveals the task is not feasible, document why

After research, provide your findings in this format:

FINDINGS:
## Summary
<1-2 sentence summary of key findings>

## Details
<structured research findings with sources>

## Implications
<how these findings affect the plan or implementation>

Begin research now."""

    def _build_verification_prompt(self, output: str) -> str:
        """Build prompt for verifying findings."""
        return f"""Review these research findings for relevance and sufficiency.

TASK:
{self.task.description}

FINDINGS:
{output}

VERIFICATION CRITERIA:
1. Are the findings relevant to the task?
2. Is information from authoritative sources?
3. Are version-specific details captured where needed?
4. Are alternatives and trade-offs documented?

RESPONSE FORMAT:
If findings are sufficient and relevant:
FINDINGS_VERIFIED: Findings are relevant and sufficient.
DETAILS: <brief confirmation of what was covered>

If findings are insufficient or not relevant:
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
