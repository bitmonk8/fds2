"""ResearchTask: Objective-driven research with automatic scope calibration.

Uses a categorization-first approach to calibrate research depth:

1. Classification (Opus) - Categorize into 4 types based on information needs
2. Category 1: No research needed - exit immediately
3. Category 2: Project information only - explore codebase
4. Category 3: Web information only - search external sources
5. Category 4: Both - sequential (project first, then web)

Each category follows a gap-analysis pattern:
- Determine info needs (Opus)
- Query document store for existing knowledge
- Identify gaps (Haiku)
- Fill gaps via exploration or web search (Haiku)
- Store discoveries
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..agent import Tools, query
from ..state import TaskStatus
from .base import BaseTask, TaskExecutionResult

# --- Constants ---

INFO_NEED_SUMMARY_LEN = 60  # Truncate info need summaries in phase names


# --- Schemas ---


class ClassificationResult(BaseModel):
    """Output of the classification step."""

    category: Literal[1, 2, 3, 4] = Field(
        description=(
            "1=no research needed (model knowledge sufficient), "
            "2=project information only, "
            "3=web information only, "
            "4=both project and web"
        )
    )
    reasoning: str = Field(description="Brief explanation of why this category was chosen")


class InfoNeed(BaseModel):
    """A specific information need for research."""

    need: str = Field(description="What information is needed")
    rationale: str = Field(description="Why this information is necessary for the task")


class InfoNeedsList(BaseModel):
    """Output of info needs determination step."""

    needs: list[InfoNeed] = Field(default_factory=list)


class DocumentMatch(BaseModel):
    """Result of querying document store for a single info need."""

    info_need: str = Field(description="The information need being evaluated")
    found: bool = Field(description="Whether any relevant information was found")
    completeness: Literal["complete", "partial", "none"] = Field(
        description="How completely the document store answers this need"
    )
    content: str | None = Field(default=None, description="Relevant content if found")
    missing_aspects: list[str] = Field(
        default_factory=list,
        description="What specific aspects are still missing (for partial matches)",
    )


class DocumentStoreQueryResult(BaseModel):
    """Output of querying document store for all info needs."""

    matches: list[DocumentMatch] = Field(default_factory=list)


class GapAnalysisResult(BaseModel):
    """Output of gap analysis step."""

    gaps: list[str] = Field(
        default_factory=list,
        description="Specific information gaps that need to be filled",
    )
    sufficient: bool = Field(
        description="Whether the gathered information is sufficient for the downstream task"
    )


class ExplorationResult(BaseModel):
    """Summary of exploration/web search step."""

    findings_recorded: int = Field(default=0, description="Number of findings recorded")
    summary: str = Field(default="", description="Brief description of what was found")


# --- Tool flags ---

PROJECT_EXPLORATION_TOOLS = Tools.READ | Tools.EXECUTE  # Codebase exploration
WEB_SEARCH_TOOLS = Tools.WEB  # Web search only
INTEGRATION_TOOLS = Tools.MODIFY  # READ | WRITE for document store


class ResearchTask(BaseTask):
    """Objective-driven research task with automatic scope calibration.

    Uses categorization to calibrate research depth:
    - Category 1: No research needed (model knowledge sufficient)
    - Category 2: Project information only
    - Category 3: Web information only
    - Category 4: Both (project first, then web)

    Never fails — always records findings, even if incomplete.
    """

    PHASES: ClassVar[list[str]] = ["Classify research needs"]

    async def execute(self) -> TaskExecutionResult:
        """Execute objective-driven research."""
        try:
            requirements = self.get_requirements()
            scope = self.task.discovery_scope or self.task.description

            # Step 1: Classify research needs (Opus)
            self._start_phase(0)
            classification = await self._classify(requirements, scope)
            self._complete_phase(0, success=True)

            self.emitter.log_message(
                "INFO",
                f"Research category: {classification.category} — {classification.reasoning}",
            )

            # Category 1: No research needed
            if classification.category == 1:
                self.emitter.log_message("INFO", "Category 1: No research needed")
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=False,
                )

            # Category 2 or 4: Gather project information
            if classification.category in (2, 4):
                await self._gather_project_information(requirements, scope)

            # Category 3 or 4: Gather web information
            if classification.category in (3, 4):
                await self._gather_web_information(requirements, scope)

            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=True,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Research failed: {e}")
            # Still succeed if we have any findings recorded
            reader = self.create_reader()
            findings = await reader.query(context="Any research findings recorded")
            has_findings = bool(findings and findings.strip())
            return TaskExecutionResult(
                success=has_findings,
                status=TaskStatus.COMPLETED if has_findings else TaskStatus.FAILED,
                documents_produced=has_findings,
                error_message=str(e) if not has_findings else None,
            )

    async def verify(self) -> tuple[bool, str | None]:
        """Verification is implicit in goal-oriented termination."""
        return True, None

    # --- Step 1: Classification ---

    async def _classify(self, requirements: str, scope: str) -> ClassificationResult:
        """Classify research needs into one of four categories (Opus)."""
        self.emitter.activity_update("Classifying research needs")

        prompt = f"""Classify this research task into one of four categories based on what
information sources are needed to accomplish the downstream task.

REQUIREMENTS:
{requirements}

RESEARCH SCOPE:
{scope}

CATEGORIES:
1. NO RESEARCH NEEDED — A sufficiently advanced model can accomplish this task using
   only its training knowledge. No project-specific or current external information required.
   Examples: "add two numbers in Python", "implement quicksort", "create a hello world"

2. PROJECT INFORMATION ONLY — Requires understanding of this specific codebase but no
   external/current information. The model's training knowledge about languages, frameworks,
   and patterns is sufficient for everything else.
   Examples: "understand error handling patterns in this codebase", "find where X is defined"

3. WEB INFORMATION ONLY — Requires current external information (APIs, libraries, best
   practices) but no project-specific knowledge. Could be answered for any project.
   Examples: "research current JWT best practices", "find the latest React 19 patterns"

4. BOTH PROJECT AND WEB — Requires both understanding this codebase AND current external
   information. Integration work that combines project patterns with external knowledge.
   Examples: "integrate OAuth2 into this codebase", "upgrade from library v1 to v2"

IMPORTANT: Choose the LOWEST applicable category. If the task can be done with model
knowledge alone, choose 1. If it only needs project info, choose 2. Only choose 3 or 4
when external information is genuinely required."""

        return await query(
            self.context,
            prompt,
            output_model=ClassificationResult,
            model="opus",
            tools=Tools.NONE,
        )

    # --- Step 2: Gather Project Information ---

    async def _gather_project_information(self, requirements: str, scope: str) -> None:
        """Gather project information following the gap-analysis pattern."""
        # 2a: Determine project info needs (Opus)
        self._insert_phase("Determine project info needs")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        needs = await self._determine_project_needs(requirements, scope)
        self._complete_phase(phase_idx, success=True)

        if not needs.needs:
            self.emitter.log_message("INFO", "No project info needs identified")
            return

        self.emitter.log_message("INFO", f"Identified {len(needs.needs)} project info needs")

        # 2b: Query document store for existing knowledge
        self._insert_phase("Query document store (project)")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        doc_results = await self._query_document_store(needs.needs, scope)
        self._complete_phase(phase_idx, success=True)

        # 2c: Identify gaps (Haiku)
        self._insert_phase("Identify project info gaps")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        gap_analysis = await self._identify_gaps(doc_results, requirements, scope, "project")
        self._complete_phase(phase_idx, success=True)

        if gap_analysis.sufficient:
            self.emitter.log_message("INFO", "Document store has sufficient project info")
            return

        # 2d: Explore project for gaps (Haiku)
        for gap in gap_analysis.gaps:
            phase_name = f"Explore: {gap[:INFO_NEED_SUMMARY_LEN]}"
            self._insert_phase(phase_name)
            phase_idx = self._get_current_phase_count() - 1
            self._start_phase(phase_idx)

            await self._explore_project_gap(gap, requirements, scope)
            self._complete_phase(phase_idx, success=True)

    async def _determine_project_needs(self, requirements: str, scope: str) -> InfoNeedsList:
        """Determine what project information is needed (Opus)."""
        self.emitter.activity_update("Determining project information needs")

        prompt = f"""Determine what project-specific information is needed to accomplish this task.

REQUIREMENTS:
{requirements}

RESEARCH SCOPE:
{scope}

PROJECT INFORMATION includes:
- Source file locations and organization
- Available types, functions, classes
- Existing patterns and conventions
- Configuration and build setup
- Dependencies between modules

Return a list of specific information needs. Each need should be:
- Concrete and answerable from the codebase
- Necessary for accomplishing the task (not nice-to-have)
- Distinct from other needs (no overlap)

Return an empty list if no project information is needed."""

        return await query(
            self.context,
            prompt,
            output_model=InfoNeedsList,
            model="opus",
            tools=Tools.NONE,
        )

    # --- Step 3: Gather Web Information ---

    async def _gather_web_information(self, requirements: str, scope: str) -> None:
        """Gather web information following the gap-analysis pattern."""
        # 3a: Determine web info needs (Opus)
        self._insert_phase("Determine web info needs")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        needs = await self._determine_web_needs(requirements, scope)
        self._complete_phase(phase_idx, success=True)

        if not needs.needs:
            self.emitter.log_message("INFO", "No web info needs identified")
            return

        self.emitter.log_message("INFO", f"Identified {len(needs.needs)} web info needs")

        # 3b: Query document store for existing knowledge
        self._insert_phase("Query document store (web)")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        doc_results = await self._query_document_store(needs.needs, scope)
        self._complete_phase(phase_idx, success=True)

        # 3c: Identify gaps (Haiku)
        self._insert_phase("Identify web info gaps")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        gap_analysis = await self._identify_gaps(doc_results, requirements, scope, "web")
        self._complete_phase(phase_idx, success=True)

        if gap_analysis.sufficient:
            self.emitter.log_message("INFO", "Document store has sufficient web info")
            return

        # 3d: Web search for gaps (Haiku)
        for gap in gap_analysis.gaps:
            phase_name = f"Search: {gap[:INFO_NEED_SUMMARY_LEN]}"
            self._insert_phase(phase_name)
            phase_idx = self._get_current_phase_count() - 1
            self._start_phase(phase_idx)

            await self._search_web_gap(gap, requirements, scope)
            self._complete_phase(phase_idx, success=True)

    async def _determine_web_needs(self, requirements: str, scope: str) -> InfoNeedsList:
        """Determine what external/web information is needed (Opus)."""
        self.emitter.activity_update("Determining web information needs")

        # Get existing project findings to inform web needs
        reader = self.create_reader()
        existing = await reader.query(context=f"All findings for: {scope}")
        existing_section = f"\nEXISTING PROJECT FINDINGS:\n{existing}" if existing else ""

        prompt = f"""Determine what external/web information is needed to accomplish this task.

REQUIREMENTS:
{requirements}

RESEARCH SCOPE:
{scope}
{existing_section}

EXTERNAL INFORMATION includes:
- Current API documentation
- Library/framework best practices
- Security recommendations
- Algorithm details not in model training
- Recent changes or deprecations

Return a list of specific information needs. Each need should be:
- Require current external information (not just model knowledge)
- Necessary for accomplishing the task (not nice-to-have)
- Distinct from other needs (no overlap)

Consider existing project findings — if the project uses specific technologies,
you may need web information about those technologies.

Return an empty list if no external information is needed."""

        return await query(
            self.context,
            prompt,
            output_model=InfoNeedsList,
            model="opus",
            tools=Tools.NONE,
        )

    # --- Shared helpers for gap analysis ---

    async def _query_document_store(
        self, needs: list[InfoNeed], scope: str
    ) -> DocumentStoreQueryResult:
        """Query document store for all info needs."""
        self.emitter.activity_update("Querying document store")

        reader = self.create_reader()
        needs_text = "\n".join(f"- {n.need}" for n in needs)

        # Query the document store
        all_findings = await reader.query(
            context=f"All information relevant to: {scope}. Looking for: {needs_text}"
        )

        # Have Haiku assess completeness
        assessment_prompt = f"""Assess how well these findings satisfy the information needs.

INFORMATION NEEDS:
{needs_text}

AVAILABLE FINDINGS:
{all_findings if all_findings else "(no findings in document store)"}

For each need, assess:
- found: Is there any relevant information?
- completeness: "complete" (fully answered), "partial" (some info), "none" (nothing)
- content: The relevant content if found
- missing_aspects: What's still needed (for partial matches)"""

        return await query(
            self.context,
            assessment_prompt,
            output_model=DocumentStoreQueryResult,
            model="haiku",
            tools=Tools.NONE,
        )

    async def _identify_gaps(
        self,
        doc_results: DocumentStoreQueryResult,
        requirements: str,
        scope: str,
        info_type: str,
    ) -> GapAnalysisResult:
        """Identify what gaps remain after querying document store (Haiku)."""
        self.emitter.activity_update(f"Identifying {info_type} information gaps")

        matches_text = "\n".join(
            f"- {m.info_need}: {m.completeness}"
            + (f" (missing: {', '.join(m.missing_aspects)})" if m.missing_aspects else "")
            for m in doc_results.matches
        )

        prompt = f"""Analyze what information gaps remain and whether more research is needed.

REQUIREMENTS:
{requirements}

SCOPE: {scope}

DOCUMENT STORE RESULTS:
{matches_text}

TASK: Determine if the information gathered so far is sufficient for a capable model
to accomplish the downstream task described in the requirements/scope.

For gaps:
- List specific information still needed
- Focus on gaps that would cause wrong decisions if not filled
- Do not list nice-to-have information

Set sufficient=true if:
- All critical information needs are satisfied (complete or partial with minor gaps)
- A capable model could accomplish the task without additional {info_type} research

Set sufficient=false if:
- Critical information is missing that would cause wrong decisions
- More {info_type} research is needed before proceeding"""

        return await query(
            self.context,
            prompt,
            output_model=GapAnalysisResult,
            model="haiku",
            tools=Tools.NONE,
        )

    async def _explore_project_gap(self, gap: str, requirements: str, scope: str) -> None:
        """Explore the project to fill a specific information gap (Haiku)."""
        self.emitter.activity_update(f"Exploring: {gap[:INFO_NEED_SUMMARY_LEN]}...")

        prompt = f"""Explore the codebase to gather information about: {gap}

CONTEXT:
- Requirements: {requirements}
- Scope: {scope}

EXPLORATION INSTRUCTIONS:
1. Use Read, Glob, and Grep to find relevant code
2. Be thorough but focused on this specific gap
3. Record EXHAUSTIVE results — if you find X in specific locations, confirm those are the ONLY locations
4. Record negative results explicitly if you find nothing

RECORDING INSTRUCTIONS:
After exploring, use record_project_information to record your findings:
1. Include the gap topic in the context
2. Record observations only — no recommendations
3. The librarian will organize the findings"""

        writer = self.create_writer()
        await query(
            self.context,
            prompt,
            output_model=ExplorationResult,
            model="haiku",
            tools=PROJECT_EXPLORATION_TOOLS | INTEGRATION_TOOLS,
            doc_scope=writer,
        )

    async def _search_web_gap(self, gap: str, requirements: str, scope: str) -> None:
        """Search the web to fill a specific information gap (Haiku)."""
        self.emitter.activity_update(f"Searching: {gap[:INFO_NEED_SUMMARY_LEN]}...")

        prompt = f"""Search the web to gather information about: {gap}

CONTEXT:
- Requirements: {requirements}
- Scope: {scope}

SEARCH INSTRUCTIONS:
1. Use WebSearch or Perplexity to find current information
2. Focus on authoritative sources (official docs, reputable blogs)
3. Extract specific, actionable information
4. Note any version-specific details

RECORDING INSTRUCTIONS:
After searching, use record_project_information to record your findings:
1. Include the gap topic in the context
2. Record facts only — no opinions
3. Include source URLs for verification
4. The librarian will organize the findings"""

        writer = self.create_writer()
        await query(
            self.context,
            prompt,
            output_model=ExplorationResult,
            model="haiku",
            tools=WEB_SEARCH_TOOLS | INTEGRATION_TOOLS,
            doc_scope=writer,
        )

    # --- Phase management ---

    def _insert_phase(self, name: str) -> None:
        """Insert a new phase at the end."""
        assert self.state.current_execution is not None
        ce = self.state.current_execution

        from ..state import PhaseInfo

        ce.phases.append(PhaseInfo(name=name))
        self._emit_phases()

    def _get_current_phase_count(self) -> int:
        """Get the current number of phases."""
        assert self.state.current_execution is not None
        return len(self.state.current_execution.phases)

    def _emit_phases(self) -> None:
        """Emit phase update event to refresh TUI."""
        assert self.state.current_execution is not None
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )
