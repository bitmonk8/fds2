# EPIC Design Improvements (v2)

## Status: Design Complete - Ready for Implementation Planning

## Table of Contents

1. [Theoretical Foundation: Koopman's Decomposition Taxonomy](#theoretical-foundation-koopmans-decomposition-taxonomy)
2. [Critique of Current Architecture](#critique-of-current-architecture)
3. [Design Principles](#design-principles-constraints-on-solutions)
4. [Core Model: The Recursive Problem-Solver](#core-model-the-recursive-problem-solver)
5. [Assessment](#assessment)
6. [Guardrails and Recovery](#guardrails-and-recovery)
7. [Context Propagation and Discovery Flow](#context-propagation-and-discovery-flow)
8. [Single-Level Decomposition](#single-level-decomposition)
9. [Verification](#verification)
10. [Activities as Services](#activities-as-services)
11. [Decomposition Strategy Selection](#decomposition-strategy-selection)
12. [Workflow Summary](#workflow-summary)
13. [Implementation Plan](#implementation-plan)
14. [Appendix: Cost Model and Retry Economics](#appendix-cost-model-and-retry-economics)

---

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

## Core Model: The Recursive Problem-Solver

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

**Root task is always a branch.** The root has no parent, so leaf-path failure at root has no recovery machinery (no parent to run Opus recovery, no scope-exceeded bubbling target). Forcing root=branch eliminates this edge case: even a trivial problem decomposes into a single leaf subtask, which then has a parent with full recovery capability. Root still runs assessment for model selection (picking the Design+Decompose model), but the path result is overridden to branch regardless of assessment output. Cost: one extra decomposition call for trivial problems — a Haiku assessment plus a cheap decomposition. This also guarantees branch-level verification (correctness + completeness review) on the final aggregate result.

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

- Single task type replaces six (GROUP, RESEARCH, DESIGN, PLAN, IMPLEMENTATION, VERIFY). This is not a simplification — the unified type contains more internal complexity (two execution paths, escalation chains, checkpointing) than any single old type. The purpose is not to reduce complexity but to eliminate artificial phase boundaries: design, planning, and research naturally interleave and inform each other, and forcing them into separate task types with separate contexts breaks that feedback loop.
- Design and planning happen together in the same context (branch path)
- Research is on-demand at any point, not a mandatory first phase
- Decomposition is single-level, not full depth (recursion handles the rest)
- Decomposition strategy is chosen per-problem, not hard-coded
- Recursive self-similarity: every task follows the same workflow
- Assessment determines both execution path AND model selection
- Cost scales naturally with problem complexity
- Planning constraints applied incrementally (staged), not all at once

## Assessment

### The Measurement Problem

Perfect assessment requires doing the work - you can't make the perfect plan without trying to solve the problem. The approach is to **start cheap, escalate when uncertain, and recover when wrong**.

Assessment serves three purposes simultaneously:
1. **Path selection** — leaf vs branch (does this need decomposition?)
2. **Model selection** — which model should execute the work (Haiku, Sonnet, Opus)?
3. **Magnitude estimation** — expected diff size (max lines modified/added/deleted) for the scope circuit breaker. Magnitude estimates are produced by the **parent branch during decomposition**, not by the leaf's own assessment — the parent has broader context about the overall problem and how work is divided. Branch tasks produce no magnitude estimate for themselves; a branch's effective magnitude is the sum of its children's actuals.

### Assessment Call

A single Haiku assessment call returns `{path, model, rationale}`. (Magnitude estimates are produced by the parent branch during decomposition, not during assessment.) Inputs: goal description, verification criteria, DocumentStore summary, Research Service. Path selection (leaf vs branch) and model selection (Haiku/Sonnet/Opus) are **orthogonal decisions** resolved in the same call — a problem can be atomic but require Opus-level reasoning, or composite but trivially decomposable by Sonnet. For leaf tasks, `model` selects the implementing agent. For branch tasks, `model` selects the Design+Decompose agent — decomposition difficulty varies per problem, so assessment must select it. Other branch activities have fixed model assignments because their difficulty is predictable (checkpoint=Haiku, recovery=Opus, verification=Sonnet).

**Tie-breaking bias**: branch. Recovery cost is asymmetric — branch→leaf wastes one Haiku call; leaf→branch triggers rollback + Opus recovery.

If Haiku is uncertain about model selection, it says so, and a Sonnet follow-up assessment resolves the ambiguity. This is conditional escalation, not a mandatory second phase.

All four path×model combinations are expressible:

| Path | Model | Example |
|---|---|---|
| Leaf | Haiku | Rename a variable across one file |
| Leaf | Opus | Implement a novel lock-free algorithm in one file |
| Branch | Sonnet | Split work across 3 independent modules (obvious boundaries) |
| Branch | Opus | Decompose a cross-cutting concern with subtle coupling |

### Calibration: What Haiku Can Solve

The key distinction is not file count or line count — it's whether the task is a **known pattern applied to specific code** (Haiku) vs **novel reasoning about unfamiliar structure** (escalate).

**Haiku territory** (leaf path, Haiku implementation):
- Single-file edits with clear intent: bug fixes, renames, refactors
- Mechanical transformations: applying a well-understood pattern to specific code
- Boilerplate generation, scaffolding from templates
- Well-constrained tasks with clear acceptance criteria or tests
- Localized changes that don't require cross-file reasoning

**Escalate to Sonnet/Opus**:
- Novel algorithmic design, creative problem-solving
- Multi-file reasoning, cross-cutting architectural changes
- Loosely specified tasks (Haiku tends to over-engineer when unconstrained)
- Tasks requiring understanding of unfamiliar code structure

**Calibration bias: slightly over-optimistic, coupled with fast escalation.** It is better to route a borderline task to Haiku and escalate on failure than to never discover that Haiku could have handled it — but only if escalation is fast. The economics depend on the retry budget before escalation, not the initial routing decision. See [Appendix: Cost Model](#appendix-cost-model-and-retry-economics) for the full analysis.

### Retry Budget

Every leaf task gets **3 fix-loop retries** (1 initial attempt + 3 retries = 4 total attempts per model tier) before escalating to the next model tier (or failing at Opus). Retries are iterative — each attempt sees the previous attempt's build/lint/test failures and tries to fix them. This is well below the breakeven thresholds at all model tiers (see [Appendix](#appendix-cost-model-and-retry-economics)).

## Guardrails and Recovery

Assessment will sometimes be wrong. The system recovers through layered mechanisms, ordered from cheapest to most expensive:

- **Scope circuit breaker**: The assessment estimates diff magnitude when creating leaf subtasks (max lines modified/added/deleted, conservatively rounded up by 50%). During leaf execution, actual diff stats are measured via `git diff --numstat` after each implementation attempt. If any metric exceeds 3× the estimate, the leaf's changes are rolled back and the task fails immediately with a `SCOPE_EXCEEDED` discovery — bypassing the fix loop entirely. This is the cheapest guardrail: it triggers after a single attempt (N=1 effective), keeping the economics firmly in the "fail fast" column of the cost table in the [Appendix](#appendix-cost-model-and-retry-economics).
- **Retry budget exhaustion**: If a leaf task exhausts its 3 retries, it escalates to the next model tier rather than failing outright. This is cheaper than parent-level recovery because the task context is preserved.
- **Model escalation**: When retries exhaust, the task re-attempts with the next tier model (Haiku→Sonnet→Opus). The assessment's magnitude estimates and verification criteria carry forward — only the implementing model changes.
- **Test/review failure**: Independent verification catches issues that the implementing agent missed.
- **Terminal leaf failure**: When a leaf exhausts 3 retries at Opus (the highest tier), its changes are rolled back and it enters `failed` state with its attempt history preserved. Leaves never leave partial changes committed — a leaf either succeeds (changes committed) or fails (changes fully rolled back).
- **Recovery at parent**: When a subtask fails (including terminal leaf failure), the parent branch task invokes an Opus recovery assessment (see below). This is the most expensive recovery path and indicates the decomposition itself was wrong, not just the model selection.
- **Depth cap** (depth 8, configurable): Any task at depth 8 is forced to the leaf path. Depths 0-7 may branch (8 branching levels); with 2-5 subtasks per level this yields up to ~390K potential leaves (5^8) — sufficient for any realistic epic. This catches runaway assessment (each level judging "just too complex" without reducing the problem) with a simple numeric check.

This mirrors the principle: "No plan survives first contact with the enemy." The system doesn't try to assess perfectly — it assesses cheaply, starts working, and escalates fast when wrong.

### Recovery After Subtask Failure

The right recovery approach depends on context — why the subtask failed, how much completed work remains valid, whether the failure invalidates the decomposition strategy itself. This is too situational for fixed rules, so recovery is delegated to an Opus agent.

The process:

1. **Record the failure** in the DocumentStore: the approach taken, what went wrong, what was learned. This prevents repeating the same failed approach.
2. **Invoke Opus recovery assessment**: The parent branch presents the failure to an Opus agent with full context — original problem, decomposition rationale, completed subtask results, and the failure record.
3. **Recovery agent chooses approach**: Options range from incremental adjustment (add/modify subtasks, preserve completed work) to full re-decomposition (discard and rethink the approach). The agent decides based on the nature of the failure.

The DocumentStore record is the key enabler: without knowing what was tried and why it failed, the recovery agent risks repeating the same approach.

**Recovery attempt limit**: Each branch task allows a maximum of **2 recovery rounds**. If a subtask fails, recovery creates new subtasks; if those also fail, a second recovery round is attempted. If the second recovery also fails, the branch itself enters `failed` state and escalates to its parent (or terminates the epic if at root). This prevents unbounded recovery loops in pathological cases where the decomposition approach is fundamentally wrong.

### Git Commit Strategy

- **Leaf tasks commit individually on success.** Each successful leaf creates a git commit with its changes. This gives fine-grained rollback granularity — if a later sibling fails, earlier siblings' commits are preserved.
- **Branch tasks do not commit.** They produce no code directly. Their result is the sequence of their children's commits.
- **Rollback scope is per-leaf only.** When a leaf fails (scope exceeded, retry exhaustion, terminal failure), only that leaf's uncommitted working changes are rolled back. Completed siblings' commits are untouched.
- **Recovery may build on or replace earlier work.** Recovery re-decomposition can create new leaf tasks that modify or revert earlier siblings' committed code. If recovery determines an earlier sibling's work is invalid, it creates a leaf task that replaces it — the git history records both the original and the fix. Recovery-spawned subtasks receive **fresh magnitude estimates** from the Opus recovery agent (not inherited from the original decomposition), since they operate against a different code baseline and their diff sizes are unpredictable from the original plan.

## Context Propagation and Discovery Flow

### The Two-Channel Model

Context flows through two channels with different characteristics:

| Channel | Content | Size | Delivery | Purpose |
|---|---|---|---|---|
| **Task metadata** (structural map) | Goal, verification criteria, discovery summaries | Small (injected) | Automatic — assembled and injected into every agent query | Know what exists, ask the right questions |
| **DocumentStore** | Full research, analysis, code findings, failure records | Large (queried) | On-demand — agent queries when it needs detail | Get complete information |

The task metadata acts as a **table of contents** for the DocumentStore. An agent sees "sibling A discovered that auth tokens are stored in two places" (task metadata) and can query the DocumentStore for the full analysis of the dual-storage issue. Without the summary, the agent wouldn't know to ask.

### Structural Map Injection

The existing `_build_structural_map` concept extends to include discoveries. When an agent starts work on a task, it receives:

- **Own task**: goal description, verification criteria
- **Parent task**: goal, decomposition rationale, discoveries (if any)
- **Ancestor chain**: one-line goal + discoveries per ancestor (compressed with distance)
- **Completed siblings**: goal, outcome, discovery summaries
- **Pending siblings**: goal only (so the agent understands its place in the sequence)

This gives each agent enough orientation to work effectively without loading the full history of every related task.

### Discovery Recording (Symmetric Write)

When an agent discovers that reality differs from assumptions, it writes to both channels:

1. **DocumentStore**: Full detail — what was found, evidence, implications, relevant file paths and code references
2. **Own task metadata**: High-density summary — enough for another agent to formulate the right DocumentStore queries, not enough to reconstruct the full finding

Discovery summaries should be 1-3 sentences: what was assumed, what was actually true, and what this affects. Example: *"Assumed a single token store in session.py. Found a second legacy store in legacy_auth.py with different expiry semantics. Affects any work that reads or validates tokens."*

### Discovery Bubbling (Parent-Filtered)

Discoveries propagate upward through the task hierarchy, but each level acts as a relevance filter:

```
Subtask A discovers something
├─ Records on itself + DocumentStore
├─ Parent gets inter-subtask checkpoint
│   ├─ "Does this affect remaining subtasks?" → replan if yes
│   └─ "Does this affect MY scope/assumptions?"
│       ├─ YES → record as own discovery → grandparent checkpoint
│       └─ NO → discovery stays at this level
```

The parent is the natural filter — it understands its own scope and can judge whether a child's discovery is locally contained or has broader implications. A discovery about a local implementation detail ("this file uses tabs") stops at the leaf. A discovery about architectural assumptions ("there is no public API for this module") bubbles to wherever the integration approach was decided.

This is recursive: if the parent records a discovery on itself, *its* parent gets the same checkpoint opportunity. Propagation stops when a level judges the discovery irrelevant to its scope.

### Inter-Subtask Checkpoint

Between sequential subtask executions, the parent branch inspects completed subtask results. If the subtask recorded discoveries, the parent runs a lightweight re-assessment:

1. **Review discoveries** from the just-completed subtask
2. **Judge impact on remaining subtasks**: Should the next subtask proceed as planned? Should it be modified? Should the remaining plan be re-decomposed?
3. **Judge upward propagation**: Does this discovery affect the parent's own scope or its parent's assumptions? If yes, record as own discovery (triggering the same checkpoint one level up when *this* branch task completes).

The checkpoint agent is always Haiku — this is a classification task (does this discovery affect remaining subtasks or parent scope?), not a planning or reasoning task. The checkpoint produces one of three outcomes: (a) **proceed** — no impact on remaining subtasks, (b) **adjust** — the discovery affects remaining subtasks but doesn't invalidate the decomposition strategy; the branch's own decomposition model (the model selected during assessment) modifies the goals or verification criteria of pending subtasks, or adds/removes subtasks within the existing structure, or (c) **escalate to Opus recovery** — the discovery invalidates the decomposition strategy itself, triggering the full Opus recovery mechanism described in "Recovery After Subtask Failure." The adjust path handles the common case where a discovery requires minor replanning (e.g., a subtask's goal needs refinement based on what a sibling found) without paying Opus cost. Opus recovery is reserved for cases where the decomposition approach is fundamentally wrong.

**No discoveries** → proceed to next subtask without checkpoint (the common case, no overhead). The orchestrator checks whether the completed subtask's `discoveries` list is non-empty before invoking the checkpoint.

## Single-Level Decomposition

A critical difference from the current PLAN task: **branch tasks decompose only one level at a time**.

### The Problem with Full Decomposition

The current PLAN task attempts to decompose the entire problem into leaf-level IMPLEMENTATION tasks in a single pass. This:
- Puts enormous pressure on the planner (solving a very large planning problem)
- Requires 21+ planning constraints to be satisfied simultaneously
- Produces frequent plan rejections and costly retry loops (up to 10 verification attempts)
- Forces the planner to make detailed decisions about sub-problems it doesn't yet fully understand

### Decompose to Current Understanding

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

Subtasks execute sequentially in declaration order (depth-first preorder traversal of the task tree). Sequential execution is a deliberate constraint carried from the existing design: it simplifies implementation, keeps TUI output and logging coherent (parallel execution is harder to monitor), and prioritises cost control and correctness over throughput while the design matures. Parallel execution is a future optimisation, not a current goal. Each sub-problem runs the full assess -> execute workflow before the next begins:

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

### Benefits

- **Simpler decomposition query**: "Break this into 2-5 sub-problems" is much easier than "produce a complete task tree with 15+ atomic tasks." The subtask count has a **hard floor of 2** (fewer means the task should have been assessed as leaf) and a **soft ceiling of 5** (6-7 accepted, 8+ rejected and retried)
- **Simpler verification**: Check that pieces cover the problem and don't overlap, not 21 rules
- **Progressive understanding**: Each level decomposes based on what's known at that point. Sub-problems are assessed with more context than the parent had.
- **Staged constraint planning**: Top level applies few constraints (coarse structure). Each subsequent level adds its own constraints as understanding deepens. Constraints are applied incrementally, not all at once.
- **Natural termination**: Recursion stops when problems are simple enough. No need for the planner to guess which tasks are atomic - the assess phase determines this.
- **Koopman strategy per level**: The top level might use structural decomposition (by module), while a sub-problem uses goal-based decomposition (by requirement). Strategy choice is local and informed.

## Verification

Verification is fundamentally different for leaf and branch tasks. In practice, verifying a solution is substantially cheaper than producing one — a reviewer checks known code against stated intent, while the implementer must navigate an open-ended search space. This makes review a good place to use cheaper models.

**Verification model selection:**
- **Leaf verification**: max(Haiku, implementing model) capped at Sonnet. Haiku-implemented leaves get Haiku verification; Sonnet- or Opus-implemented leaves get Sonnet verification. This avoids Haiku reviewing output from tasks that were escalated precisely because they required stronger reasoning, without paying Opus cost for verification.
- **Branch verification**: Sonnet. Cross-subtask reasoning over the aggregate diff is beyond Haiku's capability but does not require Opus.

### Leaf Task Verification

Leaf tasks produce code changes. Their verification is concrete and mechanical:

- **Build/lint/test gates** — does the code compile, pass linting, pass tests?
- **File-level review** — do the actual source files reflect the intended changes?
- **Local simplification review** — did the changes create local simplification opportunities? The leaf task has the best context for this: it just wrote the code and can spot now-redundant code, duplication of nearby functionality, or cleanup opportunities within the files it touched. This is the boy scout principle — leave the code in an equal or better state.
- **Fix loop** — if verification fails, fix and retry (existing mechanism)

### Branch Task Verification

Branch tasks produce no code directly — their subtasks do. Since subtasks execute sequentially (each completing build/lint/test before the next begins), the branch skips redundant build/lint/test on the aggregate. Once all subtasks complete, the branch reviews the **aggregate result** against the **parent problem**.

Three review concerns:

1. **Correctness review**: Does the aggregate result satisfy the parent task's objectives? This goes beyond checking that sub-problems were completed — it verifies that the combined output is correct as a whole. Interface compatibility between sibling subtasks (e.g., subtask A exposes an API, subtask B consumes it — does the contract match?), unhandled interactions between pieces, and requirements that fell through decomposition gaps are all in scope. Review the committed code against the original problem statement.

2. **Completeness review**: Did the sub-problems cover the whole problem? The decomposition assumed "A + B + C = whole problem" — are there gaps or requirements that no subtask addressed?

3. **Aggregate simplification review**: Did decomposition introduce unnecessary complexity? When each sub-problem is solved independently, the aggregate may have redundancies, unnecessary abstractions, over-engineering, or missed opportunities for simpler solutions that only become visible at the whole-problem level. This is cross-file and cross-subtask simplification that individual leaf tasks cannot see.

If correctness or completeness review finds issues, the branch creates additional subtasks to address them. If simplification review finds opportunities, a simplification subtask is created. These verification-spawned subtasks are normal tasks — they go through the full assess→execute workflow like any other subtask and may decompose further if the fix is complex. **Branch verification is capped at 3 fix rounds.** Each round may create one or more fix/simplification subtasks; after those execute, the branch re-verifies. If issues persist after 3 rounds, the branch fails and escalates to its parent via the standard recovery mechanism (Opus recovery assessment). This prevents unbounded fix loops at the branch level — if 3 rounds of targeted fixes cannot resolve integration issues, the decomposition itself is likely wrong and the parent must reassess. **Root exception**: Since root has no parent, root branch verification escalates to Opus for one additional fix round after the standard 3 Sonnet rounds. If the Opus round also fails, the epic terminates as failed with a summary of what was accomplished and what verification issues remain.

**Simplification is a shared responsibility across the task hierarchy.** Leaf tasks handle local simplification (within the files they touch), while branch tasks handle aggregate simplification (across the combined output of their subtasks). Neither scope substitutes for the other — the leaf has the best local context, the branch has the best cross-cutting context.

| | Leaf Task | Branch Task |
|---|---|---|
| **Build/lint/test** | Yes (gates) | No (redundant while sequential) |
| **File-level review** | Yes | No (subtasks did this) |
| **Correctness review** | N/A | Yes (aggregate result meets parent objectives?) |
| **Completeness review** | N/A | Yes (did sub-problems cover the whole?) |
| **Local simplification** | Yes | N/A (no files touched directly) |
| **Aggregate simplification** | N/A | Yes (cross-file/cross-subtask redundancy) |

**Context management**: Branch verification agents have access to sub-agent spawning (the Task tool or equivalent). When the aggregate diff is too large for a single agent's context window, the verification agent manages this itself — spawning sub-agents to review chunks of the diff, then synthesizing their findings. No orchestrator-level chunking logic or thresholds are needed; the agent decides whether to review inline or delegate based on what fits in its context. This mirrors how Claude Code handles large codebases: the coordinating agent holds the plan and summaries, sub-agents hold the detail.

**Future**: When epic supports parallel subtask execution, branch tasks will also need to run build/lint/test on the merged result, since parallel subtasks may produce conflicting changes.

## Activities as Services

Activities (research, design synthesis, verification) are exposed as **services** with internal workflows, analogous to how the DocumentStore works today:

- **Research Service**: Given an information need, checks DocumentStore for existing knowledge, identifies gaps, explores codebase/web to fill them, stores results. Internally runs its own multi-query workflow, always using Haiku — the calling agent scopes each research query narrowly enough that individual queries are information retrieval, even when the overall investigation is complex. Novel reasoning about the retrieved information happens in the caller's context, not the research service. Exposed as a **tool** to the calling agent — the agent asks questions, the research service answers in a separate context. This keeps the caller's context focused on its primary task (design, decomposition, or implementation) while research exploration happens independently. Returns a structured response containing: (1) free-text answer addressing the caller's question, and (2) a list of DocumentStore section-level references (`FILENAME > Section` format) that the answer draws from, so the caller can trace claims back to source material. Implemented as a free function (`research_query()`) rather than a class — the service carries no state between calls.

- **Verification Service**: Given criteria, runs build/lint/test and file-level checks. Returns pass/fail with evidence.

These services keep individual agent queries focused while allowing tasks to invoke activities on-demand rather than being forced into a rigid activity-typed pipeline. The research service is demand-driven: the designer/decomposer calls it when it hits an uncertainty, not as a mandatory preamble. This avoids the chicken-and-egg problem of trying to front-load research before the design questions are known.

## Decomposition Strategy Selection

When a branch task decomposes its problem, it should reason about **which decomposition strategy** to apply. Koopman's taxonomy provides a **descriptive vocabulary** for this reasoning — three axes (structural, behavioural, goal-based) that name what the agent is already doing intuitively. The taxonomy is not prescriptive ("you must use structural decomposition here") but descriptive ("this decomposition splits along structural lines"). Giving agents the vocabulary helps them reason explicitly about their choices and communicate them in discovery records and decomposition rationales.

A condensed form of the taxonomy is included in decomposition prompts:
- **Structural** — by component, module, or logical boundary ("split by what it touches")
- **Behavioural** — by activity phase or processing stage ("split by what happens when")
- **Goal-based** — by requirement, capability, or objective ("split by what it achieves")
- Combinations are common and expected; most real decompositions mix axes

Anthropic's research on Constitutional AI ([Specific vs General Principles](https://www.anthropic.com/research/specific-versus-general-principles-for-constitutional-ai)) found that large models generalise well from broad principles, while specific examples add fine-grained calibration. Their [multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system) confirmed this in practice: prompts that instil good heuristics outperformed rigid rules.

Accordingly, decomposition prompts present the taxonomy as vocabulary alongside **principles with calibration examples**. The taxonomy names the options; the principles guide the choice. Rules invite mechanical misapplication — the agent pattern-matches on surface features rather than reasoning about the problem.

**Principles** (the "why" of good decomposition):
- Sub-problems should be independently solvable with minimal coupling
- Boundaries should fall where interfaces are narrow and well-defined
- Each piece should be verifiable in isolation
- Decomposition should match the problem's natural structure, not a fixed template

**Calibration examples** (concrete "how" for precision):
- "Module A and Module B are independent → split by component, work in parallel"
- "Feature requires data layer change then API change → split by layer, sequence them"
- "Three independent requirements → split by requirement, each self-contained"
- "Tightly coupled changes across files → keep together as one leaf task, don't force-split"

**Anti-patterns** (what bad decomposition looks like):
- Splitting tightly-coupled work across tasks (creates integration risk)
- Forcing a fixed number of sub-tasks regardless of problem shape

The decomposition strategy is chosen during the branch path based on the problem's characteristics, not hard-coded into the system. Different sub-problems at different levels of the hierarchy can use different strategies.

## Workflow Summary

```
┌──────────────────────────────────────────────────────┐
│                  TASK (Problem)                       │
│                                                      │
│  1. ASSESS (Haiku, escalate if uncertain)             │
│     ├─ Path: leaf or branch?                         │
│     └─ Model: Haiku / Sonnet / Opus                  │
│                                                      │
│  2. EXECUTE (one of two paths)                       │
│                                                      │
│     LEAF PATH (simple/atomic):                       │
│     ├─ Implement (model chosen by assessment)        │
│     │   └─ Research Service available as tool         │
│     ├─ Fix loop (verify → fix → verify)              │
│     └─ VERIFY: build/lint/test + file review         │
│                                                      │
│     BRANCH PATH (complex/composite):                 │
│     ├─ Design + Decompose (single level only)        │
│     │   ├─ Research Service available as tool         │
│     │   └─ Choose decomposition strategy             │
│     │       (structural, goal-based, etc.)           │
│     ├─ Create subtasks (2-5 sub-problems)            │
│     ├─ Execute subtasks sequentially (DFS preorder)   │
│     └─ VERIFY: correctness + completeness +           │
│     │         simplification review                   │
│                                                      │
│  ON FAILURE → record in DocumentStore,               │
│               Opus recovery assessment at parent     │
└──────────────────────────────────────────────────────┘
```

## Implementation Plan

### Codebase Seams

The current codebase has natural seams that support coexistence during development:

1. **Orchestrator** (`orchestrator.py`) dispatches to task classes via a `TaskFactory` protocol. The new recursive solver is an alternative orchestrator, not a modification of the existing one.

2. **Task classes** (`BaseTask` interface) are already abstracted. The new unified `ProblemSolverTask` is another `BaseTask` implementation.

3. **Services are already decoupled**: DocumentStore, agent query (`query()`), git utilities, event emitter, verification config — none depend on specific task types. They serve both strategies unchanged.

4. **TUI and state** need minor adaptation (single task type instead of six) but the core machinery (event emission, task tree display, phase tracking) applies to both.

### New Modules

- `tasks/solver.py` — ProblemSolverTask (the unified task type)
- `tasks/assess.py` — Progressive assessment (escalation ladder)
- `services/research.py` — Research Service (extracted from ResearchTask)
- `services/verification.py` — Verification Service (extracted from ImplementationTask)
- `orchestrator_recursive.py` — Recursive orchestrator (or mode within existing)

### Shared Infrastructure (No Duplication)

- `agent/` — AgentConfigFactory, query(), AgentEvents, AgentMetrics
- `document_store.py` — DocumentStore, Reader, Writer
- `tui/` — Textual app, widgets, events
- `event_emitter.py` — EventEmitter protocol and LoggingEmitter
- `git_utils.py` — commit, rollback, stage, diff
- `state.py` — EpicState, Task (schema below), save/load
- `setup.py` — branch creation, requirements capture
- `interactive.py` — pre-TUI requirements gathering
- `epic.py` — main entry point (dispatches based on `--solver` flag)

### Task State Schema

The unified `ProblemSolverTask` carries these fields (replacing the per-type field sets):

| Field | Type | Description |
|---|---|---|
| `id` | `str` | Unique task identifier |
| `parent_id` | `str \| None` | Parent task (None for root) |
| `goal` | `str` | Problem description |
| `verification_criteria` | `list[str]` | How to judge success |
| `path` | `"leaf" \| "branch" \| None` | Execution path; None before assessment completes, then set permanently |
| `phase` | `enum` | `pending → assessing → executing → verifying → completed \| failed` |
| `model` | `str \| None` | Model selected by assessment (implements for leaf, decomposes for branch) |
| `current_model` | `str \| None` | Model currently executing (differs from `model` after escalation) |
| `attempts` | `list[{model, outcome}]` | Retry/escalation history; needed for resume |
| `subtask_ids` | `list[str]` | Child task IDs (empty for leaves) |
| `magnitude_estimate` | `{lines_modified, lines_added, lines_deleted} \| None` | Set by parent branch during decomposition for leaf tasks; None for branches |
| `discoveries` | `list[str]` | Summary strings for context propagation (1-3 sentences each) |
| `decomposition_rationale` | `str \| None` | Branch only: why this decomposition strategy was chosen |
| `depth` | `int` | Depth in task tree (root=0); used for depth cap enforcement |

### Phases

**Phase 0: Preparatory refactoring** (within current design, no new strategy yet)

**Status: Planning complete — ready for implementation**

The goal is to extract reusable services from existing task classes without changing behaviour. The existing tasks continue to work — they just delegate to the new services internally. The `TaskFactory` protocol is already cleanly abstracted (no work needed).

**Phase 0.1: Research Service** — `services/research.py`

Extract the research workflow from `ResearchTask` into a callable service. The service answers questions by checking the DocumentStore for existing knowledge, identifying gaps, and filling them via codebase exploration or web search.

Interface (`services/research.py`):
```python
class ResearchScope(IntFlag):
    """Where to look for information."""
    PROJECT = auto()
    WEB = auto()
    BOTH = PROJECT | WEB

@dataclass
class ResearchResult:
    answer: str                    # Free-text answer to the question
    document_refs: list[str]       # DocumentStore section refs ("FILENAME > Section" format)
    gaps_filled: int               # Number of new explorations performed

async def research_query(
    context: AgentContext,
    emitter: EventEmitter,
    question: str,              # The information need (callers bake in any background context)
    writer_task_id: str,        # Task ID for DocumentStore changelog attribution
    scope: ResearchScope,       # PROJECT, WEB, or BOTH
) -> ResearchResult:
    """Answer an information need. Checks DocumentStore first, explores to fill gaps."""
```

Note: `DocumentStoreReader.query()` returns a `QueryResult` object (not a plain string) with `.extract`, `.sources`, and `.document_refs` fields. The `.document_refs` field provides section-level provenance in `"FILENAME > Section"` format.

Extraction mapping from `ResearchTask`:
- `_query_document_store()` → service checks existing knowledge
- `_identify_gaps()` → service determines if exploration is needed
- `_explore_project_gap()` / `_search_web_gap()` → service fills gaps (Haiku, with tools)
- `_determine_project_needs()` / `_determine_web_needs()` → stays in `ResearchTask` (Opus classification of broad objectives into specific questions is task-level orchestration, not a service concern)
- Classification (`_classify()`) → stays in `ResearchTask` (determines *whether* to call the service at all)

After extraction, `ResearchTask` becomes a thin orchestrator: classify → determine needs → compose a single composite question (with requirements, scope, and all needs) → call `research_query()` once per gather step → record results. Callers bake background context (requirements, scope) and all information needs into the question string rather than making per-need calls. The `InfoNeed`/`InfoNeedsList` schemas remain in `tasks/research.py` as task-level orchestration types — the service accepts a plain question string. The research workflow logic moves to the service; the task retains only its orchestration flow, needs determination, and phase management.

**Phase 0.2: Verification Service** — `services/verification.py`

Extract the build/lint/test execution from `ImplementationTask` and `VerifyTask` into a callable service. The service runs verification steps and returns structured results.

Interface:
```python
@dataclass
class StepResult:
    name: str                      # Step name (e.g., "Build", "Lint", "Test")
    passed: bool
    output: str                    # Raw output (truncated/deduplicated)
    duration_s: float

@dataclass
class VerificationResult:
    passed: bool                   # All steps passed
    step_results: list[StepResult]
    first_failure: StepResult | None  # First failing step (for fix loop context)

class VerificationService:
    def __init__(self, config: VerificationConfig, project_root: Path, emitter: EventEmitter): ...

    async def run_all(self) -> VerificationResult:
        """Run all configured verification steps sequentially."""

    async def run_step(self, name: str, *, timeout_s: float = 120) -> StepResult:
        """Run a single named verification step."""
```

Extraction mapping:
- `ImplementationTask._run_verification_step()` → `VerificationService.run_step()`
- Error deduplication (`deduplicate_errors()`, `truncate_output()`) → service-internal helpers
- `VerifyTask._run_project_verification()` → delegates to `VerificationService.run_all()`
- Fix loop, scope circuit breaker, model escalation → stay in `ImplementationTask` (task-level orchestration)
- Criteria verification (agent-based) → stays in `VerifyTask` (requires reasoning, not mechanical execution)

After extraction, both `ImplementationTask` and `VerifyTask` delegate their mechanical verification to the service. The fix loop in `ImplementationTask` calls `run_step()` or `run_all()` and uses the structured `VerificationResult` instead of managing subprocess execution directly.

**Phase 0.3: Wire existing tasks to new services**

Refactor `ResearchTask`, `ImplementationTask`, and `VerifyTask` to use the extracted services. This is a behaviour-preserving refactor — all existing tests and workflows must produce identical results. Validate by running the existing test suite and confirming no regressions.

**Ordering**: 0.1 and 0.2 are independent (can be done in either order). 0.3 depends on both. Phase 0.1 includes wiring ResearchTask to the new service (the research portion of 0.3) to avoid a dead-code intermediate state.

**Phase 1: The recursive solver**

- Implement `ProblemSolverTask` with the assess -> leaf/branch -> verify workflow
- Implement a new orchestrator (or orchestrator mode) that uses the recursive model
- Wire up via `--solver recursive` flag
- Both strategies share: DocumentStore, agent layer, TUI, git, events, metrics, state persistence

**Phase 2: Validation**

- Run both strategies on the same problems and compare results
- Measure: cost, quality, number of replanning cycles, time to completion
- Iterate on assessment calibration and decomposition prompts

### Migration Strategy

The new recursive solver coexists with the current workflow via the `--solver recursive` flag during Phases 1-2. Once validation succeeds:

- Make the recursive solver the default
- Deprecate the old strategy
- Remove the old task types and orchestrator

## Appendix: Cost Model and Retry Economics

### When Over-Optimism Pays Off

At current pricing (per 1M tokens, input/output): Haiku 4.5 ($1/$5), Sonnet 4.5 ($3/$15), Opus 4.6 ($15/$75). The Haiku:Sonnet:Opus cost ratio is 1:3:15 regardless of input/output token mix (the ratios cancel algebraically).

Let **H** = cost of one Haiku attempt, **S** = 3H (Sonnet attempt), **O** = 15H (Opus attempt). For a task with failure rate **f** (probability the cheaper model can't solve it) and **N** total attempts before escalating (1 initial + N−1 retries):

**Expected cost of try-cheap-first** = (1−f)·H + f·(N·H + S) = H + f·((N−1)·H + S)

**Breakeven** (vs Sonnet-first at cost S): **f = 2 / (N + 2)**

| Total attempts (N) | Haiku→Sonnet breakeven | Sonnet→Opus breakeven |
|---|---|---|
| 1 (fail fast) | 67% | 80% |
| 2 | 50% | 67% |
| 3 | 40% | 57% |
| 4 (default: 1 initial + 3 retries) | 33% | 50% |
| 5 | 29% | 44% |

The Sonnet→Opus column uses the same formula with S and O: f = (O−S)/((N−1)·S + O) = 4/(N+4). With the default retry budget of 3 retries (N=4 total attempts), the Haiku→Sonnet breakeven is 33% and Sonnet→Opus is 50%.

**Key insight: the retry budget is the dominant cost factor, not the initial routing decision.** Each wasted retry burns tokens on a problem the model fundamentally can't solve. A single failed Haiku attempt wastes H; three retries waste 3H. The assessment bias is nearly free to get wrong if escalation is immediate, but expensive if the fix loop grinds.