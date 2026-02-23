"""VerifyTask: Verify conditions, run tests/build/lint, check success criteria."""

from __future__ import annotations

import re
from typing import ClassVar

from ..agent import Tools, query
from ..git_utils import async_run_command
from ..schemas import VerifyOutput
from ..state import TaskStatus
from .base import BaseTask, TaskExecutionResult, format_context_section

# Patterns that indicate transient failures (timeouts, network issues, flaky tests)
TRANSIENT_FAILURE_PATTERNS = [
    r"timed?\s*out",
    r"timeout",
    r"connection\s*(refused|reset|error)",
    r"network\s*(error|unreachable)",
    r"ETIMEDOUT",
    r"ECONNREFUSED",
    r"ECONNRESET",
    r"socket\s*hang\s*up",
    r"flaky",
    r"intermittent",
    r"retry",
    r"temporarily\s*unavailable",
]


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

    Transient failures (timeouts, network errors) trigger automatic retry
    up to MAX_TRANSIENT_RETRIES times.

    Tools needed:
    - Bash (for running tests, build, lint)
    - Read (for checking file contents against criteria)
    - Grep (for pattern matching verification)
    """

    PHASES: ClassVar[list[str]] = ["Verifying"]

    # Transient retry configuration
    MAX_TRANSIENT_RETRIES = 2

    async def execute(self) -> TaskExecutionResult:
        """Execute verification task with transient retry support.

        Returns TaskExecutionResult with:
        - success: True if all verifications passed
        - status: COMPLETED or FAILED
        - documents_produced: True (always writes verification report)
        - error_message: Error description if failed

        Phases (initial): [0] Verifying
        Dynamic phases (on transient failure): Retry N
        """
        try:
            # Initialize retry state
            self._retry_count = 0
            self._next_phase_idx = 1  # After initial verify phase

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_context = await self.get_visible_context()

            # Initial verification (Phase 0)
            self._start_phase(0)
            result, failed_checks = await self._run_verification(requirements, visible_context)

            self._complete_phase(0, success=result.success)
            await self._update_verify_findings(result)

            if result.success:
                return result

            # Check if failure is transient and can be retried
            if not self._is_transient_failure(failed_checks):
                return result

            # Enter transient retry loop
            return await self._run_transient_retry_loop(
                requirements, visible_context, failed_checks
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Verification failed: {e}")
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )

    async def _run_verification(
        self, requirements: str, visible_context: str
    ) -> tuple[TaskExecutionResult, list[str]]:
        """Run a single verification pass.

        Returns (TaskExecutionResult, list of failed checks for retry analysis).
        """
        self.emitter.activity_update(f"Verifying: {self.task.description}")

        # Step 1: Run project verification (build/lint/test)
        project_results = await self._run_project_verification()

        # Step 2: Verify task-specific criteria via agent
        criteria_results = await self._verify_criteria(
            requirements, visible_context, project_results
        )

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

        # Record verification report into DocumentStore
        report_content = f"# Verification Report\n\n{verify_output.format_as_document()}"
        writer = self.create_writer()
        await writer.record(
            content=report_content,
            context=f"Verification report for task: {self.task.description}",
        )

        # Emit structured output
        self.emitter.structured_output("verify", verify_output.model_dump())

        if overall_pass:
            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=True,
            ), all_failed
        else:
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=True,
                error_message=f"Verification failed: {len(all_failed)} check(s) failed",
            ), all_failed

    async def _run_transient_retry_loop(
        self,
        requirements: str,
        visible_context: str,
        failed_checks: list[str],
    ) -> TaskExecutionResult:
        """Run transient retry loop for flaky/timeout failures.

        Args:
            requirements: Requirements document content
            visible_context: Project context string from DocumentStore
            failed_checks: List of failed checks from previous attempt

        Returns:
            TaskExecutionResult indicating success or failure
        """
        last_result: TaskExecutionResult | None = None

        for attempt in range(1, self.MAX_TRANSIENT_RETRIES + 1):
            self.emitter.activity_update(f"Retry attempt {attempt} (transient failure)")

            # Insert and run "Retry N" phase
            self._retry_count += 1
            retry_phase_name = f"Retry {self._retry_count}"
            assert self.state.current_execution is not None
            retry_idx = self.state.current_execution.insert_phase_after(
                self._next_phase_idx - 1, retry_phase_name
            )
            self._next_phase_idx = retry_idx + 1
            self._emit_phases()

            self._start_phase(retry_idx)
            result, failed_checks = await self._run_verification(requirements, visible_context)
            last_result = result

            self._complete_phase(retry_idx, success=result.success)
            await self._update_verify_findings(result)

            if result.success:
                return result

            # Check if still transient - if not, stop retrying
            if not self._is_transient_failure(failed_checks):
                self.emitter.log_message(
                    "INFO", "Failure no longer appears transient, stopping retries"
                )
                return result

        # Max retries exhausted
        assert last_result is not None
        return last_result

    def _is_transient_failure(self, failed_checks: list[str]) -> bool:
        """Check if failures appear to be transient (timeout, network, flaky).

        Args:
            failed_checks: List of failed check descriptions

        Returns:
            True if failures match transient patterns
        """
        if not failed_checks:
            return False

        combined_output = " ".join(failed_checks).lower()
        for pattern in TRANSIENT_FAILURE_PATTERNS:
            if re.search(pattern, combined_output, re.IGNORECASE):
                return True
        return False

    def _emit_phases(self) -> None:
        """Emit phase update event to refresh TUI."""
        assert self.state.current_execution is not None
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )

    async def verify(self) -> tuple[bool, str | None]:
        """Verify task output.

        For VERIFY tasks, the execute() method performs verification.
        This method just checks task status.
        """
        if self.task.status == TaskStatus.COMPLETED:
            return True, None
        return False, "Verification not completed"

    async def _run_project_verification(self) -> dict[str, list[str]]:
        """Run project-level verification using steps from verification config.

        Returns dict with 'checks', 'passed', and 'failed' lists.
        """
        checks: list[str] = []
        passed: list[str] = []
        failed: list[str] = []

        # Use verification steps from config
        for step in self.context.verification.steps:
            checks.append(f"Project {step.name}")
            self.emitter.verify_step_started(self.task.id, step.name)

            result = await async_run_command(
                step.command,
                cwd=self.project_root,
                timeout=step.timeout,
                log_fn=self.emitter.subprocess_completed,
            )

            if result.success:
                passed.append(f"Project {step.name}: passed")
                self.emitter.verify_step_completed(self.task.id, step.name, True, 0)
            else:
                # Truncate long output
                output = result.output[:500] if result.output else "No output"
                failed.append(f"Project {step.name}: {output}")
                self.emitter.verify_step_completed(self.task.id, step.name, False, 0)

        return {"checks": checks, "passed": passed, "failed": failed}

    async def _verify_criteria(
        self,
        requirements: str,
        visible_context: str,
        project_results: dict[str, list[str]],
    ) -> dict[str, list[str]]:
        """Verify task-specific criteria using agent.

        Returns dict with 'checks', 'passed', and 'failed' lists.
        """
        # If no verification criteria specified, skip this step
        if not self.task.verification_criteria and not self.task.description:
            return {"checks": [], "passed": [], "failed": []}

        docs_section = format_context_section(visible_context)
        criteria_text = (
            "\n".join(f"- {c}" for c in self.task.verification_criteria)
            if self.task.verification_criteria
            else "(verify conditions from task description)"
        )

        # Format project test results for the agent
        project_test_lines: list[str] = []
        for label in ("passed", "failed"):
            for entry in project_results.get(label, []):
                project_test_lines.append(f"  {entry}")
        project_test_output = "\n".join(project_test_lines) if project_test_lines else "(none)"

        # Get branch cleanliness report (mechanical work done by epic)
        branch_report = await self._get_branch_cleanliness_report()

        prompt = f"""Verify the following conditions are satisfied.

TASK DESCRIPTION:
{self.task.description}

VERIFICATION CRITERIA:
{criteria_text}

REQUIREMENTS DOCUMENT:
{requirements}
{docs_section}

ORCHESTRATOR TEST RESULTS (already executed — do not re-run):
{project_test_output}

INSTRUCTIONS:
1. For each verification criterion, check whether it is satisfied
2. Use available tools to verify:
   - Read files to check their contents
   - Grep to search for patterns
   - Bash to run commands and check outputs
3. The orchestrator has already run project tests (see above). Cite those results
   as evidence — do not re-run build, lint, or test commands.
4. Be specific and provide evidence for each check
5. A check passes ONLY if you can cite concrete evidence
6. "I believe" or "should work" is NOT evidence - only concrete verification counts

For each criterion, determine:
- What specific evidence proves it is satisfied or not
- If you cannot verify a criterion, it FAILS

BRANCH CLEANLINESS CHECK (MANDATORY):
The following report shows all files changed in this branch. Review it for artifacts that should not be committed.

{branch_report}

ANALYZE THE ABOVE REPORT:
1. Are there any scripts in non-standard locations that look like helper/conversion tools?
   - Scripts in project root or src/ are suspicious unless they're part of the deliverable
   - Names like "convert_*.py", "migrate_*.py", "fix_*.py" suggest temporary tools
2. Are there any temporary or backup files?
3. Use Grep to check for debugging artifacts added in this branch:
   - TODO, FIXME, HACK, XXX comments
   - Debug print/log statements
   - Commented-out code blocks

If ANY unnecessary plumbing, helper scripts, or debugging artifacts are found:
- FAIL the verification
- List each artifact that must be removed
- Be specific: file path and what makes it unnecessary

Return your findings as structured output."""

        writer = self.create_writer()
        verify_result = await query(
            self.context,
            prompt,
            model="sonnet",
            output_model=VerifyOutput,
            tools=Tools.READ | Tools.EXECUTE,
            doc_scope=writer,
        )

        return {
            "checks": verify_result.checks_performed,
            "passed": verify_result.passed_checks,
            "failed": verify_result.failed_checks,
        }

    def _generate_summary(self, overall_pass: bool, passed: list[str], failed: list[str]) -> str:
        """Generate human-readable summary."""
        total = len(passed) + len(failed)
        if overall_pass:
            return f"All {total} verification check(s) passed."
        else:
            return f"{len(failed)} of {total} check(s) failed."

    async def _update_verify_findings(self, verify_result: TaskExecutionResult) -> None:
        """Record verification outcome into DocumentStore."""
        verification_summary = (
            f"Verification {'passed' if verify_result.success else 'failed'}. "
            f"{verify_result.error_message or 'All checks passed.'}"
        )
        writer = self.create_writer()
        await writer.record(
            content=f"VERIFICATION SUMMARY:\n{verification_summary}\n\n"
            f"TASK DESCRIPTION:\n{self.task.description}",
            context=f"Verification outcome for task: {self.task.description}",
        )

    async def _get_branch_cleanliness_report(self) -> str:
        """Run git diff commands to collect branch cleanliness data.

        Returns formatted report of all files changed in the branch,
        with special attention to script files and potential artifacts.
        """
        sections = []

        # Find merge base with main (handles both direct and rebased branches)
        merge_base_result = await async_run_command(
            ["git", "merge-base", "main", "HEAD"],
            cwd=self.project_root,
            timeout=30,
            log_fn=None,
        )

        base_ref = "main" if not merge_base_result.success else merge_base_result.output.strip()

        # 1. Get list of all files changed in branch
        diff_stat_result = await async_run_command(
            ["git", "diff", "--stat", f"{base_ref}...HEAD"],
            cwd=self.project_root,
            timeout=60,
            log_fn=None,
        )
        sections.append("## Files Changed in Branch")
        sections.append("```")
        sections.append(diff_stat_result.output.strip() if diff_stat_result.success else "(failed)")
        sections.append("```")

        # 2. Get list of all files (names only) for easier parsing
        diff_names_result = await async_run_command(
            ["git", "diff", "--name-only", f"{base_ref}...HEAD"],
            cwd=self.project_root,
            timeout=60,
            log_fn=None,
        )
        all_files = (
            diff_names_result.output.strip().split("\n")
            if diff_names_result.success and diff_names_result.output.strip()
            else []
        )

        # 3. Identify script files in unusual locations
        script_extensions = (".py", ".sh", ".bat", ".ps1")
        allowed_script_dirs = ("tools/", "scripts/", "tests/", ".epic/")
        suspicious_scripts = [
            f
            for f in all_files
            if f.endswith(script_extensions)
            and not any(f.startswith(d) for d in allowed_script_dirs)
        ]

        sections.append("\n## Script Files Outside Standard Directories")
        if suspicious_scripts:
            sections.append("**WARNING: The following scripts are in non-standard locations:**")
            for script in suspicious_scripts:
                sections.append(f"- {script}")
        else:
            sections.append("(none found)")

        # 4. Check for temporary/backup files
        temp_patterns = (".tmp", ".bak", ".orig", "~", ".swp")
        temp_files = [f for f in all_files if any(f.endswith(p) for p in temp_patterns)]

        sections.append("\n## Temporary/Backup Files")
        if temp_files:
            sections.append("**WARNING: The following temp files should not be committed:**")
            for f in temp_files:
                sections.append(f"- {f}")
        else:
            sections.append("(none found)")

        # 5. Get diff of any scripts added (limited to first 200 lines per file)
        if suspicious_scripts:
            sections.append("\n## Content of Suspicious Scripts")
            for script in suspicious_scripts[:5]:  # Limit to first 5
                script_diff = await async_run_command(
                    ["git", "diff", f"{base_ref}...HEAD", "--", script],
                    cwd=self.project_root,
                    timeout=30,
                    log_fn=None,
                )
                if script_diff.success:
                    lines = script_diff.output.split("\n")[:200]
                    sections.append(f"\n### {script}")
                    sections.append("```diff")
                    sections.append("\n".join(lines))
                    if len(script_diff.output.split("\n")) > 200:
                        sections.append("... (truncated)")
                    sections.append("```")

        return "\n".join(sections)
