"""Rate limit detection and transparent retry for Claude Max subscription.

Rate limits are an expected operational condition, not an error. This module
absorbs them transparently — callers see a slow response, never a failure
caused by rate limiting alone.

Detection relies on regex matching the exact subscription rate limit phrasing.
Zero-token metrics alone are not sufficient (other failures can produce zero
tokens without rate limiting).
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from ..git_utils import (
    async_git_rollback,
    async_git_stash_apply,
    async_git_stash_drop,
    async_git_stash_pop,
    async_git_stash_push,
    async_run_command,
)
from .tools import Tools

if TYPE_CHECKING:
    from pathlib import Path

    from claude_agent_sdk import ClaudeSDKClient

    from .config import AgentConfig

# Hardcoded constants — deliberately longer than connection-error retries
_INITIAL_DELAY = 10.0  # seconds
_MAX_DELAY = 600.0  # 10 minutes
_BACKOFF_MULTIPLIER = 2.0
_RESET_MARGIN = 60.0  # seconds after parsed reset time before retrying

# Regex anchored to end-of-string to avoid false positives on discussions
# about rate limits, timer resets, or quota systems.
_RATE_LIMIT_PATTERN = re.compile(
    r"You've hit your limit"
    r"(?:\s*·\s*resets\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm))\s*\(([^)]+)\))?"
    r"\s*$",
    re.MULTILINE,
)


@dataclass
class RateLimitMatch:
    """Result of a successful rate limit detection."""

    parsed_reset_time: datetime | None = None


def detect_rate_limit(text: str) -> RateLimitMatch | None:
    """Detect rate limiting from response text.

    Returns None if not rate limited, or RateLimitMatch with optional
    parsed reset time.
    """
    m = _RATE_LIMIT_PATTERN.search(text)
    if not m:
        return None
    return RateLimitMatch(parsed_reset_time=_parse_reset_time(m))


def _parse_reset_time(m: re.Match[str]) -> datetime | None:
    """Extract reset time from regex match groups."""
    if not m.group(1):
        return None
    try:
        time_str, tz_str = m.group(1).strip(), m.group(2).strip()
        tz = ZoneInfo(tz_str)
        fmt = "%I:%M%p" if ":" in time_str else "%I%p"
        parsed_time = datetime.strptime(time_str, fmt).time()
        now = datetime.now(tz)
        reset_dt = datetime.combine(now.date(), parsed_time, tzinfo=tz)
        if reset_dt <= now:
            reset_dt = reset_dt + timedelta(days=1)
        return reset_dt
    except (KeyError, ValueError):
        return None


async def _has_local_changes(project_root: Path) -> bool:
    """Check for tracked changes or untracked files."""
    diff = await async_run_command(["git", "diff", "HEAD", "--quiet"], project_root)
    if not diff.success:
        return True  # non-zero exit = changes exist
    untracked = await async_run_command(
        ["git", "ls-files", "--others", "--exclude-standard"], project_root
    )
    return bool(untracked.stdout.strip())


async def query_with_rate_limit_handling(
    client: ClaudeSDKClient,
    config: AgentConfig,
    prompt: str,
    tool_name: str,
) -> tuple[str, dict[str, Any] | None, Any]:
    """Query with transparent rate limit absorption.

    Wraps _stream_response_tool_capture and retries indefinitely on rate limit
    responses. Callers never see a rate limit — they see either a successful
    response or a connection-level error.

    For mutable queries (WRITE or EXECUTE), local changes are stashed before
    the call and restored on rate limit to protect against partial writes.
    """
    from .agent import _stream_response_tool_capture

    mutable = bool(config.tools & (Tools.WRITE | Tools.EXECUTE))
    current_delay = _INITIAL_DELAY
    retries = 0
    parsed_reset_time: datetime | None = None

    while True:
        # Backup local changes before mutable queries (for rate limit recovery)
        # Uses stash push + apply so changes remain visible to the query
        stashed = False
        if mutable and await _has_local_changes(config.project_root):
            stash_result = await async_git_stash_push(config.project_root)
            if stash_result.success:
                # Immediately restore changes so query can see them
                # Stash remains as backup for rate limit recovery
                apply_result = await async_git_stash_apply(config.project_root)
                if apply_result.success:
                    config.events.log_message("DEBUG", "Backed up local changes (visible to query)")
                    stashed = True
                else:
                    # Apply failed - pop to restore and abandon backup strategy
                    config.events.log_message(
                        "WARNING", f"git stash apply failed: {apply_result.stderr}"
                    )
                    await async_git_stash_pop(config.project_root)
            else:
                config.events.log_message(
                    "WARNING", f"git stash push failed: {stash_result.stderr}"
                )

        result_text, captured, metrics = await _stream_response_tool_capture(
            client, config, prompt, tool_name
        )

        rl_match = detect_rate_limit(result_text)

        if rl_match is None:
            # Success — drop the backup (no longer needed)
            if stashed:
                drop_result = await async_git_stash_drop(config.project_root)
                if not drop_result.success:
                    config.events.log_message(
                        "WARNING", f"git stash drop failed: {drop_result.stderr}"
                    )
            if retries > 0:
                config.events.log_message("INFO", "Rate limit resolved")
            return result_text, captured, metrics

        # Rate limited — discard all uncommitted changes, restore from backup
        if stashed:
            rollback_ok, rollback_err = await async_git_rollback(config.project_root)
            if not rollback_ok:
                config.events.log_message("WARNING", f"git rollback failed: {rollback_err}")
            config.events.log_message("DEBUG", "Restoring from backup after rate limit")
            pop_result = await async_git_stash_pop(config.project_root)
            if not pop_result.success:
                config.events.log_message("WARNING", f"git stash pop failed: {pop_result.stderr}")

        retries += 1
        if rl_match.parsed_reset_time:
            parsed_reset_time = rl_match.parsed_reset_time

        # Use time-until-reset if known and shorter than backoff delay
        delay = current_delay
        if parsed_reset_time:
            now = datetime.now(parsed_reset_time.tzinfo)
            seconds_until_reset = (parsed_reset_time - now).total_seconds() + _RESET_MARGIN
            if seconds_until_reset > 0:
                delay = min(delay, seconds_until_reset)

        reset_suffix = f", reset at {parsed_reset_time:%H:%M}" if parsed_reset_time else ""
        config.events.log_message(
            "WARNING",
            f"Rate limited (attempt {retries}), retrying in {delay:.0f}s{reset_suffix}",
        )

        await asyncio.sleep(delay)
        current_delay = min(current_delay * _BACKOFF_MULTIPLIER, _MAX_DELAY)
