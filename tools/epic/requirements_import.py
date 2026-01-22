"""Import pre-existing requirements documents for epic.

Handles validation and cleanup when starting a new epic with an existing
requirements document (skipping the interactive session).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .state import EPIC_DIR, REQUIREMENTS_PATH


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


async def validate_requirements_semantic(content: str, project_root: Path) -> tuple[bool, str]:
    """Validate requirements document semantically using an agent.

    Returns (is_valid, reason).
    """
    from .agent.events import AgentEvents
    from .agent.factory import AgentFactory
    from .agent.metrics import AgentMetrics

    metrics = AgentMetrics()
    events = AgentEvents()  # No receiver = silent mode
    factory = AgentFactory(
        project_root=project_root,
        metrics=metrics,
        events=events,
    )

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
```

Respond with EXACTLY one of:
VALID: <brief reason>
INVALID: <brief reason>"""

    agent = factory.create_agent(model="haiku")
    try:
        await agent.connect()
        response = await agent.query(prompt)
        response = response.strip()

        if response.startswith("VALID:"):
            return True, response[6:].strip()
        elif response.startswith("INVALID:"):
            return False, response[8:].strip()
        else:
            # If response doesn't match expected format, be lenient
            if "invalid" in response.lower() or "reject" in response.lower():
                return False, response
            return True, "Document accepted"
    except Exception as e:
        # On agent error, fall back to structural validation only
        return True, f"Semantic validation skipped due to error: {e}"
    finally:
        await agent.disconnect()


async def validate_requirements(requirements_path: Path, project_root: Path) -> tuple[bool, str]:
    """Validate a requirements document for import.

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

    # Semantic validation
    is_valid, reason = await validate_requirements_semantic(content, project_root)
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


def cleanup_git_state(project_root: Path) -> tuple[str | None, list[str]]:
    """Clean up git state: revert changes, switch to main, delete epic branch.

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
    rc, _, stderr = _run_git(["checkout", "."], project_root)
    if rc != 0:
        warnings.append(f"git checkout . failed: {stderr}")

    # Clean untracked files (but not .epic/)
    rc, _, stderr = _run_git(["clean", "-fd", "--exclude=.epic"], project_root)
    if rc != 0:
        warnings.append(f"git clean failed: {stderr}")

    # If not on main, switch to main and delete the branch
    if current_branch and current_branch != "main":
        # Switch to main
        rc, _, stderr = _run_git(["checkout", "main"], project_root)
        if rc != 0:
            raise CleanupError(f"Failed to switch to main: {stderr}")

        # Delete the old branch
        rc, _, stderr = _run_git(["branch", "-D", current_branch], project_root)
        if rc != 0:
            warnings.append(f"Failed to delete branch {current_branch}: {stderr}")
        else:
            deleted_branch = current_branch

    return deleted_branch, warnings


def cleanup_epic_dir(project_root: Path) -> list[str]:
    """Clean up .epic/ directory, preserving logs and screenshots.

    Returns list of warnings.
    """
    warnings: list[str] = []
    epic_dir = project_root / EPIC_DIR

    if not epic_dir.exists():
        return warnings

    # List of directories to preserve
    preserve_dirs = {"logs", "screenshots"}

    # Delete everything except preserved directories
    for item in epic_dir.iterdir():
        if item.is_dir():
            if item.name in preserve_dirs:
                continue
            try:
                shutil.rmtree(item)
            except Exception as e:
                warnings.append(f"Failed to delete {item}: {e}")
        else:
            try:
                item.unlink()
            except Exception as e:
                warnings.append(f"Failed to delete {item}: {e}")

    return warnings


def copy_requirements(source_path: Path, project_root: Path) -> Path:
    """Copy requirements document to .epic/REQUIREMENTS.md.

    Returns the destination path.
    """
    epic_dir = project_root / EPIC_DIR
    epic_dir.mkdir(parents=True, exist_ok=True)

    dest_path = project_root / REQUIREMENTS_PATH
    shutil.copy2(source_path, dest_path)
    return dest_path


async def import_requirements(
    requirements_path: Path, project_root: Path
) -> tuple[bool, str, Path | None]:
    """Import a requirements document for a new epic session.

    Performs:
    1. Validate the document
    2. Revert uncommitted changes
    3. Switch to main (if on epic branch), delete the branch
    4. Clean .epic/ folder (preserving logs and screenshots)
    5. Copy requirements to .epic/REQUIREMENTS.md

    Returns (success, message, requirements_dest_path).
    """
    # Validate first
    is_valid, message = await validate_requirements(requirements_path, project_root)
    if not is_valid:
        return False, message, None

    all_warnings: list[str] = []

    # Clean up git state
    try:
        deleted_branch, warnings = cleanup_git_state(project_root)
        all_warnings.extend(warnings)
        if deleted_branch:
            all_warnings.append(f"Deleted branch: {deleted_branch}")
    except CleanupError as e:
        return False, f"Git cleanup failed: {e}", None

    # Clean up .epic/ directory
    warnings = cleanup_epic_dir(project_root)
    all_warnings.extend(warnings)

    # Copy requirements
    try:
        dest_path = copy_requirements(requirements_path, project_root)
    except Exception as e:
        return False, f"Failed to copy requirements: {e}", None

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
