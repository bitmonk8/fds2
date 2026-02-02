"""Tests for 3-tier command filter."""

from __future__ import annotations

import pytest

from epic.agent.command_filter import (
    _REJECT_MESSAGE,
    _is_allowed_by_tier2,
    _is_rejected_by_tier1,
    _tokenize_segments,
    filter_command,
)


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


class TestTier1Reject:
    """Tests for tier 1 quick reject."""

    def test_rejects_please(self) -> None:
        assert _is_rejected_by_tier1([["please", "build"]]) is True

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

    def test_rejects_python_please(self) -> None:
        assert _is_rejected_by_tier1([["python", "please.py", "build"]]) is True

    def test_rejects_python3_please(self) -> None:
        assert _is_rejected_by_tier1([["python3", "please.py", "test"]]) is True

    def test_rejects_python_m_pytest(self) -> None:
        assert _is_rejected_by_tier1([["python", "-m", "pytest"]]) is True

    def test_rejects_python3_m_pytest(self) -> None:
        assert _is_rejected_by_tier1([["python3", "-m", "pytest"]]) is True

    def test_allows_git(self) -> None:
        assert _is_rejected_by_tier1([["git", "status"]]) is False

    def test_allows_grep(self) -> None:
        assert _is_rejected_by_tier1([["grep", "-r", "foo"]]) is False

    def test_rejects_in_pipeline(self) -> None:
        """Reject if any pipeline segment matches."""
        assert _is_rejected_by_tier1([["cat", "file"], ["please", "build"]]) is True

    def test_does_not_substring_match_mkdir(self) -> None:
        """'make' must match whole token, not substring of 'mkdir'."""
        assert _is_rejected_by_tier1([["mkdir", "foo"]]) is False

    def test_case_insensitive(self) -> None:
        assert _is_rejected_by_tier1([["PLEASE", "build"]]) is True
        assert _is_rejected_by_tier1([["Ninja"]]) is True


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


class TestFilterCommandIntegration:
    """Integration tests for the full filter_command flow (tiers 1+2, no tier 3)."""

    @pytest.mark.asyncio
    async def test_empty_command_allowed(self) -> None:
        result = await filter_command(None, "")  # type: ignore[arg-type]
        assert result is None

    @pytest.mark.asyncio
    async def test_tier1_rejects_build(self) -> None:
        result = await filter_command(None, "please build")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier2_allows_git(self) -> None:
        result = await filter_command(None, "git status")  # type: ignore[arg-type]
        assert result is None

    @pytest.mark.asyncio
    async def test_tier1_rejects_python_please(self) -> None:
        result = await filter_command(None, "python please.py build")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier2_allows_python_script(self) -> None:
        result = await filter_command(None, "python my_script.py")  # type: ignore[arg-type]
        assert result is None

    @pytest.mark.asyncio
    async def test_tier1_rejects_ctest(self) -> None:
        result = await filter_command(None, "ctest --output-on-failure")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier1_rejects_build_after_and(self) -> None:
        result = await filter_command(None, "echo hi && ninja")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier1_rejects_build_after_semicolon(self) -> None:
        result = await filter_command(None, "echo done ; make all")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE

    @pytest.mark.asyncio
    async def test_tier1_rejects_build_after_or(self) -> None:
        result = await filter_command(None, "false || please build")  # type: ignore[arg-type]
        assert result == _REJECT_MESSAGE
