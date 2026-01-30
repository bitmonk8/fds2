"""Startup self-test: verify all query paths can produce structured output."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from .agent import query, simple_query
from .schemas import get_output_format

if TYPE_CHECKING:
    from .agent.factory import AgentConfigFactory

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


async def run_self_test(factory: AgentConfigFactory) -> bool:
    """Test query() and simple_query() structured output paths.

    Tests:
    - query() (two-query) with each model: haiku, sonnet, opus
    - simple_query() (single-query, haiku)
    - query() conversational scenario with sonnet

    Logs results to log file. Returns True if all tests pass.
    """
    output_format = get_output_format(SelfTestResult)
    all_passed = True

    # Test query() (two-query) for each model
    for model in QUERY_MODELS:
        start = time.time()
        try:
            result = await query(
                factory,
                "Respond with status ok.",
                model=model,
                output_format=output_format,
            )

            parsed = SelfTestResult.model_validate(result)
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

    # Test simple_query() (single-query, haiku)
    start = time.time()
    try:
        result = await simple_query(
            factory,
            "Respond with status ok.",
            output_format=output_format,
        )

        parsed = SelfTestResult.model_validate(result)
        elapsed_ms = int((time.time() - start) * 1000)
        logger.info(
            "self-test haiku [simple_query]: PASS (%dms, status=%s)",
            elapsed_ms,
            parsed.status,
        )

    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error(
            "self-test haiku [simple_query]: FAIL (%dms): %s",
            elapsed_ms,
            e,
        )
        all_passed = False

    # Conversational two-query tests: simulate interactive requirements capture.
    # Two scenarios: (1) initial greeting, (2) multi-turn followup where the
    # model produces a long analytical response with an embedded question.
    conversational_format = get_output_format(ConversationSelfTest)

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
                "The user responded:\n\n"
                "I want to refactor the database layer to use connection pooling "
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
            result = await query(
                factory,
                conversational_prompt,
                model="sonnet",
                output_format=conversational_format,
            )
            conv = ConversationSelfTest.model_validate(result)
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

    return all_passed
