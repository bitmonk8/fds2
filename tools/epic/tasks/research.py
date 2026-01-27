"""ResearchTask: External information gathering via Perplexity."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..documents import DocumentType, read_document, write_document
from ..prompts import TASK_ROLES
from ..schemas import get_output_format
from .discovery_base import DiscoveryTask

# --- Schemas (single-use, co-located) ---


class ResearchVerificationResult(BaseModel):
    """Verification result for research tasks with review notes.

    Research verification can identify contradictions between findings and
    requirements. These are NOT failures - they are valuable metadata for
    the planner to react appropriately.
    """

    status: Literal["pass", "insufficient", "has_review_notes"] = Field(
        description="pass=good, insufficient=failed, has_review_notes=good with caveats"
    )
    review_notes: list[str] = Field(
        default_factory=list,
        description="Contradictions, caveats, or concerns found during verification",
    )
    message: str | None = Field(default=None, description="Explanation for insufficient status")

    def is_success(self) -> bool:
        """Check if verification passed (pass or has_review_notes are both success)."""
        return self.status in ("pass", "has_review_notes")

    def get_message(self) -> str | None:
        """Get error message for insufficient status."""
        return self.message


class ResearchTask(DiscoveryTask):
    """Gather external information via web research tools.

    Uses Perplexity, WebSearch, and WebFetch to research third-party
    libraries, best practices, platform-specific issues, or other
    external knowledge needed for the task. Produces NEW_FINDINGS.md
    with research results.

    Can also read preceding discovery task output for context.
    """

    PHASES: ClassVar[list[str]] = ["Researching", "Verifying"]

    execute_model = "haiku"
    verification_model = "haiku"
    document_type = DocumentType.NEW_FINDINGS
    task_verb = "Researching"
    document_title = "Findings"
    structure_markers = ("## Summary", "# Findings")

    @property
    def allowed_tools(self) -> list[str]:
        """Web research tools only - no codebase access."""
        return [
            "MCPSearch",  # Required to load MCP tools before use
            "mcp__perplexity-ask__perplexity_ask",
            "WebSearch",
            "WebFetch",
        ]

    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for research session."""
        docs_section = self._format_visible_docs(visible_docs)
        requirements_section = self._format_requirements(requirements)

        return f"""You are executing a **RESEARCH** task.
{TASK_ROLES}

Conduct external research to gather information needed for this task.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

Your job is to:
1. Use Perplexity MCP, WebSearch, or WebFetch to research relevant information
2. Focus on authoritative sources and best practices
3. Gather version-specific information where relevant
4. Identify potential pitfalls or gotchas
5. Document alternatives and trade-offs

TOOL USAGE:
1. FIRST, use MCPSearch to load the Perplexity tool:
   - Call MCPSearch with query: "select:mcp__perplexity-ask__perplexity_ask"
   - This loads the tool so you can use it
2. THEN use mcp__perplexity-ask__perplexity_ask for research queries
3. Use WebSearch as fallback if Perplexity fails or is unavailable
4. Use WebFetch to retrieve specific pages found via search

If Perplexity fails with an error, proceed with WebSearch rather than stopping.

IMPORTANT:
- Formulate specific queries (not vague "tell me about X")
- Focus on information relevant to the task requirements
- Stop when you have sufficient information
- If research reveals the task is not feasible, document why
- Preceding discovery task output is shown in VISIBLE CONTEXT above - reference it as needed
- Report facts and documentation only. Do NOT make implementation recommendations.

Begin research now."""

    async def verify(self) -> tuple[bool, str | None]:
        """Verify findings, appending review notes if contradictions found.

        Overrides base verify() to use ResearchVerificationResult schema,
        which allows research to succeed while noting contradictions between
        findings and requirements.

        Returns (success, error_message).
        """
        try:
            self.emitter.activity_update(f"Verifying {self.task_verb.lower()} output...")

            # Read the output that was produced
            output = read_document(self.project_root, self.state, self.task, self.document_type)

            if not output:
                return False, f"No {self.document_type} document produced"

            # Build verification prompt
            verification_prompt = self._build_verification_prompt(output)

            # Ask agent to review with ResearchVerificationResult schema
            # Verification uses no tools - pure reasoning over provided output
            async with self.agent_factory.create_agent(
                model=self.verification_model,
                output_format=get_output_format(ResearchVerificationResult),
                allowed_tools=[],
            ) as agent:
                result = await agent.query(verification_prompt)

            # Parse structured verification result
            verification = ResearchVerificationResult.model_validate(result)

            if verification.status == "insufficient":
                return False, f"Output incomplete or not useful: {verification.get_message()}"

            if verification.status == "has_review_notes" and verification.review_notes:
                self._append_review_notes(verification.review_notes)

            return True, None

        except Exception as e:
            return False, f"Verification failed: {e}"

    def _append_review_notes(self, notes: list[str]) -> None:
        """Append review notes section to findings document."""
        output = read_document(self.project_root, self.state, self.task, self.document_type)
        if output is None:
            return

        notes_section = "\n\n## Review Notes\n" + "\n".join(f"- {note}" for note in notes)
        write_document(
            self.project_root,
            self.state,
            self.task,
            self.document_type,
            output + notes_section,
        )

    def _build_verification_prompt(self, output: str) -> str:
        """Build prompt for verifying findings."""
        requirements = self.get_requirements()
        requirements_section = (
            f"\n\nREQUIREMENTS (findings must align with these):\n{requirements}"
            if requirements
            else ""
        )

        return f"""Review these research findings for relevance and sufficiency.

TASK:
{self.task.description}
{requirements_section}

FINDINGS:
{output}

VERIFICATION CRITERIA:
1. Are the findings relevant to the task?
2. Is information from authoritative sources?
3. Are version-specific details captured where needed?
4. Are alternatives and trade-offs documented?
5. Do any findings contradict the stated requirements?

RESPONSE:
- If findings are insufficient or irrelevant: status="insufficient", message=explanation
- If findings contradict requirements: status="has_review_notes", review_notes=[list of contradictions]
- If findings are good with no issues: status="pass"

Contradictions are NOT failures - they are important information for the planner."""
