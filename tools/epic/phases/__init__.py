"""Phase modules for epic orchestration."""

from .setup import run_setup
from .requirements import run_requirements
from .research import run_research
from .magnitude import run_magnitude
from .decompose import run_decompose
from .execute import run_execute

__all__ = [
    "run_setup",
    "run_requirements",
    "run_research",
    "run_magnitude",
    "run_decompose",
    "run_execute",
]
