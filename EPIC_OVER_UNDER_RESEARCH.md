# Epic Research Task Calibration

## Objective

Define a mechanism for the research task to perform an appropriate amount of research—enough to populate the document store with useful findings, but not so much that it wastes time and resources on tangential questions.

## Current Problem

### Observed Behavior (2026-02-09)

The `task.research` selftest generates excessive questions for a trivial task:

| Metric | Expected | Actual |
|--------|----------|--------|
| Questions generated | 3-5 | 12 |
| Total queries | ~6 | 36+ |
| Duration | ~109s | 6+ min (killed) |
| API cost | ~$0.15 | ~$0.50+ |

For the task "Research how to add two numbers in Python", Sonnet generated 12 questions:
1. Function name
2. Input parameters and types
3. Two vs multiple integers
4. Return type
5. Error handling for non-integers
6. Edge cases (None, negatives, large integers)
7. File path and module organization
8. Coding standards
9. Type hints
10. Docstring format
11. Testing requirements
12. Performance constraints

Most of these are implementation details, not research questions. The task scope ("Adding integers in Python") does not warrant this level of investigation.

### Root Cause

The Problem 7 fix (2026-02-09) removed the `_initialize()` method that created a FINDINGS.md template with predefined sections. This template implicitly constrained question generation:

**Before fix:**
- Template created with ~5 sections based on scope
- Question generator asked "what's missing from each section?"
- Result: bounded, focused questions

**After fix:**
- No template structure
- Question generator asked "what questions need answering?"
- Result: unbounded, expansive questions

The fix was architecturally correct (document store should have naming discretion), but removed a constraint that kept question count bounded.

### Historical Context

Previous test run (2026-02-08) with template:
```
=== Query Count ===
6

=== Query Durations ===
[19:36:40.667] CLAUDE_COMPLETED: model=haiku cost=$0.0293 duration=13254ms
[19:36:52.413] CLAUDE_COMPLETED: model=sonnet cost=$0.0448 duration=9347ms
[19:37:32.629] CLAUDE_COMPLETED: model=haiku cost=$0.0497 duration=37777ms
[19:37:38.680] CLAUDE_COMPLETED: model=haiku cost=$0.0111 duration=3646ms
[19:37:56.379] CLAUDE_COMPLETED: model=haiku cost=$0.0291 duration=15331ms
[19:38:14.075] CLAUDE_COMPLETED: model=sonnet cost=$0.0451 duration=15337ms
```

Current test run (2026-02-09) without template:
```
=== Query Count ===
13+ (killed before completion)

=== Query Durations ===
[16:03:40.402] CLAUDE_COMPLETED: model=sonnet cost=$0.0795 duration=33906ms
[16:05:46.225] CLAUDE_COMPLETED: model=sonnet cost=$0.2108 duration=109091ms
[16:07:33.344] CLAUDE_COMPLETED: model=sonnet cost=$0.1447 duration=88765ms
... (and more)
```

## The Calibration Problem

Research must be calibrated to the task scope:

| Scope | Appropriate Research |
|-------|---------------------|
| "Add two numbers in Python" | Minimal: function signature, basic type handling |
| "Design authentication system" | Moderate: security patterns, session management, token formats |
| "Migrate legacy codebase to new framework" | Extensive: dependency analysis, breaking changes, migration patterns |

The current implementation has no mechanism to calibrate research depth to scope complexity.

## Constraints

Any solution must:

1. **Preserve document store discretion** - The librarian decides document names and structure
2. **Scale with scope complexity** - Simple tasks get shallow research, complex tasks get deep research
3. **Bound worst-case behavior** - Even complex tasks should not generate unbounded questions
4. **Maintain convergence** - Research should terminate, not loop indefinitely

## Proposed Approach: Objective-Driven Categorization

### Core Principle

Research tasks must have a clear **objective** (e.g., "gather all information necessary to make a comprehensive design for X"). The research process calibrates itself based on what information sources are actually needed.

### Step 1: Information Source Classification (Opus)

First query classifies the research objective into one of four categories:

| Category | Description | Example |
|----------|-------------|---------|
| 1 | No information needed | "Research how to add two numbers in Python" |
| 2 | Project information only | "Research how error handling works in this codebase" |
| 3 | Web information only | "Research current best practices for JWT token rotation" |
| 4 | Both project and web | "Research how to integrate OAuth2 into this codebase" |

**Category 1 exits immediately** - no further research needed. A sufficiently advanced model can solve the task with its training knowledge alone.

### Step 2: Gather Project Information (if Category 2 or 4)

```
┌─────────────────────────────────────────────────────────────┐
│ 2a. Determine info needs (Opus)                             │
│     "What kinds of project information are needed?"         │
│     → e.g., "source file locations", "available types",     │
│            "function signatures", "existing patterns"       │
├─────────────────────────────────────────────────────────────┤
│ 2b. Query document store (single query)                     │
│     Extract relevant existing knowledge                     │
├─────────────────────────────────────────────────────────────┤
│ 2c. Identify gaps (Haiku)                                   │
│     "What info needs are NOT satisfied by document store?"  │
├─────────────────────────────────────────────────────────────┤
│ 2d. Explore project for gaps (Haiku)                        │
│     Read files, search code, gather missing information     │
├─────────────────────────────────────────────────────────────┤
│ 2e. Store discoveries                                       │
│     Add newly gathered info to document store               │
└─────────────────────────────────────────────────────────────┘
```

### Step 3: Gather Web Information (if Category 3 or 4)

Same pattern as Step 2, but filling gaps from web search instead of project exploration:

```
┌─────────────────────────────────────────────────────────────┐
│ 3a. Determine info needs (Opus)                             │
│     "What external knowledge is needed?"                    │
│     → e.g., "algorithm details", "library APIs",            │
│            "security best practices"                        │
├─────────────────────────────────────────────────────────────┤
│ 3b. Query document store (single query)                     │
│     Extract relevant existing knowledge                     │
├─────────────────────────────────────────────────────────────┤
│ 3c. Identify gaps (Haiku)                                   │
│     "What info needs are NOT satisfied by document store?"  │
├─────────────────────────────────────────────────────────────┤
│ 3d. Web search for gaps (Haiku)                             │
│     Search, fetch, extract missing information              │
├─────────────────────────────────────────────────────────────┤
│ 3e. Store discoveries                                       │
│     Add newly gathered info to document store               │
└─────────────────────────────────────────────────────────────┘
```

### Cost Profile

| Category | Minimum Queries | Model Usage |
|----------|-----------------|-------------|
| 1 (none) | 1 | Opus (classify) |
| 2 (project) | 4 | Opus (classify, needs) + Haiku (gaps, explore) |
| 3 (web) | 4 | Opus (classify, needs) + Haiku (gaps, search) |
| 4 (both) | 7 | Opus (classify, 2x needs) + Haiku (2x gaps, 2x gather) |

**Key efficiency gains:**
- Trivial tasks (Category 1) cost only one Opus query
- Document store queried before expensive exploration
- Haiku used for mechanical tasks (gap analysis, exploration)
- Opus reserved for judgment calls (classification, determining needs)
## Evaluation Criteria

| Criterion | Weight | Description |
|-----------|--------|-------------|
| Correctness | High | Research produces findings needed for implementation |
| Efficiency | High | Minimal queries to achieve sufficient coverage |
| Adaptability | Medium | Works for trivial and complex tasks |
| Simplicity | Medium | Implementation and maintenance burden |
| Predictability | Low | Consistent behavior across similar tasks |

### Sequential Execution for Category 4

For tasks requiring both project and web information, Steps 2 and 3 execute **sequentially** (project first, then web). Rationale:

- Project exploration may uncover unknown dependencies, APIs, or patterns
- These discoveries may require additional web research to understand
- Web search needs may expand based on project findings

Example: Task "Integrate OAuth2 into this codebase"
1. Project search discovers the codebase uses `aiohttp` for HTTP
2. This triggers additional web search: "OAuth2 implementation with aiohttp"

### Gap Analysis: Partial Matches

The document store query should explicitly request a **completeness assessment** for each information need:

```python
class DocumentStoreResult(BaseModel):
    info_need: str
    found: bool
    completeness: Literal["complete", "partial", "none"]
    content: str | None
    missing_aspects: list[str]  # What's still needed
```

Both full gaps (`completeness="none"`) and partial matches (`completeness="partial"`) trigger exploration. The `missing_aspects` field guides the exploration agent on what specific information to gather.

Example:
```
info_need: "Error handling patterns in this codebase"
found: True
completeness: partial
content: "Uses Result<T, E> pattern for recoverable errors..."
missing_aspects: ["logging conventions", "error propagation between layers"]
```

### Exploration Termination Condition

No fixed budget. Exploration continues until the gathered information is **sufficient for a capable model to accomplish the downstream task**.

This requires the research task to know:
- The downstream task being researched for
- What "sufficient" means in that context

Termination heuristic for the exploration agent:
```
Given the downstream task and the information gathered so far,
could a sufficiently advanced model accomplish the task without
additional project/web information?

If yes → stop exploration
If no → continue gathering missing information
```

This is goal-oriented termination, not resource-oriented. The research depth naturally scales with task complexity.

## Implementation Status

### Completed (2026-02-09)

**Step 1: Implementation** — Done

The new objective-driven research design has been implemented in `tools/epic/tasks/research.py`. Key changes:

1. **Classification step** — Opus classifies tasks into 4 categories
2. **Category 1 exit** — Trivial tasks exit immediately without research
3. **Gap-analysis pattern** — Categories 2/3/4 follow: determine needs → query document store → identify gaps → fill gaps
4. **Model allocation**:
   - Opus: Classification, determining info needs
   - Haiku: Gap analysis, exploration, web search
5. **Sequential Category 4** — Project exploration runs before web search

Files modified:
- `tools/epic/tasks/research.py` — Complete rewrite

### Remaining

2. ~~Create a selftest for each category of research, where the document store is partially populated with the necessary information~~ **Done (2026-02-09)**

   Added 4 new selftests to `tools/epic/self_test.py`:

   | Test | Category | Description |
   |------|----------|-------------|
   | `task.research_cat1` | 1 | Trivial task, no research needed |
   | `task.research_cat2` | 2 | Project info only, partial doc store |
   | `task.research_cat3` | 3 | Web info only, partial doc store |
   | `task.research_cat4` | 4 | Both project and web, partial doc store |

   Each test:
   - Pre-populates document store with partial information
   - Creates appropriate source files (for cat 2/4)
   - Validates correct category classification via log extraction
   - Verifies `documents_produced` matches expected behavior
   - Confirms findings recorded for categories 2-4

3. Run the tests and verify that:
   - Categorization works correctly
   - Information is extracted from document store
   - Gaps are detected
   - Gaps are correctly filled

   ```bash
   epic --selftest task.research_cat1   # Test category 1
   epic --selftest task.research_cat2   # Test category 2
   epic --selftest task.research_cat3   # Test category 3
   epic --selftest task.research_cat4   # Test category 4
   ```
