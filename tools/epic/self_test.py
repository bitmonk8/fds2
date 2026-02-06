"""Startup self-test: verify all query paths can produce structured output."""

from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from .agent import query
from .document_store import DocumentStore, DocumentStoreReader

if TYPE_CHECKING:
    from .agent import AgentContext

logger = logging.getLogger("epic")

QUERY_MODELS = ["haiku", "sonnet", "opus"]


class SelfTestResult(BaseModel):
    """Minimal schema for self-test validation."""

    status: Literal["ok"] = Field(description="Status indicator")


class ConversationSelfTest(BaseModel):
    """Conversational schema for self-test: simulates interactive requirements capture."""

    ready_to_finalize: bool = Field(description="True when ready to generate document")
    message: str | None = Field(
        default=None, description="The agent's complete response to display to the user"
    )


async def run_self_test(context: AgentContext) -> bool:
    """Test query() structured output via tool capture.

    Tests:
    - query() with each model: haiku, sonnet, opus
    - query() conversational scenario with sonnet

    Logs results to log file. Returns True if all tests pass.
    """
    all_passed = True

    # Test query() (two-query) for each model
    for model in QUERY_MODELS:
        start = time.time()
        try:
            parsed = await query(
                context,
                "Respond with status ok.",
                model=model,
                output_model=SelfTestResult,
            )
            elapsed_ms = int((time.time() - start) * 1000)
            logger.info(
                "self-test %s [query]: PASS (%dms, status=%s)",
                model,
                elapsed_ms,
                parsed.status,
            )

        except Exception as e:
            elapsed_ms = int((time.time() - start) * 1000)
            logger.error(
                "self-test %s [query]: FAIL (%dms): %s",
                model,
                elapsed_ms,
                e,
            )
            all_passed = False

    # Conversational tests: simulate interactive requirements capture.
    # Two scenarios: (1) initial greeting, (2) multi-turn followup where the
    # model produces a long analytical response with an embedded question.
    conversational_scenarios = [
        (
            "greeting",
            (
                "You are greeting a user who wants help with a software task. "
                "Ask them what they want to accomplish. "
                "You are NOT ready to finalize yet."
            ),
        ),
        (
            "followup",
            (
                "CONVERSATION SO FAR:\n"
                "Agent: What would you like to accomplish?\n"
                "User: I want to refactor the database layer to use connection pooling "
                "instead of creating a new connection per request.\n\n"
                "Continue the conversation. Ask follow-up questions to clarify:\n"
                "- WHY (motivation/business value) - if not yet clear\n"
                "- WHAT (concrete deliverables) - if not yet clear\n"
                "- SUCCESS CRITERIA (how to verify completion) - if not yet clear"
            ),
        ),
    ]

    for scenario_name, conversational_prompt in conversational_scenarios:
        start = time.time()
        try:
            conv = await query(
                context,
                conversational_prompt,
                model="sonnet",
                output_model=ConversationSelfTest,
            )
            elapsed_ms = int((time.time() - start) * 1000)

            if conv.ready_to_finalize:
                logger.error(
                    "self-test sonnet [%s]: FAIL (%dms): ready_to_finalize should be False",
                    scenario_name,
                    elapsed_ms,
                )
                all_passed = False
            elif not conv.message:
                logger.error(
                    "self-test sonnet [%s]: FAIL (%dms): message should be non-empty",
                    scenario_name,
                    elapsed_ms,
                )
                all_passed = False
            else:
                logger.info(
                    "self-test sonnet [%s]: PASS (%dms, message=%s)",
                    scenario_name,
                    elapsed_ms,
                    conv.message[:80],
                )

        except Exception as e:
            elapsed_ms = int((time.time() - start) * 1000)
            logger.error(
                "self-test sonnet [%s]: FAIL (%dms): %s",
                scenario_name,
                elapsed_ms,
                e,
            )
            all_passed = False

    # DocumentStore end-to-end test
    ds_passed = await run_document_store_self_test(context)
    if not ds_passed:
        all_passed = False

    return all_passed


async def run_document_store_self_test(context: AgentContext) -> bool:
    """Test DocumentStore end-to-end with real AI.

    Tests:
    1. bootstrap() - creates initial documents
    2. query() - extracts information from bootstrapped docs

    Creates a temporary directory, runs tests, then cleans up.
    """
    import tempfile

    all_passed = True
    temp_dir = Path(tempfile.mkdtemp(prefix="epic_selftest_"))

    try:
        store = DocumentStore(temp_dir, context.config_factory)

        # Test 1: bootstrap()
        start = time.time()
        try:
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
                    "self-test DocumentStore [bootstrap]: FAIL (%dms): missing files: %s",
                    elapsed_ms,
                    ", ".join(missing),
                )
                all_passed = False
            else:
                logger.info(
                    "self-test DocumentStore [bootstrap]: PASS (%dms, created 3 docs)",
                    elapsed_ms,
                )

        except Exception as e:
            elapsed_ms = int((time.time() - start) * 1000)
            logger.error(
                "self-test DocumentStore [bootstrap]: FAIL (%dms): %s",
                elapsed_ms,
                e,
            )
            all_passed = False

        # Test 2: query() via DocumentStoreReader - only if bootstrap succeeded
        if all_passed:
            start = time.time()
            try:
                reader = DocumentStoreReader(store)
                result = await reader.query("What is this project about?")
                elapsed_ms = int((time.time() - start) * 1000)

                # Query should return something (non-empty string)
                if result:
                    logger.info(
                        "self-test DocumentStore [query]: PASS (%dms, extract=%s)",
                        elapsed_ms,
                        result[:80] if len(result) > 80 else result,
                    )
                else:
                    logger.error(
                        "self-test DocumentStore [query]: FAIL (%dms): empty extract",
                        elapsed_ms,
                    )
                    all_passed = False

            except Exception as e:
                elapsed_ms = int((time.time() - start) * 1000)
                logger.error(
                    "self-test DocumentStore [query]: FAIL (%dms): %s",
                    elapsed_ms,
                    e,
                )
                all_passed = False

    finally:
        # Clean up temp directory
        shutil.rmtree(temp_dir, ignore_errors=True)

    return all_passed
