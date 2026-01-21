"""Constants shared across epic modules."""

# Verification keywords used to detect successful verification in LLM responses
VERIFICATION_SUCCESS_KEYWORDS = frozenset({
    "VERIFIED",
    "PLAN_VERIFIED",
    "FINDINGS_VERIFIED",
    "DESIGN_VERIFIED",
    "IMPLEMENTATION_VERIFIED",
})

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
        True if any verification success keyword is found
    """
    response_upper = response.upper()
    return any(keyword in response_upper for keyword in VERIFICATION_SUCCESS_KEYWORDS)
