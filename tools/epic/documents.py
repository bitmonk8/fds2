"""Document cleanup and local directory access for epic."""

from __future__ import annotations

from pathlib import Path

from .state import EPIC_DIR, EPIC_DOCS_DIR, EPIC_LOCAL_DIR


def ensure_epic_structure(project_root: Path) -> None:
    """Initialize the complete .epic/ folder structure.

    Creates:
    - .epic/
    - .epic/docs/
    - .epic/local/
    - .epic/.gitignore (with local/ ignored)

    Call this once at startup before any file operations.
    """
    epic_dir = project_root / EPIC_DIR
    docs_dir = project_root / EPIC_DOCS_DIR
    local_dir = project_root / EPIC_LOCAL_DIR

    # Create all directories
    epic_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)
    local_dir.mkdir(parents=True, exist_ok=True)

    # Create .gitignore if missing
    gitignore_path = epic_dir / ".gitignore"
    if not gitignore_path.exists():
        gitignore_path.write_text("local/\n", encoding="utf-8")


def get_local_dir(project_root: Path) -> Path:
    """Get .epic/local directory path (assumes structure already initialized)."""
    return project_root / EPIC_LOCAL_DIR


def cleanup_all_documents(project_root: Path) -> None:
    """Delete all epic documents except .epic/local."""
    epic_dir = project_root / EPIC_DIR
    if not epic_dir.exists():
        return

    for item in epic_dir.iterdir():
        if item.name == "local":
            continue
        if item.name == "state.json":
            continue

        if item.is_file():
            item.unlink()
        elif item.is_dir():
            _delete_dir_recursive(item)


def _delete_dir_recursive(path: Path) -> None:
    """Recursively delete a directory."""
    for item in path.iterdir():
        if item.is_file():
            item.unlink()
        elif item.is_dir():
            _delete_dir_recursive(item)
    path.rmdir()
