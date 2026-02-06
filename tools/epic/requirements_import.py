"""Import pre-existing requirements documents for epic.

Handles validation and cleanup when starting a new epic with an existing
requirements document (skipping the interactive session).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from .agent import query
from .state import EPIC_DIR, REQUIREMENTS_PATH

# --- Schemas (single-use, co-located) ---


class SemanticValidationResult(BaseModel):
    """Result of requirements document semantic validation."""

    valid: bool = Field(description="True if valid requirements document")
    reason: str = Field(description="Brief explanation of the validation result")


if TYPE_CHECKING:
    from .agent import AgentContext


def paths_equal(path_a: Path, path_b: Path) -> bool:
    """Check if two paths refer to the same file.

    Handles relative paths and case-insensitive comparison on Windows.
    """
    try:
        resolved_a = path_a.resolve()
        resolved_b = path_b.resolve()
        # os.path.normcase lowercases on Windows, no-op on Unix
        return os.path.normcase(resolved_a) == os.path.normcase(resolved_b)
    except OSError:
        # If resolution fails (e.g., file doesn't exist), fall back to string comparison
        return os.path.normcase(str(path_a)) == os.path.normcase(str(path_b))


class RequirementsValidationError(Exception):
    """Raised when requirements document validation fails."""

    pass


class CleanupError(Exception):
    """Raised when cleanup operations fail."""

    pass


def validate_requirements_structure(content: str) -> list[str]:
    """Validate structural requirements of the document.

    Returns list of missing sections. Empty list means valid structure.
    """
    missing = []

    # Check for title (any H1 heading)
    if not re.search(r"^#\s+\S", content, re.MULTILINE):
        missing.append("Title (# heading)")

    # Required sections - case insensitive, flexible naming
    required_sections = [
        (r"##\s+why\b", "## Why"),
        (r"##\s+what\b", "## What"),
        (r"##\s+success\s+criteria\b", "## Success Criteria"),
        (r"##\s+(negative\s+cases|what\s+would\s+mean\s+failure)", "## Negative Cases"),
        (r"##\s+(anti-?patterns?|technically\s+correct\s+but\s+wrong)", "## Anti-Patterns"),
    ]

    for pattern, name in required_sections:
        if not re.search(pattern, content, re.IGNORECASE | re.MULTILINE):
            missing.append(name)

    # Success Criteria should have checkboxes
    success_match = re.search(
        r"##\s+success\s+criteria\b(.*?)(?=^##|\Z)",
        content,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    if success_match:
        success_section = success_match.group(1)
        if not re.search(r"-\s*\[\s*\]", success_section):
            missing.append("Success Criteria checkboxes (- [ ] format)")

    return missing


async def validate_requirements_semantic(content: str, context: AgentContext) -> tuple[bool, str]:
    """Validate requirements document semantically using an agent.

    Args:
        content: The requirements document content
        context: "AgentContext" for creating agents (metrics accumulated automatically)

    Returns (is_valid, reason).
    """
    prompt = f"""Validate this requirements document. It should be a valid epic requirements
document produced by an interactive requirements gathering session.

Check that:
1. It describes a software engineering task
2. The Why section explains motivation/business value
3. The What section describes concrete deliverables
4. Success Criteria are observable end states (not actions)
5. Negative Cases describe failure conditions
6. Anti-Patterns describe implementations to avoid

Be lenient - if the document was produced by a valid interactive session, accept it.
Only reject clearly invalid documents (e.g., not a requirements doc, missing content).

DOCUMENT:
```markdown
{content}
```"""

    try:
        validation = await query(
            context,
            prompt,
            output_model=SemanticValidationResult,
            model="haiku",
        )
        return validation.valid, validation.reason
    except Exception as e:
        # On agent error, fall back to structural validation only
        return True, f"Semantic validation skipped due to error: {e}"


async def validate_requirements(requirements_path: Path, context: AgentContext) -> tuple[bool, str]:
    """Validate a requirements document for import.

    Args:
        requirements_path: Path to the requirements document
        context: "AgentContext" for creating agents (metrics accumulated automatically)

    Returns (is_valid, message).
    """
    if not requirements_path.exists():
        return False, f"File not found: {requirements_path}"

    try:
        content = requirements_path.read_text(encoding="utf-8")
    except Exception as e:
        return False, f"Failed to read file: {e}"

    if not content.strip():
        return False, "File is empty"

    # Structural validation
    missing = validate_requirements_structure(content)
    if missing:
        return False, f"Missing required sections: {', '.join(missing)}"

    # Semantic validation (uses shared factory, metrics accumulated automatically)
    is_valid, reason = await validate_requirements_semantic(content, context)
    if not is_valid:
        return False, f"Semantic validation failed: {reason}"

    return True, "Document is valid"


def _run_git(args: list[str], cwd: Path) -> tuple[int, str, str]:
    """Run a git command and return (returncode, stdout, stderr)."""
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout, result.stderr


def _default_confirm_delete(branch: str) -> bool:
    """Default confirmation prompt for branch deletion."""
    try:
        response = input(f"Delete branch '{branch}'? (yes/no): ").strip().lower()
        return response in ("yes", "y")
    except (EOFError, KeyboardInterrupt):
        return False


def cleanup_git_state(
    project_root: Path,
    exclude_epic_dir: bool = False,
    confirm_delete: Callable[[str], bool] | None = None,
) -> tuple[str | None, list[str]]:
    """Clean up git state: revert changes, switch to main, delete epic branch.

    Args:
        project_root: The project root directory.
        exclude_epic_dir: If True, exclude .epic/ from git checkout to preserve
            files that may be the import source.
        confirm_delete: Optional callback to confirm branch deletion. Takes branch
            name, returns True to delete. If None, prompts user interactively.

    Returns (deleted_branch_name, warnings).
    """
    warnings: list[str] = []
    deleted_branch: str | None = None

    # Get current branch
    rc, stdout, _ = _run_git(["branch", "--show-current"], project_root)
    if rc != 0:
        raise CleanupError("Failed to get current branch")
    current_branch = stdout.strip()

    # Revert uncommitted changes
    # Use pathspec to exclude .epic/ if the source file is inside it
    # Note: "--" must come before paths to avoid "." being interpreted as a ref
    checkout_args = ["checkout", "--", ".", ":!.epic/"] if exclude_epic_dir else ["checkout", "."]
    rc, _, stderr = _run_git(checkout_args, project_root)
    if rc != 0:
        warnings.append(f"git checkout failed: {stderr}")

    # Clean untracked files (but not .epic/)
    rc, _, stderr = _run_git(["clean", "-fd", "--exclude=.epic"], project_root)
    if rc != 0:
        warnings.append(f"git clean failed: {stderr}")

    # If not on main, switch to main and delete the branch
    if current_branch and current_branch != "main":
        # Explicitly checkout state.json before switching branches
        # This file is tracked by git but excluded from general .epic/ cleanup
        # when exclude_epic_dir=True (to preserve import source file)
        state_file = project_root / ".epic" / "state.json"
        if state_file.exists():
            rc, _, stderr = _run_git(["checkout", "--", ".epic/state.json"], project_root)
            if rc != 0:
                warnings.append(f"git checkout .epic/state.json failed: {stderr}")

        # Switch to main
        rc, _, stderr = _run_git(["checkout", "main"], project_root)
        if rc != 0:
            raise CleanupError(f"Failed to switch to main: {stderr}")

        # Confirm and delete the old branch
        confirm_fn = confirm_delete if confirm_delete is not None else _default_confirm_delete
        if confirm_fn(current_branch):
            rc, _, stderr = _run_git(["branch", "-D", current_branch], project_root)
            if rc != 0:
                warnings.append(f"Failed to delete branch {current_branch}: {stderr}")
            else:
                deleted_branch = current_branch
        else:
            warnings.append(f"Branch '{current_branch}' not deleted (user declined)")

    return deleted_branch, warnings


def _delete_with_retry(path: Path, is_dir: bool, max_retries: int = 3) -> str | None:
    """Delete a file or directory with retries for locked files (Windows).

    Args:
        path: Path to delete.
        is_dir: True if path is a directory.
        max_retries: Number of retry attempts.

    Returns:
        Error message string if deletion failed after all retries, None on success.
    """
    import time

    last_error = None
    for attempt in range(max_retries):
        try:
            if is_dir:
                shutil.rmtree(path)
            else:
                path.unlink()
            return None  # Success
        except PermissionError as e:
            # WinError 32: file in use - retry after short delay
            last_error = e
            if attempt < max_retries - 1:
                time.sleep(0.1 * (attempt + 1))  # 100ms, 200ms, 300ms
        except Exception as e:
            # Other errors - don't retry
            return f"Failed to delete {path}: {e}"

    return f"Failed to delete {path}: {last_error}"


def cleanup_epic_dir(project_root: Path, preserve_file: Path | None = None) -> list[str]:
    """Clean up .epic/ directory, preserving the local/ subdirectory.

    Args:
        project_root: The project root directory.
        preserve_file: Optional file path to preserve (e.g., the import source).

    Returns list of warnings.
    """
    warnings: list[str] = []
    epic_dir = project_root / EPIC_DIR

    if not epic_dir.exists():
        return warnings

    # Preserve the local/ directory (contains logs, screenshots, etc.)
    # Also preserve legacy 'logs' directory if it exists and is locked
    preserve_dirs = {"local"}

    # Delete everything except preserved directories and the preserve_file
    for item in epic_dir.iterdir():
        if item.is_dir():
            if item.name in preserve_dirs:
                continue
            error = _delete_with_retry(item, is_dir=True)
            if error:
                warnings.append(error)
        else:
            # Skip deletion if this is the file we need to preserve
            if preserve_file is not None and paths_equal(item, preserve_file):
                continue
            error = _delete_with_retry(item, is_dir=False)
            if error:
                warnings.append(error)

    return warnings


def _write_requirements(content: str, project_root: Path) -> Path:
    """Write requirements content to .epic/docs/REQUIREMENTS.md.

    Directory structure must be initialized by ensure_epic_structure() before calling.
    Returns the destination path.
    """
    dest_path = project_root / REQUIREMENTS_PATH
    dest_path.write_text(content, encoding="utf-8")
    return dest_path


def _is_inside_epic_dir(path: Path, project_root: Path) -> bool:
    """Check if a path is inside the .epic/ directory."""
    try:
        epic_dir = (project_root / EPIC_DIR).resolve()
        resolved_path = path.resolve()
        # Check if the path starts with the epic directory
        return os.path.normcase(str(resolved_path)).startswith(
            os.path.normcase(str(epic_dir) + os.sep)
        ) or paths_equal(resolved_path.parent, epic_dir)
    except OSError:
        return False


async def import_requirements(
    requirements_path: Path, project_root: Path, context: AgentContext
) -> tuple[bool, str, Path | None]:
    """Import a requirements document for a new epic session.

    Performs:
    1. Validate the document
    2. Read the source content (before cleanup may delete it)
    3. Revert uncommitted changes
    4. Switch to main (if on epic branch), delete the branch
    5. Clean .epic/ folder (preserving local/ subdirectory)
    6. Write requirements to .epic/docs/REQUIREMENTS.md

    Args:
        requirements_path: Path to the requirements document
        project_root: The project root directory
        context: "AgentContext" for creating agents (metrics accumulated automatically)

    Returns (success, message, requirements_dest_path).
    """
    # Validate first (uses shared factory, metrics accumulated automatically)
    is_valid, message = await validate_requirements(requirements_path, context)
    if not is_valid:
        return False, message, None

    # Read content BEFORE cleanup - the source file may be on a branch that gets deleted
    try:
        requirements_content = requirements_path.read_text(encoding="utf-8")
    except Exception as e:
        return False, f"Failed to read requirements: {e}", None

    all_warnings: list[str] = []

    # Check if source is inside .epic/ - if so, we need to preserve it during cleanup
    source_in_epic = _is_inside_epic_dir(requirements_path, project_root)

    # Clean up git state
    try:
        deleted_branch, warnings = cleanup_git_state(project_root, exclude_epic_dir=source_in_epic)
        all_warnings.extend(warnings)
        if deleted_branch:
            all_warnings.append(f"Deleted branch: {deleted_branch}")
    except CleanupError as e:
        return False, f"Git cleanup failed: {e}", None

    # Clean up .epic/ directory (preserve source file if it's inside .epic/)
    warnings = cleanup_epic_dir(
        project_root, preserve_file=requirements_path if source_in_epic else None
    )
    all_warnings.extend(warnings)

    # Write requirements to destination (source may no longer exist after branch switch)
    try:
        dest_path = _write_requirements(requirements_content, project_root)
    except Exception as e:
        return False, f"Failed to write requirements: {e}", None

    # Build result message
    result_msg = "Requirements imported successfully"
    if all_warnings:
        result_msg += f" (warnings: {'; '.join(all_warnings)})"

    return True, result_msg, dest_path


def extract_problem_description(content: str) -> str:
    """Extract a problem description from the requirements document.

    Uses the title and first paragraph of the What section.
    """
    lines = []

    # Get title
    title_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if title_match:
        lines.append(title_match.group(1).strip())

    # Get first paragraph of What section
    what_match = re.search(
        r"##\s+what\b(.*?)(?=^##|\Z)",
        content,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    if what_match:
        what_content = what_match.group(1).strip()
        # Get first non-empty paragraph
        paragraphs = what_content.split("\n\n")
        for para in paragraphs:
            para = para.strip()
            if para and not para.startswith("-") and not para.startswith("*"):
                lines.append(para)
                break

    return " - ".join(lines) if lines else "Imported requirements"
