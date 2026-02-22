# Research Selftest (cat2) — Status & Remaining Work

## Test Configuration

- **Command**: `./epic --selftest task.research_cat2`
- **Task**: ResearchTask `research-locate-function` — "Locate the handle_error function definition and its implementation details"
- **Category**: 2 (project info only, no web search)
- **Test project**: Git repo with `.epic/docs/REQUIREMENTS.md` (3 lines) + `src/error_handler.py` (13 lines: `AppError` class + `handle_error(error)`)

## Current Baseline (Post-Proposal 2, 2026-02-22)

Proposals 0 (per-session config isolation), 1 (post-submit prompt), 2 (agent pool) are active.

| Metric | Median | Optimal | Ratio |
|--------|--------|---------|-------|
| Wall time | 119s | ~10-15s | 8-12x |
| Tool calls | 35 | 4 | 9x |
| Cost | $0.38 | ~$0.02 | 19x |
| Sessions | 13 | 1-2 | 7-13x |

Pool: 8.6s warmup (6 clients, `WARMUP_CONCURRENCY=2`), 5 hits/run, 0 misses.

Known issues:
- **Disconnect RuntimeError** (all runs, 6/run): "Attempted to exit cancel scope in a different task" during pool shutdown. Non-fatal.
- **Cost increase** vs pre-pool ($0.30→$0.38): partly gap count variance (3–7 gaps), partly unexplained ~$0.06 base increase.

### Pipeline Architecture

```
Pre-pipeline (sync-connected, not pooled):
  1. CODEBASE.md generation    Haiku         ~4s
  2. Classify research needs   Opus          ~8s
  3. Info needs determination   Opus          ~7s

Pipeline (pool-connected):
  4. docstore_query            Haiku+tools   ~23s  (reader + assessment)
  5. gap_analysis              Haiku         ~6s
  6. gap_grouping              Haiku         ~5s
  7. exploration               Haiku+tools   ~49s  (explorer + librarian + changelog)
  8. synthesis                 Haiku         ~6s

Pipeline total: ~96s.  Pre-pipeline + validation overhead: ~23s.
```

Exploration dominates (49s, 41% of wall time). Correlates with gap count: 40s at 3 gaps, 52s at 7 gaps. Only the first exploration sub-session is a pool hit; subsequent sub-sessions (one per gap) connect synchronously (~2.35s each).

### Time Decomposition

LLM think accounts for ~89% of in-session time. Tool execution is ~11%.

| Behavior | Where | Impact |
|----------|-------|--------|
| Redundant Grep-after-Read | docstore_query, explorer | 2-4 extra think-turn cycles/step |
| Pre-submit composition | explorer, librarian | 6-10s composing structured output |
| Post-submit waste | all tool-using sessions | Reduced by proposal 1, not eliminated |
| Root-scoped Grep rejection | explorer (80-100% of runs) | ~1.3s recovery per occurrence |
| Document naming non-determinism | librarian | Different doc names per run |

---

## Open Proposals

### 5. Merge Assess + Gaps (low effort, low value)

The assessment agent_query inside `_query_document_store()` (line 421) converts raw reader findings into structured `DocumentStoreQueryResult`/`DocumentMatch`, then `_identify_gaps()` (line 470) converts those back to text for gap analysis. Data flow: text→structured→text→structured.

**Downstream consumers** of `DocumentStoreQueryResult` (both in `services/research.py`):
1. Line 348 (synthesis): `"\n\n".join(m.content for m in doc_results.matches if m.content)`
2. Line 440-444 (gap analysis): formats matches as text for gap prompt

Neither requires the intermediate structured form.

**Approach**: Remove `agent_query` from `_query_document_store()`, return raw `QueryResult`. Expand `_identify_gaps()` to work from `QueryResult.extract`. Delete `DocumentStoreQueryResult` and `DocumentMatch` models. Synthesis uses `QueryResult.extract` directly.

**Savings**: ~5-6s + 1 session (~5% of wall time).

### 6. Session elimination/merge (medium effort, medium-high value)

13 sessions is excessive. Merge candidates beyond proposal 5:

| Merge | Current | Sessions saved | Est. savings |
|-------|---------|----------------|-------------|
| Steps 2+3 (classify + info needs) | Both Opus, no tools, sequential | 1 | ~2-3s |
| Steps 5+6 (gap_analysis + gap_grouping) | Both Haiku, no tools, sequential | 1 | ~2-3s |
| Step 1 skip/cache for small repos | Haiku, 4s for 2-file repo | 1 | ~4s |

Proposals 5 + 6 combined: eliminate up to 4 sessions, save ~13-16s.

### 7. Parallelization (medium-high effort, medium-high value)

If classification (steps 2+3) could run in parallel with doc store query (step 4), saves ~14s. Requires checking data dependencies — does step 4 depend on step 2/3 output?

### 8. Reduce redundant Grep-after-Read (medium effort, low-medium value)

Steps 4 and 7 both read files then Grep the same content. Costs 2-4 extra think-turn cycles per step.

Approaches:
- **Prompt tuning**: Instruct model not to Grep content already Read. (Caveat: Haiku ignores system prompt additions for tool usage patterns — see lessons below.)
- **Tool filtering**: If all files in a directory have been Read, suppress Grep on that directory.
- **Tool reduction**: For small file sets, provide only Read + submit (no Grep/Glob).

---

## Lessons from Failed Proposals (Reference for future work)

From proposals 3 (Opus→Sonnet) and 4 (prompt compliance), both tested and reverted 2026-02-22:

1. **Haiku ignores system prompt additions for tool usage patterns.** "Do not Grep the project root" had zero effect. Tool-calling behavior is driven by user prompt and in-context results, not system prompt.

2. **Librarian prompt changes are dangerous.** Adding scope language ("only access files within the current working directory") caused Haiku to prefix paths with `.epic/docs/`, breaking the `document_scope` filter. Result: 18 rejections, zero documents written, pipeline reported PASS — silent functional failure. Fix scope at tool/filter level, not in prompts.

3. **Changelog prompt cannot override task scope context.** The task scope ("Refactor...") in the `context` field dominates output regardless of instructions. Fix: rewrite `context` to describe work done, or remove task scope from changelog prompt.

4. **Test prompt changes one at a time.** Four simultaneous changes made the librarian regression impossible to isolate.

5. **Sonnet is slower than Opus for info-needs.** $0.043→$0.032 cost, but ~7s→~13s wall time. Unfavorable when optimizing for latency.
