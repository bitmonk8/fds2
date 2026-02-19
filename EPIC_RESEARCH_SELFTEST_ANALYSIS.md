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

## Current Baseline (5 runs, 2026-02-18)

All runs **PASS**, category=2. Low variance across runs.

### Run Summary

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Avg | Median | StdDev |
|---|-------|-------|-------|-------|-------|-----|--------|--------|
| Wall time (s) | 156 | 142 | 152 | 140 | 153 | 149 | 152 | 7 |
| Tool calls | 39 | 35 | 36 | 33 | 37 | 36 | 36 | 2 |
| Sessions | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 0 |
| Cost ($) | 0.32 | 0.33 | 0.32 | 0.29 | 0.30 | 0.31 | 0.32 | 0.02 |
| Findings len | 2286 | 1739 | 2296 | 1438 | 1811 | 1914 | 1811 | 359 |

### Gap to Optimal (using medians)

| | Optimal | Median | Ratio |
|---|---------|--------|-------|
| Tool calls | 4 (read, grep, record, extract) | 36 | 9x |
| Explorer sessions | 1 | 1 | 1x |
| Librarian sessions | 1 | 1 | 1x |
| Wall time | ~10-15s | ~152s | 10-15x |
| Cost | ~$0.01-0.02 | ~$0.32 | 16-32x |

### Per-Step Timings (all 5 runs)

| # | Step | Model | R1 | R2 | R3 | R4 | R5 | Avg | Med |
|---|------|-------|-----|-----|-----|-----|-----|-----|-----|
| 1 | CODEBASE.md generation | Haiku | 4s | 6s | 4s | 5s | 4s | 4.3s | 4s |
| 2 | Classify research needs | Opus | 7s | 6s | 6s | 5s | 7s | 6.2s | 6s |
| 3 | Determine project info needs | Opus | 8s | 7s | 9s | 9s | 7s | 7.9s | 8s |
| 4 | Doc store query (Read) | Haiku | 17s | 18s | 19s | 16s | 15s | 17.0s | 17s |
| 5 | Assess findings sufficiency | Haiku | 7s | 5s | 5s | 5s | 6s | 5.6s | 5s |
| 6 | Identify gaps | Haiku | 7s | 7s | 7s | 6s | 7s | 6.9s | 7s |
| 7 | Gap grouping (source tags) | Haiku | 4s | 5s | 5s | 5s | 7s | 5.2s | 5s |
| 8 | Explorer (sole explorer) | Haiku | 29s | 21s | 24s | 23s | 28s | 25.1s | 24s |
| 9 | Write librarian (batch) | Haiku | 21s | 18s | 24s | 19s | 28s | 21.9s | 21s |
| 10 | Changelog | Haiku | 2s | 3s | 2s | 2s | 2s | 2.3s | 2s |
| 11 | Final synthesis (no-tools) | Haiku | 7s | 6s | 5s | 7s | 5s | 5.9s | 6s |
| 12 | Selftest validation | Haiku | 18s | 13s | 14s | 10s | 10s | 12.8s | 13s |

No step exceeds 2x its median in any run. Step 12 is test-only (selftest validates
findings via a docstore read). In production the pipeline ends at step 11.

### Per-Step Costs (all 5 runs)

| # | Step | R1 | R2 | R3 | R4 | R5 | Avg |
|---|------|------|------|------|------|------|------|
| 1 | CODEBASE.md generation | $0.019 | $0.018 | $0.017 | $0.010 | $0.010 | $0.015 |
| 2 | Classify research needs | $0.053 | $0.042 | $0.052 | $0.051 | $0.042 | $0.048 |
| 3 | Determine project info needs | $0.049 | $0.042 | $0.060 | $0.043 | $0.051 | $0.049 |
| 4 | Doc store query (Read) | $0.033 | $0.034 | $0.031 | $0.032 | $0.032 | $0.033 |
| 5 | Assess findings sufficiency | $0.019 | $0.012 | $0.011 | $0.012 | $0.012 | $0.013 |
| 6 | Identify gaps | $0.019 | $0.022 | $0.021 | $0.019 | $0.012 | $0.019 |
| 7 | Gap grouping (source tags) | $0.010 | $0.012 | $0.020 | $0.019 | $0.015 | $0.015 |
| 8 | Explorer | $0.030 | $0.038 | $0.029 | $0.030 | $0.040 | $0.033 |
| 9 | Write librarian (batch) | $0.030 | $0.027 | $0.031 | $0.028 | $0.035 | $0.030 |
| 10 | Changelog | $0.007 | $0.009 | $0.007 | $0.009 | $0.007 | $0.008 |
| 11 | Final synthesis (no-tools) | $0.013 | $0.017 | $0.015 | $0.014 | $0.017 | $0.015 |
| 12 | Selftest validation | $0.035 | $0.056 | $0.027 | $0.022 | $0.022 | $0.032 |

### Explorer Behavior (all 5 runs)

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 |
|---|-------|-------|-------|-------|-------|
| Lines | 545-710 | 566-701 | 560-716 | 552-699 | 555-703 |
| Wall time | 29s | 21s | 24s | 23s | 28s |
| Tool calls | 10 | 6 | 6 | 7 | 9 |
| Read (absolute) | 1 | 1 | 1 | 1 | 2 |
| Read failures | 0 | 0 | 0 | 0 | 0 |
| Task sub-agents | 0 | 0 | 0 | 0 | 0 |
| Doc store calls | 0 | 0 | 0 | 0 | 0 |
| TOOL_REJECTED | 0 | 1 | 1 | 1 | 1 |

All Reads use absolute paths (constructed from project root in prompt). TOOL_REJECTED
events are the grep_scope filter correctly blocking root-scoped Grep calls.

### Session Logs

| Run | Log file |
|-----|----------|
| 1 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260218_230917.log` |
| 2 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260218_231432.log` |
| 3 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260218_231439.log` |
| 4 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260218_231445.log` |
| 5 | `%TEMP%\epic_selftest_logs\task_research_cat2_20260218_231451.log` |

---

## Analysis

### Inter-step overhead

Sum of step medians vs total median wall time:

```
Step medians sum: 4+6+8+17+5+7+5+24+21+2+6+13 = 118s
Total median:     152s
Unaccounted:       34s  (~22% of wall time)
Per-step avg:      34s / 12 steps ≈ 2.8s
```

34 seconds spent between steps — more than any individual step except the explorer.
This is session startup, Python processing, prompt construction, or network latency.
Reducing session count is potentially the single biggest lever.

### Cost-vs-time pattern

Cost per second reveals what dominates each step's time:

| Step | Model | Avg time | Avg cost | $/second |
|------|-------|----------|----------|----------|
| 2 Classify | Opus | 6.2s | $0.048 | $0.008 |
| 3 Determine needs | Opus | 7.9s | $0.049 | $0.006 |
| 4 Doc store query | Haiku+tools | 17.0s | $0.033 | $0.002 |
| 8 Explorer | Haiku+tools | 25.1s | $0.033 | $0.001 |
| 9 Librarian | Haiku+tools | 21.9s | $0.030 | $0.001 |

Tool-using steps (4, 8, 9) are slow but cheap per second — time is in multi-turn
overhead and tool execution, not token generation. Opus steps (2, 3) are the inverse —
fast but expensive, dominated by LLM inference cost.

### Three slowest steps

Steps 4, 8, 9 account for 62s median (53% of in-step time, 41% of total wall time).
Each alone exceeds the "optimal" 10-15s estimate. These are the primary targets for
per-step optimization.

---

## Investigation Proposals

### 1. ~~Measure session startup overhead~~ → See Investigation Results §1

### 2. ~~Analyze the 3 slowest steps from logs~~ → See Investigation Results §2

### 3. Session elimination/merge opportunities (medium value)

12 sessions is a lot. Beyond the 5+6 merge below, are there other sessions that could
be eliminated or combined? E.g.:
- Could steps 2+3 (both Opus, sequential, no tools) be one call?
- Could step 1 (CODEBASE.md generation) be cached or skipped for small repos?
- Could steps 5+6+7 (assess, gaps, grouping — all no-tools Haiku) be one session?

### 4. Parallelization opportunities (medium value)

Are any steps independent? If classification (steps 2+3) could run in parallel with
the doc store query (step 4), that saves ~14s. Requires checking data dependencies.

### 5. Opus→Haiku for steps 2+3 (low effort, medium value)

Steps 2+3 use Opus ($0.097 combined, 14s combined). If Haiku can handle classification
with acceptable accuracy, that cuts cost ~30% and likely shaves time.

### 6. Merge Assess + Gaps (steps 5+6)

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

Saves ~6s + 1 session (~4% of wall time). Deprioritized relative to proposals 1-3
which target larger portions of the overhead.

---

## Investigation Results

### 1. Session Startup Overhead (Measured)

**Goal**: Parse logs to extract timestamps between "step N ends" and "step N+1 first
API call." Determine whether the ~2.8s/step average overhead is SDK startup, Python
processing, prompt construction, or network latency. If SDK startup dominates, reducing
session count is the top priority.

#### Methodology

Parsed millisecond timestamps from selftest logs (runs 1, 2, 5). For each of the 12
steps, extracted four timestamps:

1. `LOG [DEBUG]: Creating Claude SDK client...` — Python enters `_connect()`
2. `LOG [DEBUG]: Connecting to Claude Code...` — `await client.connect()` begins
3. `CLAUDE_STARTED:` — first LLM response arrives (connection complete + prompt sent)
4. `LOG [DEBUG]: Disconnecting from Claude Code...` — `await client.disconnect()` begins

"Connect time" = timestamp 3 minus timestamp 2 (the `client.connect()` + initial API
roundtrip). "Inter-step gap" = timestamp 1 of step N+1 minus `CLAUDE_COMPLETED` of
step N.

#### Per-Step Connect Times (seconds)

| Step | Run 1 | Run 2 | Run 5 | Avg |
|------|-------|-------|-------|-----|
| 1 CODEBASE.md | 2.31 | 2.21 | 2.22 | 2.25 |
| 2 Classify | 2.23 | 2.22 | 2.47 | 2.31 |
| 3 Info needs | 2.26 | 2.10 | 2.15 | 2.17 |
| 4 Doc store query | 2.26 | 2.39 | 2.18 | 2.27 |
| 5 Assess findings | 2.31 | 2.20 | 2.34 | 2.28 |
| 6 Identify gaps | 2.24 | 2.34 | 2.08 | 2.22 |
| 7 Gap grouping | 2.15 | 2.66 | 2.50 | 2.44 |
| 8 Explorer | 2.35 | 2.44 | 2.10 | 2.30 |
| 9 Librarian write | 2.24 | 2.10 | 2.29 | 2.21 |
| 10 Changelog | 2.21 | 2.14 | 2.11 | 2.15 |
| 11 Synthesis | 2.16 | 2.42 | 2.12 | 2.23 |
| 12 Selftest validation | 2.24 | 2.43 | 2.18 | 2.28 |
| **Total** | **26.96** | **27.65** | **26.74** | **27.12** |
| **Per-step avg** | **2.25** | **2.30** | **2.23** | **2.26** |

Connect time is remarkably consistent: 2.08–2.66s, mean 2.26s, no trend across steps.
This is a fixed per-session cost, not network-dependent.

#### Overhead Breakdown

For the 34s "unaccounted" time (median wall 152s minus step medians sum 118s):

| Component | Time | % of 34s |
|-----------|------|----------|
| SDK connect (`client.connect()`) | ~27s (12 × 2.26s) | 79% |
| Disconnect (`client.disconnect()`) | ~0.4s (12 × 0.035s) | 1% |
| Python processing between steps | ~0.6s (12 × 0.05s) | 2% |
| Rounding in step medians | ~3–4s | 10–12% |
| Other (event emission, logging I/O) | ~2–3s | 6–9% |

**SDK connection dominates**: 27s of 34s unaccounted, 18% of total 152s wall time.
Python processing between steps is negligible (<1s total). The `_connect()` function
at `agent/agent.py:396` creates a new `ClaudeSDKClient` and calls `await client.connect()`
which spawns a subprocess — this 2.26s fixed cost is the subprocess spawn + initialization.

#### Implications

Eliminating N sessions saves N × 2.26s from connect alone. Current proposals:

| Proposal | Sessions removed | Connect savings |
|----------|-----------------|-----------------|
| Merge steps 5+6 (assess + gaps) | 1 | 2.3s |
| Merge steps 2+3 (classify + needs, both Opus) | 1 | 2.3s |
| Merge steps 5+6+7 (assess + gaps + grouping) | 2 | 4.5s |
| Persistent connection (reuse across steps) | 11 | 24.9s |

A persistent connection would reduce the 34s overhead to ~7s — saving 27s (18% of wall
time). This is the single highest-value optimization available.

#### Log-Derived Step Timeline (Run 1, representative)

All times in seconds from log start (23:09:17.376).

```
 0.0 ──┬── SDK connect ──── 2.3s ──┬── Step 1: CODEBASE.md gen ── 3.7s ──┐
       │                           │                                      │
 6.0 ──┤  0.04s gap                                                       │
 6.1 ──┬── SDK connect ──── 2.2s ──┬── Step 2: Classify ──────── 7.4s ──┐│
       │                           │                                     ││
15.7 ──┤  0.1s gap                                                       ││
15.8 ──┬── SDK connect ──── 2.3s ──┬── Step 3: Info needs ────── 7.5s ──┐││
       │                           │                                    │││
25.6 ──┤  0.04s gap                                                     │││
25.6 ──┬── SDK connect ──── 2.3s ──┬── Step 4: Doc store ─────── 16.5s ┐│││
...                                                                     ││││
```

Pattern repeats for all 12 steps. The ~2.3s connect blocks are visible as dead time
between every pair of steps.

### 2. Three Slowest Steps — Per-Tool-Call Analysis

**Goal**: Parse TOOL_USE/TOOL_RESULT timestamp pairs from the 5 baseline runs for steps
4, 8, 9. Decompose each step's wall time into LLM think time vs tool execution time.
Identify wasted tool calls, behavioral patterns, and optimization targets.

#### Methodology

For each step in each run, extracted every TOOL_USE and TOOL_RESULT timestamp from the
selftest logs. Computed:
- **Tool execution time** = TOOL_RESULT timestamp − TOOL_USE timestamp
- **LLM think time** = gap between last TOOL_RESULT of turn N and first TOOL_USE of turn N+1
- **Initial think** = CLAUDE_STARTED to first TOOL_USE
- **Final think** = last TOOL_RESULT to CLAUDE_COMPLETED

Parallel tool calls (multiple TOOL_USE before any TOOL_RESULT) are grouped as one "turn."
Turn duration = last TOOL_RESULT − first TOOL_USE of the turn.

#### Step 4: Doc Store Query (median 17s)

This session queries `.epic/docs/` (2 files: CODEBASE.md, REQUIREMENTS.md) for information
relevant to the research question. Uses Haiku with Read/Grep/Glob tools scoped to the docs
directory.

**Per-run summary:**

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean |
|---|-------|-------|-------|-------|-------|------|
| Duration (ms) | 16532 | 18177 | 19194 | 15802 | 15152 | 16971 |
| Tool calls | 9 | 9 | 9 | 8 | 9 | 8.8 |
| Tool exec time (s) | 3.2 | 2.7 | 3.9 | 2.3 | 4.1 | 3.2 |
| LLM think time (s) | 13.0 | 15.8 | 16.1 | 13.7 | 12.2 | 14.2 |
| Think % of duration | 79% | 87% | 84% | 87% | 80% | 83% |
| Initial think (s) | 1.5 | 1.4 | 1.7 | 1.5 | 1.5 | 1.5 |
| Final think (s) | 2.8 | 3.0 | 3.3 | 2.9 | 2.3 | 2.9 |
| Input tokens | 13634 | 13791 | 10160 | 13202 | 14122 | 12982 |
| Output tokens | 1457 | 1566 | 1756 | 1280 | 1417 | 1495 |

**Representative tool-call sequence (Run 4, fastest):**

```
 0.0s  STARTED
 1.5s  ├─ think ─────────────────────────────┐
 1.5s  Glob *.md in docs                     │ 0.4s
 2.7s  ├─ think ─────────────────────────────┤
 1.2s  Read REQUIREMENTS.md  ┐ parallel      │ 0.4s
       Read CODEBASE.md      ┘               │ 0.2s
 4.4s  ├─ think ─────────────────────────────┤
 1.5s  Grep handle_error in docs             │ 0.4s
 6.3s  ├─ think ─────────────────────────────┤
 1.9s  Grep error.?code|def handle_error     │ 0.4s
 8.5s  ├─ think ─────────────────────────────┤
 1.8s  Grep . (all content) in docs          │ 0.4s
10.7s  ├─ think ─────────────────────────────┤
 2.9s  submit_result                         │ 0.0s
13.7s  ├─ think ─────────────────────────────┤
 2.9s  COMPLETED                             │
15.8s  └─────────────────────────────────────┘
```

**Observations:**

1. **LLM think dominates** (83% of duration). Tool execution averages 0.4s per call —
   fast for a 2-file directory. The bottleneck is Haiku generating tokens between turns.

2. **Too many tool calls for the task**. The docs directory has 2 files totaling ~16 lines.
   The optimal strategy is: Glob → Read both files → submit_result (3 calls). Instead,
   the session issues 8-9 calls with redundant Grep patterns searching content it has
   already read.

3. **Redundant Grep-after-Read pattern**. All runs read both doc files, then issue 2-4
   additional Grep calls searching the same files for patterns like `handle_error`,
   `error.*code`, `implementation|function`. This information is already in the Read
   results. The LLM searches for the same content it just read.

4. **Per-turn think time is consistent** (~1.3-2.0s between mid-session turns). Longer
   gaps appear before submit_result (2-5s) where the LLM composes the output, and after
   the final turn (2-3s) for the SDK completion cycle.

5. **Run 2 had 1 TOOL_REJECTED** (Glob with empty path). The rejection itself was fast
   (7ms) but added an extra think-turn cycle (~1.7s total cost).

#### Step 8: Explorer (median 24s)

This session explores `src/` (1 file: error_handler.py, 13 lines) to gather information
about `handle_error`. Uses Haiku with Read/Grep/Glob tools scoped to the project, with
a grep_scope filter blocking root-scoped Grep calls.

**Per-run summary:**

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean |
|---|-------|-------|-------|-------|-------|------|
| Duration (ms) | 28599 | 20822 | 24235 | 23432 | 28188 | 25055 |
| Tool calls | 10 | 6 | 6 | 7 | 9 | 7.6 |
| TOOL_REJECTED | 0 | 1 | 1 | 1 | 1 | 0.8 |
| Read calls | 1 | 1 | 1 | 1 | 2 | 1.2 |
| Grep calls | 8 | 4 | 4 | 5 | 6 | 5.4 |
| Initial think (s) | 1.9 | 1.3 | 2.4 | 2.6 | 1.9 | 2.0 |
| Pre-submit think (s) | 12.6 | 8.4 | 10.4 | 9.0 | 8.9 | 9.9 |
| Final think (s) | 5.6 | 3.4 | 4.3 | 3.2 | 3.6 | 4.0 |
| Input tokens | 4408 | 3334 | 3800 | 3728 | 4489 | 3952 |
| Output tokens | 2555 | 1772 | 1935 | 2067 | 2364 | 2139 |

**Representative tool-call sequence (Run 2, fastest):**

```
 0.0s  STARTED
 1.3s  ├─ think ──────────────────────────────┐
 1.3s  Read error_handler.py                  │ 0.1s
 1.4s  ├─ think ──────────────────────────────┤
 1.7s  Grep handle_error (project root)       │ REJECTED (7ms)
 3.1s  ├─ think ──────────────────────────────┤
 1.4s  Grep handle_error in src/              │ 0.5s
 4.9s  ├─ think ──────────────────────────────┤
 1.3s  Grep \.py$ in src/                     │ 0.5s
 6.8s  ├─ think ──────────────────────────────┤
 1.6s  Grep import|call patterns in src/      │ 0.5s
 8.9s  ├─ think ──────────────────────────────┤
 1.5s  [gap to submit]                        │
       ├─ LLM composing findings ─────────────┤
 8.4s  submit_result                          │ 0.0s
17.4s  ├─ think ──────────────────────────────┤
 3.4s  COMPLETED                              │
20.8s  └──────────────────────────────────────┘
```

**Observations:**

1. **Pre-submit composition is the single largest time block** (8.4-12.6s, mean 9.9s).
   The LLM finishes all tool calls, then spends ~10s composing its findings text before
   calling submit_result. This is 40% of the total step duration.

2. **TOOL_REJECTED in 4/5 runs**. Runs 2-5 each attempted one root-scoped Grep that was
   blocked by the grep_scope filter. Run 1 avoided this. Each rejection costs ~1.3s (the
   subsequent think-turn cycle), not the rejection itself (3-7ms). The explorer prompt
   tells the model the codebase listing is complete and to target specific directories,
   but Haiku still attempts root-scoped Grep ~80% of the time.

3. **Too many Grep calls for a 1-file project**. The optimal sequence is Read
   error_handler.py → submit_result (2 calls). The file is 13 lines. Instead, the
   explorer reads the file, then issues 4-8 Grep calls searching the same `src/`
   directory for patterns that are all visible in the file it just read.

4. **Run 1 is an outlier** (28.6s, 10 tool calls). It issued two batches of 4 parallel
   Grep calls. Parallel Grep calls have longer per-call durations (1.0-1.7s vs 0.4-0.7s
   for sequential) — likely because Haiku streams all 4 tool_use blocks before any
   execute, and the SDK/hook overhead is per-call.

5. **Tool execution is fast**: Read takes 83-113ms, Grep takes 386-701ms per call. These
   are negligible compared to LLM think time.

6. **Final think time** (3.2-5.6s after submit_result) is consistently long. This is
   the SDK completion cycle — the LLM produces text after the last tool result before the
   session ends. Since submit_result is the explorer's structured output, any text after it
   is wasted tokens.

#### Step 9: Librarian Write (median 21s)

This session writes the explorer's findings into `.epic/docs/`. Uses Haiku with Read/Write/
Edit/Glob tools scoped to the docs directory via MCP document store handlers.

**Per-run summary:**

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Mean |
|---|-------|-------|-------|-------|-------|------|
| Duration (ms) | 20475 | 17996 | 24025 | 18694 | 28193 | 21877 |
| Tool calls | 5 | 6 | 7 | 6 | 8 | 6.4 |
| Read calls | 3 | 3 | 3 | 3 | 3 | 3.0 |
| Glob calls | 0 | 1 | 1 | 0 | 2 | 0.8 |
| Write calls | 1 | 1 | 1 | 2 | 2 | 1.4 |
| Edit calls | 0 | 0 | 1 | 0 | 0 | 0.2 |
| Composition think (s) | 10.4 | 7.3 | 10.1 | 6.4 | 10.0 | 8.8 |
| Final think (s) | 4.1 | 3.4 | 3.9 | 3.6 | 3.8 | 3.7 |
| Input tokens | 7486 | 6969 | 7617 | 7304 | 8030 | 7481 |
| Output tokens | 1652 | 1469 | 1850 | 1510 | 2172 | 1731 |

**Representative tool-call sequence (Run 1, simplest):**

```
 0.0s  STARTED
 2.4s  ├─ think ──────────────────────────────┐
 2.4s  Read EPIC.md (not found) ┐             │
       Read CODEBASE.md         │ parallel    │ 0.7s
       Read REQUIREMENTS.md     ┘             │ 0.2s
 3.1s  ├─ think ──────────────────────────────┤
       ├─ LLM composing document ─────────────┤
10.4s  Write FINDINGS.md (3044 chars)         │ 0.5s
14.0s  ├─ think ──────────────────────────────┤
 2.1s  submit_result                          │ 0.0s
16.2s  ├─ think ──────────────────────────────┤
 4.1s  COMPLETED                              │
20.5s  └──────────────────────────────────────┘
```

**Observations:**

1. **Document composition is the bottleneck** (6.4-10.4s, mean 8.8s). After reading
   existing docs, the LLM spends ~9s composing the new document content before calling
   Write. This is 40% of total step duration — same pattern as the explorer's pre-submit
   composition.

2. **All runs start by reading 3 doc paths** (EPIC.md, CODEBASE.md, REQUIREMENTS.md)
   in parallel. EPIC.md doesn't exist initially (returns error). This is correct behavior
   — the librarian checks what exists before writing.

3. **Naming inconsistency across runs**. The document written was named differently each
   time: FINDINGS.md (Runs 1, 4, 5), ERROR_HANDLER_ANALYSIS.md (Run 2), ERROR_HANDLING.md
   (Run 3). This means the librarian's document naming is non-deterministic. For selftests
   this doesn't affect correctness, but for production it means document names are
   unpredictable.

4. **Variable write behavior**. Run 1: wrote FINDINGS.md only. Run 3: wrote
   ERROR_HANDLING.md + edited CODEBASE.md. Runs 4, 5: wrote both EPIC.md and FINDINGS.md.
   The inconsistency suggests the librarian prompt doesn't sufficiently constrain what to
   write and how many documents to create.

5. **Final think time** (3.4-4.1s) is consistently long, same pattern as the explorer.
   The LLM generates text after submit_result that serves no purpose.

6. **Tool execution is fast** — Read 0.1-0.9s, Write 0.1-0.5s, Glob 0.4s. Total tool
   execution per run is under 2s.

#### Cross-Step Patterns

**Time decomposition across all three steps (medians):**

| Component | Step 4 | Step 8 | Step 9 | Total |
|-----------|--------|--------|--------|-------|
| LLM think between turns | 8.3s | 7.3s | 4.5s | 20.1s |
| Composition/pre-submit think | 2.9s | 9.9s | 8.8s | 21.6s |
| Final think (post-submit) | 2.9s | 4.0s | 3.7s | 10.6s |
| Tool execution | 3.2s | 1.6s | 1.8s | 6.6s |
| **Total** | **17.3s** | **22.8s** | **18.8s** | **58.9s** |

LLM think accounts for **89%** of the combined 59s across these three steps. Tool execution
accounts for **11%** (6.6s). The tool execution is already near-optimal for this project
size — the only lever is reducing the number of LLM think turns.

**Five specific inefficiencies identified:**

1. **Redundant Grep-after-Read** (step 4, step 8): The LLM reads files then issues Grep
   calls searching the same files for patterns visible in the read results. Costs ~2-4
   think-turn cycles per step (~6-8s).

2. **Pre-submit composition time** (steps 8, 9): The LLM spends ~9s composing structured
   output before calling submit_result. With `output_model` forcing structured JSON output,
   this time includes both "thinking about what to write" and "generating the JSON." Not
   reducible without faster inference or smaller output models.

3. **Post-submit final think** (all steps): ~3-5s of LLM generation after the last
   tool_result, producing text that isn't captured by the output model. The SDK session
   continues until CLAUDE_COMPLETED. Total waste: ~10.6s across three steps.

4. **TOOL_REJECTED cycles** (step 8): 80% of runs have a root-scoped Grep rejection,
   costing ~1.3s per occurrence. The prompt instructs against this but Haiku doesn't
   reliably follow.

5. **Document naming non-determinism** (step 9): Different document names per run suggest
   the write prompt is under-constrained. Not a performance issue but affects
   reproducibility.

---

### 2. Logging Improvement Proposals

#### Findings from investigation process

The current logging proved sufficient to extract all timing data needed, but required
manual timestamp subtraction across ~1300 log lines per run. Several improvements would
make future investigations faster and more reliable.

#### A. Add "Connected" event after `client.connect()` (high value, low effort)

**Problem**: There is no event between "Connecting to Claude Code..." and `CLAUDE_STARTED`.
The connect-to-started gap conflates SDK connection time with first-token latency. In
the current selftest these are effectively the same (the LLM streams immediately), but
for slow-starting sessions or sessions with long system prompts, the two would diverge.

**Fix**: Add a log line after `await client.connect()` returns in `agent/agent.py:549`:
```python
await client.connect()
config.events.log_message("DEBUG", "Connected to Claude Code")
```

This splits the gap into `connect_time` (subprocess startup) and `first_token_latency`
(time from connected to first LLM output).

#### B. Emit structured step boundaries (high value, medium effort)

**Problem**: Steps are identifiable only by matching ACTIVITY/TASK_PHASE_UPDATED events
to the pipeline code. There's no explicit "Step N started" / "Step N completed" marker,
making automated parsing fragile.

**Fix**: Add a `StepBoundaryEvent` (or use `ActivityEvent` with a structured payload)
that includes step number, step name, and step type (classification, exploration, etc.).
Emit at step entry and exit. The SelfTestEmitter formats it as:
```
[23:09:17.376] STEP_START: step=1 name="codebase_generation" model=haiku
[23:09:23.405] STEP_END:   step=1 duration=6028ms connect=2308ms session=3718ms
```

This provides connect overhead, session duration, and total step time in a single
parseable line per step. Eliminates manual timestamp subtraction entirely.

#### C. Add timing summary at pipeline completion (medium value, low effort)

**Problem**: The log ends without any aggregate summary. Total wall time, per-step
breakdown, and connect overhead must be computed externally.

**Fix**: At the end of `research_query()`, emit a summary event with:
- Total wall time
- Per-step breakdown (name, wall_time, session_time, connect_time, cost)
- Total connect overhead
- Total session time
- Total cost

The SelfTestEmitter formats this as a markdown table. Production LoggingEmitter also
benefits. Similar to the existing `OrchestratorCompletedEvent` but at the research
pipeline level.

#### D. JSON-lines sidecar log for automated analysis (medium value, medium effort)

**Problem**: The human-readable log format requires regex parsing. Each event type has
its own format string, making parsing code brittle and tightly coupled to log format.

**Fix**: Alongside the text log, write a `.jsonl` sidecar where each line is a JSON
object with `timestamp`, `event_type`, and event-specific fields. Example:
```json
{"ts": "2026-02-18T23:09:19.685", "event": "claude_started", "step": 1, "model": "haiku"}
{"ts": "2026-02-18T23:09:23.405", "event": "claude_completed", "step": 1, "model": "haiku", "cost": 0.0185, "duration_ms": 3718, "tokens_in": 6889, "tokens_out": 289}
```

Enables `pandas` or `jq` analysis without writing custom parsers. Useful once there are
enough selftests to warrant statistical analysis across many runs.

#### E. Log prompt token counts at CLAUDE_STARTED (low value, low effort)

**Problem**: Token counts are only available at `CLAUDE_COMPLETED`. For multi-turn
sessions, we can't see how the prompt size grows across turns. This would help diagnose
whether large prompts are causing slow first-token times.

**Fix**: If the SDK exposes prompt token count at send time (or if it can be estimated
from the prompt text), log it alongside `CLAUDE_STARTED`. For tool-using sessions, also
log cumulative tokens after each tool result.

#### F. Per-tool-call timing in explorer/librarian sessions (medium value, low effort)

**Problem**: Multi-turn sessions (steps 4, 8, 9) report total duration and tool call
count, but not per-tool-call timing. We can't distinguish "LLM thinking between tools"
from "tool execution time" without parsing individual TOOL_USE/TOOL_RESULT timestamp
pairs.

**Fix**: At session end, emit a per-turn summary:
```
TURN_SUMMARY: step=8 turns=6
  turn 1: llm=1923ms tool=434ms (Read src/error_handler.py)
  turn 2: llm=1563ms tool=461ms (Grep handle_error)
  ...
```

This directly answers "is time spent thinking or executing?" without log parsing.

#### G. Add timing instrumentation to hooks and MCP handlers (high value, low effort)

**Problem**: The TOOL_USE→TOOL_RESULT gap in selftest logs gives total per-tool-call
duration, but conflates several phases that epic can't distinguish:

```
TOOL_USE log line (timestamp A)
  → SDK fires PreToolUse hook
    → epic's filter chain evaluates (allow/deny)
    → result serialized back to Claude Code
  → Claude Code executes tool:
    - Built-in (Read, Grep, etc.): local execution
    - MCP (document store): serialize → epic MCP handler → response
  → SDK fires PostToolUse hook
    → epic emits ToolResultEvent
TOOL_RESULT log line (timestamp B)
```

Duration = B − A. We can't measure the SDK/Claude Code parts, but we can measure epic's
own code within hooks and MCP handlers. The residual (B−A minus epic's measured time)
isolates SDK overhead.

**Fix**: Add `time.time()` at measurable boundaries:

**PreToolUse hook** (`_build_tool_filter_hooks`, agent.py:316):
```python
async def _hook(hook_input, tool_use_id, context):
    t0 = time.time()
    # ... existing filter evaluation ...
    dt = time.time() - t0
    events.log_message("DEBUG", f"PreToolUse hook: {tool_name} {dt*1000:.0f}ms → {decision}")
```

**PostToolUse hook** (`_build_post_tool_use_hook`, agent.py:364):
```python
async def _hook(hook_input, tool_use_id, context):
    t0 = time.time()
    # ... existing tool_result emission ...
    dt = time.time() - t0
    events.log_message("DEBUG", f"PostToolUse hook: {tool_name} {dt*1000:.0f}ms")
```

**MCP document store handlers** (document_store.py:727+):
```python
async def search_project_information(args):
    t0 = time.time()
    # ... existing handler ...
    dt = time.time() - t0
    # log or emit timing
```

This gives three measurable segments within each tool call:
1. **PreToolUse hook duration** — epic's filter chain (expected fast, <10ms)
2. **MCP handler duration** — document store query execution (potentially slow for large stores)
3. **PostToolUse hook duration** — event emission (expected fast, <5ms)

The remainder (B−A minus segments 1+2+3) is SDK/Claude Code overhead — the parts we
can't instrument from epic's side. Combined with proposal F (per-turn summary), this
fully decomposes tool call time into: LLM think, epic hook, epic MCP handler, and
SDK/Claude Code residual.

**Investigation to run after implementation** (rerun selftests with instrumentation):
- What fraction of per-tool time is LLM think vs tool execution vs SDK overhead?
- Are hook evaluations measurably slow? (If so, the filter chain is a target.)
- For MCP document store calls (step 4): how much time is in the handler vs MCP transport?
- For built-in tool calls (steps 8, 9): is the SDK round-trip overhead significant per call?
  If each built-in call has ~0.5s SDK overhead × 6-10 calls, that's 3-5s per session from
  overhead alone.

#### H. Log parallel tool call batching (medium value, low effort)

**Problem**: When the LLM issues multiple tool calls in one turn (e.g., Read + Glob in
parallel), the logs show interleaved TOOL_USE/TOOL_RESULT pairs with no indication they
were part of the same batch. Investigation §2 showed parallel calls have longer per-call
durations (1.0-1.7s vs 0.4-0.7s sequential) — but the logs don't make batch boundaries
visible, requiring manual timestamp analysis to detect parallelism.

**Fix**: After the last TOOL_RESULT of a parallel batch, emit a batch summary:
```
TOOL_BATCH: step=8 turn=1 calls=4 wall=2031ms
  Read src/error_handler.py: 1547ms
  Grep handle_error in src: 1522ms
  Grep class.*Error in src: 1102ms
  Grep enum|ERROR_ in src: 570ms
```

This reveals (a) that calls were parallel, (b) individual durations, (c) total wall time
for the batch, and (d) how much the parallel execution overlapped. Important for
understanding whether parallelism helps or hurts (it appears to hurt for small projects
due to per-call SDK overhead).

#### I. Log post-submit text generation (medium value, low effort)

**Problem**: Investigation §2 found that all three slow steps spend 3-5s generating text
*after* calling submit_result, before CLAUDE_COMPLETED. This text isn't captured by the
output model — it's wasted generation. The logs show TOOL_RESULT for submit_result, then
CLAUDE_COMPLETED 3-5s later, but the generated text between them is not logged.

**Fix**: Log the text content (or its length) that the LLM generates after the last tool
call in a session. If this text is consistently long, it suggests the LLM doesn't know
the session is "done" after submit_result. If it's short but slow, the issue is SDK
completion overhead.

Proposed log line at CLAUDE_COMPLETED:
```
CLAUDE_COMPLETED: model=haiku cost=$0.0301 duration=28599ms
         Tokens: in=4408 out=2555 cached=30389
         Post-last-tool: 5598ms, ~350 tokens generated
```

This quantifies waste from post-submit generation and guides prompt optimization (e.g.,
instructing the LLM to emit no text after submit_result).

#### J. Log TOOL_REJECTED with preceding context (low value, low effort)

**Problem**: Investigation §2 found the explorer attempts root-scoped Grep in 4/5 runs
despite prompt instructions against it. The TOOL_REJECTED log line shows the tool name
and rejection reason but not the LLM's reasoning for the call. Understanding *why* the
model issues blocked calls would help improve prompts.

**Fix**: Include the text the LLM generated before the tool call (its "reasoning") in the
TOOL_REJECTED log line, or log it as a separate line:
```
TOOL_REJECTED: Grep — grep_scope: project root not allowed
         LLM reasoning: "Let me search across the entire project for handle_error..."
```

This helps diagnose whether the model is ignoring the scope instruction, misunderstanding
it, or has a different interpretation of "specific file or subdirectory."
