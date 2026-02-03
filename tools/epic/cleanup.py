"""Filesystem artifact cleanup for epic.

Finds and removes files that interfere with git and the project tree:
- Windows reserved filenames (nul, con, aux, prn, com1-9, lpt1-9)
- Stray temp/diff files (__diff_tmp*, __temp*, *.tmp)

These are created when Claude Code emits shell commands that write to
device-name paths (e.g. redirecting to `nul` on Windows) or create
working files in the project tree.
"""

from __future__ import annotations

import asyncio
import logging
import os
import platform
import re
from collections.abc import Callable
from pathlib import Path

from .validation import WINDOWS_RESERVED_NAMES

logger = logging.getLogger("epic")

_ARTIFACT_PATTERNS = [
    re.compile(r"^__diff_tmp"),
    re.compile(r"^__temp"),
    re.compile(r"\.tmp$"),
]

_SKIP_DIRS = {".git", "build", ".epic"}


def _is_artifact(basename: str) -> bool:
    """Check if a filename matches known artifact patterns."""
    return any(pat.search(basename) for pat in _ARTIFACT_PATTERNS)


def _remove_file(filepath: Path, *, reserved: bool = False) -> None:
    """Remove a file, handling Windows reserved names.

    On Windows, reserved names (nul, con, aux, etc.) require the extended-length
    path prefix (\\\\?\\) to bypass device name interception. Regular os.remove()
    and Path.unlink() fail with "Access denied" for ``nul`` specifically.
    """
    if reserved and platform.system() == "Windows":
        extended = f"\\\\?\\{filepath.resolve()}"
        os.remove(extended)
    else:
        filepath.unlink(missing_ok=True)


def _find_artifacts(cwd: Path) -> list[tuple[Path, bool]]:
    """Walk the project tree and find artifact files.

    Returns list of (filepath, is_reserved) tuples.
    Skips .git, build, and .epic directories.
    """
    found: list[tuple[Path, bool]] = []

    for root, dirs, files in os.walk(cwd):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for filename in files:
            basename = filename.lower()
            name_stem = basename.split(".")[0]
            is_reserved = name_stem in WINDOWS_RESERVED_NAMES
            is_temp = _is_artifact(basename)
            if is_reserved or is_temp:
                found.append((Path(root) / filename, is_reserved))

    return found


def cleanup_artifacts_sync(cwd: Path) -> list[str]:
    """Remove artifact files (Windows reserved names, temp files) from project tree.

    Uses os.walk() to find files directly on the filesystem.

    Returns list of removed file paths (relative to cwd).
    """
    removed: list[str] = []
    for filepath, is_reserved in _find_artifacts(cwd):
        try:
            _remove_file(filepath, reserved=is_reserved)
            rel = str(filepath.relative_to(cwd))
            removed.append(rel)
            logger.debug("Removed artifact: %s", rel)
        except OSError:
            logger.exception("Failed to remove artifact: %s", filepath)
    return removed


async def async_cleanup_artifacts(
    cwd: Path,
    log_fn: Callable[[list[str], int, str, str], None] | None = None,
) -> list[str]:
    """Remove artifact files (Windows reserved names, temp files) from project tree.

    Runs the filesystem walk in a thread to avoid blocking the event loop.

    Returns list of removed file paths (relative to cwd).
    """
    removed = await asyncio.to_thread(cleanup_artifacts_sync, cwd)
    if log_fn:
        for filename in removed:
            log_fn(["cleanup"], 0, f"Removed artifact: {filename}", "")
    return removed
