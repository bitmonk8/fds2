"""Model configuration for Claude Agent SDK sessions.

Maps shorthand model names to full version strings for forward compatibility.
Update these strings when new Claude models are released.

This is the single source of truth for model identification.
"""

# Model family to full version string mapping
# These should be updated when newer models become available
MODEL_MAP: dict[str, str] = {
    "opus": "claude-opus-4-5-20251101",       # Opus 4.5 - highest reasoning, complex synthesis
    "sonnet": "claude-sonnet-4-5-20250929",   # Sonnet 4.5 - balanced performance, strong coding
    "haiku": "claude-3-5-haiku-20241022",     # Haiku 3.5 - fastest, lowest cost for simple tasks
}

# Reverse mapping: full model ID -> family name
# Built from MODEL_MAP to ensure consistency
MODEL_ID_TO_FAMILY: dict[str, str] = {v: k for k, v in MODEL_MAP.items()}


def resolve_model(shorthand: str) -> str:
    """
    Resolve a model shorthand to its full version string.

    Args:
        shorthand: One of "opus", "sonnet", "haiku"

    Returns:
        Full model version string

    Raises:
        ValueError: If shorthand is not recognized
    """
    if shorthand not in MODEL_MAP:
        valid = ", ".join(MODEL_MAP.keys())
        raise ValueError(f"Invalid model shorthand '{shorthand}'. Valid options: {valid}")
    return MODEL_MAP[shorthand]


def get_model_family(model_id: str) -> str:
    """
    Get the model family name from a full model ID.

    Uses exact match against known model IDs, with substring fallback
    for unknown models.

    Args:
        model_id: Full model ID (e.g., "claude-opus-4-5-20251101")

    Returns:
        Family name: "opus", "sonnet", or "haiku"
    """
    # Exact match
    if model_id in MODEL_ID_TO_FAMILY:
        return MODEL_ID_TO_FAMILY[model_id]

    # Substring fallback for unknown model versions
    model_lower = model_id.lower()
    if "haiku" in model_lower:
        return "haiku"
    elif "opus" in model_lower:
        return "opus"
    else:
        return "sonnet"  # Default to sonnet for unknown models
