# Research Selftest (cat2) — Open Issues

## Test Configuration

- **Command**: `./epic --selftest task.research_cat2` (run from project root; `epic` / `epic.bat` are wrapper scripts)
- **Task type**: ResearchTask, name `research-locate-function`
- **Scope**: "Locate the handle_error function definition and its implementation details"
- **Category expected**: 2 (project info only, no web search)

### Test project (created in temp dir)

A git repo with two files:

1. `.epic/docs/REQUIREMENTS.md` — 3 lines: "Refactor the handle_error function to support error codes."
2. `src/error_handler.py` — 13 lines: `AppError` exception class + `handle_error(error)` that logs via `logging`

## Current Baseline

Last run: 2026-02-18 18:28 — **PASS** (146s, $0.31, 38 tool calls, 12 sessions)

| # | Step | Model | Duration | Tool Calls | Cost |
|---|------|-------|----------|------------|------|
| 1 | CODEBASE.md generation | Haiku | 5s | 1 | $0.017 |
| 2 | Classify research needs | Opus | 6s | 1 | $0.042 |
| 3 | Determine project info needs | Opus | 8s | 1 | $0.041 |
| 4 | Doc store query (Read) | Haiku | 22s | 8 | $0.031 |
| 5 | Assess findings sufficiency | Haiku | 6s | 1 | $0.019 |
| 6 | Identify gaps | Haiku | 6s | 1 | $0.011 |
| 7 | Gap grouping (source tags) | Haiku | 6s | 1 | $0.011 |
| 8 | Explorer (sole explorer) | Haiku | 29s | 9 | $0.058 |
| 9 | Write librarian (batch) | Haiku | 26s | 8 | $0.033 |
| 10 | Changelog | Haiku | 3s | 1 | $0.007 |
| 11 | Final synthesis (no-tools) | Haiku | 5s | 1 | $0.013 |
| 12 | Selftest validation (docstore read) | Haiku | 12s | 5 | $0.023 |
| **Total** | | | **~146s** | **38** | **$0.31** |

Note: step 12 is test-only (selftest validates findings via a docstore read). In production
the pipeline ends at step 11.

### Gap to Optimal

| | Optimal | Actual | Ratio |
|---|---------|--------|-------|
| Tool calls | 4 (read, grep, record, extract) | 38 | 9.5x |
| Explorer sessions | 1 | 1 | 1x |
| Librarian sessions | 1 | 1 | 1x |
| Wall time | ~10-15s | ~146s | 10-15x |
| Cost | ~$0.01-0.02 | ~$0.31 | 16-31x |

## Merge Assess + Gaps (steps 5+6)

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
