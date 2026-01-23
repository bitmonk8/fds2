"""Base class for discovery tasks (Explore, Research, Design).

Discovery tasks share a common execution pattern:
1. Build prompt with requirements and visible context
2. Execute query via agent
3. Write output document (NEW_FINDINGS.md or NEW_DESIGN.md)
4. Verify output via separate agent session
5. Return result

This base class extracts the common logic, requiring subclasses to define:
- execute_model: Which model to use for execution
- verify_model: Which model to use for verification
- document_type: Which document type to produce
- _build_execute_prompt(): How to build the execution prompt
- _build_verification_prompt(): How to build the verification prompt
- _format_output(): How to format raw output into document
"""

from __future__ import annotations

from abc import abstractmethod
from typing import Any

from ..documents import read_document, write_document
from ..schemas import FindingsOutput, VerificationResult, get_output_format
from ..state import TaskStatus
from .base import BaseTask, TaskExecutionResult


class DiscoveryTask(BaseTask):
    """Base class for discovery tasks (Explore, Research, Design).

    Subclasses must define:
    - execute_model: str - Model shorthand for execution ("sonnet", "opus", "haiku")
    - verification_model: str - Model shorthand for verification
    - document_type: str - DocumentType constant (NEW_FINDINGS or NEW_DESIGN)
    - task_verb: str - Verb for activity messages (e.g., "Exploring", "Researching")
    - document_title: str - Title prefix for document (e.g., "Findings", "Design")
    - structure_markers: tuple[str, ...] - Markers indicating proper structure

    Subclasses may override:
    - execute_allowed_tools: Tools available during execution (None = all tools)
    - verify_allowed_tools: Tools available during verification (default: no tools)
    - _get_output_format(): JSON schema for structured output
    - _format_structured_output(): Convert structured output to document
    """

    # Subclasses must override these
    execute_model: str
    verification_model: str
    document_type: str
    task_verb: str
    document_title: str = "Findings"  # Default for most discovery tasks
    structure_markers: tuple[str, ...] = ("## Summary", "# Findings")

    # Tool permissions - subclasses override as needed
    # None = use default (all tools), [] = no tools, [...] = specific tools only
    execute_allowed_tools: list[str] | None = None
    verify_allowed_tools: list[str] | None = []  # Default: no tools for verification

    # Permission modes - subclasses override as needed
    # Use "default" when allowed_tools=[] must be respected (bypassPermissions ignores it)
    # Use None to inherit factory default (bypassPermissions)
    execute_permission_mode: str | None = None
    verify_permission_mode: str | None = None  # Default: inherit from factory

    async def execute(self) -> TaskExecutionResult:
        """Execute discovery task.

        Returns TaskExecutionResult with:
        - success: True if task completed successfully
        - status: COMPLETED or FAILED
        - documents_produced: True if document was written
        - error_message: Error description if failed

        Phases: [0] Exploring/Researching/Designing, [1] Verifying
        """
        try:
            # Phase 0: Main execution (Exploring/Researching/Designing)
            self._start_phase(0)
            self.emitter.activity_update(f"{self.task_verb}: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Build prompt for execution
            prompt = self._build_execute_prompt(requirements, visible_docs)

            # Execute session with structured output
            # Pass permission_mode only if explicitly set (None = use factory default)
            create_kwargs: dict[str, Any] = {
                "model": self.execute_model,
                "output_format": self._get_output_format(),
                "allowed_tools": self.execute_allowed_tools,
            }
            if self.execute_permission_mode is not None:
                create_kwargs["permission_mode"] = self.execute_permission_mode

            async with self.agent_factory.create_agent(**create_kwargs) as agent:
                result = await agent.query(prompt)

            # Emit structured output event for logging/display
            self.emitter.structured_output(self._get_output_type(), result)

            # Format structured output into document content for disk
            output_content = self._format_structured_output(result)
            write_document(
                self.project_root, self.state, self.task, self.document_type, output_content
            )
            self._complete_phase(0, success=True)

            # Phase 1: Verify output
            self._start_phase(1)
            verify_success, verify_error = await self.verify()
            if not verify_success:
                self._complete_phase(1, success=False)
                # Keep partial findings for planner to react to (don't delete)
                # The document may contain useful partial information
                return TaskExecutionResult(
                    success=False,
                    status=TaskStatus.FAILED,
                    documents_produced=True,  # Document exists, even if incomplete
                    error_message=verify_error,
                )
            self._complete_phase(1, success=True)

            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=True,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"{self.task_verb} failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, str | None]:
        """Verify output is useful and complete using structured output.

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

            # Ask agent to review with structured output (fresh session for objective evaluation)
            # Verification agents have no tools - pure reasoning over provided output
            # Pass permission_mode only if explicitly set (None = use factory default)
            verify_kwargs: dict[str, Any] = {
                "model": self.verification_model,
                "output_format": get_output_format(VerificationResult),
                "allowed_tools": self.verify_allowed_tools,
            }
            if self.verify_permission_mode is not None:
                verify_kwargs["permission_mode"] = self.verify_permission_mode

            async with self.agent_factory.create_agent(**verify_kwargs) as agent:
                result = await agent.query(verification_prompt)

            # Parse structured verification result
            verification = VerificationResult.model_validate(result)
            if verification.is_success():
                return True, None
            else:
                return False, f"Output incomplete or not useful: {verification.get_message()}"

        except Exception as e:
            return False, f"Verification failed: {e}"

    @abstractmethod
    def _build_execute_prompt(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Build prompt for task execution.

        Args:
            requirements: Requirements document content
            visible_docs: Dict of visible document name -> content

        Returns:
            Prompt string for the execution agent
        """
        pass

    @abstractmethod
    def _build_verification_prompt(self, output: str) -> str:
        """Build prompt for verifying output.

        Args:
            output: The document content to verify

        Returns:
            Prompt string for the verification agent
        """
        pass

    def _get_output_format(self) -> dict[str, Any]:
        """Get JSON schema for structured output.

        Default returns findings schema. Design tasks override
        to return design schema.

        Returns:
            Dict suitable for agent_factory.create_agent(output_format=...)
        """
        return get_output_format(FindingsOutput)

    def _get_output_type(self) -> str:
        """Get output type string for structured output event.

        Default returns "findings". Subclasses override for their type.

        Returns:
            Output type string (e.g., "findings", "design")
        """
        return "findings"

    def _format_structured_output(self, result: dict[str, Any]) -> str:
        """Format structured output into document content.

        Default formats as findings document. Design tasks override
        to format as design document.

        Args:
            result: Parsed JSON from structured output

        Returns:
            Markdown document content
        """
        findings = FindingsOutput.model_validate(result)
        return findings.format_as_document()

    def _format_visible_docs(self, visible_docs: dict[str, str]) -> str:
        """Format visible documents for inclusion in prompts."""
        if not visible_docs:
            return ""

        docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
        for doc_name, doc_content in visible_docs.items():
            docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"
        return docs_section

    def _format_requirements(self, requirements: str) -> str:
        """Format requirements for inclusion in prompts."""
        if not requirements:
            return ""
        return f"\n\nREQUIREMENTS:\n{requirements}\n"
