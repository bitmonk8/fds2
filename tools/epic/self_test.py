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

        project_exists = (store.docs_dir / "PROJECT.md").exists()
        requirements_exists = (store.docs_dir / "REQUIREMENTS.md").exists()
        changelog_exists = (store.docs_dir / "CHANGELOG.md").exists()

        if not (project_exists and requirements_exists and changelog_exists):
            missing = []
            if not project_exists:
                missing.append("PROJECT.md")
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

        if result:
            logger.info(
                "self-test docstore.query: PASS (%dms, extract=%s)",
                elapsed_ms,
                result[:80] if len(result) > 80 else result,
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
    from .event_emitter import SelfTestEmitter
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

    emitter = SelfTestEmitter(str(log_path))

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
        findings = await reader.query(context="Research findings")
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
        design_content = await reader.query(context="Design approach")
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
    from .event_emitter import SelfTestEmitter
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

        # Create orchestrator with SelfTestEmitter
        emitter = SelfTestEmitter(str(log_path))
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
