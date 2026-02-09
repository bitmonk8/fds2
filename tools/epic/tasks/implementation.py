"""ImplementationTask: Make code changes following design."""

from __future__ import annotations

import re
import time
from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..agent import Tools, query
from ..git_utils import (
    async_git_rollback,
    async_git_stage_and_commit,
    async_run_command,
    deduplicate_errors,
    truncate_output,
)
from ..schemas import VerificationResult
from ..state import TaskStatus
from .base import BaseTask, DiscoveryCategory, DiscoveryItem, TaskExecutionResult
from .plan import TaskComplexity

# --- Schemas (single-use, co-located) ---


class ImplementationResult(BaseModel):
    """Result of implementation execution."""

    implementation_summary: str = Field(description="Summary of what was implemented")
    discoveries: list[DiscoveryItem] = Field(default_factory=list)


class CommitMessage(BaseModel):
    """Generated git commit message."""

    commit_message: str = Field(description="Git commit message in conventional format")


class ApproachStrategy(BaseModel):
    """Strategy for implementing changes efficiently."""

    strategy_type: Literal["manual", "shell_tools", "script", "hybrid"] = Field(
        description="manual=editor, shell_tools=sed/awk/grep, script=python, hybrid=combination"
    )
    rationale: str = Field(description="Why this approach is best for this task")
    tool_suggestions: list[str] = Field(
        default_factory=list,
        description="Specific commands or script patterns to use (if not manual)",
    )


class AnalysisResult(BaseModel):
    """Result of implementation analysis phase."""

    files_to_modify: list[str] = Field(description="Exact file paths to create/modify")
    changes: list[str] = Field(description="Specific changes for each file")
    order_of_operations: list[str] = Field(description="Ordered implementation steps")
    edge_cases: list[str] = Field(description="Edge cases to handle")
    requirement_mapping: str = Field(description="How each requirement is satisfied")
    scope_findings: str | None = Field(default=None, description="Granularity violations found")
    approach_strategy: ApproachStrategy | None = Field(
        default=None, description="Recommended implementation approach"
    )

    def format_as_document(self) -> str:
        sections = [
            "## Files to Modify",
            "\n".join(f"- {f}" for f in self.files_to_modify),
            "\n## Changes",
            "\n".join(f"- {c}" for c in self.changes),
            "\n## Order of Operations",
            "\n".join(f"{i + 1}. {step}" for i, step in enumerate(self.order_of_operations)),
            "\n## Edge Cases",
            "\n".join(f"- {e}" for e in self.edge_cases),
            "\n## Requirement Mapping",
            self.requirement_mapping,
        ]
        if self.approach_strategy:
            sections.extend(
                [
                    "\n## Implementation Approach",
                    f"**Strategy**: {self.approach_strategy.strategy_type}",
                    f"**Rationale**: {self.approach_strategy.rationale}",
                ]
            )
            if self.approach_strategy.tool_suggestions:
                sections.append("**Tool Suggestions**:")
                sections.extend(f"- `{t}`" for t in self.approach_strategy.tool_suggestions)
        if self.scope_findings:
            sections.extend(["\n## Scope Findings", self.scope_findings])
        return "\n".join(sections)


class FixResult(BaseModel):
    """Result of fix operation."""

    files_modified: list[str] = Field(description="Files that were changed")
    issues_addressed: list[str] = Field(description="Which verification failures were fixed")
    changes_made: list[str] = Field(description="Summary of each change")
    confidence: Literal["high", "medium", "low"] = Field(
        description="Confidence that fixes resolve the issues"
    )


class FixAttemptSummary(BaseModel):
    """Summary of a single fix attempt, produced by Haiku."""

    attempt_number: int = Field(description="1-based attempt number")
    what_changed: str = Field(description="1-2 sentence summary of the fix")
    error_signature: str = Field(description="Key error pattern that triggered the fix")
    root_cause_identified: bool = Field(
        description="Whether the fix agent identified the root cause"
    )
    approach_category: str = Field(
        description="Short label for the approach (e.g. 'add include', 'reorder headers')"
    )


class ChangelogEntry(BaseModel):
    """Accumulated changelog across fix attempts, produced by Haiku."""

    attempts: list[FixAttemptSummary] = Field(description="Summary of each fix attempt")
    recurring_error: str | None = Field(
        default=None, description="Recurring error pattern across attempts, if any"
    )


# Reviewer registry - data-driven, add new reviewers by adding entries
REVIEWERS: list[dict[str, str]] = [
    {
        "name": "file-verification",
        "description": "Verifies implementation criteria against actual source files",
        "when": "Always - every implementation needs file verification",
        "prompt_template": """Verify the implementation satisfies all task requirements by reading actual source files.

REQUIREMENTS:
{requirements}

VERIFICATION CRITERIA:
{verification_criteria}

IMPLEMENTATION SUMMARY (DO NOT TRUST - VERIFY BY READING FILES):
{implementation_summary}

CRITICAL VERIFICATION RULES:
1. YOU MUST READ THE ACTUAL SOURCE FILES to verify changes
2. DO NOT trust the implementation summary - it may be inaccurate or incomplete
3. Use the Read tool to inspect each file mentioned in the summary
4. Use the Grep tool to search for patterns that should/shouldn't exist
5. If you cannot read a file, the verification FAILS

For each verification criterion:
1. Read the relevant source file(s)
2. Cite specific line numbers and code snippets as evidence
3. "I believe" or "should work" is NOT evidence

FAILURE CONDITIONS:
- Unable to read required files = FAIL
- Cannot find expected code = FAIL
- Found code that should have been removed = FAIL
- No concrete file evidence for a criterion = FAIL

DO NOT RUN BUILD, LINT, OR TEST COMMANDS.
The orchestrator runs builds automatically. Your job is to verify by reading source files only.
If a verification criterion says "Build succeeds", skip it — the orchestrator verifies this separately.""",
    },
    {
        "name": "commit-quality",
        "description": "Checks for dead code, scaffolding, and vertical slice completeness",
        "when": "Tasks that add new code",
        "prompt_template": """Review the implementation for commit quality.

IMPLEMENTATION SUMMARY:
{implementation_summary}

Check:
1. Does the implementation introduce new functionality that has no consumers?
   (Renaming, converting, or reformulating existing symbols — e.g., macro to
   constexpr — is not new dead code, even if the original symbol was unused.
   Only flag code that creates wholly new functions, types, or variables with
   zero call sites.)
2. Does this complete a vertical slice?
3. Is this a single logical change?
4. No scaffolding or "for future use" code?

Read the modified files to verify. Cite evidence for each check.

DO NOT RUN BUILD, LINT, OR TEST COMMANDS.
The orchestrator runs builds automatically. Your job is to verify by reading source files only.
If a verification criterion says "Build succeeds", skip it — the orchestrator verifies this separately.""",
    },
    {
        "name": "artifact-check",
        "description": "Checks for scripts, temp files, debug code, and unnecessary artifacts",
        "when": "Tasks that create or modify files",
        "prompt_template": """Check for unnecessary artifacts in the implementation.

The following implementation was performed:
{implementation_summary}

Run: git status --porcelain
Check for files that should NOT be committed:
- Helper scripts (.py, .sh, .bat) in project root or src/
- Temporary files (*~, *.bak, *.orig, *.tmp)
- Conversion/migration scripts

Check source files for:
- Debug print/log statements added for development
- TODO/FIXME/HACK/XXX comments added during this task
- Commented-out code blocks
- Hardcoded test values or debug flags

If ANY unnecessary artifacts found, verification FAILS with a clear list.

DO NOT RUN BUILD, LINT, OR TEST COMMANDS.
The orchestrator runs builds automatically. Your job is to verify by reading source files only.
If a verification criterion says "Build succeeds", skip it — the orchestrator verifies this separately.""",
    },
]


class TriageResult(BaseModel):
    """Result of reviewer triage."""

    selected_reviewers: list[str] = Field(description="Names of reviewers to run")
    rationale: str = Field(description="Why these reviewers were selected")


class ImplementationTask(BaseTask):
    """Implement code changes following design.

    Executes analyze -> implement -> verify loop with automatic
    fix attempts. May record discoveries to DocumentStore even
    if implementation succeeds.

    Fix loop uses a two-tier budget: MAX_FIX_ATTEMPTS total, MAX_OPUS_ATTEMPTS
    for Opus. Cycle detection prevents infinite loops. Regression detection
    reverts fixes that increase error counts.

    Model Selection Strategy:
    - Analysis: Sonnet (planning)
    - Implementation: Sonnet (coding)
    - Fix: Dynamic (Sonnet by default, Opus when >= OPUS_ERROR_THRESHOLD unique errors)
    - Verification: Opus (independent review)
    - Commit: Haiku (lightweight message generation)
    """

    # Base phases (verification step names are appended dynamically from config)
    _BASE_PHASES: ClassVar[list[str]] = [
        "Analyzing",
        "Implementing",
        "Quick Build",
        "Review",
    ]
    _FINAL_PHASES: ClassVar[list[str]] = ["Committing"]

    # PHASES is computed dynamically in get_phases() based on verification config
    PHASES: ClassVar[list[str]] = [*_BASE_PHASES, "Build", "Lint", "Test", *_FINAL_PHASES]

    # Fix loop budget
    MAX_FIX_ATTEMPTS = 20  # Total fix attempts
    MAX_OPUS_ATTEMPTS = 5  # Max Opus fix attempts
    OPUS_ERROR_THRESHOLD = 10  # Escalate to Opus when >= this many unique errors
    SCOPE_EXCEEDED_MULTIPLIER = 3  # Reject if actual diff exceeds Nx planner estimate

    # Timeout for quick build check (seconds)
    BUILD_TIMEOUT = 120

    def get_phases(self) -> list[str]:
        """Get execution phases dynamically based on verification config.

        Returns phases in order: base phases + verification step names + Committing.
        """
        phases = list(self._BASE_PHASES)
        # Add verification step names from config
        for step in self.context.verification.steps:
            phases.append(step.name)
        phases.extend(self._FINAL_PHASES)
        return phases

    @property
    def _formatted_verification_criteria(self) -> str:
        """Format task verification criteria as a bullet list."""
        if self.task.verification_criteria:
            return "\n".join(f"- {vc}" for vc in self.task.verification_criteria)
        return "(none specified)"

    async def execute(self) -> TaskExecutionResult:
        """Execute implementation with verify/fix loop.

        Returns TaskExecutionResult with:
        - success: True if implementation completed
        - status: COMPLETED, FAILED
        - documents_produced: True if findings were recorded
        - error_message: Error description if failed

        Phases (initial):
        [0] Analyzing, [1] Implementing, [2] Quick Build, [3] Review,
        [4] Build, [5] Lint, [6] Test, [7] Committing

        Fix Attempt phases are inserted dynamically when verification fails.
        """
        try:
            self.emitter.activity_update(f"Implementing: {self.task.description}")

            # Get requirements and visible context
            requirements = self.get_requirements()
            visible_context = await self.get_visible_context()

            # Track phase indices (shift when we insert fix phases)
            # Commit phase is after: Analyzing, Implementing, Quick Build, Review, + N verification steps
            num_verify_steps = len(self.context.verification.steps)
            self._commit_phase_idx = 4 + num_verify_steps  # 4 base phases + verify steps
            self._verification_base_idx = 2  # First verification phase after Implementing
            self._fix_count = 0
            self._seen_states: set[str] = set()  # For cycle detection
            self._opus_attempts = 0
            self._last_error_count: int | None = None
            self._last_failing_step: str | None = None  # Reset error count on step change
            self._regression_context: str | None = None
            self._fix_attempt_data: list[dict[str, str]] = []
            self._changelog_text: str = ""

            if not self.task.complexity:
                self.emitter.log_message(
                    "WARNING",
                    f"Task '{self.task.name}' has no complexity estimates; "
                    "scope circuit breaker disabled",
                )

            # Phase 0: Analysis and solution documentation
            self._start_phase(0)
            self.emitter.sub_phase_started(self.task.id, "analyze")
            analyze_start = time.time()
            solution_document = await self._analyze(requirements, visible_context)
            self.emitter.sub_phase_completed(
                self.task.id, "analyze", int((time.time() - analyze_start) * 1000), True
            )
            self._complete_phase(0, success=True)

            # Implementation and verification loop (unbounded, with cycle detection)
            implementation_summary = ""
            impl_result: ImplementationResult | None = None
            verification_passed = False
            skip_implement = False  # Set after fix to avoid re-implementing (which would undo fix)
            for attempt in range(1, self.MAX_FIX_ATTEMPTS + 1):
                self.emitter.activity_update(f"Attempt {attempt}")

                # Phase 1: Implement (skip if coming from a fix - fix already modified code)
                if not skip_implement:
                    self._start_phase(1)
                    self.emitter.sub_phase_started(self.task.id, "implement")
                    impl_start = time.time()
                    impl_result = await self._implement(solution_document)
                    implementation_summary = impl_result.implementation_summary
                    self.emitter.sub_phase_completed(
                        self.task.id, "implement", int((time.time() - impl_start) * 1000), True
                    )
                    self._complete_phase(1, success=True)
                    # Record initial state for cycle detection
                    self._seen_states.add(await self._get_code_state_hash())

                skip_implement = False  # Reset for next iteration

                # Scope circuit breaker: check if diff exceeds planner estimates.
                # Runs on every iteration (after initial impl AND after fixes).
                if self.task.complexity:
                    complexity = TaskComplexity.model_validate(self.task.complexity)
                    modified, added, deleted = await self._get_diff_stats()
                    scope_discovery = self._check_scope_exceeded(
                        complexity, modified, added, deleted
                    )
                    if scope_discovery:
                        self.emitter.log_message(
                            "WARNING",
                            f"Scope exceeded: {scope_discovery.summary}",
                        )
                        self._store_changelog_on_task()
                        await self._rollback()
                        return TaskExecutionResult(
                            success=False,
                            status=TaskStatus.FAILED,
                            documents_produced=False,
                            error_message=f"Scope exceeded: {scope_discovery.summary}",
                            discoveries=[scope_discovery],
                        )

                # Run verification steps with fix-on-failure
                result, updated_summary = await self._run_verification_steps(
                    requirements, implementation_summary, solution_document, attempt
                )
                if result is not None:
                    return result  # Final failure - return error result
                if updated_summary is None:
                    skip_implement = True  # Fix was applied, skip re-implement on retry
                    continue  # Re-verify the fix
                implementation_summary = updated_summary

                # All verification passed
                verification_passed = True
                break

            if not verification_passed:
                self._store_changelog_on_task()
                return TaskExecutionResult(
                    success=False,
                    status=TaskStatus.FAILED,
                    documents_produced=False,
                    error_message="Verification failed after max attempts",
                )

            # Record implementation outcome into DocumentStore
            await self._record_implementation_outcome(implementation_summary, impl_result)

            # Commit phase (index may have shifted due to fix insertions)
            self._start_phase(self._commit_phase_idx)
            self.emitter.sub_phase_started(self.task.id, "commit")
            commit_start = time.time()
            commit_hash = await self._commit(implementation_summary)
            self.emitter.sub_phase_completed(
                self.task.id, "commit", int((time.time() - commit_start) * 1000), True
            )
            self.emitter.activity_update(f"Committed: {commit_hash[:8]}")
            self._complete_phase(self._commit_phase_idx, success=True)

            # Derive documents_produced from structured discoveries
            has_actionable = any(
                d.category != DiscoveryCategory.OBSERVATION
                for d in (impl_result.discoveries if impl_result else [])
            )

            return TaskExecutionResult(
                success=True,
                status=TaskStatus.COMPLETED,
                documents_produced=has_actionable,
                discoveries=impl_result.discoveries if impl_result else [],
            )

        except Exception as e:
            self.emitter.log_message("ERROR", f"Implementation failed: {e}")
            self._store_changelog_on_task()
            await self._rollback()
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
        solution_document: str,
        attempt: int,
    ) -> tuple[TaskExecutionResult | None, str | None]:
        """Run all verification steps with fix-on-failure handling.

        Uses dynamic phase indices based on self._verification_base_idx,
        which shifts when fix phases are inserted.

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
        base = self._verification_base_idx

        # Phase: Quick Build (base + 0)
        qbuild_idx = base
        self._start_phase(qbuild_idx)
        build_ok, build_error = await self._quick_build()
        if not build_ok:
            self._complete_phase(qbuild_idx, success=False)
            return await self._handle_verification_failure(
                "Quick Build",
                qbuild_idx,
                build_error,
                implementation_summary,
                solution_document,
                attempt,
            )
        self._complete_phase(qbuild_idx, success=True)

        # Phase: Review (base + 1)
        review_idx = base + 1
        self._start_phase(review_idx)
        self.emitter.sub_phase_started(self.task.id, "review")
        review_start = time.time()
        task_ok, task_error = await self._verify_task(requirements, implementation_summary)
        review_duration = int((time.time() - review_start) * 1000)
        self.emitter.sub_phase_completed(self.task.id, "review", review_duration, task_ok)
        if not task_ok:
            self._complete_phase(review_idx, success=False)
            return await self._handle_verification_failure(
                "Review",
                review_idx,
                task_error,
                implementation_summary,
                solution_document,
                attempt,
            )
        self._complete_phase(review_idx, success=True)

        # Phases: Verification steps from config (base + 2, base + 3, ...)
        verify_steps = self.context.verification.steps

        for i, step in enumerate(verify_steps):
            phase_idx = base + 2 + i
            name = step.name
            cmd = step.command
            timeout = step.timeout
            self._start_phase(phase_idx)
            self.emitter.verify_step_started(self.task.id, name)
            step_start = time.time()

            result = await async_run_command(
                cmd,
                cwd=self.project_root,
                timeout=timeout,
                log_fn=self.emitter.subprocess_completed,
            )

            step_duration = int((time.time() - step_start) * 1000)

            if not result.success:
                self.emitter.verify_step_completed(self.task.id, name, False, step_duration)
                self._complete_phase(phase_idx, success=False)
                return await self._handle_verification_failure(
                    name,
                    phase_idx,
                    f"{name} failed:\n{result.output}",
                    implementation_summary,
                    solution_document,
                    attempt,
                )

            self.emitter.verify_step_completed(self.task.id, name, True, step_duration)
            self._complete_phase(phase_idx, success=True)

        # All verification passed
        return None, implementation_summary

    async def _handle_verification_failure(
        self,
        step_name: str,
        failed_phase_idx: int,
        error: str | None,
        implementation_summary: str,
        solution_document: str,
        attempt: int,
    ) -> tuple[TaskExecutionResult | None, str | None]:
        """Handle a verification step failure by adding a new verification cycle.

        Cleans up incomplete phases and inserts a complete new cycle:
        Fix Attempt N, Quick Build N+1, Review N+1, Build N+1, Lint N+1, Test N+1

        Uses cycle detection: if after a fix the code returns to a previously
        seen state, the task fails (prevents infinite fix loops).

        Args:
            step_name: Name of the failing step for logging
            failed_phase_idx: Index of the phase that failed
            error: Error message from the failing step
            implementation_summary: Current implementation summary
            solution_document: Original analysis document
            attempt: Current attempt number

        Returns:
            Tuple of (result, updated_summary):
            - If can retry: (None, None) - caller should continue loop
            - If cycle detected or safety limit: (TaskExecutionResult, None)
        """
        # Safety limit check
        if attempt >= self.MAX_FIX_ATTEMPTS:
            self._store_changelog_on_task()
            await self._rollback()
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=f"{step_name} failed: reached safety limit of {self.MAX_FIX_ATTEMPTS} attempts",
            ), None

        # Prepare error details for model selection and fix prompt
        error_details = (
            truncate_output(deduplicate_errors(error))
            if error
            else f"{step_name} failed (no details)"
        )
        if self._regression_context:
            error_details = f"{self._regression_context}\n\n{error_details}"
            self._regression_context = None

        # Opus budget check using processed error details (same input _fix will use)
        selected_model = self._select_fix_model(error_details)
        if selected_model == "opus" and self._opus_attempts >= self.MAX_OPUS_ATTEMPTS:
            self._store_changelog_on_task()
            await self._rollback()
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=(
                    f"{step_name} failed: exhausted Opus budget "
                    f"({self.MAX_OPUS_ATTEMPTS} attempts). "
                    f"Remaining errors require manual intervention."
                ),
            ), None

        self.emitter.log_message("WARNING", f"{step_name} failed: {error}")

        assert self.state.current_execution is not None

        # 1. Delete all incomplete phases after the failed one (keeps Committing)
        self.state.current_execution.delete_phases_from(failed_phase_idx + 1)

        # 2. Build the new verification cycle phase names (dynamic from config)
        self._fix_count += 1
        next_attempt = attempt + 1
        new_phases = [
            f"Fix Attempt {self._fix_count}",
            f"Quick Build {next_attempt}",
            f"Review {next_attempt}",
        ]
        # Add verification step names from config
        for step in self.context.verification.steps:
            new_phases.append(f"{step.name} {next_attempt}")

        # 3. Insert new phases before Committing
        fix_idx = self.state.current_execution.insert_phases_before_last(new_phases)

        # 4. Update phase indices for next verification cycle
        self._verification_base_idx = fix_idx + 1  # Quick Build N+1 starts after Fix
        self._commit_phase_idx = len(self.state.current_execution.phases) - 1

        # 5. Emit updated phases to TUI
        self._emit_phases()

        # 6. Reset error baseline when the failing step changes (Bug #6: avoid
        #    comparing error counts across unrelated verification steps).
        if step_name != self._last_failing_step:
            self._last_error_count = None
            self._last_failing_step = step_name

        # 7. Record pre-fix error count for regression detection
        pre_fix_error_count = self._count_errors_in_output(error_details) if error else 0
        if self._last_error_count is None:
            self._last_error_count = pre_fix_error_count

        # 8. Run the fix phase with deduplicated errors (error_details computed above)
        self._start_phase(fix_idx)
        self.emitter.sub_phase_started(self.task.id, "fix")
        fix_start = time.time()
        fix_result = await self._fix(
            error_details, implementation_summary, solution_document, attempt, selected_model
        )
        self.emitter.sub_phase_completed(
            self.task.id, "fix", int((time.time() - fix_start) * 1000), True
        )
        self._complete_phase(fix_idx, success=True)

        # 8b. Record fix attempt and generate changelog (S6)
        self._fix_attempt_data.append(
            {
                "attempt": str(attempt),
                "step": step_name,
                "error": error_details[:500],
                "fix_changes": ", ".join(fix_result.changes_made),
                "fix_files": ", ".join(fix_result.files_modified),
                "fix_confidence": fix_result.confidence,
            }
        )
        await self._generate_changelog()

        # 9. Regression detection: re-run the failing step to compare error counts.
        #    No git stash revert — if a regression is detected, pass context to the
        #    next fix attempt and let it self-correct. This avoids the complexity and
        #    failure modes of stash-based revert (merge conflicts, stash ordering,
        #    clean-tree edge cases).
        regression_cmd, regression_timeout = self._get_regression_check_command(step_name)
        quick_result = await async_run_command(
            regression_cmd,
            cwd=self.project_root,
            timeout=regression_timeout,
        )
        if not quick_result.success:
            new_error_count = self._count_errors_in_output(quick_result.output)
            if self._last_error_count is not None and new_error_count > self._last_error_count:
                # Regression detected - inform next fix attempt via context
                self.emitter.log_message(
                    "WARNING",
                    f"Regression detected: errors {self._last_error_count} -> {new_error_count}.",
                )
                self._regression_context = (
                    f"REGRESSION WARNING: The previous fix attempt (attempt {attempt}) "
                    f"increased errors from {self._last_error_count} to {new_error_count}.\n"
                    f"The regression was NOT reverted — the current code has the regressed state.\n"
                    f"You must fix the regression AND the original errors. "
                    f"Try a different approach."
                )
                # Don't update _last_error_count - keep the lower baseline
            else:
                self._last_error_count = new_error_count
        else:
            self._last_error_count = 0

        # 10. Cycle detection: check if we've seen this code state before
        state_hash = await self._get_code_state_hash()
        if state_hash in self._seen_states:
            self.emitter.log_message(
                "ERROR", "Cycle detected: code returned to a previously seen state"
            )
            self._store_changelog_on_task()
            await self._rollback()
            return TaskExecutionResult(
                success=False,
                status=TaskStatus.FAILED,
                documents_produced=False,
                error_message=f"{step_name} failed: fix cycle detected (code returned to previous state)",
            ), None
        self._seen_states.add(state_hash)

        return None, None  # Signal to retry

    def _select_fix_model(self, error_text: str) -> str:
        """Select model for fix attempt based on error count."""
        error_count = self._count_errors_in_output(error_text)

        if error_count >= self.OPUS_ERROR_THRESHOLD:
            if self._opus_attempts < self.MAX_OPUS_ATTEMPTS:
                return "opus"
        return "sonnet"

    def _count_errors_in_output(self, output: str) -> int:
        """Count unique error patterns in build/test output.

        Handles:
        - Compiler errors: "error:" (gcc/clang), "error C" (MSVC)
        - Test failures: "FAILED" (pytest/doctest), "Failed" (CTest)
        """
        path_pattern = re.compile(r"^[^\s:]+:\d+[:\d]*:\s*")
        errors: set[str] = set()
        for line in output.splitlines():
            stripped = path_pattern.sub("", line.strip())
            if stripped.startswith(("error:", "error C")) or re.match(
                r"^FAIL(ED)?\b", stripped, re.IGNORECASE
            ):
                errors.add(stripped[:100])
        return len(errors)

    def _get_regression_check_command(self, step_name: str) -> tuple[list[str], int]:
        """Return the shell command and timeout for regression-checking a failed step.

        Maps verification step names to the commands that produced them,
        so regression detection re-runs the same check that originally failed.
        """
        # Quick Build uses the first verification step (typically Build)
        if step_name == "Quick Build":
            first_step = (
                self.context.verification.steps[0] if self.context.verification.steps else None
            )
            if first_step:
                return first_step.command, self.BUILD_TIMEOUT
            return ["echo", "no verification configured"], 10

        # Look up step by name in verification config
        step = self.context.verification.get(step_name)
        if step:
            return step.command, step.timeout

        # For Review or unknown steps, fall back to first step (code changes should compile)
        first_step = self.context.verification.steps[0] if self.context.verification.steps else None
        if first_step:
            return first_step.command, self.BUILD_TIMEOUT
        return ["echo", "no verification configured"], 10

    async def _get_code_state_hash(self) -> str:
        """Get a hash of the current code state for cycle detection.

        Uses git diff HEAD to capture all uncommitted changes.
        """
        import hashlib

        result = await async_run_command(
            ["git", "diff", "HEAD"],
            cwd=self.project_root,
            timeout=30,
            log_fn=None,  # Don't log this internal operation
        )
        # Hash the diff output (empty diff is valid - means clean state)
        return hashlib.sha256(result.output.encode()).hexdigest()

    def _store_changelog_on_task(self) -> None:
        """Store accumulated changelog on task for planner context (S5/S6)."""
        if self._changelog_text:
            self.task.changelog_summary = self._changelog_text

    async def _generate_changelog(self) -> None:
        """Generate fix attempt changelog via Haiku query (S6).

        Summarizes all fix attempts so far into a structured changelog.
        The result is stored in self._changelog_text for inclusion in
        subsequent fix prompts. Falls back to raw data on Haiku failure.
        """
        if not self._fix_attempt_data:
            return

        raw_text = ""
        for entry in self._fix_attempt_data:
            raw_text += f"\nAttempt {entry['attempt']}:\n"
            raw_text += f"  Failed step: {entry['step']}\n"
            raw_text += f"  Error: {entry['error']}\n"
            raw_text += f"  Fix applied: {entry['fix_changes']}\n"
            raw_text += f"  Files modified: {entry['fix_files']}\n"
            raw_text += f"  Confidence: {entry['fix_confidence']}\n"

        prompt = f"""Summarize the following fix attempts into a structured changelog.

FIX ATTEMPT DATA:
{raw_text}

For each attempt, provide:
- attempt_number
- what_changed (1-2 sentences)
- error_signature (the key error pattern)
- root_cause_identified (true if the fix agent identified why the error occurs)
- approach_category (short label like "add include", "reorder declarations", etc.)

If the same error keeps recurring across attempts, set recurring_error to describe it."""

        try:
            changelog = await query(
                self.context,
                prompt,
                output_model=ChangelogEntry,
                model="haiku",
            )

            lines = []
            for a in changelog.attempts:
                root_cause_tag = (
                    "root cause identified" if a.root_cause_identified else "no root cause"
                )
                lines.append(
                    f"- Attempt {a.attempt_number}: {a.what_changed} "
                    f"[{a.approach_category}] ({root_cause_tag})"
                )
            if changelog.recurring_error:
                lines.append(f"\nRECURRING ERROR: {changelog.recurring_error}")

            self._changelog_text = "\n".join(lines)
        except Exception as e:
            self.emitter.log_message("WARNING", f"Changelog generation failed: {e}")
            self._changelog_text = raw_text

    async def _get_diff_stats(self) -> tuple[int, int, int]:
        """Get current diff stats (lines modified, added, deleted) from git.

        Returns:
            Tuple of (modified, added, deleted) line counts.
            Modified is approximated as min(added, deleted) since git diff
            --numstat only reports insertions and deletions.
        """
        result = await async_run_command(
            ["git", "diff", "HEAD", "--numstat", "--", ":!.epic/"],
            cwd=self.project_root,
            timeout=30,
            log_fn=None,
        )
        total_added = 0
        total_deleted = 0
        for line in result.output.strip().splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                try:
                    added = int(parts[0]) if parts[0] != "-" else 0
                    deleted = int(parts[1]) if parts[1] != "-" else 0
                    total_added += added
                    total_deleted += deleted
                except ValueError:
                    continue
        # Approximate modified as the overlap between added and deleted
        modified = min(total_added, total_deleted)
        net_added = total_added - modified
        net_deleted = total_deleted - modified
        return modified, net_added, net_deleted

    def _check_scope_exceeded(
        self, complexity: TaskComplexity, modified: int, added: int, deleted: int
    ) -> DiscoveryItem | None:
        """Check if diff stats exceed planner estimates by the multiplier threshold.

        Returns a scope_exceeded DiscoveryItem if any metric exceeds 3x the
        planner's estimate, None otherwise. Metrics with estimate=0 are skipped
        (treated as "no limit").
        """
        # All-zero estimates effectively disable the circuit breaker for this task
        if (
            complexity.max_lines_modified == 0
            and complexity.max_lines_added == 0
            and complexity.max_lines_deleted == 0
        ):
            self.emitter.log_message(
                "WARNING",
                "All complexity estimates are 0; scope circuit breaker has no thresholds",
            )
            return None

        multiplier = self.SCOPE_EXCEEDED_MULTIPLIER
        breaches: list[str] = []

        if (
            complexity.max_lines_modified > 0
            and modified > multiplier * complexity.max_lines_modified
        ):
            breaches.append(
                f"modified: {modified} actual vs {complexity.max_lines_modified} estimated"
            )
        if complexity.max_lines_added > 0 and added > multiplier * complexity.max_lines_added:
            breaches.append(f"added: {added} actual vs {complexity.max_lines_added} estimated")
        if complexity.max_lines_deleted > 0 and deleted > multiplier * complexity.max_lines_deleted:
            breaches.append(
                f"deleted: {deleted} actual vs {complexity.max_lines_deleted} estimated"
            )

        if not breaches:
            return None

        return DiscoveryItem(
            summary=(
                f"Scope exceeded planner estimates by >{multiplier}x. "
                f"Breaches: {'; '.join(breaches)}. "
                f"Planner estimates: modified={complexity.max_lines_modified}, "
                f"added={complexity.max_lines_added}, deleted={complexity.max_lines_deleted}. "
                f"Actual: modified={modified}, added={added}, deleted={deleted}."
            ),
            category=DiscoveryCategory.SCOPE_EXCEEDED,
        )

    def _emit_phases(self) -> None:
        """Emit phase update event to refresh TUI."""
        assert self.state.current_execution is not None
        self.emitter.task_phase_updated(
            task_id=self.task.id,
            phases=self.state.current_execution.get_phases_for_event(),
            current_phase_index=self.state.current_execution.current_phase_index,
        )

    def _build_structural_map(self) -> str:
        """Build text representation of task's position in tree."""
        levels = self.state.get_structural_map(self.task)
        if not levels:
            return ""

        lines = ["STRUCTURAL CONTEXT (your position in the task tree):"]
        for level in levels:
            lines.append(f"\n  Under '{level['parent_name']}':")
            for s in level["siblings"]:
                marker = ""
                if s.get("is_current"):
                    marker = " <-- YOU ARE HERE"
                elif s.get("is_current_ancestor"):
                    marker = " <-- (ancestor)"
                status_str = s["status"]
                lines.append(f"    [{status_str}] {s['name']} ({s['type']}){marker}")

        return "\n".join(lines)

    async def _analyze(self, requirements: str, visible_context: str) -> str:
        """Analyze and document detailed solution."""
        docs_section = f"\n\n{visible_context}\n" if visible_context else ""
        requirements_section = f"\n\nREQUIREMENTS:\n{requirements}\n" if requirements else ""

        structural_map = self._build_structural_map()

        prompt = f"""Perform thorough analysis and document the detailed solution.

TASK NAME: {self.task.name}

TASK DESCRIPTION:
{self.task.description}

VERIFICATION CRITERIA (defines exactly what success looks like):
{self._formatted_verification_criteria}

SCOPE BOUNDARY: Only implement what is described above. Do not expand scope
beyond what the task name, description, and verification criteria specify.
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

IMPLEMENTATION STRATEGY ANALYSIS:
Before planning manual edits, consider whether shell tools or scripts would be more
efficient and robust. Evaluate the task against these criteria:

1. **Shell tools (sed, awk, grep)** - Prefer when:
   - Simple text replacements across multiple files (rename function, update import)
   - Pattern-based changes that are consistent (e.g., `old_name` -> `new_name`)
   - Changes that can be expressed as regex substitutions
   - Example: `sed -i 's/old_func/new_func/g' src/*.cpp`

2. **Python script** - Prefer when:
   - Changes require parsing/understanding code structure (AST-aware changes)
   - Complex conditional logic (e.g., "rename X only when used as Y")
   - Need to maintain state across files (e.g., track what was changed)
   - Changes involve multiple related transformations
   - Example: Script to update all call sites with proper argument reordering
   - IMPORTANT: Scripts must be created in .epic/local/ (gitignored), NEVER in project root

3. **Manual editing** - Prefer when:
   - Few files with unique, non-repetitive changes
   - Changes require human judgment per-instance
   - New code being written (not transformed)

4. **Hybrid** - Prefer when:
   - Bulk mechanical changes (use tools) + targeted manual adjustments
   - Example: sed for 90% of renames, manual fix for edge cases

CRITICAL: For tasks involving 5+ similar changes, you MUST justify why manual editing
is better than automated tools. "It's faster" is not valid - tools are faster AND
more reliable for repetitive changes.

{structural_map}

Create a detailed implementation plan:
1. Exact files to create/modify
2. Specific changes in each file
3. Order of operations
4. Edge cases to handle
5. How each requirement will be satisfied
6. Implementation approach (manual, shell_tools, script, or hybrid)

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The epic orchestrator runs build, lint, and test automatically after your work completes
- You should NOT run build, lint, or test commands directly
- Focus on analysis and planning only
- The orchestrator will handle all project-level verification

RESPONSE FORMAT:
Return your analysis using the StructuredOutput tool with ALL required fields:
- files_to_modify: ["path/to/file1.cpp", "path/to/file2.h", ...]
- changes: ["Description of change 1", "Description of change 2", ...]
- order_of_operations: ["Step 1: ...", "Step 2: ...", ...]
- edge_cases: ["Edge case 1", "Edge case 2", ...]
- requirement_mapping: "How each requirement maps to implementation"
- scope_findings: "Any granularity violations found" (optional, null if none)
- approach_strategy: {{
    "strategy_type": "manual" | "shell_tools" | "script" | "hybrid",
    "rationale": "Why this approach is best",
    "tool_suggestions": ["specific command or script pattern", ...] (if not manual)
  }}

CRITICAL: Pass the JSON object directly - do NOT wrap it in an "input" field."""

        analysis = await query(
            self.context,
            prompt,
            model="sonnet",
            output_model=AnalysisResult,
            tools=Tools.READ,
        )

        # Emit structured output event for logging/display
        self.emitter.structured_output("analysis", analysis.model_dump())

        return analysis.format_as_document()

    async def _implement(self, solution_document: str) -> ImplementationResult:
        """Execute implementation according to plan.

        Uses fresh session to avoid analysis bias - receives plan as explicit text.
        """
        prompt = f"""Implement the solution according to the plan.

IMPLEMENTATION PLAN:
{solution_document}

IMPLEMENTATION APPROACH:
The plan specifies an implementation approach (manual, shell_tools, script, or hybrid).
Follow the recommended approach:

**If shell_tools**: Use the suggested commands (sed, awk, etc.) via Bash tool.
  - Run commands exactly as suggested, or adapt for the actual file paths
  - Verify changes with grep or diff after running
  - Shell tools are PREFERRED for bulk text replacements - they are faster and more reliable

**If script**: Write and execute a Python script via Bash tool.
  - IMPORTANT: Create scripts in .epic/local/ directory (e.g., .epic/local/convert.py)
  - NEVER create scripts in the project root or src/ directories
  - Script should handle all files in one run
  - Print summary of changes made
  - Scripts in .epic/local/ are gitignored and won't be accidentally committed

**If hybrid**: Use tools for bulk changes, then manual edits for exceptions.
  - Run automated changes first
  - Document what was automated vs manual

**If manual**: Use Edit tool for each file change.
  - Only use manual editing when the plan explicitly recommends it
  - Or when tool-based approaches have failed

Execute the implementation:
1. Follow the recommended approach from the plan
2. Make all necessary code changes
3. Follow existing code conventions
4. Keep changes minimal and focused
5. Do not add unnecessary features or refactoring

CLEANUP REQUIREMENTS (CRITICAL):
- Do NOT leave temporary scripts, helper files, or conversion tools in the repository
- If you create helper scripts, put them in .epic/local/ (gitignored)
- Do NOT add debug print statements, TODO comments, or temporary code markers
- Do NOT leave commented-out code blocks
- The commit should contain ONLY the changes necessary to satisfy the task requirements

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The epic orchestrator runs build, lint, and test automatically after your work completes
- You should NOT run build, lint, or test commands directly
- Focus on implementing the changes only
- The orchestrator will handle all project-level verification

If you discover something unexpected during implementation, add it to the
discoveries list with the appropriate category:

DISCOVERY CATEGORIES:
- observation: Informational only. You noticed something interesting but it does NOT
  affect the plan. Examples: "The existing code already had a similar pattern",
  "Found a pre-existing minor style inconsistency". Does NOT trigger replanning.
- new_work: New tasks are needed that were not in the original plan. Examples:
  "Found 3 additional call sites that need updating", "This change requires a
  migration script". TRIGGERS replanning.
- design_invalidated: A design assumption is wrong and the approach needs rethinking.
  Examples: "The API we planned to use is deprecated", "The data structure cannot
  support the required operation". TRIGGERS replanning.
- knowledge_gap: A critical unknown was found that blocks confident implementation.
  Examples: "Unclear how the caching layer handles invalidation",
  "Need to understand the threading model before proceeding". TRIGGERS replanning.

IMPORTANT: If you have nothing to report, leave discoveries as an empty list.
Do NOT create items with category 'observation' just to narrate that everything
went as planned.

RESPONSE FORMAT:
Return your result using the StructuredOutput tool with these fields:
- implementation_summary: "Brief summary of changes made"
- discoveries: [] (empty list if nothing to report, or list of {{summary, category}} objects)

CRITICAL: Pass the JSON object directly - do NOT wrap it in an "input" field."""

        writer = self.create_writer()
        impl_result = await query(
            self.context,
            prompt,
            model="sonnet",
            output_model=ImplementationResult,
            tools=Tools.READ | Tools.WRITE | Tools.EXECUTE,
            doc_scope=writer,
        )

        # Log discovery decisions for debugging replan suppression
        if impl_result.discoveries:
            for d in impl_result.discoveries:
                self.emitter.log_message(
                    "DEBUG",
                    f"Discovery [{d.category.value}]: {d.summary}",
                )

        # Record findings for any non-observation discoveries
        actionable = [
            d for d in impl_result.discoveries if d.category != DiscoveryCategory.OBSERVATION
        ]
        if actionable:
            lines = [
                f"# Findings: {self.task.description}",
                "",
                "## Discoveries During Implementation",
                "",
            ]
            for d in impl_result.discoveries:
                lines.append(f"- **[{d.category.value}]** {d.summary}")
            lines.extend(
                [
                    "",
                    "## Implications",
                    "These discoveries were made during implementation and may require plan adjustments.",
                    "",
                ]
            )
            findings_content = "\n".join(lines)

            await writer.record(
                content=findings_content,
                context=f"Implementation discoveries for task: {self.task.description}",
            )

        return impl_result

    async def _quick_build(self) -> tuple[bool, str | None]:
        """Run quick build check. Returns (success, error_message).

        Uses the first verification step from config (typically Build).
        If no verification steps are configured, returns success.
        """
        if not self.context.verification.steps:
            return True, None

        first_step = self.context.verification.steps[0]
        result = await async_run_command(
            first_step.command,
            cwd=self.project_root,
            timeout=self.BUILD_TIMEOUT,
            log_fn=self.emitter.subprocess_completed,
        )

        if result.success:
            return True, None
        return False, result.output

    async def _triage_reviewers(self, implementation_summary: str) -> list[str]:
        """Triage which reviewers to run using Sonnet.

        Returns list of reviewer names to execute.
        """
        reviewer_descriptions = "\n".join(
            f"- **{r['name']}**: {r['description']} (When: {r['when']})" for r in REVIEWERS
        )

        prompt = f"""Select which reviewers should run for this implementation.

NOTE: A basic objective-check has already passed, confirming the task objective was achieved.
Select additional reviewers for quality checks.

TASK DESCRIPTION:
{self.task.description}

IMPLEMENTATION SUMMARY:
{implementation_summary}

AVAILABLE REVIEWERS:
{reviewer_descriptions}

Select the reviewers that are relevant for quality verification.
Return the names of selected reviewers."""

        triage = await query(
            self.context,
            prompt,
            model="sonnet",
            output_model=TriageResult,
            tools=Tools.NONE,
        )

        # Validate reviewer names
        valid_names = {r["name"] for r in REVIEWERS}
        selected = [name for name in triage.selected_reviewers if name in valid_names]

        self.emitter.log_message("DEBUG", f"Triage selected reviewers: {selected}")
        return selected

    async def _run_reviewer(
        self,
        reviewer: dict[str, str],
        requirements: str,
        implementation_summary: str,
    ) -> tuple[bool, str | None]:
        """Run a single reviewer and return (passed, error_message)."""
        prompt = reviewer["prompt_template"].format(
            requirements=requirements,
            verification_criteria=self._formatted_verification_criteria,
            implementation_summary=implementation_summary,
        )

        verification = await query(
            self.context,
            prompt,
            model="opus",
            output_model=VerificationResult,
            tools=Tools.READ,
        )

        if verification.is_success():
            return True, None
        return False, f"[{reviewer['name']}] {verification.get_message()}"

    async def _run_objective_check(
        self, requirements: str, implementation_summary: str
    ) -> tuple[bool, str | None]:
        """Run basic objective check before triage reviewers.

        This is a mandatory first-pass review that checks the most fundamental
        question: does the implementation accomplish the task's objective?

        Returns (True, None) if objective is achieved, (False, error) otherwise.
        """
        prompt = f"""Verify that the task objective has been achieved.

TASK OBJECTIVE:
{self.task.description}

REQUIREMENTS:
{requirements}

IMPLEMENTATION SUMMARY (DO NOT TRUST - VERIFY BY READING FILES):
{implementation_summary}

YOUR JOB:
Determine if the task objective has been accomplished OR was already satisfied.

VERIFICATION RULES:
1. READ THE ACTUAL SOURCE FILES to verify changes were made
2. DO NOT trust the implementation summary - it may be inaccurate
3. Use the Read tool to inspect files mentioned in the task and summary
4. If the objective requires adding/modifying code, verify that code exists

PASS CONDITIONS:
- The objective is demonstrably achieved (verified by reading files)
- The objective was already satisfied before implementation (nothing to do)

FAIL CONDITIONS:
- Cannot find evidence that the objective was achieved
- Required files were not modified
- Required code/functionality does not exist in the files

DO NOT RUN BUILD, LINT, OR TEST COMMANDS.
The orchestrator handles verification commands separately."""

        self.emitter.log_message("DEBUG", "Running reviewer: objective-check")
        verification = await query(
            self.context,
            prompt,
            model="opus",
            output_model=VerificationResult,
            tools=Tools.READ,
        )

        if verification.is_success():
            return True, None
        return False, f"[objective-check] {verification.get_message()}"

    async def _verify_task(
        self, requirements: str, implementation_summary: str
    ) -> tuple[bool, str | None]:
        """Verify task via two-phase review.

        Phase 1: Objective check (always runs) - verifies basic goal achievement
        Phase 2: Triage reviewers (only if Phase 1 passes) - thorough quality checks
        """
        # Phase 1: Basic objective check (mandatory, always runs first)
        passed, error = await self._run_objective_check(requirements, implementation_summary)
        if not passed:
            return False, error

        # Phase 2: Triage and run additional reviewers
        selected_names = await self._triage_reviewers(implementation_summary)

        # Run selected reviewers sequentially.
        # Reviewers are independent and could theoretically run via asyncio.gather,
        # but sequential execution avoids Log View interleaving complications in the TUI.
        reviewer_lookup = {r["name"]: r for r in REVIEWERS}
        failures: list[str] = []

        for name in selected_names:
            reviewer = reviewer_lookup.get(name)
            if not reviewer:
                continue

            self.emitter.log_message("DEBUG", f"Running reviewer: {name}")
            passed, error = await self._run_reviewer(reviewer, requirements, implementation_summary)

            if not passed:
                failures.append(error or f"Reviewer {name} failed")

        if failures:
            return False, "\n\n".join(failures)
        return True, None

    async def _fix(
        self,
        failure_details: str,
        implementation_summary: str,
        solution_document: str,
        attempt: int,
        model: str,
    ) -> FixResult:
        """Fix verification failures using the pre-selected model.

        Uses fresh session per fix to avoid accumulated bias from prior attempts.
        Includes accumulated changelog from prior fix attempts (S6) so the agent
        can avoid repeating failed approaches.

        Args:
            failure_details: Error messages and failure information
            implementation_summary: Summary of previous implementation
            solution_document: Original analysis/plan document for context
            attempt: Current attempt number (1-based)
            model: Pre-selected model ("sonnet" or "opus")

        Returns:
            FixResult describing what was changed.
        """
        if model == "opus":
            self._opus_attempts += 1
            self.emitter.log_message(
                "INFO",
                f"Escalating to Opus for fix attempt {attempt} "
                f"(opus attempt {self._opus_attempts}/{self.MAX_OPUS_ATTEMPTS})",
            )

        changelog_section = ""
        if self._changelog_text:
            changelog_section = f"""
PREVIOUS FIX ATTEMPTS (do NOT repeat approaches that already failed):
{self._changelog_text}
"""

        prompt = f"""Fix the verification failures.

ORIGINAL PLAN:
{solution_document}

FAILURE DETAILS:
{failure_details}
{changelog_section}
PREVIOUS IMPLEMENTATION SUMMARY:
{implementation_summary}

Fix the issues:
1. Analyze the failure details to understand what went wrong
2. Refer to the original plan for intended design
3. Address each failure specifically
4. Do not introduce new issues
5. Keep changes minimal

IMPORTANT - DO NOT RUN BUILD/LINT/TEST:
- The orchestrator will re-run verification after you make fixes
- You should NOT run build, lint, or test commands directly
- Focus on fixing the specific issues identified
- The orchestrator will handle re-verification

RESPONSE FORMAT:
Return your result using the StructuredOutput tool with these fields:
- files_modified: ["path/to/file1.cpp", ...]
- issues_addressed: ["Issue 1 fixed by...", "Issue 2 fixed by...", ...]
- changes_made: ["Summary of change 1", "Summary of change 2", ...]
- confidence: "high", "medium", or "low"

CRITICAL: Pass the JSON object directly - do NOT wrap it in an "input" field."""

        writer = self.create_writer()
        return await query(
            self.context,
            prompt,
            model=model,
            output_model=FixResult,
            tools=Tools.READ | Tools.WRITE | Tools.EXECUTE,
            doc_scope=writer,
        )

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
- Optional body with more details if needed"""

        # Commit message generation uses no tools - pure text generation
        commit = await query(
            self.context,
            prompt,
            model="sonnet",
            output_model=CommitMessage,
        )

        if not commit.commit_message:
            raise RuntimeError("Agent returned empty commit message")

        # Perform commit
        return await self._perform_commit(commit.commit_message)

    async def _perform_commit(self, message: str) -> str:
        """Stage all changes and commit. Returns commit hash."""
        self.emitter.log_message("DEBUG", "Staging all changes...")
        self.emitter.log_message("INFO", f"Commit message:\n{message}")

        success, commit_hash, error = await async_git_stage_and_commit(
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

    async def _rollback(self) -> None:
        """Rollback uncommitted changes."""
        self.emitter.activity_update("Rolling back uncommitted changes...")

        success, error = await async_git_rollback(
            self.project_root,
            log_fn=self.emitter.subprocess_completed,
        )

        if not success:
            self.emitter.log_message("WARNING", error or "Rollback failed (no details)")

        self.emitter.activity_update("Rollback complete")

    async def _record_implementation_outcome(
        self,
        implementation_summary: str,
        impl_result: ImplementationResult | None,
    ) -> None:
        """Record implementation outcome into DocumentStore (post-task record).

        Records what was implemented, any discoveries, and the approach taken.

        """
        lines = [f"## Implementation: {self.task.description}", "", implementation_summary]
        if impl_result and impl_result.discoveries:
            lines.append("\n### Discoveries")
            for d in impl_result.discoveries:
                lines.append(f"- [{d.category.value}] {d.summary}")

        try:
            writer = self.create_writer()
            await writer.record(
                content="\n".join(lines),
                context=f"Implementation outcome for task: {self.task.description}",
            )
        except Exception as e:
            self.emitter.log_message(
                "WARNING", f"Post-implementation record failed (non-fatal): {e}"
            )
