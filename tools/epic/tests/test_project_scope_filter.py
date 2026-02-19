"""Tests for _build_project_scope_filter (project-scoped path enforcement)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

from epic.agent import PermissionResultAllowModified
from epic.agent.agent import _build_tool_filter_hooks, _compose_filters
from epic.services.research import _build_project_scope_filter


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    """A temporary directory acting as project root."""
    return tmp_path


@pytest.fixture
def scope_filter(project_root: Path) -> Any:
    """Build a project scope filter for the temp project root."""
    return _build_project_scope_filter(project_root)


def _root_str(project_root: Path) -> str:
    return str(project_root.resolve())


# --- Non-file tools (passthrough) ---


class TestNonFileTools:
    @pytest.mark.asyncio
    async def test_task_tool_allowed(self, scope_filter: Any) -> None:
        result = await scope_filter("Task", {"prompt": "hello"}, None)
        assert isinstance(result, PermissionResultAllow)

    @pytest.mark.asyncio
    async def test_bash_tool_allowed(self, scope_filter: Any) -> None:
        result = await scope_filter("Bash", {"command": "ls"}, None)
        assert isinstance(result, PermissionResultAllow)


# --- Empty path ---


class TestEmptyPath:
    @pytest.mark.asyncio
    async def test_read_empty_file_path(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Read", {"file_path": ""}, None)
        assert isinstance(result, PermissionResultAllowModified)
        assert result.updated_input["file_path"] == _root_str(project_root)

    @pytest.mark.asyncio
    async def test_grep_empty_path(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Grep", {"path": "", "pattern": "foo"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        assert result.updated_input["path"] == _root_str(project_root)

    @pytest.mark.asyncio
    async def test_grep_missing_path_key(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Grep", {"pattern": "foo"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        assert result.updated_input["path"] == _root_str(project_root)


# --- Relative paths ---


class TestRelativePath:
    @pytest.mark.asyncio
    async def test_read_relative(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Read", {"file_path": "src/foo.py"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        expected = str((project_root / "src" / "foo.py").resolve())
        assert result.updated_input["file_path"] == expected

    @pytest.mark.asyncio
    async def test_grep_relative(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Grep", {"path": "src", "pattern": "bar"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        expected = str((project_root / "src").resolve())
        assert result.updated_input["path"] == expected

    @pytest.mark.asyncio
    async def test_glob_relative(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Glob", {"path": "tests", "pattern": "*.py"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        expected = str((project_root / "tests").resolve())
        assert result.updated_input["path"] == expected

    @pytest.mark.asyncio
    async def test_preserves_other_params(self, scope_filter: Any) -> None:
        """Non-path parameters survive the rewrite."""
        result = await scope_filter(
            "Grep", {"path": "src", "pattern": "hello", "glob": "*.py"}, None
        )
        assert isinstance(result, PermissionResultAllowModified)
        assert result.updated_input["pattern"] == "hello"
        assert result.updated_input["glob"] == "*.py"


# --- Root-relative paths (leading slash, non-absolute on Windows) ---


class TestRootRelativePath:
    @pytest.mark.asyncio
    async def test_leading_slash(self, scope_filter: Any, project_root: Path) -> None:
        """'/src/foo.py' — on Windows this is not absolute (no drive letter)."""
        result = await scope_filter("Read", {"file_path": "/src/foo.py"}, None)
        if not Path("/src/foo.py").is_absolute():
            # Windows: treated as relative, resolved against project root
            assert isinstance(result, PermissionResultAllowModified)
            expected = str((project_root / "src" / "foo.py").resolve())
            assert result.updated_input["file_path"] == expected
        else:
            # Unix: absolute path outside project → denied
            assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_bare_slash(self, scope_filter: Any, project_root: Path) -> None:
        """'/' alone — on Windows not absolute, resolves to project root."""
        result = await scope_filter("Grep", {"path": "/", "pattern": "x"}, None)
        if not Path("/").is_absolute():
            # Windows: stripped to empty → resolves to project root
            assert isinstance(result, PermissionResultAllowModified)
            assert result.updated_input["path"] == _root_str(project_root)
        else:
            # Unix: absolute path outside project → denied
            assert isinstance(result, PermissionResultDeny)


# --- Absolute paths within project ---


class TestAbsoluteWithinProject:
    @pytest.mark.asyncio
    async def test_read_absolute_in_project(self, scope_filter: Any, project_root: Path) -> None:
        abs_path = str(project_root / "src" / "main.cpp")
        result = await scope_filter("Read", {"file_path": abs_path}, None)
        assert isinstance(result, PermissionResultAllow)

    @pytest.mark.asyncio
    async def test_grep_absolute_project_root(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Grep", {"path": str(project_root), "pattern": "x"}, None)
        assert isinstance(result, PermissionResultAllow)


# --- Absolute paths outside project ---


class TestAbsoluteOutsideProject:
    @pytest.mark.asyncio
    async def test_read_outside_project(self, scope_filter: Any) -> None:
        outside = "C:\\Windows\\System32\\notepad.exe" if os.name == "nt" else "/usr/bin/env"
        result = await scope_filter("Read", {"file_path": outside}, None)
        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_grep_outside_project(self, scope_filter: Any) -> None:
        outside = "C:\\Windows" if os.name == "nt" else "/usr"
        result = await scope_filter("Grep", {"path": outside, "pattern": "x"}, None)
        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_edit_outside_project(self, scope_filter: Any) -> None:
        outside = "C:\\Windows\\foo.txt" if os.name == "nt" else "/tmp/foo.txt"
        result = await scope_filter(
            "Edit", {"file_path": outside, "old_string": "a", "new_string": "b"}, None
        )
        assert isinstance(result, PermissionResultDeny)


# --- Path key selection ---


class TestPathKeySelection:
    @pytest.mark.asyncio
    async def test_file_path_key_preferred(self, scope_filter: Any, project_root: Path) -> None:
        """When both file_path and path exist, file_path is used (Read/Edit)."""
        result = await scope_filter("Read", {"file_path": "src/a.py", "path": "other"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        assert "file_path" in result.updated_input
        expected = str((project_root / "src" / "a.py").resolve())
        assert result.updated_input["file_path"] == expected

    @pytest.mark.asyncio
    async def test_path_key_when_no_file_path(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter("Glob", {"path": "src", "pattern": "*.h"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        assert "path" in result.updated_input


# --- Write / Edit tools (file_path key, same as Read) ---


class TestWriteAndEdit:
    @pytest.mark.asyncio
    async def test_write_relative(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter(
            "Write", {"file_path": "src/new.py", "content": "x"}, None
        )
        assert isinstance(result, PermissionResultAllowModified)
        expected = str((project_root / "src" / "new.py").resolve())
        assert result.updated_input["file_path"] == expected
        assert result.updated_input["content"] == "x"

    @pytest.mark.asyncio
    async def test_write_leading_slash(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter(
            "Write", {"file_path": "/src/new.py", "content": "x"}, None
        )
        if not Path("/src/new.py").is_absolute():
            assert isinstance(result, PermissionResultAllowModified)
            expected = str((project_root / "src" / "new.py").resolve())
            assert result.updated_input["file_path"] == expected
        else:
            assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_edit_relative(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter(
            "Edit",
            {"file_path": "src/foo.py", "old_string": "a", "new_string": "b"},
            None,
        )
        assert isinstance(result, PermissionResultAllowModified)
        expected = str((project_root / "src" / "foo.py").resolve())
        assert result.updated_input["file_path"] == expected
        assert result.updated_input["old_string"] == "a"

    @pytest.mark.asyncio
    async def test_edit_leading_slash(self, scope_filter: Any, project_root: Path) -> None:
        result = await scope_filter(
            "Edit",
            {"file_path": "/src/foo.py", "old_string": "a", "new_string": "b"},
            None,
        )
        if not Path("/src/foo.py").is_absolute():
            assert isinstance(result, PermissionResultAllowModified)
            expected = str((project_root / "src" / "foo.py").resolve())
            assert result.updated_input["file_path"] == expected
        else:
            assert isinstance(result, PermissionResultDeny)


# --- Grep with leading-slash path ---


class TestGrepLeadingSlash:
    @pytest.mark.asyncio
    async def test_grep_leading_slash_path(
        self, scope_filter: Any, project_root: Path
    ) -> None:
        """/src should resolve to project_root/src on Windows."""
        result = await scope_filter(
            "Grep", {"path": "/src", "pattern": "handle_error", "glob": "*.py"}, None
        )
        if not Path("/src").is_absolute():
            assert isinstance(result, PermissionResultAllowModified)
            expected = str((project_root / "src").resolve())
            assert result.updated_input["path"] == expected
            assert result.updated_input["pattern"] == "handle_error"
            assert result.updated_input["glob"] == "*.py"
        else:
            assert isinstance(result, PermissionResultDeny)


# --- Emitter logging ---


class _MockEmitter:
    """Captures log_message and tool_rejected calls."""

    def __init__(self) -> None:
        self.logs: list[tuple[str, str]] = []
        self.rejections: list[tuple[str, dict[str, Any], str, str]] = []

    def log_message(self, level: str, message: str) -> None:
        self.logs.append((level, message))

    def tool_rejected(
        self, tool_name: str, tool_input: dict[str, Any], reason: str, filter_name: str
    ) -> None:
        self.rejections.append((tool_name, tool_input, reason, filter_name))


class TestEmitterLogging:
    @pytest.fixture
    def emitter(self) -> _MockEmitter:
        return _MockEmitter()

    @pytest.fixture
    def scope_filter_with_emitter(
        self, project_root: Path, emitter: _MockEmitter
    ) -> Any:
        return _build_project_scope_filter(project_root, emitter)  # type: ignore[arg-type]

    @pytest.mark.asyncio
    async def test_relative_path_logs_debug(
        self, scope_filter_with_emitter: Any, emitter: _MockEmitter
    ) -> None:
        await scope_filter_with_emitter("Read", {"file_path": "src/foo.py"}, None)
        assert len(emitter.logs) == 1
        level, msg = emitter.logs[0]
        assert level == "debug"
        assert "src/foo.py" in msg

    @pytest.mark.asyncio
    async def test_leading_slash_logs_debug(
        self, scope_filter_with_emitter: Any, emitter: _MockEmitter
    ) -> None:
        await scope_filter_with_emitter("Read", {"file_path": "/src/foo.py"}, None)
        if not Path("/src/foo.py").is_absolute():
            assert len(emitter.logs) == 1
            level, msg = emitter.logs[0]
            assert level == "debug"
            assert "/src/foo.py" in msg

    @pytest.mark.asyncio
    async def test_empty_path_logs_debug(
        self, scope_filter_with_emitter: Any, emitter: _MockEmitter
    ) -> None:
        await scope_filter_with_emitter("Grep", {"path": "", "pattern": "x"}, None)
        assert len(emitter.logs) == 1
        assert emitter.logs[0][0] == "debug"

    @pytest.mark.asyncio
    async def test_absolute_in_project_no_log(
        self, scope_filter_with_emitter: Any, project_root: Path, emitter: _MockEmitter
    ) -> None:
        p = str(project_root / "src" / "foo.py")
        await scope_filter_with_emitter("Read", {"file_path": p}, None)
        assert len(emitter.logs) == 0

    @pytest.mark.asyncio
    async def test_outside_project_logs_rejection(
        self, scope_filter_with_emitter: Any, emitter: _MockEmitter
    ) -> None:
        outside = "C:\\Windows\\foo.txt" if os.name == "nt" else "/usr/bin/env"
        await scope_filter_with_emitter("Read", {"file_path": outside}, None)
        assert len(emitter.rejections) == 1
        assert emitter.rejections[0][3] == "project_scope"

    @pytest.mark.asyncio
    async def test_non_file_tool_no_log(
        self, scope_filter_with_emitter: Any, emitter: _MockEmitter
    ) -> None:
        await scope_filter_with_emitter("Task", {"prompt": "hi"}, None)
        assert len(emitter.logs) == 0
        assert len(emitter.rejections) == 0


# --- Hook wrapping (_build_tool_filter_hooks) ---


class TestHookWrapping:
    """Test that _build_tool_filter_hooks produces correct JSON for the SDK."""

    @pytest.fixture
    def hook(self, scope_filter: Any) -> Any:
        hooks = _build_tool_filter_hooks(scope_filter)
        assert "PreToolUse" in hooks
        matchers = hooks["PreToolUse"]
        assert len(matchers) == 1
        # HookMatcher has .hooks list; get the first hook callback
        return matchers[0].hooks[0]

    @pytest.mark.asyncio
    async def test_read_leading_slash_produces_updated_input(
        self, hook: Any, project_root: Path
    ) -> None:
        """The exact scenario from the selftest: Read /src/error_handler.py."""
        hook_input = {
            "tool_name": "Read",
            "tool_input": {"file_path": "/src/error_handler.py"},
        }
        result = await hook(hook_input, "tool_123", {"signal": None})
        specific = result["hookSpecificOutput"]
        assert specific["hookEventName"] == "PreToolUse"
        assert specific["permissionDecision"] == "allow"
        if not Path("/src/error_handler.py").is_absolute():
            assert "updatedInput" in specific
            expected = str((project_root / "src" / "error_handler.py").resolve())
            assert specific["updatedInput"]["file_path"] == expected

    @pytest.mark.asyncio
    async def test_grep_relative_produces_updated_input(
        self, hook: Any, project_root: Path
    ) -> None:
        hook_input = {
            "tool_name": "Grep",
            "tool_input": {"path": "src", "pattern": "foo"},
        }
        result = await hook(hook_input, "tool_456", {"signal": None})
        specific = result["hookSpecificOutput"]
        assert specific["permissionDecision"] == "allow"
        assert "updatedInput" in specific
        expected = str((project_root / "src").resolve())
        assert specific["updatedInput"]["path"] == expected
        assert specific["updatedInput"]["pattern"] == "foo"

    @pytest.mark.asyncio
    async def test_outside_project_produces_deny(self, hook: Any) -> None:
        outside = "C:\\Windows\\System32\\foo.py" if os.name == "nt" else "/usr/bin/env"
        hook_input = {
            "tool_name": "Read",
            "tool_input": {"file_path": outside},
        }
        result = await hook(hook_input, "tool_789", {"signal": None})
        specific = result["hookSpecificOutput"]
        assert specific["permissionDecision"] == "deny"
        assert "permissionDecisionReason" in specific

    @pytest.mark.asyncio
    async def test_non_file_tool_produces_allow(self, hook: Any) -> None:
        hook_input = {
            "tool_name": "Task",
            "tool_input": {"prompt": "hello"},
        }
        result = await hook(hook_input, "tool_000", {"signal": None})
        specific = result["hookSpecificOutput"]
        assert specific["permissionDecision"] == "allow"
        assert "updatedInput" not in specific

    @pytest.mark.asyncio
    async def test_absolute_in_project_produces_allow_no_update(
        self, hook: Any, project_root: Path
    ) -> None:
        abs_path = str(project_root / "src" / "main.cpp")
        hook_input = {
            "tool_name": "Read",
            "tool_input": {"file_path": abs_path},
        }
        result = await hook(hook_input, "tool_111", {"signal": None})
        specific = result["hookSpecificOutput"]
        assert specific["permissionDecision"] == "allow"
        assert "updatedInput" not in specific


# --- Filter composition (_compose_filters) ---


class TestFilterComposition:
    """Test _compose_filters chains scope_filter with other filters."""

    @pytest.mark.asyncio
    async def test_scope_then_passthrough(
        self, scope_filter: Any, project_root: Path
    ) -> None:
        """scope_filter modifies path, passthrough allows."""

        async def passthrough(
            _name: str, _inp: dict[str, Any], _ctx: Any
        ) -> PermissionResultAllow:
            return PermissionResultAllow()

        composed = _compose_filters(scope_filter, passthrough)
        result = await composed("Read", {"file_path": "src/foo.py"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        expected = str((project_root / "src" / "foo.py").resolve())
        assert result.updated_input["file_path"] == expected

    @pytest.mark.asyncio
    async def test_scope_then_deny(self, scope_filter: Any) -> None:
        """scope_filter modifies path, second filter denies."""

        async def deny_all(
            _name: str, _inp: dict[str, Any], _ctx: Any
        ) -> PermissionResultDeny:
            return PermissionResultDeny(message="blocked")

        composed = _compose_filters(scope_filter, deny_all)
        result = await composed("Read", {"file_path": "src/foo.py"}, None)
        assert isinstance(result, PermissionResultDeny)

    @pytest.mark.asyncio
    async def test_scope_resolved_path_visible_to_downstream(
        self, scope_filter: Any, project_root: Path
    ) -> None:
        """Downstream filter sees the resolved absolute path, not the original."""
        seen_paths: list[str] = []

        async def capture_path(
            _name: str, inp: dict[str, Any], _ctx: Any
        ) -> PermissionResultAllow:
            seen_paths.append(inp.get("file_path", ""))
            return PermissionResultAllow()

        composed = _compose_filters(scope_filter, capture_path)
        await composed("Read", {"file_path": "/src/foo.py"}, None)
        if not Path("/src/foo.py").is_absolute():
            expected = str((project_root / "src" / "foo.py").resolve())
            assert seen_paths == [expected]

    @pytest.mark.asyncio
    async def test_double_modification_accumulates(
        self, scope_filter: Any, project_root: Path
    ) -> None:
        """Both filters modify input; final result has both changes."""

        async def add_glob(
            _name: str, inp: dict[str, Any], _ctx: Any
        ) -> PermissionResultAllowModified:
            return PermissionResultAllowModified(
                updated_input={**inp, "glob": "!.epic/**"}
            )

        composed = _compose_filters(scope_filter, add_glob)
        result = await composed("Grep", {"path": "src", "pattern": "x"}, None)
        assert isinstance(result, PermissionResultAllowModified)
        expected = str((project_root / "src").resolve())
        assert result.updated_input["path"] == expected
        assert result.updated_input["glob"] == "!.epic/**"
        assert result.updated_input["pattern"] == "x"
