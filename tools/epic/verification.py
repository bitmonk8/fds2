"""Verification configuration for project build/lint/test commands.

Allows epic to work with different project build systems by making
verification commands configurable rather than hardcoded.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Verification:
    """A single verification step (build, lint, or test)."""

    name: str  # e.g., "Build", "Lint", "Test"
    command: list[str]  # e.g., ["python", "please.py", "build"]
    timeout: int  # Timeout in seconds


@dataclass
class VerificationConfig:
    """Configuration for project verification.

    Contains ordered list of verification steps to run after implementation.
    The order matters: typically Build -> Lint -> Test.
    """

    steps: list[Verification]

    def get(self, name: str) -> Verification | None:
        """Get verification step by name (case-insensitive).

        Args:
            name: Step name to find (e.g., "Build", "Lint", "Test")

        Returns:
            Verification step if found, None otherwise.
        """
        name_lower = name.lower()
        for step in self.steps:
            if step.name.lower() == name_lower:
                return step
        return None

    def get_command_tuples(self) -> set[tuple[str, ...]]:
        """Get all verification commands as tuples for rejection matching.

        Returns:
            Set of command tuples, e.g., {("python", "please.py", "build"), ...}
        """
        return {tuple(step.command) for step in self.steps}
