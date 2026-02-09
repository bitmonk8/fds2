"""pytest configuration for simple_project fixture."""

import sys
from pathlib import Path

# Add project root to sys.path so "from src.calc import ..." works
project_root = Path(__file__).parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))
