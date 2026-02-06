# Managed Document Collection — Design Document

- **Origin**: [EPIC_SESSION_ANALYSIS4.md](EPIC_SESSION_ANALYSIS4.md), issue N4
- **Status**: Proposed

## Problem: Per-Task Documents Cause Systematic Information Loss

The epic system stores documents (FINDINGS.md, DESIGN.md) per-task under `.epic/{task_hierarchy}/`. This architecture has seven identified information loss points that cause the planner to repeat failed approaches and implementation tasks to miss prior research and design decisions.

### The Core Failure

Each task gets its own document directory based on its position in the task tree. Visibility rules limit what documents a task can see: its own, its ancestors', and its preceding siblings'. This creates structural blind spots:

1. **Cross-lineage invisibility.** When a task fails and replanning creates a new PLAN lineage, tasks in the new lineage cannot see documents from the old lineage. They are in different branches — not ancestors, not siblings. A circular dependency diagnosed by `impl-auth` is invisible to `impl-auth-v2` under `plan-recovery`.

2. **Research/Design invisible to implementation.** Root-level RESEARCH and DESIGN tasks are uncle/aunt nodes to implementation tasks nested under PLAN/GROUP nodes. `get_visible_documents()` does not traverse uncle/aunt relationships (`state.py:339-364`). Phase 5B integration (`base.py:213-291`) fails silently when the parent is a GROUP (no FINDINGS.md to integrate into).

3. **Fragmented planner view.** PLAN tasks see all documents via `get_global_documents()` (`plan.py:990-996`), but receives them as scattered `findings_{task_id}` / `design_{task_id}` entries — no chronological ordering, no topic grouping. Relevant findings are diluted among irrelevant ones.

4. **Integration is best-effort and one-hop.** Phase 5B child-to-parent integration depends on Haiku correctly identifying insertion points in the parent's FINDINGS.md. It covers immediate parent only, never propagates further, and silently exits when the parent has no document.

5. **Design discontinuity.** A new DESIGN task under a new PLAN lineage starts blank. Prior design decisions exist somewhere in `.epic/` but are not automatically available.

6. **Cross-lineage retry blindness.** `prior_failures` collection (`plan.py:1038-1053`) only finds failed siblings (same parent, same type). Failures from a different PLAN lineage are invisible.

7. **Ancestor visibility is dead code.** In typical trees, all ancestors of implementation tasks are GROUP or PLAN nodes — neither produces documents. The ancestor visibility path exists in code but returns nothing.

### Observed Impact

The MAX_PAGESIZE macro-to-constexpr conversion was attempted 4 times. Task `89d8f346` diagnosed a circular dependency between `internal.h` and `page.h` and recorded it in FINDINGS. The planner created a new PLAN lineage with a fresh implementation task — which had no access to the prior findings and repeated the same approach. The planner attributed all failures to "transient infrastructure errors" despite the circular dependency diagnosis existing in the document collection.

S5/S6 (prior_failures injection, Haiku-summarized changelogs) partially mitigate this for sibling retries but do not address cross-lineage retries, structural visibility gaps, or document fragmentation.

---

## S4: Managed Document Collection

Replace the entire per-task document system (per-task FINDINGS.md, per-task DESIGN.md, and the static REQUIREMENTS.md) with a managed, evolving document collection at the epic root. The existing system is fundamentally broken (seven identified information loss points, dead-code visibility paths, silently failing integration). S4 replaces it with a design that treats project knowledge as a first-class, structured, growing artifact managed by an autonomous Haiku librarian.

### Design Principles

1. **Autonomous librarian.** Callers give the DocumentStore information or ask it questions. A Haiku agent manages the entire document collection — placement, structure, creation, merging, restructuring. Callers never specify *where* information goes. META.md guides all Haiku decisions.

2. **Start minimal, grow organically.** The initial document set is small (PROJECT.md, REQUIREMENTS.md, CHANGELOG.md). Documents are created, split, merged, and removed by Haiku as the project's complexity demands.

3. **Current state vs. history.** Documents describe current reality. Historical information (what was tried, what changed, what was superseded) lives in the append-only CHANGELOG.md. Agents reading documents get current state without wading through obsolete history.

4. **All writes are gated.** No task agent writes directly to document files. The DocumentStore module provides the sole API for all modifications. Task agents are blocked from using Edit/Write tools on `.epic/` via `can_use_tool` enforcement.

5. **Intent-based API.** The API does not expose document-level or section-level operations. Callers provide content + context; Haiku decides which documents to create, update, or restructure. The API surface is minimal: `record()` and `query()`.

6. **Haiku-extracted context per task.** The `query()` function replaces the entire `get_visible_documents()` / `get_global_documents()` system. Haiku reads the document collection and returns only the information relevant to the caller's context.

### Architecture

#### The Haiku Librarian Model

The DocumentStore is implemented as a Python module (`document_store.py`) that exposes two core functions. Each function internally launches a Haiku agent query to perform the work.

**For mutations (`record()`):**
1. Python receives `record(content, context, task_id)` call
2. Python assembles a Haiku system prompt containing: META.md (guidance), list of current documents, document storage location
3. Haiku receives Read+Write tools scoped to the document directory
4. Haiku reads relevant documents, decides where the information belongs, writes modifications — potentially touching multiple documents, creating new ones, or restructuring existing ones
5. After Haiku completes, a separate Haiku query describes what changed (for changelog)
6. Python programmatically appends the changelog entry to CHANGELOG.md

**For queries (`query()`):**
1. Python receives `query(context)` call
2. Python assembles a Haiku system prompt containing: META.md (guidance), list of current documents, document storage location
3. Haiku receives Read tools (no Write) scoped to the document directory
4. Haiku reads PROJECT.md to orient, reads relevant documents, returns a filtered extract with source annotations
5. Python returns the extract to the caller

#### API Surface

The implementation uses a Reader/Writer pattern that enforces access control at the type level. This provides compile-time guarantees about what operations are permitted.

```python
class DocumentStore:
    """Managed document collection with autonomous Haiku librarian.

    Base class providing bootstrap and internal infrastructure.
    Access for reading/writing is via DocumentStoreReader/DocumentStoreWriter.
    """

    def __init__(self, project_root: Path, config_factory: AgentConfigFactory, meta_md: str | None = None):
        """Initialize the document store.

        Args:
            project_root: Path to the project root directory.
            config_factory: Factory for creating agent configs.
            meta_md: Optional override for META.md content (for testing).

        Note: Takes config_factory instead of AgentContext to avoid circular
        dependency (DocumentStore is passed to AgentContext, so it cannot
        receive one at construction). AgentContext is created lazily via
        _get_context() when needed for internal queries.
        """
        ...

    async def bootstrap(self, requirements: str) -> None:
        """Initialize the document collection for a new epic.

        Creates PROJECT.md (Haiku-generated from requirements, guided by META.md),
        REQUIREMENTS.md (from input), and CHANGELOG.md (empty).
        """


class DocumentStoreReader:
    """Read-only access to the document collection.

    Provides query() and list_documents() methods.
    Create by passing a DocumentStore:
        reader = DocumentStoreReader(store)
    """

    def __init__(self, store: DocumentStore) -> None:
        ...

    async def query(self, context: str) -> str:
        """Extract information relevant to the given context.

        Haiku reads the document collection and returns a filtered extract
        with source annotations.

        Args:
            context: What the caller needs to know about (task description,
                     planning context, etc.)
        Returns:
            Filtered extract with source annotations, e.g.:
            "[from DESIGN.md > Authentication] Using JWT tokens with RS256 signing."
        """

    def list_documents(self) -> list[str]:
        """List all documents in the collection. Pure file system read, no Haiku."""


class DocumentStoreWriter(DocumentStoreReader):
    """Read+write access to the document collection.

    Provides query(), list_documents(), record(), and maintain() methods.
    Requires a task_id for changelog attribution.

    Create by passing a DocumentStore and task_id:
        writer = DocumentStoreWriter(store, task_id)
    """

    def __init__(self, store: DocumentStore, task_id: str) -> None:
        ...

    async def record(self, content: str, context: str) -> None:
        """Record information into the document collection.

        Haiku decides which documents to create, update, or restructure.
        Changelog is appended automatically after mutation using self.task_id.

        Args:
            content: The information to record.
            context: Why this information is being recorded (task description,
                     failure details, design decision rationale, etc.)
        """

    async def maintain(self) -> None:
        """Run heavy restructuring pass on the document collection.

        Called by the orchestrator after PLAN tasks complete. Haiku reviews
        the entire collection and may split, merge, remove, or reorganize
        documents. Changes are logged to CHANGELOG.md using self.task_id.
        """


# Type alias for parameters accepting either reader or writer
DocumentScope = DocumentStoreReader | DocumentStoreWriter
```

The API is deliberately minimal. `record()` is the only content write operation. `maintain()` handles structural upkeep. There is no `create_document()`, `update_section()`, `remove_document()` — Haiku handles all document lifecycle decisions autonomously. `maintain()` is not exposed as an agent tool; it is called by the orchestrator only.

**Benefits of the Reader/Writer pattern:**
- Type-level enforcement: Read-only contexts cannot accidentally call `record()`
- Task ID binding: The writer is bound to a task_id at construction, eliminating per-call task_id parameters
- MCP tool exposure: `create_document_tool_server(scope)` exposes only `search_project_information` for readers, both `search_project_information` and `record_project_information` for writers

#### Dual Exposure: Python + Agent Tools

The DocumentStore API is accessible two ways:

**1. Direct Python calls** — for orchestration code (orchestrator.py, task runners):
```python
store = DocumentStore(project_root, config_factory)
writer = DocumentStoreWriter(store, task_id="89d8f346")
await writer.record(
    content="Circular dependency between internal.h and page.h prevents constexpr conversion",
    context="Task impl-constexpr failed: MAX_PAGESIZE macro cannot be converted in-place",
)
```

**2. Custom agent tools** — for task agents (research, design, implementation, verify):

Exposed as custom MCP tools following the existing `_create_submit_tool_server()` pattern in `agent/agent.py:247-269`. Two tools:

- `search_project_information` — calls `DocumentStoreReader.query()`
- `record_project_information` — calls `DocumentStoreWriter.record()`

These tools are added to the agent's tool set via the `doc_scope` parameter on `query()`. Passing a `DocumentStoreReader` adds only the search tool; passing a `DocumentStoreWriter` adds both tools.

#### File Access Enforcement

Task agents are blocked from directly modifying document files via the existing `can_use_tool` callback mechanism (`agent/agent.py:174-188`). Currently this only filters Bash commands; extended to also deny Edit/Write on `.epic/` paths.

Investigation of current agent access patterns (`research.py:359,378,385`, `implementation.py:1072`) reveals:
- Research tasks currently Edit FINDINGS.md directly → replaced by `document_store__record` calls
- Implementation tasks create scripts in `.epic/local/` → must remain allowed
- No agent reads `state.json` → safe to block
- REQUIREMENTS.md content is passed inline to agents, not as a path → safe to block file access

Enforcement rules:

| Path | Read | Edit/Write | Rationale |
|------|------|------------|-----------|
| `.epic/docs/*` | Deny | Deny | Use `document_store__query` / `document_store__record` |
| `.epic/state.json` | Deny | Deny | Python-only, no agent needs it |
| `.epic/local/*` | Allow | Allow | Gitignored scratch space for agent scripts |
| `.epic/*` (other) | Deny | Deny | Default strict |

```python
async def _can_use_tool(tool_name, tool_input, _context):
    if tool_name in ("Edit", "Write", "Read"):
        path = tool_input.get("file_path", "")
        if _is_under_epic_dir(path) and not _is_under_epic_local(path):
            return PermissionResultDeny(
                message="Use document_store__record or document_store__query tools instead."
            )
    # ... existing Bash filtering ...
```

### Document Set

#### Bootstrap Documents (created at epic initialization via `bootstrap()`)

**`PROJECT.md`** — Overview and index. Generated by Haiku from the requirements input, guided by META.md. States the project purpose, gives a short introduction to each other document, serves as the entry point for orientation. Autonomously updated by Haiku whenever the document collection changes.

**`META.md`** — Ships with the epic system (static file, not generated per-project). The brain of the librarian. Describes:
- How the document collection grows over time
- When to create a new document vs. extend an existing one
- When to restructure, split, or merge documents
- Rules for separating current state from historical data
- Conventions for cross-references between documents
- Initial bootstrap structure guidance
- Read-only within a session — part of the epic system, not part of the project.

**`REQUIREMENTS.md`** — Project requirements. Seeded from user input. Now part of the managed collection: requirements can be updated, refined, or marked as satisfied through `record()`, with all changes logged.

**`CHANGELOG.md`** — Append-only log. Every mutation is recorded with timestamp, acting task, and description of changes. Appended programmatically by Python (not by Haiku). Unbounded — grows for the lifetime of the epic. Any agent can read this via `query()`.

#### Documents Added During Execution

Haiku creates documents autonomously when META.md guidance indicates existing documents are insufficient. Examples:

- `DESIGN.md` — Created when the first design decision is recorded
- `FINDINGS.md` — Created when the first discovery or constraint is recorded
- Topic-specific documents — e.g., `API_DESIGN.md`, `MIGRATION_PLAN.md` — when a topic grows large enough to warrant its own document

Haiku also merges or restructures documents when they grow unwieldy, guided by META.md.

### What Gets Removed

1. **Per-task document directories.** The entire `.epic/{task_hierarchy}/FINDINGS.md` and `.epic/{task_hierarchy}/DESIGN.md` system. `state.get_document_path()`, `get_task_document_dir()`, the ancestor-chain path computation.

2. **Phase 5B integration.** `_try_integrate_into_parent()`, `_integrate_findings()` in `base.py:215–293`. No parent-child document propagation needed.

3. **Document visibility rules.** `get_visible_documents()`, `get_global_documents()`, preceding-sibling calculation, ancestor-chain traversal in `documents.py:112-163` and `state.py:339-364`. Replaced by `query()`.

4. **Orchestrator document writes on behalf of tasks.** `orchestrator.py:491-497` (scope-exceeded findings), `orchestrator.py:872-905` (failure findings). Replaced by `store.record()` calls.

5. **Scattered `findings_{task_id}` / `design_{task_id}` planner context.** `plan.py:990-996` and `_build_context`. Replaced by `store.query()` calls.

### How S4 Addresses the Full Problem Surface

**Cross-lineage invisibility (Gap 3, information loss points 2/6):** Eliminated. One document collection. Every task, regardless of lineage, records to and queries from the same documents. Three failed attempts at the same conversion appear as consecutive entries in FINDINGS.md.

**Planner fragmentation (information loss point 3):** Eliminated. The planner calls `query()` and receives coherent, relevant information — not scattered `findings_{task_id}` fragments.

**Root-level research/design invisibility (information loss point 1):** Eliminated. Research findings and design decisions are in the shared collection from the moment they are recorded.

**Integration loss (information loss point 4):** Eliminated. Phase 5B is removed. Tasks call `record()` directly.

**Design discontinuity (information loss point 5):** Eliminated. DESIGN.md is persistent across lineages.

**Dead ancestor visibility (information loss point 7):** Eliminated. The visibility system is removed entirely.

**Error analysis guidance (Gap 2):** META.md includes guidance on how to record findings (error classification, approach categorization). The document structure itself — current state separated from history — makes recurring patterns visible.

### Complexity and Risk

**Complexity:** The DocumentStore module and Haiku integration are structurally simple — each API call is a Haiku query with appropriate system prompt and tools. The largest complexity is META.md: writing guidance that produces good librarian behavior across diverse project types. This is a prompt engineering problem, iterable without code changes.

**Risk — Haiku mutation quality:** Haiku might place information in the wrong document, create unnecessary documents, or corrupt structure. Mitigation: CHANGELOG.md provides an audit trail. The gated API is the single point for adding safeguards (e.g., pre-mutation backups). META.md guidance is the primary quality lever and can be refined based on observed behavior.

**Risk — Haiku extraction quality:** `query()` might miss relevant information. Mitigation: the extraction supplements planner-provided task descriptions (the planner still embeds key context). Agents can also call `query()` with refined context if initial results seem incomplete.

**Risk — document growth:** Mitigated by the autonomous restructuring capability. Haiku can split, merge, and prune documents guided by META.md. CHANGELOG.md is unbounded but append-only and does not affect prompt size (only accessed via explicit `query()` calls).

**Risk — token costs.** Every `record()` and `query()` call is a Haiku invocation. For `record()`, a second Haiku call generates the changelog description. Cost scales with number of calls × document collection size. Mitigation: Haiku is inexpensive per-token; the two-pass approach for large collections (read index first, then targeted documents) bounds input size.

**Risk — `.epic/` enforcement too strict.** Blocking all agent access to `.epic/` may break existing behavior where agents read state.json or other `.epic/` files. Starting strict and relaxing based on observed failures is the approach.

### META.md Draft

Lives at `tools/epic/templates/META.md`. Injected into every Haiku librarian system prompt. Read-only — part of the epic system, not the project.

```markdown
# Document Collection Management Guide

You are the document librarian for an epic task system. You manage a collection
of Markdown documents that represent the current state of project knowledge.
This guide governs all your decisions about document organization, content
placement, and collection maintenance.

## Core Principle

Documents describe CURRENT REALITY. They are not logs, journals, or histories.
When information becomes obsolete — a decision is reversed, a constraint is
resolved, an approach is abandoned — the old information is REMOVED from the
document. All historical changes are captured in CHANGELOG.md (managed
externally, not by you).

## Document Format

### Naming

Documents use UPPERCASE_DESCRIPTIVE names: `FINDINGS.md`, `API_DESIGN.md`,
`MIGRATION_PLAN.md`. No numbering prefixes. No lowercase. No sequencing.

### Structure

Every document uses section-typed structure with standard header:

    # Document Title
    <!-- scope: one-line description of what this document covers -->
    <!-- related: OTHER_DOC.md, ANOTHER_DOC.md -->

Followed by typed sections appropriate to the document's purpose. Common
section types:

    ## Decisions         — Resolved choices with rationale
    ## Constraints       — Hard limits, invariants, non-negotiables
    ## Open Questions    — Unresolved issues requiring future work
    ## Approach          — Current implementation strategy
    ## Findings          — Discovered facts, error patterns, observations
    ## Interfaces        — API surfaces, contracts, protocols

Not every document needs all section types. Use the ones that fit the content.
Sections may have subsections (### level) for grouping related items.

### Cross-References

Use explicit path references: `See DESIGN.md > Authentication` or
`See [Authentication](DESIGN.md#authentication)`. Do not duplicate substantial
content across documents — reference the authoritative location instead.

## Recording Information

When you receive new information via `record()`:

### Relevance Filter

Not all information warrants recording. Record information that a FUTURE task
in this project would need to:
- Avoid repeating failed work
- Make consistent decisions
- Understand constraints or blockers
- Follow established patterns

Do NOT record:
- Raw error logs (summarize the pattern and root cause instead)
- Intermediate build output
- Routine progress updates with no lasting significance
- Information only relevant to the current task's execution

Example: 500 compilation errors from a failed attempt → record a summary:
"Approach X fails due to circular dependency between A.h and B.h. The macro
works because macros expand at point-of-use; constexpr requires evaluation at
declaration point where the dependency is not yet visible."

### Placement

1. Read PROJECT.md to understand what documents exist and their scope.
2. Identify which existing document(s) the information belongs in.
3. Within the target document, identify the appropriate section type.
4. If no existing document covers this topic, consider creating a new one
   (see "When to Create a New Document").
5. Information may belong in multiple documents — e.g., a design decision goes
   in DESIGN.md > Decisions, and a constraint it introduces goes in
   FINDINGS.md > Constraints. Update all relevant locations.

### Updating Existing Content

When new information supersedes existing content:
- REPLACE the old content, do not append "Update:" notes
- The document should read as if it were written today
- CHANGELOG.md captures what changed (handled externally)

## Document Lifecycle

### When to Create a New Document

Two triggers, applied together:

**Size trigger:** If a document exceeds approximately 200 lines, review whether
its largest topic should be split into its own document.

**Coherence trigger:** If the information has no natural home in any existing
document — if adding it would require a section unrelated to the document's
stated scope — create a new document.

Both conditions should be considered. A 50-line document with an off-topic
section warrants a new document. A 300-line document where all sections are
cohesive may be fine.

When creating a new document:
1. Choose an UPPERCASE_DESCRIPTIVE name reflecting the topic
2. Add the standard header with scope and related documents
3. Add appropriate section types for the content
4. Update PROJECT.md to index the new document
5. Update cross-references in other documents if needed

### Light Restructuring (during record())

When adding content to a document that is becoming unwieldy:
- Split an oversized section into subsections
- Reorder sections for better flow
- Tighten prose (remove redundancy, consolidate related items)
- Split the document if the size + coherence triggers indicate it

Do this only when the document would meaningfully benefit. Do not restructure
for cosmetic reasons.

### Heavy Restructuring (during maintain())

Periodic maintenance pass. Operations available:
- Split documents that have grown beyond their scope
- Merge documents that have become too granular
- Remove empty or redundant documents
- Consolidate scattered related content
- Clean up stale cross-references
- Remove information that is no longer current

After any document creation, removal, or scope change: update PROJECT.md.

## Bootstrap

When initializing a new project, create:

**PROJECT.md** — Structured template:

    # Project Name
    <!-- Generated from requirements -->

    ## Purpose
    (derived from requirements — what this project does, in 2-3 sentences)

    ## Status
    Initialized. No work completed yet.

    ## Document Index
    | Document | Scope |
    |----------|-------|
    | REQUIREMENTS.md | Project requirements and acceptance criteria |

    ## Key Decisions
    (none yet)

Extend with sections specific to the requirements if they clearly indicate
distinct subsystems or concerns — but keep it simple. Do not invent structure
that the requirements don't support. The collection will grow organically.

**REQUIREMENTS.md** — The provided requirements, organized under typed sections
(## Goals, ## Constraints, ## Acceptance Criteria, etc.) as appropriate.

**CHANGELOG.md** — Empty file with header only:

    # Changelog
    <!-- Append-only. Managed programmatically. Do not edit manually. -->
```

### Resolved Design Questions

| # | Question | Decision |
|---|----------|----------|
| 1 | META.md content | Drafted above. Lives at `tools/epic/templates/META.md`. |
| 2 | META.md location | Epic system source code (`tools/epic/templates/`), injected at runtime. Not in `.epic/docs/`. |
| 3 | Document naming | Uppercase descriptive (`FINDINGS.md`, `API_DESIGN.md`). No numbering. |
| 4 | Internal structure | Section-typed (Decisions, Constraints, Open Questions, etc.) with standard header. |
| 5 | New doc vs extend | Size threshold (~200 lines) triggers review; topic coherence decides. |
| 6 | Restructuring | Light restructuring inline during `record()` when beneficial. Heavy restructuring via `maintain()` called after PLAN tasks complete. |
| 7 | Current state vs history | Strict separation. Documents are current state only. CHANGELOG.md captures history. |
| 8 | Cross-references | Explicit path references (`See DESIGN.md > Authentication`). |
| 9 | Bootstrap | Structured template extended with requirements-derived sections, kept simple. Haiku generates PROJECT.md. |
| 10 | Content granularity | Haiku judges relevance. Summaries over raw dumps. |

### Per-Query Document Access Mapping

Document access follows two patterns:

**Pattern A — Python injects context:** For queries with `Tools.NONE` or read-only tools where Python assembles the prompt, Python calls `store.query(task_context)` and injects the result. The agent does not receive DocumentStore tools.

**Pattern B — Agent calls tools directly:** For queries where the agent has tools and makes autonomous decisions, the agent receives `record_project_information` and/or `search_project_information` as callable tools.

#### RESEARCH (`research.py`, `discovery_base.py`)

| Query | Line | Pattern | `search` | `record` | Notes |
|-------|------|---------|----------|----------|-------|
| `_initialize()` | 249 | B | — | yes | Creates initial findings template |
| (post-init record) | 257 | Python | — | yes | Python calls `store.record()` with template output (currently `write_document()` at research.py:257) |
| `_generate_questions()` | 303 | A | injected | — | Reads findings to identify gaps |
| `_explore_and_integrate()` | 388 | B | yes | yes | Explores codebase, records findings |
| `_review()` | 484 | A | injected | — | Evaluates findings completeness |
| `_apply_corrections()` | 541 | B | — | yes | Applies corrections from review |
| `_semantic_dedup()` | 591 | A | — | — | Pure reasoning, no docs |
| (post-execute record) | 112 | Python | — | yes | Python calls `store.record()` with formatted discovery output (currently `write_document()` at discovery_base.py:112) |

#### DESIGN (`design.py`, `discovery_base.py`)

| Query | Line | Pattern | `search` | `record` | Notes |
|-------|------|---------|----------|----------|-------|
| `execute()` | 99 | B | yes | yes | Synthesizes findings into design |
| (post-execute record) | 112 | Python | — | yes | Python calls `store.record()` with formatted design output (currently `write_document()` at discovery_base.py:112) |
| `verify()` | 257 | A | injected | — | Verifies design quality |
| `_refine()` | 225 | B | yes | yes | Refines design on feedback |
| (post-refine record) | 236 | Python | — | yes | Python calls `store.record()` with refined design (currently `write_document()` at design.py:236) |

#### PLAN (`plan.py`)

| Query | Line | Pattern | `search` | `record` | Notes |
|-------|------|---------|----------|----------|-------|
| `_invoke_planner()` | 1086 | A | injected | — | Generates task tree |
| (post-plan record) | new | Python | — | yes | Python calls `store.record()` with the resulting plan after `_invoke_planner()` completes |
| `verify()` | 890 | A | injected | — | Verifies plan quality |
| `_check_granularity()` | 973 | A | injected | — | Checks task decomposition |

The post-plan `record()` call is not a query — it is a Python-level call made by the PLAN task runner after the planner produces a plan. The plan (task tree structure, task descriptions, rationale) is recorded into the document collection so that future tasks can see prior planning decisions. This is in addition to the plan being stored in `state.json`. The DocumentStore manages the plan information as project knowledge — the librarian may place it in DESIGN.md, a dedicated PLAN_HISTORY.md, or wherever META.md guidance directs.

#### IMPLEMENTATION (`implementation.py`)

| Query | Line | Pattern | `search` | `record` | Notes |
|-------|------|---------|----------|----------|-------|
| `_filter_context()` | 990 | — | — | — | **Removed.** Replaced entirely by `store.query()` |
| `_analyze()` | 1119 | A | injected | — | Creates implementation plan |
| `_implement()` | 1214 | B | — | yes | Records discoveries during implementation |
| `_triage_reviewers()` | 1297 | A | injected | — | Selects relevant reviewers |
| `_run_reviewer()` | 1329 | A | injected | — | Verifies specific criterion |
| `_fix()` | 1445 | B | yes | — | May need to search for constraints/findings |
| `_commit()` | 1472 | A | injected | — | Generates commit message |
| (post-task record) | 1251 | Python | — | yes | Python calls `store.record()` after task completes (success or failure) with implementation outcome, fix/fail history, and discoveries (currently `write_document()` at implementation.py:1251) |

The post-task `record()` call is made by the implementation task runner after execution completes, regardless of outcome. On success: records what was implemented, any discoveries, and approach taken. On failure: records the fix/fail history (error patterns, attempted fixes, root cause if identified) — this is the information that currently gets lost across lineages. The librarian summarizes and places it appropriately, ensuring the next attempt at the same problem sees what was already tried.

#### VERIFY (`verify.py`)

| Query | Line | Pattern | `search` | `record` | Notes |
|-------|------|---------|----------|----------|-------|
| `_verify_criteria()` | 368 | B | yes | yes | Verifies criteria, records report |
| (post-verify record) | 148 | Python | — | yes | Python calls `store.record()` with verification report (currently `write_document()` at verify.py:148) |

#### ORCHESTRATOR (`orchestrator.py`) — Python-driven records

These are not query phases but orchestrator-level events that record information into the document collection:

| Event | Line | Trigger | Notes |
|-------|------|---------|-------|
| Scope exceeded | 491 | Task produces SCOPE_EXCEEDED discovery | `store.record()` with scope-exceeded details (currently `write_document()` at orchestrator.py:491) |
| Task failure | 872 | Replan triggered after task failure | `store.record()` with failure report, error details, retry history (currently `write_document()` at orchestrator.py:872-905) |

#### BASE (`base.py`) — Removed in S4

| Query | Line | Status | Notes |
|-------|------|--------|-------|
| `_update_findings_documents()` | 196 | **Removed** | Per-task document propagation unnecessary |
| `_integrate_findings()` | 269 | **Removed** | Phase 5B eliminated |

### Implementation Approach

1. **Draft META.md.** The guidance document that shapes Haiku librarian behavior. Ships as a static file. This is the design artifact — iterate on it before writing code.

2. **Build DocumentStore module** (`document_store.py`). The `record()`, `query()`, `bootstrap()`, `list_documents()` API. Internal Haiku query machinery. Programmatic CHANGELOG.md appending.

3. **Build custom tool exposure.** Create MCP tool server for `record_project_information` and `search_project_information`. Add `doc_scope` parameter to `query()`. Wire into `_connect()` to add document tools when scope is provided.

4. **Build `can_use_tool` enforcement.** Extend the existing command filter callback to deny Edit/Write on `.epic/` paths.

5. **Wire bootstrap into epic initialization.** Replace current REQUIREMENTS.md creation with `store.bootstrap(requirements)`.

6. **Replace all write sites.** Orchestrator failure handling → `store.record()`. Task runner document writes → `store.record()`. Phase 5B integration → removed.

7. **Replace all read sites.** `get_visible_context()` → `store.query()`. `get_global_documents()` → `store.query()`. Planner context assembly → `store.query()`.

8. **Remove old system.** Per-task document directories, visibility rules, Phase 5B integration, scattered document writes. Clean removal after all sites are migrated.

---

## Implementation Specification

This section fills in the concrete details needed to implement S4. It covers infrastructure changes, output models, system prompts, integration points, and the MCP tool server.

### Infrastructure Change: Extend `query()` with `can_use_tool`

The `query()` function in `agent/agent.py` currently only sets `can_use_tool` internally when `Tools.EXECUTE` is set (line 121, via `_make_command_filter`). The DocumentStore needs to pass a path-scoping callback to restrict the librarian's file access to `.epic/docs/`.

**Change:** Add two optional parameters to `query()`:

```python
async def query(
    config_factory: "AgentConfigFactory",
    prompt: str,
    *,
    output_model: type[T],
    model: str | None = None,
    permission_mode: str | None = None,
    tools: Tools = Tools.NONE,
    can_use_tool: Callable | None = None,    # NEW — custom tool filter
    block_epic_folder: bool = True,          # NEW — block .epic/ access by default
) -> T:
```

**`block_epic_folder` (default `True`):** When True, `query()` internally creates a tool filter that denies Read/Write/Edit on `.epic/` paths, with a carve-out for `.epic/local/*` (scratch space for agent scripts). This is the common case for all task agents — they should use `record_project_information` / `search_project_information` tools instead of direct file access.

**`can_use_tool`:** Custom tool filter callback. When provided alongside `block_epic_folder=True`, the two filters are composed (both must allow).

DocumentStore passes `block_epic_folder=False` and provides its own `can_use_tool` that scopes access to `.epic/docs/`.

**Composition logic in `query()`:**

```python
# In query(), after create_config():
filters = []

if block_epic_folder:
    # Block Read/Write/Edit/Glob/Grep on .epic/ (except .epic/local/)
    epic_dir = str((config.project_root / ".epic").resolve())
    local_dir = str((config.project_root / ".epic" / "local").resolve())

    async def _epic_dir_filter(
        tool_name: str, tool_input: dict[str, Any], _context: Any
    ) -> PermissionResultAllow | PermissionResultDeny:
        if tool_name not in ("Read", "Write", "Edit", "Glob", "Grep"):
            return PermissionResultAllow()
        path = tool_input.get("file_path", "") or tool_input.get("path", "")
        if not path:
            return PermissionResultAllow()
        resolved = str(Path(path).resolve())
        if resolved.startswith(epic_dir) and not resolved.startswith(local_dir):
            return PermissionResultDeny(
                message="Use record_project_information or search_project_information tools instead."
            )
        return PermissionResultAllow()

    filters.append(_epic_dir_filter)

if can_use_tool:
    filters.append(can_use_tool)

if config.tools & Tools.EXECUTE:
    filters.append(_make_command_filter(config_factory))

effective_filter = _compose_filters(*filters) if filters else None
if effective_filter:
    config = config.with_overrides(can_use_tool=effective_filter)
```

### DocumentStore Module Location and Constructor

**File:** `tools/epic/document_store.py`

**Document directory:** `.epic/docs/` (relative to project root). Created by `bootstrap()`.

```python
from pathlib import Path
from datetime import datetime, timezone

DOCS_DIR = ".epic/docs"
META_MD_PATH = Path(__file__).parent / "templates" / "META.md"

class DocumentStore:
    """Base class providing bootstrap and internal infrastructure."""

    def __init__(
        self,
        project_root: Path,
        config_factory: AgentConfigFactory,
        meta_md: str | None = None,
    ) -> None:
        self._project_root = project_root
        self._config_factory = config_factory
        self._docs_dir = project_root / DOCS_DIR
        self._meta_md = meta_md if meta_md is not None else META_MD_PATH.read_text(encoding="utf-8")
        self._context: AgentContext | None = None

    def _get_context(self) -> AgentContext:
        """Get or create AgentContext for internal queries.

        The context is created lazily with self as the document_store,
        allowing the store to make queries without circular dependency issues.
        """
        if self._context is None:
            from .agent.context import AgentContext

            self._context = AgentContext(
                config_factory=self._config_factory,
                document_store=self,
            )
        return self._context

    @property
    def docs_dir(self) -> Path:
        return self._docs_dir


class DocumentStoreReader:
    """Read-only access. Created from a DocumentStore."""

    def __init__(self, store: DocumentStore) -> None:
        self._store = store


class DocumentStoreWriter(DocumentStoreReader):
    """Read+write access. Task ID bound at construction."""

    def __init__(self, store: DocumentStore, task_id: str) -> None:
        super().__init__(store)
        self.task_id = task_id
```

### Path-Scoping Callback

The DocumentStore creates a `can_use_tool` callback that restricts Read/Write/Edit to `.epic/docs/`:

```python
def _make_docs_tool_filter(self, allow_write: bool) -> Callable:
    docs_dir = str(self._docs_dir.resolve())

    async def _filter(tool_name, tool_input, _context):
        if tool_name in ("Read", "Glob", "Grep"):
            path = tool_input.get("file_path", "") or tool_input.get("path", "")
            # Guard against empty path resolving to cwd
            resolved = str(Path(path).resolve()) if path else ""
            if not resolved.startswith(docs_dir):
                return PermissionResultDeny(
                    message=f"Read access restricted to {DOCS_DIR}/"
                )
            return PermissionResultAllow()

        if tool_name in ("Edit", "Write"):
            if not allow_write:
                return PermissionResultDeny(message="Write access not permitted for this operation.")
            path = tool_input.get("file_path", "")
            # Guard against empty path resolving to cwd
            resolved = str(Path(path).resolve()) if path else ""
            if not resolved.startswith(docs_dir):
                return PermissionResultDeny(
                    message=f"Write access restricted to {DOCS_DIR}/"
                )
            return PermissionResultAllow()

        if tool_name == "Bash":
            return PermissionResultDeny(message="Bash not available to document librarian.")

        return PermissionResultAllow()

    return _filter
```

### Output Models

```python
from pydantic import BaseModel

class MutationResult(BaseModel):
    """Output model for record() Haiku call."""
    documents_modified: list[str]   # filenames touched, e.g. ["FINDINGS.md", "DESIGN.md"]
    summary: str                    # one-line description of what changed

class ChangelogDescription(BaseModel):
    """Output model for changelog generation Haiku call."""
    description: str                # human-readable description for CHANGELOG.md

class QueryResult(BaseModel):
    """Output model for query() Haiku call."""
    extract: str                    # filtered information with source annotations
    sources: list[str]              # document names consulted, e.g. ["DESIGN.md", "FINDINGS.md"]

class BootstrapResult(BaseModel):
    """Output model for bootstrap() Haiku call."""
    project_md_content: str         # generated PROJECT.md content
    requirements_md_content: str    # organized REQUIREMENTS.md content

class MaintenanceResult(BaseModel):
    """Output model for maintain() Haiku call."""
    actions_taken: list[str]        # e.g. ["split FINDINGS.md into FINDINGS.md + API_DESIGN.md"]
    documents_modified: list[str]   # filenames created or modified during maintenance
    summary: str                    # one-line description
```

### System Prompt Templates

Each DocumentStore method assembles a system prompt from three parts: (1) role preamble, (2) META.md content, (3) operation-specific instructions with current document listing.

**Helper to list current documents:**

```python
def _document_listing(self) -> str:
    if not self._docs_dir.exists():
        return "(no documents yet)"
    docs = sorted(self._docs_dir.glob("*.md"))
    lines = []
    for doc in docs:
        # Read first line (title) and scope comment
        content = doc.read_text(encoding="utf-8")
        first_line = content.split("\n", 1)[0] if content else "(empty)"
        lines.append(f"- {doc.name}: {first_line}")
    return "\n".join(lines) or "(no documents yet)"
```

#### record() System Prompt

```
You are a document librarian managing a project knowledge collection.

{META.md content}

## Current Documents

Location: {absolute path to .epic/docs/}

{document listing}

## Your Task

Record the following information into the document collection. Follow the
guidance in the management guide above to decide which document(s) to
create or update.

### Information to Record

{content}

### Context

{context}

### Recording Task ID

{task_id}

After making all modifications, call submit_result with:
- documents_modified: list of filenames you created or modified
- summary: one-line description of what you changed
```

**Tools:** `Tools.READ | Tools.WRITE` with `can_use_tool=self._make_docs_tool_filter(allow_write=True)`
**Model:** `"haiku"`

#### query() System Prompt

```
You are a document librarian managing a project knowledge collection.

{META.md content}

## Current Documents

Location: {absolute path to .epic/docs/}

{document listing}

## Your Task

Extract information relevant to the following context. Read the documents
you think are relevant (start with PROJECT.md for orientation), then return
a filtered extract with source annotations.

### Context

{context}

Format your extract with source annotations like:
[from DESIGN.md > Section] relevant information here.
[from FINDINGS.md > Constraints] other relevant information.

If no relevant information exists, return an empty extract.

After reading and extracting, call submit_result with:
- extract: the filtered information with source annotations
- sources: list of document filenames you consulted
```

**Tools:** `Tools.READ` with `can_use_tool=self._make_docs_tool_filter(allow_write=False)`
**Model:** `"haiku"`

#### bootstrap() System Prompt

```
You are a document librarian initializing a new project knowledge collection.

{META.md content}

## Your Task

Create the initial document set for a new project from the requirements below.

### Requirements

{requirements}

Generate:
1. PROJECT.md — follow the Bootstrap section of the management guide
2. REQUIREMENTS.md — organize the requirements under typed sections

Call submit_result with:
- project_md_content: the full content of PROJECT.md
- requirements_md_content: the full content of REQUIREMENTS.md
```

**Tools:** `Tools.NONE` (bootstrap writes files programmatically from the output model, not via Haiku tools — simpler, deterministic, no tool-scoping needed)
**Model:** `"haiku"`

#### maintain() System Prompt

```
You are a document librarian performing a maintenance pass on the project
knowledge collection.

{META.md content}

## Current Documents

Location: {absolute path to .epic/docs/}

{document listing}

## Your Task

Review the entire document collection and perform any needed restructuring.
Follow the "Heavy Restructuring" section of the management guide.

Read all documents, then make modifications as needed. If the collection is
well-organized and no changes are needed, make no modifications.

After completing your review, call submit_result with:
- actions_taken: list of actions performed (empty list if no changes needed)
- documents_modified: list of filenames you created or modified (empty if none)
- summary: one-line description of maintenance outcome
```

**Tools:** `Tools.READ | Tools.WRITE` with `can_use_tool=self._make_docs_tool_filter(allow_write=True)`
**Model:** `"haiku"`

### CHANGELOG.md Entry Format

Appended programmatically by Python after each `record()` and `maintain()` call. Format:

```
## [{timestamp}] Task {task_id_short}

{description from ChangelogDescription}

Files: {comma-separated list of modified files}
```

Where `timestamp` is ISO 8601 UTC (`2025-01-15T14:30:00Z`) and `task_id_short` is the first 8 characters of the task ID.

```python
def _append_changelog(self, task_id: str, description: str, files: list[str]) -> None:
    changelog = self._docs_dir / "CHANGELOG.md"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = (
        f"\n## [{timestamp}] Task {task_id[:8]}\n\n"
        f"{description}\n\n"
        f"Files: {', '.join(files)}\n"
    )
    with open(changelog, "a", encoding="utf-8") as f:
        f.write(entry)
```

### record() Implementation Flow (DocumentStoreWriter)

```python
class DocumentStoreWriter(DocumentStoreReader):
    def __init__(self, store: DocumentStore, task_id: str) -> None:
        super().__init__(store)
        self.task_id = task_id

    async def record(self, content: str, context: str) -> None:
        from .agent.agent import query as agent_query

        # 1. Haiku mutation pass
        mutation = await agent_query(
            self._store._get_context(),
            self._store._build_record_prompt(content, context, self.task_id),
            output_model=MutationResult,
            model="haiku",
            tools=Tools.READ | Tools.WRITE,
            can_use_tool=self._store._make_docs_tool_filter(allow_write=True),
            block_epic_folder=False,
        )

        # 2. Haiku changelog description pass (only if something changed)
        if mutation.documents_modified or mutation.summary:
            changelog_desc = await agent_query(
                self._store._get_context(),
                (
                    f"Describe this document change in one sentence for a changelog.\n\n"
                    f"Context: {context}\n"
                    f"Documents modified: {', '.join(mutation.documents_modified)}\n"
                    f"Summary: {mutation.summary}"
                ),
                output_model=ChangelogDescription,
                model="haiku",
            )

            # 3. Programmatic changelog append
            self._store._append_changelog(
                self.task_id, changelog_desc.description, mutation.documents_modified
            )
```

### query() Implementation Flow (DocumentStoreReader)

```python
class DocumentStoreReader:
    def __init__(self, store: DocumentStore) -> None:
        self._store = store

    async def query(self, context: str) -> str:
        from .agent.agent import query as agent_query

        docs_dir = self._store._docs_dir
        if not docs_dir.exists() or not any(docs_dir.glob("*.md")):
            return ""

        result = await agent_query(
            self._store._get_context(),
            self._store._build_query_prompt(context),
            output_model=QueryResult,
            model="haiku",
            tools=Tools.READ,
            can_use_tool=self._store._make_docs_tool_filter(allow_write=False),
            block_epic_folder=False,
        )
        return result.extract
```

**Note on naming:** The `query` method name collides with `agent.query`. Internally, import the agent function under an alias. The public API keeps `query` as the method name since it's the natural name for the operation.

### bootstrap() Implementation Flow

```python
async def bootstrap(self, requirements: str) -> None:
    from .agent.agent import query as agent_query

    # Create directory
    self._docs_dir.mkdir(parents=True, exist_ok=True)

    # Haiku generates structured content
    result = await agent_query(
        self._config_factory,
        self._build_bootstrap_prompt(requirements),
        output_model=BootstrapResult,
        model="haiku",
    )

    # Write files programmatically (deterministic, no tool-scoping needed)
    (self._docs_dir / "PROJECT.md").write_text(result.project_md_content, encoding="utf-8")
    (self._docs_dir / "REQUIREMENTS.md").write_text(result.requirements_md_content, encoding="utf-8")
    (self._docs_dir / "CHANGELOG.md").write_text(
        "# Changelog\n<!-- Append-only. Managed programmatically. Do not edit manually. -->\n",
        encoding="utf-8",
    )
```

### maintain() Implementation Flow (DocumentStoreWriter)

```python
class DocumentStoreWriter(DocumentStoreReader):
    async def maintain(self) -> None:
        from .agent.agent import query as agent_query

        result = await agent_query(
            self._store._get_context(),
            self._store._build_maintain_prompt(),
            output_model=MaintenanceResult,
            model="haiku",
            tools=Tools.READ | Tools.WRITE,
            can_use_tool=self._store._make_docs_tool_filter(allow_write=True),
            block_epic_folder=False,
        )

        if result.actions_taken:
            self._store._append_changelog(
                self.task_id,
                f"Maintenance: {result.summary}",
                result.documents_modified,
            )
```

### MCP Tool Server for Agent-Facing Tools

Agent-facing tools use the closure pattern from `_create_submit_tool_server()`. The DocumentScope instance (reader or writer) is captured in the closure.

**File:** Created in `document_store.py`, registered via `doc_scope` parameter.

```python
def create_document_tool_server(scope: DocumentScope) -> Any:
    """Create MCP server exposing document tools to task agents.

    Args:
        scope: DocumentStoreReader (search only) or DocumentStoreWriter (search + record)
    """

    query_schema = {
        "type": "object",
        "properties": {
            "context": {
                "type": "string",
                "description": "What you need to know. Describe your task and what information "
                    "would help you complete it.",
            },
        },
        "required": ["context"],
    }

    @tool("search_project_information", "Search the project knowledge base for information "
          "relevant to your current task.", query_schema)
    async def query_tool(args: dict[str, Any]) -> dict[str, Any]:
        extract = await scope.query(args["context"])
        return {"extract": extract}

    tools_list: list[Any] = [query_tool]

    # Add record tool only for writers
    if isinstance(scope, DocumentStoreWriter):
        record_schema = {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "The information to record. Summarize findings, decisions, "
                        "constraints — not raw logs or build output.",
                },
                "context": {
                    "type": "string",
                    "description": "Why this information is being recorded. Include task description "
                        "and what prompted this recording.",
                },
            },
            "required": ["content", "context"],
        }

        @tool("record_project_information", "Record a finding, decision, or constraint into "
              "the project knowledge base. Information is organized automatically.", record_schema)
        async def record_tool(args: dict[str, Any]) -> dict[str, Any]:
            await scope.record(args["content"], args["context"])
            return {"status": "recorded"}

        tools_list.append(record_tool)

    return create_sdk_mcp_server(
        name="documents",
        version="1.0.0",
        tools=tools_list,
    )
```

**Task ID handling:** The `DocumentStoreWriter` is constructed with a `task_id` at creation time. The `record_tool` handler calls `scope.record()` which uses the bound task ID. No runtime injection needed — task ID is part of the writer's identity.

### Document Access via doc_scope Parameter

Document access is controlled via the `doc_scope` parameter on `query()`, not via a `Tools` flag. This provides clearer access control through the Reader/Writer pattern.

```python
class Tools(IntFlag):
    """Tool access flags for agent queries.

    Document access is controlled via doc_scope parameter on query(), not flags.
    """
    NONE = 0
    READ = 1
    WRITE = 2
    EXECUTE = 4
    WEB = 8

    EXPLORE = READ | EXECUTE | WEB
    MODIFY = READ | WRITE
    ALL = READ | WRITE | EXECUTE | WEB
```

**The `doc_scope` parameter on `query()`:**

```python
async def query(
    context: AgentContext,
    prompt: str,
    *,
    output_model: type[T],
    model: str | None = None,
    tools: Tools = Tools.NONE,
    doc_scope: DocumentScope | None = None,  # Controls document tool access
    # ... other parameters
) -> T:
```

When `doc_scope` is provided:
- `DocumentStoreReader` → adds `search_project_information` tool only
- `DocumentStoreWriter` → adds both `search_project_information` and `record_project_information` tools

**Resolution in `_connect()`:**

Document tools are added during agent connection when `config.doc_scope` is set:

```python
# In _connect(), when building MCP servers:
if config.doc_scope is not None:
    from .document_store import create_document_tool_server
    mcp_servers["documents"] = create_document_tool_server(config.doc_scope)

    # Add tool names to allowed list
    tool_names.append(DOCUMENT_SEARCH_TOOL)
    if isinstance(config.doc_scope, DocumentStoreWriter):
        tool_names.append(DOCUMENT_RECORD_TOOL)
```

**Why doc_scope instead of Tools.DOCUMENTS flag:**
- Type-level enforcement: `DocumentStoreReader` physically cannot call `record()`
- No factory mutation: `DocumentStore` is passed via `AgentContext`, not set on factory
- Clearer access control: The scope type directly indicates read-only vs read-write access

### Integration Points

#### bootstrap() — Epic Initialization

**Current flow** (in the interactive session, before `orchestrator.run()`): REQUIREMENTS.md is written to `.epic/REQUIREMENTS.md` as a plain file. The orchestrator checks for its existence at startup (`orchestrator.py:197-202`).

**New flow:**
1. Interactive session captures requirements text (unchanged).
2. Instead of writing `.epic/REQUIREMENTS.md` directly, call `store.bootstrap(requirements)`.
3. This creates `.epic/docs/PROJECT.md`, `.epic/docs/REQUIREMENTS.md`, `.epic/docs/CHANGELOG.md`.
4. Update `EpicState.requirements_path` to point to `.epic/docs/REQUIREMENTS.md` (or remove the field entirely — the orchestrator can read requirements via `store.query()` instead of direct file access).
5. Update the orchestrator's startup check to verify `.epic/docs/` exists instead of checking for `.epic/REQUIREMENTS.md`.

**Where to create the DocumentStore instance:** In `epic.py::main()` (the CLI entry point), alongside the other singletons (`AgentMetrics`, `AgentEvents`, `AgentConfigFactory`). Pass it to `AgentContext` constructor which bundles it with the `config_factory`.

#### maintain() — After PLAN Task Completion

**Integration point:** `orchestrator.py`, in the main execution loop, after a PLAN task completes successfully. Specifically, after `save_state()` and `_commit_task_state()` but before the loop continues to the next pending task.

```python
# In the orchestrator's main loop, after task success handling:
if task.type == TaskType.PLAN:
    await self._document_store.maintain(task.id)
```

The orchestrator receives the DocumentStore instance via constructor injection (same as `config_factory`, `emitter`, etc.).

#### can_use_tool Enforcement for Task Agents

**Mechanism:** The `block_epic_folder` parameter on `query()` (default `True`). All existing call sites get the blocker automatically without code changes. DocumentStore's internal calls pass `block_epic_folder=False` and provide their own `can_use_tool` that scopes access to `.epic/docs/`.

No changes needed at individual call sites in research.py, implementation.py, design.py, verify.py, or plan.py — the default does the right thing.

### State Schema Changes

1. **`Task.documents_produced`** — Keep the field. It's still useful for tracking whether a task produced knowledge. Set to `True` when the task calls `store.record()` (either directly or via tools).

2. **`EpicState.requirements_path`** — Update to `.epic/docs/REQUIREMENTS.md` or remove entirely. If the orchestrator reads requirements via `store.query("project requirements")` instead of file path, the field is unnecessary. Recommend keeping it for backward compatibility and pointing it at the new location.

3. **Per-task document path computation** — `state.get_document_path()`, `get_task_document_dir()` — these are removed. No per-task document directories exist.

4. **`state.json` size** — No change. Documents are not stored in state.json.

### What the Implementer Does NOT Need to Handle

These are explicitly out of scope for this implementation:

- **Migration of existing epics.** Existing `.epic/` directories with per-task documents are not migrated. New epics use the new system. Old epics continue working with the old code (if needed, gate on a version flag in state.json).
- **Concurrent access.** The orchestrator runs tasks sequentially. No locking needed.
- **Document backup before mutation.** Deferred. Git commit after each task provides implicit backup. Can add explicit pre-mutation snapshots later if Haiku mutation quality is a problem.
- **Token budget management for librarian.** The document collection is expected to stay small (under 50 documents). Haiku's context window (200K tokens) is sufficient. If collections grow larger, add a two-pass approach (read index first, then targeted documents) as a future optimization.
- **Test migration.** `test_documents.py` tests the old visibility system. It should be replaced with tests for `DocumentStore`. The implementer should write new tests, not try to adapt old ones.
