"""VerifyTask: Verify conditions, run tests/build/lint, check success criteria."""

from __future__ import annotations

from typing import Any, ClassVar

from ..documents import DocumentType, write_document
from ..git_utils import run_command
from ..schemas import VerifyOutput, get_output_format
from ..state import TaskStatus
from .base import BaseTask, TaskExecutionResult


class VerifyTask(BaseTask):
    """Verify conditions and success criteria.

    VERIFY tasks are used for:
    - Intermediate verification checkpoints during an epic
    - Verifying specific conditions stated in the task description
    - Running build/lint/test and checking results
    - Checking success criteria from requirements

    Unlike IMPLEMENTATION tasks which have built-in verification loops,
    VERIFY tasks are standalone verification points that can be placed
    anywhere in the plan by the planner.

    Tools needed:
    - Bash (for running tests, build, lint)
    - Read (for checking file contents against criteria)
    - Grep (for pattern matching verification)
    """

    PHASES: ClassVar[list[str]] = ["Verifying"]

    # Timeouts for verification commands (seconds)
    BUILD_TIMEOUT = 300  # 5 minutes
    LINT_TIMEOUT = 300  # 5 minutes
    TEST_TIMEOUT = 600  # 10 minutes

    async def execute(self) -> TaskExecutionResult:
        """Execute verification task.

        Returns TaskExecutionResult with:
        - success: True if all verifications passed
        - status: COMPLETED or FAILED
        - documents_produced: True (always writes verification report)
        - error_message: Error description if failed
        """
        try:
            self.emitter.activity_update(f"Verifying: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Step 1: Run project verification (build/lint/test)
            project_results = self._run_project_verification()

            # Step 2: Verify task-specific criteria via agent
            criteria_results = await self._verify_criteria(requirements, visible_docs)

            # Combine results
            all_checks = project_results["checks"] + criteria_results["checks"]
            all_passed = project_results["passed"] + criteria_results["passed"]
            all_failed = project_results["failed"] + criteria_results["failed"]

            overall_pass = len(all_failed) == 0

            # Create verification output
            verify_output = VerifyOutput(
                overall_result="PASS" if overall_pass else "FAIL",
                checks_performed=all_checks,
                passed_checks=all_passed,
                failed_checks=all_failed,
                summary=self._generate_summary(overall_pass, all_passed, all_failed),
            )

            # Write verification document
            write_document(
                self.project_root,
                self.state,
                self.task,
                DocumentType.NEW_FINDINGS,
                f"# Verification Report\n\n{verify_output.format_as_document()}",
            )

            # Emit structured output
            self.emitter.structured_output("verify", verify_output.model_dump())

            if overall_pass:
                return TaskExecutionResult(
                    success=True,
                    status=TaskStatus.COMPLETED,
                    documents_produced=True,
                )
            else:
                return TaskExecutionResult(
                    success=False,
                    status=TaskStatus.FAILED,
                    documents_produced=True,
                    error_message=f"Verification failed: {len(all_failed)} check(s) failed",
                )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Verification failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, str | None]:
        """Verify task output.

        For VERIFY tasks, the execute() method performs verification.
        This method just checks task status.
        """
        if self.task.status == TaskStatus.COMPLETED:
            return True, None
        return False, "Verification not completed"

    def _run_project_verification(self) -> dict[str, list[str]]:
        """Run project-level verification: build, lint, test.

        Returns dict with 'checks', 'passed', and 'failed' lists.
        """
        checks: list[str] = []
        passed: list[str] = []
        failed: list[str] = []

        commands = [
            ("Build", ["python", "please.py", "build"], self.BUILD_TIMEOUT),
            ("Lint", ["python", "please.py", "lint"], self.LINT_TIMEOUT),
            ("Test", ["python", "please.py", "test"], self.TEST_TIMEOUT),
        ]

        for name, cmd, timeout in commands:
            checks.append(f"Project {name}")
            self.emitter.verify_step_started(self.task.id, name)

            result = run_command(
                cmd,
                cwd=self.project_root,
                timeout=timeout,
                log_fn=self.emitter.subprocess_completed,
            )

            if result.success:
                passed.append(f"Project {name}: passed")
                self.emitter.verify_step_completed(self.task.id, name, True, 0)
            else:
                # Truncate long output
                output = result.output[:500] if result.output else "No output"
                failed.append(f"Project {name}: {output}")
                self.emitter.verify_step_completed(self.task.id, name, False, 0)

        return {"checks": checks, "passed": passed, "failed": failed}

    async def _verify_criteria(
        self, requirements: str, visible_docs: dict[str, str]
    ) -> dict[str, list[str]]:
        """Verify task-specific criteria using agent.

        Returns dict with 'checks', 'passed', and 'failed' lists.
        """
        # If no verification criteria specified, skip this step
        if not self.task.verification_criteria and not self.task.description:
            return {"checks": [], "passed": [], "failed": []}

        docs_section = self._format_docs_section(visible_docs)
        criteria_text = (
            "\n".join(f"- {c}" for c in self.task.verification_criteria)
            if self.task.verification_criteria
            else "(verify conditions from task description)"
        )

        prompt = f"""Verify the following conditions are satisfied.

TASK DESCRIPTION:
{self.task.description}

VERIFICATION CRITERIA:
{criteria_text}

REQUIREMENTS DOCUMENT:
{requirements}
{docs_section}

INSTRUCTIONS:
1. For each verification criterion, check whether it is satisfied
2. Use available tools to verify:
   - Read files to check their contents
   - Grep to search for patterns
   - Bash to run commands and check outputs
3. Be specific and provide evidence for each check
4. A check passes ONLY if you can cite concrete evidence
5. "I believe" or "should work" is NOT evidence - only concrete verification counts

For each criterion, determine:
- What specific evidence proves it is satisfied or not
- If you cannot verify a criterion, it FAILS

Return your findings as structured output."""

        async with self.agent_factory.create_agent(
            model="sonnet",
            output_format=self._get_output_format(),
            allowed_tools=["Bash", "Read", "Grep"],
        ) as agent:
            result = await agent.query(prompt)

        # Parse the verification output
        verify_result = VerifyOutput.model_validate(result)

        return {
            "checks": verify_result.checks_performed,
            "passed": verify_result.passed_checks,
            "failed": verify_result.failed_checks,
        }

    def _get_output_format(self) -> dict[str, Any]:
        """Get JSON schema for structured output."""
        return get_output_format(VerifyOutput)

    def _generate_summary(self, overall_pass: bool, passed: list[str], failed: list[str]) -> str:
        """Generate human-readable summary."""
        total = len(passed) + len(failed)
        if overall_pass:
            return f"All {total} verification check(s) passed."
        else:
            return f"{len(failed)} of {total} check(s) failed."

    def _format_docs_section(self, visible_docs: dict[str, str]) -> str:
        """Format visible documents for prompt."""
        if not visible_docs:
            return ""

        docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
        for doc_name, doc_content in visible_docs.items():
            docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"
        return docs_section
