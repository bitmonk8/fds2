"""ExploreTask: Codebase investigation via Claude Code tools."""

from __future__ import annotations

from typing import ClassVar

from ..documents import DocumentType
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
