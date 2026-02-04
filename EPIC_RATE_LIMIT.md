# Rate Limit Analysis: Claude Max Subscription + Claude Agent SDK

- **Session log**: `.epic/local/logs/20260202_224709_e08f7f09.md`
- **Session index**: `.epic/local/logs/20260202_224709_e08f7f09.index.md`
- **Session analysis**: `EPIC_SESSION_ANALYSIS4.md`
- **Epic agent source**: `tools/epic/agent/agent.py`

## Summary

During the session `20260202_224709_e08f7f09`, the Claude Max subscription rate limit was hit at 04:35 CET. The rate limit was not surfaced as an HTTP error or SDK exception. Instead, the rate limit message appeared as regular prose text in model responses. The epic framework's error handling did not detect this condition, resulting in an unbounded failure loop that burned 83 plan task attempts over ~25 minutes until the rate limit window rolled over.

---

## What Happened: Step by Step

### Phase 1: Rate limit hit during active Sonnet session (04:35:13)

A Sonnet implementation task was running a multi-turn Claude Code session (editing files, reading code). The agent issued a bash command. The response included the rate limit message as inline text alongside the agent's normal prose:

```
Log L647939:
Let me check the includes in env.cpp:
- `04:35:22.826` Tool: Bash: grep -n "^#include" "C:\UnitySrc\fds2\src\env.cpp" | head -10
You've hit your limit · resets 5am (Europe/Copenhagen)
- 04:35:25.435 Session metrics: model=sonnet, input=19791, output=2823, cached=256329, cost=$0.2052
- `04:35:25.435` Claude completed (sonnet): $0.2052, 90s, 19791in/2823out/256329cached
```

The Sonnet session completed normally — it returned real token counts and a real cost. The rate limit message was embedded in the response text. The SDK did not raise an exception.

### Phase 2: Haiku extraction fails on rate-limited response (04:35:29)

Epic uses a two-query architecture: Sonnet/Opus generates prose, then Haiku extracts structured JSON. The Haiku extraction client was sent the Sonnet prose (which contained the rate limit text). Haiku itself was also rate-limited. Instead of returning structured JSON, Haiku returned `"You've hit your limit · resets 5am (Europe/Copenhagen)"` as plain text. The fallback JSON parser failed:

```
Log L647943-647954:
**04:35:29.032 WARNING**: Fallback JSON parsing failed. Response preview: You've hit your limit · resets 5am (Europe/Copenhagen)You've hit your limit · resets 5am (Europe/Copenhagen)
- `04:35:29.082` Extraction retry backoff: sleeping 1.0s before attempt 2

**04:35:33.603 WARNING**: Fallback JSON parsing failed. Response preview: You've hit your limit · resets 5am (Europe/Copenhagen)You've hit your limit · resets 5am (Europe/Copenhagen)
- `04:35:33.654` Extraction retry backoff: sleeping 2.0s before attempt 3

**04:35:39.186 WARNING**: Fallback JSON parsing failed. Response preview: You've hit your limit · resets 5am (Europe/Copenhagen)You've hit your limit · resets 5am (Europe/Copenhagen)
- `04:35:39.267` Disconnecting from Claude Code...

### 04:35:39.351 ERROR

Implementation failed: Structured extraction failed after 3 attempts. Last error: Extraction attempt 3: no structured output returned
```

Note: The response preview shows the rate limit message repeated twice — once from the Sonnet prose that was sent as extraction input, and once from Haiku's own rate-limited response.

### Phase 3: Subsequent Sonnet retries get zero tokens (04:35:42)

The implementation task retried with Sonnet. This time the SDK returned successfully (no exception) but with zero tokens:

```
Log L648271:
You've hit your limit · resets 5am (Europe/Copenhagen)
- 04:35:42.694 Session metrics: model=sonnet, input=0, output=0, cached=0, cost=$0.0000
- `04:35:42.694` Claude completed (sonnet): $0.0000, 0s, 0in/0out/0cached
```

Then Haiku extraction on the empty response:

```
Log L648274-648285:
**04:35:46.132 WARNING**: Fallback JSON parsing failed. Response preview: You've hit your limit ...
[3 extraction retries, all fail]
Implementation failed: Structured extraction failed after 3 attempts.
```

This repeated once more (L648590), exhausting the implementation task's 3 attempts.

### Phase 4: Opus plan tasks get zero tokens (04:36:18 onward)

After 3 implementation failures, epic created a "Plan (after task failure)" task using Opus. Same result:

```
Log L655183:
You've hit your limit · resets 5am (Europe/Copenhagen)
- 04:36:18.733 Session metrics: model=opus, input=0, output=0, cached=0, cost=$0.0000
- `04:36:18.733` Claude completed (opus): $0.0000, 1s, 0in/0out/0cached
```

Then Haiku extraction on the empty Opus response fails. The plan task fails after 3 extraction retries. Epic creates a new plan task. Same result. This repeated continuously:

```
Log index L125-300 (condensed):
| 651291 | 04:36:14 | > START  | 63e03c8e | Plan (after task failure) |
| 657831 | 04:36:14 | X FAILED | 63e03c8e | Plan (after task failure) |
| 657855 | 04:36:33 | > START  | 63e03c8e | Plan (after task failure) |
| 664395 | 04:36:33 | X FAILED | 63e03c8e | Plan (after task failure) |
| 664418 | 04:36:53 | > START  | 63e03c8e | Plan (after task failure) |
| 670958 | 04:36:53 | X FAILED | 63e03c8e | Plan (after task failure) |
| 670987 | 04:37:11 | > START  | 2553200b | Plan (after task failure) |
... [continues for 83 attempts across 30 distinct task IDs] ...
| 1187583 | 04:59:39 | X FAILED | dd7b5c52 | Plan (after task failure) |
```

Each cycle took ~18 seconds: opus query (0 tokens, ~1s) + 3 haiku extraction retries (1+2+4s backoff) + overhead.

### Phase 5: Recovery (05:00:55)

After ~25 minutes, the rate limit window rolled over. The next Opus query got real tokens:

```
Log L1199372:
- 05:00:55.903 Session metrics: model=opus, input=134545, output=1988, cached=0, cost=$0.9259
- `05:00:55.903` Claude completed (opus): $0.9259, 30s, 134545in/1988out/0cached
```

The plan task completed at 05:13:18 (L1285838), and the session resumed normal operation.

### Phase 5 addendum: The plan task's own view of the damage

The successful plan task at 05:00:55 received the full task tree as context and could see the wreckage. Its assessment:

```
Log L1199366:
The `internal-h-constants` GROUP has 1 FAILED implementation task
(convert-max-pagesize-constant) and 26 consecutive FAILED plan tasks
(failure-recovery-planning through failure-recovery-planning-26), all
failing with "Structured extraction failed after 3 attempts." This is
a systemic transient agent error, not a code problem.
```

---

## Total Impact

| Metric | Value |
|--------|-------|
| Duration of rate limit | 04:35 → ~05:00 (25 minutes) |
| Plan tasks created | 30 distinct IDs, each retried 3 times = ~83 attempts |
| All models affected | Sonnet, Opus, Haiku |
| Tokens consumed during rate limit | 0 (all queries returned 0 tokens) |
| Cost during rate limit | $0.00 in API charges, but session time wasted |
| State commits during rate limit | ~60 (each failed task commits state.json) |
| Recovery | Automatic when rate limit window rolled |

---

## Current Epic Behavior (What Happens Now)

Note: The two-query architecture (primary model + Haiku extraction) described in the incident has been replaced by S3 tool capture. The extraction flow no longer exists. The rate limit vulnerability remains.

### Query flow (`agent.py:380-411`)

Epic now uses a single-query architecture with tool capture. An MCP `submit_result` tool is injected, and the model is prompted to call it with structured output. `_stream_response_tool_capture()` streams the response and watches for `ToolUseBlock` events:

```python
async def _stream_response_tool_capture(client, config, prompt, tool_name):
    full_result = ""
    structured_output = None
    metrics = QueryMetrics()
    await client.query(prompt)
    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    full_result += block.text        # <-- rate limit text lands here
                elif isinstance(block, ToolUseBlock):
                    if block.name == tool_name:
                        structured_output = block.input  # <-- never reached if rate limited
        elif isinstance(message, ResultMessage):
            _accumulate_metrics(message, metrics)    # <-- records 0/0/0 tokens
    return full_result, structured_output, metrics
```

Under rate limiting: rate limit text is collected as `full_result`, no `ToolUseBlock` is emitted, metrics show 0 tokens. The fallback JSON parser (`_try_parse_json_fallback`) runs on the rate limit text and fails. A `RuntimeError` is raised.

### Retry flow (`agent.py:456-489`)

```python
def _is_retryable(error: Exception) -> bool:
    error_str = str(error).lower()
    retryable_patterns = ["timeout", "connection", "rate limit", "529", "503", "overloaded"]
    return any(pattern in error_str for pattern in retryable_patterns)
```

The error string from the fallback parser does not contain `"rate limit"`. `_is_retryable()` returns False. The error propagates as a permanent failure.

### Orchestrator response

The orchestrator treats the failure as a logic failure: it creates a new plan task, which creates a new query, which hits the same rate limit. The loop has no termination condition other than the rate limit window expiring.

The net effect: rate limits are treated as permanent task failures, causing an unbounded plan-retry loop with no detection, no backoff, and no abort condition.

---

## Research Findings (Key Facts)

- **SDK resume is broken.** Cannot resume mutable sessions after a rate limit pause (GitHub #3138, #2778). Each query must be treated as one-shot.
- **No programmatic rate limit query.** Under subscription auth, there are no HTTP headers or SDK methods to check remaining capacity or reset time. The only signal is the inline message text (e.g., `"resets 5am (Europe/Copenhagen)"`).
- **Rate limit windows are rolling**, not fixed. 5-hour session window, 7-day weekly cap.
- **Per-model limits are not individually detectable.** A rate limit hit must be treated as potentially affecting all models.

---

## Solution Design

Rate limits are an expected operational condition, not an error. The agent should absorb them transparently — callers see a slow response, never a failure caused by rate limiting alone.

### Overview

A new rate limit handling layer sits between `_stream_response_tool_capture()` and the extraction/validation logic in `_execute_with_metrics_tool_capture()`. It intercepts rate-limited responses, waits, and retries the query before any caller sees the result. The orchestrator and task system are unaware of rate limits entirely.

### New module: `tools/epic/agent/rate_limit.py`

Encapsulates all rate limit logic: detection, waiting, reset time parsing, and git stash protection. No changes to the orchestrator, task system, event schema, or `query()` signature.

### 1. Detection

A single `detect_rate_limit()` function applies a regex match against the response text. The regex uses the exact subscription rate limit phrasing anchored to end-of-string. It returns either `None` (not rate limited) or a `RateLimitMatch` with an optional parsed reset time.

The regex is the sole detection signal. Zero-token metrics alone are not sufficient — other SDK failure modes (bugs, silently swallowed errors) could produce zero tokens without rate limiting. Requiring the regex match in all cases eliminates false positives entirely.

**Log evidence**: 326 rate limit occurrences in the incident session all use the identical phrase `You've hit your limit · resets 5am (Europe/Copenhagen)`. The text appears either appended to the end of a legitimate response (Phase 1, real tokens) or as the entire response (Phase 3+, zero tokens). In both cases the regex matches. No legitimate model response contained the phrase.

**False positive analysis**: Loose substring matching on `"resets "`, `"usage limit"`, or `"rate limit"` would false-positive on responses discussing timer resets, quota systems, or rate limiting itself — all plausible topics for an agent working on API code. End-of-string anchoring with the exact phrase eliminates this.

```python
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

_RATE_LIMIT_PATTERN = re.compile(
    r"You've hit your limit"
    r"(?:\s*·\s*resets\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm))\s*\(([^)]+)\))?"
    r"\s*$",
    re.MULTILINE,
)

@dataclass
class RateLimitMatch:
    parsed_reset_time: datetime | None = None

def detect_rate_limit(text: str) -> RateLimitMatch | None:
    """Detect rate limiting from response text.

    Returns None if not rate limited, or RateLimitMatch with optional
    parsed reset time. Detection relies solely on the regex — zero-token
    metrics alone are not sufficient (other failures can produce zero tokens).
    """
    m = _RATE_LIMIT_PATTERN.search(text)
    if not m:
        return None
    return RateLimitMatch(parsed_reset_time=_parse_reset_time(m))

def _parse_reset_time(m: re.Match | None) -> datetime | None:
    """Extract reset time from regex match groups."""
    if not m or not m.group(1):
        return None
    try:
        time_str, tz_str = m.group(1).strip(), m.group(2).strip()
        tz = ZoneInfo(tz_str)
        # Handle both "5am" and "11:30pm" formats
        fmt = "%I:%M%p" if ":" in time_str else "%I%p"
        parsed_time = datetime.strptime(time_str, fmt).time()
        now = datetime.now(tz)
        reset_dt = datetime.combine(now.date(), parsed_time, tzinfo=tz)
        if reset_dt <= now:
            reset_dt = reset_dt + timedelta(days=1)
        return reset_dt
    except (KeyError, ValueError):
        return None
```

**Tested against log evidence:**

| Case | Result |
|------|--------|
| Phase 1: legitimate text + rate limit at end | Match, captures `5am` / `Europe/Copenhagen` |
| Phase 3: rate limit as entire response (0 tokens) | Match, captures `5am` / `Europe/Copenhagen` |
| Phase 2: doubled rate limit text | Match (anchors to second occurrence at end) |
| Phrase with no reset suffix | Match, `parsed_reset_time=None` |
| Time with minutes: `11:30pm (America/New_York)` | Match, captures correctly |
| SDK bug: zero tokens, no rate limit text | No match (regex required, not just zero tokens) |
| False positive: phrase mid-sentence | No match (text continues after "your limit") |
| False positive: discussing rate limits | No match (different wording after "your limit") |

### 2. Wait-and-retry loop

Replaces the current `_retry_with_backoff()` call site for the streaming query. The loop wraps only the `_stream_response_tool_capture()` call — not extraction, validation, or Pydantic parsing.

Rate limits are fully absorbed inside this loop. Callers never see a rate limit — they see either a successful response or a connection-level error. This applies to both mutable and immutable queries.

All retry state is local to the function. No shared state is needed across `query()` calls because the loop only returns on success — by the time the caller receives a result, the rate limit is resolved.

```python
async def _query_with_rate_limit_handling(
    client, config, prompt, tool_name,
) -> tuple[str, dict | None, QueryMetrics]:
    """Query with transparent rate limit absorption."""
    mutable = bool(config.tools & (Tools.WRITE | Tools.EXECUTE))
    current_delay = 10.0  # seconds
    retries = 0
    parsed_reset_time = None

    while True:
        # For mutable queries, stash local changes before the call.
        # If the query hits a rate limit mid-mutation, we wipe partial
        # writes and restore the stash. The caller never sees the damage.
        stashed = False
        if mutable and await _has_local_changes(config.project_root):
            await async_git_stash_push(config.project_root)
            stashed = True

        result_text, captured, metrics = await _stream_response_tool_capture(
            client, config, prompt, tool_name
        )

        rl_match = detect_rate_limit(result_text)

        if rl_match is None:
            # Success — drop the stash (no longer needed)
            if stashed:
                await async_git_stash_drop(config.project_root)
            if retries > 0:
                config.events.log_message("INFO", "Rate limit resolved")
            return result_text, captured, metrics

        # Rate limited — restore pre-query state
        if mutable:
            await async_git_checkout_clean(config.project_root)  # wipe partial writes
        if stashed:
            await async_git_stash_pop(config.project_root)       # restore original state

        retries += 1
        if rl_match.parsed_reset_time:
            parsed_reset_time = rl_match.parsed_reset_time

        config.events.log_message(
            "WARNING",
            f"Rate limited (attempt {retries}), "
            f"retrying in {current_delay:.0f}s"
            + (f", reset at {parsed_reset_time:%H:%M}"
               if parsed_reset_time else ""),
        )

        await asyncio.sleep(current_delay)

        # Exponential backoff: 10 → 20 → 40 → ... → 600 (10 min cap)
        current_delay = min(current_delay * 2, 600.0)
```

No maximum retry count. No abort condition. No exception propagated to callers. The loop exits only when a query succeeds.

### 3. Mutable query protection via git stash

The `Tools` enum (`tools/epic/agent/tools.py`) distinguishes query capabilities:
- **Immutable**: `Tools.NONE`, `Tools.READ`, `Tools.WEB` — no side effects possible
- **Mutable**: `Tools.WRITE` or `Tools.EXECUTE` present — side effects possible

**Immutable queries**: Discard and retry on rate limit. No working tree protection needed.

**Mutable queries**: Protected by git stash. Before the query, local changes (tracked and untracked) are stashed. On rate limit, partial writes are wiped and the stash is restored. On success, the stash is dropped. The caller is unaware that any of this happened.

**Stash sequence on rate limit**:

1. `git checkout .` — discard partial writes to tracked files
2. `git clean -fd` — remove any new untracked files created by the query
3. `git stash pop` — restore the pre-query working tree (only if stashed)

**`_has_local_changes()`** checks both tracked changes and untracked files:

```python
async def _has_local_changes(project_root: Path) -> bool:
    """Check for tracked changes or untracked files."""
    # Tracked changes (staged + unstaged)
    diff = await async_run_command(["git", "diff", "HEAD", "--quiet"], project_root)
    if not diff.success:
        return True  # non-zero exit = changes exist
    # Untracked files
    untracked = await async_run_command(
        ["git", "ls-files", "--others", "--exclude-standard"], project_root
    )
    return bool(untracked.output.strip())
```

**`git stash push --include-untracked`** is used instead of plain `git stash push`, so untracked files are also preserved. Without `-u`, `git clean -fd` would destroy pre-existing untracked files that the query didn't create.

**Edge case — stash not needed**: If the working tree is clean before the query, no stash is taken. On rate limit, `git checkout . && git clean -fd` alone is sufficient to wipe partial writes. No stash pop needed.

**Edge case — stash pop conflicts**: If the rate-limited query flushed partial writes before the rate limit text arrived, those writes could conflict with the stash. Running `git checkout . && git clean -fd` *before* `git stash pop` eliminates this — the working tree is guaranteed clean before the pop.

### 4. Reset time parsing

Absorbed into `detect_rate_limit()` / `_parse_reset_time()` in section 1 above. The regex captures time and timezone in one pass during detection, eliminating the need for a separate parsing step.

If parsing succeeds, the wait loop can use the reset time to choose between the exponential backoff delay and the time-until-reset (whichever is shorter), plus a 60-second margin after the reset time passes.

### 5. Integration point in `agent.py`

**`_execute_with_metrics_tool_capture()`** (lines 271-317) is the sole call site. The `query()` function signature is unchanged — it still accepts `AgentConfigFactory`. The rate limit wrapper is an internal detail of the query execution path.

```python
# Before (current):
result_text, captured, _ = await _retry_with_backoff(
    lambda: _stream_response_tool_capture(client, config, augmented, _SUBMIT_TOOL_QUALIFIED),
    "query",
    config,
)

# After:
result_text, captured, metrics = await _retry_with_backoff(
    lambda: _query_with_rate_limit_handling(
        client, config, augmented, _SUBMIT_TOOL_QUALIFIED,
    ),
    "query",
    config,
)
```

`_retry_with_backoff()` remains as the outer layer for connection-level transient errors (timeouts, 503s). `_query_with_rate_limit_handling()` is the inner layer absorbing rate limits. The two retry concerns are independent:

```
_retry_with_backoff()           ← retries connection/SDK errors (3 attempts, 1-30s backoff)
  └── _query_with_rate_limit_handling()  ← absorbs rate limits (unlimited retries, 10-600s backoff)
        └── _stream_response_tool_capture()  ← single streaming query
```

### 6. Observability

Use the existing `AgentEvents.log_message()` method. No new event types needed — the log/TUI already renders WARNING and INFO messages. Emit at these points:

| Point | Level | Message |
|-------|-------|---------|
| Rate limit detected | WARNING | `Rate limited (attempt N), retrying in Xs, reset at HH:MM` |
| Rate limit resolved | INFO | `Rate limit resolved` |
| Git stash push (mutable query) | DEBUG | `Stashing local changes before mutable query` |
| Git stash restore (rate limit hit) | DEBUG | `Restoring stashed changes after rate limit` |

### 7. Configuration

Hardcoded constants in `rate_limit.py`:

```python
_INITIAL_DELAY = 10.0    # seconds
_MAX_DELAY = 600.0       # 10 minutes
_BACKOFF_MULTIPLIER = 2.0
```

These are separate from the existing `initial_retry_delay` / `max_retry_delay` in `AgentConfig` (which govern connection-error retries at 1-30s). Rate limit delays are deliberately much longer. No new `AgentConfig` fields needed — if tunability is required later, extracting constants to config fields is trivial.

### 8. Files changed

| File | Change |
|------|--------|
| `tools/epic/agent/rate_limit.py` | **New.** `detect_rate_limit()`, `_parse_reset_time()`, `_query_with_rate_limit_handling()`, `_has_local_changes()`. Constants `_INITIAL_DELAY`, `_MAX_DELAY`, `_BACKOFF_MULTIPLIER`. |
| `tools/epic/agent/agent.py` | Wrap `_query_with_rate_limit_handling()` inside existing `_retry_with_backoff()` call in `_execute_with_metrics_tool_capture()`. No signature changes to `query()`. |
| `tools/epic/git_utils.py` | Add `async_git_stash_push()`, `async_git_stash_pop()`, `async_git_stash_drop()`, `async_git_checkout_clean()`. These are thin wrappers around the existing `async_run_command()` infrastructure. |

### 9. What this does NOT change

- **`query()` signature**: Unchanged. Callers are unaware of rate limit handling.
- **Orchestrator** (`orchestrator.py`): No changes. Rate limits are invisible to it.
- **`AgentConfig`** (`config.py`): No changes. Rate limit constants live in `rate_limit.py`.
- **`AgentConfigFactory`**: No changes. Retains ownership of `AgentMetrics` and `AgentEvents`.
- **Task system**: No changes. Rate limits never propagate as task failures.
- **Event schema**: No new event types. Uses existing `log_message()`.
- **Extraction/validation logic**: Unchanged. Rate-limited responses never reach extraction.
- **`_retry_with_backoff()`**: Remains for connection-level retries. Unchanged.
- **No new exception types**: `RateLimitError` is not needed. All rate limits are absorbed internally.

---

