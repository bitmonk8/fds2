"""Tests for calc module."""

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
