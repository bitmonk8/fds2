"""Validation functions for epic task data."""

from __future__ import annotations

import re

# Windows reserved names (case-insensitive on Windows)
WINDOWS_RESERVED_NAMES = (
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)


def validate_task_name(name: str) -> tuple[bool, str | None]:
    """Validate task name is a cross-platform safe folder name.

    Requirements:
    - Lowercase letters, digits, and hyphens only (a-z, 0-9, -)
    - Must start with a letter
    - Must end with a letter or digit
    - No consecutive hyphens (--)
    - 3-80 characters
    - Cannot be Windows reserved names (con, prn, aux, nul, com1-9, lpt1-9)

    Args:
        name: The task name to validate

    Returns:
        Tuple of (is_valid, error_message). error_message is None if valid.
    """
    if not name:
        return False, "name is empty"

    if len(name) < 3:
        return False, f"name must be at least 3 characters, got {len(name)}"

    if len(name) > 80:
        return False, f"name must be at most 80 characters, got {len(name)}"

    # Must be lowercase alphanumeric with hyphens, start with letter, end with letter/digit
    if not re.match(r"^[a-z][a-z0-9-]*[a-z0-9]$", name):
        if not name[0].isalpha() or not name[0].islower():
            return False, "name must start with a lowercase letter"
        if not ((name[-1].isalnum() and name[-1].islower()) or name[-1].isdigit()):
            return False, "name must end with a lowercase letter or digit"
        # Check for invalid characters
        invalid_chars = set(re.sub(r"[a-z0-9-]", "", name))
        if invalid_chars:
            return False, f"name contains invalid characters: {invalid_chars}"
        return False, "name must be lowercase alphanumeric with hyphens"

    if "--" in name:
        return False, "name cannot contain consecutive hyphens"

    # Check Windows reserved names (case-insensitive check using .lower())
    if name.lower() in WINDOWS_RESERVED_NAMES:
        return False, f"name cannot be Windows reserved word: {name}"

    return True, None


def validate_sibling_names_unique(
    sibling_names: list[str], new_name: str | None = None
) -> tuple[bool, str | None]:
    """Validate sibling task names are unique.

    Args:
        sibling_names: List of existing sibling names
        new_name: Optional new name being added (checked against siblings)

    Returns:
        Tuple of (is_valid, error_message). error_message is None if valid.
    """
    seen: set[str] = set()

    for name in sibling_names:
        if name in seen:
            return False, f"duplicate sibling name: {name}"
        seen.add(name)

    if new_name is not None and new_name in seen:
        return False, f"name already exists among siblings: {new_name}"

    return True, None


# Custom name mappings for specific trigger reasons
_PLAN_NAME_OVERRIDES = {
    "task failure": "failure-recovery-planning",
}


def generate_plan_name(trigger_reason: str, existing_names: set[str]) -> str:
    """Generate a unique PLAN task name from a trigger reason.

    Converts the trigger reason to a valid task name format:
    - Prefixed with "plan-" (unless overridden)
    - Spaces replaced with hyphens
    - Lowercased
    - Counter appended if name already exists

    Args:
        trigger_reason: Human-readable reason (e.g., "implementation findings")
        existing_names: Set of existing sibling task names

    Returns:
        A unique, valid plan name (e.g., "plan-implementation-findings")
    """
    # Check for custom name override
    if trigger_reason in _PLAN_NAME_OVERRIDES:
        base_name = _PLAN_NAME_OVERRIDES[trigger_reason]
    else:
        base_name = "plan-" + trigger_reason.replace(" ", "-").lower()

    # Ensure uniqueness by appending counter if needed
    plan_name = base_name
    counter = 2
    while plan_name in existing_names:
        plan_name = f"{base_name}-{counter}"
        counter += 1

    return plan_name
