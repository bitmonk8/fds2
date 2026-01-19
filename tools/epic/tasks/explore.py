"""ExploreTask: Codebase investigation via Claude Code tools."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .base import BaseTask, TaskExecutionResult
from ..state import TaskStatus
from ..documents import DocumentType, write_document, delete_document
from ..model_config import resolve_model


class ExploreTask(BaseTask):
    """Explore codebase to gather context and understanding.

    Uses Claude Code tools to investigate existing code structure,
    patterns, and constraints. Produces NEW_FINDINGS.md with
    structured findings.
    """

    async def execute(self) -> TaskExecutionResult:
        """Execute exploration of codebase.

        Returns TaskExecutionResult with:
        - success: True if exploration completed
        - status: COMPLETED or FAILED
        - findings_produced: True (always produces NEW_FINDINGS.md)
        - error_message: Error description if failed
        """
        try:
            self.emitter.activity_update(f"Exploring: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Build prompt for exploration
            prompt = self._build_exploration_prompt(requirements, visible_docs)

            # Execute exploration session
            response = await self.claude_client.invoke(prompt, continue_session=False, model=resolve_model("sonnet"))
            self.track_tokens(response)

            # Write NEW_FINDINGS.md first (before verification)
            findings_content = self._format_findings(response.result)
            write_document(
                self.project_root,
                self.task,
                DocumentType.NEW_FINDINGS,
                findings_content
            )

            # Verify findings are useful and complete
            verify_success, verify_error = await self.verify()
            if not verify_success:
                # Delete incomplete findings
                delete_document(self.project_root, self.task, DocumentType.NEW_FINDINGS)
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
            self.emitter.log_message("ERROR", f"Exploration failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                findings_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, Optional[str]]:
        """Verify exploration findings are useful and complete.

        Returns (success, error_message).
        """
        try:
            self.emitter.activity_update("Verifying exploration findings...")

            # Read the findings that were produced
            from ..documents import read_document
            findings = read_document(
                self.project_root,
                self.task,
                DocumentType.NEW_FINDINGS
            )

            if not findings:
                return False, "No findings document produced"

            # Build verification prompt
            verification_prompt = self._build_verification_prompt(findings)

            # Ask agent to review findings (fresh session for objective evaluation)
            response = await self.claude_client.invoke(
                verification_prompt,
                continue_session=False,
                model=resolve_model("sonnet")
            )
            self.track_tokens(response)

            # Check response for approval
            result = response.result.upper()
            if "FINDINGS_VERIFIED" in result or "VERIFIED" in result:
                return True, None
            else:
                # Extract concern from response
                concern = response.result.strip()
                return False, f"Findings incomplete or not useful: {concern}"

        except Exception as e:
            return False, f"Verification failed: {e}"

    def _build_exploration_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for exploration session."""
        # Format visible documents
        docs_section = ""
        if visible_docs:
            docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
            for doc_name, doc_content in visible_docs.items():
                docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"

        requirements_section = ""
        if requirements:
            requirements_section = f"\n\nREQUIREMENTS:\n{requirements}\n"

        prompt = f"""Explore the codebase to gather information needed for this task.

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

        return prompt

    def _build_verification_prompt(self, findings: str) -> str:
        """Build prompt for verifying findings."""
        prompt = f"""Review these exploration findings for completeness and usefulness.

TASK:
{self.task.description}

FINDINGS:
{findings}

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
        return prompt

    def _format_findings(self, raw_findings: str) -> str:
        """Format findings into NEW_FINDINGS.md structure."""
        # If findings already have proper structure, use as-is
        if "## Summary" in raw_findings or "# Findings" in raw_findings:
            return raw_findings

        # Otherwise, wrap in template
        return f"""# Findings: {self.task.description}

{raw_findings}
"""
