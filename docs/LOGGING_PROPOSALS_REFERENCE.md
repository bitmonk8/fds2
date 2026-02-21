# Logging Improvement Proposals — Reference

Original proposals from `EPIC_RESEARCH_SELFTEST_ANALYSIS.md` (2026-02-18).
All proposals implemented 2026-02-19.

## Context

The research selftest (cat2) investigation required manual timestamp subtraction across
~1300 log lines per run. These proposals were identified during that analysis process to
make future investigations faster and more reliable.

## A. Add "Connected" event after `client.connect()`

**Problem**: No event between "Connecting to Claude Code..." and `CLAUDE_STARTED`.
The connect-to-started gap conflates SDK connection time with first-token latency. In
the current selftest these are effectively the same (the LLM streams immediately), but
for slow-starting sessions or sessions with long system prompts, the two would diverge.

**Implementation**: Log line after `await client.connect()` returns in `agent/agent.py`.
Splits the gap into `connect_time` (subprocess startup) and `first_token_latency`
(time from connected to first LLM output).

## B. Emit structured step boundaries

**Problem**: Steps are identifiable only by matching ACTIVITY/TASK_PHASE_UPDATED events
to the pipeline code. No explicit "Step N started" / "Step N completed" marker,
making automated parsing fragile.

**Implementation**: `StepStartedEvent` and `StepCompletedEvent` in `events.py`. Emitted
by `services/research.py` around each pipeline stage. SelfTestEmitter formats as:
```
[23:09:17.376] STEP_START: step=1 name="codebase_generation" model=haiku
[23:09:23.405] STEP_END:   step=1 name="codebase_generation" duration=6028ms
```

Eliminates manual timestamp subtraction for step timing.

## C. Add timing summary at pipeline completion

**Problem**: The log ends without any aggregate summary. Total wall time and per-step
breakdown must be computed externally.

**Implementation**: At end of `research_query()`, emits pipeline summary via `log_message`:
```
Pipeline: total=152000ms [docstore_query=17000ms | gap_analysis=5000ms | ...]
```

## D. JSON-lines sidecar log for automated analysis

**Problem**: Human-readable log format requires regex parsing. Each event type has its
own format string, making parsing code brittle.

**Implementation**: `JsonlEmitter` in `jsonl_emitter.py`. Writes `.jsonl` sidecar
alongside text log. Each line is a JSON object with `ts`, `event` type name, and all
event dataclass fields. Wired via `CompositeEmitter` in both `epic.py` and `self_test.py`.

Enables `pandas` or `jq` analysis without custom parsers.

## E. Log prompt token counts at CLAUDE_STARTED

**Problem**: Token counts only available at `CLAUDE_COMPLETED`. Can't see prompt size
or diagnose whether large prompts cause slow first-token times.

**Implementation**: `prompt_chars` field on `ClaudeStartedEvent`. Estimated token count
(`prompt_chars // 4`) logged by emitters.

## F. Per-turn timing in multi-turn sessions

**Problem**: Multi-turn sessions report total duration and tool call count, but not
per-turn timing. Can't distinguish "LLM thinking between tools" from "tool execution
time" without parsing individual TOOL_USE/TOOL_RESULT timestamp pairs.

**Implementation**: `_SessionTiming` dataclass in `agent/agent.py` tracks per-turn state
during streaming. After session completes, emits turn-by-turn summary:
```
Session timing: 6 turns
  turn 1: think=1923ms tools=[Read src/error_handler.py]
  turn 2: think=1563ms tools=[Grep handle_error]
  ...
```

## G. Timing instrumentation in hooks and MCP handlers

**Problem**: TOOL_USE→TOOL_RESULT gap conflates several phases: PreToolUse hook evaluation,
tool execution (built-in or MCP handler), and PostToolUse hook.

**Implementation**: `time.time()` wrapping in:
- `_build_tool_filter_hooks()` — logs filter duration and decision
- `_build_post_tool_use_hook()` — logs hook duration
- Document store MCP handlers (`document_store.py`) — logs handler duration

Combined with proposal F, fully decomposes tool call time into: LLM think, epic hook,
epic MCP handler, and SDK/Claude Code residual.

## H. Log parallel tool call batching

**Problem**: Parallel tool calls (multiple TOOL_USE before any TOOL_RESULT) show as
interleaved pairs with no batch boundary indication. Investigation showed parallel calls
have longer per-call durations (1.0-1.7s vs 0.4-0.7s sequential).

**Implementation**: `_SessionTiming` tracks `current_batch_tools`. When batch has >1 tool,
emits batch summary after all results arrive:
```
Parallel batch: 4 tools [Read, Grep, Grep, Grep] wall=2031ms
```

## I. Log post-submit text generation

**Problem**: All three slow steps spend 3-5s generating text *after* calling
submit_result, before CLAUDE_COMPLETED. This text isn't captured by the output model.

**Implementation**: `_SessionTiming` tracks `post_tool_text_len` and `post_tool_start`.
After streaming completes, emits metric if post-tool text exists:
```
Post-tool text: ~350 tokens in 5598ms
```

Quantifies waste from post-submit generation. Guides prompt optimization.

## J. Log TOOL_REJECTED with preceding context

**Problem**: Explorer attempts root-scoped Grep in 4/5 runs despite prompt instructions.
TOOL_REJECTED shows tool name and reason but not the LLM's reasoning for the call.

**Implementation**: `preceding_text` field on `ToolRejectedEvent`. `AgentEvents._last_text`
tracks the most recent TextBlock from the streaming loop. When `tool_rejected()` is called,
auto-populates `preceding_text` from `_last_text`. Emitters show a 200-char preview.
