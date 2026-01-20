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

**Explore**: Extract codebase information using Claude Code tools. Produces `FINDINGS.md`.

**Research**: Gather external information via Perplexity MCP. Produces `FINDINGS.md`.

**Design**: Synthesize findings into implementation approach. Produces `DESIGN.md`.

**Implementation**: Execute code changes. May produce `FINDINGS.md` for discoveries (even on success).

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

A dedicated AI agent that runs after any task producing `NEW_*.md` files:

**Inputs**:
- Current task tree (full structure)
- All task documents (respecting visibility)
- New findings from completed task

**Outputs**:
- Updated task tree
- Integrated documents (`NEW_*` merged into permanent docs)
- Optionally: restructured hierarchy

**Scope**: Replanner judgment. Minor findings update local plan. Major discoveries restructure entire tree.

**Intent preservation**: The replanner propagates WHY context, negative cases, and anti-patterns from ancestors to descendants, ensuring subtasks remain aligned with original goals.

**Convergence controls**:
- Max 10 replans per task
- Max 50 replans per epic
- Oscillation detection: 3 consecutive similar replans fail the epic

### Document Hierarchy

Tasks have document directories in `.epic/`:

```
.epic/
├── local/                    # Gitignored (cache, temp files)
├── REQUIREMENTS.md           # From interactive capture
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

**Visibility rule**: A task sees documents from itself and all ancestors (parent chain). Never siblings.

**NEW_*.md convention**: Tasks produce discoveries in `NEW_FINDINGS.md` or `NEW_DESIGN.md`. Replanner integrates these into permanent documents and deletes `NEW_*` files.

**Why hierarchical**:
- Prevents context window saturation by scoping information to relevance
- Enables replanner to identify which level needs adjustment
- Parents provide necessary context without overwhelming detail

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
| Explore | Agent review: Are findings useful? Complete? |
| Research | Agent review: Is information relevant? Sufficient? |
| Design | Agent review: Is approach sound? Addresses requirements? |
| Implementation | `please build` + `please lint` + `please test` + Agent review |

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

**Pre-TUI interactive capture**:
1. Claude asks clarifying questions about the problem
2. Generates requirements document with WHY, success criteria, anti-patterns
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
├── claude_client.py     # Claude Agent SDK wrapper with streaming
├── event_emitter.py     # Event system interface
├── logging_emitter.py   # File logging implementation
├── logging_setup.py     # Logging configuration
├── tasks/               # Task type implementations
│   ├── base.py          # Base task class
│   ├── explore.py       # Explore task
│   ├── research.py      # Research task
│   ├── design.py        # Design task
│   └── implementation.py # Implementation task
├── prompts/             # Prompts by task type
│   ├── explore.py
│   ├── research.py
│   ├── design.py
│   ├── implementation.py
│   ├── replanner.py
│   └── verification.py
└── tui/                 # Terminal User Interface
    ├── app.py           # Textual application
    ├── events.py        # TUI event types
    └── widgets.py       # Custom widgets
```

### Key Components

**orchestrator.py**: Executes tasks depth-first, triggers replanner after findings, coordinates verification.

**replanner.py**: Invokes Claude to determine plan changes, applies updates to task tree, integrates `NEW_*.md` into permanent documents.

**documents.py**: Creates/reads/writes task documents, enforces visibility rules (task sees self + ancestors only).

**state.py**: Task tree data structures, state serialization, task traversal utilities.

**tasks/**: Each task type implements `execute()` and `verify()` methods with type-specific behavior.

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
