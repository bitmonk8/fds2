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

Five task types provide different execution behaviors:

| Task Type | Purpose | Produces | Receives |
|-----------|---------|----------|----------|
| **Group** | Container for organizing child tasks | Nothing (never executes) | N/A |
| **Research** | Iterative discovery via explore-and-integrate loop. Handles both codebase exploration and external research. Uses `discovery_scope` to define what to investigate. | Findings via `record()` | Queried from document collection |
| **Design** | Synthesize findings into implementation approach + identify knowledge gaps | Design via `record()` | Queried from document collection |
| **Implementation** | Execute code changes | Git commit + optional findings | Queried from document collection |
| **Plan** | Determine and modify task tree structure | Task tree modifications | Full document collection |

All tasks access the centralized document collection in `.epic/docs/` via `DocumentStoreReader.query()` or `DocumentStoreWriter.record()`.

**Exception**: PLAN tasks query the full document collection, enabling them to reason about the entire plan.

### Model Selection Strategy

Each task type uses specific Claude models optimized for its purpose:

| Task Type | Execute | Verify | Rationale |
|-----------|---------|--------|-----------|
| Research | Sonnet (opus escalation on failure) | Internal review loop (opus) | Iterative discovery with convergence controls |
| Design | Opus | Opus | Strongest reasoning for architecture |
| Implementation | Sonnet | Opus (triage + reviewers) | Cost-efficient coding, selective verification |
| Plan | Opus | Structural + Opus | Cheap validation first, AI review second |

**Structured output extraction**: All agents use a two-query split architecture. The primary query runs with the full model and tools. A separate cheap Haiku extraction query then parses the structured output from the response, with up to 3 retries. This improves reliability by separating reasoning from output formatting.

### Tool Access by Phase

Tool access is controlled via a type-safe `Tools` IntFlag enum (defined in `agent/tools.py`), replacing the error-prone `allowed_tools: list[str] | None` pattern where `None` meant "all tools". The enum defaults to `Tools.NONE`, making omission safe.

| Flag | Tools Granted |
|------|--------------|
| `Tools.NONE` | No tools (structured output only) |
| `Tools.READ` | Read, Glob, Grep, LSP |
| `Tools.WRITE` | Edit, Write (implies READ) |
| `Tools.EXECUTE` | Bash, Task |
| `Tools.WEB` | WebSearch, WebFetch, Perplexity MCP |
| `Tools.EXPLORE` | READ \| EXECUTE \| WEB |
| `Tools.MODIFY` | READ \| WRITE |
| `Tools.ALL` | READ \| WRITE \| EXECUTE \| WEB |

Each phase has specific tool access based on its purpose:

| Task Type | Phase | Tools | Rationale |
|-----------|-------|-------|-----------|
| **Research** | Initialize | NONE | Generate FINDINGS.md template |
| **Research** | Generate Questions | NONE | Identify open questions from findings + requirements |
| **Research** | Explore & Integrate (per question) | EXPLORE \| MODIFY | Combined investigation and FINDINGS.md update per question |
| **Research** | Review | NONE | Opus reviews completeness, identifies corrections + gaps |
| **Research** | Apply Corrections | MODIFY | Fix structural/content issues in FINDINGS.md |
| **Design** | Execute | NONE | Synthesize from provided context |
| **Design** | Verify | NONE | Pure reasoning over design |
| **Plan** | Execute | NONE | Reason over documents and tree |
| **Plan** | Verify | NONE | Validate plan structure |
| **Implementation** | Analysis | READ | Read and analyze code |
| **Implementation** | Execute | READ \| WRITE \| EXECUTE | Make code changes |
| **Implementation** | Verify | NONE | Triage-based selective review (see below) |
| **Implementation** | Fix | READ \| WRITE \| EXECUTE | Apply fixes |
| **Implementation** | Commit | NONE | Generate commit message |

**Critical**: Phases using `Tools.NONE` disable all tools, ensuring Claude returns structured JSON output instead of using tools and outputting text.

**Implementation task model escalation and fix loop**:

The implementation task uses a verify/fix loop with dynamic model selection:

1. **Analysis phase**: Sonnet documents the solution approach (with context filtering and structural map)
2. **Implementation phase**: Sonnet executes code changes
3. **Artifact cleanup**: Removes generated artifacts (e.g., Windows reserved-name files)
4. **Verification phase**: Triage-based selective review (see below)
5. **Fix attempts**: Dynamic model selection based on error count
   - Below threshold (10 errors): Sonnet (efficient for simple fixes)
   - Above threshold: Opus (complex issues need stronger reasoning)
   - Budget: 20 total attempts, max 5 Opus attempts
   - Error deduplication: groups similar errors, keeps first 3 per pattern, caps at 50 lines
   - Regression detection: checks if fixes introduced new failures
6. **Commit phase**: Haiku generates commit message (lightweight)
7. **Document updates**: Records findings to update the document collection with implementation reality

**Implementation verification triage**:

Instead of a monolithic Opus review, verification uses a registry of specialized reviewers:

| Reviewer | When | Purpose |
|----------|------|---------|
| `file-verification` | Always | Verifies criteria against actual files |
| `commit-quality` | Tasks adding new code | Checks for dead code, vertical slices |
| `artifact-check` | Tasks creating/modifying files | Detects leftover artifacts |

A Sonnet triage step selects which reviewers are relevant. Each selected reviewer runs as a separate Opus agent. This avoids wasting verification budget on irrelevant checks.

**Implementation scope control**:

Implementation tasks receive filtered context to prevent scope creep:
- **Structural map**: Shows the task's position in the tree (parent chain with siblings)
- **Context filtering**: Haiku extracts only task-relevant excerpts from the document collection
- **Full task identity**: Analysis prompt includes task name, description, and verification criteria

### Execution Model

```
1. Initial plan: Research → Design → Plan (no implementation tasks)
2. Execute tasks sequentially (depth-first tree traversal)
3. Discovery tasks complete → Plan task creates implementation tasks
4. Implementation task produces findings → Orchestrator creates Plan task as sibling
5. Plan task modifies task tree based on new information
6. Continue execution until all tasks complete
```

**Why iterative**: Mirrors human workflow. Exploration reveals constraints affecting design. Implementation reveals wrong assumptions. The system adapts rather than failing repeatedly at the wrong level.

**PLAN task triggers**:
- **Initial startup**: After discovery sequence (Research, Design)
- **Implementation findings**: When an implementation task records findings
- **Created by PLAN**: A PLAN task can create child or sibling PLAN tasks

**Discovery sequence rule**: When a PLAN task creates a sequence of consecutive discovery tasks (Research, Design), it must insert a PLAN task immediately after that sequence.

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
    "scope": "task-id",              # Parent task whose children are being planned
    "planned_children": [...],       # Desired state of all children under scope
    "rationale": "Why these changes"
}
```

The planner outputs the desired state of children under the scope task. The system computes a diff (adds, removes, modifications) from the current state, matching tasks by `name` as stable identifier.

**Verification**: Two-stage verification:

**Stage 1 — Structural validation** (Python, no AI cost): Validates the plan schema mechanically before invoking any AI reviewer. Catches missing fields, invalid references, and schema violations.

**Stage 2 — AI verification**: An independent Opus reviewer checks:
1. Design-before-implementation constraint
2. Discovery sequence rule (PLAN after discovery sequences)
3. Task naming quality (no enumeration, concise, no parent repetition)
4. Progress requirement (must do more than just create another PLAN)
5. Specification coverage (makes progress toward requirements)
6. Leaf task atomicity (vertical slices, independently deployable)
7. Commit scope (single logical change, no scaffolding)
8. No scaffolding anti-patterns (no unused code, no "part N of M")

The AI verifier receives discovery documents (findings, design) alongside the plan, enabling it to check whether the plan reflects gathered information.

**Auto-correction**: After AI verification passes, Python post-processing fixes dropped non-PENDING tasks. If the planner's output omits existing RUNNING/COMPLETED tasks, they are re-injected automatically rather than triggering a verification failure.

**Retry mechanism**: On verification failure, the rejected plan and rejection reason are fed back to the planner for retry. Maximum 10 attempts. Epic fails if all attempts exhausted.

**Design-before-implementation constraint**: Implementation tasks can only be added after at least one Design task completes. This enforces the flow: RESEARCH → DESIGN → IMPLEMENTATION.

**Convergence controls**:

| Limit | Value | Purpose |
|-------|-------|---------|
| MAX_VERIFICATION_ATTEMPTS | 10 | Plan verification attempts before epic failure |
| MAX_REPLAN_PER_EPIC | 50 | Total plan invocations budget for entire epic |
| Oscillation window | 3 | Consecutive similar plans trigger failure |
| MAX_ROUNDS_SCOPED (research) | 3 | Round cap for scoped/follow-up research tasks |
| MAX_FIX_ATTEMPTS (impl) | 20 | Total fix attempts before task failure |
| MAX_OPUS_ATTEMPTS (impl) | 5 | Opus fix attempts budget |
| OPUS_ERROR_THRESHOLD (impl) | 10 | Error count threshold for Opus escalation |

### Document Hierarchy

All epic documents live in `.epic/`:

```
project/
└── .epic/
    ├── state.json                # Task tree and execution state
    ├── local/                    # Gitignored (cache, temp files)
    └── docs/                     # Centralized document collection
        ├── PROJECT.md            # Project overview and document index
        ├── REQUIREMENTS.md       # From interactive capture
        ├── CHANGELOG.md          # Append-only mutation log
        ├── FINDINGS.md           # Accumulated discoveries
        ├── DESIGN.md             # Design decisions
        └── ...                   # Additional docs created as needed
```

**Why centralized**:
- All tasks see all accumulated knowledge (no cross-lineage visibility gaps)
- Content organized by topic, not by which task discovered it
- Haiku librarian handles placement, merging, and restructuring automatically

### Document Types

| Document | Lifetime | Purpose |
|----------|----------|---------|
| `PROJECT.md` | Permanent | Project overview and document index |
| `REQUIREMENTS.md` | Permanent | Project requirements (from interactive capture) |
| `CHANGELOG.md` | Permanent | Append-only log of all document mutations |
| `FINDINGS.md` | Permanent | Accumulated discoveries and constraints |
| `DESIGN.md` | Permanent | Design decisions and approach |
| Topic-specific | As needed | Created by Haiku when topics warrant separation |

### Document Lifecycle

Tasks record findings to the centralized document collection via `DocumentStoreWriter.record()`. A Haiku librarian agent manages document placement, merging, and restructuring autonomously.

### Document Access

All tasks access the same centralized document collection in `.epic/docs/`:
- `DocumentStoreReader`: read-only access via `query()` and `list_documents()`
- `DocumentStoreWriter`: read+write access, adds `record()` for new content

**How it works**: When a task calls `record(content, context)`, the Haiku librarian:
1. Reads existing documents to understand current structure
2. Decides where the new content belongs (existing file or new file)
3. Integrates the content, avoiding duplication
4. May restructure documents if they grow too large

**Benefits over per-task documents**:
- All tasks see all accumulated knowledge (no sibling visibility issues)
- Content is organized by topic, not by which task discovered it
- Automatic deduplication and restructuring as the collection grows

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
| Research | Internal iterative review: Opus reviews completeness, identifies corrections and gaps |
| Design | Opus review: Is approach sound? Addresses requirements? |
| Implementation | Triage-based selective reviewers (see Implementation section) |
| Plan | Structural validation + Opus review (see PLAN Tasks section) |

**Implementation verification loop**:

```
1. Quick build check (fail-fast)
2. Triage-based requirement verification:
   a. Sonnet selects relevant reviewers from registry
   b. Each selected reviewer runs as independent Opus agent
3. Full project verification: please build + please lint + please test
4. If any step fails:
   a. Errors deduplicated (grouped by pattern, max 3 per group, 50 lines total)
   b. Regression detection (did the fix introduce new failures?)
   c. Model selected dynamically: Sonnet below error threshold, Opus above
   d. Retry verification (max 20 attempts, max 5 Opus)
5. On success: Haiku generates commit message
6. Record implementation findings to document collection
```

Each verification attempt uses a fresh agent session for objectivity.

### Failure Handling

All failures produce information:
- Implementation fails → findings about why (wrong assumptions, API differences, scope too large)
- Findings trigger replan at appropriate level
- No distinction between "failure" and "discovery"—both improve the plan

**Recovery path**: On task failure, the orchestrator creates a PLAN task with failure context written as findings. The planner decides the recovery strategy (re-research, redesign, restructure tasks, etc.) rather than following a rigid recovery sequence. The initial research task remains fatal on failure.

**Rollback behavior**:
- Code changes rolled back on implementation failure
- `.epic/docs/` document changes preserved and committed (findings survive failure)

**Document accuracy**: Tasks that change or verify reality (implementation, verification) record findings to the document collection after completion. The Haiku librarian identifies stale information and corrects it when new findings supersede old content. This prevents plans from being based on outdated discoveries.

### Git Integration

```
.epic/
├── local/          # .gitignored
│   ├── cache/      # Prompt cache, intermediate files
│   └── temp/       # Temporary artifacts
├── docs/           # Committed (centralized documents)
│   ├── PROJECT.md
│   ├── REQUIREMENTS.md
│   ├── CHANGELOG.md
│   └── ...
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
4. Writes approved document to `.epic/docs/REQUIREMENTS.md`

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

### Self-Test

```bash
epic --selftest          # Test structured output for all models, then exit
```

Runs a quick validation of the agent configuration by testing structured output extraction with all three models (haiku, sonnet, opus), conversational scenarios, and DocumentStore operations (bootstrap, query). Exits with status 0 if all tests pass, 1 if any fail. Results are logged to the session log with per-model timing and token usage.

Useful for verifying agent configuration changes without running a full epic session.

### Starting with Pre-existing Requirements

```bash
epic --requirements path/to/requirements.md
```

Start a new epic using an existing requirements document (typically saved from a previous interactive session). This skips the interactive requirements gathering phase.

**Cleanup performed**:
1. Reverts uncommitted changes in the working directory
2. Switches to `main` branch (if on an `epic/*` branch, deletes it)
3. Cleans `.epic/` directory (preserves `logs/` and `screenshots/`)
4. Copies the requirements document to `.epic/docs/REQUIREMENTS.md`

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
- Requirements document: `.epic/docs/REQUIREMENTS.md`

## Module Structure

```
tools/epic/
├── epic.py              # Entry point, CLI argument handling
├── __main__.py          # Module runner (python -m epic)
├── orchestrator.py      # Main execution loop, task coordination
├── state.py             # Task tree and state persistence
├── documents.py         # Document cleanup and local directory utilities
├── document_store.py    # Centralized document collection (S4)
├── interactive.py       # Pre-TUI requirements capture
├── prompts.py           # Prompt templates for all task types
├── event_emitter.py     # Event system interface
├── logging_emitter.py   # File logging implementation
├── logging_setup.py     # Logging configuration
├── agent/               # Claude Agent SDK integration
│   ├── factory.py       # AgentFactory - creates agent sessions
│   ├── agent.py         # Agent wrapper with streaming support
│   ├── config.py        # Agent configuration and options
│   ├── context.py       # AgentContext - bundles shared dependencies
│   ├── tools.py         # Tools IntFlag enum and resolution
│   ├── events.py        # Agent event callbacks for TUI integration
│   └── metrics.py       # Token usage tracking per model
├── tasks/               # Task type implementations
│   ├── base.py          # Base task class
│   ├── discovery_base.py # Base class for discovery tasks (Research, Design)
│   ├── research.py      # Research task - iterative discovery (Sonnet/Opus)
│   ├── design.py        # Design task (Opus)
│   ├── implementation.py # Implementation task (Sonnet/Opus dynamic selection)
│   ├── verify.py        # Final verification task
│   └── plan.py          # Plan task (Opus) - task tree management with verification
├── templates/           # Static templates
│   └── META.md          # Document librarian guidance for Haiku
├── tui/                 # Terminal User Interface
│   ├── app.py           # Textual application
│   ├── events.py        # TUI event types
│   └── widgets.py       # Custom widgets
└── setup.py             # Git branch setup (clean state verification, branch creation)
```

### Key Components

**orchestrator.py**: Executes tasks depth-first, creates PLAN tasks when IMPLEMENTATION produces findings, coordinates verification.

**tasks/plan.py**: PLAN task implementation. Invokes Claude Opus to produce plan modifications, verifies via independent Opus review, applies modifications to task tree.

**document_store.py**: Manages the centralized document collection via `DocumentStore`, `DocumentStoreReader`, and `DocumentStoreWriter`. A Haiku librarian agent handles document placement, merging, and restructuring autonomously. Exposes `search_project_information` and `record_project_information` MCP tools to task agents.

**documents.py**: Document cleanup utilities and local directory access. Provides `ensure_epic_structure()` and `cleanup_all_documents()`.

**state.py**: Task tree data structures, state serialization, task traversal utilities. Provides structural map generation for scope control.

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
1. Research task to gather codebase and external information (uses `discovery_scope` to define what to investigate)
2. Design task to synthesize findings
3. Plan task to create implementation tasks based on discovery

Implementation tasks are never in the initial plan. The PLAN task adds them after the discovery sequence completes based on gathered information.

### Incremental Design

The planner should not create detailed plans for work depending on information not yet gathered. It can:
- Add research/design tasks to gather missing information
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

**Schema version**: Current version is 7. Incompatible versions fail with clear error.

## Troubleshooting

**"Working directory has uncommitted changes"**: Commit or stash changes before starting epic. Or use `--requirements` to automatically clean up.

**"No state file found"**: Use `epic` without `--resume` to start new epic.

**"State schema version mismatch"**: State file incompatible with current epic version. Start new epic or use `--requirements` with a saved requirements document.

**"Missing required sections"**: When using `--requirements`, ensure the document has all required sections (Why, What, Success Criteria, Negative Cases, Anti-Patterns).

**Infinite replan loop**: Oscillation detection triggers after 3 similar consecutive replans. Indicates fundamental issue with approach.

**Context window saturation**: Task documents too large. PLAN task should restructure to create more focused subtasks.

**Tests failing repeatedly**: Implementation task verification includes build/lint/test. Task fails after 20 fix attempts (max 5 Opus), triggers replan with failure context. Errors are deduplicated and regression detection flags when fixes introduce new failures.

## FAQ

**When do PLAN tasks run?**
1. After the initial discovery sequence (Research → Design)
2. When an IMPLEMENTATION task records findings
3. When created by another PLAN task as a child or sibling

**Why depth-first execution?**
Completes entire subtrees before moving to siblings. Provides clear mental model for TUI users watching progress. Ensures related work happens together.

**Why no implementation tasks in initial plan?**
Implementation planning requires design output. Current knowledge at startup insufficient to plan detailed implementation. PLAN task adds implementation tasks after discovery phase.

**How does PLAN verification work?**
Two stages: (1) Python structural validation catches schema errors cheaply, (2) independent Opus agent reviews against 8 semantic criteria (vertical slices, no scaffolding, etc.). The verifier receives discovery documents for context. Non-PENDING tasks dropped by the planner are auto-injected. If rejected, the rejection reason is fed back to the planner for retry. Maximum 10 attempts before epic fails.

**What happens to `.epic/` on completion?**
Successful completion: Final commit removes all git-controlled `.epic/` documents. `.epic/local/` (gitignored) remains with screenshots and logs.

**Can I manually edit `.epic/` documents?**
Not recommended. State and documents managed by orchestrator. Manual edits may cause inconsistencies. Use `--resume` to continue from last valid state.

**What's the discovery sequence rule?**
When a PLAN task creates consecutive discovery tasks (Research, Design), it must insert a PLAN task immediately after that sequence. This ensures planning happens after information is gathered.

**What makes a good implementation task?**
Each implementation task should: (1) complete a vertical slice through the stack, (2) deliver real progress (not scaffolding), (3) be independently deployable, (4) have all code immediately used. Tasks described as "Part 1 of N" or that add unused infrastructure are rejected during plan verification.
