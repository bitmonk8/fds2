"""ResearchTask: Unified discovery via iterative question-answer-integrate loop.

Handles both codebase exploration and external research using an additive,
iterative approach to building findings:

1. Initialize - Read or generate FINDINGS.md template
2. Question Generation - Identify open questions from findings + requirements
3. Targeted Exploration - One agent per question with full tool access
4. Targeted Integration - One agent per answer, merges into FINDINGS.md via Edit
5. Review - Opus reviews completeness, produces corrections + missing info
6. Apply Corrections - Sonnet cleans FINDINGS.md per correction list
7. Loop - Go to step 3 with missing info as questions (max MAX_ROUNDS)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from ..agent import query
from ..documents import (
    DocumentType,
    get_document_file_path,
    read_document,
    write_document,
)
from ..schemas import get_output_format
from ..state import TaskStatus
from .base import BaseTask, TaskExecutionResult

# --- Constants ---

MAX_ROUNDS = 10
QUESTION_SUMMARY_LEN = 50  # Truncate question summaries in phase names


# --- Schemas (co-located, single-use) ---


class Question(BaseModel):
    """A question to answer during discovery."""

    question: str = Field(description="Specific question to answer")
    section: str = Field(description="Target section in FINDINGS.md for the answer")


class QuestionList(BaseModel):
    """Output of question generation step."""

    questions: list[Question] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    """A piece of evidence supporting an exploration answer."""

    file: str = Field(description="File path where evidence was found")
    line: int = Field(default=0, description="Line number")
    snippet: str = Field(default="", description="Relevant code/text snippet")


class ExplorationAnswer(BaseModel):
    """Answer to a single exploration question."""

    question: str = Field(description="The question that was answered")
    answer: str = Field(description="The answer with evidence")
    evidence: list[EvidenceItem] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list, description="URLs or references")


class IntegrationSummary(BaseModel):
    """Summary of an integration step (for logging; actual work done via Edit)."""

    section_updated: str = Field(description="Which section was updated")
    items_added: int = Field(default=0, description="Number of items merged")
    summary: str = Field(default="", description="Brief description of changes")


class Correction(BaseModel):
    """A correction to apply to FINDINGS.md."""

    section: str = Field(description="Section containing the issue")
    issue: str = Field(description="What the issue is")
    action: str = Field(description="What to do about it")


class MissingInfo(BaseModel):
    """A piece of missing information identified during review."""

    question: str = Field(description="Question to answer")
    section: str = Field(description="Target section in FINDINGS.md")


class ReviewResult(BaseModel):
    """Output of review step."""

    corrections: list[Correction] = Field(default_factory=list)
    missing_information: list[MissingInfo] = Field(default_factory=list)


# --- Tool sets ---

EXPLORATION_TOOLS = [
    "Read",
    "Glob",
    "Grep",
    "LSP",
    "Task",
    "WebSearch",
    "WebFetch",
    "mcp__perplexity-ask__perplexity_ask",
]

INTEGRATION_TOOLS = ["Read", "Edit"]

PERPLEXITY_MCP = {
    "perplexity-ask": {
        "command": "npx",
        "args": ["-y", "@perplexity-ai/mcp-server"],
    }
}


class ResearchTask(BaseTask):
    """Unified discovery task: codebase exploration + external research.

    Uses an iterative, additive approach: generate questions, answer them
    one at a time, integrate answers into FINDINGS.md, review for gaps,
    and loop until coverage is sufficient or MAX_ROUNDS reached.

    Never fails — always produces a FINDINGS.md, even if incomplete.
    """

    PHASES: ClassVar[list[str]] = ["Initialize", "Generate questions"]

    async def execute(self) -> TaskExecutionResult:
        """Execute iterative discovery loop."""
        try:
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()
            scope = self.task.discovery_scope or self.task.description
            findings_path = get_document_file_path(
                self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
            )
            asked_questions: set[str] = set()

            # Step 1: Initialize
            self._start_phase(0)
            await self._initialize(requirements, scope, findings_path)
            self._complete_phase(0, success=True)

            # Step 2: Generate initial questions
            self._start_phase(1)
            questions = await self._generate_questions(
                requirements, scope, findings_path, asked_questions
            )
            self._complete_phase(1, success=True)

            if not questions:
                self.emitter.log_message("INFO", "No questions generated — findings sufficient")
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )

            # Main loop
            for round_num in range(1, MAX_ROUNDS + 1):
                # Insert phases for this round's explore + integrate + review
                self._insert_round_phases(questions, round_num)

                # Step 3: Targeted exploration (per question)
                answers = await self._explore_questions(
                    questions, requirements, visible_docs, scope, asked_questions
                )

                # Step 4: Targeted integration (per answer)
                await self._integrate_answers(answers, findings_path)

                # Step 5: Review
                review = await self._review(requirements, scope, findings_path, round_num)

                if not review.corrections and not review.missing_information:
                    self.emitter.log_message("INFO", f"Review passed on round {round_num}")
                    return TaskExecutionResult(
                        success=True,
                        status=TaskStatus.COMPLETED,
                        documents_produced=True,
                    )

                # Step 6: Apply corrections if any
                if review.corrections:
                    await self._apply_corrections(review.corrections, findings_path, round_num)

                # Step 7: Loop with missing_information as new questions
                if review.missing_information:
                    questions = [
                        Question(question=mi.question, section=mi.section)
                        for mi in review.missing_information
                    ]
                    # Deduplicate
                    questions = [
                        q for q in questions if q.question.strip().lower() not in asked_questions
                    ]
                    if not questions:
                        self.emitter.log_message(
                            "INFO", "All remaining questions already asked — accepting findings"
                        )
                        break
                else:
                    # Only corrections, no missing info — done
                    break

            # Accept whatever we have
            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=True,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Research failed: {e}")
            # Still succeed if we have findings on disk
            findings = read_document(
                self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
            )
            return TaskExecutionResult(
                success=findings is not None,
                status=TaskStatus.COMPLETED if findings else TaskStatus.FAILED,
                documents_produced=findings is not None,
                error_message=str(e) if not findings else None,
            )

    async def verify(self) -> tuple[bool, str | None]:
        """Verification is handled internally by the review step."""
        return True, None

    # --- Step implementations ---

    async def _initialize(
        self,
        requirements: str,
        scope: str,
        findings_path: Path,
    ) -> None:
        """Step 1: Read existing FINDINGS.md or generate template."""
        self.emitter.activity_update("Initializing findings template")

        existing = read_document(
            self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
        )
        if existing:
            self.emitter.log_message("DEBUG", "Existing FINDINGS.md found, reusing")
            return

        # Generate template from requirements + scope
        prompt = f"""Generate a FINDINGS.md template document with section headings
for the areas that need investigation.

REQUIREMENTS:
{requirements}

DISCOVERY SCOPE:
{scope}

Create a markdown document with:
- A top-level heading based on the scope
- Section headings (## level) for each area needing investigation
- An HTML comment <!-- Status: not yet explored --> under each section
- No content yet — just the structure

Output the complete markdown document as a single string in the 'template' field."""

        class TemplateOutput(BaseModel):
            template: str = Field(description="The FINDINGS.md template document")

        result = await query(
            self.config_factory,
            prompt,
            output_format=get_output_format(TemplateOutput),
            model="sonnet",
        )

        template = TemplateOutput.model_validate(result)
        write_document(
            self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS, template.template
        )

    async def _generate_questions(
        self,
        requirements: str,
        scope: str,
        findings_path: Path,
        asked_questions: set[str],
    ) -> list[Question]:
        """Step 2: Generate questions from findings + requirements + scope."""
        self.emitter.activity_update("Generating discovery questions")

        findings = read_document(
            self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
        )
        if findings is None:
            findings = "(no findings yet)"

        asked_list = ""
        if asked_questions:
            asked_list = "\n\nPREVIOUSLY ASKED QUESTIONS (do not repeat these):\n" + "\n".join(
                f"- {q}" for q in sorted(asked_questions)
            )

        prompt = f"""Analyze the current findings document and identify what information
is still missing or needs investigation.

REQUIREMENTS:
{requirements}

DISCOVERY SCOPE:
{scope}

CURRENT FINDINGS:
{findings}
{asked_list}

For each gap, produce a specific question and identify which section of the
findings document the answer belongs to.

Distinguish between:
- Questions answerable from the codebase (grep, read files)
- Questions requiring external research (web search, perplexity)

Return an empty list if coverage is sufficient for the scope."""

        result = await query(
            self.config_factory,
            prompt,
            output_format=get_output_format(QuestionList),
            model="sonnet",
        )

        question_list = QuestionList.model_validate(result)
        return question_list.questions

    async def _explore_questions(
        self,
        questions: list[Question],
        requirements: str,
        visible_docs: dict[str, str],
        scope: str,
        asked_questions: set[str],
    ) -> list[ExplorationAnswer]:
        """Step 3: Answer each question with targeted exploration."""
        answers: list[ExplorationAnswer] = []

        docs_section = ""
        if visible_docs:
            docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
            for doc_name, doc_content in visible_docs.items():
                docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"

        for i, q in enumerate(questions):
            phase_idx = self._get_explore_phase_idx(i)
            self._start_phase(phase_idx)
            self.emitter.activity_update(f"Exploring: {q.question[:QUESTION_SUMMARY_LEN]}...")

            asked_questions.add(q.question.strip().lower())

            prompt = f"""Answer this specific question through investigation.

QUESTION: {q.question}
TARGET SECTION: {q.section}

DISCOVERY SCOPE: {scope}
{docs_section}

Use available tools to find the answer. For codebase questions, use Read/Glob/Grep.
For external questions, use WebSearch or Perplexity.

Be thorough but focused — answer just this one question with specific evidence."""

            try:
                result = await query(
                    self.config_factory,
                    prompt,
                    model="sonnet",
                    output_format=get_output_format(ExplorationAnswer),
                    allowed_tools=EXPLORATION_TOOLS,
                    mcp_servers=PERPLEXITY_MCP,
                )

                answer = ExplorationAnswer.model_validate(result)
                answers.append(answer)
                self._complete_phase(phase_idx, success=True)

            except Exception as e:
                # Escalate to opus on sonnet failure
                self.emitter.log_message(
                    "WARNING",
                    f"Sonnet exploration failed for: {q.question}: {e} — retrying with opus",
                )
                try:
                    result = await query(
                        self.config_factory,
                        prompt,
                        model="opus",
                        output_format=get_output_format(ExplorationAnswer),
                        allowed_tools=EXPLORATION_TOOLS,
                        mcp_servers=PERPLEXITY_MCP,
                    )

                    answer = ExplorationAnswer.model_validate(result)
                    answers.append(answer)
                    self._complete_phase(phase_idx, success=True)

                except Exception as e2:
                    self.emitter.log_message(
                        "WARNING", f"Opus exploration also failed for: {q.question}: {e2}"
                    )
                    answers.append(
                        ExplorationAnswer(
                            question=q.question,
                            answer=f"Failed to answer: {e2}",
                            evidence=[],
                            sources=[],
                        )
                    )
                    self._complete_phase(phase_idx, success=False)

        return answers

    async def _integrate_answers(
        self,
        answers: list[ExplorationAnswer],
        findings_path: Path,
    ) -> None:
        """Step 4: Integrate each answer into FINDINGS.md via Edit tool."""
        for i, answer in enumerate(answers):
            phase_idx = self._get_integrate_phase_idx(i)
            self._start_phase(phase_idx)
            self.emitter.activity_update(
                f"Integrating: {answer.question[:QUESTION_SUMMARY_LEN]}..."
            )

            try:
                # Read current findings for the prompt context
                current_findings = read_document(
                    self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
                )
                if current_findings is None:
                    current_findings = "# Findings\n"

                evidence_json = json.dumps([e.model_dump() for e in answer.evidence], indent=2)

                prompt = f"""Merge this exploration answer into the FINDINGS.md document.

TARGET SECTION: The answer belongs in a section related to the question topic.

QUESTION: {answer.question}

ANSWER:
{answer.answer}

EVIDENCE:
{evidence_json}

SOURCES: {", ".join(answer.sources) if answer.sources else "None"}

CURRENT FINDINGS.md (at {findings_path}):
{current_findings}

INSTRUCTIONS:
1. Read the file at {findings_path} using the Read tool
2. Use the Edit tool to merge the answer into the appropriate section
3. Preserve ALL existing content in other sections
4. Replace placeholder markers (<!-- Status: not yet explored -->) with real content
5. Do not add editorial commentary or recommendations — observations only
6. If the section doesn't exist, add it

The file path is: {findings_path}"""

                result = await query(
                    self.config_factory,
                    prompt,
                    model="sonnet",
                    output_format=get_output_format(IntegrationSummary),
                    allowed_tools=INTEGRATION_TOOLS,
                )

                summary = IntegrationSummary.model_validate(result)
                self.emitter.log_message(
                    "DEBUG",
                    f"Integrated into {summary.section_updated}: +{summary.items_added} items",
                )
                self._complete_phase(phase_idx, success=True)

            except Exception as e:
                self.emitter.log_message(
                    "WARNING", f"Integration failed for: {answer.question}: {e}"
                )
                # Fallback: append raw answer to findings
                self._fallback_append(answer)
                self._complete_phase(phase_idx, success=False)

    async def _review(
        self,
        requirements: str,
        scope: str,
        findings_path: Path,
        round_num: int,
    ) -> ReviewResult:
        """Step 5: Review findings for completeness and correctness."""
        phase_idx = self._get_review_phase_idx()
        self._start_phase(phase_idx)
        self.emitter.activity_update(f"Reviewing findings (round {round_num})")

        findings = read_document(
            self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
        )
        if findings is None:
            findings = "(empty)"

        prompt = f"""Review these findings for completeness and correctness.

REQUIREMENTS:
{requirements}

DISCOVERY SCOPE:
{scope}

FINDINGS:
{findings}

Evaluate:
1. Are there sections still marked "not yet explored" or with placeholder content?
2. Is there irrelevant content that should be removed?
3. Are findings stated as recommendations instead of observations?
4. Are there structural problems (wrong section, duplicates, poor formatting)?
5. Are there requirements-derived items not yet addressed?
6. Are there follow-up questions raised by existing findings?

Return:
- corrections: structural/content issues to fix (section, issue, action)
- missing_information: unanswered questions needing further exploration (question, section)

Both lists empty means the findings are sufficient — discovery is complete."""

        result = await query(
            self.config_factory,
            prompt,
            output_format=get_output_format(ReviewResult),
            model="opus",
        )

        review = ReviewResult.model_validate(result)
        self.emitter.log_message(
            "INFO",
            f"Review: {len(review.corrections)} corrections, "
            f"{len(review.missing_information)} missing items",
        )
        self._complete_phase(phase_idx, success=True)
        return review

    async def _apply_corrections(
        self,
        corrections: list[Correction],
        findings_path: Path,
        round_num: int,
    ) -> None:
        """Step 6: Apply corrections to FINDINGS.md."""
        phase_idx = self._get_corrections_phase_idx()
        self._start_phase(phase_idx)
        self.emitter.activity_update("Applying corrections to findings")

        findings = read_document(
            self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
        )
        if findings is None:
            self._complete_phase(phase_idx, success=False)
            return

        corrections_text = "\n".join(
            f"- Section: {c.section} | Issue: {c.issue} | Action: {c.action}" for c in corrections
        )

        prompt = f"""Apply these corrections to the FINDINGS.md document.

CORRECTIONS:
{corrections_text}

CURRENT FINDINGS.md (at {findings_path}):
{findings}

INSTRUCTIONS:
1. Read the file at {findings_path}
2. Apply each correction using the Edit tool
3. Do not change content that isn't mentioned in the corrections
4. Preserve all factual findings — only fix structure, remove irrelevant content, or reword recommendations as observations

The file path is: {findings_path}"""

        class CorrectionsSummary(BaseModel):
            corrections_applied: int = Field(default=0, description="Number of corrections applied")
            summary: str = Field(default="", description="Brief description of changes")

        try:
            result = await query(
                self.config_factory,
                prompt,
                model="sonnet",
                output_format=get_output_format(CorrectionsSummary),
                allowed_tools=INTEGRATION_TOOLS,
            )

            summary = CorrectionsSummary.model_validate(result)
            self.emitter.log_message(
                "DEBUG", f"Applied {summary.corrections_applied} corrections: {summary.summary}"
            )
            self._complete_phase(phase_idx, success=True)

        except Exception as e:
            self.emitter.log_message("WARNING", f"Corrections failed: {e}")
            self._complete_phase(phase_idx, success=False)

    # --- Phase management ---

    def _insert_round_phases(self, questions: list[Question], round_num: int) -> None:
        """Insert phases for a round of explore + integrate + review."""
        assert self.state.current_execution is not None
        ce = self.state.current_execution

        phase_names: list[str] = []

        # Explore phases
        for q in questions:
            summary = q.question[:QUESTION_SUMMARY_LEN]
            phase_names.append(f"Explore: {summary}")

        # Integrate phases
        for q in questions:
            summary = q.question[:QUESTION_SUMMARY_LEN]
            phase_names.append(f"Integrate: {summary}")

        # Review phase
        review_label = "Review" if round_num == 1 else f"Review {round_num}"
        phase_names.append(review_label)

        # Store the base index before inserting
        # Insert all new phases at the end of current phases
        insert_at = len(ce.phases)
        new_phases = []
        from ..state import PhaseInfo

        for name in phase_names:
            new_phases.append(PhaseInfo(name=name))
        ce.phases.extend(new_phases)

        # Store indices for this round
        self._round_explore_start = insert_at
        self._round_integrate_start = insert_at + len(questions)
        self._round_review_idx = insert_at + 2 * len(questions)
        self._round_corrections_idx: int | None = None  # Set later if needed

        self._emit_phases()

    def _get_explore_phase_idx(self, question_idx: int) -> int:
        return self._round_explore_start + question_idx

    def _get_integrate_phase_idx(self, answer_idx: int) -> int:
        return self._round_integrate_start + answer_idx

    def _get_review_phase_idx(self) -> int:
        return self._round_review_idx

    def _get_corrections_phase_idx(self) -> int:
        """Get or insert corrections phase after review."""
        if self._round_corrections_idx is not None:
            return self._round_corrections_idx

        assert self.state.current_execution is not None
        ce = self.state.current_execution
        # Insert corrections phase after review
        idx = ce.insert_phase_after(self._round_review_idx, "Apply corrections")
        self._round_corrections_idx = idx
        self._emit_phases()
        return idx

    def _emit_phases(self) -> None:
        """Emit phase update event to refresh TUI."""
        assert self.state.current_execution is not None
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )

    # --- Helpers ---

    def _fallback_append(self, answer: ExplorationAnswer) -> None:
        """Fallback: append raw answer to findings when integration fails."""
        findings = read_document(
            self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
        )
        if findings is None:
            findings = "# Findings\n"

        section = f"\n\n## {answer.question}\n\n{answer.answer}\n"
        if answer.evidence:
            section += "\n**Evidence:**\n"
            for e in answer.evidence:
                section += f"- {e.file}:{e.line} — {e.snippet}\n"
        if answer.sources:
            section += f"\n**Sources:** {', '.join(answer.sources)}\n"

        write_document(
            self.project_root,
            self.state,
            self.task,
            DocumentType.NEW_FINDINGS,
            findings + section,
        )
