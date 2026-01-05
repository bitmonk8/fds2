#!/usr/bin/env python3
"""
epic - Python orchestration tool for large tasks using Claude Code.

Usage:
    epic                    Start a new task (prompts for problem description)
    epic --resume           Resume an interrupted task
    epic "problem desc"     Start a new task with inline problem description
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Project root is fds2 directory
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()

# Handle imports for both direct execution and module execution
if __name__ == "__main__":
    # When run directly, add parent to path for relative imports to work
    sys.path.insert(0, str(Path(__file__).parent.parent))

from epic.orchestrator import Orchestrator, OrchestratorError
from epic.state import load_state


def setup_logging() -> None:
    """Configure logging to both console and file."""
    logger = logging.getLogger("epic")
    logger.setLevel(logging.INFO)

    # Console handler with [epic] prefix
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console_fmt = logging.Formatter("[epic] %(message)s")
    console.setFormatter(console_fmt)
    logger.addHandler(console)

    # File handler with timestamps
    log_file = PROJECT_ROOT / "epic.log"
    file_handler = logging.FileHandler(log_file, mode="a", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    file_handler.setFormatter(file_fmt)
    logger.addHandler(file_handler)


def user_input(prompt: str) -> str:
    """Read user input from stdin."""
    try:
        return input(prompt)
    except EOFError:
        return ""


def user_output(message: str) -> None:
    """Write output to stdout."""
    print(message, end="", flush=True)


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
        help="Problem description (optional, will prompt if not provided)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume an interrupted task from state file",
    )

    args = parser.parse_args()

    setup_logging()
    logger = logging.getLogger("epic")

    orchestrator = Orchestrator(PROJECT_ROOT, user_input, user_output)

    try:
        if args.resume:
            # Resume existing task
            state = load_state(PROJECT_ROOT)
            if state is None:
                logger.error("No state file found. Start a new task instead.")
                return 1
            orchestrator.resume()
        else:
            # Start new task
            if args.problem:
                problem_description = args.problem
            else:
                user_output("Enter problem description:\n> ")
                problem_description = user_input("")
                if not problem_description.strip():
                    logger.error("No problem description provided")
                    return 1

            orchestrator.run(problem_description.strip())

        return 0

    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        return 130
    except OrchestratorError as e:
        logger.error(str(e))
        return 1
    except Exception as e:
        logger.exception(f"Unexpected error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
