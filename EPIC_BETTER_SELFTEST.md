# Epic: Better Selftest Infrastructure

## Problem Statement

Epic has unit tests that are fully deterministic, but they cannot test actual agents or TUI because agents are inherently non-deterministic. The current `--selftest` mode is very basic, running only simple queries.

## Goals

1. **Configurable verification**: Make build/lint/test commands configurable
2. **Test infrastructure**: Extend `--selftest` to support running specific tests or test groups
3. **Task-type tests**: Test each task type with actual agents
4. **Orchestration test**: Test full orchestration on a small synthetic project

## Non-Goals

- Replacing deterministic unit tests
- Testing TUI interactions (future work)

---

## Part 1: Configurable Verification Commands

### Problem

Verification commands are hardcoded to `["python", "please.py", "build|lint|test"]` in:
- `tasks/implementation.py:513-515, 765-771`
- `tasks/verify.py:267-269`

This complicates testing and prevents using epic on projects with different build systems.

### Proposed Design

**Verification and VerificationConfig dataclasses:**

```python
@dataclass
class Verification:
    """A single verification step."""
    name: str              # e.g., "Build", "Lint", "Test"
    command: list[str]     # e.g., ["python", "please.py", "build"]
    timeout: int           # Timeout in seconds

@dataclass
class VerificationConfig:
    """Configuration for project verification."""
    steps: list[Verification]

    def get(self, name: str) -> Verification | None:
        """Get verification step by name."""
        for step in self.steps:
            if step.name == name:
                return step
        return None
```

No default configuration in the class. The fds2-specific config is set up during epic's real context initialization:

```python
# In epic.py during context setup
verification = VerificationConfig(steps=[
    Verification("Build", ["python", "please.py", "build"], timeout=300),
    Verification("Lint", ["python", "please.py", "lint"], timeout=300),
    Verification("Test", ["python", "please.py", "test"], timeout=600),
])
context = AgentContext(config_factory, document_store, verification)
```

**Passing to tasks:**

Add to `AgentContext` (already bundles cross-cutting concerns):
```python
@dataclass
class AgentContext:
    config_factory: AgentConfigFactory
    document_store: DocumentStore
    verification: VerificationConfig
```

**Usage in tasks:**

```python
# In ImplementationTask/VerifyTask
def _run_verifications(self) -> list[VerificationResult]:
    results = []
    for step in self.context.verification.steps:
        result = await self._run_command(step.command, timeout=step.timeout)
        results.append(VerificationResult(step.name, result))
    return results
```

**Command filter update:**

The command filter in `agent/command_filter.py` blocks agents from running verification commands directly. With configurable commands, it derives the rejection set from config:

```python
def _get_rejected_commands(context: AgentContext) -> set[tuple[str, ...]]:
    """Build rejection set from verification config."""
    return {tuple(step.command) for step in context.verification.steps}
```

### Benefits for Testing

With `VerificationConfig`, selftest setup becomes:

```python
# For task tests that don't need real verification
context = AgentContext(
    config_factory=factory,
    document_store=store,
    verification=VerificationConfig(steps=[]),  # No verification steps
)

# For orchestration test with Python project
context = AgentContext(
    config_factory=factory,
    document_store=store,
    verification=VerificationConfig(steps=[
        Verification("Lint", ["ruff", "check", "src/"], timeout=60),
        Verification("Test", ["pytest", "tests/", "-q"], timeout=120),
    ]),
)
```

### Implementation Tasks

- [ ] Create `Verification` and `VerificationConfig` dataclasses
- [ ] Add `verification` field to `AgentContext` (required, no default)
- [ ] Update `ImplementationTask` to iterate over config steps instead of hardcoded commands
- [ ] Update `VerifyTask` to iterate over config steps instead of hardcoded commands
- [ ] Update command filter to derive rejection set from config
- [ ] Update prompts that mention "please build" to be dynamic or generic
- [ ] Set up fds2-specific verification in epic.py context initialization

---

## Part 2: Selftest Infrastructure

### Current State

**Location**: `tools/epic/self_test.py`, invoked via `epic.py` when `--selftest` flag is set.

**Existing tests** (6 total):
1. Query tests (3): Test structured output parsing for haiku, sonnet, opus
2. Conversational tests (2): Test greeting and followup scenarios (sonnet only)
3. DocumentStore tests (2): Test bootstrap and query operations

**Characteristics**:
- All tests run unconditionally (no filtering)
- Uses real Claude API calls (requires valid API key)
- Async execution with timing measurements
- Logs PASS/FAIL per test with elapsed time
- No early exit on failure (all tests run)

### Proposed Design

**CLI interface:**
```
epic --selftest                    # Run all selftests
epic --selftest task               # Run test group "task"
epic --selftest task.research      # Run specific test
epic --selftest --list             # List available tests/groups
```

**Test registry:**

```python
@dataclass
class SelftestDef:
    name: str                      # e.g., "task.research"
    group: str                     # e.g., "task"
    fn: Callable[[AgentContext], Awaitable[bool]]
    description: str

SELFTEST_REGISTRY: list[SelftestDef] = []

def selftest(name: str, group: str, description: str):
    """Decorator to register a selftest."""
    def decorator(fn):
        SELFTEST_REGISTRY.append(SelftestDef(name, group, fn, description))
        return fn
    return decorator
```

**Usage:**
```python
@selftest("task.research", "task", "Research task with minimal project")
async def test_research_task(context: AgentContext) -> bool:
    ...
```

**Test groups:**
- `query` - Existing query/structured output tests
- `conversation` - Existing conversational tests
- `docstore` - Existing DocumentStore tests
- `task` - New task-type tests (research, design, implementation, verify, plan)
- `orchestration` - New end-to-end orchestration test

**Filtering logic:**
```python
def filter_tests(pattern: str | None) -> list[SelftestDef]:
    if pattern is None:
        return SELFTEST_REGISTRY
    # Exact match on name
    if any(t.name == pattern for t in SELFTEST_REGISTRY):
        return [t for t in SELFTEST_REGISTRY if t.name == pattern]
    # Group match
    return [t for t in SELFTEST_REGISTRY if t.group == pattern]
```

### Implementation Tasks

- [ ] Create `SelftestDef` dataclass and `SELFTEST_REGISTRY`
- [ ] Create `@selftest` decorator
- [ ] Refactor existing tests to use decorator
- [ ] Add `--selftest` argument parsing for filter pattern
- [ ] Implement `--list` output
- [ ] Update help text

---

## Part 3: Task-Type Tests

### Design Principles

1. **Task isolation**: Each task type tested independently
2. **Minimal real environment**: Create actual project structure, use real agents, no mocking of task internals
3. **Structural assertions**: Validate that expected outputs exist and have correct structure

### Common Test Infrastructure

All task tests share a common setup pattern:

```python
async def create_test_environment(tmp_path: Path) -> tuple[Path, EpicState, AgentContext, EventEmitter]:
    """Create minimal environment for task testing."""
    project_root = tmp_path

    # Git repo
    await async_run_command("git init", cwd=project_root)
    await async_run_command("git config user.email test@test.com", cwd=project_root)
    await async_run_command("git config user.name Test", cwd=project_root)

    # Epic structure
    docs_dir = project_root / ".epic" / "docs"
    docs_dir.mkdir(parents=True)
    (project_root / ".epic" / "local").mkdir()

    # Minimal requirements
    (docs_dir / "REQUIREMENTS.md").write_text("# Requirements\n\nTest requirement.")

    # Initial commit
    await async_run_command("git add -A", cwd=project_root)
    await async_run_command("git commit -m Initial", cwd=project_root)

    # Create context with empty verification (no build/lint/test steps)
    config_factory = AgentConfigFactory(...)
    document_store = DocumentStore(project_root)
    verification = VerificationConfig(steps=[])
    context = AgentContext(config_factory, document_store, verification)
    emitter = LoggingEmitter()  # Or silent emitter for less noise

    return project_root, state, context, emitter
```

### Task Tests

#### test: task.research

**Purpose**: Verify RESEARCH task can execute discovery loop and record findings.

**Setup**:
- Minimal project with REQUIREMENTS.md containing a simple research question
- Task with `discovery_scope` set to a narrow topic

**Execution**:
```python
task = Task(
    id="research-1", type=TaskType.RESEARCH,
    name="test-research",
    description="Research how to add two numbers",
    discovery_scope="Adding integers in Python",
    ...
)
research_task = ResearchTask(state, task, project_root, context, emitter)
result = await research_task.execute()
```

**Assertions**:
- `result.success == True`
- `result.status == TaskStatus.COMPLETED`
- FINDINGS.md exists in DocumentStore
- FINDINGS.md contains at least one section with content

---

#### test: task.design

**Purpose**: Verify DESIGN task can synthesize approach from context.

**Setup**:
- REQUIREMENTS.md with clear problem statement
- Pre-populated FINDINGS.md with research context (simulate prior RESEARCH task output)

**Execution**:
```python
# Pre-populate findings
writer = DocumentStoreWriter(document_store, "setup")
await writer.record(
    content="## Findings\n\nPython supports arithmetic operators.",
    context="Research findings"
)

task = Task(
    id="design-1", type=TaskType.DESIGN,
    name="test-design",
    description="Design the addition function",
    ...
)
design_task = DesignTask(state, task, project_root, context, emitter)
result = await design_task.execute()
```

**Assertions**:
- `result.success == True`
- `result.status == TaskStatus.COMPLETED`
- DocumentStore contains design document with "## Approach" section

---

#### test: task.implementation

**Purpose**: Verify IMPLEMENTATION task can make code changes and commit.

**Setup**:
- Minimal project with a source file
- Task description requesting a simple change
- VerificationConfig with steps that always pass

**Project structure**:
```
project_root/
├── src/
│   └── main.py           # Empty or minimal Python file
```

**Execution**:
```python
task = Task(
    id="impl-1", type=TaskType.IMPLEMENTATION,
    name="test-impl",
    description="Add a comment at the top of main.py",
    verification_criteria=["main.py contains a comment"],
    complexity={"max_lines_modified": 5, "max_lines_added": 5, "max_lines_deleted": 0},
    ...
)
impl_task = ImplementationTask(state, task, project_root, context, emitter)
result = await impl_task.execute()
```

**Assertions**:
- `result.success == True`
- `result.status == TaskStatus.COMPLETED`
- Git log shows new commit
- main.py was modified

---

#### test: task.verify

**Purpose**: Verify VERIFY task can run configured verification steps and check criteria.

**Setup**:
- Minimal project
- VerificationConfig with a simple passing command (e.g., `["python", "-c", "exit(0)"]`)

**Execution**:
```python
task = Task(
    id="verify-1", type=TaskType.VERIFY,
    name="test-verify",
    description="Verify project is valid",
    verification_criteria=["Verification passes"],
    ...
)
verify_task = VerifyTask(state, task, project_root, context, emitter)
result = await verify_task.execute()
```

**Assertions**:
- `result.success == True`
- `result.status == TaskStatus.COMPLETED`
- DocumentStore contains verification report

---

#### test: task.plan

**Purpose**: Verify PLAN task can generate valid task tree.

**Setup**:
- REQUIREMENTS.md with simple epic description
- Initial task tree with root GROUP and single PLAN task

**Execution**:
```python
root = Task(id="root", type=TaskType.GROUP, name="root", children=["plan-1", "final-verify"], ...)
plan = Task(id="plan-1", type=TaskType.PLAN, name="initial-plan", parent_id="root", ...)
final = Task(id="final-verify", type=TaskType.VERIFY, name="final-verification", parent_id="root", ...)

state = EpicState(tasks={"root": root, "plan-1": plan, "final-verify": final}, root_task_id="root", ...)

plan_task = PlanTask(state, plan, project_root, context, emitter)
result = await plan_task.execute()
```

**Assertions**:
- `result.success == True`
- `result.status == TaskStatus.COMPLETED`
- `state.tasks` contains new tasks (at least one non-GROUP, non-PLAN task)
- Final verification task still exists and is last child of root

---

## Part 4: Orchestration Test

### test: orchestration.simple

**Purpose**: Verify full orchestration flow from initial plan to completion.

**Synthetic Project**:

```
selftest_project/
├── .epic/
│   └── docs/
│       └── REQUIREMENTS.md
├── src/
│   └── calc.py           # Empty or minimal Python file
├── tests/
│   └── test_calc.py      # Minimal pytest file
```

**REQUIREMENTS.md content**:
```markdown
# Requirements

Add a function `add(a: int, b: int) -> int` to calc.py that returns the sum of two integers.

## Success Criteria
- Function exists in calc.py
- Tests pass
```

**Why Python**:
- No compilation step (faster iteration)
- Simpler toolchain (ruff for lint, pytest for test)
- Lower agent cost/time than C++

**VerificationConfig**:
```python
verification = VerificationConfig(steps=[
    Verification("Lint", ["ruff", "check", "src/"], timeout=60),
    Verification("Test", ["pytest", "tests/", "-q"], timeout=120),
])
```

**Execution**:
```python
orchestrator = Orchestrator(
    project_root=project_root,
    user_input_fn=lambda _: "",  # No user input needed
    user_output_fn=lambda _: None,
    context=context,
    emitter=emitter,
)
await orchestrator.run(requirements_text)
```

**Assertions**:
- Orchestrator completes without exception
- Root task status is COMPLETED
- calc.py contains `def add` (grep check)
- Tests pass (run verification)
- At least one commit was made

**Location**: The synthetic project template lives in `tools/epic/selftest_fixtures/simple_project/`.

---

## Implementation Order

1. **Part 1: Configurable Verification Commands** - Required before task tests can work cleanly
2. **Part 2: Selftest Infrastructure** - Registry, filtering, --list
3. **Part 3: Task-Type Tests** - Common utilities, then VERIFY, RESEARCH, DESIGN, IMPLEMENTATION, PLAN
4. **Part 4: Orchestration Test** - Create fixture project, implement test

---

## Status

**Phase:** Design Complete - Ready for Implementation
