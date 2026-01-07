#!/usr/bin/env python3
"""
epic - Python orchestration tool for large tasks using Claude Code.

Usage:
    epic                    Start in TUI mode (prompts for problem description)
    epic "problem desc"     Start in TUI mode with inline problem description
    epic --resume           Resume an interrupted task in TUI mode
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

# Project root is fds2 directory
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()

# Handle imports for both direct execution and module execution
if __name__ == "__main__":
    # When run directly, add parent to path for relative imports to work
    sys.path.insert(0, str(Path(__file__).parent.parent))

from epic.state import load_state
from epic.logging_setup import setup_logging


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Orchestrate large tasks using Claude Code",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "problem",
        nargs="?",
        help="Problem description (optional, will be gathered interactively)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume an interrupted task from state file",
    )

    args = parser.parse_args()

    try:
        from epic.tui import EpicApp
    except ImportError as e:
        print(f"epic requires textual: pip install textual")
        print(f"Import error: {e}")
        return 1

    # Problem description is optional - will be gathered during requirements capture
    problem_description = args.problem if not args.resume else None

    # Setup logging before TUI (file logging only)
    task_id = str(uuid.uuid4())
    if args.resume:
        state = load_state(PROJECT_ROOT)
        if state is not None:
            task_id = state.task_id

    setup_logging(task_id)

    app = EpicApp(
        project_root=PROJECT_ROOT,
        problem_description=problem_description,
        resume=args.resume,
    )
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
