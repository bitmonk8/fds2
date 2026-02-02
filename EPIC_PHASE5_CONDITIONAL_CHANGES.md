# Phase 5: Conditional / Deferred Changes

- **Analysis document**: `EPIC_SESSION_ANALYSIS3.md`
- **Dependencies**: 5A gated on Phase 1B results (`EPIC_PHASE1_PROMPT_FIXES.md`); 5B gated on Phase 3 results (`EPIC_PHASE3_STRUCTURED_DISCOVERY.md`)
- **Depends on this**: None
- **Risk**: Medium to high

Deploy only if evidence warrants. Neither change should be implemented speculatively.

---

## 5A. Block Build/Test Commands During Implementation (Defense-in-Depth)

**Deploy only if**: Phase 1B (`EPIC_PHASE1_PROMPT_FIXES.md`) proves insufficient — i.e., reviewer agents still run >10% of the builds they ran before the prompt fix.
**Target**: New command-filter module + hook in `tools/epic/agent/agent.py`
**Problems addressed**: P3 residual after 1B (see `EPIC_SESSION_ANALYSIS3.md`)

### Problem Context

If the reviewer prompt fix (Phase 1B) is insufficient — agents still run builds despite the instruction — a mechanical enforcement is needed that cannot be circumvented by agent behavior.

### Solution

A 3-tier command filter on bash invocations during all implementation-phase agent queries (including reviewers):

**Tier 1 — Quick reject (mechanical pattern match, no LLM call):**
Reject any command whose first token or piped subcommand matches known build/test/lint patterns: `please`, `ninja`, `meson`, `cmake`, `make`, `ctest`, `pytest`, `doctest`, `clang-tidy`, `clang-format`, or known test runner binaries. Return a message explaining that the orchestrator handles builds, tests, and linting.

**Tier 2 — Quick allow (mechanical pattern match, no LLM call):**
Allow commands matching common implementation tool patterns without further checks: `git`, `grep`, `rg`, `find`, `ls`, `cat`, `head`, `tail`, `sed`, `awk`, `wc`, `diff`, `sort`, `uniq`, `mkdir`, `cp`, `mv`, `rm`, `touch`, `echo`, `printf`, `python` (with script path, not build runner), `cd`, `pwd`, `which`, `where`, `env`, `set`.

**Tier 3 — Haiku classification (for anything not caught by tiers 1-2):**
Any command not matched by tier 1 or tier 2 is sent to a `simple_query` (no tools, haiku) with the prompt: "Is this a build, test, lint, or compilation command? Answer YES or NO." If YES, reject with the same message as tier 1. If NO, allow.

~50-80 lines.

### Impact Estimate

Same direct savings as the prompt fix (~$2-5 tokens, ~45-85 minutes wall time) but with guaranteed enforcement. The haiku tier-3 classifier adds ~$0.005 per unrecognized command (negligible).

### Risk Analysis

**Breakage risk**: Medium — false positives are the primary concern. Tier-1 rejection of `make` would block `mkdir` if the pattern match is sloppy (must match whole first token, not substring). The `python` allowlist entry in tier-2 needs careful scoping — `python please.py build` must be caught by tier-1 *before* tier-2 allows `python`. Command parsing is inherently fragile: piped commands, subshells, and aliased commands can bypass simple first-token matching.

**Doesn't-work risk**: Low for tiers 1-2 (mechanical pattern matching), medium for tier-3 (haiku may misclassify exotic commands).

**Iteration risk**: Medium — the reject/allow lists will need tuning as new legitimate command patterns are discovered. Each false positive blocks an agent operation. Expect 2-3 iterations.

### Decision Criteria

Measure Phase 1B's effectiveness first. If reviewer-initiated builds drop by >80%, this is unnecessary.

---

## 5B. Knowledge Integration Mechanism for Document Updates

**Deploy only if**: Phase 3 (`EPIC_PHASE3_STRUCTURED_DISCOVERY.md`) is stable and document fragmentation is causing measurable planner confusion in subsequent sessions.
**Target**: `tools/epic/tasks/base.py` — new `_integrate_findings()` alongside existing `_update_findings_documents()`
**Problems addressed**: D1, D5, D6 (see `EPIC_SESSION_ANALYSIS3.md`)

### Problem Context

Every discovery task (RESEARCH, DESIGN) creates its own document under its own task directory. Research tasks update their own FINDINGS.md iteratively across rounds, but they never integrate findings into a parent or sibling document. Each task's knowledge is isolated in its own file. The project's knowledge is fragmented across many small documents keyed by task ID.

The existing `_update_findings_documents()` in `base.py` only corrects *stale facts* in ancestor documents. Its prompt explicitly says "Do not ... add new information." There is no mechanism to *add* new information to existing documents.

### Solution

Extend `_update_findings_documents()` in `base.py` (or create a companion `_integrate_findings()`) that can add new information to existing documents:

1. Identify which existing document(s) the new information belongs in (e.g., the nearest ancestor's FINDINGS.md)
2. Determine the appropriate section within that document
3. Add the new information via text insertion (using the existing `DocumentUpdate` / `apply_document_updates` infrastructure, extended to support insertions)

If no suitable existing document exists, the task may create a new document — but this should be the exception.

For discovery tasks (D5), a RESEARCH task answering a specific question should integrate its answer into the parent's FINDINGS.md rather than creating a standalone document.

Start with a minimal version: integration into the immediate parent's FINDINGS.md only (not arbitrary ancestor selection). Constrain insertions to append-at-end-of-section rather than arbitrary insertion points. ~80-120 lines.

### Impact Estimate

Primarily a quality/maintainability improvement. Consolidating fragmented knowledge into shared documents reduces the planner's context-reconstruction burden — currently it reads N task-local documents; with integration, it reads 1-2 shared documents. Estimated savings: ~$1-3 per plan cycle. The real value is avoiding knowledge loss — task-local documents keyed by ephemeral task IDs are hard for humans to find and review.

### Risk Analysis

**Breakage risk**: High — document corruption is the primary danger. The mechanism uses an LLM to decide *where* to insert new text. If the LLM picks the wrong insertion point, the document becomes misleading. If it inserts duplicate information, the document grows without bound. The `DocumentUpdate` infrastructure extension (adding insertion support to a replacement-only system) is a structural change to a core utility.

**Doesn't-work risk**: High — the LLM must reliably perform three subtasks: (1) identify the right ancestor document, (2) identify the right section, (3) produce text that integrates coherently. Each subtask can fail independently. If the LLM frequently picks the wrong document or section, the mechanism produces more confusion than value.

**Iteration risk**: High — the prompt engineering is hard (multi-step reasoning about document structure), failure modes are subtle (document quality degrades slowly), and testing requires reading modified documents to judge coherence. Expect 3-5 prompt iterations plus potential architectural changes. This is the highest-risk proposal.

### Decision Criteria

Defer until there is concrete evidence that fragmented task-local documents are causing planner errors or excessive context costs in real sessions. Phase 3's structured discovery output already eliminates the worst symptom (false-positive replans); the remaining benefit is consolidation for human readability and planner context reduction.
