"""Research Service: answers information needs via DocumentStore + exploration.

Checks the DocumentStore for existing knowledge, identifies gaps, and fills
them via codebase exploration or web search. Used by ResearchTask and (future)
ProblemSolverTask.

Workflow per query:
1. Query DocumentStore for existing knowledge
2. Identify gaps (Haiku)
3. If sufficient → synthesize answer from existing knowledge
4. Fill gaps via project exploration or web search (Haiku)
5. Synthesize answer from pre-existing knowledge + explorer findings (no-tools Haiku)
6. Return ResearchResult
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import IntFlag, auto
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny
from pydantic import BaseModel, Field

from ..agent import AgentPool, PermissionResultAllowModified, Tools, build_ready_config
from ..agent import query as agent_query
from ..agent.agent import _compose_filters
from ..agent.system_prompts import explorer_system_prompt
from ..document_store import DocumentStoreReader, DocumentStoreWriter

if TYPE_CHECKING:
    from ..agent.config import AgentConfig
    from ..agent.context import AgentContext
    from ..event_emitter import EventEmitter

# --- Constants ---

INFO_NEED_SUMMARY_LEN = 60  # Truncate info need summaries in activity updates


# --- Scope flags ---


class ResearchScope(IntFlag):
    """Where the research service should look for information."""

    PROJECT = auto()
    WEB = auto()
    BOTH = PROJECT | WEB


# --- Schemas (service-internal) ---


class DocumentMatch(BaseModel):
    """Result of querying document store for a single info need."""

    info_need: str = Field(description="The information need being evaluated")
    found: bool = Field(description="Whether any relevant information was found")
    completeness: Literal["complete", "partial", "none"] = Field(
        description="How completely the document store answers this need"
    )
    content: str | None = Field(default=None, description="Relevant content if found")
    missing_aspects: list[str] = Field(
        default_factory=list,
        description="What specific aspects are still missing (for partial matches)",
    )


class DocumentStoreQueryResult(BaseModel):
    """Output of querying document store for all info needs."""

    matches: list[DocumentMatch] = Field(default_factory=list)


class GapAnalysisResult(BaseModel):
    """Output of gap analysis step."""

    gaps: list[str] = Field(
        default_factory=list,
        description="Specific information gaps that need to be filled",
    )
    sufficient: bool = Field(
        description="Whether the gathered information is sufficient for the downstream task"
    )


class GapGroup(BaseModel):
    """A cluster of gaps likely answerable from the same source material."""

    label: str = Field(description="Short description of the shared source area")
    gaps: list[str] = Field(description="Gaps belonging to this group")
    suggested_entry: str = Field(
        description="Where to start exploring (e.g. 'src/error_handler.py')"
    )


class SourceTagList(BaseModel):
    """Per-gap source area tags for mechanical grouping."""

    tags: list[str] = Field(
        description="For each gap (by index), the module or directory to explore"
    )


class FilteredGapGroup(BaseModel):
    """A gap group after filtering against current document store findings."""

    label: str = Field(description="Group label")
    gaps: list[str] = Field(description="Gaps NOT yet answered by existing findings")
    dropped: list[str] = Field(
        default_factory=list,
        description="Gaps already answered by findings recorded so far",
    )
    reason: str = Field(
        default="",
        description="Why each dropped gap is considered covered by existing findings",
    )


class GapFilterResult(BaseModel):
    """Output of inter-group gap filtering step."""

    filtered_groups: list[FilteredGapGroup] = Field(
        default_factory=list,
        description="Remaining groups with answered gaps removed",
    )


class Finding(BaseModel):
    """A single finding from exploration."""

    content: str = Field(description="The information discovered")
    context: str = Field(description="Which gap or topic this finding addresses")


class ExplorationResult(BaseModel):
    """Findings from exploration, returned for Python-side batch recording."""

    findings: list[Finding] = Field(default_factory=list, description="Structured findings")
    summary: str = Field(default="", description="Brief description of what was found")


class _SynthesisResult(BaseModel):
    """Output of the no-tools final synthesis step."""

    answer: str = Field(description="Synthesized answer to the research question")


# --- Tool flags ---

_PROJECT_EXPLORATION_TOOLS = Tools.READ | Tools.TASK  # Codebase exploration (no Bash)
_WEB_SEARCH_TOOLS = Tools.WEB  # Web search only

# Filter result union (re-exported from agent for type annotations)
_FilterResult = PermissionResultAllow | PermissionResultDeny | PermissionResultAllowModified


def _build_project_scope_filter(
    project_root: Path,
    emitter: EventEmitter | None = None,
) -> Any:
    """Build a PreToolUse filter that enforces project-scoped file access.

    All file-access tool paths (Read, Write, Edit, Grep, Glob) must resolve
    to within the project root:

    - Empty/absent path: resolved to project_root.
    - Non-absolute path: resolved as project_root / path (leading slashes
      stripped to avoid pathlib root-replacement on Windows).
    - Absolute path within project: allowed.
    - Absolute path outside project: denied.

    Must run as the **first** filter in a composed chain so downstream
    filters see already-resolved absolute paths.
    """
    root_resolved = project_root.resolve()
    root_str = str(root_resolved)

    _FILE_TOOLS = frozenset(("Read", "Write", "Edit", "Grep", "Glob"))

    async def _filter(tool_name: str, tool_input: dict[str, Any], _context: Any) -> _FilterResult:
        if tool_name not in _FILE_TOOLS:
            return PermissionResultAllow()

        # Determine which key holds the path (Read/Write/Edit use file_path;
        # Grep/Glob use path).
        path_key = "file_path" if "file_path" in tool_input else "path"
        raw_path = tool_input.get(path_key, "")

        if not raw_path:
            # Empty path — resolve to project root.
            updated = {**tool_input, path_key: root_str}
            if emitter:
                emitter.log_message("debug", f"scope_filter: empty path → {root_str}")
            return PermissionResultAllowModified(updated_input=updated)

        p = Path(raw_path)
        if not p.is_absolute():
            # Non-absolute: strip leading slashes (critical on Windows where
            # /src/foo lacks a drive letter so is_absolute() is False, but
            # Path("C:/project") / "/src/foo" replaces the root).
            stripped = raw_path.lstrip("/").lstrip("\\")
            resolved = str((root_resolved / stripped).resolve())
            updated = {**tool_input, path_key: resolved}
            if emitter:
                emitter.log_message("debug", f"scope_filter: {raw_path!r} → {resolved}")
            return PermissionResultAllowModified(updated_input=updated)

        # Absolute path — check containment.
        resolved = str(p.resolve())
        if resolved.startswith(root_str):
            return PermissionResultAllow()

        reason = (
            f"Path is outside the project boundary: {raw_path!r}. "
            "File access is restricted to the project directory."
        )
        if emitter:
            emitter.tool_rejected(tool_name, tool_input, reason, "project_scope")
        return PermissionResultDeny(message=reason)

    return _filter


def _build_grep_scope_filter(
    project_root: Path,
    listing_complete: bool,
    emitter: EventEmitter | None = None,
) -> Any:
    """Build a PreToolUse filter that restricts Grep scope for explorers.

    Two layers in a single filter:

    1. Backstop (complete listings only): When the codebase listing is complete,
       reject project-root-scoped Greps. The explorer should target specific files
       or subdirectories, not scan everything.

    2. .epic/ exclusion (always): For Grep calls that pass the backstop, inject
       ``glob: "!.epic/**"`` via updatedInput if no glob is already set. This
       prevents .epic/ content from leaking into explorer results.
    """
    root_str = str(project_root.resolve())

    async def _filter(tool_name: str, tool_input: dict[str, Any], _context: Any) -> _FilterResult:
        if tool_name != "Grep":
            return PermissionResultAllow()

        path = tool_input.get("path", "")

        # Layer 1: Backstop — reject root-scoped Greps when listing is complete
        if listing_complete:
            is_root_scoped = not path or str(Path(path).resolve()) == root_str
            if is_root_scoped:
                reason = (
                    "The codebase listing is complete — "
                    "Grep must target a specific file or subdirectory, "
                    "not the project root."
                )
                if emitter:
                    emitter.tool_rejected(tool_name, tool_input, reason, "grep_scope")
                return PermissionResultDeny(message=reason)

        # Layer 2: Inject .epic/ exclusion
        existing_glob = tool_input.get("glob", "")
        if existing_glob:
            # Agent already set a glob — don't clobber it.
            # The epic_folder filter blocks direct .epic/ reads as a backstop.
            return PermissionResultAllow()

        updated = {**tool_input, "glob": "!.epic/**"}
        return PermissionResultAllowModified(updated_input=updated)

    return _filter


def _build_glob_scope_filter(
    project_root: Path,
    emitter: EventEmitter | None = None,
) -> Any:
    """Build a PreToolUse filter that restricts Glob scope for explorers.

    Used when the codebase listing is incomplete and Glob remains available.
    Rejects root-scoped Globs to force subdirectory targeting.

    Note: ``.epic/`` path blocking is handled by ``_epic_dir_filter`` in
    ``query()`` and does not need to be duplicated here.
    """
    root_str = str(project_root.resolve())

    async def _filter(tool_name: str, tool_input: dict[str, Any], _context: Any) -> _FilterResult:
        if tool_name != "Glob":
            return PermissionResultAllow()

        path = tool_input.get("path", "")

        # Reject root-scoped Globs — force subdirectory targeting
        if not path or str(Path(path).resolve()) == root_str:
            reason = (
                "Glob cannot target the project root — "
                "target individual subdirectories instead (e.g. src/, tests/)."
            )
            if emitter:
                emitter.tool_rejected(tool_name, tool_input, reason, "glob_scope")
            return PermissionResultDeny(message=reason)

        return PermissionResultAllow()

    return _filter


# --- Result ---


@dataclass
class ResearchResult:
    """Result of a research service query."""

    answer: str  # Free-text answer to the question
    document_refs: list[str] = field(default_factory=list)  # DocumentStore section refs
    gaps_filled: int = 0  # Number of new explorations performed


# --- Pool warmup ---

# Pool tags for each pipeline step
_TAG_DOCSTORE_QUERY = "docstore_query"
_TAG_GAP_ANALYSIS = "gap_analysis"
_TAG_GAP_GROUPING = "gap_grouping"
_TAG_EXPLORATION = "exploration"
_TAG_GAP_FILTER = "gap_filter"
_TAG_SYNTHESIS = "synthesis"
_TAG_WEB_SEARCH = "web_search"


def _build_warmup_configs(
    context: AgentContext,
    emitter: EventEmitter,
    scope: ResearchScope,
) -> dict[str, AgentConfig]:
    """Build configs for all known pipeline steps for pool warmup.

    Returns a dict mapping pool tags to AgentConfig objects. The pool
    spawns one client per tag in parallel at pipeline start.
    """
    configs: dict[str, AgentConfig] = {}

    # No-tool steps (all use haiku, NONE tools, different output models)
    configs[_TAG_DOCSTORE_QUERY] = build_ready_config(
        context,
        output_model=DocumentStoreQueryResult,
        model="haiku",
        tools=Tools.NONE,
    )
    configs[_TAG_GAP_ANALYSIS] = build_ready_config(
        context,
        output_model=GapAnalysisResult,
        model="haiku",
        tools=Tools.NONE,
    )
    configs[_TAG_SYNTHESIS] = build_ready_config(
        context,
        output_model=_SynthesisResult,
        model="haiku",
        tools=Tools.NONE,
    )

    if ResearchScope.PROJECT in scope:
        configs[_TAG_GAP_GROUPING] = build_ready_config(
            context,
            output_model=SourceTagList,
            model="haiku",
            tools=Tools.NONE,
        )
        configs[_TAG_GAP_FILTER] = build_ready_config(
            context,
            output_model=GapFilterResult,
            model="haiku",
            tools=Tools.NONE,
        )

        # Explorer config — needs codebase_summary to determine filter set
        codebase_summary = context.document_store.get_codebase_summary() or ""
        listing_complete = "<!-- listing: complete -->" in codebase_summary
        project_root = context.document_store.project_root

        scope_filter = _build_project_scope_filter(project_root, emitter)
        grep_filter = _build_grep_scope_filter(project_root, listing_complete, emitter)

        if listing_complete:
            explorer_filter = _compose_filters(scope_filter, grep_filter)
            exclude_glob: frozenset[str] = frozenset({"Glob"})
        else:
            glob_filter = _build_glob_scope_filter(project_root, emitter)
            explorer_filter = _compose_filters(scope_filter, grep_filter, glob_filter)
            exclude_glob = frozenset()

        reader = DocumentStoreReader(context.document_store)
        configs[_TAG_EXPLORATION] = build_ready_config(
            context,
            output_model=ExplorationResult,
            model="haiku",
            tools=_PROJECT_EXPLORATION_TOOLS,
            doc_scope=reader,
            can_use_tool=explorer_filter,
            exclude_builtins=exclude_glob,
            system_prompt_custom=explorer_system_prompt(),
        )

    if ResearchScope.WEB in scope:
        reader_web = DocumentStoreReader(context.document_store)
        configs[_TAG_WEB_SEARCH] = build_ready_config(
            context,
            output_model=ExplorationResult,
            model="haiku",
            tools=_WEB_SEARCH_TOOLS,
            doc_scope=reader_web,
        )

    return configs


# --- Public API ---


async def research_query(
    context: AgentContext,
    emitter: EventEmitter,
    question: str,
    writer: DocumentStoreWriter,
    scope: ResearchScope,
) -> ResearchResult:
    """Answer an information need. Checks DocumentStore first, explores to fill gaps."""
    pool = AgentPool(context.config_factory.events)
    try:
        return await _research_query_impl(context, emitter, question, writer, scope, pool)
    finally:
        await pool.shutdown()


async def _research_query_impl(
    context: AgentContext,
    emitter: EventEmitter,
    question: str,
    writer: DocumentStoreWriter,
    scope: ResearchScope,
    pool: AgentPool,
) -> ResearchResult:
    """Inner implementation of research_query with pool integration."""
    pipeline_start = time.time()
    step = 0
    step_timings: list[tuple[str, int]] = []

    # Warmup: spawn all known pipeline clients in parallel
    warmup_configs = _build_warmup_configs(context, emitter, scope)
    await pool.warmup(warmup_configs)

    def _step_start(name: str, model: str = "haiku") -> float:
        nonlocal step
        step += 1
        emitter.step_started(step, name, model)
        return time.time()

    def _step_end(name: str, t0: float) -> None:
        dt = int((time.time() - t0) * 1000)
        emitter.step_completed(step, name, dt)
        step_timings.append((name, dt))

    # Step: Check existing knowledge
    t0 = _step_start("docstore_query")
    doc_results = await _query_document_store(context, emitter, question, pool)
    _step_end("docstore_query", t0)

    # Step: Identify gaps
    scope_label = (
        "project"
        if scope == ResearchScope.PROJECT
        else ("web" if scope == ResearchScope.WEB else "project+web")
    )
    t0 = _step_start("gap_analysis")
    gap_analysis = await _identify_gaps(context, emitter, doc_results, question, scope_label, pool)
    _step_end("gap_analysis", t0)

    gaps_filled = 0
    exploration_findings: list[Finding] = []

    if not gap_analysis.sufficient:
        # Fill gaps
        if ResearchScope.PROJECT in scope and gap_analysis.gaps:
            # Group gaps by source affinity before dispatch
            codebase_summary = context.document_store.get_codebase_summary() or ""
            t0 = _step_start("gap_grouping")
            groups = await _group_gaps(
                context, emitter, gap_analysis.gaps, codebase_summary, question, pool
            )
            _step_end("gap_grouping", t0)

            for i, group in enumerate(groups):
                t0 = _step_start(f"exploration_{i}")
                result = await _explore_project_gap_group(context, emitter, group, question, pool)
                emitter.log_message(
                    "INFO",
                    f"Explored group '{group.label}' ({len(group.gaps)} gaps): "
                    f"{len(result.findings)} findings — {result.summary}",
                )

                # Batch-record all findings from this group in one librarian call
                if result.findings:
                    exploration_findings.extend(result.findings)
                    combined = "\n\n".join(
                        f"### {f.context}\n\n{f.content}" for f in result.findings
                    )
                    await writer.record(combined, f"Research findings for: {question}")

                gaps_filled += len(group.gaps)
                _step_end(f"exploration_{i}", t0)

                # Filter remaining groups against updated store
                remaining = groups[i + 1 :]
                if remaining:
                    groups[i + 1 :] = await _filter_remaining_groups(
                        context, emitter, remaining, question, pool
                    )

        if ResearchScope.WEB in scope:
            for j, gap in enumerate(gap_analysis.gaps):
                t0 = _step_start(f"web_search_{j}")
                result = await _search_web_gap(context, emitter, gap, question, pool)
                emitter.log_message(
                    "INFO",
                    f"Searched gap: {len(result.findings)} findings — {result.summary}",
                )

                # Record web findings
                if result.findings:
                    exploration_findings.extend(result.findings)
                    combined = "\n\n".join(
                        f"### {f.context}\n\n{f.content}" for f in result.findings
                    )
                    await writer.record(combined, f"Web research for: {question}")

                gaps_filled += 1
                _step_end(f"web_search_{j}", t0)

    # Synthesize answer from accumulated knowledge (no-tools call).
    # Pre-existing knowledge from docstore query + explorer findings cover
    # everything the old reader.query() re-read, without a redundant agent session.
    pre_existing = "\n\n".join(m.content for m in doc_results.matches if m.content)

    findings_text = "\n\n".join(f"### {f.context}\n\n{f.content}" for f in exploration_findings)

    knowledge_parts: list[str] = []
    if pre_existing:
        knowledge_parts.append(f"## Pre-existing Knowledge\n\n{pre_existing}")
    if findings_text:
        knowledge_parts.append(f"## Exploration Findings\n\n{findings_text}")

    combined_knowledge = (
        "\n\n".join(knowledge_parts) if knowledge_parts else "(no information found)"
    )

    synthesis_prompt = f"""Synthesize an answer to the following question using ONLY the provided information.

QUESTION:
{question}

AVAILABLE INFORMATION:
{combined_knowledge}

Instructions:
- Answer the question directly and concisely
- Use only information from the sources above
- If the information is insufficient, state what is missing"""

    t0 = _step_start("synthesis")
    emitter.activity_update("Synthesizing final answer")
    synthesis = await agent_query(
        context,
        synthesis_prompt,
        output_model=_SynthesisResult,
        model="haiku",
        tools=Tools.NONE,
        pool=pool,
        pool_tag=_TAG_SYNTHESIS,
    )
    _step_end("synthesis", t0)

    # Pipeline summary (Proposal C)
    total_ms = int((time.time() - pipeline_start) * 1000)
    breakdown = " | ".join(f"{name}={ms}ms" for name, ms in step_timings)
    emitter.log_message("INFO", f"Pipeline: total={total_ms}ms [{breakdown}]")

    return ResearchResult(
        answer=synthesis.answer,
        gaps_filled=gaps_filled,
    )


# --- Gap-analysis pipeline (module-private) ---


async def _query_document_store(
    context: AgentContext,
    emitter: EventEmitter,
    question: str,
    pool: AgentPool | None = None,
) -> DocumentStoreQueryResult:
    """Query document store for existing knowledge relevant to the question."""
    emitter.activity_update("Querying document store")

    reader = DocumentStoreReader(context.document_store)

    all_findings = await reader.query(context=f"All information relevant to: {question}")

    assessment_prompt = f"""Assess how well these findings satisfy the information need.

QUESTION:
{question}

AVAILABLE FINDINGS:
{all_findings.extract if all_findings.extract else "(no findings in document store)"}

Assess:
- found: Is there any relevant information?
- completeness: "complete" (fully answered), "partial" (some info), "none" (nothing)
- content: The relevant content if found
- missing_aspects: What specific aspects are still missing (for partial matches)

Return a single match entry for the question."""

    return await agent_query(
        context,
        assessment_prompt,
        output_model=DocumentStoreQueryResult,
        model="haiku",
        tools=Tools.NONE,
        pool=pool,
        pool_tag=_TAG_DOCSTORE_QUERY,
    )


async def _identify_gaps(
    context: AgentContext,
    emitter: EventEmitter,
    doc_results: DocumentStoreQueryResult,
    question: str,
    scope_label: str,
    pool: AgentPool | None = None,
) -> GapAnalysisResult:
    """Identify what gaps remain after querying document store (Haiku)."""
    emitter.activity_update(f"Identifying {scope_label} information gaps")

    matches_text = "\n".join(
        f"- {m.info_need}: {m.completeness}"
        + (f" (missing: {', '.join(m.missing_aspects)})" if m.missing_aspects else "")
        for m in doc_results.matches
    )

    prompt = f"""Analyze what information gaps remain and whether more research is needed.

QUESTION:
{question}

DOCUMENT STORE RESULTS:
{matches_text}

TASK: Determine if the information gathered so far is sufficient for a capable model
to answer the question above.

For gaps:
- List specific information still needed
- Focus on gaps that would cause wrong decisions if not filled
- Do not list nice-to-have information

Set sufficient=true if:
- All critical information needs are satisfied (complete or partial with minor gaps)
- A capable model could answer the question without additional {scope_label} research

Set sufficient=false if:
- Critical information is missing that would cause wrong decisions
- More {scope_label} research is needed before proceeding"""

    return await agent_query(
        context,
        prompt,
        output_model=GapAnalysisResult,
        model="haiku",
        tools=Tools.NONE,
        pool=pool,
        pool_tag=_TAG_GAP_ANALYSIS,
    )


async def _group_gaps(
    context: AgentContext,
    emitter: EventEmitter,
    gaps: list[str],
    codebase_summary: str,
    question: str,
    pool: AgentPool | None = None,
) -> list[GapGroup]:
    """Group gaps by source affinity via per-gap source tagging (Haiku).

    Instead of asking the LLM to partition gaps into groups (which fails when
    Haiku paraphrases gap text, breaking exact-match validation), we ask a
    simpler question: "for each gap, which module/directory would an engineer
    explore?" Then we group mechanically by identical normalized tag.

    If only one gap exists, skip the tagging call and return a single group.
    """
    if len(gaps) <= 1:
        # No benefit from grouping a single gap
        return [
            GapGroup(
                label=gaps[0] if gaps else "single gap",
                gaps=gaps,
                suggested_entry="",
            )
        ]

    emitter.activity_update("Grouping gaps by source affinity")

    gap_list = "\n".join(f"{i + 1}. {g}" for i, g in enumerate(gaps))

    prompt = f"""An engineer will explore the codebase to answer the gaps listed below.
Each exploration session covers one area of the codebase (a module, directory,
or subsystem).

For each gap, name which area of the codebase the engineer would explore.
Use the same tag for gaps that fall within the same module or directory.

RESEARCH QUESTION:
{question}

GAPS (numbered):
{gap_list}

CODEBASE OVERVIEW:
{codebase_summary if codebase_summary else "(no codebase summary available)"}

RULES:
1. tags must have exactly {len(gaps)} entries (one per gap, in order)
2. Tag at the module or directory level, NOT individual files
   — e.g. "src/auth" not "src/auth/passwords.py"
3. Gaps answered from the same directory or module MUST get the same tag
4. For single-file projects, all gaps exploring that file get the same tag"""

    result = await agent_query(
        context,
        prompt,
        output_model=SourceTagList,
        model="haiku",
        tools=Tools.NONE,
        pool=pool,
        pool_tag=_TAG_GAP_GROUPING,
    )

    if len(result.tags) != len(gaps):
        emitter.log_message(
            "WARNING",
            f"Source tagging mismatch: expected {len(gaps)} tags, "
            f"got {len(result.tags)}. Falling back to one group per gap.",
        )
        return [GapGroup(label=g, gaps=[g], suggested_entry="") for g in gaps]

    # Group mechanically by identical normalized tag
    tag_to_indices: dict[str, list[int]] = {}
    for i, tag in enumerate(result.tags):
        tag_to_indices.setdefault(tag.strip().lower(), []).append(i)

    groups: list[GapGroup] = []
    for tag, indices in tag_to_indices.items():
        groups.append(
            GapGroup(
                label=tag,
                gaps=[gaps[i] for i in indices],
                suggested_entry=tag,  # tag is the directory — use as entry hint
            )
        )

    emitter.log_message(
        "INFO",
        f"Grouped {len(gaps)} gaps into {len(groups)} groups via source tags",
    )
    return groups


def _build_exploration_instructions(codebase_summary: str, project_root: Path) -> str:
    """Build exploration instructions conditional on listing completeness.

    If CODEBASE.md contains <!-- listing: complete -->, the listing is
    exhaustive and agents should skip Glob discovery. Otherwise, the
    listing is partial and agents should use Glob to find unlisted files.

    Includes the project root path so agents can construct absolute paths
    for Read (which rejects relative paths before PreToolUse hooks run).
    """
    root_str = str(project_root)
    path_note = (
        f"PROJECT ROOT: {root_str}\n"
        "Read requires absolute paths. For a file listed as src/foo.py, "
        f"use: {root_str}/src/foo.py\n"
        "Grep and Glob accept relative paths (resolved against project root).\n"
    )
    if "<!-- listing: complete -->" in codebase_summary:
        return (
            "EXPLORATION INSTRUCTIONS:\n"
            + path_note
            + "The codebase overview above is a COMPLETE listing of all project files.\n"
            "1. Read the files listed in the overview that are relevant to this gap\n"
            "2. Use Grep only if you need to search for specific patterns within files\n"
            "3. Do NOT use Glob — the overview already lists every file\n"
            "4. For each finding, record the SEARCH SCOPE alongside the result:\n"
            '   - COMPLETE: "Searched all {N} Python files in the project. handle_error is\n'
            '     defined only in src/error_handler.py." (You examined every relevant file.)\n'
            '   - PARTIAL: "Found handle_error in src/error_handler.py via Grep. There may\n'
            "     be other definitions in files not searched.\" (You found it but didn't\n"
            "     exhaustively search all files.)\n"
            "   If your search already covered all relevant files, annotate COMPLETE and\n"
            "   move on — do not repeat the same search with a different tool (e.g., Bash\n"
            "   find after Glob) just to re-confirm. If the gap requires completeness and\n"
            "   your initial search was partial, broaden the search (new directories, new\n"
            "   patterns) rather than re-running the same query through a different tool.\n"
            '5. Record negative results with scope: "Searched all {N} Python files for\n'
            '   import.*handle_error — no call sites found." A negative result from a\n'
            "   COMPLETE search is a definitive answer — do not retry it."
        )
    return (
        "EXPLORATION INSTRUCTIONS:\n"
        + path_note
        + "The codebase overview above is a partial listing "
        "(depth-limited or truncated).\n"
        "1. Use Glob to discover files not shown in the overview\n"
        "2. Use Read and Grep to examine relevant code\n"
        "3. The overview shows project structure but may omit files —\n"
        "   verify with Glob when searching for specific file types\n"
        "4. For each finding, record the SEARCH SCOPE alongside the result:\n"
        '   - COMPLETE: "Searched all {N} Python files in the project. handle_error is\n'
        '     defined only in src/error_handler.py." (You examined every relevant file.)\n'
        '   - PARTIAL: "Found handle_error in src/error_handler.py via Grep. There may\n'
        "     be other definitions in files not searched.\" (You found it but didn't\n"
        "     exhaustively search all files.)\n"
        "   If your search already covered all relevant files, annotate COMPLETE and\n"
        "   move on — do not repeat the same search with a different tool (e.g., Bash\n"
        "   find after Glob) just to re-confirm. If the gap requires completeness and\n"
        "   your initial search was partial, broaden the search (new directories, new\n"
        "   patterns) rather than re-running the same query through a different tool.\n"
        '5. Record negative results with scope: "Searched all {N} Python files for\n'
        '   import.*handle_error — no call sites found." A negative result from a\n'
        "   COMPLETE search is a definitive answer — do not retry it."
    )


async def _explore_project_gap(
    context: AgentContext,
    emitter: EventEmitter,
    gap: str,
    question: str,
) -> ExplorationResult:
    """Explore the project to fill a specific information gap (Haiku)."""
    emitter.activity_update(f"Exploring: {gap[:INFO_NEED_SUMMARY_LEN]}...")

    # Inject codebase summary so the agent knows project size/structure
    codebase_summary = context.document_store.get_codebase_summary()
    codebase_section = f"\nCODEBASE OVERVIEW:\n{codebase_summary}\n" if codebase_summary else ""

    listing_complete = "<!-- listing: complete -->" in (codebase_summary or "")
    project_root = context.document_store.project_root

    exploration_instructions = _build_exploration_instructions(codebase_summary, project_root)

    scope_filter = _build_project_scope_filter(project_root, emitter)
    grep_filter = _build_grep_scope_filter(project_root, listing_complete, emitter)

    # Glob scope: complete listing removes Glob entirely (tool doesn't exist);
    # partial listing keeps Glob but rejects root-scope paths.
    if listing_complete:
        explorer_filter = _compose_filters(scope_filter, grep_filter)
        exclude_glob = frozenset({"Glob"})
    else:
        glob_filter = _build_glob_scope_filter(project_root, emitter)
        explorer_filter = _compose_filters(scope_filter, grep_filter, glob_filter)
        exclude_glob = frozenset()

    prompt = f"""Explore the codebase to gather information about: {gap}

CONTEXT:
{question}
{codebase_section}
{exploration_instructions}

FINDINGS INSTRUCTIONS:
Return your findings in the structured output:
1. Create one finding with the gap topic in the context field
2. Include only observations — no recommendations
3. Include search scope (COMPLETE or PARTIAL) in the content
4. Findings will be recorded to the project knowledge base after you return"""

    reader = DocumentStoreReader(context.document_store)
    return await agent_query(
        context,
        prompt,
        output_model=ExplorationResult,
        model="haiku",
        tools=_PROJECT_EXPLORATION_TOOLS,
        doc_scope=reader,
        can_use_tool=explorer_filter,
        exclude_builtins=exclude_glob,
        system_prompt_custom=explorer_system_prompt(),
    )


async def _explore_project_gap_group(
    context: AgentContext,
    emitter: EventEmitter,
    group: GapGroup,
    question: str,
    pool: AgentPool | None = None,
) -> ExplorationResult:
    """Explore the project to fill a group of related gaps in one session (Haiku).

    The explorer answers all gaps in the group and returns structured findings.
    Python batch-records findings after the explorer returns, reducing librarian
    sessions from N-per-gap to 1-per-group.
    """
    emitter.activity_update(f"Exploring group: {group.label[:INFO_NEED_SUMMARY_LEN]}...")

    # Inject codebase summary so the agent knows project size/structure
    codebase_summary = context.document_store.get_codebase_summary()
    codebase_section = f"\nCODEBASE OVERVIEW:\n{codebase_summary}\n" if codebase_summary else ""

    listing_complete = "<!-- listing: complete -->" in (codebase_summary or "")
    project_root = context.document_store.project_root

    exploration_instructions = _build_exploration_instructions(codebase_summary or "", project_root)

    scope_filter = _build_project_scope_filter(project_root, emitter)
    grep_filter = _build_grep_scope_filter(project_root, listing_complete, emitter)

    # Glob scope: complete listing removes Glob entirely (tool doesn't exist);
    # partial listing keeps Glob but rejects root-scope paths.
    if listing_complete:
        explorer_filter = _compose_filters(scope_filter, grep_filter)
        exclude_glob = frozenset({"Glob"})
    else:
        glob_filter = _build_glob_scope_filter(project_root, emitter)
        explorer_filter = _compose_filters(scope_filter, grep_filter, glob_filter)
        exclude_glob = frozenset()

    gap_list = "\n".join(f"{i + 1}. {g}" for i, g in enumerate(group.gaps))

    entry_hint = f"\nStart by examining: {group.suggested_entry}" if group.suggested_entry else ""

    prompt = f"""Explore the codebase to gather information about the following related questions:

{gap_list}

These gaps are grouped because they likely involve the same source material.{entry_hint}

CONTEXT:
{question}
{codebase_section}
{exploration_instructions}

FINDINGS INSTRUCTIONS:
Return your findings in the structured output:
1. Create one finding per gap, with the specific gap topic in the context field
2. Include only observations — no recommendations
3. Include search scope (COMPLETE or PARTIAL) in the content
4. Findings will be recorded to the project knowledge base after you return"""

    reader = DocumentStoreReader(context.document_store)
    return await agent_query(
        context,
        prompt,
        output_model=ExplorationResult,
        model="haiku",
        tools=_PROJECT_EXPLORATION_TOOLS,
        doc_scope=reader,
        can_use_tool=explorer_filter,
        exclude_builtins=exclude_glob,
        system_prompt_custom=explorer_system_prompt(),
        pool=pool,
        pool_tag=_TAG_EXPLORATION,
    )


async def _filter_remaining_groups(
    context: AgentContext,
    emitter: EventEmitter,
    remaining: list[GapGroup],
    question: str,
    pool: AgentPool | None = None,
) -> list[GapGroup]:
    """Filter remaining gap groups against findings recorded so far (Haiku).

    After each group exploration, query the document store and evaluate whether
    gaps in remaining groups are already answered. Drops answered gaps and
    eliminates groups that have no remaining gaps.
    """
    if not remaining:
        return []

    emitter.activity_update("Filtering remaining gaps against recorded findings")

    # Retrieve current findings
    reader = DocumentStoreReader(context.document_store)
    store_result = await reader.query(context=f"All findings relevant to: {question}")
    store_summary = store_result.extract or "(no findings recorded yet)"

    # Build remaining groups description
    groups_desc = ""
    for group in remaining:
        gap_items = "\n".join(f"  - {g}" for g in group.gaps)
        groups_desc += f"\nGroup: {group.label}\n{gap_items}\n"

    prompt = f"""Evaluate which gaps in the remaining groups are already answered by
the findings recorded so far. Drop gaps that are definitively answered.

RESEARCH QUESTION:
{question}

FINDINGS RECORDED SO FAR:
{store_summary}

REMAINING GROUPS TO EVALUATE:
{groups_desc}

RULES:
1. A gap is "answered" only if the findings contain specific, concrete information
   that directly addresses it — not just tangentially related content
2. When in doubt, keep the gap (do not over-prune)
3. For each dropped gap, cite the specific finding that answers it
4. Return all groups, even if unchanged — set gaps to the remaining unanswered gaps
5. Groups with zero remaining gaps will be skipped entirely"""

    result = await agent_query(
        context,
        prompt,
        output_model=GapFilterResult,
        model="haiku",
        tools=Tools.NONE,
        pool=pool,
        pool_tag=_TAG_GAP_FILTER,
    )

    if not result.filtered_groups:
        return remaining

    # Rebuild GapGroup list from filtered results, dropping empty groups
    filtered: list[GapGroup] = []
    for fg in result.filtered_groups:
        if fg.gaps:
            # Find the original group to preserve suggested_entry
            original = next((g for g in remaining if g.label == fg.label), None)
            filtered.append(
                GapGroup(
                    label=fg.label,
                    gaps=fg.gaps,
                    suggested_entry=original.suggested_entry if original else "",
                )
            )
        if fg.dropped:
            emitter.log_message(
                "INFO",
                f"Filtered out {len(fg.dropped)} gaps from '{fg.label}': "
                f"{', '.join(d[:40] for d in fg.dropped)}",
            )

    dropped_count = sum(len(fg.dropped) for fg in result.filtered_groups)
    if dropped_count > 0:
        emitter.log_message(
            "INFO",
            f"Inter-group filtering: {dropped_count} gaps answered by prior exploration, "
            f"{len(filtered)} groups remain",
        )

    return filtered


async def _search_web_gap(
    context: AgentContext,
    emitter: EventEmitter,
    gap: str,
    question: str,
    pool: AgentPool | None = None,
) -> ExplorationResult:
    """Search the web to fill a specific information gap (Haiku)."""
    emitter.activity_update(f"Searching: {gap[:INFO_NEED_SUMMARY_LEN]}...")

    prompt = f"""Search the web to gather information about: {gap}

CONTEXT:
{question}

SEARCH INSTRUCTIONS:
1. Use WebSearch or Perplexity to find current information
2. Focus on authoritative sources (official docs, reputable blogs)
3. Extract specific, actionable information
4. Note any version-specific details

FINDINGS INSTRUCTIONS:
Return your findings in the structured output:
1. Create one finding with the gap topic in the context field
2. Record facts only — no opinions
3. Include source URLs for verification
4. Findings will be recorded to the project knowledge base after you return"""

    reader = DocumentStoreReader(context.document_store)
    return await agent_query(
        context,
        prompt,
        output_model=ExplorationResult,
        model="haiku",
        tools=_WEB_SEARCH_TOOLS,
        doc_scope=reader,
        pool=pool,
        pool_tag=_TAG_WEB_SEARCH,
    )
