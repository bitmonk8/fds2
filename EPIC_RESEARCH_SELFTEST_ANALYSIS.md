# Research Selftest (cat2) — Analysis

## Test Configuration

- **Command**: `./epic --selftest task.research_cat2` (run from project root; `epic` / `epic.bat` are wrapper scripts)
- **Task type**: ResearchTask, name `research-locate-function`
- **Scope**: "Locate the handle_error function definition and its implementation details"
- **Category expected**: 2 (project info only, no web search)

### Test project (created in temp dir)

A git repo with two files:

1. `.epic/docs/REQUIREMENTS.md` — 3 lines: "Refactor the handle_error function to support error codes."
2. `src/error_handler.py` — 13 lines: `AppError` exception class + `handle_error(error)` that logs via `logging`

## Pre-Proposal 1 Baseline (5 runs, 2026-02-19)

All runs **PASS**, category=2. Logging improvements A–J now active (JSONL sidecar,
per-turn timing, step boundary events, connected events, etc.).

Note: Selftest timer now excludes the post-pipeline validation session (step 12).
Adjusting for step 12 (~15s including connect), effective wall time is ~154s — comparable
to the previous baseline of 152s.

### Run Summary

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Avg | Median | StdDev |
|---|-------|-------|-------|-------|-------|-----|--------|--------|
| Wall time (s) | 139 | 136 | 132 | 142 | 146 | 139 | 139 | 5 |
| Tool calls | 32 | 35 | 32 | 37 | 40 | 35 | 35 | 3 |
| Sessions | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 0 |
| Cost ($) | 0.29 | 0.30 | 0.31 | 0.29 | 0.32 | 0.30 | 0.30 | 0.01 |
| Findings len | 1942 | 1454 | 912 | 2008 | 1905 | 1644 | 1905 | 415 |

### Gap to Optimal (using medians)

| | Optimal | Median | Ratio |
|---|---------|--------|-------|
| Tool calls | 4 (read, grep, record, extract) | 35 | 9x |
| Explorer sessions | 1 | 1 | 1x |
| Librarian sessions | 1 | 1 | 1x |
| Wall time | ~10-15s | ~139s | 9-14x |
| Cost | ~$0.01-0.02 | ~$0.30 | 15-30x |

### Per-Step Timings (all 5 runs, session durations)

| # | Step | Model | R1 | R2 | R3 | R4 | R5 | Avg | Med |
|---|------|-------|-----|-----|-----|-----|-----|-----|-----|
| 1 | CODEBASE.md generation | Haiku | 4s | 4s | 4s | 5s | 3s | 4.1s | 4s |
| 2 | Classify research needs | Opus | 8s | 10s | 7s | 7s | 6s | 7.3s | 7s |
| 3 | Determine project info needs | Opus | 11s | 7s | 8s | 8s | 8s | 8.5s | 8s |
| 4 | Doc store query (Read) | Haiku | 16s | 19s | 19s | 19s | 17s | 18.2s | 19s |
| 5 | Assess findings sufficiency | Haiku | 5s | 5s | 5s | 6s | 12s | 6.7s | 5s |
| 6 | Identify gaps | Haiku | 6s | 7s | 8s | 7s | 7s | 7.1s | 7s |
| 7 | Gap grouping (source tags) | Haiku | 7s | 5s | 7s | 6s | 5s | 6.0s | 6s |
| 8 | Explorer (sole explorer) | Haiku | 23s | 19s | 16s | 22s | 24s | 20.8s | 22s |
| 9 | Write librarian (batch) | Haiku | 23s | 22s | 20s | 27s | 29s | 24.2s | 23s |
| 10 | Changelog | Haiku | 3s | 2s | 3s | 3s | 2s | 2.5s | 3s |
| 11 | Final synthesis (no-tools) | Haiku | 6s | 8s | 6s | 6s | 6s | 6.5s | 6s |
| 12 | Selftest validation | Haiku | 9s | 11s | 13s | 14s | 13s | 11.9s | 13s |

Run 5 step 5 is an outlier (12s vs 5-6s in other runs, 2.3x median). Cause unknown.
Step 12 is test-only and excluded from selftest wall time. In production the pipeline
ends at step 11.

### Per-Step Costs (all 5 runs)

| # | Step | R1 | R2 | R3 | R4 | R5 | Avg |
|---|------|------|------|------|------|------|------|
| 1 | CODEBASE.md generation | $0.018 | $0.010 | $0.017 | $0.010 | $0.010 | $0.013 |
| 2 | Classify research needs | $0.050 | $0.042 | $0.042 | $0.049 | $0.049 | $0.046 |
| 3 | Determine project info needs | $0.048 | $0.041 | $0.042 | $0.041 | $0.051 | $0.045 |
| 4 | Doc store query (Read) | $0.027 | $0.033 | $0.031 | $0.038 | $0.035 | $0.033 |
| 5 | Assess findings sufficiency | $0.019 | $0.012 | $0.012 | $0.013 | $0.022 | $0.016 |
| 6 | Identify gaps | $0.021 | $0.023 | $0.013 | $0.012 | $0.019 | $0.018 |
| 7 | Gap grouping (source tags) | $0.012 | $0.010 | $0.012 | $0.020 | $0.019 | $0.015 |
| 8 | Explorer | $0.026 | $0.056 | $0.058 | $0.027 | $0.036 | $0.041 |
| 9 | Write librarian (batch) | $0.030 | $0.032 | $0.029 | $0.034 | $0.038 | $0.033 |
| 10 | Changelog | $0.009 | $0.007 | $0.009 | $0.009 | $0.007 | $0.008 |
| 11 | Final synthesis (no-tools) | $0.014 | $0.014 | $0.014 | $0.015 | $0.014 | $0.014 |
| 12 | Selftest validation | $0.018 | $0.019 | $0.032 | $0.025 | $0.020 | $0.023 |

### Per-Step Connect Times (seconds)

Measured from `ConnectedEvent` timestamps in JSONL sidecar logs. Connect time =
"Connected" timestamp minus "Creating Claude SDK client" timestamp. Connected-to-CLAUDE_STARTED
gap is 0-1ms in all sessions — the overhead is entirely in `client.connect()` (subprocess
spawn + initialization).

| Step | R1 | R2 | R3 | R4 | R5 | Avg |
|------|------|------|------|------|------|------|
| 1 CODEBASE.md | 2.51 | 2.43 | 2.25 | 2.34 | 2.31 | 2.37 |
| 2 Classify | 2.36 | 2.32 | 2.89 | 2.32 | 2.35 | 2.45 |
| 3 Info needs | 2.32 | 2.28 | 2.28 | 2.48 | 2.35 | 2.34 |
| 4 Doc store query | 2.27 | 2.40 | 2.30 | 2.50 | 2.37 | 2.37 |
| 5 Assess findings | 2.37 | 2.61 | 2.32 | 2.35 | 2.34 | 2.40 |
| 6 Identify gaps | 2.30 | 2.27 | 2.43 | 2.36 | 2.29 | 2.33 |
| 7 Gap grouping | 2.29 | 2.29 | 2.66 | 2.35 | 2.23 | 2.36 |
| 8 Explorer | 2.25 | 2.36 | 2.23 | 2.50 | 2.35 | 2.34 |
| 9 Librarian write | 2.34 | 2.31 | 2.50 | 2.46 | 2.35 | 2.39 |
| 10 Changelog | 2.39 | 2.37 | 2.38 | 2.35 | 2.38 | 2.37 |
| 11 Synthesis | 2.33 | 2.35 | 2.44 | 2.48 | 2.48 | 2.42 |
| 12 Validation | 2.38 | 2.48 | 2.42 | 2.51 | 2.37 | 2.43 |
| **Total** | **27.10** | **28.45** | **28.09** | **28.98** | **28.07** | **28.14** |
| **Per-step avg** | **2.26** | **2.37** | **2.34** | **2.42** | **2.34** | **2.35** |

Connect time range: 2.23–2.89s. Mean 2.35s. No trend across steps or runs.

### Explorer Behavior (all 5 runs)

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 |
|---|-------|-------|-------|-------|-------|
| Wall time | 23s | 19s | 16s | 22s | 24s |
| Tool calls | 7 | 6 | 4 | 7 | 9 |
| Read calls | 1 | 2 | 1 | 1 | 1 |
| Read failures | 0 | 1 | 0 | 0 | 0 |
| Grep calls | 5 | 3 | 2 | 5 | 7 |
| TOOL_REJECTED | 1 | 1 | 0 | 1 | 1 |

TOOL_REJECTED events are the grep_scope filter blocking root-scoped Grep calls (4/5 runs).
Run 2 explorer Read a directory path instead of a file (wasted ~1.7s).
Run 3 is the cleanest: 4 tool calls, no rejections, 16s wall time — closest to optimal.

### Librarian Document Names (non-deterministic)

| Run | Documents written |
|-----|-------------------|
| 1 | FINDINGS.md (new), EPIC.md (new) |
| 2 | FINDINGS.md (new), EPIC.md (new) |
| 3 | CODEBASE.md (edited only) |
| 4 | REQUIREMENTS.md (edit), ERROR_HANDLING.md (new), CODEBASE.md (edit) |
| 5 | FINDINGS.md (new), CODEBASE.md (edit), REQUIREMENTS.md (edit) |

Document naming remains non-deterministic across runs.

### TOOL_REJECTED Summary

| Run | Count | Details |
|-----|-------|---------|
| 1 | 1 | grep_scope: explorer Grep at project root |
| 2 | 2 | document_scope: docstore Glob `**/*.py` at root; grep_scope: explorer Grep at root |
| 3 | 0 | — |
| 4 | 2 | grep_scope: explorer Grep at root; document_scope: librarian Read `src/error_handler.py` |
| 5 | 1 | grep_scope: explorer Grep at root |

### Session Logs

| Run | Log file | JSONL sidecar |
|-----|----------|---------------|
| 1 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260219_133005.log` | `.jsonl` |
| 2 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260219_133242.log` | `.jsonl` |
| 3 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260219_133517.log` | `.jsonl` |
| 4 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260219_133749.log` | `.jsonl` |
| 5 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260219_134033.log` | `.jsonl` |

---

## Post-Proposal 1 (5 runs, 2026-02-21)

Added "This tool call ends the session. Do not write anything after calling it."
to the `submit_result` prompt (`agent.py:242`).

All runs **PASS**, category=2.

### Run Summary

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Avg | Median | StdDev |
|---|-------|-------|-------|-------|-------|-----|--------|--------|
| Wall time (s) | 137 | 127 | 131 | 128 | 134 | 131 | 131 | 4 |
| Tool calls | 33 | 34 | 38 | 35 | 39 | 36 | 35 | 3 |
| Sessions | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 0 |
| Cost ($) | 0.30 | 0.30 | 0.31 | 0.29 | 0.30 | 0.30 | 0.30 | 0.01 |
| Findings len | 1569 | 1758 | 1346 | 1648 | 2159 | 1696 | 1648 | 291 |

**Wall time: 139s → 131s median (−5.7%), cost unchanged.**

### Per-Step Timings (seconds)

| # | Step | Model | R1 | R2 | R3 | R4 | R5 | Avg | Med |
|---|------|-------|-----|-----|-----|-----|-----|-----|-----|
| 1 | CODEBASE.md generation | Haiku | 4 | 4 | 3 | 3 | 4 | 3.4 | 4 |
| 2 | Classify research needs | Opus | 8 | 8 | 8 | 5 | 8 | 7.5 | 8 |
| 3 | Determine project info needs | Opus | 6 | 7 | 8 | 7 | 9 | 7.4 | 7 |
| 4 | Doc store query (Read) | Haiku | 15 | 14 | 17 | 14 | 16 | 15.5 | 15 |
| 5 | Assess findings sufficiency | Haiku | 7 | 5 | 5 | 6 | 6 | 6.0 | 6 |
| 6 | Identify gaps | Haiku | 10 | 7 | 7 | 6 | 6 | 7.1 | 7 |
| 7 | Gap grouping (source tags) | Haiku | 5 | 5 | 4 | 8 | 2 | 4.9 | 5 |
| 8 | Explorer (sole explorer) | Haiku | 23 | 24 | 25 | 22 | 26 | 24.0 | 24 |
| 9 | Write librarian (batch) | Haiku | 25 | 20 | 21 | 22 | 23 | 22.0 | 22 |
| 10 | Changelog | Haiku | 2 | 2 | 2 | 3 | 2 | 2.2 | 2 |
| 11 | Final synthesis (no-tools) | Haiku | 5 | 5 | 4 | 6 | 5 | 5.1 | 5 |
| 12 | Selftest validation | Haiku | 11 | 8 | 10 | 11 | 14 | 10.9 | 11 |

**Steps with largest improvement**: step 4 (−2.7s, −15%), step 11 (−1.4s, −21%),
step 3 (−1.1s, −13%), step 7 (−1.1s, −19%).

**Step 8 regressed**: +3.2s (+15%). Post-submit text was not the bottleneck in
explorer — the pre-submit composition think time is the dominant cost. The model
may now spend more time in composition since it "knows" submit_result is terminal.

### Per-Step Costs

| # | Step | R1 | R2 | R3 | R4 | R5 | Avg |
|---|------|------|------|------|------|------|------|
| 1 | CODEBASE.md generation | $0.010 | $0.017 | $0.010 | $0.008 | $0.010 | $0.011 |
| 2 | Classify research needs | $0.054 | $0.052 | $0.045 | $0.049 | $0.054 | $0.051 |
| 3 | Determine project info needs | $0.041 | $0.050 | $0.059 | $0.042 | $0.051 | $0.049 |
| 4 | Doc store query (Read) | $0.033 | $0.028 | $0.034 | $0.025 | $0.038 | $0.032 |
| 5 | Assess findings sufficiency | $0.020 | $0.021 | $0.013 | $0.013 | $0.022 | $0.018 |
| 6 | Identify gaps | $0.022 | $0.019 | $0.012 | $0.012 | $0.013 | $0.016 |
| 7 | Gap grouping (source tags) | $0.019 | $0.012 | $0.019 | $0.011 | $0.010 | $0.014 |
| 8 | Explorer | $0.029 | $0.030 | $0.031 | $0.061 | $0.031 | $0.036 |
| 9 | Write librarian (batch) | $0.031 | $0.031 | $0.031 | $0.031 | $0.031 | $0.031 |
| 10 | Changelog | $0.009 | $0.009 | $0.009 | $0.009 | $0.007 | $0.008 |
| 11 | Final synthesis (no-tools) | $0.014 | $0.013 | $0.013 | $0.012 | $0.014 | $0.013 |
| 12 | Selftest validation | $0.020 | $0.017 | $0.030 | $0.020 | $0.025 | $0.022 |

Run 4 step 8 is a cost outlier ($0.061 vs $0.029-0.031). Cause unknown.

### Per-Step Connect Times

Main session JSONL sidecars (`.epic/local/logs/*.jsonl`) are 0 bytes. This is not a
regression — main session JSONLs were always empty during selftests because agent events
flow through the test's isolated `AgentEvents` instance, not the main session's. The
actual JSONL data is in `%TEMP%\epic_selftest_logs\task_research_cat2_*.jsonl` (populated
correctly, ~138KB each).

### Anomalies

1. **Explorer step regressed** (+3.2s avg, +15%). The prompt change ("do not write
   anything after calling submit_result") may cause the model to frontload more
   reasoning before the tool call. Explorer's pre-submit think time was already the
   dominant component (7.4s baseline avg). Needs per-turn timing from working JSONL
   logs to confirm.

2. **Run 5 gap grouping minimal output**: 2s duration with 122 output tokens (vs
   398-478 in other runs). The model produced a terse response. No impact on
   downstream quality (PASS).

3. **Main session JSONL sidecars empty**: Expected behavior during selftests (events
   flow through test's isolated `AgentEvents`, not main session's). Data is in temp
   dir JSONL files.

### Session Logs

| Run | Log file | JSONL sidecar |
|-----|----------|---------------|
| 1 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260221_215510.log` | empty |
| 2 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260221_215745.log` | empty |
| 3 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260221_220007.log` | empty |
| 4 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260221_220235.log` | empty |
| 5 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260221_220501.log` | empty |

---

## Post-Proposal 2: Agent Pool (5 runs, 2026-02-22)

Implemented `AgentPool` (`agent/pool.py`). Pre-spawns SDK clients at pipeline start
using `asyncio.Semaphore(2)` to limit concurrent subprocess spawns. Entries keyed by
string tags (hooks contain unhashable closures, preventing config hashing). Pipeline
steps acquire pre-connected clients; pool miss falls back to sync connect.

Changes: new `agent/pool.py`, extracted `build_ready_config()` from `query()` in
`agent/agent.py`, threaded `pool`/`pool_tag` through all pipeline functions in
`services/research.py`.

All runs **PASS**, category=2.

### Run Summary

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Avg | Median | StdDev |
|---|-------|-------|-------|-------|-------|-----|--------|--------|
| Wall time (s) | 116 | 117 | 119 | 127 | 122 | 120 | 119 | 4 |
| Pipeline total (s) | 93 | 92 | 96 | 100 | 99 | 96 | 96 | 3 |
| Pool warmup (s) | 8.6 | 8.4 | 8.6 | 9.0 | 8.6 | 8.6 | 8.6 | 0.2 |
| Pool hits | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 0 |
| Pool misses | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Tool calls | 36 | 35 | 37 | 32 | 35 | 35 | 35 | 2 |
| Sessions | 13 | 13 | 13 | 13 | 13 | 13 | 13 | 0 |
| Cost ($) | 0.36 | 0.38 | 0.36 | 0.42 | 0.42 | 0.39 | 0.38 | 0.03 |
| Findings len | 1298 | 1614 | 1583 | 1503 | 2008 | 1601 | 1583 | 245 |

**Wall time: 131s → 119s median (−9.2%). Cost: $0.30 → $0.38 median (+27%).**

Cost increase driven by gap count variance (3–7 gaps vs baseline's consistent 3).
Runs 4–5 with 6–7 gaps account for the $0.42 high end. Runs 1–3 with 3–4 gaps
cost $0.36–$0.38 — a ~$0.06 increase over baseline possibly from natural model
variance.

Session count increased from 12 to 13: pool warmup creates 6 clients (5 used +
1 unused, cleaned up at shutdown). Pool tags: `docstore_query`, `gap_analysis`,
`gap_grouping`, `exploration`, `gap_filter`, `synthesis`. `gap_filter` was not
needed in cat2 (no inter-group filtering triggered).

### Pool Warmup Behavior

`WARMUP_CONCURRENCY=2`: 6 clients spawned in 3 sequential rounds of 2 concurrent
connects.

```
Round 1: clients A+B  (~2.8s pair)
Round 2: clients C+D  (~2.9s pair)
Round 3: clients E+F  (~2.8s pair)
Total:   ~8.6s (3 rounds × ~2.9s/round)
```

Individual connect times within warmup: 2.2–3.0s (consistent with baseline 2.35s avg).
Pool hit rate: 100% (5/5) across all 5 runs. Zero pool misses.

**Initial failure at unbounded concurrency**: First test run used `asyncio.gather` with
no semaphore (all 6 in parallel). Result: 60.6s warmup, 1 client timeout ("Control
request timeout: initialize"), 166s wall time. Caused by resource contention from 6
concurrent Node.js subprocess spawns on Windows. Fixed with `WARMUP_CONCURRENCY=2`.

### Per-Step Timings (seconds, pipeline steps only)

Pipeline step boundaries differ from baseline. Steps 4+5 (reader + assessment) are
a single `docstore_query` step. Steps 8+9+10 (explorer + librarian + changelog)
are a single `exploration` step.

| Step | Pool | R1 | R2 | R3 | R4 | R5 | Avg | Med |
|------|------|-----|-----|-----|-----|-----|-----|-----|
| Pool warmup | — | 9 | 8 | 9 | 9 | 9 | 9 | 9 |
| docstore_query | hit | 29 | 18 | 25 | 23 | 20 | 23 | 23 |
| gap_analysis | hit | 6 | 7 | 6 | 6 | 6 | 6 | 6 |
| gap_grouping | hit | 4 | 5 | 5 | 4 | 6 | 5 | 5 |
| exploration | hit(1st) | 40 | 49 | 45 | 52 | 52 | 48 | 49 |
| synthesis | hit | 5 | 4 | 7 | 6 | 7 | 6 | 6 |
| **Pipeline total** | | **93** | **92** | **96** | **100** | **99** | **96** | **96** |

Pre-pipeline + validation overhead: 23–27s (median 23s). 3 pre-pipeline sessions +
validation session, all sync-connected.

**Exploration variance**: 40–52s, correlated with gap count (3–7 gaps). Each gap
spawns a separate sub-session. Only the first sub-session is a pool hit; subsequent
ones fall back to sync connect (~2.35s each).

### Per-Step Costs

| Step | R1 | R2 | R3 | R4 | R5 | Avg |
|------|------|------|------|------|------|------|
| CODEBASE.md gen | $0.010 | $0.019 | $0.017 | $0.010 | $0.008 | $0.013 |
| Classify | $0.042 | $0.045 | $0.051 | $0.054 | $0.042 | $0.047 |
| Info needs | $0.042 | $0.042 | $0.050 | $0.042 | $0.041 | $0.043 |
| docstore_query | $0.073 | $0.068 | $0.055 | $0.059 | $0.075 | $0.066 |
| gap_analysis | $0.030 | $0.019 | $0.041 | $0.041 | $0.043 | $0.035 |
| gap_grouping | $0.045 | $0.030 | $0.018 | $0.058 | $0.045 | $0.039 |
| exploration | $0.059 | $0.077 | $0.063 | $0.093 | $0.101 | $0.078 |
| synthesis | $0.028 | $0.050 | $0.048 | $0.043 | $0.041 | $0.042 |
| validation | $0.032 | $0.033 | $0.020 | $0.026 | $0.025 | $0.027 |
| **Total** | **$0.361** | **$0.383** | **$0.363** | **$0.425** | **$0.420** | **$0.390** |

### Anomalies

1. **Disconnect RuntimeError** (all 5 runs, 6 per run): "Attempted to exit cancel scope
   in a different task than it was entered in". Occurs during pool shutdown when
   disconnecting pre-warmed clients. Non-fatal — pool catches and logs, shutdown
   completes. The 6 errors correspond to the 6 pool-warmed clients.

2. **Cost increase**: $0.30 → $0.38 median (+27%). Partially explained by gap count
   variance (runs 4–5 have 6–7 gaps). Even at similar gap counts (runs 1–3), costs
   are ~$0.06 higher than baseline. Requires investigation — possibly longer system
   prompts from `build_ready_config()` or natural model variance.

3. **Exploration variance**: 40–52s (vs baseline steps 8+9+10 combined ~51s). The
   combined exploration step duration correlates with gap count: run 1 (3 gaps, 40s)
   vs run 5 (7 gaps, 52s).

### Session Logs

| Run | Log file |
|-----|----------|
| 1 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260222_122707.log` |
| 2 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260222_122926.log` |
| 3 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260222_123143.log` |
| 4 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260222_123403.log` |
| 5 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260222_123629.log` |

---

## Analysis

### Inter-step overhead

Sum of session medians (steps 1-11) vs selftest median wall time:

```
Session medians sum (1-11): 4+7+8+19+5+7+6+22+23+3+6 = 110s
Total median (selftest):    139s
Unaccounted:                 29s  (~21% of wall time)
Per-session avg:             29s / 11 sessions ≈ 2.6s
```

29 seconds spent between sessions. Breakdown:

| Component | Time | % of 29s |
|-----------|------|----------|
| SDK connect (sessions 1-11) | ~25.9s (11 × 2.35s) | 89% |
| Python processing + event emission | ~3s | 10% |
| Rounding | ~0.1s | <1% |

**SDK connection dominates**: 26s of 29s unaccounted, 19% of total 139s wall time.
Including session 12: 12 × 2.35s = 28.2s connect overhead, 18% of effective ~154s.

| Proposal | Sessions removed | Connect savings |
|----------|-----------------|-----------------|
| Merge steps 5+6 (assess + gaps) | 1 | 2.4s |
| Merge steps 2+3 (classify + needs) | 1 | 2.4s |
| Merge steps 5+6+7 (assess + gaps + grouping) | 2 | 4.7s |
| Pre-initialized agent pool (proposal 2) | 11 | 23-26s |

A pre-initialized pool (proposal 2) could move ~23-26s off the critical path.
Per-session config dir isolation (proposal 0) is implemented. Pool requires empirical
verification at scale. Session merges remain the simplest path to reduce connect overhead.

### Cost-vs-time pattern

Cost per second reveals what dominates each step's time:

| Step | Model | Avg time | Avg cost | $/second |
|------|-------|----------|----------|----------|
| 2 Classify | Opus | 7.3s | $0.046 | $0.006 |
| 3 Determine needs | Opus | 8.5s | $0.045 | $0.005 |
| 4 Doc store query | Haiku+tools | 18.2s | $0.033 | $0.002 |
| 8 Explorer | Haiku+tools | 20.8s | $0.041 | $0.002 |
| 9 Librarian | Haiku+tools | 24.2s | $0.033 | $0.001 |

Tool-using steps (4, 8, 9) are slow but cheap per second — time is in multi-turn
overhead and tool execution, not token generation. Opus steps (2, 3) are the inverse —
fast but expensive, dominated by LLM inference cost.

### Three slowest steps: per-tool-call analysis

Steps 4, 8, 9 account for 64s median (58% of in-session time, 46% of total wall time).
Each alone exceeds the "optimal" 10-15s estimate. Per-turn timing summaries and JSONL
sidecar logs provide exact think-vs-tool decomposition. Post-submit text metric measures
wasted generation directly.

#### Step 4: Doc Store Query (median 19s)

Queries `.epic/docs/` (2 files: CODEBASE.md, REQUIREMENTS.md) for information
relevant to the research question. Uses Haiku with Read/Grep/Glob tools scoped to the docs
directory.

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean |
|---|-------|-------|-------|-------|-------|------|
| Duration (ms) | 16400 | 19455 | 19486 | 18777 | 16711 | 18166 |
| Tool calls | 7 | 7 | 7 | 8 | 8 | 7.4 |
| Tool exec time (s) | ~2.0 | ~2.4 | ~2.3 | ~2.1 | ~2.1 | 2.2 |
| LLM think time (s) | ~11.0 | ~13.5 | ~13.7 | ~13.2 | ~11.1 | 12.5 |
| Think % of duration | 67% | 69% | 70% | 70% | 66% | 69% |
| Post-submit think (s) | ~3.5 | ~3.5 | ~3.5 | ~3.5 | ~3.5 | 3.5 |

Representative tool-call sequence (Run 3):

```
Read(think=274ms), Read(think=266ms), Read(think=246ms),
Glob(think=297ms), Grep(think=601ms), Grep(think=671ms),
submit_result(think=1458ms)
```

Tool execution: Read 0.1-0.5s, Glob 0.4s, Grep 0.4-0.7s. Post-submit text ~3.5s.

Observations:

1. **LLM think dominates** (69% of duration). Tool execution averages 0.3-0.4s per call.
2. **Redundant Grep-after-Read persists**. All runs read both doc files, then issue 2-3
   Grep calls on the same content.
3. **Optimal would be 3 calls**: Glob → Read (parallel) → submit_result. Current: 7-8 calls.
4. **Run 4 duplicate Grep**: same pattern issued twice — first with wrong parameter
   name (`"i": true`), second with correct (`"-i": true`). Cost ~1.2s.

#### Step 8: Explorer (median 22s)

Explores `src/` (1 file: error_handler.py, 13 lines). Uses Haiku with Read/Grep/Glob
tools, grep_scope filter blocks root-scoped Grep.

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean |
|---|-------|-------|-------|-------|-------|------|
| Duration (ms) | 23149 | 19458 | 16310 | 21510 | 23693 | 20824 |
| Tool calls | 7 | 6 | 4 | 7 | 9 | 6.6 |
| TOOL_REJECTED | 1 | 1 | 0 | 1 | 1 | 0.8 |
| Pre-submit think (s) | 6.6 | 6.3 | 6.2 | 8.4 | 9.3 | 7.4 |
| Post-submit think (s) | 3.7 | 3.4 | 4.0 | ~4.0 | 4.3 | 3.9 |

Per-turn timing (Run 3, cleanest — 4 calls, no rejections):

```
Read(think=280ms), Grep(think=282ms), Grep(think=313ms),
submit_result(think=6190ms)
```

Tool execution: Read 93ms, Grep 398-421ms. Post-submit text ~4.0s (320 tokens wasted).

Per-turn timing (Run 5, most verbose — 9 calls, 1 rejection):

```
Read(think=256ms), Grep(think=230ms), Grep(think=184ms),
Grep(think=279ms), Grep(think=599ms), Grep(think=426ms),
Grep(think=563ms), submit_result(think=7778ms)
```

Observations:

1. **Pre-submit composition dominates** (6.2-9.3s, mean 7.4s). The LLM composes
   structured findings before submit_result. 36% of average duration.
2. **TOOL_REJECTED in 4/5 runs**. Root-scoped Grep blocked by grep_scope filter.
   Each costs ~1.3s in recovery think time.
3. **Run 3 is near-optimal for this step**: Read → 2 Greps → submit (4 calls, 16s).
   True optimal is Read → submit (2 calls, ~8-10s estimated).
4. **Post-submit waste**: 3.4-4.3s of wasted text generation after submit_result in every
   run. ~320 tokens generated and discarded.

#### Step 9: Librarian Write (median 23s)

Writes explorer findings into `.epic/docs/`. Uses Haiku with Read/Write/Edit/Glob tools
scoped to docs directory.

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean |
|---|-------|-------|-------|-------|-------|------|
| Duration (ms) | 23021 | 21889 | 19656 | 26893 | 29445 | 24181 |
| Tool calls | 7 | 7 | 6 | 8 | 11 | 7.8 |
| Read calls | 3 | 3 | 3 | 3 | 3 | 3.0 |
| Glob calls | 1 | 1 | 1 | 0 | 1 | 0.8 |
| Write calls | 2 | 2 | 0 | 1 | 1 | 1.2 |
| Edit calls | 0 | 0 | 1 | 2 | 2 | 1.0 |
| Composition think (s) | 5.7 | 4.9 | 4.9 | 4.7 | 9.7 | 6.0 |
| Post-submit think (s) | 5.0 | 3.4 | 2.8 | ~4.0 | 3.9 | 3.8 |

Per-turn timing (Run 2):

```
Read(think=334ms), Read(think=261ms), Read(think=258ms),
Write(think=4865ms), Glob(think=968ms), Write(think=1036ms),
submit_result(think=710ms)
```

Tool execution: Read 0.1-0.8s, Write 0.1-0.5s, Edit 0.1-0.2s. All fast.

Observations:

1. **Document composition is the bottleneck** (4.7-9.7s, mean 6.0s). Most time spent
   composing document content before the first Write/Edit call.
2. **Run 5 outlier** (29.4s, 11 tool calls). Performed 3 extra verification Reads after
   writing, re-reading all docs to confirm changes. Cost ~2s extra tool exec plus think.
3. **Document naming non-determinism persists**. FINDINGS.md (R1, R2, R5), CODEBASE.md
   edit only (R3), ERROR_HANDLING.md (R4). Write prompt under-constrained.
4. **Scope violation in Run 4**: librarian attempted Read of `src/error_handler.py`,
   correctly blocked by document_scope filter.
5. **Post-submit waste**: 2.8-5.0s, mean 3.8s.

#### Cross-step patterns

Time decomposition across all three steps (averages from per-turn timing):

| Component | Step 4 | Step 8 | Step 9 | Total |
|-----------|--------|--------|--------|-------|
| LLM think between turns | ~9.0s | ~3.5s | ~4.0s | 16.5s |
| Composition/pre-submit think | ~3.5s | ~7.4s | ~6.0s | 16.9s |
| Post-submit think (waste) | ~3.5s | ~3.9s | ~3.8s | 11.2s |
| Tool execution | ~2.2s | ~1.7s | ~1.8s | 5.7s |
| **Total** | **~18.2s** | **~16.5s** | **~15.6s** | **~50.3s** |

Note: totals don't match session durations exactly due to connect overhead within step
boundaries, parallel call overlap, and measurement granularity.

LLM think accounts for **89%** of the combined time. Tool execution is **11%** (5.7s).

Post-submit waste total across three steps: ~11.2s. Pure waste — text generated after
the last tool result that is never captured by the output model. Eliminating it would
save ~11s per run.

#### Specific inefficiencies

1. **Redundant Grep-after-Read** (steps 4, 8): LLM reads files then Greps the same
   content. Costs 2-4 extra think-turn cycles per step.

2. **Pre-submit composition time** (steps 8, 9): ~7s composing structured output.
   Not reducible without faster inference or smaller output models.

3. **Post-submit final think** (all steps): ~3.5-4s wasted generation per session
   (baseline). Directly measured at ~11s across these three steps. Proposal 1
   (prompt instruction) reduced this — overall wall time dropped 5.7% — but
   per-step post-submit data is unavailable (JSONL sidecars empty in post-proposal-1 runs).

4. **TOOL_REJECTED cycles** (step 8): 80% of runs have a root-scoped Grep rejection.
   Prompt instructs against this but Haiku doesn't reliably follow.

5. **Document naming non-determinism** (step 9): Different document names per run.
   Write prompt under-constrained.

6. **Cached token ratios vary widely**. Explorer sessions show 77-92% cache hit ratios
   (system prompt reuse). No-tool sessions (classify, assess, gaps) show 0% caching.
   Tool-using sessions benefit from prompt prefix caching while think-only sessions do not.

7. **Librarian scope violations** (2/5 runs). Librarian attempted to access files
   outside `.epic/docs/` — once via Glob at project root, once via Read of source code.
   Both correctly blocked by scope filters. Prompt needs stronger constraints.

8. **Changelog factual errors** (all runs). Changelog description consistently
   describes "refactoring" when only research/documentation was performed. The changelog
   prompt receives the task scope which says "Refactor..." but the LLM conflates the
   task objective with the actual work done.

### Logging methodology

All ten logging improvements are active and confirmed working in the 2026-02-19 runs.
The JSONL sidecar and per-turn timing data eliminated the manual timestamp analysis that
was required for the previous baseline.

| ID | Description | Files changed |
|----|-------------|---------------|
| A | Connected event after `client.connect()` — splits connect vs first-token latency | `agent/agent.py` |
| B | Structured step boundary events (`StepStartedEvent`/`StepCompletedEvent`) | `events.py`, `event_emitter.py`, `agent/events.py`, `logging_emitter.py`, `services/research.py` |
| C | Pipeline timing summary at completion | `services/research.py` |
| D | JSONL sidecar log (`.jsonl` alongside `.log`) for `pandas`/`jq` analysis | `jsonl_emitter.py` (new), `epic.py`, `self_test.py` |
| E | Prompt char count on `ClaudeStartedEvent` (estimated token count) | `events.py`, `event_emitter.py`, `logging_emitter.py` |
| F | Per-turn timing summary (LLM think vs tool exec) at session end | `agent/agent.py` |
| G | Timing instrumentation in PreToolUse/PostToolUse hooks and MCP handlers | `agent/agent.py`, `document_store.py` |
| H | Parallel tool call batch detection and logging | `agent/agent.py` |
| I | Post-submit text metric (wasted generation after last tool call) | `agent/agent.py` |
| J | Preceding LLM text on `ToolRejectedEvent` (diagnose why model issues blocked calls) | `events.py`, `event_emitter.py`, `agent/events.py`, `agent/agent.py` |

See `docs/LOGGING_PROPOSALS_REFERENCE.md` for the original detailed proposals and rationale.

---

## Proposals

### 0. Per-session config directory isolation (low effort, high value — unlocks proposals 1+2)

**Status**: Implemented (2026-02-21). Verified: selftest PASS, 265 unit tests pass, ruff/mypy clean.

#### Problem

All sessions in a pipeline run share one `CLAUDE_CONFIG_DIR` at
`.epic/local/claudeconfig/`. The SDK writes session-specific state into this
directory (debug logs, shell-snapshots, statsig cache, lock files). Sharing it
between concurrent sessions causes contention — documented in GitHub issues
(claude-code #14100 auto-update race, #15608 config corruption,
claude-agent-sdk-python #513 lock contention + OOM). Even sequentially, leftover
state from session N can leak into session N+1.

Proposal 2 (agent pool) requires `CLAUDE_CONFIG_DIR` isolation per pool slot and
describes it as a separate concern. Making isolation per-session instead of
per-pool-slot is simpler — it falls out naturally from every `_connect()` call
and eliminates the pool's need for its own isolation logic.

#### Architecture (as implemented)

```
setup_epic_config_dir()          → creates .epic/local/claudeconfig/     [once at startup]
                                   sweeps leftover sessions/ dir
AgentConfigFactory.__init__()    → stores config_dir as config_dir_base  [factory.py:73]
AgentConfig.config_dir_base      → carries base path to _connect()       [config.py:64]
_connect()                       → creates sessions/<id>/, sets env      [agent.py:569-574]
_query_impl() finally            → cleanup_session_config_dir()          [agent.py:265]
```

```
.epic/local/claudeconfig/              # base dir (shared template, created once)
├── .claude.json                        # MCP server config (template)
├── .credentials.json                   # OAuth tokens (template)
└── sessions/                           # per-session dirs (ephemeral)
    ├── 001/                            # session 1 — created at _connect(), cleaned in finally
    │   ├── .claude.json                # copied from base
    │   └── .credentials.json           # copied from base
    ├── 002/                            # session 2
    └── ...
```

Each `_connect()` call creates a unique subdirectory under `sessions/` (monotonic
counter), copies the two template files (~1KB total), and sets `CLAUDE_CONFIG_DIR`
to that subdirectory. `_query_impl()`'s finally block removes the subdirectory
after disconnect.

#### Changes made (4 files, ~35 lines)

**A. `config_dir.py`** — Added per-session dir helpers + startup sweep

- `create_session_config_dir(base, session_id=None)`: Creates `base/sessions/<id>/`,
  copies `.claude.json` and `.credentials.json` from base. Auto-generates
  monotonic session IDs (`001`, `002`, ...) via `itertools.count`.
- `cleanup_session_config_dir(session_dir)`: `shutil.rmtree(session_dir, ignore_errors=True)`.
- `setup_epic_config_dir()` now sweeps leftover `sessions/` dir at startup.

**B. `config.py`** — Added `config_dir_base: Path | None = None` field

Carries the base config dir path on `AgentConfig`. `CLAUDE_CONFIG_DIR` is no
longer stored in `env` at factory level — it is set per-session in `_connect()`.

**C. `factory.py`** — Stores base path, not env var

Constructor stores `config_dir` as `config_dir_base` on `_default_config` instead
of setting `env["CLAUDE_CONFIG_DIR"]`. `configure_for_state()` preserves
`config_dir_base`. Propagation through `create_config()` is automatic via
`dataclasses.replace()`.

**D. `agent.py`** — Per-session dirs in connect/disconnect

`_connect()` returns `tuple[ClaudeSDKClient, Path | None]`. When
`config.config_dir_base` is set, creates a session dir and merges
`CLAUDE_CONFIG_DIR` into the env dict. `_query_impl()` unpacks the tuple and
calls `cleanup_session_config_dir(session_dir)` in its finally block.

#### What this unlocks

| Proposal | Simplification |
|----------|---------------|
| 1 (post-submit waste) | Killing a subprocess mid-stream has zero side effects on other sessions' config state |
| 2 (agent pool) | Pool slots need no special config dir logic — each `_connect()` naturally isolates. Pool implementation sketch simplifies: remove `CLAUDE_CONFIG_DIR` isolation from pool, remove config dir from pool key |
| Concurrent connects | Safe by default. No filesystem contention between sessions |
| Debugging | Session dirs can optionally be preserved (skip cleanup) for post-mortem inspection |

#### Risks (observed)

- **Disk I/O**: Two file copies per session (~12 per pipeline run, <1KB each). Negligible.
- **Cleanup failure**: If `shutil.rmtree` fails (SDK subprocess didn't exit cleanly,
  file still locked), the session dir persists as orphan. Acceptable — `sessions/`
  is swept on next startup.
- **Stale sessions dir**: Startup sweep in `setup_epic_config_dir()` removes
  `sessions/` if it exists from a previous run. Implemented.

### 1. Eliminate post-submit waste (low effort, high value)

**Status**: Implemented (2026-02-21). **Result**: 139s → 131s median (−5.7%), cost
unchanged at $0.30.

Every tool-using session generates text after the final `submit_result` call. This
text is never captured — pure waste. Measured at ~11s across steps 4, 8, 9 in the
baseline (~8% of wall time).

#### Root cause

After the model calls `submit_result`, the SDK executes the MCP tool handler (a no-op
returning `{}`), sends the tool result back to Claude, and Claude generates a follow-up
text response. The streaming loop continues consuming this wasted text.

#### Implementation: prompt instruction

Added "This tool call ends the session. Do not write anything after calling it." to the
`submit_result` prompt augmentation (`agent.py:242`). One line. The model reduces or
eliminates post-submit generation.

#### Why background draining is infeasible

Breaking out of the stream loop early (to return the captured result while draining the
remainder in the background) would save the remaining ~1-2s per session. However, the
SDK's `receive_response()` returns an `AsyncGenerator` backed by an anyio
`MemoryObjectReceiveStream` inside a structured concurrency task group. There is no way
to consume this stream outside its owning cancel scope:

- `asyncio.create_task()` escapes anyio's task group — triggers `CancelledError`
- A separate thread cannot consume anyio streams (not thread-safe, loop-bound)
- `run_coroutine_threadsafe()` runs on the same loop but outside the task group scope

The SDK would need to expose a detach/drain API or deliver `ResultMessage` metrics
earlier. Neither exists today. The prompt instruction captures most of the benefit.

### 2. Pre-initialized agent pool (medium effort, high value)

**Status**: Implemented (2026-02-22). **Result**: 131s → 119s median (−9.2%), cost
$0.30 → $0.38 (gap count variance). Pool warmup 8.6s with `WARMUP_CONCURRENCY=2`.

**Prerequisite**: Proposal 0 (per-session config dirs) — **done**. Each `_connect()`
call creates an isolated session dir. Pool slots need no special `CLAUDE_CONFIG_DIR`
isolation. The pool key no longer includes config dir concerns.

**Empirical test (2026-02-21)**: Two fresh `ClaudeSDKClient` instances connecting via
`asyncio.gather` both succeed concurrently:

| Test | Client 0 | Client 1 | Wall time |
|------|----------|----------|-----------|
| Sequential (same config dir) | 2.12s | 2.12s | ~4.2s |
| Parallel (same config dir) | 2.45s | 2.47s | ~2.5s |
| Parallel (isolated config dirs) | 2.45s | 2.38s | ~2.5s |

Both shared and isolated `CLAUDE_CONFIG_DIR` worked for fresh concurrent connects. The
original failure (2026-02-21 background drain attempt) was likely caused by an active
streaming subprocess holding locks, not by a fundamental concurrency limitation.

For sustained concurrent use (pool with background refill), per-session
`CLAUDE_CONFIG_DIR` isolation is required — provided by proposal 0. Known risks from
GitHub issues:
- claude-code #14100: concurrent instances cause version downgrades (auto-update race)
- claude-code #15608: config file corruption under concurrent writes
- claude-agent-sdk-python #513: lock contention + OOM in multi-agent environments

These may require pinning the Claude Code version and making config dirs read-only
after initial setup.

#### Original problem (still valid)

SDK subprocess connect takes ~2.35s per session, totalling ~26s across 12 sessions (19%
of wall time). The connect time is remarkably uniform (2.23–2.89s range) regardless of
MCP server configuration — the bottleneck is Node.js subprocess spawn + Claude Code
initialization, not MCP server init. (Perplexity MCP is only added for `Tools.WEB`
sessions, yet non-WEB sessions show identical connect times.)

A persistent connection is not viable: sessions must be isolated (no shared conversation
history) for both context size and review integrity (a review agent must not see
implementation reasoning). The Claude Agent SDK has no mechanism to reuse a subprocess
while clearing conversation history.

#### Approach

Pre-spawn SDK subprocesses so they are ready
when a query arrives. When a query is made, dequeue an initialized client from the pool
and start initializing a replacement. The pool maintains a target size so clients are
ready before they're needed.

This moves the ~2.35s connect cost off the critical path for all sessions except the
very first (and any that exhaust the pool).

#### Pool keying

`_connect()` builds `ClaudeAgentOptions` from `AgentConfig`. Some parameters are
query-specific and cannot be known at pre-spawn time. The pool key must capture the
parameters that affect subprocess initialization, while query-specific parameters must
either be deferred or factored out.

Parameters that affect SDK subprocess init (pool key):
- `model` — determines which model the subprocess targets
- `tools` (resolved built-in list) — affects SDK tool setup
- `mcp_servers` — MCP servers initialized at connect time
- `permission_mode` — set at subprocess creation
- `system_prompt` — preset vs custom, content
- `cwd` — working directory
- `env` — environment variables (excluding `CLAUDE_CONFIG_DIR`, which is per-session via proposal 0)

Parameters that are query-specific (must NOT be in pool key):
- `can_use_tool` — varies per query (different scope filters)
- `hooks` — derived from `can_use_tool`, varies per query

Note: `output_model` creates a per-query `submit_result` MCP server with a typed
schema. This is included in the pool key (see below).

#### Pool key includes output_model

The pool key includes the `output_model` class. Each distinct output model produces a
`submit_result` MCP server with the exact typed schema, so the model sees correct field
names and types at the tool level.

The research pipeline uses a small set of output models (ExplorationResult,
GapAnalysisResult, DocumentStoreQueryResult, etc.), so pool fragmentation is bounded
and predictable. The pipeline knows its step sequence at startup — warmup pre-spawns
the exact pool key variants needed.

**Hooks and can_use_tool**: These are registered at connect time via `ClaudeAgentOptions`.
If they cannot be changed post-connect, the pool key must include the hook configuration.
In practice, the hook variations are small: explorer sessions use a project scope filter,
librarian sessions use a document scope filter, and no-tool sessions have no hooks. This
maps to 3-4 pool key variants.

#### Implementation sketch

```python
class AgentPool:
    """Pre-spawned SDK client pool, keyed by configuration type."""

    def __init__(self, target_size: int = 3):
        self._target_size = target_size
        # key → list of (ClaudeSDKClient, AgentConfig)
        self._pool: dict[PoolKey, list[ClaudeSDKClient]] = {}
        self._spawn_tasks: set[asyncio.Task] = set()

    async def acquire(self, config: AgentConfig) -> ClaudeSDKClient:
        """Get a pre-initialized client, or connect synchronously if pool empty."""
        key = self._make_key(config)
        if self._pool.get(key):
            client = self._pool[key].pop()
            self._ensure_pool_size(key, config)  # start refill
            return client
        # Pool miss — connect synchronously (cold start)
        return await _connect(config)

    async def release(self, client: ClaudeSDKClient) -> None:
        """Disconnect a used client. Clients are not reused."""
        await client.disconnect()

    def _ensure_pool_size(self, key: PoolKey, config: AgentConfig) -> None:
        """Spawn replacement clients in background if pool below target."""
        current = len(self._pool.get(key, []))
        for _ in range(self._target_size - current):
            task = asyncio.create_task(self._spawn_to_pool(key, config))
            self._spawn_tasks.add(task)
            task.add_done_callback(self._spawn_tasks.discard)

    async def _spawn_to_pool(self, key: PoolKey, config: AgentConfig) -> None:
        """Spawn a client and add to pool."""
        client = await _connect(config)
        self._pool.setdefault(key, []).append(client)

    async def warmup(self, configs: list[AgentConfig]) -> None:
        """Pre-populate pool before pipeline starts."""
        tasks = []
        for config in configs:
            key = self._make_key(config)
            for _ in range(self._target_size):
                tasks.append(self._spawn_to_pool(key, config))
        await asyncio.gather(*tasks, return_exceptions=True)

    async def shutdown(self) -> None:
        """Disconnect all pooled clients."""
        for clients in self._pool.values():
            for client in clients:
                await client.disconnect()
        self._pool.clear()
```

#### Pipeline integration

The research pipeline knows its step sequence. Before step 1, call
`pool.warmup(configs)` with the known config variants. The configs can be
pre-built from `AgentConfigFactory` using the same parameters each step will use,
minus the query-specific fields.

```
Pipeline start:
  pool.warmup([haiku_tools_config, haiku_notool_config, opus_notool_config])
                     ↓ spawns 3×3 = 9 clients in parallel (~2.5s wall time)

Step 1: client = pool.acquire(haiku_tools_config)  → instant (from pool)
        ... query ...
        pool.release(client)

Step 2: client = pool.acquire(opus_notool_config)   → instant (from pool)
        pool refills 1× opus_notool in background
        ...
```

With 3 pool key variants and target_size=3, warmup spawns 9 clients in parallel.
Wall time for warmup: ~2.5s (parallel connect verified). Total connect overhead moves
from ~26s sequential to ~2.5s parallel at pipeline start.

Note: 9 concurrent connects have not been tested (only 2). Contention may increase
with higher parallelism. Test with actual pool target_size before committing.

#### Considerations

- **Config dir isolation** (solved by proposal 0): Each `_connect()` call creates its
  own session config dir. The pool needs no special isolation logic — concurrent
  `connect()` calls each get a unique `CLAUDE_CONFIG_DIR` automatically.
- **Auto-update race** (risk): Concurrent subprocesses may race on Claude Code version
  updates (claude-code #14100). Mitigate by pinning version or making base config dir
  read-only after initial setup.
- **Memory**: Each idle Node.js subprocess uses ~50-100MB. 9 idle clients ≈ 450-900MB.
  Acceptable for a development tool, but the target_size should be configurable.
- **Subprocess lifetime**: Need to verify idle SDK subprocesses don't timeout or get
  reaped. If they do, the pool needs a health check before returning clients.
- **Error handling**: If a spawned client fails during warmup, the pool falls back to
  synchronous connect on acquire. No pipeline failure from pool issues.
- **Cleanup**: `pool.shutdown()` in pipeline finally block to kill all idle subprocesses.

#### Savings estimate (actual)

Measured: 131s → 119s median (−12s, −9.2%). Pool warmup at `WARMUP_CONCURRENCY=2`
takes 8.6s for 6 clients. 5 pool hits save ~11.75s of sequential connect (5 × 2.35s).
Net connect savings: ~3s (11.75s saved − 8.6s warmup). Remaining ~9s improvement
attributed to session overhead reduction and natural variance.

Original estimate of 23–26s assumed all 12 sessions would use the pool. In practice,
only 5 pipeline steps use pool hits. Pre-pipeline steps (3), reader sessions,
exploration sub-sessions beyond the first, and validation all connect synchronously.

### 3. Opus→Sonnet for steps 2+3 (low effort, medium value)

Steps 2 (`_determine_project_needs`) and 3 (`_determine_web_needs`) use Opus ($0.097
combined, 14s combined). These steps decide what information the explorer and web
searcher will pursue — they gate all downstream work.

The output structure is simple (flat list of `{need, rationale}`), but the judgment
matters: a false positive wastes an entire exploration session (~20s + cost), and a
false negative means synthesis misses critical information. This is strategic planning,
not simple classification.

Opus→Haiku is too large a quality drop for a gating step. Opus→Sonnet is defensible:
Sonnet has sufficient reasoning for "given this task, what do I need to know?" decisions,
while costing ~5x less than Opus per token. The output is a short structured list, not
extended reasoning — Sonnet's strength.

Approach: switch to Sonnet, run N selftest iterations, compare info-need lists against
Opus baseline for missed needs and unnecessary needs. If quality holds, keep Sonnet.
If classification degrades (missed needs causing synthesis gaps), revert.

### 4. Prompt compliance improvements (low effort, low-medium value)

Four distinct prompt issues identified in the analysis:

1. **Explorer root-scoped Grep** (inefficiency 4): 80% of runs attempt a Grep at project
   root despite the prompt instructing otherwise. Each rejection costs ~1.3s in recovery
   think time. Could try stronger wording, few-shot examples, or assistant turn pre-fill.

2. **Librarian scope violations** (inefficiency 7): 2/5 runs attempted file access outside
   `.epic/docs/` (Glob at root, Read of source code). Correctly blocked by filters, but
   wastes a turn cycle. Prompt needs stronger scope constraints.

3. **Librarian document naming** (inefficiency 5): Non-deterministic document names across
   runs (FINDINGS.md, EPIC.md, ERROR_HANDLING.md, etc.). Write prompt should specify
   naming conventions or exact target documents.

4. **Changelog factual errors** (inefficiency 8): Changelog describes "refactoring" in all
   runs when only research/documentation was performed. The prompt receives the task scope
   ("Refactor the handle_error function...") and the LLM conflates the task objective with
   the actual work done. Fix: separate task objective from work-performed description in
   the changelog prompt.

### 5. Merge Assess + Gaps (steps 5+6) (low effort, low value)

### Problem

Steps 5 and 6 are separate Haiku sessions that could be one:

- **Step 5** (`_query_document_store`, line 421): Takes raw docstore findings from
  `reader.query()`, asks Haiku to assess completeness. Returns `DocumentStoreQueryResult`
  with structured `DocumentMatch` entries (found, completeness, content, missing_aspects).
- **Step 6** (`_identify_gaps`, line 470): Takes the structured matches from step 5, formats
  them back into text, asks Haiku whether research is sufficient and what gaps remain.
  Returns `GapAnalysisResult` (gaps list + sufficient flag).

Step 6 receives step 5's output, but the information flow is text → structured → text →
structured. The intermediate structuring (step 5) adds a session without adding information
that couldn't be produced in a single pass.

Saves ~6s + 1 session. Benefits all research tasks (not just small projects).

### Current data flow

```
reader.query(question)           → QueryResult { extract, sources }      [step 4: tool-using session]
  ↓
agent_query(assessment_prompt)   → DocumentStoreQueryResult { matches[] } [step 5: no-tools session]
  ↓
  ├─→ _identify_gaps(matches)    → GapAnalysisResult { gaps[], sufficient } [step 6: no-tools session]
  └─→ synthesis (line 348)       → uses matches[].content as pre-existing knowledge
```

### Downstream consumers of step 5 output

`DocumentStoreQueryResult` and `DocumentMatch` are only used in `services/research.py`:

1. **Line 348** (synthesis): `"\n\n".join(m.content for m in doc_results.matches if m.content)`
   — extracts relevant content for final synthesis prompt
2. **Line 440-444** (gap analysis): formats matches as text for step 6 prompt

Neither consumer requires the intermediate structured form. Line 348 needs relevant text
(available from `reader.query().extract`). Line 440-444 would be eliminated by the merge.

### Implementation approaches

#### Approach A: Eliminate assessment, pass raw findings to gap analysis (recommended)

Remove the `agent_query` call from `_query_document_store()` entirely. The function becomes
a thin wrapper returning raw `QueryResult` from `reader.query()`. Expand `_identify_gaps()`
to work directly with the raw findings text.

Changes:
- `_query_document_store()` → returns `QueryResult` directly (no agent_query)
- `_identify_gaps()` → takes `QueryResult.extract` (text) instead of `DocumentStoreQueryResult`
- Delete `DocumentStoreQueryResult` and `DocumentMatch` models
- Synthesis (line 348) → uses `QueryResult.extract` instead of `matches[].content`

New data flow:
```
reader.query(question)           → QueryResult { extract, sources }      [step 4: tool-using session]
  ↓
  ├─→ _identify_gaps(extract)    → GapAnalysisResult { gaps[], sufficient } [merged step 5+6]
  └─→ synthesis                  → uses extract as pre-existing knowledge
```

Pros:
- Deletes one function's agent_query, two model classes, and the text→struct→text round-trip
- Gap analysis prompt is self-contained: "here are the findings, are they sufficient, what's missing?"
- `reader.query()` already filters for relevance (it's asked for "All information relevant to: {question}")
- Synthesis receives the same content (reader.query already extracts relevant text)

Cons:
- Gap analysis works from unstructured text instead of pre-assessed completeness levels.
  In practice this is fine — Haiku can assess completeness and identify gaps in one pass.
- Synthesis receives `reader.query().extract` (all relevant findings) instead of
  assessment-filtered content. Minor difference; synthesis prompt already says "use ONLY
  relevant information."

#### Approach B: Combined assessment + gap analysis in one agent_query

Keep the assessment structure but produce it alongside gaps in a single call. Create a
combined output model. Replace the two sequential `agent_query` calls with one.

Changes:
- New model `AssessmentAndGaps` combining `DocumentMatch` fields + `GapAnalysisResult` fields
- New function `_assess_and_identify_gaps()` with merged prompt
- Delete separate `_query_document_store()` agent_query and `_identify_gaps()`
- `_query_document_store()` still calls `reader.query()` and returns raw `QueryResult`

Pros:
- Preserves structured `DocumentMatch` assessment for any future consumers
- Prompt is a natural extension: "assess these findings, then identify gaps"

Cons:
- Larger output model (structured matches + gaps + sufficient flag)
- More complex prompt — two tasks in one
- Preserves models (`DocumentMatch`) that currently have no consumer besides the deleted step 6
- Over-engineers: keeps structure "just in case" when no current code needs it

Saves ~6s + 1 session (~4% of wall time).

### 6. Session elimination/merge opportunities (medium effort, medium-high value)

12 sessions is a lot. Beyond the 5+6 merge above, are there other sessions that could
be eliminated or combined? E.g.:
- Could steps 2+3 (both Opus, sequential, no tools) be one call?
- Could step 1 (CODEBASE.md generation) be cached or skipped for small repos?
- Could steps 5+6+7 (assess, gaps, grouping — all no-tools Haiku) be one session?

### 7. Parallelization opportunities (medium-high effort, medium-high value)

Are any steps independent? If classification (steps 2+3) could run in parallel with
the doc store query (step 4), that saves ~14s. Requires checking data dependencies.

### 8. Reduce redundant Grep-after-Read (medium effort, low-medium value)

Steps 4 and 8 both exhibit a pattern where the LLM reads files, then issues Grep calls
on the same content it already has in context. Costs 2-4 extra think-turn cycles per step.
The doc store query (step 4) reads both doc files then Greps them; the explorer reads
`error_handler.py` then Greps `src/`.

Possible approaches:
- Prompt tuning: instruct the model not to Grep content it has already Read
- Tool filtering: if all files in a directory have been Read, suppress Grep on that directory
- Reduce available tools: for small file sets, provide only Read + submit (no Grep/Glob)
