"""DesignTask: Synthesize findings into approach."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .base import BaseTask, TaskExecutionResult
from ..state import TaskStatus
from ..documents import DocumentType, write_document, delete_document
from ..model_config import resolve_model


class DesignTask(BaseTask):
    """Synthesize findings into actionable approach.

    Reviews requirements and visible findings documents to create
    a design document. Produces NEW_DESIGN.md with approach and
    rationale.
    """

    async def execute(self) -> TaskExecutionResult:
        """Execute design synthesis.

        Returns TaskExecutionResult with:
        - success: True if design completed
        - status: COMPLETED or FAILED
        - findings_produced: True (always produces NEW_DESIGN.md)
        - error_message: Error description if failed
        """
        try:
            self.emitter.activity_update(f"Designing: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Build prompt for design
            prompt = self._build_design_prompt(requirements, visible_docs)

            # Execute design session
            response = await self.claude_client.invoke(prompt, continue_session=False, model=resolve_model("opus"))
            self.track_tokens(response)

            # Write NEW_DESIGN.md first (before verification)
            design_content = self._format_design(response.result)
            write_document(
                self.project_root,
                self.task,
                DocumentType.NEW_DESIGN,
                design_content
            )

            # Verify design is sound and addresses requirements
            verify_success, verify_error = await self.verify()
            if not verify_success:
                # Delete incomplete design
                delete_document(self.project_root, self.task, DocumentType.NEW_DESIGN)
                return TaskExecutionResult(
                    success=False,
                    status=TaskStatus.NEEDS_REPLAN,
                    findings_produced=False,
                    error_message=verify_error,
                )

            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                findings_produced=True,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Design failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                findings_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, Optional[str]]:
        """Verify design is sound and addresses requirements.

        Returns (success, error_message).
        """
        try:
            self.emitter.activity_update("Verifying design...")

            # Read the design that was produced
            from ..documents import read_document
            design = read_document(
                self.project_root,
                self.task,
                DocumentType.NEW_DESIGN
            )

            if not design:
                return False, "No design document produced"

            # Build verification prompt
            verification_prompt = self._build_verification_prompt(design)

            # Ask agent to review design (fresh session for objective evaluation)
            response = await self.claude_client.invoke(
                verification_prompt,
                continue_session=False,
                model=resolve_model("opus")
            )
            self.track_tokens(response)

            # Check response for approval
            result = response.result.upper()
            if "DESIGN_VERIFIED" in result or "VERIFIED" in result:
                return True, None
            else:
                # Extract concern from response
                concern = response.result.strip()
                return False, f"Design has issues: {concern}"

        except Exception as e:
            return False, f"Verification failed: {e}"

    def _build_design_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for design session."""
        # Format visible documents
        docs_section = ""
        if visible_docs:
            docs_section = "\n\nVISIBLE FINDINGS AND DESIGNS (from ancestor tasks):\n"
            for doc_name, doc_content in visible_docs.items():
                docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"

        requirements_section = ""
        if requirements:
            requirements_section = f"\n\nREQUIREMENTS:\n{requirements}\n"

        prompt = f"""Create a design document that synthesizes findings into an actionable approach.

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

        return prompt

    def _build_verification_prompt(self, design: str) -> str:
        """Build prompt for verifying design."""
        requirements = self.get_requirements()

        prompt = f"""Review this design for soundness and completeness.

TASK:
{self.task.description}

REQUIREMENTS:
{requirements}

DESIGN:
{design}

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
        return prompt

    def _format_design(self, raw_design: str) -> str:
        """Format design into NEW_DESIGN.md structure."""
        # If design already has proper structure, use as-is
        if "## Approach" in raw_design or "# Design" in raw_design:
            return raw_design

        # Otherwise, wrap in template
        return f"""# Design: {self.task.description}

{raw_design}
"""
