"""Tests for calc module."""

import sys
from pathlib import Path

# Add project root to path so "from src.calc import ..." works
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.calc import add


def test_add_positive():
    """Test adding positive numbers."""
    assert add(2, 3) == 5


def test_add_negative():
    """Test adding negative numbers."""
    assert add(-1, -2) == -3


def test_add_zero():
    """Test adding zero."""
    assert add(0, 5) == 5
