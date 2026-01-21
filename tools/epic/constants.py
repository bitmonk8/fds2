"""Constants shared across epic modules."""

# Verification keyword used to detect successful verification in LLM responses
# Unified single keyword simplifies prompt management
VERIFICATION_SUCCESS_KEYWORD = "VERIFIED"

# Convergence control limits
MAX_VERIFICATION_ATTEMPTS = 10
MAX_REPLAN_PER_EPIC = 50
OSCILLATION_WINDOW = 3
SIMILARITY_THRESHOLD = 0.9


def is_verification_success(response: str) -> bool:
    """Check if response indicates successful verification.

    Args:
        response: LLM response text

    Returns:
        True if VERIFIED keyword is found in response
    """
    return VERIFICATION_SUCCESS_KEYWORD in response.upper()
