# Better Discovery: Merge EXPLORE and RESEARCH into RESEARCH

## Problem

The current ExploreTask has a structural flaw in its refinement loop. When verification
finds gaps, the refinement agent produces a complete replacement document. This
overwrites previously-verified findings, causing a whack-a-mole cycle where fixing
one gap introduces another. The loop runs 10 times, fails, and discards all work.

Evidence: A single explore-codebase task consumed $20, 36 Claude calls, and 2 hours,
then exited with zero usable output.

The ResearchTask already uses a better pattern (gap analysis → per-question agents),
but it's a separate task type that can't access local codebase tools. The two task
types share the same fundamental structure and suffer from the same verification
problems, but are implemented independently.

## Design

Delete EXPLORE. Redesign RESEARCH to handle both codebase exploration and external
research using an iterative, additive approach to building findings.

### Task Definition

The task gets a new field:

```
discovery_scope: str  # What to discover and why
```

For the initial discovery task this would be something like:
"Explore the project for information relevant to the requirements document."

For planner-generated discovery tasks:
"Find all usages of FDS_tid across the codebase, including tests and tools."

The planner must be aware of this field and use it to create targeted discovery
tasks when downstream steps need information that isn't in existing findings.

### Data Model

The `Task` dataclass in `state.py` gets a new optional field:

```python
discovery_scope: str | None = None  # Only used by RESEARCH tasks
```

- Serialized to `state.json` via `to_dict()` (only when non-None, like other
  optional fields)
- Deserialized via `from_dict()` with `data.get("discovery_scope")`
- The orchestrator sets this when creating the initial RESEARCH task
- The planner sets this when creating targeted RESEARCH tasks

The field is on the generic `Task` class (not a RESEARCH-specific subclass)
because the task tree is homogeneous — all tasks are `Task` instances
regardless of type. This follows the existing pattern where PLAN-specific
fields (`verification_attempts`, `replan_history`, etc.) live on `Task`
with defaults.

### Tool Access

Each question-answering agent gets access to ALL discovery tools:

- **Codebase**: Read, Glob, Grep, LSP, Task
- **External**: WebSearch, WebFetch, mcp__perplexity-ask__perplexity_ask

The agent chooses the appropriate tools per question. A question about "what
byte-swap functions exist in src/" uses Grep. A question about "does C++20
std::endian work on MSVC 2019" uses Perplexity. No need for the orchestrator
to decide this upfront.

### Execution Flow

```
┌─────────────────────────────────────────────────────────┐
│ 1. INITIALIZE                                           │
│    Read FINDINGS.md. If absent, generate template       │
│    from REQUIREMENTS.md + discovery_scope.               │
├─────────────────────────────────────────────────────────┤
│ 2. QUESTION GENERATION                                  │
│    Input:  FINDINGS.md + REQUIREMENTS.md + scope        │
│    Output: List of open questions / missing information  │
│    If empty → done, accept findings as-is               │
├─────────────────────────────────────────────────────────┤
│ 3. TARGETED EXPLORATION (per question, sequential)       │
│    Input:  Single question + tool access                │
│    Output: Answer with evidence (file paths, sources)   │
├─────────────────────────────────────────────────────────┤
│ 4. TARGETED INTEGRATION (per answer, sequential)        │
│    Input:  Current FINDINGS.md + one answer             │
│    Output: Updated FINDINGS.md with answer merged in    │
│    Operation: Read document, splice in new content,     │
│    write back. Works on raw markdown, not FindingsOutput│
├─────────────────────────────────────────────────────────┤
│ 5. REVIEW                                               │
│    Input:  Updated FINDINGS.md + REQUIREMENTS.md        │
│    Output: Two lists:                                   │
│      - corrections (structure, irrelevant content)      │
│      - missing_information (unanswered questions)       │
│    If both empty → done, accept findings                │
├─────────────────────────────────────────────────────────┤
│ 6. APPLY CORRECTIONS (if any)                           │
│    Input:  FINDINGS.md + correction list                │
│    Tools:  Read + Edit on FINDINGS.md file              │
│    Output: CorrectionsSummary (for logging)             │
├─────────────────────────────────────────────────────────┤
│ 7. LOOP                                                 │
│    Go to step 3 with missing_information as questions.  │
│    Repeat up to MAX_ROUNDS (10).                        │
│    On exit: accept current FINDINGS.md as result.       │
│    Never fail — partial findings are better than none.  │
└─────────────────────────────────────────────────────────┘
```

### Step Details

#### Step 1: Initialize

Check for existing FINDINGS.md. If absent, run a single query:

- Input: REQUIREMENTS.md + discovery_scope
- Output: A template document with section headings and placeholder markers
- Model: sonnet (needs to understand requirements well enough to produce useful structure)

The template provides stable structure for integration steps. Example output for
the FDS modernization requirements:

```markdown
# Findings: FDS Codebase Modernization

## Big Endian Support
<!-- Status: not yet explored -->

## Macro Usage
<!-- Status: not yet explored -->

## FDS_-Prefixed Types
<!-- Status: not yet explored -->

## Namespace Organization
<!-- Status: not yet explored -->

## Redundant Namespace Patterns
<!-- Status: not yet explored -->
```

#### Step 2: Question Generation

- Input: FINDINGS.md + REQUIREMENTS.md + discovery_scope
- Model: sonnet
- Output schema: `QuestionList { questions: [{ question: str, section: str }] }`
- The `section` field tells the integrator where results belong

The query must distinguish between:
- Questions answerable from the codebase (grep, read files)
- Questions requiring external research (web search, perplexity)

If FINDINGS.md already has content, the query focuses on gaps and sections still
marked "not yet explored."

Returns empty list when coverage is sufficient → loop terminates.

#### Step 3: Targeted Exploration

- One agent per question, sequential
- Model: sonnet (escalate to opus on retry)
- Tools: full set (codebase + external)
- Output schema: `ExplorationAnswer { question: str, answer: str, evidence: [{ file: str, line: int, snippet: str }], sources: [str] }`

Each agent is narrowly scoped. It answers one question and stops. No document
management, no awareness of the full findings document.

Sequential execution keeps TUI output and logging coherent. Each question
appears as a distinct phase in the progress display.

#### Step 4: Targeted Integration

- One query per answer, sequential (each reads the latest FINDINGS.md)
- Model: sonnet (needs judgment about where and how to merge content)
- Input: Current FINDINGS.md text + one ExplorationAnswer + target section name
- Tools: Read and Edit (operates on the FINDINGS.md file directly)
- Structured output: `IntegrationSummary { section_updated: str, items_added: int, summary: str }`
  (logged for user visibility; the actual work is done via Edit tool on the file)

The prompt must be explicit:
- Merge the answer into the specified section
- Preserve ALL existing content in other sections
- Replace placeholder markers with real content
- Do not add editorial commentary or recommendations

Sequential execution ensures each integration sees the result of the previous one.
No concurrent writes to the same document.

All queries use structured output. For steps that modify FINDINGS.md (integration,
corrections), the agent uses tools to edit the file and the structured output
serves as a summary for logging and TUI display. This keeps the query contract
consistent while avoiding the current problem where structured output forces a
full document replacement.

#### Step 5: Review

- Model: opus (low output volume, high judgment importance)
- Input: FINDINGS.md + REQUIREMENTS.md + discovery_scope
- Output schema:
  ```
  ReviewResult {
    corrections: [{ section: str, issue: str, action: str }],
    missing_information: [{ question: str, section: str }],
  }
  ```

Corrections cover:
- Irrelevant content that should be removed
- Structural problems (wrong section, duplicate info, poor formatting)
- Findings stated as recommendations instead of observations

Missing information covers:
- Requirements-derived items not yet addressed
- Follow-up questions raised by existing findings

Both lists empty → accept and exit.

#### Step 6: Apply Corrections

- Model: sonnet
- Input: FINDINGS.md + correction list
- Tools: Read and Edit (operates on the FINDINGS.md file directly)
- Structured output: `CorrectionsSummary { corrections_applied: int, summary: str }`
  (logged for user visibility; the actual work is done via Edit tool on the file)

Run as a single query with all corrections. Corrections are document-level
operations (remove paragraph, move content, reword) that don't need codebase
access.

#### Step 7: Loop Control

- Maximum MAX_ROUNDS iterations (default: 10)
- Early exit when review returns empty lists
- On max rounds: accept current findings, do not fail
- Track which questions have been asked to avoid re-asking the same question
  (deduplicate across rounds)

### Phase Display

Phases appear in the Task View for running tasks. The implementation task
(tasks/implement.py) is the reference for correct phase behavior. Key rules:

1. **Phases only move forward**: pending → in_progress → completed/failed.
   A phase must never go from completed or failed back to pending or in_progress.
2. **All known phases are declared upfront**: Everything we know will run
   appears as pending from the start, in execution order.
3. **Dynamic phases are inserted, not recycled**: When the loop adds new work
   (refinement rounds), new phases are appended after the current position.
   Completed phases remain completed.

#### Initial Phases (declared at task start)

```
[ ] Initialize template
[ ] Generate questions
[ ] Explore Q1
[ ] Explore Q2
[ ] ...Explore QN
[ ] Integrate Q1
[ ] Integrate Q2
[ ] ...Integrate QN
[ ] Review
```

The question count N is not known at declaration time. The task starts with
a minimal set:

```
[ ] Initialize
[ ] Generate questions
```

After question generation completes and produces N questions, the remaining
phases are inserted:

```
[✓] Initialize
[✓] Generate questions
[ ] Explore: <question 1 summary>
[ ] Explore: <question 2 summary>
[ ] Explore: <question 3 summary>
[ ] Integrate: <question 1 summary>
[ ] Integrate: <question 2 summary>
[ ] Integrate: <question 3 summary>
[ ] Review
```

Phase names include a short summary of the question (truncated) so the user
can see what each exploration is about.

#### After Review (if corrections or missing information found)

New phases are inserted after the completed Review phase. The completed
phases stay completed:

```
[✓] Initialize
[✓] Generate questions
[✓] Explore: <question 1 summary>
[✓] Explore: <question 2 summary>
[✓] Explore: <question 3 summary>
[✓] Integrate: <question 1 summary>
[✓] Integrate: <question 2 summary>
[✓] Integrate: <question 3 summary>
[✓] Review
[ ] Apply corrections
[ ] Explore: <new question 1 summary>
[ ] Explore: <new question 2 summary>
[ ] Integrate: <new question 1 summary>
[ ] Integrate: <new question 2 summary>
[ ] Review 2
```

If the review finds no corrections but has missing information, the "Apply
corrections" phase is skipped (not inserted). If no missing information but
corrections exist, the explore/integrate phases are skipped.

#### Phase Insertion Mechanics

Use the same pattern as implementation task fix cycles:
- `delete_phases_from(idx)` to remove pending phases after a decision point
- `insert_phases_before_last()` or equivalent to add new phases
- `_emit_phases()` to update the TUI

The Review phase is analogous to the implementation task's Build/Test phases:
it may pass (task done) or produce feedback that triggers new phases.

### Convergence Guarantees

The old design had no convergence mechanism. This design has several:

1. **Additive integration**: New findings are merged into the document, not
   replacing it. Previously-verified content persists.

2. **Narrowing questions**: Each round only asks about remaining gaps. As
   sections fill in, fewer questions are generated.

3. **Deduplication**: Questions asked in previous rounds are not re-asked. If
   a question was asked and answered but the review still finds it insufficient,
   the question is rephrased or escalated, not repeated verbatim.

4. **Graceful termination**: The task never fails. After MAX_ROUNDS, whatever
   is in FINDINGS.md is the result. Downstream tasks (design, planning) can
   work with partial information.

### Model Selection

| Step                  | Model  | Rationale                              |
|-----------------------|--------|----------------------------------------|
| Template generation   | sonnet | Needs requirements understanding       |
| Question generation   | sonnet | Needs requirements understanding       |
| Targeted exploration  | sonnet | Needs tool use + reasoning             |
| Targeted integration  | sonnet | Needs judgment for merging content      |
| Review                | opus   | Low output, high judgment importance   |
| Apply corrections     | sonnet | Needs judgment for document editing    |

Opus is reserved for escalation: if a targeted exploration fails to answer its
question on the first attempt, retry with opus.

### What This Replaces

EXPLORE is deleted. RESEARCH is redesigned. The task type name stays RESEARCH
because the activity is fundamentally the same: gather information and produce
findings. The distinction between "look at the codebase" and "search the web"
is a tool choice, not a task type.

#### Files Deleted

- `tasks/explore.py` — removed entirely

#### Files Rewritten

- `tasks/research.py` — new implementation with the iterative flow described above
- `tasks/discovery_base.py` — the verify/refine loop is no longer needed; the base
  class simplifies to shared utilities (document formatting, visible docs, etc.)

#### Files Modified

These files reference EXPLORE and must be updated to remove it:

| File | Change |
|------|--------|
| `state.py` | Remove `EXPLORE = "EXPLORE"` from `TaskType` enum. Add `discovery_scope: str \| None = None` to `Task` dataclass, with `to_dict()`/`from_dict()` support |
| `orchestrator.py` | Remove `ExploreTask` import, remove from `TASK_TYPE_TO_CLASS` and `default_task_factory()`. Change initial discovery to create a single RESEARCH task instead of separate EXPLORE + RESEARCH tasks (lines 320-346) |
| `tasks/__init__.py` | Remove `ExploreTask` from imports and `__all__` |
| `prompts.py` | Remove `**EXPLORE**` task role description. Update `**RESEARCH**` to describe the unified discovery behavior |
| `tasks/plan.py` | Remove "EXPLORE" from task type literal (line 64). Remove "EXPLORE: Codebase investigation..." description (line 159). Update discovery sequence rule to reference RESEARCH only. Update `is_discovery_task_type()` to remove `TaskType.EXPLORE` |
| `documents.py` | Update comments referencing EXPLORE/RESEARCH to just RESEARCH |
| `events.py` | No code change needed — `task_type` is a string field, "EXPLORE" values simply stop appearing |
| `tui/widgets.py` | Remove `"EXPLORE": "🔍"` icon mapping |
| `tests/test_state.py` | Remove EXPLORE test cases |
| `tests/test_documents.py` | Remove EXPLORE test cases |
| `tests/test_orchestrator.py` | Update to reflect single RESEARCH task |
| `tests/test_task_models.py` | Remove EXPLORE model assertions |

#### Orchestrator Initial Task Tree

Currently the orchestrator creates two initial discovery tasks:
1. `explore-codebase` (EXPLORE) — codebase investigation
2. `research` (RESEARCH) — external information gathering

After the merge, it creates one:
1. `research` (RESEARCH) — with `discovery_scope` derived from requirements

The RESEARCH task handles both codebase and external questions via the unified
tool set. The planner can create additional RESEARCH tasks with targeted scopes
if more information is needed later.

### Planner Awareness

The planner prompt (tasks/plan.py) must be updated to reflect:

1. EXPLORE no longer exists — only RESEARCH
2. RESEARCH has a `discovery_scope` field that controls what gets investigated
3. RESEARCH can access both codebase tools and web research tools
4. The planner can create targeted RESEARCH tasks when downstream steps need
   information not in existing findings
5. Multiple RESEARCH tasks can coexist, each with their own FINDINGS.md
6. The scope should be specific enough that the question generator can
   determine when coverage is sufficient
7. The discovery sequence rule simplifies: RESEARCH/DESIGN must be followed
   by PLAN (no more EXPLORE in the list)

The task type description in the planner prompt changes from:

```
EXPLORE - Investigate the codebase. Find files, patterns, dependencies, and risks.
          Report findings as observations, not recommendations.
RESEARCH - Gather external information via web search. Report facts and documentation.
           Do not make implementation recommendations.
```

To:

```
RESEARCH - Gather information from the codebase and/or external sources.
           Has access to codebase tools (Read, Glob, Grep) and web tools
           (WebSearch, Perplexity). Uses discovery_scope field to define what
           to investigate. Produces FINDINGS.md. Report findings as observations,
           not recommendations.
```

Example planner-generated RESEARCH tasks:
- scope: "Inventory all FDS_tid usages including function signatures, struct
  fields, local variables, and casts across src/, tools/, and tests/"
- scope: "Research C++17/20 alternatives to the ESECT macro pattern used in
  this codebase"
- scope: "Find all #define macros in src/page.h and determine which can be
  converted to constexpr or inline functions"

### Error Handling

- Individual exploration failures (tool errors, model errors) are caught per
  question. The answer is recorded as "failed to answer" with the error. The
  review step can re-ask the question in the next round.
- Integration failures are caught per answer. On failure, the answer is
  skipped and the review step can re-generate the question.
- The task itself never fails. It always produces a FINDINGS.md, even if
  incomplete.
