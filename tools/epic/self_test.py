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
