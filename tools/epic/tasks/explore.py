"""ExploreTask: Codebase investigation via Claude Code tools."""

from __future__ import annotations

from typing import ClassVar

from ..documents import DocumentType, read_document, write_document
from ..prompts import TASK_ROLES
from .discovery_base import DiscoveryTask


class ExploreTask(DiscoveryTask):
    """Explore codebase to gather context and understanding.

    Uses Claude Code tools to investigate existing code structure,
    patterns, and constraints. Produces NEW_FINDINGS.md with
    structured findings.
    """

    PHASES: ClassVar[list[str]] = ["Exploring", "Verifying"]

    execute_model = "sonnet"
    verification_model = "sonnet"
    document_type = DocumentType.NEW_FINDINGS
    task_verb = "Exploring"
    document_title = "Findings"
    structure_markers = ("## Summary", "# Findings")

    @property
    def allowed_tools(self) -> list[str]:
        """Read-only tools for codebase exploration - no editing allowed."""
        return ["Read", "Glob", "Grep", "LSP", "Task"]

    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for exploration session."""
        docs_section = self._format_visible_docs(visible_docs)
        requirements_section = self._format_requirements(requirements)

        return f"""You are executing an **EXPLORE** task.
{TASK_ROLES}

Explore the codebase to gather information needed for this task.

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

AVAILABLE TOOLS:
- Read, Glob, Grep: File reading and searching
- LSP: Language server for code navigation
- Task: Delegate sub-explorations

IMPORTANT:
- Focus on what's relevant to the task requirements
- Stop when you have sufficient context (don't over-explore)
- Produce structured findings, not stream-of-consciousness notes
- If you discover something that invalidates the current plan, note it clearly
- Preceding discovery task output is shown in VISIBLE CONTEXT above - reference it as needed
- Report findings as OBSERVATIONS only. Do NOT make planning suggestions or recommendations.

Begin exploration now."""

    def _build_verification_prompt(self, output: str) -> str:
        """Build prompt for verifying findings."""
        return f"""Review these exploration findings for completeness and usefulness.

TASK:
{self.task.description}

FINDINGS:
{output}

VERIFICATION CRITERIA:
1. Are the findings specific and actionable?
2. Is there sufficient context to inform design/implementation?
3. Are risks and constraints identified?
4. Are patterns and conventions documented?"""

    def _supports_refinement(self) -> bool:
        """ExploreTask supports refinement."""
        return True

    async def _refine(
        self,
        verification_feedback: str | None,
        requirements: str,
        visible_docs: dict[str, str],
    ) -> None:
        """Refine exploration based on verification feedback.

        Re-runs exploration with specific guidance about what was missing
        or incomplete, then updates the findings document.
        """
        self.emitter.activity_update(f"Refining exploration (attempt {self._refine_count})")

        # Read current findings
        current_findings = read_document(
            self.project_root, self.state, self.task, self.document_type
        )
        if current_findings is None:
            current_findings = "(no previous findings)"

        # Model escalation: sonnet for first attempt, opus after
        model = "opus" if self._refine_count > self.ESCALATION_THRESHOLD else "sonnet"

        docs_section = self._format_visible_docs(visible_docs)
        requirements_section = self._format_requirements(requirements)

        prompt = f"""You are refining an **EXPLORE** task that did not pass verification.
{TASK_ROLES}

TASK:
{self.task.description}
{requirements_section}
{docs_section}

PREVIOUS FINDINGS:
{current_findings}

VERIFICATION FEEDBACK (what was missing or insufficient):
{verification_feedback or "(no specific feedback)"}

Your job is to:
1. Address the specific issues raised in the verification feedback
2. Explore additional areas of the codebase as needed
3. Produce updated findings that resolve the verification issues

AVAILABLE TOOLS:
- Read, Glob, Grep: File reading and searching
- LSP: Language server for code navigation
- Task: Delegate sub-explorations

IMPORTANT:
- Focus on addressing the verification feedback
- Build on existing findings rather than starting from scratch
- Stop when the issues have been addressed
- Report findings as OBSERVATIONS only. Do NOT make planning suggestions.

Begin refined exploration now."""

        async with self.agent_factory.create_agent(
            model=model,
            output_format=self._get_output_format(),
            allowed_tools=self.allowed_tools,
        ) as agent:
            result = await agent.query(prompt)

        # Emit and write updated findings
        self.emitter.structured_output(self._get_output_type(), result)
        output_content = self._format_structured_output(result)
        write_document(self.project_root, self.state, self.task, self.document_type, output_content)
