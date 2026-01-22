"""Tests for task name validation."""

from __future__ import annotations

import pytest

from epic.validation import validate_sibling_names_unique, validate_task_name


class TestValidateTaskName:
    """Tests for validate_task_name function."""

    def test_valid_simple_name(self) -> None:
        """Simple valid names pass validation."""
        valid, error = validate_task_name("explore-codebase")
        assert valid is True
        assert error is None

    def test_valid_with_numbers(self) -> None:
        """Names with numbers pass validation."""
        valid, error = validate_task_name("task-v2")
        assert valid is True
        assert error is None

    def test_valid_minimum_length(self) -> None:
        """Names at minimum length (3 chars) pass validation."""
        valid, error = validate_task_name("abc")
        assert valid is True
        assert error is None

    def test_valid_maximum_length(self) -> None:
        """Names at maximum length (80 chars) pass validation."""
        name = "a" + "b" * 78 + "c"  # 80 chars
        valid, error = validate_task_name(name)
        assert valid is True
        assert error is None

    def test_invalid_empty(self) -> None:
        """Empty name fails validation."""
        valid, error = validate_task_name("")
        assert valid is False
        assert error == "name is empty"

    def test_invalid_too_short(self) -> None:
        """Names shorter than 3 chars fail validation."""
        valid, error = validate_task_name("ab")
        assert valid is False
        assert "at least 3 characters" in error  # type: ignore[operator]

    def test_invalid_too_long(self) -> None:
        """Names longer than 80 chars fail validation."""
        name = "a" * 81
        valid, error = validate_task_name(name)
        assert valid is False
        assert "at most 80 characters" in error  # type: ignore[operator]

    def test_invalid_uppercase(self) -> None:
        """Uppercase letters fail validation."""
        valid, error = validate_task_name("Explore-Codebase")
        assert valid is False
        assert "lowercase" in error  # type: ignore[operator]

    def test_invalid_starts_with_number(self) -> None:
        """Names starting with number fail validation."""
        valid, error = validate_task_name("1-task")
        assert valid is False
        assert "start with" in error  # type: ignore[operator]

    def test_invalid_starts_with_hyphen(self) -> None:
        """Names starting with hyphen fail validation."""
        valid, error = validate_task_name("-task-name")
        assert valid is False
        assert "start with" in error  # type: ignore[operator]

    def test_invalid_ends_with_hyphen(self) -> None:
        """Names ending with hyphen fail validation."""
        valid, error = validate_task_name("task-name-")
        assert valid is False
        assert "end with" in error  # type: ignore[operator]

    def test_invalid_consecutive_hyphens(self) -> None:
        """Names with consecutive hyphens fail validation."""
        valid, error = validate_task_name("task--name")
        assert valid is False
        assert "consecutive hyphens" in error  # type: ignore[operator]

    def test_invalid_spaces(self) -> None:
        """Names with spaces fail validation."""
        valid, _error = validate_task_name("task name")
        assert valid is False

    def test_invalid_underscores(self) -> None:
        """Names with underscores fail validation."""
        valid, _error = validate_task_name("task_name")
        assert valid is False

    def test_invalid_special_chars(self) -> None:
        """Names with special characters fail validation."""
        valid, _error = validate_task_name("task@name")
        assert valid is False

    @pytest.mark.parametrize(
        "reserved_name",
        ["con", "prn", "aux", "nul", "com1", "com9", "lpt1", "lpt9"],
    )
    def test_invalid_windows_reserved_names(self, reserved_name: str) -> None:
        """Windows reserved names fail validation."""
        valid, error = validate_task_name(reserved_name)
        assert valid is False
        assert "reserved" in error  # type: ignore[operator]


class TestValidateSiblingNamesUnique:
    """Tests for validate_sibling_names_unique function."""

    def test_unique_names_pass(self) -> None:
        """Unique sibling names pass validation."""
        valid, error = validate_sibling_names_unique(["task-a", "task-b", "task-c"])
        assert valid is True
        assert error is None

    def test_duplicate_names_fail(self) -> None:
        """Duplicate sibling names fail validation."""
        valid, error = validate_sibling_names_unique(["task-a", "task-b", "task-a"])
        assert valid is False
        assert "duplicate" in error  # type: ignore[operator]

    def test_new_name_collision(self) -> None:
        """New name colliding with existing fails validation."""
        valid, error = validate_sibling_names_unique(["task-a", "task-b"], new_name="task-a")
        assert valid is False
        assert "already exists" in error  # type: ignore[operator]

    def test_new_name_unique(self) -> None:
        """New unique name passes validation."""
        valid, error = validate_sibling_names_unique(["task-a", "task-b"], new_name="task-c")
        assert valid is True
        assert error is None

    def test_empty_list(self) -> None:
        """Empty list passes validation."""
        valid, error = validate_sibling_names_unique([])
        assert valid is True
        assert error is None
