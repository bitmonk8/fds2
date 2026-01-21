"""DesignTask: Synthesize findings into approach."""

from __future__ import annotations

from .discovery_base import DiscoveryTask
from ..documents import DocumentType


class DesignTask(DiscoveryTask):
    """Synthesize findings into actionable approach.

    Reviews requirements and visible findings documents to create
    a design document. Produces NEW_DESIGN.md with approach and
    rationale.
    """

    execute_model = "opus"
    verify_model = "opus"
    document_type = DocumentType.NEW_DESIGN
    task_verb = "Designing"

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

Provide your design in this format:

DESIGN:
## Approach
<high-level approach and strategy>

## Rationale
<why this approach was chosen, alternatives considered, trade-offs>

## Tasks
<implementation tasks this design requires - if applicable>

## Risks
<potential risks or concerns>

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
5. Are risks identified?

RESPONSE FORMAT:
If design is sound and complete:
DESIGN_VERIFIED: Design addresses requirements and is actionable.
DETAILS: <brief confirmation>

If design has issues:
DESIGN_ISSUES: <specific problem>
NEEDED: <what needs to be addressed>
"""

    def _format_output(self, raw_output: str) -> str:
        """Format design into NEW_DESIGN.md structure."""
        # If design already has proper structure, use as-is
        if "## Approach" in raw_output or "# Design" in raw_output:
            return raw_output

        # Otherwise, wrap in template
        return f"""# Design: {self.task.description}

{raw_output}
"""
