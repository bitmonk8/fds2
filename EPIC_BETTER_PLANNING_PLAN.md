# Implementation Plan: PLAN as First-Class Task Type

Implementation plan for EPIC_BETTER_PLANNING.md, converting the replanner from an orchestration component into a first-class PLAN task type with full lifecycle management.

---

## Task Tree

```
ROOT: Implement PLAN as first-class task type
│
├── Foundation: Type system and schema changes
│   ├── IMPLEMENTATION: Add PLAN to TaskType enum in state.py
│   ├── IMPLEMENTATION: Remove NEEDS_REPLAN from TaskStatus enum
│   ├── IMPLEMENTATION: Bump schema version to 4
│   └── IMPLEMENTATION: Update requirements path to .epic/REQUIREMENTS.md
│
├── Core: PlanTask class and verification
│   ├── DESIGN: Define PlanTask interface with execute/verify methods
│   ├── IMPLEMENTATION: Create tasks/plan.py with PlanTask skeleton extending BaseTask
│   ├── IMPLEMENTATION: Implement PlanTask.execute() calling planner agent
│   ├── IMPLEMENTATION: Implement PlanTask.verify() with rejection feedback loop
│   ├── IMPLEMENTATION: Add 10-retry limit with epic failure on exhaustion
│   └── IMPLEMENTATION: Export PlanTask from tasks/__init__.py
│
├── Document visibility: Global access for PLAN tasks
│   ├── IMPLEMENTATION: Add get_global_documents() to documents.py
│   └── IMPLEMENTATION: Override PlanTask.get_visible_context() for global visibility
│
├── Orchestrator: PLAN task integration
│   ├── IMPLEMENTATION: Add PLAN case to _create_task_instance factory
│   ├── IMPLEMENTATION: Replace replanner invocation with PLAN task auto-trigger on IMPL findings
│   └── IMPLEMENTATION: Update _create_initial_state to include PLAN after startup EXPLORE
│
├── Discovery sequence handling
│   ├── IMPLEMENTATION: Implement discovery sibling detection in PLAN output validation
│   └── IMPLEMENTATION: Add PLAN insertion requirement to PLAN output schema
│
├── Task capability separation
│   └── IMPLEMENTATION: Configure agent tool permissions per task type
│
├── Prompts: Planner and reviewer prompt templates
│   ├── DESIGN: Define PLAN_EXECUTE and PLAN_VERIFY prompt content and structure
│   ├── IMPLEMENTATION: Add PLAN_EXECUTE prompt template to prompts.py
│   └── IMPLEMENTATION: Add PLAN_VERIFY prompt template to prompts.py
│
├── TUI: Visual indicators for PLAN tasks
│   ├── IMPLEMENTATION: Add PLAN icon and styling to PlanPanel in widgets.py
│   ├── IMPLEMENTATION: Add on_plan_task_started event handler to app.py
│   └── IMPLEMENTATION: Update task_type handling in events.py for PLAN
│
└── Cleanup: Convergence and documentation
    ├── IMPLEMENTATION: Preserve oscillation detection logic from replanner
    └── IMPLEMENTATION: Update docs/tools/epic/README.md for new design
```

---

## Detailed Tasks

### 1. Foundation: Type system and schema changes

#### 1.1 Add PLAN to TaskType enum in state.py
- **Verification**: TaskType.PLAN exists, build succeeds, existing tests pass

#### 1.2 Remove NEEDS_REPLAN from TaskStatus enum
- **Verification**: NEEDS_REPLAN not in TaskStatus, no references remain, build succeeds

#### 1.3 Bump schema version to 4
- **Verification**: CURRENT_SCHEMA_VERSION == 4, build succeeds

#### 1.4 Update requirements path to .epic/REQUIREMENTS.md
- **Verification**: REQUIREMENTS_PATH == '.epic/REQUIREMENTS.md', all usages updated, build succeeds

---

### 2. Core: PlanTask class and verification

#### 2.1 DESIGN: Define PlanTask interface with execute/verify methods
- **Verification**: Design specifies execute() signature, verify() with feedback params, retry mechanism

#### 2.2 Create tasks/plan.py with PlanTask skeleton extending BaseTask
- **Verification**: tasks/plan.py exists, PlanTask extends BaseTask, stubs present, build succeeds

#### 2.3 Implement PlanTask.execute() calling planner agent
- **Verification**: execute() invokes planner with context, returns structured output, build succeeds

#### 2.4 Implement PlanTask.verify() with rejection feedback loop
- **Verification**: verify() invokes reviewer, rejected plan passed to retry, feedback text passed to retry, rejection logged, build succeeds

#### 2.5 Add 10-retry limit with epic failure on exhaustion
- **Verification**: retry_count tracked, epic fails at 10, failure reason includes 'verification exhausted', build succeeds

#### 2.6 Export PlanTask from tasks/__init__.py
- **Verification**: PlanTask importable, build succeeds

---

### 3. Document visibility: Global access for PLAN tasks

#### 3.1 Add get_global_documents() to documents.py
- **Verification**: Returns all FINDINGS.md and DESIGN.md from .epic/, returns all NEW_*.md, build succeeds

#### 3.2 Override PlanTask.get_visible_context() for global visibility
- **Verification**: Calls get_global_documents(), returns complete set, build succeeds

---

### 4. Orchestrator: PLAN task integration

#### 4.1 Add PLAN case to _create_task_instance factory
- **Verification**: TaskType.PLAN handled, returns PlanTask, build succeeds

#### 4.2 Replace replanner invocation with PLAN task auto-trigger on IMPL findings
- **Verification**: _replan() removed/deprecated, IMPL findings triggers PLAN sibling, atomic insertion, build succeeds, tests pass

#### 4.3 Update _create_initial_state to include PLAN after startup EXPLORE
- **Verification**: Initial tree: EXPLORE then PLAN, build succeeds

---

### 5. Discovery sequence handling

#### 5.1 Implement discovery sibling detection in PLAN output validation
- **Verification**: Detects consecutive EXPLORE/RESEARCH/DESIGN siblings, fails if PLAN not after sequence, build succeeds

#### 5.2 Add PLAN insertion requirement to PLAN output schema
- **Verification**: Schema documents rule, planner prompt includes requirement, build succeeds

---

### 6. Task capability separation

#### 6.1 Configure agent tool permissions per task type
- **Verification**: PLAN: no codebase tools, EXPLORE: read-only, IMPL: write access, config in task definitions, build succeeds

---

### 7. Prompts: Planner and reviewer prompt templates

#### 7.1 DESIGN: Define PLAN_EXECUTE and PLAN_VERIFY prompt content and structure
- **Verification**: Specifies planner input sections, specifies reviewer criteria, includes retry variation

#### 7.2 Add PLAN_EXECUTE prompt template to prompts.py
- **Verification**: PLAN_EXECUTE constant exists, includes placeholders, build succeeds

#### 7.3 Add PLAN_VERIFY prompt template to prompts.py
- **Verification**: PLAN_VERIFY constant exists, includes 14 criteria, build succeeds

---

### 8. TUI: Visual indicators for PLAN tasks

#### 8.1 Add PLAN icon and styling to PlanPanel in widgets.py
- **Verification**: PLAN has distinct icon, appears in tree, build succeeds

#### 8.2 Add on_plan_task_started event handler to app.py
- **Verification**: Handler updates TUI on PLAN start, status visible, build succeeds

#### 8.3 Update task_type handling in events.py for PLAN
- **Verification**: TaskStarted handles PLAN, TaskCompleted handles PLAN, build succeeds

---

### 9. Cleanup: Convergence and documentation

#### 9.1 Preserve oscillation detection logic from replanner
- **Verification**: Detection on PLAN outputs, MAX_REPLAN_PER_EPIC enforced, build succeeds

#### 9.2 Update docs/tools/epic/README.md for new design
- **Verification**: Describes PLAN as task type, documents verification criteria, documents visibility exception

---

## Requirements Coverage

| REQ | Description | Task |
|-----|-------------|------|
| 1 | PLAN lifecycle | 2.2 Create tasks/plan.py |
| 2 | Visual indicator | 8.1 Add PLAN icon |
| 3 | Auto-create at startup | 4.3 Update _create_initial_state |
| 4 | Discovery sibling PLAN | 5.1, 5.2 Discovery sequence handling |
| 5 | IMPL findings trigger | 4.2 Replace replanner invocation |
| 6 | Child PLAN tasks | Supported by PLAN output schema |
| 7 | Opus verification | 2.4 Implement PlanTask.verify() |
| 8 | Feedback for retry | 2.4 (explicit criteria) |
| 9 | 10-retry limit | 2.5 Add 10-retry limit |
| 10 | Remove NEEDS_REPLAN | 1.2 Remove NEEDS_REPLAN |
| 11 | Tool permissions | 6.1 Configure agent tool permissions |
| 12 | Requirements path | 1.4 Update requirements path |

---

## Critical Files

| File | Changes |
|------|---------|
| `tools/epic/state.py` | Add PLAN to TaskType, remove NEEDS_REPLAN, bump schema |
| `tools/epic/tasks/plan.py` | New file: PlanTask class |
| `tools/epic/tasks/__init__.py` | Export PlanTask |
| `tools/epic/orchestrator.py` | Task factory, auto-trigger, initial state |
| `tools/epic/documents.py` | get_global_documents() |
| `tools/epic/prompts.py` | PLAN_EXECUTE, PLAN_VERIFY |
| `tools/epic/tui/widgets.py` | PLAN icon |
| `tools/epic/tui/app.py` | PLAN event handler |
| `tools/epic/tui/events.py` | PLAN type handling |
| `docs/tools/epic/README.md` | Documentation update |

---

## Execution Order

1. **Foundation** - Type system changes (no dependencies)
2. **Core** - PlanTask implementation (depends on Foundation)
3. **Document visibility** - Can parallel with Core after Foundation
4. **Orchestrator** - Integration (depends on Core)
5. **Discovery sequence** - Validation logic (depends on Core)
6. **Task capability** - Permissions (depends on Core)
7. **Prompts** - Templates (can parallel with Orchestrator)
8. **TUI** - Visualization (depends on Foundation, can parallel with Core)
9. **Cleanup** - Final convergence and docs (depends on all prior)
