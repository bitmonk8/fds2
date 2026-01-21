# EPIC Better Planning Design

## Motivation

### Problem 1: Visibility Gap

Planning is time-consuming and costly work. In some epics, planning consumes more resources than implementation tasks combined. Yet from the user's perspective, planning is largely invisible:

- Implementation tasks appear in the task tree with status progression
- Planning appears only as log messages and a counter in the overview panel
- Users cannot easily understand what is happening when significant time passes without task tree changes

The plan view shows what needs planning (NEEDS_REPLAN status) and the results of planning (tree modifications), but not the planning work itself.

### Problem 2: Quality Control Asymmetry

Implementation tasks receive thorough verification:
1. Build check
2. Independent Opus review against task requirements
3. Project verification (build/lint/test)

Planning receives minimal verification:
1. Schema validation (structural correctness)
2. Design phase constraint checking
3. Convergence controls (oscillation detection, attempt limits)

There is no independent review of planner reasoning or output quality. If the planner makes a poor decision (incorrect task decomposition, missing dependencies, wrong scope), this is not caught until implementation tasks fail.

This asymmetry is inconsistent: both implementation and planning are complex work using Opus, both can make mistakes, but only implementation has quality gates.

## Current Design

### Replanner as Orchestration Component

The replanner is not a task. It is infrastructure code invoked synchronously by the orchestrator:

```
tools/epic/replanner.py    - Replanner class (lines 85-602)
tools/epic/orchestrator.py - Invocation points (lines 348-366, 392, 466-482)
```

### Trigger Points

1. **After task failure**: Orchestrator calls replanner to reassess and potentially restructure
2. **After task produces findings**: When `NEW_FINDINGS.md` or `NEW_DESIGN.md` created

### Execution Flow

```
Task completes with findings
    ↓
Orchestrator detects trigger condition
    ↓
Replanner invoked synchronously
    ↓
Replanner produces structured JSON output
    ↓
Output validated (schema + constraints)
    ↓
Task tree modified atomically
    ↓
Orchestrator continues with next task
```

### Visualization

| Component | What's Shown |
|-----------|--------------|
| Plan View | NEEDS_REPLAN status icon, tree structure changes after completion |
| Log View | Yellow separator block during execution, attempt tracking |
| Overview | Replan counter |

### Convergence Controls

- `MAX_REPLAN_PER_TASK = 10`
- `MAX_REPLAN_PER_EPIC = 50`
- Oscillation detection (repeated add/remove patterns)

## Proposed New Design

### Planning as a Task Type

Convert planning from an orchestration-layer component into a first-class task type with full lifecycle management.

### New Task Type: PLAN

```
Task Types:
- EXPLORE        (existing)
- DESIGN         (existing)
- IMPLEMENTATION (existing)
- PLAN           (new)
```

### Task Capability Separation

Each task type has restricted capabilities, enforced via agent tool permissions:

| Task Type | Can Explore Codebase | Can Modify Project Files | Can Read Docs/Plans |
|-----------|---------------------|-------------------------|---------------------|
| PLAN | No | No | Yes |
| EXPLORE | Yes | No (except own output) | Yes |
| DESIGN | No | No (except own output) | Yes |
| IMPLEMENTATION | Limited | Yes | Yes |

**Rationale:** PLAN tasks should reason over provided information, not gather it themselves. This separation:
- Makes planning deterministic given the same inputs
- Prevents planning from becoming unbounded exploration
- Clarifies what each task type is responsible for

### PLAN Task Input

**Visibility exception:** PLAN tasks have global visibility across `.epic/`, unlike other task types which only see ancestor documents. This is necessary because PLAN must reason about the entire plan, not just a local subtree.

**Planner receives:**
1. Requirements document (`.epic/REQUIREMENTS.md`)
2. Current task tree (full structure with status)
3. All `FINDINGS.md` and `DESIGN.md` from anywhere in `.epic/`
4. All `NEW_FINDINGS.md` and `NEW_DESIGN.md` from anywhere in `.epic/`
5. Trigger context: which task completed, task type, success/failure status

**On retry after verification failure, planner additionally receives:**
6. The rejected plan output
7. Reviewer's rejection reasons

### PLAN Reviewer Input

The reviewer receives everything the planner receives, plus:
- The proposed plan output

This ensures the reviewer can evaluate the plan against the same information the planner had available.

### Discovery Tasks

Discovery tasks are tasks that ONLY gather or produce information without modifying source code:
- EXPLORE: Gathers information from codebase
- RESEARCH: Gathers information from external sources
- DESIGN: Produces design documents

IMPLEMENTATION tasks may produce information (findings, logs) but they also modify source code, so they are NOT discovery tasks.

### Initial Startup Sequence

1. Hardcoded EXPLORE task gathers information from project based on epic requirements
2. Hardcoded PLAN task follows

### PLAN Task Responsibility for Discovery Sequences

A common pattern is EXPLORE → RESEARCH → DESIGN in sequence. Running PLAN after each would be wasteful. A single PLAN after the sequence can incorporate all discovered information.

**Key insight:** We know at planning time that sequences of discovery tasks will require planning afterward. Rather than having the orchestrator detect and batch these at runtime, PLAN tasks are required to insert PLAN tasks after sequences of discovery tasks they create.

This design choice:
- Makes the planned work visible to users immediately (they see the PLAN task in the tree)
- Simplifies orchestrator logic (no batching detection needed)
- Keeps planning decisions within PLAN tasks where they belong

**PLAN output requirement:** When a PLAN task creates a sequence of consecutive discovery task siblings, it must insert a PLAN task immediately after that sequence.

```
Example: PLAN creates discovery sequence
PLAN output creates:
  EXPLORE (research codebase)
  RESEARCH (check external docs)
  DESIGN (produce design)
  PLAN (after discovery)      ← required by PLAN output rules
  IMPLEMENTATION (first task)
  ...
```

### Orchestrator Auto-Triggered PLAN Tasks

The orchestrator's PLAN triggering is limited to a single case:

**When IMPLEMENTATION task produces NEW_FINDINGS.md:** Orchestrator creates a PLAN task as the next sibling.

This is the only case requiring runtime detection because:
- IMPLEMENTATION tasks don't always produce findings
- The need for replanning depends on what was discovered during implementation

```
Example: Implementation produces findings
IMPLEMENTATION (completes, creates NEW_FINDINGS.md)
PLAN (auto-triggered by orchestrator)  ← inserted at runtime
IMPLEMENTATION (next planned task)
```

### Task Creation Authority

Only two sources can create tasks:
1. PLAN tasks (via their output)
2. Orchestrator (only for IMPLEMENTATION finding triggers)

Users cannot manually insert tasks into the task tree.

### Execution Model

Epic executes tasks sequentially. Only one task (of any type, including PLAN) is RUNNING at a time. This constraint is unchanged by this design.

### Self-Delegation

PLAN tasks can produce child PLAN tasks in their output. This enables:

- Hierarchical planning for large epics
- Division of planning work across multiple focused passes
- Delegation of complex planning decisions to specialized sub-tasks

There is no depth limit on self-delegation. Convergence is enforced through verification criteria (see below).

Child PLAN tasks execute when reached during normal task tree traversal, not immediately upon creation (they may depend on information not yet gathered).

Example: A top-level PLAN task might produce:
- Modifications to the current task tree
- A child PLAN task to reassess the testing strategy
- A child PLAN task to evaluate cross-cutting concerns

### Execution Flow (New)

```
Task completes with findings
    ↓
Orchestrator creates PLAN task (PENDING)
    ↓
PLAN task executed (RUNNING)
    ↓
Planner produces structured output
    ↓
Output verified (schema + constraints + quality review)
    ↓
If verified: task tree modified, PLAN marked COMPLETED
If failed: retry/escalate per standard task patterns
    ↓
Orchestrator continues
```

### Visualization (New)

| Component | Current | Proposed |
|-----------|---------|----------|
| Plan View | No entry | PLAN task node with status icon |
| Task Tree | Hidden work | Visible PLAN tasks in hierarchy |
| Duration | Invisible | Tracked like other tasks |
| Status | N/A | PENDING → RUNNING → COMPLETED/FAILED |

Suggested icon: `[⟳]` or `[P]` for PLAN tasks, distinct color (e.g., cyan or magenta).

**Trigger indication:** PLAN task names include subtle indication of trigger source (e.g., "Plan (after Explore)" or "Plan (failure recovery)").

**NEEDS_REPLAN status removed:** The auto-generated PLAN task provides sufficient visualization; the separate status is no longer needed.

### Verification for PLAN Tasks

PLAN output is verified via independent Opus review before application, matching the implementation task review pattern.

**Failure handling:**

When verification rejects a plan:
1. Reviewer produces a description of the problems found
2. The rejected plan and problem description are fed back to the planner
3. Planner retries with this feedback

Maximum retry attempts: 10. If a PLAN task fails verification 10 times consecutively, the entire epic fails and stops.

**Verification criteria:**

1. **Structural validity**: Schema correct, referenced tasks exist

2. **Constraint compliance**: Design phase completion enforced

3. **Dependency checking**: No circular dependencies, proper ordering

4. **Leaf implementation task atomicity**: Code must be compilable, tests pass, lint succeeds after task completion

5. **Leaf implementation task commit scope**: Each task should be suitable for a single commit (single logical change). Commits should be relatively small, constitute progress towards a goal, solve a single problem

6. **Non-leaf task fanout**: Non-leaf tasks should not have excessive direct children. Aim for ~7 children. Reviewer should flag if a task has ~20+ direct subtasks that could be logically grouped

7. **Task naming quality**:
   - Name should describe the objective concisely
   - Should not repeat information from parent task name (parent chain is implicitly part of child's context)
   - Focus on WHAT/WHY, not HOW
   - Reviewer should flag if a better name exists

8. **No enumeration in task names**: Task names should not be numbered or lettered (e.g., "Task 1: Something" or "Phase B3: Something else")

9. **Research/Explore task coverage**: If exploration or research is needed to improve a plan, suitable EXPLORE tasks should exist

10. **Progress requirement**: A PLAN must constitute progress. Reviewer should reject plans that only produce another PLAN task with no other work. Valid progress includes:
    - Information gathering (EXPLORE tasks)
    - Information production (DESIGN tasks)
    - Divide and conquer (PLAN tasks combined with other task types)
    - Implementation (IMPLEMENTATION tasks)

11. **No premature delegation**: If something can reasonably be planned given currently available information, it should be planned now. Reviewer should reject plans that delegate planning without justification

12. **Discovery sequence coverage**: When PLAN output creates a sequence of consecutive discovery task siblings, a PLAN task must immediately follow that sequence. Reviewer should reject plans missing required PLAN tasks after discovery sequences

13. **Specification coverage**: Plan must produce tasks that constitute progress toward the epic's requirements (from the requirements document). Reviewer should reject plans that ignore or omit significant portions of the specification

14. **Soundness**: Plan should be reasonably expected to achieve the requirements. Reviewer should reject plans where the proposed approach is unlikely to succeed given the stated goals and available information

## Requirements

### Functional Requirements

1. **FR-1**: PLAN shall be a distinct task type with full lifecycle (PENDING, RUNNING, COMPLETED, FAILED)
2. **FR-2**: PLAN tasks shall appear in the task tree with dedicated visual indicator
3. **FR-3**: PLAN tasks shall be auto-created at epic startup after initial exploration
4. **FR-4**: PLAN task output shall include a PLAN task after any sequence of consecutive discovery task siblings
5. **FR-5**: Orchestrator shall auto-create a PLAN task when an IMPLEMENTATION task produces NEW_FINDINGS.md
6. **FR-6**: PLAN task output shall include ability to create child PLAN tasks
7. **FR-7**: PLAN task output shall be verified via independent Opus review before application to task tree
8. **FR-8**: PLAN task verification failure shall feed back the rejected plan and problem description to the planner for retry
9. **FR-9**: PLAN task shall fail after 10 consecutive verification failures, causing the entire epic to fail
10. **FR-10**: Orchestrator auto-created PLAN tasks shall be placed as siblings immediately following the triggering IMPLEMENTATION task
11. **FR-11**: NEEDS_REPLAN status shall be removed; PLAN tasks provide sufficient visualization
12. **FR-12**: PLAN task names shall indicate trigger source (e.g., "Plan (after discovery)", "Plan (implementation findings)")
13. **FR-13**: Task capability separation shall be enforced via agent tool permissions per the capability table
14. **FR-14**: Child PLAN tasks created by PLAN output shall execute when reached in normal traversal order, not immediately
15. **FR-15**: Requirements document shall be located at `.epic/REQUIREMENTS.md` (fixed path, not variable)

### Non-Functional Requirements

16. **NFR-1**: PLAN task duration shall be visible to users
17. **NFR-2**: PLAN task cost (model usage) shall be trackable
18. **NFR-3**: Existing convergence controls (oscillation detection) shall be preserved

### Documentation Requirements

19. **DR-1**: `docs/tools/epic/README.md` shall be updated to accurately reflect the new design

### Compatibility

Migration and backwards compatibility with existing epic state files are explicitly not concerns. This is a clean-slate redesign.
