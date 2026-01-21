# epic

AI orchestrator that solves large software engineering tasks through iterative exploration, research, design, and implementation.

## Overview

Epic manages Claude Code sessions to implement complex features through a task-based execution model. Unlike traditional waterfall approaches that plan everything upfront, epic adapts its plan as execution reveals new information.

**Core principle**: You cannot extract information from a system without affecting it. Each exploration, implementation attempt, and test run changes what we know. Epic embraces this by replanning as it learns.

## Design Philosophy

> "No plan of operations reaches with any certainty beyond the first encounter with the enemy's main force."
> — Helmuth von Moltke, 1871

Plans are important. Perfect plans don't exist.

Software development is fundamentally about managing uncertainty. Each action—exploring code, implementing a feature, running tests—produces information that changes the situation. The optimal next step depends on information not yet gathered.

**Implication for planning**: Don't create detailed plans for work where the underlying assumptions will have changed by the time execution begins. Plan in detail only what can be executed with current knowledge. Plan at high level what depends on information not yet gathered.

Epic operationalizes this through:
- **Iterative execution**: Exploration, research, design, and implementation interleave based on discovered needs
- **Adaptive planning**: A replanner agent updates the plan as tasks produce findings
- **Hierarchical context**: Task-specific documents prevent context window saturation
- **Depth-first execution**: Complete subtrees before moving to siblings (simple mental model)

## Architecture

### Task Types

Four task types replace traditional phase-based execution:

| Task Type | Purpose | Produces | Receives |
|-----------|---------|----------|----------|
| **Explore** | Extract codebase information using Claude Code tools | `NEW_FINDINGS.md` | Requirements + ancestor docs |
| **Research** | Gather external information via Perplexity MCP | `NEW_FINDINGS.md` | Requirements + ancestor docs |
| **Design** | Synthesize findings into implementation approach | `NEW_DESIGN.md` | Requirements + ancestor docs |
| **Implementation** | Execute code changes | Git commit + optional `NEW_FINDINGS.md` | Requirements + ancestor docs |

All tasks receive the requirements document plus all `FINDINGS.md` and `DESIGN.md` from ancestor tasks (see [Visibility Rules](#visibility-rules)).

### Model Selection Strategy

Each task type uses specific Claude models optimized for its purpose:

| Task Type | Execute | Verify | Rationale |
|-----------|---------|--------|-----------|
| Explore | Sonnet | Sonnet | Efficient codebase navigation |
| Research | Haiku | Haiku | Lightweight external lookups |
| Design | Opus | Opus | Strongest reasoning for architecture |
| Implementation | Sonnet | Opus | Cost-efficient coding, rigorous verification |

**Implementation task model escalation**:

The implementation task uses a verify/fix loop with model escalation:

1. **Analysis phase**: Sonnet documents the solution approach
2. **Implementation phase**: Sonnet executes code changes
3. **Verification phase**: Opus performs independent requirement review
4. **Fix attempts**: Escalate from Sonnet to Opus after first failure
   - Attempt 1: Sonnet (efficient for simple fixes)
   - Attempts 2+: Opus (complex issues need stronger reasoning)
5. **Commit phase**: Haiku generates commit message (lightweight)

This escalation strategy balances cost efficiency (Sonnet for straightforward work) with problem-solving capability (Opus for complex failures).

### Execution Model

```
1. Initial plan: Explore → Research → Root Design (no implementation tasks)
2. Execute tasks sequentially (depth-first tree traversal)
3. Task produces findings → Trigger replanner
4. Replanner integrates findings, updates plan, adds/removes tasks
5. Continue execution until all tasks complete
```

**Why iterative**: Mirrors human workflow. Exploration reveals constraints affecting design. Implementation reveals wrong assumptions. The system adapts rather than failing repeatedly at the wrong level.

### The Replanner

A dedicated Opus agent that runs after any task producing `NEW_*.md` files.

**Inputs** (from `replanner.py`):
```python
{
    "task_tree": {...},              # Full serialized tree structure
    "documents": {...},              # Visible documents for completed task
    "new_findings": "...",           # Content of NEW_FINDINGS.md (if exists)
    "new_design": "...",             # Content of NEW_DESIGN.md (if exists)
    "requirements": "...",           # Original requirements document
    "completed_task_id": "...",
    "completed_task_description": "...",
    "completed_task_type": "EXPLORE|RESEARCH|DESIGN|IMPLEMENTATION"
}
```

**Outputs**:
```python
{
    "assessment": "Summary of what was learned",
    "scope": "task-id or 'root'",    # Where modifications apply
    "modifications": {
        "add_tasks": [...],          # New tasks to create
        "remove_tasks": [...],       # Task IDs to remove
        "modify_tasks": [...]        # Existing tasks to update
    },
    "restructure": boolean,          # Whether hierarchy needs restructuring
    "rationale": "Why these changes"
}
```

**Scope**: Replanner judgment. Minor findings update local plan. Major discoveries restructure entire tree.

**Intent preservation**: The replanner propagates WHY context, negative cases, and anti-patterns from ancestors to descendants, ensuring subtasks remain aligned with original goals.

**Design-before-implementation constraint**: Implementation tasks can only be added after at least one Design task completes. This enforces the flow: EXPLORE/RESEARCH → DESIGN → IMPLEMENTATION.

**Convergence controls**:

| Limit | Value | Purpose |
|-------|-------|---------|
| MAX_REPLAN_PER_TASK | 10 | Prevent infinite replan cycles on single task |
| MAX_REPLAN_PER_EPIC | 50 | Total replan budget for entire epic |
| Oscillation window | 3 | Consecutive similar replans trigger failure |
| MAX_VERIFICATION_ATTEMPTS | 3 | Implementation fix attempts before task failure |
| ESCALATION_THRESHOLD | 1 | Fix attempts before escalating to Opus model |

### Document Hierarchy

Requirements document is written to project root. Task documents live in `.epic/`:

```
project/
├── epic_<slug>_requirements.md   # From interactive capture (project root)
└── .epic/
    ├── local/                    # Gitignored (cache, temp files)
    ├── state.json                # Task tree and execution state
    └── root/
        ├── FINDINGS.md           # Root-level exploration findings
        ├── DESIGN.md             # Root-level design decisions
        └── subtask-1/
            ├── FINDINGS.md       # Subtask-specific findings
            ├── DESIGN.md         # Subtask-specific design
            └── subtask-1-1/
                └── ...           # Further nesting
```

**Why hierarchical**:
- Prevents context window saturation by scoping information to relevance
- Enables replanner to identify which level needs adjustment
- Parents provide necessary context without overwhelming detail

### Document Types

| Document | Lifetime | Producer | Purpose |
|----------|----------|----------|---------|
| `NEW_FINDINGS.md` | Temporary | Explore, Research, Implementation | Raw discoveries from task execution |
| `NEW_DESIGN.md` | Temporary | Design | Raw design output |
| `FINDINGS.md` | Permanent | Replanner (integration) | Accumulated findings for task subtree |
| `DESIGN.md` | Permanent | Replanner (integration) | Accumulated design decisions |

### Document Lifecycle

```
1. Task executes → produces NEW_FINDINGS.md or NEW_DESIGN.md
2. Task completes (success or failure with findings)
3. Replanner triggered
4. Integration: NEW_*.md content appended to permanent FINDINGS.md/DESIGN.md
5. Cleanup: NEW_*.md files deleted
6. New/updated tasks immediately see integrated permanent documents
```

Implementation in `documents.py:integrate_new_findings()`.

### Visibility Rules

**Core rule**: A task sees documents from itself and all ancestors (parent chain to root). Never siblings.

Implementation in `documents.py:get_visible_documents()`:
```python
visible_tasks = [task] + state.get_ancestors(task)
# Load FINDINGS.md and DESIGN.md from each visible task
```

**Example**: Given this task tree:
```
Root (DESIGN)
├── Explore-1 (COMPLETED) → has FINDINGS.md
├── Research-1 (COMPLETED) → has FINDINGS.md
└── Subtask-A (DESIGN)
    ├── Design-A1 (COMPLETED) → has DESIGN.md
    └── Impl-A1 (RUNNING)
```

What `Impl-A1` sees:
- ✓ Own documents (currently empty)
- ✓ `Subtask-A/DESIGN.md` (parent)
- ✓ `Root/DESIGN.md` (grandparent, if exists)
- ✗ `Explore-1/FINDINGS.md` (sibling of Subtask-A, not ancestor)
- ✗ `Research-1/FINDINGS.md` (sibling of Subtask-A, not ancestor)

**Implication**: Explore and Research findings must be synthesized into parent Design documents to be visible to implementation tasks. The replanner handles this integration.

**Why this constraint**: Siblings may contain contradictory or superseded information. The design phase synthesizes findings into a coherent approach. Implementation tasks need the synthesized design, not raw exploration data.

### Task State Machine

```
PENDING → RUNNING → {COMPLETED, FAILED, NEEDS_REPLAN}
```

**COMPLETED**: Task finished successfully, may have produced findings triggering replan.

**FAILED**: Task cannot proceed (code rolled back, findings preserved for replan).

**NEEDS_REPLAN**: Task discovered something requiring plan adjustment before proceeding.

### Verification

All tasks are verified before completion:

| Task Type | Verification |
|-----------|--------------|
| Explore | Sonnet review: Are findings useful? Complete? |
| Research | Haiku review: Is information relevant? Sufficient? |
| Design | Opus review: Is approach sound? Addresses requirements? |
| Implementation | Multi-stage verification loop (see below) |

**Implementation verification loop**:

```
1. Quick build check (fail-fast)
2. Opus requirement verification (independent review against task criteria)
3. Full project verification: please build + please lint + please test
4. If any step fails:
   a. Generate fix with Sonnet (attempt 1) or Opus (attempts 2+)
   b. Retry verification (max 3 attempts total)
5. On success: Haiku generates commit message
```

Each verification attempt uses a fresh agent session for objectivity.

### Failure Handling

All failures produce information:
- Implementation fails → findings about why (wrong assumptions, API differences, scope too large)
- Findings trigger replan at appropriate level
- No distinction between "failure" and "discovery"—both improve the plan

**Rollback behavior**:
- Code changes rolled back on implementation failure
- `.epic/**/NEW_*.md` changes preserved and committed (findings survive failure)

### Git Integration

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

**Cleanup on completion**: Final commit removes all git-controlled `.epic/` documents.

## Usage

### Starting a New Epic

```bash
epic                     # Start new task (prompts for problem description)
epic "problem desc"      # Start new task with inline problem description
```

**Pre-TUI interactive capture** (using Sonnet):
1. Claude asks clarifying questions about the problem
2. Generates structured requirements document:
   - **WHAT**: Problem/task description
   - **WHY**: Motivation and business value
   - **SUCCESS CRITERIA**: Verifiable completion conditions
   - **NEGATIVE CASES**: Failure conditions (tests pass but task fails)
   - **ANTI-PATTERNS**: What "technically correct but wrong" looks like
3. Shows document for approval (yes/no/edit)
4. Writes approved document to project root (e.g., `epic_add-feature_requirements.md`)

### Resuming

```bash
epic --resume            # Resume from .epic/state.json
```

Resume loads state and continues from last saved position. Interrupted tasks restart from beginning.

### TUI Features

The Terminal UI displays:
- **Task tree**: Hierarchical view with status indicators (pending/running/completed/failed)
- **Claude output**: Streaming text blocks and tool calls in real-time
- **Activity log**: Current operation and recent events
- **Metrics**: Token usage (input/output/cached) per task and total
- **Verification steps**: Build/lint/test progress for implementation tasks
- **Replan events**: When and why replanning occurs

**Keybindings**:
- `q`: Quit
- `t`: Toggle tail mode (auto-scroll log view)
- `m`: Toggle metrics view

## Project Integration

Epic is configured for the fds2 project:
- Verification: `please build`, `please lint`, `please test`
- Branch naming: `epic/<slugified-description>`
- State location: `.epic/state.json`
- Requirements documents: `epic_*_requirements.md`

## Module Structure

```
tools/epic/
├── epic.py              # Entry point, CLI argument handling
├── __main__.py          # Module runner (python -m epic)
├── orchestrator.py      # Main execution loop, task coordination
├── state.py             # Task tree and state persistence
├── documents.py         # Document management and visibility
├── replanner.py         # Replanner agent implementation
├── interactive.py       # Pre-TUI requirements capture
├── prompts.py           # Prompt templates for all task types
├── model_config.py      # Model name resolution (sonnet/opus/haiku → model IDs)
├── event_emitter.py     # Event system interface
├── logging_emitter.py   # File logging implementation
├── logging_setup.py     # Logging configuration
├── agent/               # Claude Agent SDK integration
│   ├── factory.py       # AgentFactory - creates agent sessions
│   ├── agent.py         # Agent wrapper with streaming support
│   ├── config.py        # Agent configuration and options
│   ├── events.py        # Agent event callbacks for TUI integration
│   └── metrics.py       # Token usage tracking per model
├── tasks/               # Task type implementations
│   ├── base.py          # Base task class
│   ├── explore.py       # Explore task (Sonnet)
│   ├── research.py      # Research task (Haiku)
│   ├── design.py        # Design task (Opus)
│   └── implementation.py # Implementation task (Sonnet/Opus escalation)
├── tui/                 # Terminal User Interface
│   ├── app.py           # Textual application
│   ├── events.py        # TUI event types
│   └── widgets.py       # Custom widgets
└── phases/              # DEPRECATED - legacy phase-based orchestration
    └── setup.py         # Git branch setup (still used by orchestrator)
```

### Key Components

**orchestrator.py**: Executes tasks depth-first, triggers replanner after findings, coordinates verification.

**replanner.py**: Invokes Claude to determine plan changes, applies updates to task tree, integrates `NEW_*.md` into permanent documents.

**documents.py**: Creates/reads/writes task documents, enforces visibility rules (task sees self + ancestors only).

**state.py**: Task tree data structures, state serialization, task traversal utilities.

**agent/**: Claude Agent SDK integration layer. `AgentFactory` creates sessions with appropriate model and configuration. `metrics.py` tracks token usage (input/output/cached) per model type for cost analysis.

**tasks/**: Each task type implements `execute()` and `verify()` methods with type-specific behavior and model selection.

## Dependencies

**Required**:
- Python 3.10+
- `textual` - TUI framework
- `rich` - CLI formatting
- `claude-agent-sdk` - Claude integration

**Optional**:
- `cairosvg` - Screenshot generation (silently disabled if unavailable)

Install:
```bash
pip install -r tools/epic/requirements.txt
```

## Wrapper Scripts

**Unix**: `epic` (bash)
- Installs dependencies if missing
- Runs `python tools/epic/epic.py`

**Windows**: `epic.bat`
- Sets Cairo paths for SVG support
- Disables auto-updater
- Runs `python tools\epic\epic.py`

## Implementation Details

### Initial Plan Structure

Every epic starts with the same skeleton:
1. Explore task(s) to gather codebase context
2. Research task(s) if external information needed
3. Root Design task to synthesize findings

Implementation tasks are never in the initial plan. The replanner adds them after the Design task completes based on design output.

### Incremental Design

The planner should not create detailed plans for work depending on information not yet gathered. It can:
- Add explore/research/design tasks to gather missing information
- Create high-level designs for large projects, delegating detailed design to subtasks
- Defer detailed planning until preceding tasks produce findings
- Use common sense and software engineering best practices

### Context Inheritance

When creating subtasks, replanner ensures they inherit:
- Parent problem description
- Parent research summary (solution approach)
- Verification criteria
- Intent fields (WHY, negative cases, anti-patterns)

This prevents semantic drift where subtasks lose sight of original intent.

### Retry Logic

Claude invocations use 3 attempts with exponential backoff (2s, 4s, 8s):
- Retries transient errors (network, timeout, rate limits)
- Categorizes errors: environment, transient, logic, fatal
- Fatal errors abort immediately

### Session Management

- Each task may start fresh or continue previous session
- Session ID preserved for conversation continuity
- Structured output via JSON schema for replanner communication

### Resume Capability

`--resume` loads state and continues from last saved phase:
- Validates schema version matches current (fails on mismatch, no migration)
- Hydrates TUI with existing task tree
- Continues from next pending task

### State Validation

State file (`state.json`) tracks:
- Task hierarchy (tree structure)
- Current execution position
- Problem description and requirements path
- Token usage metrics
- Replan count

**Schema version**: Current version is 3. Incompatible versions fail with clear error.

## Troubleshooting

**"Working directory has uncommitted changes"**: Commit or stash changes before starting epic.

**"No state file found"**: Use `epic` without `--resume` to start new epic.

**"State schema version mismatch"**: State file incompatible with current epic version. Start new epic.

**Infinite replan loop**: Oscillation detection triggers after 3 similar consecutive replans. Indicates fundamental issue with approach.

**Context window saturation**: Task documents too large. Replanner should restructure to create more focused subtasks.

**Tests failing repeatedly**: Implementation task verification includes build/lint/test. Task fails after 3 attempts, triggers replan with failure context.

## FAQ

**When does replanning happen?**
After any task that produces `NEW_FINDINGS.md` or `NEW_DESIGN.md`. Both successful tasks (with discoveries) and failed tasks trigger replanning.

**What's the difference between FAILED and NEEDS_REPLAN status?**
Both trigger replanning. FAILED indicates task could not proceed (code rolled back). NEEDS_REPLAN indicates task discovered information requiring plan adjustment (may not have attempted implementation).

**Why depth-first execution?**
Completes entire subtrees before moving to siblings. Provides clear mental model for TUI users watching progress. Ensures related work happens together.

**Why no implementation tasks in initial plan?**
Implementation planning requires design output. Current knowledge at startup insufficient to plan detailed implementation. Replanner adds implementation tasks after design phase.

**How does intent preservation work?**
Replanner is instructed to propagate WHY context, negative cases, and anti-patterns from ancestor tasks to descendants. Exact mechanism is replanner judgment based on task context.

**What happens to `.epic/` on completion?**
Successful completion: Final commit removes all git-controlled `.epic/` documents. `.epic/local/` (gitignored) remains with screenshots and logs.

**Can I manually edit `.epic/` documents?**
Not recommended. State and documents managed by orchestrator. Manual edits may cause inconsistencies. Use `--resume` to continue from last valid state.
