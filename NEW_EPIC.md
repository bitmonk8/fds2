# New Epic: Implementation Proposal

## Executive Summary

This document proposes an implementation approach for transforming epic from a waterfall orchestrator into an iterative system. The core change: replace the linear phase sequence with a task-based execution model where exploration, research, design, and implementation interleave based on discovered needs.

## Current vs. Proposed Architecture

| Aspect | Current | Proposed |
|--------|---------|----------|
| Planning | Tree-first: complete decomposition before execution | Incremental: plan refines as execution reveals information |
| Phases | 7 linear phases (Requirements→Setup→Research→Magnitude→Decompose→Execute) | 4 task types (Explore, Research, Design, Implementation) executed iteratively |
| Documents | Monolithic state file + requirements doc | Hierarchical per-task documents in `.epic/` |
| Feedback | Re-plan only on failure, scoped to immediate parent | Re-plan after any task producing findings, scope determined by replanner |
| Implementation planning | Part of initial decomposition | Added by replanner after design task completes |

## Design Decisions

### D1: Task Type Model

Four task types replace the current phase model:

```
TaskType = Explore | Research | Design | Implementation
```

**Explore**: Codebase investigation via Claude Code tools. Produces `FINDINGS.md`.

**Research**: External information via Perplexity. Produces `FINDINGS.md`.

**Design**: Synthesize findings into approach. Produces `DESIGN.md`.

**Implementation**: Code changes. May produce `FINDINGS.md` on discovery (even if successful).

**Rationale**: Current Phase 3 (Research) combines three distinct activities. Separating them enables targeted replanning—a failed explore doesn't invalidate external research.

### D2: Hierarchical Document Structure

```
.epic/
├── local/                    # Gitignored (cache, temp files)
├── REQUIREMENTS.md           # From interactive capture (unchanged)
├── root/
│   ├── FINDINGS.md           # Root-level exploration findings
│   ├── DESIGN.md             # Root-level design decisions
│   └── subtask-1/
│       ├── FINDINGS.md       # Subtask-specific findings
│       ├── DESIGN.md         # Subtask-specific design
│       └── subtask-1-1/
│           └── ...           # Further nesting
```

**Visibility rule**: A task sees documents from itself and all ancestors (parent chain). Never siblings.

**NEW_*.md convention**: Tasks produce discoveries in `NEW_FINDINGS.md` or `NEW_DESIGN.md`. Replanner integrates these into permanent documents and deletes the `NEW_*` files.

**Rationale**: Prevents context window saturation. A deeply nested implementation task sees only relevant ancestor context, not unrelated sibling details.

### D3: Replanner Agent

A dedicated replanner runs after any task that produces `NEW_*.md` files:

```
Replanner receives:
  - Current task tree (full structure)
  - All task documents (respecting visibility)
  - New findings from completed task

Replanner produces:
  - Updated task tree
  - Integrated documents (NEW_* merged into permanent docs)
  - Optionally: restructured hierarchy
```

**Scope of changes**: Replanner's judgment. A minor finding may update only the current subtask's plan. A major discovery may restructure the entire tree.

**Intent preservation**: The replanner is responsible for ensuring intent flows through the task hierarchy. When creating or modifying tasks, the replanner propagates relevant WHY context, negative cases, and anti-patterns from ancestor tasks to descendants. The replanner's prompt specifies this philosophy; the replanner determines the specifics based on the task context.

**Convergence controls**:
- Track replan count per task (max 10)
- Track total replans per epic (max 50)
- Detect oscillation: if 3 consecutive replans produce similar changes, fail the epic

**Rationale**: Current re-planning is mechanical (replace failed subtask with alternatives). New replanner uses AI judgment to determine appropriate response level and maintains intent coherence across the task tree.

### D4: Initial Plan Structure

Every epic starts with the same skeleton:

```
1. Explore tasks (gather codebase context)
2. Research tasks (gather external information)
3. Root Design task (synthesize into approach)
```

Implementation tasks are **never** in the initial plan. The replanner adds them after the Design task completes.

**Rationale**: Implementation planning requires design output. Current system plans implementation before understanding the problem.

### D5: Task State Machine

```
                    ┌─────────────────┐
                    │     PENDING     │
                    └────────┬────────┘
                             │ start
                    ┌────────▼────────┐
                    │    RUNNING      │
                    └────────┬────────┘
                             │
              ┌──────────────┼──────────────┐
              │              │              │
     ┌────────▼────────┐ ┌───▼───┐ ┌───────▼───────┐
     │   COMPLETED     │ │ FAILED│ │  NEEDS_REPLAN │
     └─────────────────┘ └───────┘ └───────────────┘
```

**COMPLETED**: Task finished, may have produced findings.

**FAILED**: Task cannot proceed (code rolled back, findings preserved).

**NEEDS_REPLAN**: Task discovered something requiring plan adjustment before proceeding.

**Rationale**: Current system conflates "failed execution" with "discovered problem." New model separates these—both trigger replanning but with different semantics.

### D6: Verification Model

| Task Type | Verification |
|-----------|--------------|
| Explore | Agent review: Are findings useful? Complete? |
| Research | Agent review: Is information relevant? Sufficient? |
| Design | Agent review: Is approach sound? Addresses requirements? |
| Implementation | Build + Lint + Test + Agent review |

**Rationale**: Current system only verifies implementation. Verifying earlier tasks catches problems before code is written.

### D7: Git Integration

```
.epic/
├── local/          # .gitignored
│   ├── cache/      # Prompt cache, intermediate files
│   └── temp/       # Temporary artifacts
├── *.md            # Committed (task documents)
└── state.json      # Committed (task tree)
```

**Commit points**:
- After each task completes (findings preserved even on failure)
- Implementation tasks: separate commit for code changes

**Cleanup on completion**: When epic succeeds, commit removes all git-controlled `.epic/` documents. Screenshots and logs in `.epic/local/` remain untouched.

**Document lifecycle**:
- `NEW_*.md`: Deleted by replanner after integration
- `FINDINGS.md`, `DESIGN.md`: Retained for entire epic duration
- Final commit removes all `.epic/*.md` and `.epic/**/` directories

**Rationale**: Committed documents enable resume, provide audit trail, and preserve findings from failed attempts.

## Data Model

### Task Tree

```python
@dataclass
class Task:
    id: str                          # UUID
    type: TaskType                   # Explore | Research | Design | Implementation
    description: str                 # What this task does
    status: TaskStatus               # PENDING | RUNNING | COMPLETED | FAILED | NEEDS_REPLAN
    parent_id: str | None            # Parent task (None for root)
    children: list[str]              # Child task IDs (execution order)
    document_path: Path              # Path to this task's document directory
    verification_criteria: list[str] # How to verify completion
    findings_produced: bool          # Did this task produce NEW_*.md?
    replan_count: int                # Replans triggered by this task (max 10)

@dataclass
class EpicState:
    task_id: str                     # Epic run ID
    schema_version: int              # State format version
    requirements_path: Path          # Path to REQUIREMENTS.md
    tasks: dict[str, Task]           # All tasks by ID
    root_task_id: str                # Root task ID
    current_task_id: str | None      # Currently executing task
    replan_count: int                # Number of replans so far
    branch: str                      # Git branch name
```

**State validation**: On `--resume`, validate `schema_version` matches current version. Fail with clear error if mismatched or invalid. No migration support.

### Document Schema

**FINDINGS.md**:
```markdown
# Findings: <task description>

## Summary
<1-2 sentence summary>

## Details
<structured findings>

## Implications
<how this affects the plan>
```

**DESIGN.md**:
```markdown
# Design: <task description>

## Approach
<high-level approach>

## Rationale
<why this approach>

## Tasks
<implementation tasks this design requires>
```

## Prompt Principles

Each prompt type has specific goals. Exact wording left to implementation.

### Explore Prompts
**Goal**: Extract relevant codebase information without over-exploring.
- Scope the search to what's needed for the task
- Stop when sufficient context is gathered (not exhaustive)
- Produce structured findings, not stream-of-consciousness

### Research Prompts
**Goal**: Gather external information efficiently.
- Formulate specific queries (not vague "tell me about X")
- Prefer authoritative sources
- Capture version-specific information where relevant

### Design Prompts
**Goal**: Synthesize findings into actionable approach.
- Consider alternatives before committing
- Explicit about trade-offs and why one approach was chosen
- Output must be concrete enough to derive implementation tasks

### Implementation Prompts
**Goal**: Execute code changes reliably.
- Follow existing codebase patterns
- Make minimal changes to achieve the goal
- Report discoveries even when implementation succeeds

### Replanner Prompts
**Goal**: Maintain plan coherence as information emerges.
- Determine appropriate scope of changes (local fix vs. restructure)
- Propagate intent (WHY, negative cases, anti-patterns) to new/modified tasks
- Preserve work already done where possible
- Detect when findings invalidate assumptions at higher levels

Example guidance for replanner: "When a finding contradicts a design assumption, consider whether the assumption was made at this task's level or inherited from an ancestor. Replan at the level where the assumption originated."

### Verification Prompts
**Goal**: Catch problems before they compound.
- For Explore/Research: Are findings sufficient? Relevant?
- For Design: Is approach sound? Does it address requirements?
- For Implementation: Beyond build/test — does the change match intent?

## Module Structure

```
tools/epic/
├── epic.py                  # Entry point (unchanged)
├── __main__.py              # Module runner (unchanged)
├── orchestrator.py          # Main execution loop (REWRITE)
├── state.py                 # State persistence (REWRITE)
├── tasks/                   # NEW: Task type implementations
│   ├── base.py              # Base task class
│   ├── explore.py           # Explore task
│   ├── research.py          # Research task
│   ├── design.py            # Design task
│   └── implementation.py    # Implementation task
├── replanner.py             # NEW: Replanner agent
├── documents.py             # NEW: Document management
├── verification.py          # NEW: Task verification
├── prompts/                  # RESTRUCTURE: Prompts by task type
│   ├── explore.py
│   ├── research.py
│   ├── design.py
│   ├── implementation.py
│   ├── replanner.py
│   └── verification.py
├── interactive.py           # Requirements capture (unchanged)
├── claude_client.py         # Claude SDK wrapper (unchanged)
├── event_emitter.py         # Event system (unchanged)
├── logging_*.py             # Logging (unchanged)
└── tui/                     # TUI (minor updates for new task model)
```

### Key Module Responsibilities

**orchestrator.py** (rewrite):
- Execute tasks in tree order, depth-first (complete subtree before moving to siblings — anything else would confuse users watching the TUI)
- After each task: check for NEW_*.md, trigger replanner if found
- Handle task status transitions
- Coordinate verification

**replanner.py** (new):
- Receive current state + new findings
- Invoke Claude to determine plan changes
- Apply changes to task tree
- Integrate NEW_*.md into permanent documents

**documents.py** (new):
- Create/read/write task documents
- Enforce visibility rules (task sees self + ancestors only)
- Handle NEW_*.md lifecycle

**verification.py** (new):
- Verify task outputs based on type
- Implementation: build/lint/test + agent review
- Others: agent review only

## Execution Flow

### Initial Planning

```
1. Interactive requirements capture → REQUIREMENTS.md
2. Create initial task tree:
   - Explore task(s) based on requirements
   - Research task(s) if external info needed
   - Root Design task
3. Begin execution
```

### Task Execution Loop

```
while unfinished tasks exist:
    task = next_pending_task()

    execute(task)

    if task.findings_produced:
        replan(task.findings)

    if task.status == FAILED:
        rollback_code_changes()
        # findings already preserved
        replan(failure_context)
```

### Replan Flow

```
def replan(trigger):
    context = gather_context(current_state, trigger)

    new_plan = invoke_replanner(context)

    apply_plan_changes(new_plan)
    integrate_findings()
    delete_NEW_files()
    commit_state()
```

## Migration Strategy

### Phase 1: Document Infrastructure

1. Implement `documents.py` module
2. Create `.epic/` directory structure
3. Migrate state from single JSON to directory-based
4. Add NEW_*.md detection

**Validation**: Can create/read/write task documents with correct visibility.

### Phase 2: Task Type Abstraction

1. Create `tasks/base.py` with Task base class
2. Implement Explore task (extract from current research phase)
3. Implement Research task (extract from current research phase)
4. Implement Design task (new)
5. Implement Implementation task (extract from current execute phase)

**Validation**: Each task type can execute independently.

### Phase 3: Replanner

1. Implement basic replanner (just integrates findings, no tree changes)
2. Add tree modification capability
3. Add scope judgment (which level to replan)

**Validation**: Replanner correctly integrates findings and can add/remove tasks.

### Phase 4: Orchestrator Rewrite

1. Replace phase-based loop with task-based loop
2. Integrate replanner triggers
3. Update verification flow

**Validation**: Full execution of simple task (explore → design → implement).

### Phase 5: TUI Updates

1. Update tree view for new task types
2. Show replan events
3. Display document hierarchy

**Validation**: TUI correctly displays iterative execution.

### Phase 6: Documentation

1. Update `tools/epic/README.md` to reflect new architecture
2. Integrate design philosophy from `EPIC_IMPROVEMENTS.md`
3. Delete `EPIC_IMPROVEMENTS.md` (superseded by README)

**Validation**: README accurately describes the implemented system.

## Testing Strategy

AI orchestration + TUI is not amenable to automated testing without heavy mocking. Primary validation is manual.

**Automated checks** (no mocks):
- Syntax/import: `python -m py_compile` on all modules
- State serialization: Round-trip `EpicState` to JSON and back
- Document visibility: Pure function tests
- Task tree operations: Add/remove/reorder tasks

**Manual testing**: End-to-end epic runs on real tasks.