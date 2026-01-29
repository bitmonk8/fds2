"""ResearchTask: External information gathering via Perplexity.

Restructured into two phases:
1. Gap analysis (Sonnet): Identifies knowledge gaps, outputs list of questions
2. Question answering (per-question agents): Each question answered by separate agent
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..documents import DocumentType, read_document, write_document
from ..schemas import get_output_format
from ..state import TaskStatus
from .base import TaskExecutionResult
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


class ResearchQuestion(BaseModel):
    """A specific question to research."""

    question: str = Field(description="Specific question to research")
    justification: str = Field(description="Why this answer is needed")


class GapAnalysisResult(BaseModel):
    """Result of gap analysis phase."""

    questions: list[ResearchQuestion] = Field(default_factory=list)
    skip_research: bool = Field(default=False, description="True if no questions needed")
    skip_reason: str = Field(default="", description="Why research can be skipped")


class QuestionAnswer(BaseModel):
    """Answer to a single research question."""

    question: str = Field(description="The question that was asked")
    answer: str = Field(description="The answer found")
    sources: list[str] = Field(default_factory=list, description="Sources consulted")
    confidence: str = Field(default="medium", description="high/medium/low")


class ResearchTask(DiscoveryTask):
    """Gather external information via web research tools.

    Uses a two-phase approach:
    1. Gap analysis (Sonnet): Identifies knowledge gaps from requirements
       and visible context, outputs a list of specific questions.
    2. Question answering (per-question Sonnet agents): Each question is
       answered by a separate agent with access to research tools.

    Produces NEW_FINDINGS.md with structured research results.
    """

    PHASES: ClassVar[list[str]] = ["Researching", "Verifying"]

    execute_model = "sonnet"
    verification_model = "haiku"
    document_type = DocumentType.NEW_FINDINGS
    task_verb = "Researching"
    document_title = "Findings"
    structure_markers = ("## Summary", "# Findings")

    @property
    def allowed_tools(self) -> list[str]:
        """Web research tools only - no codebase access."""
        return [
            "mcp__perplexity-ask__perplexity_ask",
            "WebSearch",
            "WebFetch",
        ]

    @property
    def mcp_servers(self) -> dict[str, dict] | None:
        """Configure Perplexity MCP server for research queries."""
        return {
            "perplexity-ask": {
                "command": "npx",
                "args": ["-y", "@perplexity-ai/mcp-server"],
            }
        }

    async def execute(self) -> TaskExecutionResult:
        """Execute research via gap analysis + per-question agents."""
        try:
            self.emitter.activity_update(f"Researching: {self.task.description}")

            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Phase 0: Gap Analysis
            self._start_phase(0)
            questions = await self._gap_analysis(requirements, visible_docs)

            if not questions:
                # No questions - skip research entirely
                self._complete_phase(0, success=True)
                self._start_phase(1)

                # Write minimal findings
                write_document(
                    self.project_root,
                    self.state,
                    self.task,
                    DocumentType.NEW_FINDINGS,
                    "# Research Findings\n\nNo knowledge gaps identified. Research skipped.",
                )
                self._complete_phase(1, success=True)

                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )

            # Answer each question
            answers = await self._answer_questions(questions)
            self._complete_phase(0, success=True)

            # Phase 1: Write structured findings and verify
            self._start_phase(1)
            content = self._format_research_findings(questions, answers)
            write_document(
                self.project_root,
                self.state,
                self.task,
                DocumentType.NEW_FINDINGS,
                content,
            )

            # Run verification
            verify_ok, verify_error = await self.verify()
            if verify_ok:
                self._complete_phase(1, success=True)
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )

            # Refinement: re-answer questions with verification feedback, one attempt only
            self.emitter.log_message(
                "WARNING",
                f"Research verification failed, attempting refinement: {verify_error}",
            )
            refined_answers = await self._answer_questions(
                questions, refinement_context=verify_error
            )
            content = self._format_research_findings(questions, refined_answers)
            write_document(
                self.project_root,
                self.state,
                self.task,
                DocumentType.NEW_FINDINGS,
                content,
            )

            verify_ok, verify_error = await self.verify()
            if verify_ok:
                self._complete_phase(1, success=True)
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )

            self._complete_phase(1, success=False)
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=True,
                error_message=verify_error,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Research failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )

    async def _gap_analysis(
        self, requirements: str, visible_docs: dict[str, str]
    ) -> list[ResearchQuestion]:
        """Identify knowledge gaps that need external research."""
        docs_section = self._format_visible_docs(visible_docs)

        prompt = f"""Analyze these requirements and discovery documents to identify
knowledge gaps that require external research.

REQUIREMENTS:
{requirements}

TASK:
{self.task.description}
{docs_section}

Identify SPECIFIC questions about:
- Language features or standard library APIs
- Third-party library behavior or best practices
- Platform-specific behavior
- Algorithms for specific problem types

IMPORTANT:
- Only include questions where the answer BLOCKS design or implementation
- "Nice to know" questions should NOT be included
- If all needed information is already in the documents, return skip_research=true

Return a list of questions with justifications."""

        async with self.agent_factory.create_agent(
            model="sonnet",
            output_format=get_output_format(GapAnalysisResult),
            allowed_tools=[],
        ) as agent:
            result = await agent.query(prompt)

        gap_result = GapAnalysisResult.model_validate(result)

        if gap_result.skip_research:
            self.emitter.log_message("DEBUG", f"Research skipped: {gap_result.skip_reason}")
            return []

        return gap_result.questions

    async def _answer_questions(
        self,
        questions: list[ResearchQuestion],
        refinement_context: str | None = None,
    ) -> list[QuestionAnswer]:
        """Answer each research question via separate agent.

        Args:
            questions: Questions to answer.
            refinement_context: If set, this is a refinement attempt. The string
                contains the verification rejection reason from the prior attempt
                and is injected into each question prompt so the agent can address
                the deficiency.
        """
        answers: list[QuestionAnswer] = []

        for q in questions:
            self.emitter.activity_update(f"Researching: {q.question[:50]}...")

            refinement_section = ""
            if refinement_context:
                refinement_section = (
                    f"\n\nREFINEMENT CONTEXT (previous attempt was rejected):\n"
                    f"{refinement_context}\n"
                    f"Address the above deficiency in your answer."
                )

            prompt = f"""Answer this specific research question:

QUESTION: {q.question}
JUSTIFICATION: {q.justification}
{refinement_section}
Use available research tools to find authoritative answers.
Be specific and cite sources."""

            try:
                async with self.agent_factory.create_agent(
                    model="sonnet",
                    output_format=get_output_format(QuestionAnswer),
                    allowed_tools=self.allowed_tools,
                    mcp_servers=self.mcp_servers,
                ) as agent:
                    result = await agent.query(prompt)

                answer = QuestionAnswer.model_validate(result)
                answers.append(answer)
            except Exception as e:
                self.emitter.log_message("WARNING", f"Question failed: {q.question}: {e}")
                answers.append(
                    QuestionAnswer(
                        question=q.question,
                        answer=f"Research failed: {e}",
                        sources=[],
                        confidence="low",
                    )
                )

        return answers

    def _format_research_findings(
        self,
        questions: list[ResearchQuestion],
        answers: list[QuestionAnswer],
    ) -> str:
        """Format research into structured findings document."""
        sections = ["# Research Findings\n"]

        for q, a in zip(questions, answers, strict=True):
            sections.append(f"## {q.question}")
            sections.append(f"**Justification**: {q.justification}")
            sections.append(f"**Answer**: {a.answer}")
            if a.sources:
                sections.append("**Sources**: " + ", ".join(a.sources))
            sections.append(f"**Confidence**: {a.confidence}")
            sections.append("")

        return "\n".join(sections)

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

    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for research session.

        Required by abstract base class but not used directly since execute()
        is overridden. Kept for compatibility.
        """
        docs_section = self._format_visible_docs(visible_docs)
        requirements_section = self._format_requirements(requirements)

        return f"""You are executing a **RESEARCH** task.

Conduct external research to gather information needed for this task.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

Begin research now."""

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
