"""ResearchTask: External information gathering via Perplexity."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .base import BaseTask, TaskExecutionResult
from ..state import TaskStatus
from ..documents import DocumentType, write_document, delete_document
from ..model_config import resolve_model


class ResearchTask(BaseTask):
    """Gather external information via Perplexity MCP.

    Uses Perplexity to research third-party libraries, best practices,
    platform-specific issues, or other external knowledge needed for
    the task. Produces NEW_FINDINGS.md with research results.
    """

    async def execute(self) -> TaskExecutionResult:
        """Execute external research.

        Returns TaskExecutionResult with:
        - success: True if research completed
        - status: COMPLETED or FAILED
        - findings_produced: True (always produces NEW_FINDINGS.md)
        - error_message: Error description if failed
        """
        try:
            self.emitter.activity_update(f"Researching: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Build prompt for research
            prompt = self._build_research_prompt(requirements, visible_docs)

            # Execute research session
            response = await self.claude_client.invoke(prompt, continue_session=False, model=resolve_model("haiku"))
            self.track_tokens(response)

            # Write NEW_FINDINGS.md first (before verification)
            findings_content = self._format_findings(response.result)
            write_document(
                self.project_root,
                self.task,
                DocumentType.NEW_FINDINGS,
                findings_content
            )

            # Verify findings are relevant and sufficient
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
            self.emitter.log_message("ERROR", f"Research failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                findings_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, Optional[str]]:
        """Verify research findings are relevant and sufficient.

        Returns (success, error_message).
        """
        try:
            self.emitter.activity_update("Verifying research findings...")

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
                model=resolve_model("haiku")
            )
            self.track_tokens(response)

            # Check response for approval
            result = response.result.upper()
            if "FINDINGS_VERIFIED" in result or "VERIFIED" in result:
                return True, None
            else:
                # Extract concern from response
                concern = response.result.strip()
                return False, f"Findings incomplete or not relevant: {concern}"

        except Exception as e:
            return False, f"Verification failed: {e}"

    def _build_research_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for research session."""
        # Format visible documents
        docs_section = ""
        if visible_docs:
            docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
            for doc_name, doc_content in visible_docs.items():
                docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"

        requirements_section = ""
        if requirements:
            requirements_section = f"\n\nREQUIREMENTS:\n{requirements}\n"

        prompt = f"""Conduct external research to gather information needed for this task.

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

        return prompt

    def _build_verification_prompt(self, findings: str) -> str:
        """Build prompt for verifying findings."""
        prompt = f"""Review these research findings for relevance and sufficiency.

TASK:
{self.task.description}

FINDINGS:
{findings}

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
