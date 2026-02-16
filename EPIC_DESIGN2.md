# EPIC Design Improvements (v2)

## Status: Draft - Under Discussion

## Theoretical Foundation: Koopman's Decomposition Taxonomy

Philip Koopman's "A Taxonomy of Decomposition Strategies Based on Structures, Behaviours, and Goals" (1995, CMU) provides a framework for understanding how work can be decomposed along three fundamental axes:

- **Structures** - "what" - physical/logical components, objects, arrangements
- **Behaviours** - "how/when" - actions, processes, transformations, temporal aspects
- **Goals** - "why" - emergent properties, performance targets, capabilities

Key insights from Koopman:
1. **No single strategy is optimal** - the right decomposition depends on the problem
2. **Decomposition is hierarchical** - different strategies can be applied at different levels
3. **Design and planning are interconnected** - choosing how to decompose requires understanding the solution, and vice versa
4. **Fundamental tension**: decoupling reduces complexity but limits cross-subdesign optimisation

## Critique of Current Architecture

### Current Approach: Pure Behavioural Decomposition

The current epic tool decomposes work by **activity type** (behaviour):

```
RESEARCH -> DESIGN -> PLAN -> IMPLEMENTATION -> VERIFY
```

Each task type has fixed execution behaviour, tool access, and model selection. This is a pure behavioural decomposition - tasks are classified by *what activity they perform*, not by *what goal they achieve*.

### Problems with This Approach

1. **Artificial phase boundaries**: Research, design, and implementation are forced into separate tasks even when they naturally interleave. You can't always complete research before attempting a design. During implementation, discoveries may require exploration. The system handles this through expensive corrective replanning rather than allowing natural flow.

2. **Design-planning interconnection violated**: Koopman notes that how you decompose work (planning) depends on understanding the solution (design). The current system forces these into separate task types with separate agents and separate sessions, losing the natural feedback loop.

3. **Rigid tool access**: RESEARCH gets read+explore tools, DESIGN gets no tools (pure reasoning), IMPLEMENTATION gets write tools. But a designer might benefit from reading code, and a researcher might want to sketch a design to test its feasibility.

4. **Wasteful replanning cycles**: When implementation discovers something unexpected, the system creates a new PLAN task, which invokes a fresh Opus session, which must re-read all context, reason about the task tree, pass structural validation, AI review, and granularity check. This is an expensive corrective mechanism for what should be a natural part of execution.

5. **Task type determines behaviour, not vice versa**: The system asks "what type of task is this?" and then rigidly applies that type's execution template. A more adaptive system would ask "what does this task need to achieve?" and dynamically choose activities.

6. **Full decomposition upfront ("cutting the salami at once")**: The PLAN task must decompose the entire problem into leaf-level IMPLEMENTATION tasks in one pass. This puts enormous pressure on the planner — it must solve a very large planning problem with 21+ constraints simultaneously. The result is frequent plan rejections and costly retry loops.

## Design Principles (Constraints on Solutions)

Epic is an **agent workflow** implementation. Individual agent queries should remain focused and do one thing well. The orchestration layer composes and sequences these queries. The goals of the workflow are:

1. **Trustworthy results** - reviewed, tested, verified by independent agents
2. **Efficient decomposition** - break large work into smaller problems that fit within agent context windows, avoid solving too many problems simultaneously
3. **Economical** - use cheap/fast models for simple work, expensive models for difficult work
4. **Fast** - pick fast models where speed matters more than quality

These principles are **not changing**. What changes is how the workflow is structured.

## Proposed Design: The Recursive Problem-Solver

### Core Model

Every task is the same thing: a **problem-solver**. There is a single task type. Each task follows the same Python-controlled workflow:

```
1. ASSESS   — Estimate problem size/complexity, select execution model
2. EXECUTE  — Either solve directly (leaf) or decompose and delegate (branch)
3. REVIEW   — Independent verification of the result
4. TEST     — Build/lint/test gates
```

The assess phase determines which execution path to take:

- **Leaf path** (simple, non-composite): The problem is small enough for a single agent to solve directly. Research as needed, then implement, then verify. Similar to today's IMPLEMENTATION task but with on-demand research.

- **Branch path** (complex or composite): The problem needs decomposition. Explore enough to understand its shape, design a decomposition (choosing appropriate Koopman strategy), create subtasks, execute them, then verify the aggregate.

The recursion is the key: branch tasks create subtasks, and each subtask runs the same assess -> execute workflow. This naturally terminates when sub-problems are small enough to implement directly.

### Progressive Assessment ("The Measurement Problem")

Perfect assessment requires doing the work - you can't make the perfect plan without trying to solve the problem. The approach is to **start cheap, escalate when uncertain, and recover when wrong**.

Assessment serves two purposes simultaneously:
1. **Path selection** — leaf vs branch (does this need decomposition?)
2. **Model selection** — which model should execute the work (Haiku, Sonnet, Opus)?

#### Escalation Ladder

```
┌─────────────────────────────────────────────────────────────┐
│  TIER 1: Haiku — "Is this certainly simple?"                │
│  ├─ Quick rules-based judgement                             │
│  ├─ Inputs: goal description, verification criteria,        │
│  │          DocumentStore summary                           │
│  ├─ YES, certainly simple →                                 │
│  │   Leaf path, Haiku implementation                        │
│  └─ NO or UNSURE → escalate to Tier 2                      │
│                                                             │
│  TIER 2: Sonnet — "What is the shape of this problem?"      │
│  ├─ Deeper analysis, may read key files                     │
│  ├─ Outputs: complexity estimate, composability assessment  │
│  ├─ Simple but needs quality →                              │
│  │   Leaf path, Sonnet implementation                       │
│  ├─ Complex/composite → escalate to Tier 3                  │
│  └─ Hard but atomic (algorithmic, many edge cases) →        │
│      Leaf path, Opus implementation                         │
│                                                             │
│  TIER 3: Opus — "How should this be decomposed?"            │
│  ├─ Research + design + decomposition (branch path)         │
│  ├─ Chooses decomposition strategy (Koopman)                │
│  └─ Creates subtask hierarchy                               │
└─────────────────────────────────────────────────────────────┘
```

**Cost scales with complexity**: Simple problems get the cheapest assessment AND the cheapest implementation. Complex problems pay for expensive assessment, but that's justified because wrong decomposition is far more expensive than the assessment itself.

#### Guardrails Catch Mis-Assessment

Assessment will sometimes be wrong. The system recovers through existing mechanisms:

- **Scope circuit breaker**: If actual diff exceeds estimated magnitude, the task is stopped early. The parent task re-assesses (the problem was bigger than thought).
- **Fix loop exhaustion**: If a leaf task exhausts its retry budget, it fails. The parent can re-decompose (the problem was more complex than assessed).
- **Test/review failure**: Independent verification catches issues that the implementing agent missed.
- **Re-assessment at parent**: When a subtask fails, the parent branch task can re-evaluate its decomposition. Maybe a different strategy is needed, or the problem needs further breakdown.

This mirrors the principle: "No plan survives first contact with the enemy." The system doesn't try to assess perfectly - it assesses cheaply, starts working, and course-corrects.

### Single-Level Decomposition (Not Full Decomposition)

A critical difference from the current PLAN task: **branch tasks decompose only one level at a time**.

#### The Problem with Full Decomposition

The current PLAN task attempts to decompose the entire problem into leaf-level IMPLEMENTATION tasks in a single pass. This:
- Puts enormous pressure on the planner (solving a very large planning problem)
- Requires 21+ planning constraints to be satisfied simultaneously
- Produces frequent plan rejections and costly retry loops (up to 10 verification attempts)
- Forces the planner to make detailed decisions about sub-problems it doesn't yet fully understand

#### Decompose to Current Understanding

Instead, a branch task decomposes **only to the depth that current understanding supports**:

```
Current system (full decomposition):
  Root problem
  ├─ impl-task-1 (leaf)
  ├─ impl-task-2 (leaf)
  ├─ impl-task-3 (leaf)
  ├─ ... (15 more leaf tasks)
  └─ final-verification

New system (single-level decomposition):
  Root problem
  ├─ Sub-problem A          ← each sub-problem will
  ├─ Sub-problem B             assess itself and decide
  └─ Sub-problem C             whether to decompose further
```

Each sub-problem then independently runs the full assess -> execute workflow:

```
  Sub-problem A (assessed as complex → branch)
  ├─ Sub-problem A.1 (assessed as simple → leaf, implements directly)
  └─ Sub-problem A.2 (assessed as simple → leaf, implements directly)

  Sub-problem B (assessed as simple → leaf, implements directly)

  Sub-problem C (assessed as complex → branch)
  ├─ Sub-problem C.1 (assessed as simple → leaf)
  ├─ Sub-problem C.2 (assessed as complex → further decomposition)
  │   ├─ C.2.1 (leaf)
  │   └─ C.2.2 (leaf)
  └─ Sub-problem C.3 (assessed as simple → leaf)
```

#### Benefits

- **Simpler decomposition query**: "Break this into 2-5 sub-problems" is much easier than "produce a complete task tree with 15+ atomic tasks"
- **Simpler verification**: Check that pieces cover the problem and don't overlap, not 21 rules
- **Progressive understanding**: Each level decomposes based on what's known at that point. Sub-problems are assessed with more context than the parent had.
- **Staged constraint planning**: Top level applies few constraints (coarse structure). Each subsequent level adds its own constraints as understanding deepens. Constraints are applied incrementally, not all at once.
- **Natural termination**: Recursion stops when problems are simple enough. No need for the planner to guess which tasks are atomic - the assess phase determines this.
- **Koopman strategy per level**: The top level might use structural decomposition (by module), while a sub-problem uses goal-based decomposition (by requirement). Strategy choice is local and informed.

### Verification: Leaf vs Branch

Verification is fundamentally different for leaf and branch tasks. Verifying a solution is always simpler than producing one (a consequence of the P vs NP relationship), so review is cheap relative to the work it validates.

#### Leaf Task Verification

Leaf tasks produce code changes. Their verification is concrete and mechanical:

- **Build/lint/test gates** — does the code compile, pass linting, pass tests?
- **File-level review** — do the actual source files reflect the intended changes?
- **Fix loop** — if verification fails, fix and retry (existing mechanism)

This is essentially today's IMPLEMENTATION task verification, unchanged.

#### Branch Task Verification

Branch tasks produce no code directly — their subtasks do. Once all subtasks complete, the branch reviews the **aggregate result** against the **parent problem**. No build/lint/test (redundant while execution is sequential — subtasks already passed these gates).

Two review concerns:

1. **Completeness review**: Did the sub-problems actually solve the parent problem? The decomposition assumed "A + B + C = whole problem" — but there may be gaps, unhandled interactions between pieces, or requirements that fell through the cracks. Review the committed code against the original problem statement.

2. **Simplification review**: Did decomposition introduce unnecessary complexity? When each sub-problem is solved independently, the aggregate may have redundancies, unnecessary abstractions, over-engineering, or missed opportunities for simpler solutions that only become visible at the whole-problem level.

If the completeness review finds gaps, the branch creates additional leaf subtasks to address them. If the simplification review finds opportunities, it creates a simplification subtask.

| | Leaf Task | Branch Task |
|---|---|---|
| **Build/lint/test** | Yes (gates) | No (redundant while sequential) |
| **File-level review** | Yes | No (subtasks did this) |
| **Completeness review** | N/A | Yes (did sub-problems cover the whole?) |
| **Simplification review** | N/A | Yes (is the aggregate unnecessarily complex?) |

**Future**: When epic supports parallel subtask execution, branch tasks will also need to run build/lint/test on the merged result, since parallel subtasks may produce conflicting changes.

### Workflow Detail

```
┌──────────────────────────────────────────────────────┐
│                  TASK (Problem)                       │
│                                                      │
│  1. ASSESS (progressive escalation)                  │
│     ├─ Tier 1 (Haiku): certainly simple?             │
│     ├─ Tier 2 (Sonnet): shape and complexity?        │
│     └─ Tier 3 (Opus): decomposition design           │
│                                                      │
│  2. EXECUTE (one of two paths)                       │
│                                                      │
│     LEAF PATH (simple/atomic):                       │
│     ├─ Research (on-demand, via service)             │
│     ├─ Implement (model chosen by assessment)        │
│     ├─ Fix loop (verify → fix → verify)              │
│     └─ VERIFY: build/lint/test + file review         │
│                                                      │
│     BRANCH PATH (complex/composite):                 │
│     ├─ Research (understand problem shape)            │
│     ├─ Design + Decompose (single level only)        │
│     │   └─ Choose decomposition strategy             │
│     │       (structural, goal-based, etc.)           │
│     ├─ Create subtasks (2-5 sub-problems)            │
│     ├─ Execute subtasks (each runs full workflow)    │
│     └─ VERIFY: completeness + simplification review  │
│                                                      │
│  ON FAILURE → parent re-assesses/re-decomposes       │
└──────────────────────────────────────────────────────┘
```

### How Current Task Types Map

| Current Type    | New Equivalent                                              |
|-----------------|-------------------------------------------------------------|
| GROUP           | Branch task (a task that has decomposed into subtasks)       |
| RESEARCH        | On-demand service, invoked during assess or leaf execution   |
| DESIGN          | Part of branch path (understanding problem to decompose it) |
| PLAN            | Part of branch path (creating subtask hierarchy)            |
| IMPLEMENTATION  | Leaf task execution                                         |
| VERIFY          | Terminal phase of every task (both leaf and branch)          |

The critical difference: DESIGN and PLAN are no longer separate tasks with separate contexts. They happen **together** in the branch path, because you need to understand the solution (design) to know how to decompose it (plan). This directly addresses the Koopman insight about design-planning interconnection.

### Activities as Services

Activities (research, design synthesis, verification) are exposed as **services** with internal workflows, analogous to how the DocumentStore works today:

- **Research Service**: Given an information need, checks DocumentStore for existing knowledge, identifies gaps, explores codebase/web to fill them, stores results. Internally runs its own multi-query workflow. Callable on-demand by any task at any point.

- **Verification Service**: Given criteria, runs build/lint/test and file-level checks. Returns pass/fail with evidence.

These services keep individual agent queries focused while allowing tasks to invoke activities on-demand rather than being forced into a rigid activity-typed pipeline.

### Decomposition Strategy Selection

When a branch task decomposes its problem, it should reason about **which decomposition strategy** to apply, informed by Koopman's taxonomy:

- **Structural decomposition** — split by component/module (e.g., "refactor module A" + "refactor module B"). Good when components are independent.
- **Behavioural decomposition** — split by activity phase (e.g., "migrate data layer" + "migrate API layer"). Good when there's a clear processing pipeline.
- **Goal-based decomposition** — split by objective (e.g., "achieve requirement X" + "achieve requirement Y"). Good when requirements are independent.
- **Combined strategies** — e.g., structural at the top level, goal-based within each component.

The decomposition strategy is chosen during the branch path based on the problem's characteristics, not hard-coded into the system. Different sub-problems at different levels of the hierarchy can use different strategies.

### What This Preserves

- Focused agent queries (each does one thing well)
- Model selection per activity (economical)
- Independent verification (trustworthy)
- DocumentStore as knowledge backbone
- Task tree for hierarchical decomposition
- State persistence and resume
- TUI and progress tracking
- Fix loop with cycle/regression detection (leaf path)
- Scope circuit breaker and failure recovery

### What This Changes

- Single task type replaces six (GROUP, RESEARCH, DESIGN, PLAN, IMPLEMENTATION, VERIFY)
- Design and planning happen together in the same context (branch path)
- Research is on-demand at any point, not a mandatory first phase
- Decomposition is single-level, not full depth (recursion handles the rest)
- Decomposition strategy is chosen per-problem, not hard-coded
- Recursive self-similarity: every task follows the same workflow
- Assessment determines both execution path AND model selection
- Cost scales naturally with problem complexity
- Planning constraints applied incrementally (staged), not all at once

## Migration Strategy

### Options Considered

**Option 1: Fork** — Create a separate `epic2/` tool alongside the existing one.

- Pro: Clean slate, no risk to the working system.
- Con: Duplicates all shared infrastructure (TUI, agent wrapper, DocumentStore, git utils, state persistence, event system, metrics tracking). These are the most mature and battle-tested parts of epic. Maintaining two copies would be costly and they'd inevitably diverge.

**Option 2: Coexist** — Add a flag (e.g., `--solver recursive`) that selects between the current workflow and the new recursive solver. Shared infrastructure stays shared; only the task execution strategy differs.

- Pro: Zero duplication of infrastructure. Both strategies can be tested on the same problems for comparison. Gradual confidence building.
- Con: Needs a clean abstraction boundary between infrastructure and strategy. Some refactoring required to make the seam explicit.

**Option 3: Phase in** — Incrementally evolve the current design toward the new one, step by step, without ever having two parallel strategies.

- Pro: Lowest risk, smallest individual changes, always one code path.
- Con: Awkward intermediate states where the design is neither the old nor the new. Harder to evaluate the new design as a whole until all phases are complete.

### Recommended Approach: Coexist, then Phase Out

Use **Option 2** (coexist) as the primary strategy, with elements of **Option 3** (phasing) for the preparatory work.

#### Why This Works

The current codebase has natural seams that support coexistence:

1. **Orchestrator** (`orchestrator.py`) dispatches to task classes via a `TaskFactory` protocol. The new recursive solver would be an alternative orchestrator, not a modification of the existing one.

2. **Task classes** (`BaseTask` interface) are already abstracted. The new unified `ProblemSolverTask` is just another `BaseTask` implementation — albeit one that replaces all the others.

3. **Services are already decoupled**: DocumentStore, agent query (`query()`), git utilities, event emitter, verification config — none of these depend on specific task types. They can serve both strategies unchanged.

4. **TUI and state** need minor adaptation (single task type instead of six) but the core machinery (event emission, task tree display, phase tracking) applies to both.

#### Phased Implementation

**Phase 0: Preparatory refactoring** (within current design, no new strategy yet)

- Extract research workflow into a callable Research Service (decoupled from `ResearchTask`)
- Extract verification workflow into a callable Verification Service
- Ensure the orchestrator's task dispatch is cleanly abstracted behind `TaskFactory`
- These changes improve the current design while creating the building blocks for the new one

**Phase 1: The recursive solver** (coexists with current strategy)

- Implement `ProblemSolverTask` with the assess -> leaf/branch -> verify workflow
- Implement a new orchestrator (or orchestrator mode) that uses the recursive model
- Wire up via `--solver recursive` flag
- Both strategies share: DocumentStore, agent layer, TUI, git, events, metrics, state persistence

**Phase 2: Validation**

- Run both strategies on the same problems and compare results
- Measure: cost, quality, number of replanning cycles, time to completion
- Iterate on assessment calibration and decomposition prompts

**Phase 3: Phase out** (if validation succeeds)

- Make the recursive solver the default
- Deprecate the old strategy
- Eventually remove the old task types and orchestrator

#### What Gets Shared (No Duplication)

- `agent/` — AgentConfigFactory, query(), AgentEvents, AgentMetrics
- `document_store.py` — DocumentStore, Reader, Writer
- `tui/` — Textual app, widgets, events
- `event_emitter.py` — EventEmitter protocol and LoggingEmitter
- `git_utils.py` — commit, rollback, stage, diff
- `state.py` — EpicState, Task (with minor schema evolution for single type), save/load
- `setup.py` — branch creation, requirements capture
- `interactive.py` — pre-TUI requirements gathering
- `epic.py` — main entry point (dispatches based on `--solver` flag)

#### What's New (Recursive Solver Only)

- `tasks/solver.py` — ProblemSolverTask (the unified task type)
- `tasks/assess.py` — Progressive assessment (escalation ladder)
- `services/research.py` — Research Service (extracted from ResearchTask)
- `services/verification.py` — Verification Service (extracted from ImplementationTask)
- `orchestrator_recursive.py` — Recursive orchestrator (or mode within existing)

### Open Questions

- **Branch path query structure**: The branch path does "research, design, decompose" in a unified context. Is this one Opus query that produces subtasks, followed by an independent review query? Or should research be a separate preceding query to keep the decomposition query focused?

- **Leaf path research trigger**: In the leaf path, when does the agent invoke the research service? Options: always run a lightweight knowledge check first; let the implementing agent call it when stuck; have the assess phase flag "research needed" topics.

- **Re-decomposition mechanics**: When a parent re-assesses after subtask failure, what happens to completed subtasks? Are their committed results preserved? Does it re-decompose from scratch or incrementally adjust?

- **Assessment calibration**: The Haiku "certainly simple" check needs well-defined criteria. What makes a problem certainly simple? Candidates: single file, no external dependencies, mechanical transformation, well-understood pattern. Need to calibrate empirically.

- **Koopman strategy prompting**: How to present decomposition strategies to the agent? Full taxonomy in the prompt, or distilled heuristics?
