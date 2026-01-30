"""Pydantic models for structured LLM output.

Only contains schemas used across multiple modules. Single-use schemas
are co-located with their usage (e.g., in interactive.py, setup.py, tasks/*.py).

All LLM queries use these models via query() with output_format.
The SDK handles JSON formatting - prompts should NOT include format instructions.

Usage:
    from epic.schemas import FindingsOutput, get_output_format

    result = await query(
        config_factory,
        prompt,
        model="sonnet",
        output_format=get_output_format(FindingsOutput),
    )

    findings = FindingsOutput.model_validate(result)
    content = findings.format_as_document()
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


def get_output_format(model: type[BaseModel]) -> dict:
    """Convert Pydantic model to SDK output_format configuration."""
    return {"type": "json_schema", "schema": model.model_json_schema()}


def schema_to_prose(output_format: dict[str, object]) -> str:
    """Convert output_format to human-readable field descriptions.

    Used in two-query mode to tell the primary model what information
    its prose response must cover, so the extraction model can find it.
    """
    schema = output_format["schema"]
    assert isinstance(schema, dict)
    properties: dict[str, object] = schema.get("properties", {})  # type: ignore[assignment]
    required: list[str] = schema.get("required", [])  # type: ignore[assignment]
    defs: dict[str, object] = schema.get("$defs", {})  # type: ignore[assignment]

    lines: list[str] = []
    for name, prop in properties.items():
        assert isinstance(prop, dict)
        desc = prop.get("description", "")
        type_str = _describe_type(prop, name in required, defs)
        lines.append(f"- {name}: {desc} ({type_str})")

    header = (
        "IMPORTANT: Your ENTIRE response must be structured as labeled fields.\n"
        "Use the exact format '**field_name:** value' for each field.\n"
        "Do NOT write any content before the labeled fields — put everything inside them:"
    )
    return header + "\n" + "\n".join(lines)


def _describe_type(prop: dict[str, object], is_required: bool, defs: dict[str, object]) -> str:
    """Convert a JSON schema property to a short human-readable type string."""
    optional_suffix = "" if is_required else ", optional"

    # anyOf with null = optional type
    any_of = prop.get("anyOf")
    if isinstance(any_of, list):
        non_null = [s for s in any_of if not (isinstance(s, dict) and s.get("type") == "null")]
        if len(non_null) == 1 and isinstance(non_null[0], dict):
            inner = _describe_scalar(non_null[0], defs)
            return f"{inner}, optional"
        return f"value{optional_suffix}"

    # enum / Literal
    enum = prop.get("enum")
    if isinstance(enum, list):
        return "one of: " + ", ".join(str(v) for v in enum) + optional_suffix

    # array
    if prop.get("type") == "array":
        items = prop.get("items", {})
        assert isinstance(items, dict)
        inner = _describe_scalar(items, defs)
        return f"list of {inner}{optional_suffix}"

    # scalar
    base = _describe_scalar(prop, defs)
    return f"{base}{optional_suffix}"


def _describe_scalar(prop: dict[str, object], defs: dict[str, object]) -> str:
    """Describe a single scalar type."""
    # $ref to a defined model
    ref = prop.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        return ref.split("/")[-1] + " object"

    type_map = {"string": "text", "boolean": "boolean", "integer": "integer", "number": "number"}
    t = prop.get("type", "")
    assert isinstance(t, str)
    return type_map.get(t, "value")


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
