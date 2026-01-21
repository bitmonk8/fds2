"""ImplementationTask: Make code changes following design."""

from __future__ import annotations

import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from .base import BaseTask, TaskExecutionResult
from ..state import TaskStatus, EPIC_LOCAL_DIR
from ..documents import DocumentType, write_document
from ..model_config import resolve_model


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

    async def execute(self) -> TaskExecutionResult:
        """Execute implementation with verify/fix loop.

        Returns TaskExecutionResult with:
        - success: True if implementation completed
        - status: COMPLETED, FAILED
        - findings_produced: True if NEW_FINDINGS.md created
        - error_message: Error description if failed
        """
        try:
            self.emitter.activity_update(f"Implementing: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_docs = self.get_visible_context()

            # Step 1: Analysis and solution documentation
            self.emitter.activity_update("Analyzing and documenting solution...")
            solution_document = await self._analyze(requirements, visible_docs)

            # Step 2: Implementation loop with verification
            implementation_summary = ""
            for attempt in range(1, self.MAX_VERIFICATION_ATTEMPTS + 1):
                self.emitter.activity_update(f"Attempt {attempt}/{self.MAX_VERIFICATION_ATTEMPTS}")

                # Implement
                self.emitter.activity_update("Implementing solution...")
                implementation_summary = await self._implement(solution_document)

                # Quick build check
                self.emitter.activity_update("Quick build check...")
                build_ok, build_error = self._quick_build()
                if not build_ok:
                    if attempt < self.MAX_VERIFICATION_ATTEMPTS:
                        self.emitter.log_message("WARNING", f"Build failed: {build_error}")
                        self.emitter.activity_update("Fixing build issues...")
                        implementation_summary = await self._fix(build_error, implementation_summary, attempt)
                        continue
                    else:
                        # Rollback and fail
                        self._rollback()
                        return TaskExecutionResult(
                            success=False,
                            status=TaskStatus.FAILED,
                            findings_produced=False,
                            error_message=f"Build failed after {attempt} attempts: {build_error}",
                        )

                # Verify task requirements
                self.emitter.activity_update("Verifying task requirements...")
                task_ok, task_error = await self._verify_task(requirements, implementation_summary)
                if not task_ok:
                    if attempt < self.MAX_VERIFICATION_ATTEMPTS:
                        self.emitter.log_message("WARNING", f"Task verification failed: {task_error}")
                        self.emitter.activity_update("Fixing task issues...")
                        implementation_summary = await self._fix(task_error, implementation_summary, attempt)
                        continue
                    else:
                        # Rollback and fail
                        self._rollback()
                        return TaskExecutionResult(
                            success=False,
                            status=TaskStatus.FAILED,
                            findings_produced=False,
                            error_message=f"Task verification failed after {attempt} attempts: {task_error}",
                        )

                # Verify project requirements (build/lint/test)
                self.emitter.activity_update("Verifying project requirements...")
                project_ok, project_error = self._verify_project()
                if not project_ok:
                    if attempt < self.MAX_VERIFICATION_ATTEMPTS:
                        self.emitter.log_message("WARNING", f"Project verification failed: {project_error}")
                        self.emitter.activity_update("Fixing project issues...")
                        implementation_summary = await self._fix(project_error, implementation_summary, attempt)
                        continue
                    else:
                        # Rollback and fail
                        self._rollback()
                        return TaskExecutionResult(
                            success=False,
                            status=TaskStatus.FAILED,
                            findings_produced=False,
                            error_message=f"Project verification failed after {attempt} attempts: {project_error}",
                        )

                # All verification passed
                break

            # Step 3: Commit
            self.emitter.activity_update("Generating commit message...")
            commit_hash = await self._commit(implementation_summary)
            self.emitter.activity_update(f"Committed: {commit_hash[:8]}")

            # Check if findings were produced during implementation
            findings_produced = self._check_for_findings()

            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                findings_produced=findings_produced,
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Implementation failed: {e}")
            self._rollback()
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                findings_produced=False,
                error_message=str(e),
            )

    async def verify(self) -> tuple[bool, Optional[str]]:
        """Verify implementation completed successfully.

        For implementation tasks, verification happens during execute()
        via build/lint/test. This method is called by orchestrator but
        returns success if task is COMPLETED.
        """
        if self.task.status == TaskStatus.COMPLETED:
            return True, None
        return False, "Implementation not completed"

    async def _analyze(self, requirements: str, visible_docs: dict[str, str]) -> str:
        """Analyze and document detailed solution."""
        # Format visible documents
        docs_section = ""
        if visible_docs:
            docs_section = "\n\nVISIBLE CONTEXT (from ancestor tasks):\n"
            for doc_name, doc_content in visible_docs.items():
                docs_section += f"\n--- {doc_name} ---\n{doc_content}\n"

        requirements_section = ""
        if requirements:
            requirements_section = f"\n\nREQUIREMENTS:\n{requirements}\n"

        prompt = f"""Perform thorough analysis and document the detailed solution.

TASK:
{self.task.description}
{requirements_section}
{docs_section}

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

        async with self.agent_factory.create_agent(model=resolve_model("sonnet")) as agent:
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

        async with self.agent_factory.create_agent(model=resolve_model("sonnet")) as agent:
            result = await agent.query(prompt)

        # Check if discoveries were made
        if "DISCOVERIES:" in result:
            # Extract discoveries and write NEW_FINDINGS.md
            discoveries_match = re.search(r"DISCOVERIES:\s*\n(.*?)\n\nIMPLEMENTATION_SUMMARY:", result, re.DOTALL)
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
                    self.task,
                    DocumentType.NEW_FINDINGS,
                    findings_content
                )

        # Extract implementation summary
        summary_match = re.search(r"IMPLEMENTATION_SUMMARY:\s*\n(.*)", result, re.DOTALL)
        if summary_match:
            return summary_match.group(1).strip()

        return result

    def _quick_build(self) -> tuple[bool, Optional[str]]:
        """Run quick build check. Returns (success, error_message)."""
        try:
            result = subprocess.run(
                ["python", "please.py", "build"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
                timeout=120,
            )

            if result.returncode != 0:
                error = result.stderr or result.stdout
                return False, error

            return True, None

        except subprocess.TimeoutExpired:
            return False, "Build timed out after 120 seconds"
        except Exception as e:
            return False, f"Build command failed: {e}"

    async def _verify_task(self, requirements: str, implementation_summary: str) -> tuple[bool, Optional[str]]:
        """Verify task requirements are satisfied.

        Uses fresh session with Opus for independent review - stronger model
        provides more rigorous verification without implementation bias.
        """
        verification_criteria = "\n".join(f"- {vc}" for vc in self.task.verification_criteria) if self.task.verification_criteria else "(none specified)"

        prompt = f"""Verify the implementation satisfies all task requirements.

REQUIREMENTS:
{requirements}

VERIFICATION CRITERIA:
{verification_criteria}

IMPLEMENTATION SUMMARY:
{implementation_summary}

STRICT VERIFICATION PROCESS:
1. For each requirement, provide SPECIFIC EVIDENCE it is satisfied
2. If verification criteria exist, check outputs or read files to verify
3. Do NOT assume work is complete - VERIFY by reading files or checking outputs
4. If you cannot verify a requirement with evidence, it is NOT satisfied

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The orchestrator will run build, lint, and test commands automatically AFTER this verification
- You should NOT run `please build`, `please lint`, `please test`, or similar commands
- Focus ONLY on verifying the task requirements through code inspection and file reading

Check each requirement:
1. Is it fully implemented? (cite specific code from files you read)
2. Does the implementation match the requirement exactly?
3. Are there any edge cases not handled?

RESPONSE FORMAT:
If all requirements are verified WITH EVIDENCE:
VERIFIED: All requirements satisfied
EVIDENCE:
- Requirement 1: <specific evidence>
- Requirement 2: <specific evidence>
...

If any requirements are not satisfied OR cannot be verified:
FAILED: <list of unsatisfied/unverified requirements and what's missing>

IMPORTANT: "I believe" or "should work" is NOT verification. Only concrete evidence counts."""

        async with self.agent_factory.create_agent(model=resolve_model("opus")) as agent:
            result = await agent.query(prompt)

        if "VERIFIED" in result.upper():
            return True, None
        else:
            return False, result

    # Timeouts for project verification commands (seconds)
    VERIFY_TIMEOUT_BUILD = 300  # 5 minutes
    VERIFY_TIMEOUT_LINT = 300   # 5 minutes
    VERIFY_TIMEOUT_TEST = 600   # 10 minutes

    def _verify_project(self) -> tuple[bool, Optional[str]]:
        """Run project verification: build, lint, test."""
        commands = [
            ("Build", ["python", "please.py", "build"], self.VERIFY_TIMEOUT_BUILD),
            ("Lint", ["python", "please.py", "lint"], self.VERIFY_TIMEOUT_LINT),
            ("Test", ["python", "please.py", "test"], self.VERIFY_TIMEOUT_TEST),
        ]

        for name, cmd, timeout in commands:
            self.emitter.log_message("DEBUG", f"Running {name} verification...")

            try:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    cwd=self.project_root,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                self.emitter.log_message("DEBUG", f"{name} verification timed out")
                return False, f"{name} timed out after {timeout} seconds"

            self.emitter.subprocess_completed(cmd, result.returncode, result.stdout, result.stderr)

            if result.returncode != 0:
                self.emitter.log_message("DEBUG", f"{name} verification failed")
                error = f"{name} failed:\n{result.stdout}\n{result.stderr}"
                return False, error

            self.emitter.log_message("DEBUG", f"{name} verification passed")

        return True, None

    async def _fix(self, failure_details: str, implementation_summary: str, attempt: int) -> str:
        """Fix verification failures with adaptive model escalation.

        Uses fresh session per fix to avoid accumulated bias from prior attempts.
        Escalates to Opus after first failed attempt (threshold=1).

        Args:
            failure_details: Error messages and failure information
            implementation_summary: Summary of previous implementation
            attempt: Current attempt number (1-based)

        Returns:
            Updated implementation summary
        """
        # Adaptive model selection: Sonnet for first attempt, Opus for subsequent
        ESCALATION_THRESHOLD = 1
        model = "opus" if attempt > ESCALATION_THRESHOLD else "sonnet"

        if model == "opus":
            self.emitter.log_message("INFO",
                f"Escalating to Opus for fix attempt {attempt} (complex issue detected)")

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

        async with self.agent_factory.create_agent(model=resolve_model(model)) as agent:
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

        async with self.agent_factory.create_agent(model=resolve_model("haiku")) as agent:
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

        # Stage all changes
        result = subprocess.run(
            ["git", "add", "-A"],
            capture_output=True,
            text=True,
            cwd=self.project_root,
        )
        self.emitter.subprocess_completed(["git", "add", "-A"], result.returncode, result.stdout, result.stderr)

        if result.returncode != 0:
            raise RuntimeError(f"git add failed: {result.stderr}")

        # Check if there are changes to commit
        result = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            capture_output=True,
            text=True,
            cwd=self.project_root,
        )

        if result.returncode == 0:
            # No changes staged - Claude Code may have already committed
            self.emitter.log_message("DEBUG", "No staged changes, getting current HEAD")
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            return result.stdout.strip()

        # Commit
        self.emitter.log_message("DEBUG", "Committing changes...")
        self.emitter.log_message("INFO", f"Commit message:\n{message}")

        result = subprocess.run(
            ["git", "commit", "-m", message],
            capture_output=True,
            text=True,
            cwd=self.project_root,
        )
        self.emitter.subprocess_completed(["git", "commit", "-m", "..."], result.returncode, result.stdout, result.stderr)

        if result.returncode != 0:
            raise RuntimeError(f"git commit failed: {result.stderr}")

        # Get commit hash
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            cwd=self.project_root,
        )
        commit_hash = result.stdout.strip()
        self.emitter.log_message("DEBUG", f"Commit created: {commit_hash}")
        return commit_hash

    def _rollback(self) -> None:
        """Rollback uncommitted changes."""
        self.emitter.activity_update("Rolling back uncommitted changes...")

        # Discard all changes to tracked files
        result = subprocess.run(
            ["git", "checkout", "."],
            capture_output=True,
            text=True,
            cwd=self.project_root,
        )
        self.emitter.subprocess_completed(["git", "checkout", "."], result.returncode, result.stdout, result.stderr)

        if result.returncode != 0:
            self.emitter.log_message("WARNING", f"git checkout failed: {result.stderr}")

        # Remove untracked files
        result = subprocess.run(
            ["git", "clean", "-fd"],
            capture_output=True,
            text=True,
            cwd=self.project_root,
        )
        self.emitter.subprocess_completed(["git", "clean", "-fd"], result.returncode, result.stdout, result.stderr)

        if result.returncode != 0:
            self.emitter.log_message("WARNING", f"git clean failed: {result.stderr}")

        self.emitter.activity_update("Rollback complete")

    def _check_for_findings(self) -> bool:
        """Check if NEW_FINDINGS.md was produced during implementation."""
        from ..documents import get_document_path
        findings_path = get_document_path(self.project_root, self.task, DocumentType.NEW_FINDINGS)
        return findings_path.exists()
