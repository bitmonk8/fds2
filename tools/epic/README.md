# epic

Python orchestration tool that manages Claude Code sessions to solve large software engineering tasks through a structured waterfall process.

## Usage

```bash
epic                     # Start new task (prompts for problem description)
epic "problem desc"      # Start new task with inline problem description
epic --resume            # Resume an interrupted task
```

## What epic Does

Epic acts as an orchestrator that:
1. Captures and refines requirements through conversation
2. Researches the codebase and external sources
3. Classifies tasks as SMALL or LARGE
4. Recursively decomposes LARGE tasks into SMALL subtasks
5. Executes SMALL tasks with verification loops
6. Commits changes with generated commit messages

Epic maintains conversation sessions with Claude Code, handles failures with re-planning, and ensures all changes pass build/lint/test before committing.

## Process Flow

### Pre-TUI: Interactive Requirements Capture

Before launching the TUI, epic runs an interactive Rich-based CLI session:

1. **Conversation loop**: Claude asks clarifying questions about the problem
2. **Document generation**: Creates a markdown requirements document
3. **User approval**: Shows document for yes/no/edit approval
4. **File creation**: Writes approved document to project root (e.g., `epic_add-feature_requirements.md`)

The requirements document captures:
- Problem description (WHAT)
- User intent (WHY)
- Success criteria
- Negative cases (outcomes that mean failure)
- Anti-patterns (technically correct but wrong approaches)
- Removal verification (what must NOT exist after completion)

### Phase 1: Setup

- **Root tasks only**: Verifies no uncommitted changes, creates `epic/<slug>` branch
- **Subtasks**: Skipped (commit to parent's branch)

### Phase 2: Requirements Extraction

Extracts structured requirements from the requirements document:
- List of requirements
- WHY intent
- Negative cases
- Anti-patterns
- Removal verification items

### Phase 3: Research

Three Claude sessions in sequence:
1. **Codebase analysis**: Explores relevant code using Claude Code's tools
2. **External research**: Uses Perplexity MCP tool for third-party documentation
3. **Solution approach**: Synthesizes findings into implementation strategy

### Phase 4: Magnitude Analysis

Classifies the task using structured JSON output:
- **SMALL**: Can be completed in a single commit → Phase 6
- **LARGE**: Requires multiple commits → Phase 5

For LARGE tasks, also suggests number of subtasks (2-10).

### Phase 5: Decomposition (LARGE tasks only)

Breaking down large tasks:

1. **Create subtasks**: Claude generates 2-10 subtask descriptions with verification criteria
2. **Review loop**: A separate Claude session reviews the decomposition for:
   - Atomic, independently verifiable subtasks
   - No overlapping scope
   - Correct ordering for dependencies
   - Complete coverage of requirements
3. **Recursive planning**: Each subtask runs through Magnitude Analysis
   - SMALL subtasks: Ready for execution
   - LARGE subtasks: Further decomposed recursively
4. **Tree-first planning**: All decomposition happens before any execution begins

### Phase 6: Execution (SMALL tasks only)

Five sub-phases per attempt (max 3 attempts):

1. **Analyze**: Create detailed solution document
2. **Feasibility check**: Verify subtask can be completed independently
3. **Implement**: Write the code changes
4. **Quick build**: Early build check for structural errors
5. **Verify task requirements**: Confirm implementation meets requirements
6. **Verify project requirements**: Run `please build`, `please lint`, `please test`
7. **Fix** (if needed): Claude fixes issues, loop back to verify
8. **Commit**: Generate message, `git add -A`, `git commit`

**Rollback on failure**: If execution fails after max attempts, all uncommitted changes are discarded via `git checkout .` and `git clean -fd`.

**Infeasible subtasks**: If a subtask cannot be completed independently (e.g., depends on later subtasks), it's marked as INFEASIBLE and triggers re-planning.

## Orchestration Behavior

These behaviors span multiple phases and manage the overall execution flow:

### Execution Loop

For tasks with subtasks (decomposed LARGE tasks):

1. Execute subtasks sequentially (SMALL tasks only at leaves)
2. On failure: Re-plan with failure context, filter duplicate subtasks
3. After all complete: Verify parent objectives are met
4. If gaps found: Add amendment subtasks and continue

### Re-planning

When a subtask fails during execution, epic:
- Preserves completed subtasks
- Generates replacement subtasks informed by failure reason
- Filters out semantically similar duplicates (Jaccard similarity check)
- Max 5 re-plan attempts

### Parent Verification

After all subtasks complete:
- Verifies original requirements are satisfied
- Can add additional subtasks if gaps found (up to 5 amendment cycles)
- Runs intent verification against WHY/negative cases/anti-patterns
- Runs removal verification for deletion tasks

## Architecture

### Module Layout

```
tools/epic/
├── epic.py              # Entry point, CLI argument handling
├── __main__.py          # Module runner (python -m epic)
├── orchestrator.py      # Main execution loop, phase coordination
├── claude_client.py     # Claude Agent SDK wrapper with streaming
├── state.py             # State persistence and data structures
├── interactive.py       # Pre-TUI requirements capture
├── prompts.py           # Prompt templates for each phase
├── event_emitter.py     # Event system interface
├── logging_emitter.py   # File logging implementation
├── logging_setup.py     # Logging configuration
├── tui/                 # Terminal User Interface
│   ├── app.py           # Textual application
│   ├── events.py        # TUI event types
│   └── widgets.py       # Custom widgets
└── phases/              # Phase implementations
    ├── requirements_capture.py  # Phase 0 (pre-TUI)
    ├── setup.py                 # Phase 1: Git setup
    ├── requirements.py          # Phase 2: Extract requirements
    ├── research.py              # Phase 3: Codebase + external research
    ├── magnitude.py             # Phase 4: SMALL/LARGE classification
    ├── decompose.py             # Phase 5: Break into subtasks
    ├── decompose_review.py      # Decomposition review logic
    └── execute.py               # Phase 6: Implement and verify
```

### Claude Integration

Epic uses the Claude Agent SDK for all Claude interactions:

```python
from claude_agent_sdk import query, ClaudeAgentOptions

options = ClaudeAgentOptions(
    cwd=str(project_root),
    permission_mode='bypassPermissions',
    resume=session_id,  # For continuing sessions
)

async for message in query(prompt=prompt, options=options):
    # Stream text blocks in real-time to TUI
    # Capture usage metrics and structured output
```

**Session management**:
- Each phase may start fresh or continue the previous session
- Session ID preserved for conversation continuity
- Structured output via JSON schema for magnitude classification

**Retry logic**:
- 3 attempts with exponential backoff (2s, 4s, 8s)
- Categorizes errors: environment, transient, logic, fatal
- Retries transient errors (network, timeout, rate limits)

### State Persistence

Single state file: `.epic/epic_state.json`

State includes:
- Task hierarchy (root task contains embedded subtask states)
- Current phase and status
- Problem description and requirements
- Research findings
- Subtask decomposition
- Execution progress
- Token usage metrics

**Resume capability**: On `--resume`, epic loads state and continues from last saved phase. If a phase was mid-execution, it re-runs the entire phase.

**Subtask embedding**: Subtask states are nested within parent state, not separate files. This enables atomic state updates.

### Event System

TUI communicates via EventEmitter:
- `phase_started`, `phase_completed`
- `subtask_started`, `subtask_completed`
- `claude_started`, `stream_text`, `stream_tool_use`, `claude_completed`
- `verify_step_started`, `verify_step_completed`
- `activity_update`, `log_message`
- `orchestrator_completed` (with final stats)

### Context Inheritance

When decomposing tasks, subtasks inherit:
- Parent problem description
- Parent research summary (solution approach)
- Sibling task descriptions (for awareness)
- Verification criteria
- Intent fields (WHY, negative cases, anti-patterns, removal verification)

This prevents semantic drift where subtasks lose sight of original intent.

## Error Handling

**Verification failure loop**:
- Max 3 attempts per execution cycle
- Each attempt: implement → verify → fix if needed

**Re-planning on subtask failure**:
- Max 5 re-plan attempts
- Completed subtasks preserved
- New subtasks generated informed by failure

**Parent verification**:
- Max 5 amendment cycles
- Can add subtasks to address gaps
- Intent and removal verification

**Infeasible subtasks**:
- Detected via feasibility check or structural build errors
- Trigger immediate re-plan (not retry)

**Rollback**:
- On execution failure, uncommitted changes are discarded
- Prevents broken code from affecting subsequent subtasks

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

## Project Integration

Epic is hardcoded for the fds2 project:
- Project verification: `please build`, `please lint`, `please test`
- Branch naming: `epic/<slugified-description>`
- State location: `.epic/epic_state.json`
- Requirements documents: `epic_*_requirements.md`

## Wrapper Scripts

**Unix**: `epic` (bash)
- Installs dependencies if missing
- Runs `python tools/epic/epic.py`

**Windows**: `epic.bat`
- Sets Cairo paths for SVG support
- Disables auto-updater
- Runs `python tools\epic\epic.py`
