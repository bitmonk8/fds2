# Epic Tool Redesign

## Design Philosophy

> "No plan of operations reaches with any certainty beyond the first encounter with the enemy's main force."
> — Helmuth von Moltke, 1871

Moltke observed that "victory or defeat in a battle changes the situation to such a degree that no human acumen is able to see beyond the first battle." This applies directly to software engineering: executing a plan produces information that changes the situation.

**Plans are important. Perfect plans don't exist.**

This echoes a fundamental principle: you cannot extract information from a system without affecting it. Each exploration, each implementation attempt, each test run changes what we know—and therefore what the optimal next step is.

The implication for planning: **don't create detailed plans for work where the underlying assumptions will have changed by the time execution begins.** Plan in detail only what can be executed with current knowledge. Plan at high level what depends on information not yet gathered.

## Problem Statement

Epic's current design follows a waterfall-like process: complete all research, then plan everything, then execute. This creates several problems:

1. **Monolithic research phase** - Phase 3 combines codebase exploration, external research, and solution synthesis into one step. In practice, these actions occur throughout development as needs are discovered, not just at startup.

2. **No iterative feedback** - When a deeply nested task fails and requires changes at a higher level, the current system only replans the immediate parent. This leads to slow sessions consuming excessive tokens, as the system repeatedly fails and replans at the wrong level.

3. **Context window saturation** - All information lives in a few monolithic documents. As tasks decompose, relevant context becomes diluted by irrelevant details, degrading AI performance.

4. **Rigid planning** - The entire task tree must be planned before execution begins. New discoveries during execution cannot inform the remaining plan structure.

## Proposed Design

Epic becomes an iterative system where planning, exploration, research, and implementation interleave based on discovered needs.

### Task Types

- **Explore tasks**: Extract and structure codebase information relevant to the task. Output: findings about code structure, patterns, APIs, constraints.
- **Research tasks**: Gather external information via Perplexity (documentation, best practices, third-party APIs). Output: research findings.
- **Design tasks**: Synthesize findings into implementation approach. Output: design decisions and rationale.
- **Implementation tasks**: Produce code changes. May discover infeasibility, producing findings instead of code.

### Iterative Cycle

1. Initial plan contains Explore, Research, and Design tasks (no Implementation)
2. Execute tasks in sequence
3. Tasks produce findings → trigger Replan
4. Replan integrates findings and updates remaining plan
5. Repeat until all tasks complete

**Why iterative**: Mirrors how humans work. Exploration reveals constraints that affect design. Implementation reveals assumptions that were wrong. The system adapts rather than failing repeatedly at the wrong level.

### Hierarchical Document Organization

Each task has its own document set (FINDINGS.md, DESIGN.md) within `.epic/`

- **Visibility**: A task sees documents from itself and all ancestors (parent chain)
- **Scope**: Parents contain holistic context; children contain task-specific details
- **Inheritance**: Subtasks inherit relevant parent context without irrelevant sibling details

**Why hierarchical**:
- Prevents context window saturation by scoping information to relevance
- Enables replanner to identify which level of the plan needs adjustment
- Parents provide necessary context without overwhelming detail

### Discovery and Replanning

Tasks produce discoveries in `NEW_*.md` files:
- Explore task → `NEW_FINDINGS.md` (codebase discoveries)
- Research task → `NEW_FINDINGS.md` (external research results)
- Implementation task → `NEW_FINDINGS.md` (course corrections, unexpected APIs, scope issues—even if task ultimately succeeds)

**Replan phase**:
- Replanner is an AI agent (judgment-based decisions, not mechanical rules)
- Runs after each task that produces findings (any `NEW_*.md` created)
- Replanner receives: full current plan, all task documents, all new findings
- Replanner produces: updated plan, restructured documents, integrated findings
- `NEW_*.md` files deleted after integration
- Scope of changes is the replanner's judgment based on finding significance

**Why replanning**: A discovery in a leaf task may invalidate assumptions made at the root. Replanning at the appropriate level prevents repeated failures and wasted tokens.

### Initial Plan Structure

The initial plan always follows this pattern:
1. Explore tasks (gather codebase context)
2. Research tasks (gather external information)
3. Root design task (synthesize requirements + findings into approach)

Implementation tasks are never part of the initial plan. The replanner runs after each of these tasks completes. After the design task, the replanner adds implementation tasks based on the design output.

**Incremental design**: The planner should not create detailed plans for work that depends on information not yet gathered. It can:
- Add explore/research/design tasks to gather missing information
- Create high-level designs for large projects, delegating detailed design to subtasks
- Defer detailed planning until preceding tasks have produced their findings
- Use common sense and best software engineering practices for plan structure

**Why root design task**: Ensures implementation is grounded in gathered information, not assumptions. Design decisions are documented before code is written.

### Planning Model

- Plan phase produces task tree based on current design
- Leaf implementation tasks must be suitable for a single commit (planner's responsibility)
- No separate magnitude classification phase; sizing judgment integrated into planning
- If implementation discovers task is too large → fails with findings → triggers replan → task gets decomposed

**Why atomic planning with replan**: Provides clear execution state while allowing adaptation. Sequential execution maintains simplicity for monitoring.

### Task Verification

All tasks are verified before completion:
- **Implementation tasks**: Build, lint, test + agent review
- **Explore/Research/Design tasks**: Agent review only

**Why verification**: Ensures task outputs meet quality standards before proceeding. Catches issues early.

### Failure Model

All failures produce information:
- Implementation fails → produces findings about why (wrong assumptions, API differences, scope too large)
- Findings trigger replan at appropriate level
- No distinction between "failure" and "discovery" - both produce information that improves the plan

**Rollback behavior**:
- Code changes are rolled back on implementation failure
- `.epic/**/NEW_*.md` changes are preserved and committed (findings survive failure)

**Why unified failure model**: Failures become learning. The system course-corrects based on what was learned, not just retries at the same level.

### Git Integration

- `.epic/local/` gitignored (temporary/cache files)
- Task documents committed (working documents)
- Documents deleted when epic completes successfully

**Why commit working docs**: Preserves planning history, enables resumption, provides audit trail.

## Unchanged Elements

- **Requirements Capture (Phase 0)**: Remains as interactive startup phase
- **Sequential execution**: Maintained for monitoring simplicity
- **Build/lint/test verification**: Retained for implementation tasks
- **Intent preservation**: WHY/negative cases/anti-patterns tracked through hierarchy; intent verification failure triggers replan
