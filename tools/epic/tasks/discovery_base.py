"""Base class for discovery tasks (Explore, Research, Design).

Discovery tasks share a common execution pattern:
1. Build prompt with requirements and visible context
2. Execute query via agent
3. Write output document (NEW_FINDINGS.md or NEW_DESIGN.md)
4. Verify output via separate agent session
5. If verification fails and _refine() is implemented, refine and re-verify
6. Return result

This base class extracts the common logic, requiring subclasses to define:
- execute_model: Which model to use for execution
- verification_model: Which model to use for verification
- document_type: Which document type to produce
- allowed_tools: Which tools the execution agent can use
- _build_execute_prompt(): How to build the execution prompt
- _build_verification_prompt(): How to build the verification prompt

Optionally, subclasses can override:
- _refine(): Implement refinement logic to enable verify/refine loop
"""

from __future__ import annotations

import hashlib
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
    - allowed_tools: list[str] - Tools available during execution (abstract property)

    Subclasses may override:
    - document_title: str - Title prefix for document (default: "Findings")
    - structure_markers: tuple[str, ...] - Markers indicating proper structure
    - _get_output_format(): JSON schema for structured output
    - _format_structured_output(): Convert structured output to document
    - _refine(): Enable verify/refine loop by implementing refinement logic
    """

    # Subclasses must override these
    execute_model: str
    verification_model: str
    document_type: str
    task_verb: str
    document_title: str = "Findings"  # Default for most discovery tasks
    structure_markers: tuple[str, ...] = ("## Summary", "# Findings")

    # Refinement loop configuration
    MAX_REFINE_ATTEMPTS = 10  # Safety limit
    ESCALATION_THRESHOLD = 1  # Use stronger model after first failure

    @property
    @abstractmethod
    def allowed_tools(self) -> list[str]:
        """Tools available during execution. Subclasses must override.

        Returns:
            List of tool names. Use [] for no tools.
        """
        pass

    @property
    def mcp_servers(self) -> dict[str, dict] | None:
        """MCP server configurations for execution.

        Subclasses can override to provide MCP server configs.
        Default returns None (no MCP servers).

        Returns:
            Dict of server configs or None.
        """
        return None

    async def execute(self) -> TaskExecutionResult:
        """Execute discovery task with optional verify/refine loop.

        Returns TaskExecutionResult with:
        - success: True if task completed successfully
        - status: COMPLETED or FAILED
        - documents_produced: True if document was written
        - error_message: Error description if failed

        Phases (initial): [0] Exploring/Researching/Designing, [1] Verifying
        Dynamic phases (on failure): Refine N, Re-verify N
        """
        try:
            # Initialize refinement state
            self._refine_count = 0
            self._seen_states: set[str] = set()
            self._next_phase_idx = 2  # After initial verify phase

            # Phase 0: Main execution (Exploring/Researching/Designing)
            self._start_phase(0)
            self.emitter.activity_update(f"{self.task_verb}: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Build prompt for execution
            prompt = self._build_execute_prompt(requirements, visible_docs)

            # Execute session with structured output
            async with self.agent_factory.create_agent(
                model=self.execute_model,
                output_format=self._get_output_format(),
                allowed_tools=self.allowed_tools,
                mcp_servers=self.mcp_servers,
            ) as agent:
                result = await agent.query(prompt)

            # Emit structured output event for logging/display
            self.emitter.structured_output(self._get_output_type(), result)

            # Format structured output into document content for disk
            output_content = self._format_structured_output(result)
            write_document(
                self.project_root, self.state, self.task, self.document_type, output_content
            )
            self._complete_phase(0, success=True)

            # Record initial document state for cycle detection
            self._seen_states.add(self._get_document_hash())

            # Phase 1: Verify output
            self._start_phase(1)
            verify_success, verify_error = await self.verify()

            if verify_success:
                self._complete_phase(1, success=True)
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )

            # Verification failed - check if refinement is supported
            self._complete_phase(1, success=False)

            if not self._supports_refinement():
                # No refinement - return failure (preserves existing behavior)
                return TaskExecutionResult(
                    success=False,
                    status=TaskStatus.FAILED,
                    documents_produced=True,
                    error_message=verify_error,
                )

            # Enter refinement loop
            return await self._run_refinement_loop(verify_error, requirements, visible_docs)

        except Exception as e:
            self.emitter.log_message("ERROR", f"{self.task_verb} failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )

    async def _run_refinement_loop(
        self,
        initial_error: str | None,
        requirements: str,
        visible_docs: dict[str, str],
    ) -> TaskExecutionResult:
        """Run verify/refine loop until success, cycle detected, or max attempts.

        Args:
            initial_error: Error from initial verification failure
            requirements: Requirements document content
            visible_docs: Visible context from ancestor tasks

        Returns:
            TaskExecutionResult indicating success or failure
        """
        verify_error = initial_error

        for attempt in range(1, self.MAX_REFINE_ATTEMPTS + 1):
            self.emitter.activity_update(f"Refine attempt {attempt}")

            # Insert and run "Refine N" phase
            self._refine_count += 1
            refine_phase_name = f"Refine {self._refine_count}"
            assert self.state.current_execution is not None
            refine_idx = self.state.current_execution.insert_phase_after(
                self._next_phase_idx - 1, refine_phase_name
            )
            self._next_phase_idx = refine_idx + 1
            self._emit_phases()

            self._start_phase(refine_idx)
            await self._refine(verify_error, requirements, visible_docs)
            self._complete_phase(refine_idx, success=True)

            # Cycle detection: check if document returned to a previous state
            doc_hash = self._get_document_hash()
            if doc_hash in self._seen_states:
                self.emitter.log_message(
                    "ERROR", "Cycle detected: document returned to a previously seen state"
                )
                return TaskExecutionResult(
                    success=False,
                    status=TaskStatus.FAILED,
                    documents_produced=True,
                    error_message="Refinement cycle detected (document returned to previous state)",
                )
            self._seen_states.add(doc_hash)

            # Insert and run "Re-verify N" phase
            reverify_phase_name = f"Re-verify {self._refine_count}"
            reverify_idx = self.state.current_execution.insert_phase_after(
                self._next_phase_idx - 1, reverify_phase_name
            )
            self._next_phase_idx = reverify_idx + 1
            self._emit_phases()

            self._start_phase(reverify_idx)
            verify_success, verify_error = await self.verify()

            if verify_success:
                self._complete_phase(reverify_idx, success=True)
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )

            self._complete_phase(reverify_idx, success=False)
            # Loop continues with new verify_error

        # Max attempts reached
        return TaskExecutionResult(
            success=False,
            status=TaskStatus.FAILED,
            documents_produced=True,
            error_message=f"Verification failed after {self.MAX_REFINE_ATTEMPTS} refinement attempts",
        )

    async def verify(self) -> tuple[bool, str | None]:
        """Verify output is useful and complete using structured output.

        Verification uses no tools - pure reasoning over the produced document.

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

            # Fresh session for objective evaluation - no tools, just reasoning
            async with self.agent_factory.create_agent(
                model=self.verification_model,
                output_format=get_output_format(VerificationResult),
                allowed_tools=[],
            ) as agent:
                result = await agent.query(verification_prompt)

            # Parse structured verification result
            verification = VerificationResult.model_validate(result)
            if verification.is_success():
                return True, None
            else:
                return False, f"Output incomplete or not useful: {verification.get_message()}"

        except Exception as e:
            return False, f"Verification failed: {e}"

    def _supports_refinement(self) -> bool:
        """Check if this task supports refinement.

        Subclasses that implement _refine() should override this to return True.
        Default is False to preserve existing behavior for tasks that don't
        implement refinement (e.g., ResearchTask).
        """
        return False

    async def _refine(
        self,
        verification_feedback: str | None,
        requirements: str,
        visible_docs: dict[str, str],
    ) -> None:
        """Refine the document based on verification feedback.

        Subclasses that support refinement must override this method AND
        _supports_refinement() to return True.

        Args:
            verification_feedback: Error message from verification
            requirements: Requirements document content
            visible_docs: Visible context from ancestor tasks
        """
        raise NotImplementedError("Subclass must implement _refine() to enable refinement")

    def _emit_phases(self) -> None:
        """Emit phase update event to refresh TUI."""
        assert self.state.current_execution is not None
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )

    def _get_document_hash(self) -> str:
        """Get a hash of the current document content for cycle detection."""
        content = read_document(self.project_root, self.state, self.task, self.document_type)
        if content is None:
            content = ""
        return hashlib.sha256(content.encode()).hexdigest()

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
