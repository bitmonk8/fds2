"""Startup self-test: verify all query paths can produce structured output.

Self-test infrastructure with test registry and filtering support.

Usage:
    epic --selftest                    # Run all selftests
    epic --selftest query              # Run test group "query"
    epic --selftest query.haiku        # Run specific test
    epic --selftest --list             # List available tests/groups
"""

from __future__ import annotations

import logging
import shutil
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from .agent import query
from .document_store import DocumentStore, DocumentStoreReader

if TYPE_CHECKING:
    from .agent import AgentContext
    from .event_emitter import EventEmitter
    from .state import EpicState, Task

logger = logging.getLogger("epic")


# --- Selftest Infrastructure ---


@dataclass
class SelftestDef:
    """Definition of a selftest."""

    name: str  # e.g., "query.haiku"
    group: str  # e.g., "query"
    fn: Callable[[AgentContext], Awaitable[bool]]
    description: str


SELFTEST_REGISTRY: list[SelftestDef] = []

# Path to selftest fixtures
SELFTEST_FIXTURES_DIR = Path(__file__).parent / "selftest_fixtures"


def selftest(
    name: str, group: str, description: str
) -> Callable[
    [Callable[[AgentContext], Awaitable[bool]]],
    Callable[[AgentContext], Awaitable[bool]],
]:
    """Decorator to register a selftest.

    Args:
        name: Full test name, e.g., "query.haiku"
        group: Test group, e.g., "query"
        description: Human-readable description

    Returns:
        Decorator that registers the test function.
    """

    def decorator(
        fn: Callable[[AgentContext], Awaitable[bool]],
    ) -> Callable[[AgentContext], Awaitable[bool]]:
        SELFTEST_REGISTRY.append(SelftestDef(name, group, fn, description))
        return fn

    return decorator


def filter_tests(pattern: str | None) -> list[SelftestDef]:
    """Filter tests by pattern.

    Args:
        pattern: Filter pattern (None = all tests, exact name, or group name)

    Returns:
        List of matching test definitions.
    """
    if pattern is None:
        return list(SELFTEST_REGISTRY)
    # Exact match on name
    if any(t.name == pattern for t in SELFTEST_REGISTRY):
        return [t for t in SELFTEST_REGISTRY if t.name == pattern]
    # Group match
    return [t for t in SELFTEST_REGISTRY if t.group == pattern]


def list_tests() -> str:
    """Generate listing of available tests and groups.

    Returns:
        Formatted string listing tests grouped by category.
    """
    lines: list[str] = ["Available selftests:", ""]

    # Group tests by group name
    groups: dict[str, list[SelftestDef]] = {}
    for test in SELFTEST_REGISTRY:
        if test.group not in groups:
            groups[test.group] = []
        groups[test.group].append(test)

    for group_name in sorted(groups.keys()):
        lines.append(f"  {group_name}:")
        for test in groups[group_name]:
            lines.append(f"    {test.name:<30} {test.description}")
        lines.append("")

    lines.append("Usage:")
    lines.append("  epic --selftest                    Run all tests")
    lines.append("  epic --selftest <group>            Run all tests in group")
    lines.append("  epic --selftest <name>             Run specific test")
    lines.append("  epic --selftest --list             Show this listing")

    return "\n".join(lines)


# --- Schemas ---


class SelfTestResult(BaseModel):
    """Minimal schema for self-test validation."""

    status: Literal["ok"] = Field(description="Status indicator")


class ConversationSelfTest(BaseModel):
    """Conversational schema for self-test: simulates interactive requirements capture."""

    ready_to_finalize: bool = Field(description="True when ready to generate document")
    message: str | None = Field(
        default=None, description="The agent's complete response to display to the user"
    )


# --- Query Group Tests ---


@selftest("query.haiku", "query", "Query with haiku model")
async def test_query_haiku(context: AgentContext) -> bool:
    """Test query() structured output with haiku model."""
    start = time.time()
    try:
        parsed = await query(
            context,
            "Respond with status ok.",
            model="haiku",
            output_model=SelfTestResult,
        )
        elapsed_ms = int((time.time() - start) * 1000)
        logger.info(
            "self-test query.haiku: PASS (%dms, status=%s)",
            elapsed_ms,
            parsed.status,
        )
        return True
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test query.haiku: FAIL (%dms): %s", elapsed_ms, e)
        return False


@selftest("query.sonnet", "query", "Query with sonnet model")
async def test_query_sonnet(context: AgentContext) -> bool:
    """Test query() structured output with sonnet model."""
    start = time.time()
    try:
        parsed = await query(
            context,
            "Respond with status ok.",
            model="sonnet",
            output_model=SelfTestResult,
        )
        elapsed_ms = int((time.time() - start) * 1000)
        logger.info(
            "self-test query.sonnet: PASS (%dms, status=%s)",
            elapsed_ms,
            parsed.status,
        )
        return True
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test query.sonnet: FAIL (%dms): %s", elapsed_ms, e)
        return False


@selftest("query.opus", "query", "Query with opus model")
async def test_query_opus(context: AgentContext) -> bool:
    """Test query() structured output with opus model."""
    start = time.time()
    try:
        parsed = await query(
            context,
            "Respond with status ok.",
            model="opus",
            output_model=SelfTestResult,
        )
        elapsed_ms = int((time.time() - start) * 1000)
        logger.info(
            "self-test query.opus: PASS (%dms, status=%s)",
            elapsed_ms,
            parsed.status,
        )
        return True
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test query.opus: FAIL (%dms): %s", elapsed_ms, e)
        return False


# --- Conversation Group Tests ---


@selftest("conversation.greeting", "conversation", "Conversational greeting scenario")
async def test_conversation_greeting(context: AgentContext) -> bool:
    """Test conversational scenario: initial greeting."""
    start = time.time()
    prompt = (
        "You are greeting a user who wants help with a software task. "
        "Ask them what they want to accomplish. "
        "You are NOT ready to finalize yet."
    )
    try:
        conv = await query(
            context,
            prompt,
            model="sonnet",
            output_model=ConversationSelfTest,
        )
        elapsed_ms = int((time.time() - start) * 1000)

        if conv.ready_to_finalize:
            logger.error(
                "self-test conversation.greeting: FAIL (%dms): ready_to_finalize should be False",
                elapsed_ms,
            )
            return False
        if not conv.message:
            logger.error(
                "self-test conversation.greeting: FAIL (%dms): message should be non-empty",
                elapsed_ms,
            )
            return False
        logger.info(
            "self-test conversation.greeting: PASS (%dms, message=%s)",
            elapsed_ms,
            conv.message[:80],
        )
        return True
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test conversation.greeting: FAIL (%dms): %s", elapsed_ms, e)
        return False


@selftest("conversation.followup", "conversation", "Conversational followup scenario")
async def test_conversation_followup(context: AgentContext) -> bool:
    """Test conversational scenario: multi-turn followup."""
    start = time.time()
    prompt = (
        "CONVERSATION SO FAR:\n"
        "Agent: What would you like to accomplish?\n"
        "User: I want to refactor the database layer to use connection pooling "
        "instead of creating a new connection per request.\n\n"
        "Continue the conversation. Ask follow-up questions to clarify:\n"
        "- WHY (motivation/business value) - if not yet clear\n"
        "- WHAT (concrete deliverables) - if not yet clear\n"
        "- SUCCESS CRITERIA (how to verify completion) - if not yet clear"
    )
    try:
        conv = await query(
            context,
            prompt,
            model="sonnet",
            output_model=ConversationSelfTest,
        )
        elapsed_ms = int((time.time() - start) * 1000)

        if conv.ready_to_finalize:
            logger.error(
                "self-test conversation.followup: FAIL (%dms): ready_to_finalize should be False",
                elapsed_ms,
            )
            return False
        if not conv.message:
            logger.error(
                "self-test conversation.followup: FAIL (%dms): message should be non-empty",
                elapsed_ms,
            )
            return False
        logger.info(
            "self-test conversation.followup: PASS (%dms, message=%s)",
            elapsed_ms,
            conv.message[:80],
        )
        return True
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test conversation.followup: FAIL (%dms): %s", elapsed_ms, e)
        return False


# --- DocumentStore Group Tests ---


@selftest("docstore.bootstrap", "docstore", "DocumentStore bootstrap creates docs")
async def test_docstore_bootstrap(context: AgentContext) -> bool:
    """Test DocumentStore bootstrap() creates initial documents."""
    import tempfile

    temp_dir = Path(tempfile.mkdtemp(prefix="epic_selftest_"))
    try:
        store = DocumentStore(temp_dir, context.config_factory, verification=context.verification)
        start = time.time()
        await store.bootstrap("Test requirements: build a widget that displays time")
        elapsed_ms = int((time.time() - start) * 1000)

        project_exists = (store.docs_dir / "EPIC.md").exists()
        requirements_exists = (store.docs_dir / "REQUIREMENTS.md").exists()
        changelog_exists = (store.docs_dir / "CHANGELOG.md").exists()

        if not (project_exists and requirements_exists and changelog_exists):
            missing = []
            if not project_exists:
                missing.append("EPIC.md")
            if not requirements_exists:
                missing.append("REQUIREMENTS.md")
            if not changelog_exists:
                missing.append("CHANGELOG.md")
            logger.error(
                "self-test docstore.bootstrap: FAIL (%dms): missing files: %s",
                elapsed_ms,
                ", ".join(missing),
            )
            return False
        logger.info(
            "self-test docstore.bootstrap: PASS (%dms, created 3 docs)",
            elapsed_ms,
        )
        return True
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test docstore.bootstrap: FAIL (%dms): %s", elapsed_ms, e)
        return False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("docstore.query", "docstore", "DocumentStore query extracts information")
async def test_docstore_query(context: AgentContext) -> bool:
    """Test DocumentStore query() extracts information from bootstrapped docs."""
    import tempfile

    temp_dir = Path(tempfile.mkdtemp(prefix="epic_selftest_"))
    try:
        store = DocumentStore(temp_dir, context.config_factory, verification=context.verification)
        # Bootstrap first
        await store.bootstrap("Test requirements: build a widget that displays time")

        start = time.time()
        reader = DocumentStoreReader(store)
        result = await reader.query("What is this project about?")
        elapsed_ms = int((time.time() - start) * 1000)

        if result.extract:
            logger.info(
                "self-test docstore.query: PASS (%dms, extract=%s)",
                elapsed_ms,
                result.extract[:80] if len(result.extract) > 80 else result.extract,
            )
            return True
        logger.error(
            "self-test docstore.query: FAIL (%dms): empty extract",
            elapsed_ms,
        )
        return False
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test docstore.query: FAIL (%dms): %s", elapsed_ms, e)
        return False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# --- Task Group Tests: Common Infrastructure ---


async def create_test_environment(
    context: AgentContext,
    test_name: str,
) -> tuple[Path, EpicState, AgentContext, EventEmitter, Path]:
    """Create minimal environment for task testing.

    Sets up:
    - Temp directory as project root
    - Git repo with initial commit
    - .epic/docs and .epic/local directories
    - Minimal REQUIREMENTS.md
    - AgentContext with empty VerificationConfig
    - SelfTestEmitter with unique log file

    Args:
        context: Parent context to derive config_factory from
        test_name: Name of the test (used for log file naming)

    Returns:
        Tuple of (project_root, state, test_context, emitter, log_path)
    """
    import tempfile
    import uuid

    from .agent import AgentConfigFactory, AgentContext, AgentEvents, AgentMetrics
    from .document_store import DocumentStore
    from .event_emitter import CompositeEmitter, SelfTestEmitter
    from .git_utils import async_run_command
    from .state import (
        EpicState,
        Task,
        TaskStatus,
        TaskType,
    )
    from .verification import VerificationConfig

    # Create temp directory
    temp_dir = Path(tempfile.mkdtemp(prefix="epic_selftest_task_"))

    # Create log file in a logs subdirectory (not cleaned up with temp_dir)
    logs_dir = Path(tempfile.gettempdir()) / "epic_selftest_logs"
    logs_dir.mkdir(exist_ok=True)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = logs_dir / f"{test_name}_{timestamp}.log"

    # Initialize git repo
    await async_run_command(["git", "init"], cwd=temp_dir)
    await async_run_command(["git", "config", "user.email", "test@selftest.local"], cwd=temp_dir)
    await async_run_command(["git", "config", "user.name", "SelfTest"], cwd=temp_dir)

    # Create .epic directories
    docs_dir = temp_dir / ".epic" / "docs"
    docs_dir.mkdir(parents=True)
    (temp_dir / ".epic" / "local").mkdir()

    # Create minimal REQUIREMENTS.md
    (docs_dir / "REQUIREMENTS.md").write_text(
        "# Requirements\n\nTest requirement: simple addition function.", encoding="utf-8"
    )

    # Initial commit
    await async_run_command(["git", "add", "-A"], cwd=temp_dir)
    await async_run_command(["git", "commit", "-m", "Initial commit"], cwd=temp_dir)

    # Create test context with empty verification
    verification = VerificationConfig(steps=[])
    config_factory = AgentConfigFactory(
        project_root=temp_dir,
        metrics=AgentMetrics(),
        events=AgentEvents(),
    )
    store = DocumentStore(temp_dir, config_factory, verification=verification)
    await store.generate_codebase_summary()
    test_context = AgentContext(
        config_factory=config_factory,
        document_store=store,
        verification=verification,
    )

    # Create minimal EpicState with root task
    root_id = str(uuid.uuid4())
    root_task = Task(
        id=root_id,
        type=TaskType.GROUP,
        name="root",
        description="Root task",
        status=TaskStatus.PENDING,
        parent_id=None,
        children=[],
        verification_criteria=[],
        documents_produced=False,
    )
    state = EpicState(
        schema_version=7,
        epic_run_id=str(uuid.uuid4()),
        requirements_path=".epic/docs/REQUIREMENTS.md",
        tasks={root_id: root_task},
        root_task_id=root_id,
        current_task_id=None,
        replan_count=0,
        branch="test-branch",
    )

    selftest_emitter = SelfTestEmitter(str(log_path))

    # Add JSONL sidecar alongside the selftest log
    jsonl_path = log_path.with_suffix(".jsonl")
    from .jsonl_emitter import JsonlEmitter

    jsonl_emitter = JsonlEmitter(jsonl_path)
    emitter = CompositeEmitter([selftest_emitter, jsonl_emitter])

    # Connect emitter to receive agent events (tool calls, rejections, etc.)
    config_factory.events.set_receiver(emitter)

    return temp_dir, state, test_context, emitter, log_path


def _setup_current_execution(state: EpicState, task: Task, phases: list[str]) -> None:
    """Set up CurrentExecution for a task.

    Args:
        state: EpicState to modify
        task: Task being executed
        phases: List of phase names for the task
    """
    from .state import CurrentExecution, PhaseInfo

    state.current_execution = CurrentExecution(
        task_id=task.id,
        phases=[PhaseInfo(name=name) for name in phases],
        current_phase_index=0,
    )


# --- Task Group Tests ---


def _extract_research_category(log_path: Path) -> int | None:
    """Extract research category from selftest log file.

    Returns:
        Category number (1-4) or None if not found.
    """
    import re

    try:
        log_content = log_path.read_text(encoding="utf-8")
        match = re.search(r"Research category: (\d)", log_content)
        if match:
            return int(match.group(1))
    except Exception:
        pass
    return None


@selftest("task.research", "task", "ResearchTask discovery loop")
async def test_research_task(context: AgentContext) -> bool:
    """Test ResearchTask executes discovery loop and records findings."""
    import uuid

    from .state import Task, TaskStatus, TaskType
    from .tasks.research import ResearchTask

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_research"
        )

        # Create minimal research task
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.RESEARCH,
            name="test-research",
            description="Research how to add two numbers in Python",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=False,
            discovery_scope="Adding integers in Python",
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        # Set up execution phases
        _setup_current_execution(state, task, ResearchTask.PHASES)

        # Execute the task
        research_task = ResearchTask(state, task, temp_dir, test_context, emitter)
        result = await research_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Assertions
        if not result.success:
            logger.error(
                "self-test task.research: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.research: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.research: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.research: log file at %s", log_path)
            return False

        # Check findings were recorded via query
        reader = research_task.create_reader()
        findings_result = await reader.query(context="Research findings")
        findings = findings_result.extract
        if not findings or not findings.strip():
            logger.error(
                "self-test task.research: FAIL (%dms): no findings recorded in DocumentStore",
                elapsed_ms,
            )
            logger.info("self-test task.research: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.research: PASS (%dms, status=%s, findings_len=%d)",
            elapsed_ms,
            result.status.value,
            len(findings),
        )
        logger.info("self-test task.research: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.research: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.research: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.research_cat1", "task", "ResearchTask category 1: no research needed")
async def test_research_category1(context: AgentContext) -> bool:
    """Test ResearchTask category 1: trivial task exits immediately.

    Category 1 tasks require no external information — model knowledge suffices.
    Expected: classify as cat 1, no documents produced, quick completion.
    """
    import uuid

    from .state import Task, TaskStatus, TaskType
    from .tasks.research import ResearchTask

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_research_cat1"
        )

        # Category 1 task: trivial, no research needed
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.RESEARCH,
            name="research-trivial",
            description="Research how to add two numbers in Python",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=False,
            discovery_scope="Adding two integers in Python using the + operator",
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        _setup_current_execution(state, task, ResearchTask.PHASES)

        research_task = ResearchTask(state, task, temp_dir, test_context, emitter)
        result = await research_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Validate success
        if not result.success:
            logger.error(
                "self-test task.research_cat1: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.research_cat1: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.research_cat1: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.research_cat1: log file at %s", log_path)
            return False

        # Category 1 should NOT produce documents (no research needed)
        if result.documents_produced:
            logger.error(
                "self-test task.research_cat1: FAIL (%dms): documents_produced should be False for cat 1",
                elapsed_ms,
            )
            logger.info("self-test task.research_cat1: log file at %s", log_path)
            return False

        # Verify category 1 was selected
        category = _extract_research_category(log_path)
        if category != 1:
            logger.error(
                "self-test task.research_cat1: FAIL (%dms): expected category 1, got %s",
                elapsed_ms,
                category,
            )
            logger.info("self-test task.research_cat1: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.research_cat1: PASS (%dms, category=%d, documents_produced=%s)",
            elapsed_ms,
            category,
            result.documents_produced,
        )
        logger.info("self-test task.research_cat1: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.research_cat1: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.research_cat1: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.research_cat2", "task", "ResearchTask category 2: project info only")
async def test_research_category2(context: AgentContext) -> bool:
    """Test ResearchTask category 2: targeted project exploration.

    Category 2 tasks require project-specific information but no web search.
    Uses a focused scope (locate a specific function) to keep exploration fast.
    Expected: classify as cat 2, explore project, record findings.
    """
    import uuid

    from .state import Task, TaskStatus, TaskType
    from .tasks.research import ResearchTask

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_research_cat2"
        )

        # Override REQUIREMENTS.md to align with research scope
        (temp_dir / ".epic" / "docs" / "REQUIREMENTS.md").write_text(
            "# Requirements\n\nRefactor the handle_error function to support error codes.",
            encoding="utf-8",
        )

        # Create a simple source file to explore
        src_dir = temp_dir / "src"
        src_dir.mkdir(exist_ok=True)
        (src_dir / "error_handler.py").write_text(
            "# Error handling module\n\n"
            "import logging\n\n"
            "logger = logging.getLogger(__name__)\n\n"
            "class AppError(Exception):\n"
            "    '''Base application error.'''\n"
            "    pass\n\n"
            "def handle_error(error: Exception) -> None:\n"
            "    '''Log and handle an error.'''\n"
            "    logger.error('Error occurred: %s', error)\n",
            encoding="utf-8",
        )

        # Regenerate CODEBASE.md now that source files exist
        await test_context.document_store.generate_codebase_summary()

        # Category 2 task: locate a specific function in the codebase
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.RESEARCH,
            name="research-locate-function",
            description="Find where handle_error is defined and how it works",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=False,
            discovery_scope="Locate the handle_error function definition and its implementation details",
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        _setup_current_execution(state, task, ResearchTask.PHASES)

        research_task = ResearchTask(state, task, temp_dir, test_context, emitter)
        result = await research_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Validate success
        if not result.success:
            logger.error(
                "self-test task.research_cat2: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.research_cat2: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.research_cat2: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.research_cat2: log file at %s", log_path)
            return False

        # Category 2 should produce documents (findings recorded)
        if not result.documents_produced:
            logger.error(
                "self-test task.research_cat2: FAIL (%dms): documents_produced should be True for cat 2",
                elapsed_ms,
            )
            logger.info("self-test task.research_cat2: log file at %s", log_path)
            return False

        # Verify category 2 was selected
        category = _extract_research_category(log_path)
        if category != 2:
            logger.error(
                "self-test task.research_cat2: FAIL (%dms): expected category 2, got %s",
                elapsed_ms,
                category,
            )
            logger.info("self-test task.research_cat2: log file at %s", log_path)
            return False

        # Verify findings were recorded
        reader = research_task.create_reader()
        findings_result = await reader.query(context="handle_error function findings")
        findings = findings_result.extract
        if not findings or not findings.strip():
            logger.error(
                "self-test task.research_cat2: FAIL (%dms): no findings recorded",
                elapsed_ms,
            )
            logger.info("self-test task.research_cat2: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.research_cat2: PASS (%dms, category=%d, findings_len=%d)",
            elapsed_ms,
            category,
            len(findings),
        )
        logger.info("self-test task.research_cat2: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.research_cat2: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.research_cat2: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.research_cat3", "task", "ResearchTask category 3: web info only")
async def test_research_category3(context: AgentContext) -> bool:
    """Test ResearchTask category 3: web search with partial doc store.

    Category 3 tasks require external/web information but no project exploration.
    Pre-populates doc store with partial info to test gap detection.
    Expected: classify as cat 3, query doc store, detect gaps, search web.
    """
    import uuid

    from .document_store import DocumentStoreWriter
    from .state import Task, TaskStatus, TaskType
    from .tasks.research import ResearchTask

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_research_cat3"
        )

        # Pre-populate document store with PARTIAL web information
        writer = DocumentStoreWriter(test_context.document_store, "setup")
        await writer.record(
            content=(
                "# JWT Token Practices\n\n"
                "## Known Information\n"
                "- JWTs consist of header, payload, and signature\n"
                "- Access tokens should be short-lived\n\n"
                "## Missing Information\n"
                "- Current best practices for token rotation (2024+)\n"
                "- Recommended refresh token strategies\n"
            ),
            context="Partial JWT documentation",
        )

        # Category 3 task: requires web info, not project-specific
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.RESEARCH,
            name="research-jwt-practices",
            description="Research current best practices for JWT token rotation",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=False,
            discovery_scope="Current JWT token rotation best practices and refresh token strategies",
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        _setup_current_execution(state, task, ResearchTask.PHASES)

        research_task = ResearchTask(state, task, temp_dir, test_context, emitter)
        result = await research_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Validate success
        if not result.success:
            logger.error(
                "self-test task.research_cat3: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.research_cat3: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.research_cat3: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.research_cat3: log file at %s", log_path)
            return False

        # Category 3 should produce documents (findings recorded)
        if not result.documents_produced:
            logger.error(
                "self-test task.research_cat3: FAIL (%dms): documents_produced should be True for cat 3",
                elapsed_ms,
            )
            logger.info("self-test task.research_cat3: log file at %s", log_path)
            return False

        # Verify category 3 was selected
        category = _extract_research_category(log_path)
        if category != 3:
            logger.error(
                "self-test task.research_cat3: FAIL (%dms): expected category 3, got %s",
                elapsed_ms,
                category,
            )
            logger.info("self-test task.research_cat3: log file at %s", log_path)
            return False

        # Verify findings were recorded
        reader = research_task.create_reader()
        findings_result = await reader.query(context="JWT findings")
        findings = findings_result.extract
        if not findings or not findings.strip():
            logger.error(
                "self-test task.research_cat3: FAIL (%dms): no findings recorded",
                elapsed_ms,
            )
            logger.info("self-test task.research_cat3: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.research_cat3: PASS (%dms, category=%d, findings_len=%d)",
            elapsed_ms,
            category,
            len(findings),
        )
        logger.info("self-test task.research_cat3: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.research_cat3: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.research_cat3: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.research_cat4", "task", "ResearchTask category 4: both project and web")
async def test_research_category4(context: AgentContext) -> bool:
    """Test ResearchTask category 4: both project and web with partial doc store.

    Category 4 tasks require both project-specific AND external/web information.
    Pre-populates doc store with partial info to test gap detection in both domains.
    Expected: classify as cat 4, explore project first, then search web, record findings.
    """
    import uuid

    from .document_store import DocumentStoreWriter
    from .state import Task, TaskStatus, TaskType
    from .tasks.research import ResearchTask

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_research_cat4"
        )

        # Pre-populate document store with PARTIAL information (both domains)
        writer = DocumentStoreWriter(test_context.document_store, "setup")
        await writer.record(
            content=(
                "# OAuth2 Integration Notes\n\n"
                "## Project Patterns\n"
                "- The codebase uses aiohttp for HTTP clients\n"
                "- Authentication middleware exists in src/auth/\n\n"
                "## Missing Project Information\n"
                "- Exact middleware integration points\n"
                "- Session storage mechanism\n\n"
                "## External Information Needed\n"
                "- OAuth2 PKCE flow specifics for aiohttp\n"
                "- Token storage best practices\n"
            ),
            context="Partial OAuth2 integration notes",
        )

        # Create project files to explore
        src_dir = temp_dir / "src"
        src_dir.mkdir(exist_ok=True)
        auth_dir = src_dir / "auth"
        auth_dir.mkdir(exist_ok=True)
        (auth_dir / "__init__.py").write_text("# Auth module\n", encoding="utf-8")
        (auth_dir / "middleware.py").write_text(
            "# Authentication middleware\n\n"
            "from aiohttp import web\n\n"
            "@web.middleware\n"
            "async def auth_middleware(request, handler):\n"
            "    '''Check authentication before handling request.'''\n"
            "    # TODO: Implement OAuth2 verification\n"
            "    return await handler(request)\n",
            encoding="utf-8",
        )
        (auth_dir / "session.py").write_text(
            "# Session management\n\n"
            "from typing import Any\n\n"
            "class SessionStore:\n"
            "    '''In-memory session store.'''\n"
            "    def __init__(self) -> None:\n"
            "        self._sessions: dict[str, Any] = {}\n\n"
            "    def get(self, session_id: str) -> Any | None:\n"
            "        return self._sessions.get(session_id)\n",
            encoding="utf-8",
        )

        # Regenerate CODEBASE.md now that source files exist
        await test_context.document_store.generate_codebase_summary()

        # Category 4 task: requires both project and web info
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.RESEARCH,
            name="research-oauth2-integration",
            description="Research how to integrate OAuth2 into this codebase",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=False,
            discovery_scope="OAuth2 integration with existing aiohttp authentication system",
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        _setup_current_execution(state, task, ResearchTask.PHASES)

        research_task = ResearchTask(state, task, temp_dir, test_context, emitter)
        result = await research_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Validate success
        if not result.success:
            logger.error(
                "self-test task.research_cat4: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.research_cat4: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.research_cat4: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.research_cat4: log file at %s", log_path)
            return False

        # Category 4 should produce documents (findings recorded)
        if not result.documents_produced:
            logger.error(
                "self-test task.research_cat4: FAIL (%dms): documents_produced should be True for cat 4",
                elapsed_ms,
            )
            logger.info("self-test task.research_cat4: log file at %s", log_path)
            return False

        # Verify category 4 was selected
        category = _extract_research_category(log_path)
        if category != 4:
            logger.error(
                "self-test task.research_cat4: FAIL (%dms): expected category 4, got %s",
                elapsed_ms,
                category,
            )
            logger.info("self-test task.research_cat4: log file at %s", log_path)
            return False

        # Verify findings were recorded
        reader = research_task.create_reader()
        findings_result = await reader.query(context="OAuth2 integration findings")
        findings = findings_result.extract
        if not findings or not findings.strip():
            logger.error(
                "self-test task.research_cat4: FAIL (%dms): no findings recorded",
                elapsed_ms,
            )
            logger.info("self-test task.research_cat4: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.research_cat4: PASS (%dms, category=%d, findings_len=%d)",
            elapsed_ms,
            category,
            len(findings),
        )
        logger.info("self-test task.research_cat4: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.research_cat4: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.research_cat4: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.design", "task", "DesignTask approach synthesis")
async def test_design_task(context: AgentContext) -> bool:
    """Test DesignTask synthesizes approach from context."""
    import uuid

    from .document_store import DocumentStoreWriter
    from .state import Task, TaskStatus, TaskType
    from .tasks.design import DesignTask

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_design"
        )

        # Pre-populate findings (simulate prior RESEARCH task)
        writer = DocumentStoreWriter(test_context.document_store, "setup")
        await writer.record(
            content="# Research Findings\n\n## Approach\n\nPython supports arithmetic operators like + for addition.",
            context="Research findings for addition function",
        )

        # Create design task
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.DESIGN,
            name="test-design",
            description="Design the addition function",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=False,
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        # Set up execution phases
        _setup_current_execution(state, task, DesignTask.PHASES)

        # Execute the task
        design_task = DesignTask(state, task, temp_dir, test_context, emitter)
        result = await design_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Assertions
        if not result.success:
            logger.error(
                "self-test task.design: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.design: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.design: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.design: log file at %s", log_path)
            return False

        # Check for design document with Approach section
        reader = design_task.create_reader()
        design_result = await reader.query(context="Design approach")
        design_content = design_result.extract
        if "Approach" not in design_content:
            logger.error(
                "self-test task.design: FAIL (%dms): design missing Approach section",
                elapsed_ms,
            )
            logger.info("self-test task.design: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.design: PASS (%dms, status=%s)",
            elapsed_ms,
            result.status.value,
        )
        logger.info("self-test task.design: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.design: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.design: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.implementation", "task", "ImplementationTask code changes and commit")
async def test_implementation_task(context: AgentContext) -> bool:
    """Test ImplementationTask makes code changes and commits."""
    import uuid

    from .document_store import DocumentStoreWriter
    from .git_utils import async_run_command
    from .state import Task, TaskStatus, TaskType
    from .tasks.implementation import ImplementationTask
    from .verification import Verification, VerificationConfig

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_implementation"
        )

        # Copy simple_project fixture to temp directory
        fixture_dir = SELFTEST_FIXTURES_DIR / "simple_project"
        for item in fixture_dir.iterdir():
            if item.name == ".epic":
                continue  # Skip .epic, we already have one from create_test_environment
            if item.is_dir():
                shutil.copytree(item, temp_dir / item.name)
            else:
                shutil.copy2(item, temp_dir / item.name)

        # Commit the fixture files
        await async_run_command(["git", "add", "-A"], cwd=temp_dir)
        await async_run_command(["git", "commit", "-m", "Add simple_project fixture"], cwd=temp_dir)

        # Pre-populate design (simulate prior DESIGN task completion)
        writer = DocumentStoreWriter(test_context.document_store, "setup")
        await writer.record(
            content="# Design\n\n## Approach\n\nCreate a simple add function in src/calc.py that takes two integers and returns their sum.\n\n```python\ndef add(a: int, b: int) -> int:\n    return a + b\n```",
            context="Design document for addition function",
        )

        # Create verification config with real pytest
        verification = VerificationConfig(
            steps=[
                Verification("Test", ["pytest", "tests/", "-q"], timeout=60),
            ]
        )

        # Update context with verification config
        from .agent import AgentContext

        test_context = AgentContext(
            config_factory=test_context.config_factory,
            document_store=test_context.document_store,
            verification=verification,
        )

        # Create implementation task
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.IMPLEMENTATION,
            name="implement-add",
            description="Implement the add(a: int, b: int) -> int function in src/calc.py that returns the sum of two integers.",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[
                "src/calc.py contains 'def add' function",
                "pytest tests/ passes",
            ],
            documents_produced=False,
            complexity={"max_lines_modified": 5, "max_lines_added": 5, "max_lines_deleted": 0},
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        # Mark a design task as completed (required by implementation)
        design_id = str(uuid.uuid4())
        design_task_obj = Task(
            id=design_id,
            type=TaskType.DESIGN,
            name="prior-design",
            description="Prior design task",
            status=TaskStatus.COMPLETED,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=True,
        )
        state.tasks[design_id] = design_task_obj

        # Set up execution phases
        impl_task = ImplementationTask(state, task, temp_dir, test_context, emitter)
        _setup_current_execution(state, task, impl_task.get_phases())

        # Execute the task
        result = await impl_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Assertions
        if not result.success:
            logger.error(
                "self-test task.implementation: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.implementation: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.implementation: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.implementation: log file at %s", log_path)
            return False

        # Check git log shows new commit
        log_result = await async_run_command(["git", "log", "--oneline", "-2"], cwd=temp_dir)
        commit_count = len(log_result.stdout.strip().splitlines())
        if commit_count < 2:
            logger.error(
                "self-test task.implementation: FAIL (%dms): expected at least 2 commits, got %d",
                elapsed_ms,
                commit_count,
            )
            logger.info("self-test task.implementation: log file at %s", log_path)
            return False

        # Check source file was actually modified
        calc_py = temp_dir / "src" / "calc.py"
        calc_content = calc_py.read_text(encoding="utf-8")
        if "def add" not in calc_content:
            logger.error(
                "self-test task.implementation: FAIL (%dms): src/calc.py does not contain 'def add'",
                elapsed_ms,
            )
            logger.info("self-test task.implementation: src/calc.py content:\n%s", calc_content)
            logger.info("self-test task.implementation: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.implementation: PASS (%dms, status=%s, commits=%d)",
            elapsed_ms,
            result.status.value,
            commit_count,
        )
        logger.info("self-test task.implementation: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.implementation: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.implementation: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.verify", "task", "VerifyTask runs verification steps")
async def test_verify_task(context: AgentContext) -> bool:
    """Test VerifyTask runs configured verification steps with real pytest.

    Uses simple_project fixture with pre-populated add function so tests pass.
    Validates that VerifyTask correctly reports success when verification passes.
    """
    import uuid

    from .git_utils import async_run_command
    from .state import Task, TaskStatus, TaskType
    from .tasks.verify import VerifyTask
    from .verification import Verification, VerificationConfig

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_verify"
        )

        # Copy simple_project fixture to temp directory
        fixture_dir = SELFTEST_FIXTURES_DIR / "simple_project"
        for item in fixture_dir.iterdir():
            if item.name == ".epic":
                continue  # Skip .epic, we already have one from create_test_environment
            if item.is_dir():
                shutil.copytree(item, temp_dir / item.name)
            else:
                shutil.copy2(item, temp_dir / item.name)

        # Pre-populate src/calc.py with working add function (verification should pass)
        calc_path = temp_dir / "src" / "calc.py"
        calc_path.write_text(
            "# Calculator module\n\n\ndef add(a: int, b: int) -> int:\n    return a + b\n"
        )

        # Commit the fixture files
        await async_run_command(["git", "add", "-A"], cwd=temp_dir)
        await async_run_command(
            ["git", "commit", "-m", "Add simple_project fixture with add function"],
            cwd=temp_dir,
        )

        # Create verification config with real pytest
        verification = VerificationConfig(
            steps=[
                Verification("Test", ["pytest", "tests/", "-q"], timeout=60),
            ]
        )

        # Update context with verification config
        from .agent import AgentContext

        test_context = AgentContext(
            config_factory=test_context.config_factory,
            document_store=test_context.document_store,
            verification=verification,
        )

        # Create verify task with criteria to test AI verification path
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.VERIFY,
            name="verify-add-function",
            description="Verify the add function implementation is correct and tests pass.",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[
                "src/calc.py contains def add function",
                "All pytest tests pass",
            ],
            documents_produced=False,
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        # Set up execution phases
        _setup_current_execution(state, task, VerifyTask.PHASES)

        # Execute the task
        verify_task = VerifyTask(state, task, temp_dir, test_context, emitter)
        result = await verify_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Assertions
        if not result.success:
            logger.error(
                "self-test task.verify: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.verify: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.verify: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.verify: log file at %s", log_path)
            return False

        # Check documents_produced (verification report)
        if not result.documents_produced:
            logger.error(
                "self-test task.verify: FAIL (%dms): documents_produced is False",
                elapsed_ms,
            )
            logger.info("self-test task.verify: log file at %s", log_path)
            return False

        # Verify src/calc.py still contains the add function
        calc_content = calc_path.read_text()
        if "def add" not in calc_content:
            logger.error(
                "self-test task.verify: FAIL (%dms): src/calc.py missing 'def add'",
                elapsed_ms,
            )
            logger.info("self-test task.verify: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.verify: PASS (%dms, status=%s)",
            elapsed_ms,
            result.status.value,
        )
        logger.info("self-test task.verify: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.verify: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.verify: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.verify_failed", "task", "VerifyTask detects failing tests")
async def test_verify_task_failed(context: AgentContext) -> bool:
    """Test VerifyTask correctly reports failure when verification fails.

    Uses simple_project fixture WITHOUT the add function, so pytest fails.
    Validates that VerifyTask correctly reports failure when verification fails.
    """
    import uuid

    from .git_utils import async_run_command
    from .state import Task, TaskStatus, TaskType
    from .tasks.verify import VerifyTask
    from .verification import Verification, VerificationConfig

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_verify_failed"
        )

        # Copy simple_project fixture to temp directory (WITHOUT add function)
        fixture_dir = SELFTEST_FIXTURES_DIR / "simple_project"
        for item in fixture_dir.iterdir():
            if item.name == ".epic":
                continue  # Skip .epic, we already have one from create_test_environment
            if item.is_dir():
                shutil.copytree(item, temp_dir / item.name)
            else:
                shutil.copy2(item, temp_dir / item.name)

        # Commit the fixture files (src/calc.py is empty, tests will fail)
        await async_run_command(["git", "add", "-A"], cwd=temp_dir)
        await async_run_command(
            ["git", "commit", "-m", "Add simple_project fixture (incomplete)"],
            cwd=temp_dir,
        )

        # Create verification config with real pytest
        verification = VerificationConfig(
            steps=[
                Verification("Test", ["pytest", "tests/", "-q"], timeout=60),
            ]
        )

        # Update context with verification config
        from .agent import AgentContext

        test_context = AgentContext(
            config_factory=test_context.config_factory,
            document_store=test_context.document_store,
            verification=verification,
        )

        # Create verify task - criteria don't matter since project-level verification fails first
        task_id = str(uuid.uuid4())
        task = Task(
            id=task_id,
            type=TaskType.VERIFY,
            name="verify-incomplete",
            description="Verify the add function implementation.",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[
                "src/calc.py contains def add function",
            ],
            documents_produced=False,
        )
        state.tasks[task_id] = task
        state.tasks[state.root_task_id].children.append(task_id)

        # Set up execution phases
        _setup_current_execution(state, task, VerifyTask.PHASES)

        # Execute the task
        verify_task = VerifyTask(state, task, temp_dir, test_context, emitter)
        result = await verify_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Assertions: task should FAIL because pytest fails
        if result.success:
            logger.error(
                "self-test task.verify_failed: FAIL (%dms): expected failure but got success",
                elapsed_ms,
            )
            logger.info("self-test task.verify_failed: log file at %s", log_path)
            return False

        if result.status != TaskStatus.FAILED:
            logger.error(
                "self-test task.verify_failed: FAIL (%dms): status is %s, expected FAILED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.verify_failed: log file at %s", log_path)
            return False

        # Verify error message mentions the test failure
        if not result.error_message:
            logger.error(
                "self-test task.verify_failed: FAIL (%dms): no error_message provided",
                elapsed_ms,
            )
            logger.info("self-test task.verify_failed: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.verify_failed: PASS (%dms, status=%s, error=%s)",
            elapsed_ms,
            result.status.value,
            result.error_message[:100] if result.error_message else "none",
        )
        logger.info("self-test task.verify_failed: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.verify_failed: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.verify_failed: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@selftest("task.plan", "task", "PlanTask generates task tree")
async def test_plan_task(context: AgentContext) -> bool:
    """Test PlanTask generates valid task tree."""
    import uuid

    from .document_store import DocumentStoreWriter
    from .state import Task, TaskStatus, TaskType
    from .tasks.plan import PlanTask

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        temp_dir, state, test_context, emitter, log_path = await create_test_environment(
            context, "task_plan"
        )

        # Pre-populate design (required for PLAN to add IMPLEMENTATION tasks)
        writer = DocumentStoreWriter(test_context.document_store, "setup")
        await writer.record(
            content="# Design\n\n## Approach\n\nCreate an add function that takes two integers.",
            context="Design document",
        )

        # Mark a design task as completed
        design_id = str(uuid.uuid4())
        design_task_obj = Task(
            id=design_id,
            type=TaskType.DESIGN,
            name="prior-design",
            description="Prior design task",
            status=TaskStatus.COMPLETED,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=True,
        )
        state.tasks[design_id] = design_task_obj
        state.tasks[state.root_task_id].children.append(design_id)

        # Create plan task
        plan_id = str(uuid.uuid4())
        plan_task_obj = Task(
            id=plan_id,
            type=TaskType.PLAN,
            name="initial-plan",
            description="Create implementation plan for addition function",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=[],
            documents_produced=False,
        )
        state.tasks[plan_id] = plan_task_obj
        state.tasks[state.root_task_id].children.append(plan_id)

        # Create final verification task (required by PlanTask)
        final_id = str(uuid.uuid4())
        final_task = Task(
            id=final_id,
            type=TaskType.VERIFY,
            name="final-verification",
            description="Final verification",
            status=TaskStatus.PENDING,
            parent_id=state.root_task_id,
            children=[],
            verification_criteria=["All requirements met"],
            documents_produced=False,
        )
        state.tasks[final_id] = final_task
        state.tasks[state.root_task_id].children.append(final_id)

        # Set up execution phases
        _setup_current_execution(state, plan_task_obj, PlanTask.PHASES)

        # Execute the task
        plan_task = PlanTask(state, plan_task_obj, temp_dir, test_context, emitter)
        result = await plan_task.execute()

        elapsed_ms = int((time.time() - start) * 1000)

        # Assertions
        if not result.success:
            logger.error(
                "self-test task.plan: FAIL (%dms): result.success is False: %s",
                elapsed_ms,
                result.error_message,
            )
            logger.info("self-test task.plan: log file at %s", log_path)
            return False

        if result.status != TaskStatus.COMPLETED:
            logger.error(
                "self-test task.plan: FAIL (%dms): status is %s, expected COMPLETED",
                elapsed_ms,
                result.status,
            )
            logger.info("self-test task.plan: log file at %s", log_path)
            return False

        # Check that state.tasks contains new tasks (at least the original ones)
        task_count = len(state.tasks)
        # We had: root, design, plan, final = 4
        # After planning, we should have at least those plus any new ones
        if task_count < 4:
            logger.error(
                "self-test task.plan: FAIL (%dms): expected at least 4 tasks, got %d",
                elapsed_ms,
                task_count,
            )
            logger.info("self-test task.plan: log file at %s", log_path)
            return False

        # Check final verification task still exists
        final_exists = any(
            t.name == "final-verification" or t.name.startswith("final-verification-")
            for t in state.tasks.values()
        )
        if not final_exists:
            logger.error(
                "self-test task.plan: FAIL (%dms): final-verification task missing",
                elapsed_ms,
            )
            logger.info("self-test task.plan: log file at %s", log_path)
            return False

        logger.info(
            "self-test task.plan: PASS (%dms, status=%s, task_count=%d)",
            elapsed_ms,
            result.status.value,
            task_count,
        )
        logger.info("self-test task.plan: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test task.plan: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test task.plan: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


# --- Orchestration Group Tests ---


@selftest("orchestration.simple", "orchestration", "Full orchestration on simple Python project")
async def test_orchestration_simple(context: AgentContext) -> bool:
    """Test full orchestration flow from initial plan to completion.

    This test is expensive (uses real Claude API calls) and should be
    run sparingly. It validates the entire orchestration pipeline works
    end-to-end on a minimal Python project.
    """
    import tempfile

    from .agent import AgentConfigFactory, AgentContext, AgentEvents, AgentMetrics
    from .document_store import DocumentStore
    from .event_emitter import CompositeEmitter, SelfTestEmitter
    from .git_utils import async_run_command
    from .orchestrator import Orchestrator
    from .state import EpicState, TaskStatus
    from .verification import Verification, VerificationConfig

    start = time.time()
    temp_dir = None
    log_path: Path | None = None
    try:
        # Copy fixture to temp directory
        fixture_dir = SELFTEST_FIXTURES_DIR / "simple_project"
        temp_dir = Path(tempfile.mkdtemp(prefix="epic_selftest_orch_"))

        # Create log file in a logs subdirectory (not cleaned up with temp_dir)
        logs_dir = Path(tempfile.gettempdir()) / "epic_selftest_logs"
        logs_dir.mkdir(exist_ok=True)
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        log_path = logs_dir / f"orchestration_simple_{timestamp}.log"

        # Copy fixture contents
        for item in fixture_dir.iterdir():
            if item.is_dir():
                shutil.copytree(item, temp_dir / item.name)
            else:
                shutil.copy2(item, temp_dir / item.name)

        # Initialize git repo
        await async_run_command(["git", "init"], cwd=temp_dir)
        await async_run_command(
            ["git", "config", "user.email", "test@selftest.local"], cwd=temp_dir
        )
        await async_run_command(["git", "config", "user.name", "SelfTest"], cwd=temp_dir)
        # Only add src, tests, conftest.py, and pyproject.toml - exclude .epic/ so orchestrator.run() can bootstrap cleanly
        await async_run_command(
            ["git", "add", "src", "tests", "conftest.py", "pyproject.toml"], cwd=temp_dir
        )
        await async_run_command(["git", "commit", "-m", "Initial commit"], cwd=temp_dir)

        # Create .epic/local directory (required by epic)
        (temp_dir / ".epic" / "local").mkdir(parents=True, exist_ok=True)

        # Create verification config for Python project
        verification = VerificationConfig(
            steps=[
                Verification("Lint", ["ruff", "check", "src/"], timeout=60),
                Verification("Test", ["pytest", "tests/", "-q"], timeout=120),
            ]
        )

        # Create test context
        config_factory = AgentConfigFactory(
            project_root=temp_dir,
            metrics=AgentMetrics(),
            events=AgentEvents(),
        )
        store = DocumentStore(temp_dir, config_factory, verification=verification)
        test_context = AgentContext(
            config_factory=config_factory,
            document_store=store,
            verification=verification,
        )

        # Create initial EpicState (orchestrator will populate it)
        import uuid

        state = EpicState(
            schema_version=7,
            epic_run_id=str(uuid.uuid4()),
            requirements_path=".epic/docs/REQUIREMENTS.md",
            tasks={},
            root_task_id="",
            current_task_id=None,
            replan_count=0,
            branch="",
        )

        # Read requirements for problem description
        requirements_path = temp_dir / ".epic" / "docs" / "REQUIREMENTS.md"
        requirements_text = requirements_path.read_text(encoding="utf-8")

        # Create orchestrator with SelfTestEmitter + JSONL sidecar
        from .jsonl_emitter import JsonlEmitter

        selftest_emitter = SelfTestEmitter(str(log_path))
        jsonl_emitter = JsonlEmitter(log_path.with_suffix(".jsonl"))
        emitter = CompositeEmitter([selftest_emitter, jsonl_emitter])
        orchestrator = Orchestrator(
            project_root=temp_dir,
            user_input_fn=lambda _: "",  # No user input needed
            user_output_fn=lambda _: None,  # Suppress output
            context=test_context,
            emitter=emitter,
        )

        # Run orchestration
        await orchestrator.run(state, problem_description=requirements_text)

        elapsed_ms = int((time.time() - start) * 1000)

        # --- Assertions ---

        # 1. Root task completed
        root_task = state.tasks.get(state.root_task_id)
        if not root_task or root_task.status != TaskStatus.COMPLETED:
            status = root_task.status.value if root_task else "missing"
            logger.error(
                "self-test orchestration.simple: FAIL (%dms): root task status is %s, expected COMPLETED",
                elapsed_ms,
                status,
            )
            logger.info("self-test orchestration.simple: log file at %s", log_path)
            return False

        # 2. calc.py contains "def add"
        calc_py = temp_dir / "src" / "calc.py"
        if not calc_py.exists():
            logger.error(
                "self-test orchestration.simple: FAIL (%dms): calc.py does not exist",
                elapsed_ms,
            )
            logger.info("self-test orchestration.simple: log file at %s", log_path)
            return False

        calc_content = calc_py.read_text(encoding="utf-8")
        if "def add" not in calc_content:
            logger.error(
                "self-test orchestration.simple: FAIL (%dms): calc.py does not contain 'def add'",
                elapsed_ms,
            )
            logger.info("self-test orchestration.simple: log file at %s", log_path)
            return False

        # 3. Tests pass (run verification)
        test_result = await async_run_command(["pytest", "tests/", "-q"], cwd=temp_dir, timeout=60)
        if test_result.returncode != 0:
            logger.error(
                "self-test orchestration.simple: FAIL (%dms): tests failed: %s",
                elapsed_ms,
                test_result.stderr or test_result.stdout,
            )
            logger.info("self-test orchestration.simple: log file at %s", log_path)
            return False

        # 4. At least one commit made (beyond initial)
        log_result = await async_run_command(["git", "log", "--oneline"], cwd=temp_dir)
        commit_count = len(log_result.stdout.strip().splitlines())
        if commit_count < 2:
            logger.error(
                "self-test orchestration.simple: FAIL (%dms): expected at least 2 commits, got %d",
                elapsed_ms,
                commit_count,
            )
            logger.info("self-test orchestration.simple: log file at %s", log_path)
            return False

        logger.info(
            "self-test orchestration.simple: PASS (%dms, tasks=%d, commits=%d)",
            elapsed_ms,
            len(state.tasks),
            commit_count,
        )
        logger.info("self-test orchestration.simple: log file at %s", log_path)
        return True

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test orchestration.simple: FAIL (%dms): %s", elapsed_ms, e)
        if log_path:
            logger.info("self-test orchestration.simple: log file at %s", log_path)
        return False
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


# --- Gap Grouping Approach Comparison ---


@dataclass
class _GapScenario:
    """A test scenario for gap grouping approaches."""

    name: str
    question: str
    gaps: list[str]
    codebase: str
    expected_group_count: int  # what the correct answer should produce


_GAP_SCENARIOS: list[_GapScenario] = [
    # Scenario 1: single-file project — all gaps overlap (1 group expected)
    _GapScenario(
        name="single_file",
        question="Locate the handle_error function definition and its implementation details",
        gaps=[
            "Current implementation details of handle_error (function signature, parameters, return values, complete logic)",
            "Current error handling patterns used throughout the codebase",
            "Existing error types and classes definitions and how they're currently structured",
            "All call sites and locations where handle_error is currently invoked",
            "How errors are currently propagated and logged in the application",
        ],
        codebase="""## Overview
This is a minimal Python project containing error handling utilities.
## Structure
- `src/error_handler.py` — Error handling utilities and exception management
## Languages
- Python
## Scale
- **Total files**: 1""",
        expected_group_count=1,
    ),
    # Scenario 2: two unrelated modules — 2 distinct groups expected
    _GapScenario(
        name="two_modules",
        question="Understand the authentication system and the payment processing pipeline",
        gaps=[
            "How user passwords are hashed and verified in the auth module",
            "What OAuth providers are configured and how tokens are refreshed",
            "Session management: how sessions are created, stored, and expired",
            "How payment intents are created and confirmed via Stripe",
            "Refund processing logic and how failed refunds are retried",
            "How payment webhooks are validated and dispatched to handlers",
        ],
        codebase="""## Overview
E-commerce backend with separate auth and payment subsystems.
## Structure
- `src/auth/` — Authentication and session management
  - `passwords.py` — Password hashing (bcrypt)
  - `oauth.py` — OAuth2 provider integration
  - `sessions.py` — Session storage and expiry
- `src/payments/` — Payment processing
  - `intents.py` — Stripe payment intent creation
  - `refunds.py` — Refund processing and retry logic
  - `webhooks.py` — Webhook validation and dispatch
## Languages
- Python
## Scale
- **Total files**: 6""",
        expected_group_count=2,
    ),
    # Scenario 3: three unrelated modules — 3 distinct groups expected
    _GapScenario(
        name="three_modules",
        question="Analyze the data ingestion pipeline, the notification system, and the reporting engine",
        gaps=[
            "How CSV files are parsed and validated before database insertion",
            "Schema migration strategy when ingested data format changes",
            "How email notifications are templated and sent via SendGrid",
            "Push notification delivery and retry logic for mobile devices",
            "How monthly reports are aggregated from raw event data",
            "Report export formats supported and how PDF generation works",
        ],
        codebase="""## Overview
Data platform with ingestion, notifications, and reporting subsystems.
## Structure
- `src/ingestion/` — Data ingestion pipeline
  - `csv_parser.py` — CSV parsing and validation
  - `schema.py` — Schema versioning and migration
- `src/notifications/` — User notification system
  - `email.py` — SendGrid email templates and delivery
  - `push.py` — Mobile push notification dispatch
- `src/reports/` — Reporting engine
  - `aggregator.py` — Monthly event data aggregation
  - `export.py` — PDF/CSV/Excel report generation
## Languages
- Python
## Scale
- **Total files**: 6""",
        expected_group_count=3,
    ),
]


class _OverlapList(BaseModel):
    """Per-gap overlap list (approach D)."""

    overlaps: list[list[int]] = Field(
        description=(
            "For each gap (by index position in the input list), "
            "a list of other gap indices that would be answered by exploring "
            "the same area of the codebase. Length must equal number of input gaps."
        ),
    )


class _SourceTagList(BaseModel):
    """Per-gap source area tag (approach E)."""

    tags: list[str] = Field(
        description=(
            "For each gap (by index position in the input list), "
            "the module or directory an engineer would explore to answer it. "
            "Length must equal number of input gaps."
        ),
    )


def _build_numbered_gap_list(gaps: list[str]) -> str:
    return "\n".join(f"{i}. {g}" for i, g in enumerate(gaps))


def _connected_components(n: int, edges: list[tuple[int, int]]) -> list[list[int]]:
    """Build connected components from edge list. Returns list of groups."""
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for a, b in edges:
        if 0 <= a < n and 0 <= b < n:
            union(a, b)

    groups: dict[int, list[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(i)
    return list(groups.values())


def _edges_from_overlap_lists(overlaps: list[list[int]]) -> list[tuple[int, int]]:
    """Convert per-gap overlap lists to edge pairs."""
    edges: list[tuple[int, int]] = []
    for i, related in enumerate(overlaps):
        for j in related:
            if i != j:
                edges.append((i, j))
    return edges


def _groups_from_tags(tags: list[str]) -> list[list[int]]:
    """Group gap indices by identical tag."""
    tag_to_indices: dict[str, list[int]] = {}
    for i, tag in enumerate(tags):
        normalized = tag.strip().lower()
        tag_to_indices.setdefault(normalized, []).append(i)
    return list(tag_to_indices.values())


def _snapshot_metrics(context: AgentContext) -> tuple[int, int, float]:
    """Snapshot (input_tokens, output_tokens, cost_usd) from metrics."""
    m = context.config_factory.metrics
    return m.total_input_tokens, m.total_output_tokens, m.total_cost_usd


async def _run_approach_d(context: AgentContext, scenario: _GapScenario, test_label: str) -> bool:
    """Approach D: per-gap overlap list, module-level framing."""
    gaps = scenario.gaps
    gap_list = _build_numbered_gap_list(gaps)
    n = len(gaps)

    prompt = f"""An engineer will explore the codebase to answer the gaps listed below.
Each exploration session can read multiple files from the same area of the codebase.

For each gap, list which OTHER gaps an engineer would naturally investigate in the
same session — because they involve the same module, directory, or subsystem.

RESEARCH QUESTION:
{scenario.question}

GAPS:
{gap_list}

CODEBASE OVERVIEW:
{scenario.codebase}

RULES:
1. overlaps[i] = indices of other gaps that belong to the same area of the codebase
2. Think at the module/directory level, not individual files — files in the same
   directory are one exploration session
3. overlaps must have exactly {n} entries (one per gap)
4. Use indices only — do not reproduce gap text
5. If a gap has no overlap with others, use an empty list"""

    in0, out0, cost0 = _snapshot_metrics(context)
    start = time.time()
    try:
        result = await query(context, prompt, output_model=_OverlapList, model="haiku")
        elapsed_ms = int((time.time() - start) * 1000)
        in1, out1, cost1 = _snapshot_metrics(context)

        ok = len(result.overlaps) == n
        for i, related in enumerate(result.overlaps):
            for j in related:
                if not (0 <= j < n) or j == i:
                    ok = False

        edges = _edges_from_overlap_lists(result.overlaps)
        groups = _connected_components(n, edges)
        correct = len(groups) == scenario.expected_group_count

        logger.info(
            "self-test %s: %s (%dms, %din/%dout, $%.4f) — "
            "overlaps=%s → %d group(s) (expected %d): %s%s",
            test_label,
            "PASS" if ok else "FAIL",
            elapsed_ms,
            in1 - in0,
            out1 - out0,
            cost1 - cost0,
            result.overlaps,
            len(groups),
            scenario.expected_group_count,
            groups,
            "" if correct else " *** WRONG GROUP COUNT",
        )
        return ok
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test %s: FAIL (%dms): %s", test_label, elapsed_ms, e)
        return False


async def _run_approach_e(context: AgentContext, scenario: _GapScenario, test_label: str) -> bool:
    """Approach E: per-gap source tag, module/directory-level."""
    gaps = scenario.gaps
    gap_list = _build_numbered_gap_list(gaps)
    n = len(gaps)

    prompt = f"""An engineer will explore the codebase to answer the gaps listed below.
Each exploration session covers one area of the codebase (a module, directory,
or subsystem).

For each gap, name which area of the codebase the engineer would explore.
Use the same tag for gaps that fall within the same module or directory.

RESEARCH QUESTION:
{scenario.question}

GAPS:
{gap_list}

CODEBASE OVERVIEW:
{scenario.codebase}

RULES:
1. tags must have exactly {n} entries (one per gap)
2. Tag at the module or directory level, NOT individual files
   — e.g. "src/auth" not "src/auth/passwords.py"
3. Gaps answered from the same directory or module MUST get the same tag
4. For single-file projects, all gaps exploring that file get the same tag"""

    in0, out0, cost0 = _snapshot_metrics(context)
    start = time.time()
    try:
        result = await query(context, prompt, output_model=_SourceTagList, model="haiku")
        elapsed_ms = int((time.time() - start) * 1000)
        in1, out1, cost1 = _snapshot_metrics(context)

        ok = len(result.tags) == n
        groups = _groups_from_tags(result.tags)
        correct = len(groups) == scenario.expected_group_count

        logger.info(
            "self-test %s: %s (%dms, %din/%dout, $%.4f) — "
            "tags=%s → %d group(s) (expected %d): %s%s",
            test_label,
            "PASS" if ok else "FAIL",
            elapsed_ms,
            in1 - in0,
            out1 - out0,
            cost1 - cost0,
            result.tags,
            len(groups),
            scenario.expected_group_count,
            groups,
            "" if correct else " *** WRONG GROUP COUNT",
        )
        return ok
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("self-test %s: FAIL (%dms): %s", test_label, elapsed_ms, e)
        return False


# Register one selftest per (approach, scenario) combination
for _scenario in _GAP_SCENARIOS:

    @selftest(
        f"gap_grouping.d_{_scenario.name}",
        "gap_grouping",
        f"Gap grouping D ({_scenario.name}): per-gap overlap (module-level)",
    )
    async def _test_d(context: AgentContext, _s: _GapScenario = _scenario) -> bool:
        return await _run_approach_d(context, _s, f"gap_grouping.d_{_s.name}")

    @selftest(
        f"gap_grouping.e_{_scenario.name}",
        "gap_grouping",
        f"Gap grouping E ({_scenario.name}): per-gap source tag (module-level)",
    )
    async def _test_e(context: AgentContext, _s: _GapScenario = _scenario) -> bool:
        return await _run_approach_e(context, _s, f"gap_grouping.e_{_s.name}")


# --- Main Runner ---


async def run_self_test(context: AgentContext, pattern: str | None = None) -> bool:
    """Run selftests matching the given pattern.

    Args:
        context: AgentContext for running tests
        pattern: Filter pattern (None = all, group name, or test name)

    Returns:
        True if all selected tests pass, False otherwise.
    """
    tests = filter_tests(pattern)

    if not tests:
        logger.warning("No tests match pattern: %s", pattern)
        return False

    logger.info("Running %d selftest(s)...", len(tests))
    all_passed = True

    for test_def in tests:
        try:
            passed = await test_def.fn(context)
            if not passed:
                all_passed = False
        except Exception as e:
            logger.error("self-test %s: EXCEPTION: %s", test_def.name, e)
            all_passed = False

    return all_passed
