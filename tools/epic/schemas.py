"""Pydantic models for structured LLM output.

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
    """Result of task verification (discovery, implementation, plan)."""

    verdict: Literal["VERIFIED", "FAILED"] = Field(
        description="Whether verification passed or failed"
    )
    reason: str = Field(description="Explanation for the verdict")
    details: str | None = Field(default=None, description="Additional details")

    def is_success(self) -> bool:
        return self.verdict == "VERIFIED"

    def get_message(self) -> str:
        return f"{self.reason}\n{self.details}" if self.details else self.reason


class ImplementationResult(BaseModel):
    """Result of implementation execution."""

    implementation_summary: str = Field(description="Summary of what was implemented")
    discoveries: str | None = Field(default=None, description="Unexpected findings")


class CommitMessage(BaseModel):
    """Generated git commit message."""

    commit_message: str = Field(description="Git commit message in conventional format")


class BranchName(BaseModel):
    """Suggested branch name for an epic."""

    branch: str = Field(description="Branch name in format epic/<slug>")

    def get_normalized(self) -> str | None:
        return self.branch.lower() if self.branch.startswith("epic/") else None


class ConversationState(BaseModel):
    """State of interactive requirements capture conversation."""

    ready_to_finalize: bool = Field(description="True when ready to generate document")
    message: str | None = Field(default=None, description="Question for the user")


class DocumentGeneration(BaseModel):
    """Generated requirements document."""

    filename: str = Field(description="Filename in format epic_<slug>_requirements.md")
    content: str = Field(description="Full markdown document content")


class ProblemSummary(BaseModel):
    """Short headline summary for TUI display."""

    summary: str = Field(description="Short headline summary (max 60 chars)")


class FindingsOutput(BaseModel):
    """Output from Explore and Research tasks."""

    summary: str = Field(description="1-2 sentence summary of key findings")
    details: str = Field(description="Structured findings from investigation")
    implications: str = Field(description="How findings affect plan or implementation")

    def format_as_document(self) -> str:
        return f"## Summary\n{self.summary}\n\n## Details\n{self.details}\n\n## Implications\n{self.implications}"


class DesignOutput(BaseModel):
    """Output from Design tasks."""

    approach: str = Field(description="High-level approach and strategy")
    rationale: str = Field(description="Why this approach was chosen")
    risks: str | None = Field(default=None, description="Potential risks")

    def format_as_document(self) -> str:
        parts = [f"## Approach\n{self.approach}", f"\n## Rationale\n{self.rationale}"]
        if self.risks:
            parts.append(f"\n## Risks\n{self.risks}")
        return "\n".join(parts)


class SemanticValidationResult(BaseModel):
    """Result of requirements document semantic validation."""

    valid: bool = Field(description="True if valid requirements document")
    reason: str = Field(description="Brief explanation of the validation result")


class VerifyOutput(BaseModel):
    """Output from Verify tasks."""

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


class PlannedTask(BaseModel):
    """A task in the planned task tree."""

    name: str = Field(description="Folder-safe task identifier")
    type: Literal["GROUP", "EXPLORE", "RESEARCH", "DESIGN", "IMPLEMENTATION", "PLAN", "VERIFY"] = (
        Field(description="Task type")
    )
    description: str = Field(description="What the task does")
    verification_criteria: list[str] = Field(default_factory=list)
    children: list[PlannedTask] = Field(default_factory=list)


class PlannerOutput(BaseModel):
    """Output from planner agent."""

    assessment: str = Field(description="Assessment of the scope task")
    scope: str = Field(description="Scope of planning")
    planned_children: list[PlannedTask] = Field(description="Tasks to create")
    rationale: str = Field(description="Why this plan was chosen")


class AnalysisResult(BaseModel):
    """Result of implementation analysis phase."""

    files_to_modify: list[str] = Field(description="Exact file paths to create/modify")
    changes: list[str] = Field(description="Specific changes for each file")
    order_of_operations: list[str] = Field(description="Ordered implementation steps")
    edge_cases: list[str] = Field(description="Edge cases to handle")
    requirement_mapping: str = Field(description="How each requirement is satisfied")
    scope_findings: str | None = Field(default=None, description="Granularity violations found")

    def format_as_document(self) -> str:
        sections = [
            "## Files to Modify",
            "\n".join(f"- {f}" for f in self.files_to_modify),
            "\n## Changes",
            "\n".join(f"- {c}" for c in self.changes),
            "\n## Order of Operations",
            "\n".join(f"{i + 1}. {step}" for i, step in enumerate(self.order_of_operations)),
            "\n## Edge Cases",
            "\n".join(f"- {e}" for e in self.edge_cases),
            "\n## Requirement Mapping",
            self.requirement_mapping,
        ]
        if self.scope_findings:
            sections.extend(["\n## Scope Findings", self.scope_findings])
        return "\n".join(sections)


class FixResult(BaseModel):
    """Result of fix operation."""

    files_modified: list[str] = Field(description="Files that were changed")
    issues_addressed: list[str] = Field(description="Which verification failures were fixed")
    changes_made: list[str] = Field(description="Summary of each change")
    confidence: Literal["high", "medium", "low"] = Field(
        description="Confidence that fixes resolve the issues"
    )


class ResearchVerificationResult(BaseModel):
    """Verification result for research tasks with review notes.

    Research verification can identify contradictions between findings and
    requirements. These are NOT failures - they are valuable metadata for
    the planner to react appropriately.
    """

    status: Literal["pass", "insufficient", "has_review_notes"] = Field(
        description="pass=good, insufficient=failed, has_review_notes=good with caveats"
    )
    review_notes: list[str] = Field(
        default_factory=list,
        description="Contradictions, caveats, or concerns found during verification",
    )
    message: str | None = Field(default=None, description="Explanation for insufficient status")

    def is_success(self) -> bool:
        """Check if verification passed (pass or has_review_notes are both success)."""
        return self.status in ("pass", "has_review_notes")

    def get_message(self) -> str | None:
        """Get error message for insufficient status."""
        return self.message


class GranularityIssue(BaseModel):
    """A single granularity issue found in a task."""

    task_name: str = Field(description="Name of the task with the issue")
    issue_type: Literal["batched_changes", "broad_scope", "splittable"] = Field(
        description="Type of granularity issue"
    )
    description: str = Field(description="What the issue is")
    suggestion: str = Field(description="How to fix it")


class GranularityCheckResult(BaseModel):
    """Result of plan granularity check.

    This check focuses specifically on task decomposition quality,
    ensuring IMPLEMENTATION tasks are atomic and not batched.
    """

    verdict: Literal["PASS", "FAIL"] = Field(
        description="PASS if granularity is acceptable, FAIL if tasks need splitting"
    )
    issues: list[GranularityIssue] = Field(
        default_factory=list, description="List of granularity issues found"
    )
    summary: str = Field(description="Overall assessment of plan granularity")

    def is_success(self) -> bool:
        return self.verdict == "PASS"

    def get_message(self) -> str:
        if not self.issues:
            return self.summary
        issue_details = "\n".join(
            f"- {i.task_name}: {i.description} -> {i.suggestion}" for i in self.issues
        )
        return f"{self.summary}\n\nIssues:\n{issue_details}"
