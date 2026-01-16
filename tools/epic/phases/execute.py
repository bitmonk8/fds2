"""Phase 5: Execution - implement SMALL tasks."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..prompts import (
    EXECUTE_ANALYZE,
    EXECUTE_IMPLEMENT,
    EXECUTE_VERIFY_TASK,
    EXECUTE_FIX,
    EXECUTE_COMMIT_MESSAGE,
    EXECUTE_FEASIBILITY_CHECK,
    format_requirements,
    build_context_section,
)
from ..state import EpicState, Status


def write_temp_file(project_root: Path, name: str, content: str) -> Path:
    """Write content to a temp file in .epic/temp/ and return the path.

    This avoids passing large content on the command line to Claude.
    Claude can read the file to get the details it needs.
    """
    temp_dir = project_root / ".epic" / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    filepath = temp_dir / name
    filepath.write_text(content, encoding="utf-8")
    return filepath


def rollback_changes(project_root: Path, emitter: "EventEmitter | None" = None) -> None:
    """Discard all uncommitted changes to restore working directory to last commit.

    This is called when execution fails to prevent broken changes from affecting
    subsequent tasks.
    """
    if emitter:
        emitter.activity_update("Rolling back uncommitted changes...")

    # Discard all changes to tracked files
    result = subprocess.run(
        ["git", "checkout", "."],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    if emitter:
        emitter.subprocess_completed(["git", "checkout", "."], result.returncode, result.stdout, result.stderr)

    if result.returncode != 0:
        if emitter:
            emitter.log_message("WARNING", f"git checkout failed: {result.stderr}")

    # Remove untracked files (but not ignored ones)
    result = subprocess.run(
        ["git", "clean", "-fd"],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    if emitter:
        emitter.subprocess_completed(["git", "clean", "-fd"], result.returncode, result.stdout, result.stderr)

    if result.returncode != 0:
        if emitter:
            emitter.log_message("WARNING", f"git clean failed: {result.stderr}")

    if emitter:
        emitter.activity_update("Rollback complete")


async def run_execute(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter | None" = None,
) -> None:
    """
    Phase 5: SMALL Problem Execution

    5a: Thorough analysis, document solution
    5b: Implement solution
    5c: Verify task requirements
    5d: Verify project requirements (build, lint, test)
    5e: Fix if verification fails, re-verify
    5f: Generate commit message, perform commit

    On failure, all uncommitted changes are rolled back to prevent broken code
    from affecting subsequent tasks.
    """
    if emitter:
        emitter.activity_update("Phase 5: Execution")
    task_id = state.task_id

    requirements_text = format_requirements(state.problem.requirements)

    # Format intent fields for subtask context
    def format_list_or_default(items: list[str], default: str = "(not specified)") -> str:
        if not items:
            return default
        return "\n".join(f"- {item}" for item in items)

    context_section = build_context_section(
        state.parent_problem_description,
        state.parent_research_summary,
        state.problem.description,
        state.sibling_descriptions,
        parent_why=state.parent_why_intent,
        parent_anti_patterns=format_list_or_default(state.parent_anti_patterns),
        parent_negative_cases=format_list_or_default(state.parent_negative_cases),
    )

    # Wrap execution in try/except to rollback on failure
    try:
        # 5a: Analysis and solution documentation
        if emitter:
            emitter.activity_update("5a: Analyzing and documenting solution...")
        sub_phase_start = datetime.now()
        if emitter:
            emitter.execute_sub_phase_started(task_id, "Analyze")
        prompt = EXECUTE_ANALYZE.format(
            context_section=context_section,
            problem_description=state.problem.description,
            requirements=requirements_text,
            solution_approach=state.research.solution_approach,
        )
        response = await claude.invoke(prompt, continue_session=False)
        state.execution.solution_document = response.result
        if emitter:
            duration_ms = int((datetime.now() - sub_phase_start).total_seconds() * 1000)
            emitter.execute_sub_phase_completed(task_id, "Analyze", duration_ms)

        # 5a+: Feasibility check
        if emitter:
            emitter.activity_update("5a+: Checking subtask feasibility...")
        sibling_tasks = "\n".join(f"- {s}" for s in state.sibling_descriptions) if state.sibling_descriptions else "(none)"

        feasibility_prompt = EXECUTE_FEASIBILITY_CHECK.format(
            problem_description=state.problem.description,
            solution_document=state.execution.solution_document,
            sibling_tasks=sibling_tasks,
        )
        feasibility_response = await claude.invoke(feasibility_prompt, continue_session=True)

        if "FEASIBILITY: NO" in feasibility_response.result.upper():
            # Extract recommendation for replan
            match = re.search(r"RECOMMENDATION:\s*(.+?)(?:\n\n|\Z)", feasibility_response.result, re.DOTALL)
            recommendation = match.group(1).strip() if match else "Restructure subtasks"

            raise InfeasibleSubtaskError(
                f"Subtask cannot be completed independently.\n"
                f"Analysis: {feasibility_response.result}\n"
                f"Recommendation: {recommendation}"
            )

        if emitter:
            emitter.activity_update("Feasibility confirmed, proceeding with implementation")
        implementation_summary = ""

        while state.execution.verification_attempts < state.execution.max_verification_attempts:
            state.execution.verification_attempts += 1
            attempt = state.execution.verification_attempts
            if emitter:
                emitter.activity_update(f"Attempt {attempt}/{state.execution.max_verification_attempts}")

            # 5b: Implementation
            if emitter:
                emitter.activity_update("5b: Implementing solution...")
            sub_phase_start = datetime.now()
            if emitter:
                emitter.execute_sub_phase_started(task_id, "Implement")
            prompt = EXECUTE_IMPLEMENT.format(solution_document=state.execution.solution_document)
            response = await claude.invoke(prompt, continue_session=True)
            implementation_summary = response.result
            if emitter:
                duration_ms = int((datetime.now() - sub_phase_start).total_seconds() * 1000)
                emitter.execute_sub_phase_completed(task_id, "Implement", duration_ms)

            # 5b+: Quick build check (early failure detection)
            if emitter:
                emitter.activity_update("5b+: Quick build check...")
            sub_phase_start_build = datetime.now()
            if emitter:
                emitter.execute_sub_phase_started(task_id, "QuickBuild")

            quick_build = subprocess.run(
                ["python", "please.py", "build"],
                capture_output=True,
                text=True,
                cwd=project_root,
                timeout=120,  # 2 minute timeout for quick check
            )

            if emitter:
                duration_ms = int((datetime.now() - sub_phase_start_build).total_seconds() * 1000)
                emitter.execute_sub_phase_completed(
                    task_id,
                    "QuickBuild",
                    duration_ms,
                    success=(quick_build.returncode == 0)
                )

            if quick_build.returncode != 0:
                # Build failed immediately - likely structural problem
                error_summary = quick_build.stderr[:500] if quick_build.stderr else quick_build.stdout[:500]

                # Check if this looks like a structural issue vs implementation bug
                structural_indicators = [
                    "undefined type",
                    "undeclared identifier",
                    "no member named",
                    "use of undefined",
                    "incomplete type",
                    "no matching function",
                    "cannot convert",
                ]

                is_structural = any(ind in error_summary.lower() for ind in structural_indicators)

                if is_structural and attempt == 1:
                    # First attempt with structural failure - likely infeasible subtask
                    raise InfeasibleSubtaskError(
                        f"Build failed with structural errors on first attempt. "
                        f"This subtask may require changes that depend on later subtasks.\n"
                        f"Error: {error_summary}"
                    )
                else:
                    # Implementation bug - continue to fix cycle
                    if emitter:
                        emitter.log_message("WARNING", f"Build failed: {error_summary[:100]}...")
                    if attempt < state.execution.max_verification_attempts:
                        failures_file = write_temp_file(
                            project_root, "quick_build_failure.txt",
                            f"Build Output:\n{quick_build.stdout}\n\nBuild Errors:\n{quick_build.stderr}"
                        )
                        prompt = EXECUTE_FIX.format(
                            failures_file=failures_file,
                            implementation_summary=implementation_summary,
                        )
                        response = await claude.invoke(prompt, continue_session=True)
                        implementation_summary = response.result
                        continue
                    else:
                        raise ExecuteError(f"Build failed after {attempt} attempts: {error_summary}")

            if emitter:
                emitter.activity_update("Build passed, proceeding to verification")

            # 5c: Verify task requirements
            if emitter:
                emitter.activity_update("5c: Verifying task requirements...")
            sub_phase_start = datetime.now()
            if emitter:
                emitter.execute_sub_phase_started(task_id, "Verify")
            verification_criteria = state.verification_criteria or "(none specified)"
            prompt = EXECUTE_VERIFY_TASK.format(
                requirements=requirements_text,
                verification_criteria=verification_criteria,
                implementation_summary=implementation_summary,
            )
            response = await claude.invoke(prompt, continue_session=True)
            task_verification = response.result

            # Check if VERIFIED appears anywhere in response (Claude may include preamble)
            if "VERIFIED" not in task_verification.upper():
                if emitter:
                    emitter.log_message("WARNING", f"Task verification failed: {task_verification[:100]}...")
                if attempt < state.execution.max_verification_attempts:
                    if emitter:
                        emitter.activity_update("5e: Fixing issues...")
                    failures_file = write_temp_file(
                        project_root, "task_verification_failure.txt", task_verification
                    )
                    prompt = EXECUTE_FIX.format(
                        failures_file=failures_file,
                        implementation_summary=implementation_summary,
                    )
                    response = await claude.invoke(prompt, continue_session=True)
                    implementation_summary = response.result
                    continue
                else:
                    raise ExecuteError(f"Task verification failed after {attempt} attempts: {task_verification}")

            # 5d: Verify project requirements
            if emitter:
                emitter.activity_update("5d: Verifying project requirements...")
            project_failures = verify_project_requirements(project_root, task_id, emitter)

            if project_failures:
                if emitter:
                    emitter.log_message("WARNING", f"Project verification failed: {project_failures[:200]}...")
                if attempt < state.execution.max_verification_attempts:
                    if emitter:
                        emitter.activity_update("5e: Fixing project issues...")
                    failures_file = write_temp_file(
                        project_root, "project_verification_failure.txt", project_failures
                    )
                    prompt = EXECUTE_FIX.format(
                        failures_file=failures_file,
                        implementation_summary=implementation_summary,
                    )
                    response = await claude.invoke(prompt, continue_session=True)
                    implementation_summary = response.result
                    continue
                else:
                    raise ExecuteError(f"Project verification failed after {attempt} attempts: {project_failures}")

            # All verification passed
            if emitter:
                duration_ms = int((datetime.now() - sub_phase_start).total_seconds() * 1000)
                emitter.execute_sub_phase_completed(task_id, "Verify", duration_ms)
            break

        # 5f: Commit
        if emitter:
            emitter.activity_update("5f: Generating commit message...")
        sub_phase_start = datetime.now()
        if emitter:
            emitter.execute_sub_phase_started(task_id, "Commit")
        prompt = EXECUTE_COMMIT_MESSAGE.format(
            problem_description=state.problem.description,
            implementation_summary=implementation_summary,
        )
        response = await claude.invoke(prompt, continue_session=True)
        commit_message = parse_commit_message(response.result)

        if emitter:
            emitter.activity_update("Committing changes...")
        commit_hash = perform_commit(commit_message, project_root, emitter)
        state.execution.commit_hash = commit_hash
        if emitter:
            duration_ms = int((datetime.now() - sub_phase_start).total_seconds() * 1000)
            emitter.execute_sub_phase_completed(task_id, "Commit", duration_ms)

        state.status = Status.COMPLETED
        if emitter:
            emitter.activity_update(f"Committed: {commit_hash[:8]}")

    except Exception as e:
        # Rollback uncommitted changes to prevent broken code from affecting
        # subsequent tasks when this one fails
        if emitter:
            emitter.log_message("WARNING", f"Execution failed: {e}")
        rollback_changes(project_root, emitter)
        raise


def verify_project_requirements(
    project_root: Path,
    task_id: str | None = None,
    emitter: "EventEmitter | None" = None,
) -> str | None:
    """
    Run project verification: build, lint, test.
    Returns failure message if any fail, None if all pass.
    """
    import time

    commands = [
        ("Build", ["python", "please.py", "build"]),
        ("Lint", ["python", "please.py", "lint"]),
        ("Test", ["python", "please.py", "test"]),
    ]

    for name, cmd in commands:
        if emitter:
            emitter.log_message("DEBUG", f"Running {name} verification...")

        # Emit start event
        if emitter and task_id:
            emitter.verify_step_started(task_id, name)

        start_time = time.time()
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=project_root,
        )
        duration_ms = int((time.time() - start_time) * 1000)

        # Log subprocess to both file and TUI
        if emitter:
            emitter.subprocess_completed(cmd, result.returncode, result.stdout, result.stderr)
        success = result.returncode == 0

        # Emit completion event
        if emitter and task_id:
            emitter.verify_step_completed(task_id, name, success, duration_ms)

        if not success:
            if emitter:
                emitter.log_message("DEBUG", f"{name} verification failed")
            # Return immediately on first failure - no point running subsequent steps
            return f"{name} failed:\n{result.stdout}\n{result.stderr}"

        if emitter:
            emitter.log_message("DEBUG", f"{name} verification passed")

    return None


def parse_commit_message(response: str) -> str:
    """Extract commit message from COMMIT_MESSAGE: format."""
    # Look for COMMIT_MESSAGE: marker
    match = re.search(r"COMMIT_MESSAGE:\s*\n?(.*)", response, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    # Fallback: use entire response
    return response.strip()


def cleanup_windows_reserved_files(project_root: Path, emitter: "EventEmitter | None" = None) -> None:
    """Delete Windows reserved filenames that Claude Code may create.

    On Windows, names like NUL, CON, PRN, AUX, COM1-9, LPT1-9 are reserved
    device names. Git cannot stage these files, so we delete them before commit.
    """
    if sys.platform != "win32":
        return

    reserved_names = {
        "con", "prn", "aux", "nul",
        "com1", "com2", "com3", "com4", "com5", "com6", "com7", "com8", "com9",
        "lpt1", "lpt2", "lpt3", "lpt4", "lpt5", "lpt6", "lpt7", "lpt8", "lpt9",
    }

    for root, dirs, files in os.walk(project_root):
        # Skip .git directory
        if ".git" in dirs:
            dirs.remove(".git")

        for filename in files:
            # Check base name without extension
            base_name = filename.split(".")[0].lower()
            if base_name in reserved_names:
                filepath = Path(root) / filename
                try:
                    # Use UNC path to delete Windows reserved files
                    unc_path = rf"\\?\{filepath.resolve()}"
                    os.remove(unc_path)
                    if emitter:
                        emitter.log_message("DEBUG", f"Deleted Windows reserved file: {filepath}")
                except OSError as e:
                    if emitter:
                        emitter.log_message("WARNING", f"Failed to delete reserved file {filepath}: {e}")


def perform_commit(message: str, project_root: Path, emitter: "EventEmitter | None" = None) -> str:
    """Stage all changes and commit. Returns commit hash."""
    # Clean up Windows reserved files before staging
    cleanup_windows_reserved_files(project_root, emitter)

    if emitter:
        emitter.log_message("DEBUG", "Staging all changes...")
    # Stage all changes
    result = subprocess.run(
        ["git", "add", "-A"],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    if emitter:
        emitter.subprocess_completed(["git", "add", "-A"], result.returncode, result.stdout, result.stderr)
    if result.returncode != 0:
        err = ExecuteError(f"git add failed: {result.stderr}")
        if emitter:
            tb = traceback.format_exception(type(err), err, err.__traceback__)
            emitter.exception_logged(type(err).__name__, str(err), "git add failed", "".join(tb))
        raise err

    # Check if there are changes to commit
    result = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    if result.returncode == 0:
        # No changes staged - Claude Code may have already committed
        if emitter:
            emitter.log_message("DEBUG", "No staged changes, getting current HEAD")
        # Return the current HEAD as the commit hash
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            cwd=project_root,
        )
        return result.stdout.strip()

    # Commit
    if emitter:
        emitter.log_message("DEBUG", "Committing changes...")
        emitter.log_message("INFO", f"Commit message:\n{message}")
    result = subprocess.run(
        ["git", "commit", "-m", message],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    if emitter:
        emitter.subprocess_completed(["git", "commit", "-m", "..."], result.returncode, result.stdout, result.stderr)
    if result.returncode != 0:
        err = ExecuteError(f"git commit failed: {result.stderr}")
        if emitter:
            tb = traceback.format_exception(type(err), err, err.__traceback__)
            emitter.exception_logged(type(err).__name__, str(err), "git commit failed", "".join(tb))
        raise err

    # Get commit hash
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        cwd=project_root,
    )
    commit_hash = result.stdout.strip()
    if emitter:
        emitter.log_message("DEBUG", f"Commit created: {commit_hash}")
    return commit_hash


class ExecuteError(Exception):
    """Raised when execution fails."""
    pass


class InfeasibleSubtaskError(Exception):
    """Raised when a subtask cannot be completed independently."""
    pass
