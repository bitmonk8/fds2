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
- **Adaptive planning**: PLAN tasks update the plan as tasks produce findings
- **Hierarchical context**: Task-specific documents prevent context window saturation
- **Depth-first execution**: Complete subtrees before moving to siblings (simple mental model)

## Architecture

### Task Types

Six task types provide different execution behaviors:

| Task Type | Purpose | Produces | Receives |
|-----------|---------|----------|----------|
| **Group** | Container for organizing child tasks | Nothing (never executes) | N/A |
| **Explore** | Extract codebase information using Claude Code tools | `NEW_FINDINGS.md` | Requirements + ancestor docs |
| **Research** | Gather external information via Perplexity MCP | `NEW_FINDINGS.md` | Requirements + ancestor docs |
| **Design** | Synthesize findings into implementation approach | `NEW_DESIGN.md` | Requirements + ancestor docs |
| **Implementation** | Execute code changes | Git commit + optional `NEW_FINDINGS.md` | Requirements + ancestor docs |
| **Plan** | Determine and modify task tree structure | Task tree modifications | Requirements + ALL docs (global visibility) |

All tasks receive the requirements document plus all `FINDINGS.md` and `DESIGN.md` from ancestor tasks (see [Visibility Rules](#visibility-rules)).

**Exception**: PLAN tasks have global visibility across all `.epic/` documents, enabling them to reason about the entire plan.

### Model Selection Strategy

Each task type uses specific Claude models optimized for its purpose:

| Task Type | Execute | Verify | Rationale |
|-----------|---------|--------|-----------|
| Explore | Sonnet | Sonnet | Efficient codebase navigation |
| Research | Haiku | Haiku | Lightweight external lookups |
| Design | Opus | Opus | Strongest reasoning for architecture |
| Implementation | Sonnet | Opus | Cost-efficient coding, rigorous verification |
| Plan | Opus | Opus | Critical planning decisions need strongest reasoning |

### Tool Access by Phase

Each phase has specific tool access based on its purpose:

| Task Type | Phase | Tools | Rationale |
|-----------|-------|-------|-----------|
| **Explore** | Execute | Read, Glob, Grep, LSP, Task | Codebase navigation |
| **Explore** | Verify | None | Pure reasoning over findings |
| **Research** | Execute | Perplexity, WebSearch, WebFetch | External research |
| **Research** | Verify | None | Pure reasoning over findings |
| **Design** | Execute | None | Synthesize from provided context |
| **Design** | Verify | None | Pure reasoning over design |
| **Plan** | Execute | None | Reason over documents and tree |
| **Plan** | Verify | None | Validate plan structure |
| **Implementation** | Analysis | All tools | Read and analyze code |
| **Implementation** | Execute | All tools | Make code changes |
| **Implementation** | Verify | None | Reason over requirements vs code |
| **Implementation** | Fix | All tools | Apply fixes |
| **Implementation** | Commit | None | Generate commit message |

**Critical**: Phases marked "None" use `allowed_tools=[]` to disable all tools. This ensures Claude returns structured JSON output instead of using tools and outputting text. The `tools=[]` option passes `--tools ""` to the CLI, which differs from `--allowedTools ""` (the latter only filters, doesn't disable base tools).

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
1. Initial plan: Explore → Research → Design → Plan (no implementation tasks)
2. Execute tasks sequentially (depth-first tree traversal)
3. Discovery tasks complete → Plan task creates implementation tasks
4. Implementation task produces findings → Orchestrator creates Plan task as sibling
5. Plan task modifies task tree based on new information
6. Continue execution until all tasks complete
```

**Why iterative**: Mirrors human workflow. Exploration reveals constraints affecting design. Implementation reveals wrong assumptions. The system adapts rather than failing repeatedly at the wrong level.

**PLAN task triggers**:
- **Initial startup**: After discovery sequence (Explore, Research, Design)
- **Implementation findings**: When an implementation task produces `NEW_FINDINGS.md`
- **Created by PLAN**: A PLAN task can create child or sibling PLAN tasks

**Discovery sequence rule**: When a PLAN task creates a sequence of consecutive discovery tasks (Explore, Research, Design), it must insert a PLAN task immediately after that sequence.

### PLAN Tasks

PLAN tasks are first-class tasks that manage task tree modifications with independent verification.

**Inputs** (global visibility):
```python
{
    "task_tree": {...},              # Full serialized tree structure
    "documents": {...},              # ALL documents from entire .epic/ tree
    "requirements": "...",           # Requirements document
    "trigger": {                     # Task that triggered this PLAN (if any)
        "task_id": "...",
        "task_type": "...",
        "task_description": "...",
        "task_status": "..."
    }
}
```

**Outputs**:
```python
{
    "assessment": "Summary of current state and what needs to happen",
    "scope": "task-id or 'root'",    # Where modifications apply
    "modifications": {
        "add_tasks": [...],          # New tasks to create (any type including PLAN)
        "remove_tasks": [...],       # Task IDs to remove
        "modify_tasks": [...]        # Existing tasks to update
    },
    "rationale": "Why these changes"
}
```

**Verification**: Each PLAN output is verified by an independent Opus reviewer before application. The reviewer checks:
1. Structural validity (schema, referenced tasks exist)
2. Design-before-implementation constraint
3. Discovery sequence rule (PLAN after discovery sequences)
4. Task naming quality (no enumeration, concise, no parent repetition)
5. Progress requirement (must do more than just create another PLAN)
6. Specification coverage (makes progress toward requirements)
7. Leaf task atomicity (vertical slices, independently deployable)
8. Commit scope (single logical change, no scaffolding)
9. No scaffolding anti-patterns (no unused code, no "part N of M")

**Retry mechanism**: On verification failure, the rejected plan and rejection reason are fed back to the planner for retry. Maximum 10 attempts. Epic fails if all attempts exhausted.

**Design-before-implementation constraint**: Implementation tasks can only be added after at least one Design task completes. This enforces the flow: EXPLORE/RESEARCH → DESIGN → IMPLEMENTATION.

**Convergence controls**:

| Limit | Value | Purpose |
|-------|-------|---------|
| MAX_VERIFICATION_ATTEMPTS | 10 | Plan verification attempts before epic failure |
| MAX_REPLAN_PER_EPIC | 50 | Total plan invocations budget for entire epic |
| Oscillation window | 3 | Consecutive similar plans trigger failure |
| MAX_VERIFICATION_ATTEMPTS (impl) | 3 | Implementation fix attempts before task failure |
| ESCALATION_THRESHOLD | 1 | Fix attempts before escalating to Opus model |

### Document Hierarchy

All epic documents live in `.epic/`:

```
project/
└── .epic/
    ├── REQUIREMENTS.md           # From interactive capture
    ├── local/                    # Gitignored (cache, temp files)
    ├── state.json                # Task tree and execution state
    └── root/
        ├── FINDINGS.md           # Root-level exploration findings
        ├── DESIGN.md             # Root-level design decisions
        ├── explore-codebase/     # Task directories use semantic names
        │   └── FINDINGS.md
        ├── research-external/
        │   └── FINDINGS.md
        └── implement-feature/
            ├── DESIGN.md         # Subtask-specific design
            └── implement-subcomponent/
                └── ...           # Further nesting
```

**Why hierarchical**:
- Prevents context window saturation by scoping information to relevance
- Enables PLAN tasks to identify which level needs adjustment
- Parents provide necessary context without overwhelming detail

### Document Types

| Document | Lifetime | Producer | Purpose |
|----------|----------|----------|---------|
| `NEW_FINDINGS.md` | Temporary | Explore, Research, Implementation | Raw discoveries from task execution |
| `NEW_DESIGN.md` | Temporary | Design | Raw design output |
| `FINDINGS.md` | Permanent | PLAN task (integration) | Accumulated findings for task subtree |
| `DESIGN.md` | Permanent | PLAN task (integration) | Accumulated design decisions |

### Document Lifecycle

```
1. Task executes → produces NEW_FINDINGS.md or NEW_DESIGN.md
2. Task completes (success or failure with findings)
3. PLAN task triggered (for IMPLEMENTATION findings) or executes next (initial/scheduled)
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

**Implication**: Explore and Research findings must be synthesized into parent Design documents to be visible to implementation tasks. The PLAN task handles this integration.

**Why this constraint**: Siblings may contain contradictory or superseded information. The design phase synthesizes findings into a coherent approach. Implementation tasks need the synthesized design, not raw exploration data.

### Task State Machine

```
PENDING → RUNNING → {COMPLETED, FAILED}
```

**COMPLETED**: Task finished successfully. May have produced findings that trigger a PLAN task.

**FAILED**: Task cannot proceed (code rolled back, findings preserved). Orchestrator creates PLAN task to reassess.

### Verification

All tasks are verified before completion:

| Task Type | Verification |
|-----------|--------------|
| Explore | Sonnet review: Are findings useful? Complete? |
| Research | Haiku review: Is information relevant? Sufficient? |
| Design | Opus review: Is approach sound? Addresses requirements? |
| Implementation | Multi-stage verification loop (see below) |
| Plan | Opus review: 17-point verification criteria (see PLAN Tasks section) |

**Implementation verification loop**:

```
1. Quick build check (fail-fast)
2. Opus requirement verification (independent review against task criteria)
   - Requirement satisfaction (with specific evidence)
   - Commit quality (no dead code, vertical slice, revertible, single logical change)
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
epic                          # Start new task (prompts for problem description)
epic "problem desc"           # Start new task with inline problem description
epic --requirements PATH      # Start with pre-existing requirements document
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
4. Writes approved document to `.epic/REQUIREMENTS.md`

### Resuming

```bash
epic --resume            # Resume from .epic/state.json
```

Resume loads state and continues from last saved position. Interrupted tasks restart from beginning.

### Indexing Logs

```bash
epic --index             # Index most recent log file
epic --index PATH        # Index specific log file
```

Generates a markdown index file (`.index.md`) alongside the log with:
- Summary statistics (tasks, Claude calls, cost, tokens)
- Task lifecycle table (start/complete/fail with line numbers)
- Errors and failures (grouped by build, with error type summary)
- Git commits
- Claude calls by model
- Section table of contents

The index provides quick navigation to key events in verbose log files.

### Starting with Pre-existing Requirements

```bash
epic --requirements path/to/requirements.md
```

Start a new epic using an existing requirements document (typically saved from a previous interactive session). This skips the interactive requirements gathering phase.

**Cleanup performed**:
1. Reverts uncommitted changes in the working directory
2. Switches to `main` branch (if on an `epic/*` branch, deletes it)
3. Cleans `.epic/` directory (preserves `logs/` and `screenshots/`)
4. Copies the requirements document to `.epic/REQUIREMENTS.md`

**Document validation**: The requirements document must contain these sections:
- `# Title` (any H1 heading)
- `## Why` - motivation and business value
- `## What` - concrete deliverables
- `## Success Criteria` - with checkbox format (`- [ ]`)
- `## Negative Cases` - failure conditions
- `## Anti-Patterns` - implementations to avoid

Documents produced by the interactive session always pass validation.

### TUI Features

The Terminal UI displays:
- **Task tree**: Hierarchical view with status indicators (pending/running/completed/failed)
- **Claude output**: Streaming text blocks and tool calls in real-time
- **Activity log**: Current operation and recent events
- **Metrics**: Token usage (input/output/cached) per task and total

**Phase-level progress for implementation tasks**:
```
Task [3/4]: Implement feature X (IMPLEMENTATION)
→ Analyze
  ... Claude output ...
  ✓ Analyze [45s]
→ Implement
  ... Claude output ...
  ✓ Implement [120s]
→ Verify
  ▸ Build...
    ✓ Build [10s]
  ▸ Lint...
    ✓ Lint [15s]
  ▸ Test...
    ✓ Test [30s]
  ✓ Verify [55s]
→ Commit
  ✓ Commit [5s]
```

**Replan events**:
```
REPLAN: implementation findings
  ... planning output ...
Replan completed: 3 new tasks
```

**Keybindings**:
- `q`: Quit
- `t`: Toggle tail mode (auto-scroll log view)
- `m`: Toggle metrics view

## Project Integration

Epic is configured for the fds2 project:
- Verification: `please build`, `please lint`, `please test`
- Branch naming: `epic/<slugified-description>`
- State location: `.epic/state.json`
- Requirements document: `.epic/REQUIREMENTS.md`

## Module Structure

```
tools/epic/
├── epic.py              # Entry point, CLI argument handling
├── __main__.py          # Module runner (python -m epic)
├── orchestrator.py      # Main execution loop, task coordination
├── state.py             # Task tree and state persistence
├── documents.py         # Document management and visibility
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
│   ├── implementation.py # Implementation task (Sonnet/Opus escalation)
│   └── plan.py          # Plan task (Opus) - task tree management with verification
├── tui/                 # Terminal User Interface
│   ├── app.py           # Textual application
│   ├── events.py        # TUI event types
│   └── widgets.py       # Custom widgets
└── setup.py             # Git branch setup (clean state verification, branch creation)
```

### Key Components

**orchestrator.py**: Executes tasks depth-first, creates PLAN tasks when IMPLEMENTATION produces findings, coordinates verification.

**tasks/plan.py**: PLAN task implementation. Invokes Claude Opus to produce plan modifications, verifies via independent Opus review, applies modifications to task tree, integrates `NEW_*.md` into permanent documents.

**documents.py**: Creates/reads/writes task documents, enforces visibility rules (task sees self + ancestors only, except PLAN which has global visibility).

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
1. Explore task to gather codebase context
2. Research task to gather external information
3. Design task to synthesize findings
4. Plan task to create implementation tasks based on discovery

Implementation tasks are never in the initial plan. The PLAN task adds them after the discovery sequence completes based on gathered information.

### Incremental Design

The planner should not create detailed plans for work depending on information not yet gathered. It can:
- Add explore/research/design tasks to gather missing information
- Create high-level designs for large projects, delegating detailed design to subtasks
- Defer detailed planning until preceding tasks produce findings
- Use common sense and software engineering best practices

### Context Inheritance

When creating subtasks, PLAN tasks ensure they inherit:
- Parent problem description
- Parent research summary (solution approach)
- Verification criteria
- Intent fields (WHY, negative cases, anti-patterns)

This prevents semantic drift where subtasks lose sight of original intent.

### Retry Logic

Claude invocations retry transient errors (network, timeout, rate limits):
- Categorizes errors: environment, transient, logic, fatal
- Fatal errors abort immediately

### Session Management

- Each task may start fresh or continue previous session
- Session ID preserved for conversation continuity
- Structured output via JSON schema for PLAN task communication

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

**Schema version**: Current version is 6. Incompatible versions fail with clear error.

## Troubleshooting

**"Working directory has uncommitted changes"**: Commit or stash changes before starting epic. Or use `--requirements` to automatically clean up.

**"No state file found"**: Use `epic` without `--resume` to start new epic.

**"State schema version mismatch"**: State file incompatible with current epic version. Start new epic or use `--requirements` with a saved requirements document.

**"Missing required sections"**: When using `--requirements`, ensure the document has all required sections (Why, What, Success Criteria, Negative Cases, Anti-Patterns).

**Infinite replan loop**: Oscillation detection triggers after 3 similar consecutive replans. Indicates fundamental issue with approach.

**Context window saturation**: Task documents too large. PLAN task should restructure to create more focused subtasks.

**Tests failing repeatedly**: Implementation task verification includes build/lint/test. Task fails after 3 attempts, triggers replan with failure context.

## FAQ

**When do PLAN tasks run?**
1. After the initial discovery sequence (Explore → Research → Design)
2. When an IMPLEMENTATION task produces `NEW_FINDINGS.md`
3. When created by another PLAN task as a child or sibling

**Why depth-first execution?**
Completes entire subtrees before moving to siblings. Provides clear mental model for TUI users watching progress. Ensures related work happens together.

**Why no implementation tasks in initial plan?**
Implementation planning requires design output. Current knowledge at startup insufficient to plan detailed implementation. PLAN task adds implementation tasks after discovery phase.

**How does PLAN verification work?**
Each PLAN output is reviewed by an independent Opus agent against 17 criteria including task granularity checks (vertical slices, no scaffolding). If rejected, the rejection reason is fed back to the planner for retry. Maximum 10 attempts before epic fails.

**What happens to `.epic/` on completion?**
Successful completion: Final commit removes all git-controlled `.epic/` documents. `.epic/local/` (gitignored) remains with screenshots and logs.

**Can I manually edit `.epic/` documents?**
Not recommended. State and documents managed by orchestrator. Manual edits may cause inconsistencies. Use `--resume` to continue from last valid state.

**What's the discovery sequence rule?**
When a PLAN task creates consecutive discovery tasks (Explore, Research, Design), it must insert a PLAN task immediately after that sequence. This ensures planning happens after information is gathered.

**What makes a good implementation task?**
Each implementation task should: (1) complete a vertical slice through the stack, (2) deliver real progress (not scaffolding), (3) be independently deployable, (4) have all code immediately used. Tasks described as "Part 1 of N" or that add unused infrastructure are rejected during plan verification.
