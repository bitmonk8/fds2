"""Constants shared across epic modules."""

from typing import Any

# Convergence control limits
MAX_VERIFICATION_ATTEMPTS = 10
MAX_REPLAN_PER_EPIC = 50
OSCILLATION_WINDOW = 3
SIMILARITY_THRESHOLD = 0.9


# JSON schema for structured verification responses
VERIFICATION_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": ["VERIFIED", "FAILED"],
            "description": "Whether verification passed or failed"
        },
        "reason": {
            "type": "string",
            "description": "Explanation for the verdict"
        },
        "details": {
            "type": "string",
            "description": "Additional details, evidence, or suggestions"
        }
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


# Legacy function for backward compatibility with text-based responses
def is_verification_success(response: str) -> bool:
    """Check if text response indicates successful verification.

    DEPRECATED: Use structured verification with parse_verification_result() instead.

    Args:
        response: LLM response text

    Returns:
        True if VERIFIED appears in response (case-insensitive)
    """
    return "VERIFIED" in response.upper()
