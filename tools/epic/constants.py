"""Constants shared across epic modules."""

from typing import Any

# Convergence control limits
MAX_VERIFICATION_ATTEMPTS = 10
MAX_REPLAN_PER_EPIC = 50
OSCILLATION_WINDOW = 3


# JSON schema for structured verification responses
VERIFICATION_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": ["VERIFIED", "FAILED"],
            "description": "Whether verification passed or failed",
        },
        "reason": {"type": "string", "description": "Explanation for the verdict"},
        "details": {
            "type": "string",
            "description": "Additional details, evidence, or suggestions",
        },
    },
    "required": ["verdict", "reason"],
}


def get_verification_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured verification.

    Returns:
        Dict suitable for passing to agent_factory.create_agent(output_format=...)
    """
    return {"type": "json_schema", "schema": VERIFICATION_RESULT_SCHEMA}


def parse_verification_result(result: dict[str, Any]) -> tuple[bool, str]:
    """Parse structured verification result.

    Args:
        result: Parsed JSON from structured output

    Returns:
        Tuple of (success, reason/error_message)
    """
    verdict = result.get("verdict", "").upper()
    reason = result.get("reason", "No reason provided")
    details = result.get("details", "")

    success = verdict == "VERIFIED"

    if success:
        return True, reason
    else:
        # Combine reason and details for rejection message
        if details:
            return False, f"{reason}\n{details}"
        return False, reason


# Implementation result schema
IMPLEMENTATION_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "discoveries": {
            "type": ["string", "null"],
            "description": "Unexpected findings during implementation, or null if none",
        },
        "implementation_summary": {
            "type": "string",
            "description": "Summary of what was implemented",
        },
    },
    "required": ["implementation_summary"],
}


def get_implementation_result_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured implementation results."""
    return {"type": "json_schema", "schema": IMPLEMENTATION_RESULT_SCHEMA}


def parse_implementation_result(result: dict[str, Any]) -> tuple[str | None, str]:
    """Parse structured implementation result.

    Returns:
        Tuple of (discoveries, implementation_summary)
    """
    discoveries = result.get("discoveries")
    summary = result.get("implementation_summary", "")
    return discoveries, summary


# Commit message schema
COMMIT_MESSAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "commit_message": {
            "type": "string",
            "description": "Git commit message in conventional format",
        },
    },
    "required": ["commit_message"],
}


def get_commit_message_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured commit messages."""
    return {"type": "json_schema", "schema": COMMIT_MESSAGE_SCHEMA}


def parse_commit_message_result(result: dict[str, Any]) -> str:
    """Parse structured commit message result."""
    return result.get("commit_message", "")


# Branch name schema
BRANCH_NAME_SCHEMA = {
    "type": "object",
    "properties": {
        "branch": {
            "type": "string",
            "description": "Branch name in format epic/<slug>",
        },
    },
    "required": ["branch"],
}


def get_branch_name_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured branch names."""
    return {"type": "json_schema", "schema": BRANCH_NAME_SCHEMA}


def parse_branch_name_result(result: dict[str, Any]) -> str | None:
    """Parse structured branch name result.

    Returns:
        Branch name if valid format, None otherwise
    """
    branch = result.get("branch", "")
    if branch.startswith("epic/"):
        return branch.lower()
    return None


# Conversation state schema (interactive capture)
CONVERSATION_STATE_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {
            "type": ["string", "null"],
            "description": "Question for the user, null if ready to finalize",
        },
        "ready_to_finalize": {
            "type": "boolean",
            "description": "True when ready to generate document",
        },
    },
    "required": ["ready_to_finalize"],
}


def get_conversation_state_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured conversation state."""
    return {"type": "json_schema", "schema": CONVERSATION_STATE_SCHEMA}


def parse_conversation_state(result: dict[str, Any]) -> tuple[str | None, bool]:
    """Parse structured conversation state result.

    Returns:
        Tuple of (message, ready_to_finalize)
    """
    message = result.get("message")
    ready = result.get("ready_to_finalize", False)
    return message, ready


# Document generation schema
DOCUMENT_GENERATION_SCHEMA = {
    "type": "object",
    "properties": {
        "filename": {
            "type": "string",
            "description": "Filename in format epic_<slug>_requirements.md",
        },
        "content": {
            "type": "string",
            "description": "Full markdown document content",
        },
    },
    "required": ["filename", "content"],
}


def get_document_generation_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured document generation."""
    return {"type": "json_schema", "schema": DOCUMENT_GENERATION_SCHEMA}


def parse_document_generation(result: dict[str, Any]) -> tuple[str, str]:
    """Parse structured document generation result.

    Returns:
        Tuple of (filename, content)
    """
    filename = result.get("filename", "")
    content = result.get("content", "")
    return filename, content


# Problem summary schema (for TUI display)
PROBLEM_SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {
            "type": "string",
            "description": "Short headline summary of the problem (max 60 chars)",
        },
    },
    "required": ["summary"],
}


def get_problem_summary_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured problem summary."""
    return {"type": "json_schema", "schema": PROBLEM_SUMMARY_SCHEMA}


def parse_problem_summary(result: dict[str, Any]) -> str:
    """Parse structured problem summary result."""
    return result.get("summary", "")


# Discovery output schema (for Explore and Research tasks)
FINDINGS_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {
            "type": "string",
            "description": "1-2 sentence summary of key findings",
        },
        "details": {
            "type": "string",
            "description": "Structured findings from investigation or research",
        },
        "implications": {
            "type": "string",
            "description": "How these findings affect the plan or implementation",
        },
    },
    "required": ["summary", "details", "implications"],
}


def get_findings_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured findings."""
    return {"type": "json_schema", "schema": FINDINGS_OUTPUT_SCHEMA}


def format_findings_as_document(result: dict[str, Any]) -> str:
    """Format structured findings into markdown document content.

    Args:
        result: Parsed JSON from structured output

    Returns:
        Markdown document content
    """
    summary = result.get("summary", "")
    details = result.get("details", "")
    implications = result.get("implications", "")

    parts = [
        f"## Summary\n{summary}",
        f"\n## Details\n{details}",
        f"\n## Implications\n{implications}",
    ]

    return "\n".join(parts)


# Design output schema (for Design tasks)
DESIGN_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "approach": {
            "type": "string",
            "description": "High-level approach and strategy",
        },
        "rationale": {
            "type": "string",
            "description": "Why this approach was chosen, alternatives considered, trade-offs",
        },
        "tasks": {
            "type": "string",
            "description": "Implementation tasks this design requires (if applicable)",
        },
        "risks": {
            "type": "string",
            "description": "Potential risks or concerns",
        },
    },
    "required": ["approach", "rationale"],
}


def get_design_output_format() -> dict[str, Any]:
    """Get the output_format configuration for structured design."""
    return {"type": "json_schema", "schema": DESIGN_OUTPUT_SCHEMA}


def format_design_as_document(result: dict[str, Any]) -> str:
    """Format structured design into markdown document content.

    Args:
        result: Parsed JSON from structured output

    Returns:
        Markdown document content
    """
    approach = result.get("approach", "")
    rationale = result.get("rationale", "")
    tasks = result.get("tasks", "")
    risks = result.get("risks", "")

    parts = [f"## Approach\n{approach}", f"\n## Rationale\n{rationale}"]

    if tasks:
        parts.append(f"\n## Tasks\n{tasks}")

    if risks:
        parts.append(f"\n## Risks\n{risks}")

    return "\n".join(parts)
