"""DesignTask: Synthesize findings into approach."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, Field

from ..documents import DocumentType
from ..prompts import TASK_ROLES
from ..schemas import get_output_format
from .discovery_base import DiscoveryTask

# --- Schemas (single-use, co-located) ---


class DesignOutput(BaseModel):
    """Output from Design tasks."""

    approach: str = Field(description="High-level approach and strategy")
    rationale: str = Field(description="Why this approach was chosen")
    risks: str | None = Field(default=None, description="Potential risks")

    def format_as_document(self) -> str:
        parts = [f"## Approach\n{self.approach}", f"\n## Rationale\n{self.rationale}"]
        if self.risks:
            parts.append(f"\n## Risks\n{self.risks}")
        return "\n".join(parts)


class DesignTask(DiscoveryTask):
    """Synthesize findings into actionable approach.

    Reviews requirements and visible findings documents to create
    a design document. Produces NEW_DESIGN.md with approach and
    rationale.

    DESIGN tasks have NO tools - they reason purely over the provided
    context (requirements + findings from EXPLORE/RESEARCH tasks).
    """

    PHASES: ClassVar[list[str]] = ["Designing", "Verifying"]

    execute_model = "opus"
    verification_model = "opus"
    document_type = DocumentType.NEW_DESIGN
    task_verb = "Designing"
    document_title = "Design"
    structure_markers = ("## Approach", "# Design")

    @property
    def allowed_tools(self) -> list[str]:
        """No tools - pure reasoning over provided requirements and findings."""
        return []

    def _get_output_format(self) -> dict[str, Any]:
        """Get JSON schema for design structured output."""
        return get_output_format(DesignOutput)

    def _get_output_type(self) -> str:
        """Get output type string for structured output event."""
        return "design"

    def _format_structured_output(self, result: dict[str, Any]) -> str:
        """Format structured design output into document content."""
        design = DesignOutput.model_validate(result)
        return design.format_as_document()

    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for design session."""
        # Use slightly different label for design context
        docs_section = ""
        if visible_docs:
            docs_section = "\n\nVISIBLE FINDINGS AND DESIGNS (from ancestor tasks):\n"
            for doc_name, doc_content in visible_docs.items():
                docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"

        requirements_section = self._format_requirements(requirements)

        return f"""You are executing a **DESIGN** task.
{TASK_ROLES}

Create a design document that synthesizes findings into an actionable approach.

## YOUR ROLE: DESIGNER

You are the Designer. Your responsibility is to describe THE SOLUTION:
- WHAT the solution is (architecture, components, interfaces)
- HOW it works technically (data flows, algorithms, patterns)
- WHY this approach over alternatives (trade-offs, rationale)
- RISKS and mitigations

NOT your responsibility (the Planner handles this):
- Task breakdowns and work decomposition
- Ordering and sequencing of work
- Phase definitions or numbered steps
- Checkboxes or action items

The Planner will read your design and determine the work breakdown.
Your job is to describe the destination, not the journey.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

Your job is to:
1. Consider the findings and context from exploration/research
2. Evaluate alternative approaches
3. Choose an approach with clear rationale
4. Document the technical approach with enough detail that the solution is clear
5. Identify risks, trade-offs, and key decisions

IMPORTANT:
- Be explicit about why you chose this approach over alternatives
- Document trade-offs and limitations
- The design must be concrete enough to guide implementation
- If findings suggest the task is not feasible, state that clearly
- Do NOT include task lists, checkboxes, phase numbering, or implementation steps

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
6. Design must NOT contain task lists, checkboxes, or phase/step numbering (that is the Planner's responsibility)"""
