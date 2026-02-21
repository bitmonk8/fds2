#!/usr/bin/env python3
"""
epic - Python orchestration tool for large tasks using Claude Code.

Usage:
    epic                         Start in TUI mode (prompts for problem description)
    epic "problem desc"          Start in TUI mode with inline problem description
    epic --resume                Resume an interrupted task in TUI mode
    epic --requirements PATH     Start with pre-existing requirements document
    epic --index [PATH]          Index a log file (most recent if PATH omitted)
    epic --selftest              Run all selftests and exit
    epic --selftest PATTERN      Run selftests matching pattern (group or test name)
    epic --selftest --list       List available selftests
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

# Project root is fds2 directory
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()

# Handle imports for both direct execution and module execution
if __name__ == "__main__":
    # When run directly, add parent to path for relative imports to work
    sys.path.insert(0, str(Path(__file__).parent.parent))

from epic.agent.config_dir import setup_epic_config_dir
from epic.agent.events import AgentEvents
from epic.agent.factory import AgentConfigFactory
from epic.agent.metrics import AgentMetrics
from epic.documents import ensure_epic_structure
from epic.logging_setup import setup_logging
from epic.state import CURRENT_SCHEMA_VERSION, REQUIREMENTS_PATH, EpicState, load_state


def _finalize_and_index_log(status: str, error_message: str) -> None:
    """Finalize the log file and index it. Used for pre-TUI failures."""
    from epic.index_log import index_and_summarize
    from epic.logging_setup import finalize_log, get_current_log_path

    finalize_log(status=status, error_message=error_message)
    log_path = get_current_log_path()
    if log_path:
        summary, index_path = index_and_summarize(log_path)
        if summary:
            print(f"\n{summary}")
        details_path = index_path or log_path
        print(f"See details: {details_path}", file=sys.stderr)


def check_dependencies() -> list[str]:
    """Check for missing required dependencies. Returns list of missing packages."""
    required = {
        "textual": "textual",
        "rich": "rich",
        "claude_agent_sdk": "claude-agent-sdk",
        # cairosvg is optional - screenshots silently disabled if unavailable
    }
    missing = []
    for module, package in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    return missing


def main() -> int:
    """Main entry point."""
    # Check dependencies before anything else
    missing = check_dependencies()
    if missing:
        req_file = Path(__file__).parent / "requirements.txt"
        print("epic: missing dependencies:", ", ".join(missing))
        print(f"Install with: pip install -r {req_file}")
        return 1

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
    parser.add_argument(
        "--requirements",
        type=str,
        metavar="PATH",
        help="Start new epic with pre-existing requirements document (skips interactive session)",
    )
    parser.add_argument(
        "--index",
        nargs="?",
        const="",  # When --index given without argument
        metavar="PATH",
        help="Index a log file for easier navigation (most recent if PATH omitted)",
    )
    parser.add_argument(
        "--selftest",
        nargs="?",
        const="",  # When --selftest given without argument (run all tests)
        metavar="PATTERN",
        help="Run selftests and exit. Optional PATTERN filters by group or test name.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        dest="selftest_list",
        help="List available selftests (use with --selftest)",
    )

    args = parser.parse_args()

    # Handle --index early (standalone utility, no TUI)
    if args.index is not None:
        from epic.index_log import run_index

        return run_index(PROJECT_ROOT, args.index if args.index else None)

    # Validate mutually exclusive options
    if args.resume and args.requirements:
        print("epic: --resume and --requirements are mutually exclusive", file=sys.stderr)
        return 1

    from epic.tui import EpicApp

    # Setup logging early (file logging only)
    task_id = str(uuid.uuid4())

    # Initialize .epic/ folder structure before any file operations
    ensure_epic_structure(PROJECT_ROOT)

    # Set up isolated Claude config directory for session logs
    # This prevents agent sessions from polluting user's ~/.claude/ history
    epic_config_dir = setup_epic_config_dir(PROJECT_ROOT / ".epic" / "local" / "claudeconfig")

    # Create singleton instances (MUST be created here, nowhere else except tests)
    # AgentMetrics accumulates all token usage across the entire session.
    # AgentEvents starts with no receiver (silent); receiver set when TUI starts.
    # AgentConfigFactory uses the shared metrics and events.
    # EpicState is loaded (resume) or created with placeholders (new run).
    metrics = AgentMetrics()
    agent_events = AgentEvents()  # No receiver until TUI starts
    factory = AgentConfigFactory(
        project_root=PROJECT_ROOT,
        metrics=metrics,
        events=agent_events,
        config_dir=epic_config_dir,
    )

    # Create DocumentStore and AgentContext with verification config
    from epic.agent import AgentContext
    from epic.document_store import DocumentStore
    from epic.verification import Verification, VerificationConfig

    # fds2-specific verification configuration
    verification = VerificationConfig(
        steps=[
            Verification("Build", ["python", "please.py", "build"], timeout=300),
            Verification("Lint", ["python", "please.py", "lint"], timeout=300),
            Verification("Test", ["python", "please.py", "test"], timeout=600),
        ]
    )

    store = DocumentStore(
        project_root=PROJECT_ROOT, config_factory=factory, verification=verification
    )

    context = AgentContext(config_factory=factory, document_store=store, verification=verification)

    # Create or load EpicState (singleton)
    is_resume = False
    if args.resume:
        state = load_state(PROJECT_ROOT)
        if state is None:
            print("epic: no state file found, cannot resume", file=sys.stderr)
            return 1
        task_id = state.epic_run_id
        is_resume = True
    else:
        # Create state with placeholders - orchestrator will initialize task tree and branch
        state = EpicState(
            schema_version=CURRENT_SCHEMA_VERSION,
            epic_run_id=task_id,
            requirements_path=REQUIREMENTS_PATH,
            tasks={},
            root_task_id="",
            current_task_id=None,
            replan_count=0,
            branch="",  # Set by orchestrator after branch naming
            agent_metrics=metrics,
        )

    setup_logging(task_id, PROJECT_ROOT)

    # Create LoggingEmitter + JsonlEmitter early so agent events during self-test
    # and interactive capture are written to the session log.
    # The TUI will later wrap this in a CompositeEmitter with TUIEmitter.
    from epic.event_emitter import CompositeEmitter
    from epic.jsonl_emitter import JsonlEmitter
    from epic.logging_emitter import LoggingEmitter
    from epic.logging_setup import get_current_log_path

    logging_emitter = LoggingEmitter()
    jsonl_path = get_current_log_path()
    if jsonl_path is not None:
        jsonl_emitter = JsonlEmitter(jsonl_path.with_suffix(".jsonl"))
        log_emitter = CompositeEmitter([logging_emitter, jsonl_emitter])
    else:
        log_emitter = logging_emitter  # type: ignore[assignment]
    agent_events.set_receiver(log_emitter)

    # Clean up stale artifacts (Windows reserved files, temp files) before work begins
    from epic.cleanup import cleanup_artifacts_sync

    removed = cleanup_artifacts_sync(PROJECT_ROOT)
    if removed:
        import logging

        logging.getLogger("epic").info("Startup cleanup removed: %s", removed)

    # --selftest: run agent self-test and exit
    if args.selftest is not None:
        from epic.self_test import list_tests, run_self_test

        # --selftest --list: show available tests and exit
        if args.selftest_list:
            print(list_tests())
            return 0

        # Determine filter pattern (None if empty string, otherwise the pattern)
        pattern = args.selftest if args.selftest else None

        passed = asyncio.run(run_self_test(context, pattern))
        status = "OK" if passed else "FAILED"
        _finalize_and_index_log(status, "Self-test")
        return 0 if passed else 1

    # --list without --selftest is an error
    if args.selftest_list:
        print("epic: --list requires --selftest", file=sys.stderr)
        return 1

    # Handle requirements capture based on mode
    problem_description = None
    requirements_doc_path = None

    if args.resume:
        # Resume mode: skip interactive capture, load from state
        pass
    elif args.requirements:
        # Import pre-existing requirements document
        from epic.requirements_import import (
            extract_problem_description,
            import_requirements,
        )

        requirements_path = Path(args.requirements)
        if not requirements_path.is_absolute():
            requirements_path = Path.cwd() / requirements_path

        print(f"epic: importing requirements from {requirements_path}")
        success, message, dest_path = asyncio.run(
            import_requirements(requirements_path, PROJECT_ROOT, context)
        )

        if not success:
            print(f"epic: {message}", file=sys.stderr)
            _finalize_and_index_log("FAILED", f"Requirements import failed: {message}")
            return 1

        print(f"epic: {message}")

        # Extract problem description from the imported document
        content = dest_path.read_text(encoding="utf-8") if dest_path else ""
        problem_description = extract_problem_description(content)
        requirements_doc_path = str(dest_path) if dest_path else None
        # Metrics already accumulated in shared 'metrics' instance - no extraction needed
    else:
        # New task: run interactive requirements capture before TUI
        from epic.interactive import run_interactive_capture

        captured = asyncio.run(run_interactive_capture(PROJECT_ROOT, args.problem, context))
        if captured is None:
            # User aborted or fatal error - finalize and index the log
            _finalize_and_index_log("FAILED", "Interactive capture failed or was aborted")
            return 1

        problem_description = captured.problem_description
        requirements_doc_path = captured.requirements_doc_path
        # Metrics already accumulated in shared 'metrics' instance - no extraction needed

    app = EpicApp(
        project_root=PROJECT_ROOT,
        task_id=task_id,
        state=state,
        context=context,
        log_emitter=log_emitter,
        problem_description=problem_description,
        is_resume=is_resume,
        requirements_doc_path=requirements_doc_path,
    )
    app.run()

    # Index the log and print summary
    log_path = get_current_log_path()
    index_path: Path | None = None
    if log_path:
        from epic.index_log import index_and_summarize

        summary, index_path = index_and_summarize(log_path)
        if summary:
            print(f"\n{summary}")

    # Check for fatal error after TUI exits
    if app.fatal_error:
        print(f"\nepic: fatal error: {app.fatal_error.message}", file=sys.stderr)
        # Show index path if available (preferred), otherwise fall back to log path
        details_path = index_path or app.fatal_error.log_path
        if details_path:
            print(f"See details: {details_path}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
