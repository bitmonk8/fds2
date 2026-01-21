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
from ..constants import is_verification_success


class DiscoveryTask(BaseTask):
    """Base class for discovery tasks (Explore, Research, Design).

    Subclasses must define:
    - execute_model: str - Model shorthand for execution ("sonnet", "opus", "haiku")
    - verify_model: str - Model shorthand for verification
    - document_type: str - DocumentType constant (NEW_FINDINGS or NEW_DESIGN)
    - task_verb: str - Verb for activity messages (e.g., "Exploring", "Researching")
    - document_title: str - Title prefix for document (e.g., "Findings", "Design")
    - structure_markers: tuple[str, ...] - Markers indicating proper structure
    """

    # Subclasses must override these
    execute_model: str
    verify_model: str
    document_type: str
    task_verb: str
    document_title: str = "Findings"  # Default for most discovery tasks
    structure_markers: tuple[str, ...] = ("## Summary", "# Findings")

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
            if is_verification_success(result):
                return True, None
            else:
                # Extract concern from response
                concern = result.strip()
                return False, f"Output incomplete or not useful: {concern}"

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

    def _format_output(self, raw_output: str) -> str:
        """Format raw agent output into document structure.

        Default implementation wraps raw output in document template if
        it doesn't already have proper structure. Subclasses can override
        for custom formatting.

        Args:
            raw_output: Raw text response from agent

        Returns:
            Formatted document content
        """
        # If output already has proper structure, use as-is
        if any(marker in raw_output for marker in self.structure_markers):
            return raw_output

        # Otherwise, wrap in template
        return f"""# {self.document_title}: {self.task.description}

{raw_output}
"""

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
