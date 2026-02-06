"""Tests for 4-tier command filter."""

from __future__ import annotations

import pytest

from epic.agent.command_filter import (
    _REJECT_MESSAGE,
    _is_allowed_by_tier2,
    _is_rejected_by_config,
    _is_rejected_by_tier1,
    _tokenize_segments,
    filter_command,
)
from epic.verification import Verification, VerificationConfig


class TestTokenizeSegments:
    """Tests for command segmentation."""

    def test_simple_command(self) -> None:
        segments = _tokenize_segments("git status")
        assert segments == [["git", "status"]]

    def test_piped_command(self) -> None:
        segments = _tokenize_segments("grep foo | wc -l")
        assert segments == [["grep", "foo"], ["wc", "-l"]]

    def test_empty_string(self) -> None:
        segments = _tokenize_segments("")
        assert segments == []

    def test_quoted_args(self) -> None:
        segments = _tokenize_segments('grep "hello world" file.txt')
        assert segments == [["grep", "hello world", "file.txt"]]

    def test_unbalanced_quotes_fallback(self) -> None:
        """Unbalanced quotes fall back to simple split."""
        segments = _tokenize_segments('grep "unbalanced')
        assert len(segments) == 1
        assert segments[0][0] == "grep"

    def test_and_chain(self) -> None:
        segments = _tokenize_segments("echo hi && ninja")
        assert segments == [["echo", "hi"], ["ninja"]]

    def test_semicolon_chain(self) -> None:
        segments = _tokenize_segments("echo hi ; make all")
        assert segments == [["echo", "hi"], ["make", "all"]]

    def test_or_chain(self) -> None:
        segments = _tokenize_segments("false || please build")
        assert segments == [["false"], ["please", "build"]]

    def test_mixed_separators(self) -> None:
        segments = _tokenize_segments("echo a | wc -l && ninja ; make")
        assert segments == [["echo", "a"], ["wc", "-l"], ["ninja"], ["make"]]


class TestTier0ConfigReject:
    """Tests for tier 0 verification config reject."""

    @pytest.fixture
    def config_commands(self) -> set[tuple[str, ...]]:
        """Sample config commands matching fds2 setup."""
        config = VerificationConfig(
            steps=[
                Verification("Build", ["python", "please.py", "build"], timeout=300),
                Verification("Lint", ["python", "please.py", "lint"], timeout=300),
                Verification("Test", ["python", "please.py", "test"], timeout=600),
            ]
        )
        return config.get_command_tuples()

    def test_rejects_exact_config_command(self, config_commands: set[tuple[str, ...]]) -> None:
        assert _is_rejected_by_config([["python", "please.py", "build"]], config_commands) is True

    def test_rejects_config_command_with_extra_args(
        self, config_commands: set[tuple[str, ...]]
    ) -> None:
        """Config command with additional arguments should still be rejected."""
        assert (
            _is_rejected_by_config([["python", "please.py", "build", "--verbose"]], config_commands)
            is True
        )

    def test_allows_non_config_command(self, config_commands: set[tuple[str, ...]]) -> None:
        assert _is_rejected_by_config([["git", "status"]], config_commands) is False

    def test_allows_similar_but_different_command(
        self, config_commands: set[tuple[str, ...]]
    ) -> None:
        """python script.py should not match python please.py build."""
        assert _is_rejected_by_config([["python", "script.py"]], config_commands) is False

    def test_empty_config_allows_all(self) -> None:
        empty_commands: set[tuple[str, ...]] = set()
        assert _is_rejected_by_config([["python", "please.py", "build"]], empty_commands) is False


class TestTier1Reject:
    """Tests for tier 1 quick reject (common build tools)."""

    def test_rejects_ninja(self) -> None:
        assert _is_rejected_by_tier1([["ninja"]]) is True

    def test_rejects_meson(self) -> None:
        assert _is_rejected_by_tier1([["meson", "setup", "build"]]) is True

    def test_rejects_cmake(self) -> None:
        assert _is_rejected_by_tier1([["cmake", "--build", "."]]) is True

    def test_rejects_make(self) -> None:
        assert _is_rejected_by_tier1([["make", "all"]]) is True

    def test_rejects_pytest(self) -> None:
        assert _is_rejected_by_tier1([["pytest"]]) is True

    def test_rejects_clang_tidy(self) -> None:
        assert _is_rejected_by_tier1([["clang-tidy", "file.cpp"]]) is True

    def test_rejects_clang_format(self) -> None:
        assert _is_rejected_by_tier1([["clang-format", "-i", "file.cpp"]]) is True

    def test_rejects_python_m_pytest(self) -> None:
        assert _is_rejected_by_tier1([["python", "-m", "pytest"]]) is True

    def test_rejects_python3_m_pytest(self) -> None:
        assert _is_rejected_by_tier1([["python3", "-m", "pytest"]]) is True

    def test_allows_git(self) -> None:
        assert _is_rejected_by_tier1([["git", "status"]]) is False

    def test_allows_grep(self) -> None:
        assert _is_rejected_by_tier1([["grep", "-r", "foo"]]) is False

    def test_allows_python_script(self) -> None:
        """python script.py is allowed (tier 0 handles config-specific scripts)."""
        assert _is_rejected_by_tier1([["python", "script.py"]]) is False

    def test_does_not_substring_match_mkdir(self) -> None:
        """'make' must match whole token, not substring of 'mkdir'."""
        assert _is_rejected_by_tier1([["mkdir", "foo"]]) is False

    def test_case_insensitive(self) -> None:
        assert _is_rejected_by_tier1([["Ninja"]]) is True
        assert _is_rejected_by_tier1([["MAKE", "all"]]) is True


class TestTier2Allow:
    """Tests for tier 2 quick allow."""

    def test_allows_git(self) -> None:
        assert _is_allowed_by_tier2([["git", "diff"]]) is True

    def test_allows_grep_pipe_wc(self) -> None:
        assert _is_allowed_by_tier2([["grep", "foo"], ["wc", "-l"]]) is True

    def test_allows_python(self) -> None:
        assert _is_allowed_by_tier2([["python", "script.py"]]) is True

    def test_rejects_unknown(self) -> None:
        assert _is_allowed_by_tier2([["cargo", "build"]]) is False

    def test_rejects_if_any_segment_unknown(self) -> None:
        assert _is_allowed_by_tier2([["grep", "foo"], ["cargo", "build"]]) is False

    def test_allows_common_tools(self) -> None:
        for tool in ["ls", "cat", "head", "tail", "sed", "awk", "diff", "sort", "uniq"]:
            assert _is_allowed_by_tier2([[tool]]) is True


class MockContext:
    """Minimal mock context with verification config for testing."""

    def __init__(self, config: VerificationConfig) -> None:
        self.verification = config


class TestFilterCommandIntegration:
    """Integration tests for the full filter_command flow (tiers 0-2, no tier 3)."""

    @pytest.fixture
    def fds2_context(self) -> MockContext:
        """Context with fds2-like verification config."""
        config = VerificationConfig(
            steps=[
                Verification("Build", ["python", "please.py", "build"], timeout=300),
                Verification("Lint", ["python", "please.py", "lint"], timeout=300),
                Verification("Test", ["python", "please.py", "test"], timeout=600),
            ]
        )
        return MockContext(config)

    @pytest.fixture
    def empty_context(self) -> MockContext:
        """Context with no verification config."""
        return MockContext(VerificationConfig(steps=[]))

    @pytest.mark.asyncio
    async def test_empty_command_allowed(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "")  # type: ignore[arg-type]
        assert result is None

    @pytest.mark.asyncio
    async def test_tier0_rejects_config_command(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "python please.py build")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier2_allows_git(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "git status")  # type: ignore[arg-type]
        assert result is None

    @pytest.mark.asyncio
    async def test_tier0_rejects_config_lint(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "python please.py lint")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier2_allows_python_script(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "python my_script.py")  # type: ignore[arg-type]
        assert result is None

    @pytest.mark.asyncio
    async def test_tier1_rejects_ctest(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "ctest --output-on-failure")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier1_rejects_build_after_and(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "echo hi && ninja")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier1_rejects_build_after_semicolon(self, fds2_context: MockContext) -> None:
        result = await filter_command(fds2_context, "echo done ; make all")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier0_rejects_config_in_pipeline(self, fds2_context: MockContext) -> None:
        """Config command in pipeline should be rejected."""
        result = await filter_command(fds2_context, "false || python please.py build")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_empty_config_allows_please_build(self, empty_context: MockContext) -> None:
        """With no config, python please.py build is not blocked by tier 0."""
        # Still allowed because tier 2 allows python scripts
        result = await filter_command(empty_context, "python please.py build")  # type: ignore[arg-type]
        assert result is None
