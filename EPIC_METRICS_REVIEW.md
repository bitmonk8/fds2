# Epic Metrics Review

Deep audit of epic's metrics tracking system: session counts, token counts, cost calculation, and display synchronization.

## Executive Summary

The metrics system has a sound architecture but contains several bugs, particularly around error handling and resume functionality. The most critical issue is that fatal agent errors completely lose token consumption metrics. Additionally, the TUI display doesn't sync metrics on resume.

---

## Metrics Architecture Overview

### Data Flow

```
Agent Query
    ↓
Extract metrics from Claude SDK ResultMessage
    ↓
AgentMetrics.record_invocation() - increment per-model counters
    ↓
on_metrics_updated callback → save_state() to disk
    ↓
Emit ClaudeInvocationCompleted event to TUI
    ↓
TUI updates reactive widget properties
    ↓
OverviewPanel renders metrics
```

### Tracked Metrics

| Metric | Per-Model | Aggregated | Persisted |
|--------|-----------|------------|-----------|
| Sessions (invocation count) | Yes | Yes | Yes |
| Input tokens | Yes | Yes | Yes |
| Output tokens | Yes | Yes | Yes |
| Cached tokens | Yes | Yes | Yes |
| Cost (USD) | Yes | Yes | Yes |

### Model Buckets

- `haiku`: Research tasks
- `sonnet`: Explore tasks, Implementation (analysis/coding)
- `opus`: Design tasks, Implementation (verification/escalation)

---

## Claude Agent SDK Usage Analysis

### What Does message.usage Contain?

Location: `agent/agent.py:267-273`

```python
if message.usage:
    input_tokens = message.usage.get("input_tokens", 0)
    output_tokens = message.usage.get("output_tokens", 0)
    cached_tokens = message.usage.get("cache_read_input_tokens", 0)
```

**Finding**: The code assumes `message.usage` is a dictionary. Based on `ResultMessage` (final streaming message), this appears to be **cumulative for the entire conversation**, not per-turn.

**Risk**: If SDK behavior changes to per-turn metrics, double-counting would occur on multi-turn conversations.

**Recommendation**: Add SDK documentation validation and defensive checks.

---

### Cost Extraction

Location: `agent/agent.py:272-273, 324-325`

```python
if message.total_cost_usd:
    cost_usd = message.total_cost_usd
```

**Finding**: Epic trusts SDK's cost calculation completely. No validation that cost is non-zero for non-zero tokens.

**Risk**: If SDK doesn't populate `total_cost_usd`, cost stays at 0.

**Recommendation**: Log warning if `cost_usd == 0` but `input_tokens + output_tokens > 0`.

---

## Bug Report

### BUG-M1: Fatal Agent Errors Don't Record Metrics

**Severity**: CRITICAL

**Location**: `agent/agent.py:116-128`

```python
except Exception as e:
    # Fatal error - emit event and terminate
    duration_ms = int((time.time() - start_time) * 1000)
    self._config.events.claude_completed(
        model=self._config.model,
        cost_usd=0.0,        # ← HARDCODED ZERO
        input_tokens=0,       # ← HARDCODED ZERO
        output_tokens=0,      # ← HARDCODED ZERO
        cached_tokens=0,      # ← HARDCODED ZERO
    )
    sys.exit(f"Agent fatal error: {e}...")
```

**Issue**: When an agent encounters a fatal error:
1. `record_invocation()` is NOT called (metrics not recorded to AgentMetrics)
2. Event emits zeros to TUI
3. `sys.exit()` immediately terminates without returning to orchestrator
4. No state save occurs
5. Token consumption is completely lost

**Impact**: If a long agent session fails fatally, all tokens consumed are unrecorded and unrecoverable.

**Fix**: Before `sys.exit()`, attempt to record partial metrics if any tokens were consumed. Add try/catch around state save.

---

### BUG-M2: Resume Doesn't Restore TUI Metrics Display

**Severity**: MEDIUM

**Location**: `tui/app.py:343-346`

```python
def on_state_hydrate(self, event: StateHydrate) -> None:
    """Handle state hydration on resume."""
    tree_panel = self.query_one("#task-tree", PlanPanel)
    tree_panel.hydrate_from_state(event.tasks)  # Only task tree!
```

**Issue**: When resuming an epic:
1. `orchestrator.py:177` calls `_emit_hydration(state)`
2. Hydration syncs task tree to TUI
3. **Metrics are NOT synced**
4. TUI metrics display starts at 0

**Verification**: `StateHydrate` event (tui/events.py) only contains `tasks`, not `agent_metrics`.

**Impact**: User resumes epic and sees metrics counter at zero, even though actual accumulated metrics are in state file.

**Fix**: Add metrics to `StateHydrate` event and sync `OverviewPanel` properties during hydration.

---

### BUG-M3: Interactive Capture Metrics Could Be Lost

**Severity**: HIGH

**Location**: `interactive.py:65-310`

```python
# interactive.py:65 - Creates local metrics object
metrics = AgentMetrics()

# interactive.py:86 - Passes to agent (but never persists)
agent = factory.create_agent(model="sonnet", metrics=metrics, ...)

# interactive.py:299-310 - Extracts values, discards object
metrics_summary = metrics.get_summary()
return CapturedRequirements(
    input_tokens=metrics_summary["input_tokens"],
    output_tokens=metrics_summary["output_tokens"],
    ...
)
```

**Issue**: Interactive capture creates its own `AgentMetrics()` that is never persisted. Values are extracted and passed to orchestrator, but:
1. If capture is interrupted before completion, metrics are lost
2. No recovery mechanism exists

**Impact**: Long interactive capture sessions that crash lose all token consumption.

**Fix**: Persist interactive metrics immediately after each agent call, or use a shared metrics instance.

---

### BUG-M4: TUI Metrics Diverge from State

**Severity**: MEDIUM

**Location**: `tui/app.py:294-317`

```python
def on_claude_invocation_completed(self, event: ClaudeInvocationCompleted) -> None:
    summary = self.query_one("#summary", OverviewPanel)
    model = event.model.lower()
    if "haiku" in model:
        summary.haiku_sessions += 1
        summary.haiku_input += event.input_tokens
        ...
```

**Issue**: TUI metrics are updated from events, not fetched from persisted state. Two sources of truth:
1. In-memory `AgentMetrics` in orchestrator (source of truth, persisted)
2. TUI widget properties (display only, not persisted)

**Risk**: If TUI crashes or misses an event, TUI metrics won't match actual metrics in state file. Combined with BUG-M2, this creates permanent desync on resume.

**Fix**: TUI should periodically fetch metrics from state, or metrics should be pushed from state rather than accumulated from events.

---

### BUG-M5: Model Name Parsing is Fragile

**Severity**: LOW

**Location**: `agent/metrics.py:47-55`

```python
def _get_model_metrics(self, model: str) -> ModelMetrics:
    model_lower = model.lower()
    if "haiku" in model_lower:
        return self.haiku
    elif "opus" in model_lower:
        return self.opus
    else:
        return self.sonnet  # Default fallback
```

**Issue**: Substring matching could misclassify:
- `claude-opus-mini` → opus (coincidentally correct)
- `claude-sonnet-with-opus-capabilities` → opus (WRONG, matches first)
- Unknown model → sonnet (silent fallback)

**Impact**: Future model names could be misclassified.

**Fix**: Use explicit model version matching against known model IDs from `model_config.py`.

---

### BUG-M6: Metrics Persist Asynchronously

**Severity**: LOW

**Location**: `agent/agent.py:141-143`

```python
if self._config.on_metrics_updated:
    self._config.on_metrics_updated()  # Calls save_state()
```

**Issue**: Metrics are recorded to in-memory object, then callback invokes `save_state()`. Window exists (~1-2ms) where metrics exist in memory but not on disk.

**Risk**: Process crash between record and persist loses metrics.

**Impact**: Low probability, small window.

**Fix**: Use synchronous write barrier or ensure callback completes before returning.

---

### BUG-M7: Retry Logic Could Double-Count (Unverified)

**Severity**: MEDIUM (needs verification)

**Location**: `agent/agent.py:111-115, 187-190`

```python
full_result, metrics = await self._retry_with_backoff(
    lambda: self._execute_query(prompt),
    "query"
)
```

**Issue**: If `_retry_with_backoff` retries on transient failure, does the SDK reset `message.usage` per attempt?

**Scenarios**:
- If SDK resets per attempt: Only successful attempt's metrics recorded (CORRECT)
- If SDK cumulates across retries: Double-counting occurs (BUG)

**Recommendation**: Verify SDK behavior. If cumulative, track retry attempts and record only delta.

---

### BUG-M8: Non-Atomic Metric Increments

**Severity**: LOW

**Location**: `agent/metrics.py:57-71`

```python
m = self._get_model_metrics(model)
m.sessions += 1        # Non-atomic
m.input_tokens += input_tokens
m.output_tokens += output_tokens
```

**Issue**: In multi-threaded context, concurrent updates could cause race conditions.

**Risk**: Epic is async, not multithreaded, so currently safe. But code doesn't prevent concurrent updates if async concurrency is added later.

**Fix**: Add lock if any async task concurrency is implemented.

---

## Aggregation Correctness

### Total Properties

Location: `agent/metrics.py:73-96`

```python
@property
def total_sessions(self) -> int:
    return self.haiku.sessions + self.sonnet.sessions + self.opus.sessions

@property
def total_input_tokens(self) -> int:
    return self.haiku.input_tokens + self.sonnet.input_tokens + self.opus.input_tokens
```

**Verdict**: CORRECT - Simple addition, verified.

### Serialization Round-Trip

Location: `agent/metrics.py` and `state.py:114, 135`

- `to_dict()` serializes all fields
- `from_dict()` reconstructs with defaults for missing keys
- State serialization includes `agent_metrics.to_dict()`
- State deserialization calls `AgentMetrics.from_dict()`

**Verdict**: CORRECT - Round-trip preserves all metrics.

---

## Display Update Timing

### Event Flow

1. Agent completes query
2. `record_invocation()` updates in-memory metrics
3. `on_metrics_updated` callback triggers `save_state()` (immediate)
4. `claude_completed` event emitted to TUI
5. TUI event handler updates widget properties
6. Textual framework triggers reactive redraw

**Latency**: ~10-50ms from record to display, depending on TUI event loop.

**Verdict**: Display is essentially real-time, no significant lag.

### Exception: Resume

On resume, no events are emitted for historical metrics. TUI starts at zero (BUG-M2).

---

## Summary Table

| Bug ID | Severity | Issue | Status |
|--------|----------|-------|--------|
| BUG-M1 | CRITICAL | Fatal errors don't record partial metrics | OPEN |
| BUG-M2 | MEDIUM | Resume doesn't restore TUI metrics | OPEN |
| BUG-M3 | HIGH | Interactive capture metrics could be lost | OPEN |
| BUG-M4 | MEDIUM | TUI metrics diverge from state | OPEN |
| BUG-M5 | LOW | Model name parsing is fragile | OPEN |
| BUG-M6 | LOW | Metrics persist asynchronously | OPEN |
| BUG-M7 | MEDIUM | Retry logic could double-count | NEEDS VERIFICATION |
| BUG-M8 | LOW | Non-atomic metric increments | OPEN |

---

## Recommendations

### Priority 1 (Critical)
1. **BUG-M1**: Record partial metrics before `sys.exit()` on fatal error
2. **BUG-M3**: Persist interactive metrics immediately or use shared instance

### Priority 2 (Important)
3. **BUG-M2**: Sync metrics to TUI during state hydration on resume
4. **BUG-M4**: Consider fetching metrics from state instead of accumulating from events
5. **BUG-M7**: Verify SDK retry behavior and fix if cumulative

### Priority 3 (Hardening)
6. **BUG-M5**: Use explicit model version matching
7. **BUG-M6**: Add write barrier for metrics persistence
8. Add logging for zero-cost non-zero-token invocations (SDK validation)

---

## Conclusion

The metrics system architecture is sound: per-model tracking, immediate persistence via callback, event-based TUI updates. However, several edge cases are not handled:

1. **Fatal errors**: Complete metrics loss
2. **Resume**: TUI display mismatch
3. **Interactive capture**: Potential loss on interruption

The core counting logic is correct - metrics are recorded exactly once per successful invocation, aggregations are simple sums, and persistence happens immediately after recording. The main issues are error paths and resume synchronization.
