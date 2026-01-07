#!/usr/bin/env python3
"""
epic - Python orchestration tool for large tasks using Claude Code.

Usage:
    epic                    Start in TUI mode (prompts for problem description)
    epic "problem desc"     Start in TUI mode with inline problem description
    epic --resume           Resume an interrupted task in TUI mode
    epic --no-tui           Run in CLI mode instead of TUI
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from pathlib import Path

# Project root is fds2 directory
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()

# Handle imports for both direct execution and module execution
if __name__ == "__main__":
    # When run directly, add parent to path for relative imports to work
    sys.path.insert(0, str(Path(__file__).parent.parent))

from epic.orchestrator import Orchestrator, OrchestratorError
from epic.state import load_state, cleanup_state_file
from epic.logging_setup import (
    setup_logging,
    get_current_log_path,
    log_exception,
    finalize_log,
    log_section,
)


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
    parser.add_argument(
        "--no-tui",
        action="store_true",
        help="Run in CLI mode instead of Terminal UI",
    )

    args = parser.parse_args()

    if args.no_tui:
        return run_cli_mode(args)

    return run_tui_mode(args)


def run_tui_mode(args) -> int:
    """Run in TUI mode with Textual."""
    try:
        from epic.tui import EpicApp
    except ImportError as e:
        print(f"TUI mode requires textual: pip install textual")
        print(f"Import error: {e}")
        return 1

    problem_description = None
    if not args.resume:
        if args.problem:
            problem_description = args.problem
        else:
            # Prompt for problem description before launching TUI
            print("Enter problem description:")
            try:
                problem_description = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 130
            if not problem_description:
                print("No problem description provided")
                return 1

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


def run_cli_mode(args) -> int:
    """Run in CLI mode (original behavior)."""

    # Generate task_id early for logging (will be replaced if resuming)
    task_id = str(uuid.uuid4())

    # If resuming, try to get task_id from existing state
    if args.resume:
        state = load_state(PROJECT_ROOT)
        if state is not None:
            task_id = state.task_id

    log_path = setup_logging(task_id)
    logger = logging.getLogger("epic")

    logger.debug(f"Project root: {PROJECT_ROOT}")
    logger.debug(f"Arguments: resume={args.resume}, problem={args.problem}")

    orchestrator = Orchestrator(PROJECT_ROOT, user_input, user_output)

    try:
        if args.resume:
            # Resume existing task
            state = load_state(PROJECT_ROOT)
            if state is None:
                logger.error("No state file found. Start a new task instead.")
                finalize_log("FAILED", "No state file found")
                return 1
            log_section(f"Resuming Task: {state.task_id}")
            logger.info(f"Resuming task from phase {state.phase.value}")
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
                    finalize_log("FAILED", "No problem description provided")
                    return 1

            log_section(f"New Task: {task_id}")
            logger.debug(f"Problem description: {problem_description}")
            orchestrator.run(problem_description.strip())

        finalize_log("COMPLETED")
        cleanup_state_file(PROJECT_ROOT)
        return 0

    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        finalize_log("INTERRUPTED", "User cancelled with Ctrl+C")
        return 130
    except OrchestratorError as e:
        log_exception(e, "Orchestrator error")
        logger.error(f"{e} (details: {log_path})")
        finalize_log("FAILED", str(e))
        return 1
    except Exception as e:
        log_exception(e, "Unexpected error")
        logger.error(f"Unexpected error: {type(e).__name__}: {e}")
        user_output(f"\nFull error details: {log_path}\n")
        finalize_log("FAILED", f"{type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
