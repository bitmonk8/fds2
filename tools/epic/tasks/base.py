"""Base task class for all task types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from ..agent import AgentConfigFactory, query, simple_query
from ..documents import (
    DocumentInsertion,
    DocumentType,
    DocumentUpdate,
    apply_document_insertions,
    apply_document_updates,
    filter_findings_docs,
    format_findings_docs,
    read_document,
)
from ..event_emitter import EventEmitter
from ..schemas import get_output_format
from ..state import EpicState, Task, TaskStatus


class DiscoveryCategory(str, Enum):
    """Classification of implementation discoveries."""

    OBSERVATION = "observation"
    NEW_WORK = "new_work"
    DESIGN_INVALIDATED = "design_invalidated"
    KNOWLEDGE_GAP = "knowledge_gap"
    SCOPE_EXCEEDED = "scope_exceeded"


class DiscoveryItem(BaseModel):
    """A single discovery made during implementation."""

    summary: str = Field(description="What was discovered")
    category: DiscoveryCategory = Field(
        description=(
            "observation=informational only (no replan), "
            "new_work=new tasks needed, "
            "design_invalidated=design assumptions broken, "
            "knowledge_gap=critical unknowns found, "
            "scope_exceeded=actual changes exceed planner estimates (immediate replan)"
        )
    )


@dataclass
class TaskExecutionResult:
    """Result of task execution."""

    success: bool
    status: TaskStatus
    documents_produced: bool  # True if FINDINGS.md or DESIGN.md was created/updated
    error_message: str | None = None
    discoveries: list[DiscoveryItem] = field(default_factory=list)


class BaseTask(ABC):
    """Base class for all task types."""

    # Subclasses must define their execution phases for TUI display
    PHASES: ClassVar[list[str]] = ["Executing"]

    def __init__(
        self,
        state: EpicState,
        task: Task,
        project_root: Path,
        config_factory: AgentConfigFactory,
        emitter: EventEmitter,
    ):
        self.state = state
        self.task = task
        self.project_root = project_root
        self.config_factory = config_factory
        self.emitter = emitter

    @abstractmethod
    async def execute(self) -> TaskExecutionResult:
        """Execute the task.

        Returns TaskExecutionResult with:
        - success: True if task completed successfully
        - status: Final task status (COMPLETED, FAILED)
        - documents_produced: True if NEW_*.md files were created
        - error_message: Optional error description if failed
        """
        pass

    @abstractmethod
    async def verify(self) -> tuple[bool, str | None]:
        """Verify task output.

        Returns (success, error_message).
        """
        pass

    def get_visible_context(self) -> dict[str, str]:
        """Get visible context for this task (self + ancestors)."""
        from ..documents import get_visible_documents

        return get_visible_documents(self.state, self.task, self.project_root)

    def get_requirements(self) -> str:
        """Get requirements document content."""
        req_path = self.project_root / self.state.requirements_path
        if req_path.exists():
            return req_path.read_text(encoding="utf-8")
        return ""

    def _format_docs_section(self, visible_docs: dict[str, str]) -> str:
        """Format visible documents for prompt."""
        if not visible_docs:
            return ""

        docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
        for doc_name, doc_content in visible_docs.items():
            docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"
        return docs_section

    def _start_phase(self, phase_index: int) -> None:
        """Mark a phase as in_progress and emit event.

        Args:
            phase_index: Index of the phase to start (0-based)
        """
        if self.state.current_execution is None:
            return
        self.state.current_execution.start_phase(phase_index)
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=phase_index,
        )

    def _complete_phase(self, phase_index: int, success: bool = True) -> None:
        """Mark a phase as completed/failed and emit event.

        Args:
            phase_index: Index of the phase to complete (0-based)
            success: True if phase completed successfully
        """
        if self.state.current_execution is None:
            return
        self.state.current_execution.complete_phase(phase_index, success)
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )

    async def _update_findings_documents(self, context_section: str) -> None:
        """Update ancestor findings documents to correct stale information.

        After tasks change or verify reality, findings documents may contain
        stale references. This queries Haiku to identify and fix them.

        Args:
            context_section: Caller-specific context describing what changed
                (e.g., implementation summary or verification results).
        """
        visible_docs = self.get_visible_context()
        if not visible_docs:
            return

        findings_docs = filter_findings_docs(visible_docs)
        if not findings_docs:
            return

        docs_text = format_findings_docs(findings_docs)

        prompt = f"""Review these findings documents and identify any statements that are now
incorrect based on the changes described below.

{context_section}

FINDINGS DOCUMENTS:
{docs_text}

For each incorrect statement, provide:
- The document it's in (use the document key, e.g., "findings_abc123")
- The incorrect text (old_text)
- The corrected text (new_text), or empty string to delete a stale reference

Only flag statements that are FACTUALLY WRONG based on current reality
(e.g., references to things that have been renamed, moved, or no longer exist).
Do not flag stylistic issues or add new information."""

        try:
            result = await query(
                self.config_factory,
                prompt,
                model="sonnet",
                output_format=get_output_format(DocumentUpdate),
            )

            update = DocumentUpdate.model_validate(result)
            if update.no_updates_needed or not update.updates:
                return

            apply_document_updates(
                update.updates, self.state, self.project_root, log_fn=self.emitter.log_message
            )
        except Exception as e:
            # Document update is best-effort - don't fail the task
            self.emitter.log_message("WARNING", f"Document update failed (non-fatal): {e}")

    async def _try_integrate_into_parent(self, doc_type: str) -> None:
        """Integrate this task's document into the parent's FINDINGS.md (best-effort).

        Args:
            doc_type: DocumentType constant for the document to read from this task.
        """
        doc = read_document(self.project_root, self.state, self.task, doc_type)
        if doc:
            await self._integrate_findings(doc)

    async def _integrate_findings(self, new_information: str) -> None:
        """Integrate new findings into the parent task's FINDINGS.md.

        After discovery tasks (RESEARCH, DESIGN) produce findings, this
        integrates them into the immediate parent's FINDINGS.md rather than
        leaving knowledge isolated in task-local documents.

        Constrained to: immediate parent only, append-at-end-of-section only.

        Args:
            new_information: Summary of new findings to integrate.
        """
        parent = self.state.get_parent(self.task)
        if not parent:
            return

        parent_findings = read_document(
            self.project_root, self.state, parent, DocumentType.FINDINGS
        )
        if not parent_findings:
            return

        doc_key = f"findings_{parent.id}"

        prompt = f"""You have new information from a child task that should be integrated into
the parent task's FINDINGS.md document.

NEW INFORMATION:
{new_information}

PARENT FINDINGS DOCUMENT ({doc_key}):
{parent_findings}

Identify the most appropriate existing section in the parent document where
this new information belongs. Provide insertions to append new information
at the end of that section.

Rules:
- Only append to an EXISTING section (use the exact markdown heading line as section_heading).
- Do NOT create new sections or headings.
- Do NOT duplicate information already present in the document.
- Keep inserted text concise and factual.
- If the new information is already covered, set no_insertions_needed=true.
- Use the document key "{doc_key}" as the document field."""

        try:
            result = await simple_query(
                self.config_factory,
                prompt,
                output_format=get_output_format(DocumentInsertion),
            )

            insertion = DocumentInsertion.model_validate(result)
            if insertion.no_insertions_needed or not insertion.insertions:
                return

            applied = apply_document_insertions(
                insertion.insertions,
                self.state,
                self.project_root,
                log_fn=self.emitter.log_message,
            )
            if applied > 0:
                self.emitter.log_message(
                    "INFO", f"Integrated {applied} finding(s) into parent {parent.id}"
                )
        except Exception as e:
            # Integration is best-effort - don't fail the task
            self.emitter.log_message("WARNING", f"Findings integration failed (non-fatal): {e}")
