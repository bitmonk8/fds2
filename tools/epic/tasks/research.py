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

from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from ..agent import Tools, query, simple_query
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
MAX_ROUNDS_SCOPED = 3  # Reduced cap for scoped/follow-up research
QUESTION_SUMMARY_LEN = 50  # Truncate question summaries in phase names


# --- Schemas (co-located, single-use) ---


class Question(BaseModel):
    """A question to answer during discovery."""

    question: str = Field(description="Specific question to answer")
    section: str = Field(description="Target section in FINDINGS.md for the answer")


class QuestionList(BaseModel):
    """Output of question generation step."""

    questions: list[Question] = Field(default_factory=list)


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


# --- Tool flags ---

EXPLORATION_TOOLS = Tools.EXPLORE  # READ | EXECUTE | WEB
INTEGRATION_TOOLS = Tools.MODIFY  # READ | WRITE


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
                self.project_root, self.state, self.task, DocumentType.FINDINGS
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
                await self._try_integrate_into_parent(DocumentType.FINDINGS)
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )

            # Use reduced round cap for scoped/follow-up research
            is_scoped = self.task.discovery_scope is not None
            max_rounds = MAX_ROUNDS_SCOPED if is_scoped else MAX_ROUNDS

            # Main loop
            for round_num in range(1, max_rounds + 1):
                # Insert phases for this round's explore+integrate + review
                self._insert_round_phases(questions, round_num)

                # Step 3+4: Explore and integrate (combined per question)
                await self._explore_and_integrate(
                    questions, requirements, visible_docs, scope, asked_questions, findings_path
                )

                # Step 5: Review
                review = await self._review(requirements, scope, findings_path, round_num)

                if not review.corrections and not review.missing_information:
                    self.emitter.log_message("INFO", f"Review passed on round {round_num}")
                    await self._try_integrate_into_parent(DocumentType.FINDINGS)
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
                    # Exact dedup
                    questions = [
                        q for q in questions if q.question.strip().lower() not in asked_questions
                    ]
                    # Semantic dedup via haiku
                    if questions and asked_questions:
                        questions = await self._semantic_dedup(questions, asked_questions)
                    if not questions:
                        self.emitter.log_message(
                            "INFO", "All remaining questions already asked — accepting findings"
                        )
                        break
                else:
                    # Only corrections, no missing info — done
                    break

            # Accept whatever we have
            await self._try_integrate_into_parent(DocumentType.FINDINGS)
            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=True,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Research failed: {e}")
            # Still succeed if we have findings on disk
            findings = read_document(
                self.project_root, self.state, self.task, DocumentType.FINDINGS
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

        existing = read_document(self.project_root, self.state, self.task, DocumentType.FINDINGS)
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
            tools=Tools.NONE,
        )

        template = TemplateOutput.model_validate(result)
        write_document(
            self.project_root, self.state, self.task, DocumentType.FINDINGS, template.template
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

        findings = read_document(self.project_root, self.state, self.task, DocumentType.FINDINGS)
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
            tools=Tools.NONE,
        )

        question_list = QuestionList.model_validate(result)
        return question_list.questions

    async def _explore_and_integrate(
        self,
        questions: list[Question],
        requirements: str,
        visible_docs: dict[str, str],
        scope: str,
        asked_questions: set[str],
        findings_path: Path,
    ) -> None:
        """Steps 3+4: Explore each question and integrate directly into FINDINGS.md.

        Single agent call per question: the agent receives the question, current
        FINDINGS.md, and requirements. It explores the codebase, then directly edits
        the findings document with what it learned.
        """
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

            current_findings = read_document(
                self.project_root, self.state, self.task, DocumentType.FINDINGS
            )
            if current_findings is None:
                current_findings = "# Findings\n"

            prompt = f"""Your primary task is to answer the question below by exploring the codebase,
then integrate your findings directly into FINDINGS.md.

QUESTION: {q.question}
TARGET SECTION: {q.section}

DISCOVERY SCOPE: {scope}

REQUIREMENTS:
{requirements}
{docs_section}

CURRENT FINDINGS.md (at {findings_path}):
{current_findings}

EXPLORATION INSTRUCTIONS:
Use available tools to find the answer. For codebase questions, use Read/Glob/Grep.
For external questions, use WebSearch or Perplexity.

The question is a guide, not a constraint. As you explore, you will encounter code,
patterns, configurations, and design decisions relevant to the requirements — even if
they don't directly answer the question. Document all of these.

EXHAUSTIVE RESULTS REQUIRED:
When you search for something and find it in specific locations, explicitly state that
those are the ONLY locations. Example: instead of "X is used in foo.cpp:44", write
"X is used in exactly one location: foo.cpp:44. No other files reference X."
When you find nothing, document the negative result explicitly.

INTEGRATION INSTRUCTIONS:
After exploring, update FINDINGS.md directly using the Edit tool:
1. Read the file at {findings_path}
2. Merge findings into the appropriate section using the Edit tool
3. Preserve ALL existing content in other sections
4. Replace placeholder markers (<!-- Status: not yet explored -->) with real content
5. Do not add editorial commentary or recommendations — observations only
6. If a finding doesn't fit any existing section, add it to the closest match

The file path is: {findings_path}"""

            try:
                result = await query(
                    self.config_factory,
                    prompt,
                    model="sonnet",
                    output_format=get_output_format(IntegrationSummary),
                    tools=EXPLORATION_TOOLS | INTEGRATION_TOOLS,
                )

                summary = IntegrationSummary.model_validate(result)
                self.emitter.log_message(
                    "DEBUG",
                    f"Explored and integrated into {summary.section_updated}: +{summary.items_added} items",
                )
                self._complete_phase(phase_idx, success=True)

            except Exception as e:
                # Escalate to opus on sonnet failure
                self.emitter.log_message(
                    "WARNING",
                    f"Sonnet explore+integrate failed for: {q.question}: {e} — retrying with opus",
                )
                try:
                    result = await query(
                        self.config_factory,
                        prompt,
                        model="opus",
                        output_format=get_output_format(IntegrationSummary),
                        tools=EXPLORATION_TOOLS | INTEGRATION_TOOLS,
                    )

                    summary = IntegrationSummary.model_validate(result)
                    self.emitter.log_message(
                        "DEBUG",
                        f"Opus explored and integrated into {summary.section_updated}: +{summary.items_added} items",
                    )
                    self._complete_phase(phase_idx, success=True)

                except Exception as e2:
                    self.emitter.log_message("WARNING", f"Opus also failed for: {q.question}: {e2}")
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

        findings = read_document(self.project_root, self.state, self.task, DocumentType.FINDINGS)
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

CONVERGENCE CRITERIA:
Return EMPTY LISTS when findings are sufficient for the stated scope, even if minor
improvements are theoretically possible. Do not flag:
- Minor formatting issues or stylistic preferences
- Edge cases that won't affect downstream design/implementation tasks
- Information that is nice-to-have but not needed for correct decisions
Only flag corrections and missing information that would cause a design or implementation
task to make WRONG DECISIONS.

MISSING INFORMATION CONSTRAINTS:
Before adding a missing_information item:
- Verify the answer is NOT already present in the findings — even if stated indirectly,
  in a different section, or requiring simple inference
- Do not emit questions that overlap: if answering one question would necessarily answer
  another, include only the broader question
- Maximum 5 missing_information items per review

Return:
- corrections: structural/content issues to fix (section, issue, action)
- missing_information: unanswered questions needing further exploration (question, section)

Both lists empty means the findings are sufficient — discovery is complete."""

        result = await query(
            self.config_factory,
            prompt,
            output_format=get_output_format(ReviewResult),
            model="opus",
            tools=Tools.NONE,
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

        findings = read_document(self.project_root, self.state, self.task, DocumentType.FINDINGS)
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
                tools=INTEGRATION_TOOLS,
            )

            summary = CorrectionsSummary.model_validate(result)
            self.emitter.log_message(
                "DEBUG", f"Applied {summary.corrections_applied} corrections: {summary.summary}"
            )
            self._complete_phase(phase_idx, success=True)

        except Exception as e:
            self.emitter.log_message("WARNING", f"Corrections failed: {e}")
            self._complete_phase(phase_idx, success=False)

    # --- Validation helpers ---

    async def _semantic_dedup(self, candidates: list[Question], asked: set[str]) -> list[Question]:
        """Filter out questions semantically similar to already-asked ones via haiku.

        Safety net for when the reviewer generates rephrased versions of
        questions that bypass exact string dedup.
        """
        asked_list = list(asked)[:30]  # Limit context size
        questions_text = "\n".join(f"- {q.question}" for q in candidates)
        asked_text = "\n".join(f"- {a}" for a in asked_list)

        class DedupResult(BaseModel):
            novel_indices: list[int] = Field(
                description="0-based indices of candidate questions that are NOT duplicates"
            )

        prompt = f"""Identify which candidate questions are semantically novel.

ALREADY ASKED:
{asked_text}

CANDIDATE QUESTIONS:
{questions_text}

A candidate is a DUPLICATE if answering an already-asked question would necessarily
answer the candidate too, or if the candidate asks for the same information with
different wording.

Return the 0-based indices of candidates that are genuinely novel — NOT duplicates
of any already-asked question."""

        try:
            result = await simple_query(
                self.config_factory,
                prompt,
                output_format=get_output_format(DedupResult),
            )
            dedup = DedupResult.model_validate(result)
            novel = [candidates[i] for i in dedup.novel_indices if i < len(candidates)]
            if len(novel) < len(candidates):
                self.emitter.log_message(
                    "INFO",
                    f"Semantic dedup: {len(candidates)} → {len(novel)} questions",
                )
            return novel
        except Exception as e:
            self.emitter.log_message("WARNING", f"Semantic dedup failed, keeping all: {e}")
            return candidates

    # --- Phase management ---

    def _insert_round_phases(self, questions: list[Question], round_num: int) -> None:
        """Insert phases for a round of explore + integrate + review."""
        assert self.state.current_execution is not None
        ce = self.state.current_execution

        phase_names: list[str] = []

        # Explore+integrate phases (combined)
        for q in questions:
            summary = q.question[:QUESTION_SUMMARY_LEN]
            phase_names.append(f"Explore: {summary}")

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
        self._round_review_idx = insert_at + len(questions)
        self._round_corrections_idx: int | None = None  # Set later if needed

        self._emit_phases()

    def _get_explore_phase_idx(self, question_idx: int) -> int:
        return self._round_explore_start + question_idx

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
