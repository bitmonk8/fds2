"""Startup self-test: verify all models can produce structured output."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from .agent import query
from .schemas import get_output_format

if TYPE_CHECKING:
    from .agent.factory import AgentConfigFactory

logger = logging.getLogger("epic")

MODELS = ["haiku", "sonnet", "opus"]


class SelfTestResult(BaseModel):
    """Minimal schema for self-test validation."""

    status: Literal["ok"] = Field(description="Status indicator")


async def run_self_test(factory: AgentConfigFactory) -> bool:
    """Test each model with both two-query and single-query structured output.

    Logs results to log file. Returns True if all tests pass.
    """
    output_format = get_output_format(SelfTestResult)
    all_passed = True

    for model in MODELS:
        for two_query in [True, False]:
            mode = "two-query" if two_query else "single-query"
            start = time.time()
            try:
                result = await query(
                    factory,
                    "Respond with status ok.",
                    model=model,
                    output_format=output_format,
                    two_query=two_query,
                )

                parsed = SelfTestResult.model_validate(result)
                elapsed_ms = int((time.time() - start) * 1000)
                logger.info(
                    "self-test %s [%s]: PASS (%dms, status=%s)",
                    model,
                    mode,
                    elapsed_ms,
                    parsed.status,
                )

            except Exception as e:
                elapsed_ms = int((time.time() - start) * 1000)
                logger.error(
                    "self-test %s [%s]: FAIL (%dms): %s",
                    model,
                    mode,
                    elapsed_ms,
                    e,
                )
                all_passed = False

    return all_passed
