"""ResearchTask: Unified discovery via iterative question-answer-integrate loop.

Handles both codebase exploration and external research using an additive,
iterative approach to building findings via DocumentStore:

1. Initialize - Check for or generate findings template in DocumentStore
2. Question Generation - Identify open questions from findings + requirements
3. Targeted Exploration - One agent per question with full tool access
4. Targeted Integration - One agent per answer, records findings via DocumentStore
5. Review - Opus reviews completeness, produces corrections + missing info
6. Apply Corrections - Sonnet refines findings via DocumentStore
7. Loop - Go to step 3 with missing info as questions (max MAX_ROUNDS)
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field

from ..agent import Tools, query
from ..state import TaskStatus
from .base import BaseTask, TaskExecutionResult, format_context_section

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
    """Summary of an integration step (for logging; actual work done via record_project_information tool)."""

    section_updated: str = Field(description="Which section was updated")
    items_added: int = Field(default=0, description="Number of items merged")
    summary: str = Field(default="", description="Brief description of changes")


class Correction(BaseModel):
    """A correction to apply to research findings via DocumentStore."""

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

    Never fails — always records findings, even if incomplete.
    """

    PHASES: ClassVar[list[str]] = ["Initialize", "Generate questions"]

    async def execute(self) -> TaskExecutionResult:
        """Execute iterative discovery loop."""
        try:
            requirements = self.get_requirements()
            visible_context = await self.get_visible_context()
            scope = self.task.discovery_scope or self.task.description
            asked_questions: set[str] = set()

            # Step 1: Initialize
            self._start_phase(0)
            await self._initialize(requirements, scope)
            self._complete_phase(0, success=True)

            # Step 2: Generate initial questions
            self._start_phase(1)
            questions = await self._generate_questions(requirements, scope, asked_questions)
            self._complete_phase(1, success=True)

            if not questions:
                self.emitter.log_message("INFO", "No questions generated — findings sufficient")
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
                    questions, requirements, visible_context, scope, asked_questions
                )

                # Step 5: Review
                review = await self._review(requirements, scope, round_num)

                if not review.corrections and not review.missing_information:
                    self.emitter.log_message("INFO", f"Review passed on round {round_num}")
                    return TaskExecutionResult(
                        success=True,
                        status=TaskStatus.COMPLETED,
                        documents_produced=True,
                    )

                # Step 6: Apply corrections if any
                if review.corrections:
                    await self._apply_corrections(review.corrections, round_num)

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
            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=True,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Research failed: {e}")
            # Still succeed if we have findings in DocumentStore
            reader = self.create_reader()
            has_findings = "FINDINGS.md" in reader.list_documents()
            return TaskExecutionResult(
                success=has_findings,
                status=TaskStatus.COMPLETED if has_findings else TaskStatus.FAILED,
                documents_produced=has_findings,
                error_message=str(e) if not has_findings else None,
            )

    async def verify(self) -> tuple[bool, str | None]:
        """Verification is handled internally by the review step."""
        return True, None

    # --- Step implementations ---

    async def _initialize(
        self,
        requirements: str,
        scope: str,
    ) -> None:
        """Step 1: Check for existing FINDINGS.md or generate template."""
        self.emitter.activity_update("Initializing findings template")

        reader = self.create_reader()
        if "FINDINGS.md" in reader.list_documents():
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

        template = await query(
            self.context,
            prompt,
            output_model=TemplateOutput,
            model="sonnet",
            tools=Tools.NONE,
        )

        # Record into DocumentStore
        writer = self.create_writer()
        await writer.record(
            content=template.template,
            context=f"Initial findings template for research task: {self.task.description}",
        )

    async def _generate_questions(
        self,
        requirements: str,
        scope: str,
        asked_questions: set[str],
    ) -> list[Question]:
        """Step 2: Generate questions from findings + requirements + scope."""
        self.emitter.activity_update("Generating discovery questions")

        reader = self.create_reader()
        findings = await reader.query(context=f"All current research findings for: {scope}")
        if not findings:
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

        question_list = await query(
            self.context,
            prompt,
            output_model=QuestionList,
            model="sonnet",
            tools=Tools.NONE,
        )

        return question_list.questions

    async def _explore_and_integrate(
        self,
        questions: list[Question],
        requirements: str,
        visible_context: str,
        scope: str,
        asked_questions: set[str],
    ) -> None:
        """Steps 3+4: Explore each question and integrate into DocumentStore.

        Single agent call per question: the agent receives the question, current
        findings context, and requirements. It explores the codebase, then records
        findings via record_project_information tool.
        """
        docs_section = format_context_section(visible_context)

        for i, q in enumerate(questions):
            phase_idx = self._get_explore_phase_idx(i)
            self._start_phase(phase_idx)
            self.emitter.activity_update(f"Exploring: {q.question[:QUESTION_SUMMARY_LEN]}...")

            asked_questions.add(q.question.strip().lower())

            reader = self.create_reader()
            current_findings = await reader.query(context=f"Current research findings for: {scope}")
            if not current_findings:
                current_findings = "(no findings yet)"

            prompt = f"""Your primary task is to answer the question below by exploring the codebase,
then record your findings using the record_project_information tool.

QUESTION: {q.question}
TARGET SECTION: {q.section}

DISCOVERY SCOPE: {scope}

REQUIREMENTS:
{requirements}
{docs_section}

CURRENT FINDINGS:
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
After exploring, use the record_project_information tool to record your findings:
1. Call record_project_information with your findings as content
2. Include the target section "{q.section}" in the context
3. Record observations only — no editorial commentary or recommendations
4. Replace placeholder markers with real content
5. If a finding doesn't fit the target section, describe where it belongs in the context"""

            writer = self.create_writer()
            try:
                result = await query(
                    self.context,
                    prompt,
                    model="sonnet",
                    output_model=IntegrationSummary,
                    tools=EXPLORATION_TOOLS | INTEGRATION_TOOLS,
                    doc_scope=writer,
                )

                self.emitter.log_message(
                    "DEBUG",
                    f"Explored and integrated into {result.section_updated}: +{result.items_added} items",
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
                        self.context,
                        prompt,
                        model="opus",
                        output_model=IntegrationSummary,
                        tools=EXPLORATION_TOOLS | INTEGRATION_TOOLS,
                        doc_scope=writer,
                    )

                    self.emitter.log_message(
                        "DEBUG",
                        f"Opus explored and integrated into {result.section_updated}: +{result.items_added} items",
                    )
                    self._complete_phase(phase_idx, success=True)

                except Exception as e2:
                    self.emitter.log_message("WARNING", f"Opus also failed for: {q.question}: {e2}")
                    self._complete_phase(phase_idx, success=False)

    async def _review(
        self,
        requirements: str,
        scope: str,
        round_num: int,
    ) -> ReviewResult:
        """Step 5: Review findings for completeness and correctness."""
        phase_idx = self._get_review_phase_idx()
        self._start_phase(phase_idx)
        self.emitter.activity_update(f"Reviewing findings (round {round_num})")

        reader = self.create_reader()
        findings = await reader.query(context=f"Complete research findings for review: {scope}")
        if not findings:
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

        review = await query(
            self.context,
            prompt,
            output_model=ReviewResult,
            model="opus",
            tools=Tools.NONE,
        )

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
        round_num: int,
    ) -> None:
        """Step 6: Apply corrections to findings via DocumentStore."""
        phase_idx = self._get_corrections_phase_idx()
        self._start_phase(phase_idx)
        self.emitter.activity_update("Applying corrections to findings")

        reader = self.create_reader()
        findings = await reader.query(context="Complete research findings for applying corrections")
        if not findings:
            self._complete_phase(phase_idx, success=False)
            return

        corrections_text = "\n".join(
            f"- Section: {c.section} | Issue: {c.issue} | Action: {c.action}" for c in corrections
        )

        prompt = f"""Apply these corrections to the research findings.

CORRECTIONS:
{corrections_text}

CURRENT FINDINGS:
{findings}

INSTRUCTIONS:
1. Review each correction
2. Use record_project_information to record the corrected content
3. Include the section name in the context
4. Do not change content that isn't mentioned in the corrections
5. Preserve all factual findings — only fix structure, remove irrelevant content, or reword recommendations as observations"""

        class CorrectionsSummary(BaseModel):
            corrections_applied: int = Field(default=0, description="Number of corrections applied")
            summary: str = Field(default="", description="Brief description of changes")

        writer = self.create_writer()
        try:
            result = await query(
                self.context,
                prompt,
                model="sonnet",
                output_model=CorrectionsSummary,
                tools=INTEGRATION_TOOLS,
                doc_scope=writer,
            )

            self.emitter.log_message(
                "DEBUG", f"Applied {result.corrections_applied} corrections: {result.summary}"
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
            dedup = await query(
                self.context,
                prompt,
                output_model=DedupResult,
                model="haiku",
            )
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
