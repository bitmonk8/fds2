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

## Why the SDK Does Not Raise an Exception

### API key auth vs subscription auth

The Claude API has two authentication modes with different rate limit behavior:

| Auth Type | Rate Limit Signal | Error Format | Headers |
|-----------|------------------|--------------|---------|
| **API key** | HTTP 429 response | `{"error": {"type": "rate_limit_error", ...}}` | `retry-after`, `anthropic-ratelimit-*` |
| **Claude Max/Pro subscription** | Rate limit text in response body | `"You've hit your limit · resets 5am (Europe/Copenhagen)"` | None |

The Claude Agent SDK (used by epic via `@anthropic-ai/claude-code`) authenticates using the user's Claude Max subscription, not an API key. Under subscription auth, rate limits are surfaced as **regular text content in the model's response stream**, not as HTTP errors or SDK exceptions.

The SDK's `client.query()` completes normally. `client.receive_response()` yields messages. The `ResultMessage` reports `input=0, output=0`. No exception is raised.

### Source: Perplexity research

> For Claude Max/Pro subscription authentication, rate limits do not trigger HTTP 429 errors or SDK exceptions. Instead, the rate limit message appears as regular text content in the model's response stream, with session metrics showing input=0, output=0, cost=$0.0000. This differs from standard API key usage, where exceeding limits returns an HTTP 429 error with a retry-after header.

---

## Current Epic Behavior (What Happens Now)

### Primary query flow (`agent.py:562-589`)

```python
async def _stream_response(client, config, prompt):
    full_result = ""
    metrics = QueryMetrics()
    await client.query(prompt)
    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    full_result += block.text        # <-- rate limit text lands here
        elif isinstance(message, ResultMessage):
            _accumulate_metrics(message, metrics)    # <-- records 0/0/0 tokens
    return full_result, metrics
```

The rate limit text is collected as `full_result`. No exception. Metrics show 0 tokens. The flow continues normally.

### Extraction flow (`agent.py:349-408`)

```python
extraction_model = "haiku"
for attempt in range(1, _EXTRACTION_MAX_RETRIES + 1):
    # backoff: 1s, 2s, 4s
    extraction_client = await _create_extraction_client(config)
    await extraction_client.query(extraction_prompt)  # <-- haiku also rate-limited
    async for message in extraction_client.receive_response():
        # collects rate-limit text as full_result
    if not structured_output and full_result.strip():
        structured_output = _try_parse_json_fallback(config, full_result)  # <-- fails
    # structured_output is None, loop continues
raise RuntimeError("Structured extraction failed after 3 attempts.")
```

The extraction prompt contains the (empty or rate-limit-text) prose from the primary query. Haiku is also rate-limited and returns rate limit text. The fallback JSON parser fails. After 3 attempts, a RuntimeError is raised.

### Retry flow (`agent.py:667-700`)

```python
def _is_retryable(error: Exception) -> bool:
    error_str = str(error).lower()
    retryable_patterns = ["timeout", "connection", "rate limit", "529", "503", "overloaded"]
    return any(pattern in error_str for pattern in retryable_patterns)
```

This function checks for `"rate limit"` in the error string. But the error string is `"Structured extraction failed after 3 attempts. Last error: Extraction attempt 3: no structured output returned"` — which does **not** contain `"rate limit"`. So `_is_retryable()` returns False, and the error propagates as a permanent failure.

### Orchestrator response

The orchestrator treats the failure as a logic failure: it creates a new plan task, which creates a new Opus query, which hits the same rate limit. The loop has no termination condition other than the rate limit window expiring.

---

## Ideal Behavior

When any query hits a rate limit:

1. **Detect** the rate limit condition reliably
2. **Wait** until the rate limit window resets
3. **Retry** the same query
4. **No error propagation** — the caller sees a slow response, not a failure

Rate limits are an expected operational condition, not an error. The system should be transparent to them, even if the wait is hours.

### Detection requirements

The rate limit must be detected before errors propagate. Two detection points:

**Detection point A: Primary query response**

After `_stream_response()` returns, check for rate limit indicators:
- `metrics.input_tokens == 0 AND metrics.output_tokens == 0` (zero tokens returned)
- AND/OR `full_result` contains a rate limit phrase

Zero-token responses with no error are not normal. A successful query always produces tokens. The combination of `(input=0, output=0, no exception)` is a reliable signal under subscription auth.

**Detection point B: Extraction response**

Same check: Haiku returns zero tokens, or the response text matches a rate limit pattern.

### Detection heuristics

```
RATE_LIMIT_PHRASES = [
    "you've hit your limit",
    "resets ",            # "resets 5am", "resets tomorrow"
    "usage limit",
    "rate limit",
]

def is_rate_limited(text: str, metrics: QueryMetrics) -> bool:
    if metrics.input_tokens == 0 and metrics.output_tokens == 0:
        return True  # Zero-token response under subscription auth = rate limited
    text_lower = text.lower()
    return any(phrase in text_lower for phrase in RATE_LIMIT_PHRASES)
```

The zero-token check is the most robust signal — it does not depend on the exact wording of the rate limit message, which could change.

### Wait strategy

The rate limit message contains the reset time: `"resets 5am (Europe/Copenhagen)"`. Parsing this gives the wait duration. If parsing fails, use a conservative default (e.g., 60 minutes).

During the wait:
- Log the rate limit detection and expected reset time
- Emit a TUI event so the user sees "Rate limited — waiting until 05:00"
- Sleep with periodic heartbeat checks (e.g., every 30 seconds)
- After reset time, retry the query

### Where to implement

**Primary query** (`_stream_response` or `_execute_with_metrics`):
Check after receiving the response. If rate limited, wait and retry. The primary query has side effects (tool calls), but those tool calls already executed during the session — only the structured output was lost. The primary query itself should not be re-run (it would re-execute mutations). Instead, wait and retry only the extraction step.

**Extraction** (`_extract_structured_output`):
Check after each Haiku attempt. If rate limited, wait and retry instead of consuming the 3-attempt budget on immediate retries.

The cleanest approach: add rate limit detection at the lowest level where the SDK response is received, so all callers benefit.

---

## Why Current Behavior Is Less Than Ideal

1. **Rate limits are expected, not errors.** Claude Max subscriptions have documented daily/hourly token limits. Hitting them during a long-running automated session is normal. Treating them as task failures is incorrect.

2. **The 1-2-4 second backoff is useless.** Rate limit windows reset on the order of minutes to hours. Retrying after 1, 2, and 4 seconds wastes all 3 extraction attempts against the same rate limit.

3. **Each failed query generates permanent artifacts.** Every failed plan task creates a state.json commit, a FINDINGS.md file, and increments failure counters. After 83 attempts, the state tree contains 26 `failure-recovery-planning-N` tasks — permanent noise.

4. **Failed plan tasks trigger new plan tasks.** The orchestrator's response to "plan task failed" is "create another plan task." Under rate limiting, this is an unbounded loop. The only termination is external (rate limit resets, user kills session).

5. **Zero-cost does not mean zero-damage.** Although the rate-limited queries cost $0.00 in API charges, the session time, state pollution, and potential user frustration are real costs. The 25-minute outage also delayed the session's progress on actual work by at least 25 minutes plus the time to process the accumulated failed tasks.
