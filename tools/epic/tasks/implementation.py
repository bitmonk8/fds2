"""ImplementationTask: Make code changes following design."""

from __future__ import annotations

import re
import time
from pathlib import Path

from ..constants import get_verification_output_format, parse_verification_result
from ..documents import DocumentType, write_document
from ..git_utils import git_rollback, git_stage_and_commit, run_command
from ..state import EPIC_LOCAL_DIR, TaskStatus
from .base import BaseTask, TaskExecutionResult


class ImplementationTask(BaseTask):
    """Implement code changes following design.

    Executes analyze -> implement -> verify loop with automatic
    fix attempts. May produce NEW_FINDINGS.md on discoveries even
    if implementation succeeds.

    Model Selection Strategy:
    - Analysis: Sonnet (planning)
    - Implementation: Sonnet (coding)
    - Fix attempt 1: Sonnet (first try)
    - Fix attempts 2+: Opus (escalated for complex issues)
    - Verification: Opus (independent review)
    - Commit: Haiku (lightweight message generation)
    """

    MAX_VERIFICATION_ATTEMPTS = 3
    ESCALATION_THRESHOLD = 1

    # Timeouts for commands (seconds)
    BUILD_TIMEOUT = 120
    VERIFY_TIMEOUT_BUILD = 300  # 5 minutes
    VERIFY_TIMEOUT_LINT = 300  # 5 minutes
    VERIFY_TIMEOUT_TEST = 600  # 10 minutes

    async def execute(self) -> TaskExecutionResult:
        """Execute implementation with verify/fix loop.

        Returns TaskExecutionResult with:
        - success: True if implementation completed
        - status: COMPLETED, FAILED
        - documents_produced: True if NEW_FINDINGS.md created
        - error_message: Error description if failed
        """
        try:
            self.emitter.activity_update(f"Implementing: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Step 1: Analysis and solution documentation
            self.emitter.sub_phase_started(self.task.id, "analyze")
            analyze_start = time.time()
            solution_document = await self._analyze(requirements, visible_docs)
            self.emitter.sub_phase_completed(
                self.task.id, "analyze", int((time.time() - analyze_start) * 1000), True
            )

            # Step 2: Implementation loop with verification
            implementation_summary = ""
            for attempt in range(1, self.MAX_VERIFICATION_ATTEMPTS + 1):
                self.emitter.activity_update(f"Attempt {attempt}/{self.MAX_VERIFICATION_ATTEMPTS}")

                # Implement
                self.emitter.sub_phase_started(self.task.id, "implement")
                impl_start = time.time()
                implementation_summary = await self._implement(solution_document)
                self.emitter.sub_phase_completed(
                    self.task.id, "implement", int((time.time() - impl_start) * 1000), True
                )

                # Run verification steps with fix-on-failure
                result, updated_summary = await self._run_verification_steps(
                    requirements, implementation_summary, attempt
                )
                if result is not None:
                    return result  # Final failure - return error result
                if updated_summary is None:
                    continue  # Fixed an issue, retry from implement
                implementation_summary = updated_summary

                # All verification passed
                break

            # Step 3: Commit
            self.emitter.sub_phase_started(self.task.id, "commit")
            commit_start = time.time()
            commit_hash = await self._commit(implementation_summary)
            self.emitter.sub_phase_completed(
                self.task.id, "commit", int((time.time() - commit_start) * 1000), True
            )
            self.emitter.activity_update(f"Committed: {commit_hash[:8]}")

            # Check if findings were produced during implementation
            documents_produced = self._check_for_findings()

            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=documents_produced,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Implementation failed: {e}")
            self._rollback()
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, str | None]:
        """Verify implementation completed successfully.

        For implementation tasks, verification happens during execute()
        via build/lint/test. This method is called by orchestrator but
        returns success if task is COMPLETED.
        """
        if self.task.status == TaskStatus.COMPLETED:
            return True, None
        return False, "Implementation not completed"

    async def _run_verification_steps(
        self,
        requirements: str,
        implementation_summary: str,
        attempt: int,
    ) -> tuple[TaskExecutionResult | None, str | None]:
        """Run all verification steps with fix-on-failure handling.

        Args:
            requirements: Requirements text for task verification
            implementation_summary: Summary of what was implemented
            attempt: Current attempt number (1-based)

        Returns:
            Tuple of (result, updated_summary):
            - If verification fails finally: (TaskExecutionResult, None)
            - If fixed and should retry: (None, None)
            - If all passed: (None, implementation_summary)
        """
        # Quick build check
        build_ok, build_error = self._quick_build()
        if not build_ok:
            return await self._handle_verification_failure(
                "Build", build_error, implementation_summary, attempt
            )

        # Verify task requirements
        self.emitter.sub_phase_started(self.task.id, "verify")
        verify_start = time.time()

        task_ok, task_error = await self._verify_task(requirements, implementation_summary)
        if not task_ok:
            self.emitter.sub_phase_completed(
                self.task.id, "verify", int((time.time() - verify_start) * 1000), False
            )
            return await self._handle_verification_failure(
                "Task verification", task_error, implementation_summary, attempt
            )

        # Verify project requirements (build/lint/test)
        project_ok, project_error = self._verify_project()
        self.emitter.sub_phase_completed(
            self.task.id, "verify", int((time.time() - verify_start) * 1000), project_ok
        )
        if not project_ok:
            return await self._handle_verification_failure(
                "Project verification", project_error, implementation_summary, attempt
            )

        # All verification passed
        return None, implementation_summary

    async def _handle_verification_failure(
        self,
        step_name: str,
        error: str | None,
        implementation_summary: str,
        attempt: int,
    ) -> tuple[TaskExecutionResult | None, str | None]:
        """Handle a verification step failure.

        Args:
            step_name: Name of the failing step for logging
            error: Error message from the failing step
            implementation_summary: Current implementation summary
            attempt: Current attempt number

        Returns:
            Tuple of (result, updated_summary):
            - If can retry: (None, None) - caller should continue loop
            - If exhausted: (TaskExecutionResult, None) - return this result
        """
        if attempt < self.MAX_VERIFICATION_ATTEMPTS:
            self.emitter.log_message("WARNING", f"{step_name} failed: {error}")
            self.emitter.sub_phase_started(self.task.id, "fix")
            fix_start = time.time()
            error_details = error or f"{step_name} failed (no details)"
            await self._fix(error_details, implementation_summary, attempt)
            self.emitter.sub_phase_completed(
                self.task.id, "fix", int((time.time() - fix_start) * 1000), True
            )
            return None, None  # Signal to retry
        else:
            self._rollback()
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=f"{step_name} failed after {attempt} attempts: {error}",
            ), None

    async def _analyze(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Analyze and document detailed solution."""
        docs_section = self._format_docs_section(visible_docs)
        requirements_section = f"\n\nREQUIREMENTS:\n{requirements}\n" if requirements else ""

        prompt = f"""Perform thorough analysis and document the detailed solution.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

SCOPE VALIDATION (check before planning):
Before creating a plan, verify this task meets granularity requirements:
- [ ] Completes a vertical slice (end-to-end functionality)?
- [ ] All code will be immediately used (no scaffolding)?
- [ ] Could be deployed/tested independently?
- [ ] Single logical change that's safely revertible?

If this task violates granularity principles (e.g., adds unused code, is "part 1 of N",
creates horizontal layers without vertical functionality), note this as a FINDING
and implement only what delivers immediate value.

Create a detailed implementation plan:
1. Exact files to create/modify
2. Specific changes in each file
3. Order of operations
4. Edge cases to handle
5. How each requirement will be satisfied

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The epic orchestrator runs build, lint, and test automatically after your work completes
- You should NOT run `please build`, `please lint`, `please test`, or similar commands
- Focus on analysis and planning only
- The orchestrator will handle all project-level verification

Be precise and actionable."""

        async with self.agent_factory.create_agent(model="sonnet") as agent:
            result = await agent.query(prompt)
        return result

    async def _implement(self, solution_document: str) -> str:
        """Execute implementation according to plan.

        Uses fresh session to avoid analysis bias - receives plan as explicit text.
        """
        prompt = f"""Implement the solution according to the plan.

IMPLEMENTATION PLAN:
{solution_document}

Execute the implementation:
1. Make all necessary code changes
2. Follow existing code conventions
3. Keep changes minimal and focused
4. Do not add unnecessary features or refactoring

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The epic orchestrator runs build, lint, and test automatically after your work completes
- You should NOT run `please build`, `please lint`, `please test`, or similar commands
- Focus on implementing the changes only
- The orchestrator will handle all project-level verification

If you discover something unexpected during implementation that affects
the plan or design, note it as a finding.

After implementation, summarize what was done.

If discoveries were made, output them in this format:
DISCOVERIES:
<what was discovered and why it matters>

Then provide:
IMPLEMENTATION_SUMMARY:
<summary of what was implemented>
"""

        async with self.agent_factory.create_agent(model="sonnet") as agent:
            result = await agent.query(prompt)

        # Check if discoveries were made
        if "DISCOVERIES:" in result:
            # Extract discoveries and write NEW_FINDINGS.md
            discoveries_match = re.search(
                r"DISCOVERIES:\s*\n(.*?)\n\nIMPLEMENTATION_SUMMARY:", result, re.DOTALL
            )
            if discoveries_match:
                discoveries = discoveries_match.group(1).strip()
                findings_content = f"""# Findings: {self.task.description}

## Discoveries During Implementation

{discoveries}

## Implications
These discoveries were made during implementation and may require plan adjustments.
"""
                write_document(
                    self.project_root,
                    self.state,
                    self.task,
                    DocumentType.NEW_FINDINGS,
                    findings_content,
                )

        # Extract implementation summary
        summary_match = re.search(r"IMPLEMENTATION_SUMMARY:\s*\n(.*)", result, re.DOTALL)
        if summary_match:
            return summary_match.group(1).strip()

        return result

    def _quick_build(self) -> tuple[bool, str | None]:
        """Run quick build check. Returns (success, error_message)."""
        result = run_command(
            ["python", "please.py", "build"],
            cwd=self.project_root,
            timeout=self.BUILD_TIMEOUT,
            log_fn=self.emitter.subprocess_completed,
        )

        if result.success:
            return True, None
        return False, result.output

    async def _verify_task(
        self, requirements: str, implementation_summary: str
    ) -> tuple[bool, str | None]:
        """Verify task requirements are satisfied using structured output.

        Uses fresh session with Opus for independent review - stronger model
        provides more rigorous verification without implementation bias.
        """
        verification_criteria = (
            "\n".join(f"- {vc}" for vc in self.task.verification_criteria)
            if self.task.verification_criteria
            else "(none specified)"
        )

        prompt = f"""Verify the implementation satisfies all task requirements.

REQUIREMENTS:
{requirements}

VERIFICATION CRITERIA:
{verification_criteria}

IMPLEMENTATION SUMMARY:
{implementation_summary}

STRICT VERIFICATION PROCESS:

A. REQUIREMENT VERIFICATION:
1. For each requirement, provide SPECIFIC EVIDENCE it is satisfied
2. If verification criteria exist, check outputs or read files to verify
3. Do NOT assume work is complete - VERIFY by reading files or checking outputs
4. If you cannot verify a requirement with evidence, it is NOT satisfied

B. COMMIT QUALITY VERIFICATION:
5. Is all new code immediately used? (no dead code, no "for future use" additions)
6. Does this commit complete a vertical slice? (not just horizontal layers)
7. Could this commit be safely reverted without breaking unrelated functionality?
8. Is this a single logical change? (not multiple unrelated changes bundled)

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The orchestrator will run build, lint, and test commands automatically AFTER this verification
- You should NOT run `please build`, `please lint`, `please test`, or similar commands
- Focus ONLY on verifying the task requirements through code inspection and file reading

Check each requirement:
1. Is it fully implemented? (cite specific code from files you read)
2. Does the implementation match the requirement exactly?
3. Are there any edge cases not handled?
4. Is there any unused/dead code that should be removed?

RESPONSE FORMAT:
Return a JSON object with:
- "verdict": "VERIFIED" if all requirements AND commit quality checks pass, "FAILED" otherwise
- "reason": Summary of verification result
- "details": Evidence for each requirement, plus any commit quality concerns

IMPORTANT: "I believe" or "should work" is NOT verification. Only concrete evidence counts."""

        async with self.agent_factory.create_agent(
            model="opus",
            output_format=get_verification_output_format(),
        ) as agent:
            result = await agent.query_structured(prompt)

        return parse_verification_result(result)

    def _verify_project(self) -> tuple[bool, str | None]:
        """Run project verification: build, lint, test."""
        commands = [
            ("Build", ["python", "please.py", "build"], self.VERIFY_TIMEOUT_BUILD),
            ("Lint", ["python", "please.py", "lint"], self.VERIFY_TIMEOUT_LINT),
            ("Test", ["python", "please.py", "test"], self.VERIFY_TIMEOUT_TEST),
        ]

        for name, cmd, timeout in commands:
            self.emitter.verify_step_started(self.task.id, name)
            step_start = time.time()

            result = run_command(
                cmd,
                cwd=self.project_root,
                timeout=timeout,
                log_fn=self.emitter.subprocess_completed,
            )

            step_duration = int((time.time() - step_start) * 1000)

            if not result.success:
                self.emitter.verify_step_completed(self.task.id, name, False, step_duration)
                return False, f"{name} failed:\n{result.output}"

            self.emitter.verify_step_completed(self.task.id, name, True, step_duration)

        return True, None

    async def _fix(self, failure_details: str, implementation_summary: str, attempt: int) -> str:
        """Fix verification failures with adaptive model escalation.

        Uses fresh session per fix to avoid accumulated bias from prior attempts.
        Escalates to Opus after first failed attempt.

        Args:
            failure_details: Error messages and failure information
            implementation_summary: Summary of previous implementation
            attempt: Current attempt number (1-based)

        Returns:
            Updated implementation summary
        """
        model = "opus" if attempt > self.ESCALATION_THRESHOLD else "sonnet"

        if model == "opus":
            self.emitter.log_message(
                "INFO", f"Escalating to Opus for fix attempt {attempt} (complex issue detected)"
            )

        # Write failure details to temp file
        failures_file = self._write_temp_file("verification_failure.txt", failure_details)

        prompt = f"""Fix the verification failures.

FAILURE DETAILS:
Read the failure output from: {failures_file}

PREVIOUS IMPLEMENTATION:
{implementation_summary}

Fix the issues:
1. Read the failure file to understand what went wrong
2. Address each failure specifically
3. Do not introduce new issues
4. Keep changes minimal

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The orchestrator will re-run verification after you make fixes
- You should NOT run `please build`, `please lint`, `please test`, or similar commands
- Focus on fixing the specific issues identified
- The orchestrator will handle re-verification

After fixing, summarize what was changed."""

        async with self.agent_factory.create_agent(model=model) as agent:
            result = await agent.query(prompt)
        return result

    async def _commit(self, implementation_summary: str) -> str:
        """Generate commit message and perform commit.

        Uses fresh session with Haiku - lightweight operation, fast and cheap.
        """
        prompt = f"""Generate a commit message for these changes.

PROBLEM:
{self.task.description}

IMPLEMENTATION SUMMARY:
{implementation_summary}

Generate a commit message following conventional commit format:
- Start with type: feat, fix, refactor, docs, test, chore
- Brief subject line (max 72 chars)
- Optional body with more details if needed

RESPONSE FORMAT:
COMMIT_MESSAGE:
<the commit message>"""

        async with self.agent_factory.create_agent(model="haiku") as agent:
            result = await agent.query(prompt)
        commit_message = self._parse_commit_message(result)

        # Perform commit
        return self._perform_commit(commit_message)

    def _write_temp_file(self, name: str, content: str) -> Path:
        """Write content to temp file and return path.

        Uses .epic/local/temp which is gitignored, avoiding committing
        temporary failure details to the repository.
        """
        temp_dir = self.project_root / EPIC_LOCAL_DIR / "temp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        filepath = temp_dir / name
        filepath.write_text(content, encoding="utf-8")
        return filepath

    def _parse_commit_message(self, response: str) -> str:
        """Extract commit message from response."""
        match = re.search(r"COMMIT_MESSAGE:\s*\n?(.*)", response, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(1).strip()
        return response.strip()

    def _perform_commit(self, message: str) -> str:
        """Stage all changes and commit. Returns commit hash."""
        self.emitter.log_message("DEBUG", "Staging all changes...")
        self.emitter.log_message("INFO", f"Commit message:\n{message}")

        success, commit_hash, error = git_stage_and_commit(
            "-A",
            message,
            self.project_root,
            log_fn=self.emitter.subprocess_completed,
        )

        if not success:
            raise RuntimeError(error)
        if commit_hash is None:
            raise RuntimeError("git commit succeeded but returned no commit hash")

        self.emitter.log_message("DEBUG", f"Commit created: {commit_hash}")
        return commit_hash

    def _rollback(self) -> None:
        """Rollback uncommitted changes."""
        self.emitter.activity_update("Rolling back uncommitted changes...")

        success, error = git_rollback(
            self.project_root,
            log_fn=self.emitter.subprocess_completed,
        )

        if not success:
            self.emitter.log_message("WARNING", error or "Rollback failed (no details)")

        self.emitter.activity_update("Rollback complete")

    def _check_for_findings(self) -> bool:
        """Check if NEW_FINDINGS.md was produced during implementation."""
        from ..documents import get_document_file_path

        findings_path = get_document_file_path(
            self.project_root, self.state, self.task, DocumentType.NEW_FINDINGS
        )
        return findings_path.exists()

    def _format_docs_section(self, visible_docs: dict[str, str]) -> str:
        """Format visible documents for prompt."""
        if not visible_docs:
            return ""

        docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
        for doc_name, doc_content in visible_docs.items():
            docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"
        return docs_section
