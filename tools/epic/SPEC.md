# epic

Python orchestration tool that iteratively launches Claude Code to solve large tasks using a waterfall process.

**Usage**: `epic` (instead of `claude` for large tasks)

## Overview

- **Role**: Orchestrator (epic controls flow, Claude Code executes tasks)
- **Scope**: Hardcoded for fds2 project
- **Input**: Problem description from user

## Process

### Phase 0: Setup
- Verify no uncommitted changes (fail if working directory is dirty)
- **Root task only**: Create and switch to a new branch named `epic/<short-task-description>`
- Branch name derived from initial problem description (slugified, max 50 chars)
- Subtasks skip branch creation (they commit directly to parent's branch)

### Phase 1: Requirements Gathering
- Gather problem description from user
- Iteratively document problem and requirements
- Loop until user agrees on problem statement and requirements

**Interaction model**:
1. epic prompts user via stdout, reads response via stdin
2. epic sends user response to Claude Code for interpretation
3. Claude Code returns either:
   - Clarifying question → epic displays, loops to step 1
   - Requirements approved → proceed to Phase 2

### Phase 2: Research
- Analyze existing codebase
- Instruct Claude Code to use Perplexity MCP tool for external research
- Develop understanding of problem magnitude
- Document rough solution approach

### Phase 3: Magnitude Analysis
Classify expected changes:
- **SMALL**: Fits within a single commit (good engineering practices)
- **LARGE**: Requires multiple commits

### Phase 4: LARGE Problem Handling
- Break down into 2-10 subtasks (prefer middle range, guided by problem)
- Recursively launch epic on each subtask

### Phase 5: SMALL Problem Execution
1. **5a**: Thorough analysis, document solution (Claude Code)
2. **5b**: Implement solution (Claude Code)
3. **5c**: Verify task requirements (Claude Code)
4. **5d**: Verify project requirements (epic runs directly)
5. **5e**: If verification fails → fix (Claude Code) → re-verify all
6. **5f**: Generate commit message (Claude Code), perform commit (epic runs directly)

## Technical Details

### Claude Code CLI Invocation

**Base command**:
```bash
claude -p "prompt" --output-format json --dangerously-skip-permissions
```

**Flags used**:
| Flag | Purpose |
|------|---------|
| `-p "prompt"` | Non-interactive single query mode |
| `--output-format json` | Structured output for parsing |
| `--dangerously-skip-permissions` | Skip all permission dialogs |
| `-c` | Continue most recent conversation |

**Python wrapper**:
```python
def invoke_claude(prompt: str, continue_session: bool = False) -> dict:
    cmd = [
        "claude",
        "-p", prompt,
        "--output-format", "json",
        "--dangerously-skip-permissions"
    ]
    if continue_session:
        cmd.insert(1, "-c")

    result = subprocess.run(cmd, capture_output=True, text=True, cwd=PROJECT_ROOT)
    return json.loads(result.stdout)
```

**Session handling**: Each phase uses `-c` to continue the session, preserving context across the entire task execution.

**Response parsing**: Claude Code with `--output-format json` returns:
```json
{
  "type": "result",
  "subtype": "success",
  "cost_usd": 0.123,
  "is_error": false,
  "duration_ms": 45000,
  "duration_api_ms": 40000,
  "num_turns": 3,
  "result": "The actual response text from Claude",
  "session_id": "abc123"
}
```
Epic extracts the `result` field for display/processing and checks `is_error` for failures.

### State Persistence

State file: `epic_state.json` in project root.

```json
{
  "version": 1,
  "task_id": "uuid",
  "parent_task_id": null,
  "created_at": "ISO8601",
  "updated_at": "ISO8601",
  "phase": "SETUP|REQUIREMENTS|RESEARCH|MAGNITUDE|DECOMPOSE|EXECUTE",
  "branch": "epic/task-description",
  "status": "RUNNING|COMPLETED|FAILED",

  "problem": {
    "description": "User's original problem statement",
    "requirements": ["req1", "req2"],
    "user_approved": true
  },

  "research": {
    "codebase_analysis": "Summary of relevant code",
    "external_research": "Perplexity findings",
    "solution_approach": "High-level approach"
  },

  "magnitude": "SMALL|LARGE",

  "subtasks": [
    {
      "task_id": "uuid",
      "description": "Subtask description",
      "status": "PENDING|RUNNING|COMPLETED|FAILED",
      "state_file": "epic_state_<uuid>.json"
    }
  ],

  "execution": {
    "solution_document": "Detailed solution plan",
    "verification_attempts": 0,
    "max_verification_attempts": 3,
    "commit_hash": null
  },

  "error": {
    "message": null,
    "phase": null,
    "recoverable": null
  }
}
```

**Subtask state files**: Named `epic_state_<task_id>.json`, stored alongside parent state file.

### Module Layout

```
tools/epic/
├── SPEC.md              # This specification
├── epic.py              # Entry point, CLI handling
├── orchestrator.py      # Main orchestration loop
├── phases/
│   ├── __init__.py
│   ├── setup.py         # Phase 0: Git setup
│   ├── requirements.py  # Phase 1: Requirements gathering
│   ├── research.py      # Phase 2: Research
│   ├── magnitude.py     # Phase 3: Magnitude analysis
│   ├── decompose.py     # Phase 4: LARGE decomposition
│   └── execute.py       # Phase 5: SMALL execution
├── claude_client.py     # Claude Code subprocess wrapper
├── state.py             # State load/save/validation
└── prompts.py           # Prompt templates for each phase
```

### Logging and Progress

**Console output**:
```
[epic] Phase 1: Requirements Gathering
[epic]   → Invoking Claude Code...
[epic]   → Awaiting user confirmation
[epic] Phase 2: Research
[epic]   → Analyzing codebase...
[epic]   → Querying Perplexity...
[epic] Phase 3: Magnitude → LARGE
[epic] Phase 4: Decomposing into 3 subtasks
[epic]   [1/3] "Add header parsing" → RUNNING
[epic]   [1/3] "Add header parsing" → COMPLETED
[epic]   [2/3] "Implement validation" → RUNNING
...
```

**Log file**: `epic.log` in project root, appends timestamped entries.

**Progress persistence**: Current phase stored in state file; on restart, epic resumes from last saved phase.

### Subtask Context Inheritance

When decomposing LARGE tasks into subtasks:

1. **Inherited context** (copied to subtask state):
   - Original problem description
   - Parent's research findings
   - Parent's codebase analysis
   - List of sibling subtasks (for awareness)

2. **Subtask-specific**:
   - Subtask description (from parent's decomposition)
   - Own execution state
   - Own verification results

3. **Prompt construction**: Subtask prompt includes:
   ```
   PARENT CONTEXT:
   Original problem: {parent.problem.description}
   Research summary: {parent.research.solution_approach}

   YOUR SUBTASK:
   {subtask.description}

   SIBLING TASKS (for context, not your responsibility):
   {list of other subtasks}
   ```

4. **Session isolation**: Each subtask runs in a fresh Claude Code session (no `-c` flag for subtask invocations).

5. **Branch handling**: Subtasks do not create branches. They commit directly to the root task's branch. Only the root epic creates a branch.

### Error Handling

**Verification failure loop**:
- Max 3 attempts per verification cycle
- Each attempt: fix → rebuild → rerun tests
- After 3 failures: mark task FAILED

**Unrecoverable errors**:
- Claude Code process crashes
- Invalid JSON response
- State file corruption

**Recovery strategy**:
- On restart, load state file and resume from last phase
- If phase was mid-execution, re-run entire phase

**Simplification fallback**:
- If SMALL task fails after max attempts, epic can:
  1. Split into smaller subtasks (promote to LARGE)
  2. Mark as FAILED and report to parent (if subtask)

**Immutable requirements**: Project requirements (build, lint, test) and user-approved requirements from Phase 1 can never be relaxed. Epic must either satisfy all requirements or fail.

### Project Requirements Verification

Phase 5d: epic runs these commands directly (not via Claude Code):
```bash
please build    # Must succeed
please lint     # Must succeed (warnings OK, errors fail)
please test     # Must succeed
```

All three must pass before committing.

### Commit Handling

Phase 5f: epic controls the commit process directly:
1. Ask Claude Code to generate a commit message based on changes
2. Epic runs `git add -A` and `git commit -m "<message>"` directly
3. Claude Code never executes git commit commands

### Post-Completion

After all phases complete successfully:
- Root task: epic exits with success, leaves user on the epic branch
- User is responsible for PR creation and merging (out of scope for epic)

### Dependencies

**Python version**: 3.10+

**Standard library only** (no external packages):
- `subprocess` - Claude Code invocation
- `json` - State and response parsing
- `uuid` - Task ID generation
- `datetime` - Timestamps
- `pathlib` - Path handling
- `re` - Branch name slugification
- `logging` - Log file output
