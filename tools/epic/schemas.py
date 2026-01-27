"""Pydantic models for structured LLM output.

Only contains schemas used across multiple modules. Single-use schemas
are co-located with their usage (e.g., in interactive.py, setup.py, tasks/*.py).

All LLM queries use these models via query() with output_format.
The SDK handles JSON formatting - prompts should NOT include format instructions.

Usage:
    from epic.schemas import FindingsOutput, get_output_format

    async with factory.create_agent(
        model="sonnet",
        output_format=get_output_format(FindingsOutput),
    ) as agent:
        result = await agent.query(prompt)

    findings = FindingsOutput.model_validate(result)
    content = findings.format_as_document()
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


def get_output_format(model: type[BaseModel]) -> dict:
    """Convert Pydantic model to SDK output_format configuration."""
    return {"type": "json_schema", "schema": model.model_json_schema()}


class VerificationResult(BaseModel):
    """Result of task verification (discovery, implementation, plan).

    Used in: tasks/plan.py, tasks/implementation.py
    """

    verdict: Literal["VERIFIED", "FAILED"] = Field(
        description="Whether verification passed or failed"
    )
    reason: str = Field(description="Explanation for the verdict")
    details: str | None = Field(default=None, description="Additional details")

    def is_success(self) -> bool:
        return self.verdict == "VERIFIED"

    def get_message(self) -> str:
        return f"{self.reason}\n{self.details}" if self.details else self.reason


class FindingsOutput(BaseModel):
    """Output from Explore and Research tasks.

    Used in: agent/factory.py, tasks/discovery_base.py
    """

    summary: str = Field(description="1-2 sentence summary of key findings")
    details: str = Field(description="Structured findings from investigation")
    implications: str = Field(description="How findings affect plan or implementation")

    def format_as_document(self) -> str:
        return f"## Summary\n{self.summary}\n\n## Details\n{self.details}\n\n## Implications\n{self.implications}"


class VerifyOutput(BaseModel):
    """Output from Verify tasks.

    Used in: tasks/verify.py, orchestrator.py
    """

    overall_result: Literal["PASS", "FAIL"] = Field(description="Overall verification result")
    checks_performed: list[str] = Field(description="List of checks that were performed")
    passed_checks: list[str] = Field(description="Checks that passed")
    failed_checks: list[str] = Field(description="Checks that failed with details")
    summary: str = Field(description="Summary of verification results")

    def format_as_document(self) -> str:
        sections = [
            f"## Overall Result: {self.overall_result}",
            f"\n{self.summary}",
            "\n## Checks Performed",
            "\n".join(f"- {c}" for c in self.checks_performed),
        ]
        if self.passed_checks:
            sections.append("\n## Passed")
            sections.append("\n".join(f"- {c}" for c in self.passed_checks))
        if self.failed_checks:
            sections.append("\n## Failed")
            sections.append("\n".join(f"- {c}" for c in self.failed_checks))
        return "\n".join(sections)
