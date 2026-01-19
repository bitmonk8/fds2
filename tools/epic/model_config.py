"""Model configuration for Claude Agent SDK sessions.

Maps shorthand model names to full version strings for forward compatibility.
Update these strings when new Claude models are released.
"""

# Model family to full version string mapping
# These should be updated when newer models become available
MODEL_MAP = {
    "opus": "claude-opus-4-5-20251101",       # Opus 4.5 - highest reasoning, complex synthesis
    "sonnet": "claude-sonnet-4-5-20250929",   # Sonnet 4.5 - balanced performance, strong coding
    "haiku": "claude-3-5-haiku-20241022",     # Haiku 3.5 - fastest, lowest cost for simple tasks
}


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
