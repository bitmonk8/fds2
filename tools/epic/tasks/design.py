"""DesignTask: Synthesize findings into approach."""

from __future__ import annotations

from typing import Any

from ..constants import format_design_as_document, get_design_output_format
from ..documents import DocumentType
from .discovery_base import DiscoveryTask


class DesignTask(DiscoveryTask):
    """Synthesize findings into actionable approach.

    Reviews requirements and visible findings documents to create
    a design document. Produces NEW_DESIGN.md with approach and
    rationale.

    DESIGN tasks have NO tools - they reason purely over the provided
    context (requirements + findings from EXPLORE/RESEARCH tasks).
    """

    execute_model = "opus"
    verification_model = "opus"
    document_type = DocumentType.NEW_DESIGN
    task_verb = "Designing"
    document_title = "Design"
    structure_markers = ("## Approach", "# Design")

    # NO tools - pure reasoning over provided requirements and findings
    # DESIGN tasks must not read source code; that's EXPLORE's job
    execute_allowed_tools: list[str] = []
    # Verification uses no tools (inherited default)

    def _get_output_format(self) -> dict[str, Any]:
        """Get JSON schema for design structured output."""
        return get_design_output_format()

    def _format_structured_output(self, result: dict[str, Any]) -> str:
        """Format structured design output into document content."""
        return format_design_as_document(result)

    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for design session."""
        # Use slightly different label for design context
        docs_section = ""
        if visible_docs:
            docs_section = "\n\nVISIBLE FINDINGS AND DESIGNS (from ancestor tasks):\n"
            for doc_name, doc_content in visible_docs.items():
                docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"

        requirements_section = self._format_requirements(requirements)

        return f"""Create a design document that synthesizes findings into an actionable approach.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

Your job is to:
1. Consider the findings and context from exploration/research
2. Evaluate alternative approaches
3. Choose an approach with clear rationale
4. Document the design with enough detail to derive implementation tasks
5. Identify risks, trade-offs, and key decisions

IMPORTANT:
- Be explicit about why you chose this approach over alternatives
- Document trade-offs and limitations
- The design must be concrete enough to guide implementation
- If findings suggest the task is not feasible, state that clearly

OUTPUT FORMAT (JSON):
Your response must be a JSON object with these fields:
- approach: high-level approach and strategy
- rationale: why this approach was chosen, alternatives considered, trade-offs
- tasks: implementation tasks this design requires (optional)
- risks: potential risks or concerns (optional)

Begin design now."""

    def _build_verification_prompt(self, output: str) -> str:
        """Build prompt for verifying design."""
        requirements = self.get_requirements()

        return f"""Review this design for soundness and completeness.

TASK:
{self.task.description}

REQUIREMENTS:
{requirements}

DESIGN:
{output}

VERIFICATION CRITERIA:
1. Does the approach address all requirements?
2. Is the rationale clear and well-reasoned?
3. Are alternatives and trade-offs documented?
4. Is the design concrete enough to guide implementation?
5. Are risks identified?"""
