"""ResearchTask: Objective-driven research with automatic scope calibration.

Uses a categorization-first approach to calibrate research depth:

1. Classification (Opus) - Categorize into 4 types based on information needs
2. Category 1: No research needed - exit immediately
3. Category 2: Project information only - explore codebase
4. Category 3: Web information only - search external sources
5. Category 4: Both - sequential (project first, then web)

Each category delegates gap-filling to the ResearchService.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..agent import Tools, query
from ..services.research import (
    ResearchScope,
    research_query,
)
from ..state import TaskStatus
from .base import BaseTask, TaskExecutionResult

# --- Schemas ---


class InfoNeed(BaseModel):
    """A specific information need for research."""

    need: str = Field(description="What information is needed")
    rationale: str = Field(description="Why this information is necessary for the task")


class InfoNeedsList(BaseModel):
    """Output of info needs determination step."""

    needs: list[InfoNeed] = Field(default_factory=list)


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
            result = await reader.query(context="Any research findings recorded")
            has_findings = bool(result.extract and result.extract.strip())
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
information sources are needed to answer the RESEARCH SCOPE below.

RESEARCH SCOPE (classify based on this):
{scope}

BACKGROUND CONTEXT (for reference only — do not classify based on this):
{requirements}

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
        """Gather project information via ResearchService."""
        # Determine project info needs (Opus)
        self._insert_phase("Determine project info needs")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        needs = await self._determine_project_needs(requirements, scope)
        self._complete_phase(phase_idx, success=True)

        if not needs.needs:
            self.emitter.log_message("INFO", "No project info needs identified")
            return

        self.emitter.log_message("INFO", f"Identified {len(needs.needs)} project info needs")

        # Compose a single composite question with all needs + context
        needs_list = "\n".join(f"- {n.need}" for n in needs.needs)
        composite = (
            f"Requirements: {requirements}\nScope: {scope}\n\nInformation needs:\n{needs_list}"
        )

        self._insert_phase("Research project info needs")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        result = await research_query(
            self.context,
            self.emitter,
            question=composite,
            scope=ResearchScope.PROJECT,
            writer=self.create_writer(),
        )
        self.emitter.log_message("INFO", f"Project research: {result.gaps_filled} gaps filled")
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
        """Gather web information via ResearchService."""
        # Determine web info needs (Opus)
        self._insert_phase("Determine web info needs")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        needs = await self._determine_web_needs(requirements, scope)
        self._complete_phase(phase_idx, success=True)

        if not needs.needs:
            self.emitter.log_message("INFO", "No web info needs identified")
            return

        self.emitter.log_message("INFO", f"Identified {len(needs.needs)} web info needs")

        # Compose a single composite question with all needs + context
        needs_list = "\n".join(f"- {n.need}" for n in needs.needs)
        composite = (
            f"Requirements: {requirements}\nScope: {scope}\n\nInformation needs:\n{needs_list}"
        )

        self._insert_phase("Research web info needs")
        phase_idx = self._get_current_phase_count() - 1
        self._start_phase(phase_idx)

        result = await research_query(
            self.context,
            self.emitter,
            question=composite,
            scope=ResearchScope.WEB,
            writer=self.create_writer(),
        )
        self.emitter.log_message("INFO", f"Web research: {result.gaps_filled} gaps filled")
        self._complete_phase(phase_idx, success=True)

    async def _determine_web_needs(self, requirements: str, scope: str) -> InfoNeedsList:
        """Determine what external/web information is needed (Opus)."""
        self.emitter.activity_update("Determining web information needs")

        # Get existing project findings to inform web needs
        reader = self.create_reader()
        existing_result = await reader.query(context=f"All findings for: {scope}")
        existing = existing_result.extract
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
