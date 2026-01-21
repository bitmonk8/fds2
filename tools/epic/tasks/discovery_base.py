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
from typing import Optional

from .base import BaseTask, TaskExecutionResult
from ..state import TaskStatus
from ..documents import DocumentType, write_document, delete_document, read_document


class DiscoveryTask(BaseTask):
    """Base class for discovery tasks (Explore, Research, Design).

    Subclasses must define:
    - execute_model: str - Model shorthand for execution ("sonnet", "opus", "haiku")
    - verify_model: str - Model shorthand for verification
    - document_type: str - DocumentType constant (NEW_FINDINGS or NEW_DESIGN)
    - task_verb: str - Verb for activity messages (e.g., "Exploring", "Researching")
    """

    # Subclasses must override these
    execute_model: str
    verify_model: str
    document_type: str
    task_verb: str

    async def execute(self) -> TaskExecutionResult:
        """Execute discovery task.

        Returns TaskExecutionResult with:
        - success: True if task completed successfully
        - status: COMPLETED or FAILED
        - findings_produced: True if document was written
        - error_message: Error description if failed
        """
        from ..model_config import resolve_model

        try:
            self.emitter.activity_update(f"{self.task_verb}: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Build prompt for execution
            prompt = self._build_execute_prompt(requirements, visible_docs)

            # Execute session
            async with self.agent_factory.create_agent(model=resolve_model(self.execute_model)) as agent:
                result = await agent.query(prompt)

            # Write document first (before verification)
            output_content = self._format_output(result)
            write_document(
                self.project_root,
                self.task,
                self.document_type,
                output_content
            )

            # Verify output
            verify_success, verify_error = await self.verify()
            if not verify_success:
                # Delete incomplete output
                delete_document(self.project_root, self.task, self.document_type)
                return TaskExecutionResult(
                    success=False,
                    status=TaskStatus.FAILED,
                    findings_produced=False,
                    error_message=verify_error,
                )

            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                findings_produced=True,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"{self.task_verb} failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                findings_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, Optional[str]]:
        """Verify output is useful and complete.

        Returns (success, error_message).
        """
        from ..model_config import resolve_model

        try:
            self.emitter.activity_update(f"Verifying {self.task_verb.lower()} output...")

            # Read the output that was produced
            output = read_document(
                self.project_root,
                self.task,
                self.document_type
            )

            if not output:
                return False, f"No {self.document_type} document produced"

            # Build verification prompt
            verification_prompt = self._build_verification_prompt(output)

            # Ask agent to review (fresh session for objective evaluation)
            async with self.agent_factory.create_agent(model=resolve_model(self.verify_model)) as agent:
                result = await agent.query(verification_prompt)

            # Check response for approval
            result_upper = result.upper()
            if self._is_verified(result_upper):
                return True, None
            else:
                # Extract concern from response
                concern = result.strip()
                return False, f"Output incomplete or not useful: {concern}"

        except Exception as e:
            return False, f"Verification failed: {e}"

    def _is_verified(self, result_upper: str) -> bool:
        """Check if verification response indicates approval.

        Override in subclass for custom verification keywords.
        """
        return "VERIFIED" in result_upper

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

    @abstractmethod
    def _format_output(self, raw_output: str) -> str:
        """Format raw agent output into document structure.

        Args:
            raw_output: Raw text response from agent

        Returns:
            Formatted document content
        """
        pass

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
