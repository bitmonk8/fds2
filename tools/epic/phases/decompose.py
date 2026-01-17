"""Phase 4: Decomposition - break LARGE tasks into subtasks."""

from __future__ import annotations

import re
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Tuple, List

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..prompts import (
    DECOMPOSE_TASK,
    REPLAN_SUBTASKS,
    PARENT_VERIFY,
    VERIFY_AGAINST_INTENT,
    VERIFY_REMOVAL,
    EPIC_EXECUTION_CONTEXT,
    ATOMICITY_EXAMPLES,
    format_requirements,
)
from ..state import EpicState, SubtaskState, Status, Magnitude, create_subtask_state, save_state
from .execute import write_temp_file, InfeasibleSubtaskError
from .magnitude import run_magnitude
from .decompose_review import review_decomposition, MAX_REVIEW_ITERATIONS, DecomposeReviewError

MAX_REPLAN_ATTEMPTS = 5  # How many times to try re-planning after failures
MAX_PARENT_VERIFY_ATTEMPTS = 5  # How many times to amend plan before failing


def _normalize_description(desc: str) -> set[str]:
    """Normalize a description into a set of significant words for comparison."""
    # Remove common words and punctuation, lowercase, split into words
    stopwords = {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "as", "is", "was", "are", "were", "be",
        "been", "being", "have", "has", "had", "do", "does", "did", "will",
        "would", "could", "should", "may", "might", "must", "shall", "can",
        "all", "each", "every", "both", "few", "more", "most", "other",
        "some", "such", "no", "nor", "not", "only", "own", "same", "so",
        "than", "too", "very", "just", "also", "now", "into", "using",
    }
    import re
    words = re.findall(r'\w+', desc.lower())
    return {w for w in words if w not in stopwords and len(w) > 2}


def _is_semantically_similar(new_desc: str, completed_descriptions: list[str], threshold: float = 0.6) -> bool:
    """Check if a new description is semantically similar to any completed description.

    Uses Jaccard similarity on normalized word sets.
    Returns True if similarity exceeds threshold.
    """
    new_words = _normalize_description(new_desc)
    if not new_words:
        return False

    for completed_desc in completed_descriptions:
        completed_words = _normalize_description(completed_desc)
        if not completed_words:
            continue

        # Jaccard similarity: intersection / union
        intersection = new_words & completed_words
        union = new_words | completed_words
        similarity = len(intersection) / len(union) if union else 0

        if similarity >= threshold:
            return True

    return False


def _collect_all_subtasks(
    state: EpicState,
    parent_id: str | None = None,
) -> List[Tuple[str, str | None, str]]:
    """Recursively collect all subtasks as (task_id, parent_task_id, description) tuples."""
    result: List[Tuple[str, str | None, str]] = []
    actual_parent = parent_id if parent_id is not None else state.task_id

    for sub in state.subtasks:
        result.append((sub.task_id, actual_parent, sub.description))
        # Recurse into nested subtasks if this is a LARGE task
        if sub.embedded_state and sub.embedded_state.subtasks:
            result.extend(_collect_all_subtasks(sub.embedded_state, sub.task_id))

    return result


async def run_decompose(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    run_subtask_fn,
    emitter: "EventEmitter",
) -> None:
    """
    Phase 4: LARGE Problem Decomposition

    Break down into 2-10 subtasks and recursively execute each.
    Includes re-planning capability if subtasks fail.
    """
    emitter.activity_update("Phase 4: Decomposing task")

    replan_attempts = 0

    # If subtasks already exist (resuming), skip decomposition
    if not state.subtasks:
        await _create_initial_subtasks(state, project_root, claude, emitter)
    else:
        emitter.activity_update(f"Resuming with {len(state.subtasks)} existing subtasks")

    # Plan entire tree before execution (recursive magnitude + decompose)
    emitter.activity_update("Planning subtask tree...")
    await _plan_all_recursively(state, project_root, claude, emitter)
    emitter.activity_update("Planning complete, starting execution")

    # Emit all planned subtasks so tree view can populate EXECUTE section
    all_subtasks = _collect_all_subtasks(state)
    emitter.subtasks_ready(all_subtasks)

    # Execute subtasks sequentially (skip already completed ones)
    while True:
        all_done = True
        failed_subtask = None

        for i, subtask_entry in enumerate(state.subtasks):
            if subtask_entry.status == Status.COMPLETED:
                emitter.activity_update(f"[{i+1}/{len(state.subtasks)}] \"{subtask_entry.description[:50]}...\" → SKIPPED (completed)")
                continue

            all_done = False

            if subtask_entry.status == Status.FAILED:
                # Don't auto-retry failed subtasks - trigger re-planning
                failed_subtask = subtask_entry
                break

            emitter.activity_update(f"[{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → RUNNING")
            emitter.log_message("DEBUG", f"Subtask ID: {subtask_entry.task_id}")
            subtask_entry.status = Status.RUNNING
            save_state(state, project_root)
            emitter.subtask_started(
                subtask_entry.task_id,
                state.task_id,  # Current task is parent of its subtasks
                subtask_entry.description,
                i,
                len(state.subtasks),
            )

            try:
                await run_subtask_fn(subtask_entry.task_id, project_root)
                subtask_entry.status = Status.COMPLETED
                subtask_entry.failure_reason = ""
                emitter.activity_update(f"[{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → COMPLETED")
                emitter.subtask_completed(subtask_entry.task_id, "COMPLETED")
            except InfeasibleSubtaskError as e:
                # Infeasible subtasks should trigger immediate replan, not retry
                tb = traceback.format_exception(type(e), e, e.__traceback__)
                emitter.exception_logged(type(e).__name__, str(e), f"Subtask infeasible: {subtask_entry.description}", "".join(tb))
                subtask_entry.status = Status.FAILED
                subtask_entry.failure_reason = f"INFEASIBLE: {str(e)}"
                emitter.log_message("ERROR", f"[{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → INFEASIBLE")
                emitter.subtask_completed(subtask_entry.task_id, "INFEASIBLE")
                save_state(state, project_root)
                failed_subtask = subtask_entry
                break
            except Exception as e:
                tb = traceback.format_exception(type(e), e, e.__traceback__)
                emitter.exception_logged(type(e).__name__, str(e), f"Subtask failed: {subtask_entry.description}", "".join(tb))
                subtask_entry.status = Status.FAILED
                subtask_entry.failure_reason = str(e)
                emitter.log_message("ERROR", f"[{i+1}/{len(state.subtasks)}] \"{subtask_entry.description}\" → FAILED: {e}")
                emitter.subtask_completed(subtask_entry.task_id, "FAILED")
                save_state(state, project_root)
                failed_subtask = subtask_entry
                break

            save_state(state, project_root)

        if all_done:
            # All subtasks completed - verify parent objectives
            state.parent_verify_attempts += 1

            if state.parent_verify_attempts > MAX_PARENT_VERIFY_ATTEMPTS:
                raise DecomposeError(
                    f"Parent objectives not met after {MAX_PARENT_VERIFY_ATTEMPTS} verification cycles"
                )

            emitter.activity_update(f"Verifying parent objectives (attempt {state.parent_verify_attempts}/{MAX_PARENT_VERIFY_ATTEMPTS})")
            emitter.parent_verify_started(
                state.task_id,
                state.parent_verify_attempts,
                MAX_PARENT_VERIFY_ATTEMPTS,
            )

            result_type, additional_subtasks = await _verify_parent_objectives(
                state, project_root, claude
            )

            emitter.parent_verify_completed(
                state.task_id,
                result_type,
                state.parent_verify_attempts,
                len(additional_subtasks) if additional_subtasks else 0,
            )

            if result_type == "OBJECTIVES_MET":
                emitter.activity_update("Parent objectives verified")

                # Run intent-based verification (fresh session)
                # This catches semantic drift where code works but doesn't fulfill the WHY
                if state.problem.why_intent or state.problem.negative_cases or state.problem.anti_patterns:
                    intent_result, intent_details, intent_fix_subtasks = await _verify_against_intent(
                        state, project_root, claude, emitter
                    )
                    if intent_result == "INTENT_CONCERN":
                        emitter.log_message("WARNING", f"Intent verification concern: {intent_details}")
                        if intent_fix_subtasks:
                            # Create additional subtasks to address intent concerns
                            emitter.activity_update(f"Intent concern detected, adding {len(intent_fix_subtasks)} fix subtasks")
                            await _amend_plan_with_subtasks(state, project_root, intent_fix_subtasks, emitter)
                            continue  # Continue loop to execute new subtasks
                        else:
                            # No fix subtasks provided - create a generic one
                            emitter.log_message("WARNING", "No fix subtasks provided for intent concern, creating generic task")
                            generic_fix = [("Address intent verification concerns", "Intent verification passes")]
                            await _amend_plan_with_subtasks(state, project_root, generic_fix, emitter)
                            continue
                    else:
                        emitter.activity_update("Intent verification passed")

                # Run removal verification if applicable
                if state.problem.removal_verification:
                    removal_result, removal_details = await _verify_removal(
                        state, project_root, claude, emitter
                    )
                    if removal_result == "REMOVAL_INCOMPLETE":
                        emitter.log_message("WARNING", f"Removal incomplete: {removal_details}")
                        # Create additional subtask to complete removal
                        additional_subtasks = [("Complete removal of specified items", "All removal_verification items are gone")]
                        await _amend_plan_with_subtasks(state, project_root, additional_subtasks, emitter)
                        continue  # Continue loop to execute new subtask
                    else:
                        emitter.activity_update("Removal verification passed")

                break
            elif result_type == "GAPS_ADDRESSABLE":
                emitter.activity_update(f"Gaps found, adding {len(additional_subtasks)} subtasks")
                await _amend_plan_with_subtasks(state, project_root, additional_subtasks, emitter)
                # Continue loop to execute new subtasks
                continue
            else:  # GAPS_UNADDRESSABLE
                raise DecomposeError(
                    "Parent task objectives cannot be met: fundamental gaps exist"
                )

        if failed_subtask:
            replan_attempts += 1
            if replan_attempts > MAX_REPLAN_ATTEMPTS:
                raise DecomposeError(
                    f"Subtask failed after {MAX_REPLAN_ATTEMPTS} re-planning attempts: "
                    f"{failed_subtask.description}\nReason: {failed_subtask.failure_reason}"
                )

            emitter.activity_update(f"Re-planning attempt {replan_attempts}/{MAX_REPLAN_ATTEMPTS}...")
            emitter.replan_started(
                state.task_id,
                failed_subtask.description,
                replan_attempts,
                MAX_REPLAN_ATTEMPTS,
            )
            await _replan_subtasks(state, project_root, claude, failed_subtask, emitter)

    state.status = Status.COMPLETED


async def _create_initial_subtasks(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter",
) -> None:
    """Create initial subtask decomposition with review."""
    # Get subtask count hint (stored in max_verification_attempts during magnitude phase)
    subtask_count = state.execution.max_verification_attempts
    if subtask_count < 2 or subtask_count > 10:
        subtask_count = 5
    # Reset the field to its proper default
    state.execution.max_verification_attempts = 3

    review_iterations = 0
    rejection_feedback = ""

    while review_iterations < MAX_REVIEW_ITERATIONS:
        review_iterations += 1

        # Build prompt (include rejection feedback if this is a retry)
        prompt = DECOMPOSE_TASK.format(
            epic_context=EPIC_EXECUTION_CONTEXT,
            atomicity_examples=ATOMICITY_EXAMPLES,
            problem_description=state.problem.description,
            requirements=format_requirements(state.problem.requirements),
            solution_approach=state.research.solution_approach,
            subtask_count=subtask_count,
        )

        if rejection_feedback:
            prompt += f"\n\nPREVIOUS ATTEMPT REJECTED:\n{rejection_feedback}\n\nCreate a revised decomposition that addresses these issues."

        emitter.activity_update(f"Breaking into {subtask_count} subtasks (attempt {review_iterations})...")
        response = await claude.invoke(prompt, continue_session=False)

        subtask_data = parse_subtasks(response.result)
        if not subtask_data:
            raise DecomposeError("Failed to parse subtasks from Claude response")

        # Temporarily store subtasks for review
        state.subtasks = []
        descriptions = [d for d, _ in subtask_data]
        for i, (description, verification) in enumerate(subtask_data):
            siblings = [d for j, d in enumerate(descriptions) if j != i]
            subtask_state = create_subtask_state(state, description, siblings, verification)
            subtask_entry = SubtaskState(
                task_id=subtask_state.task_id,
                description=description,
                status=Status.PENDING,
                embedded_state=subtask_state,
                verification_criteria=verification,
            )
            state.subtasks.append(subtask_entry)

        # Review the decomposition
        approved, feedback = await review_decomposition(state, project_root, claude, emitter)

        if approved:
            emitter.activity_update(f"Created {len(subtask_data)} subtasks (approved on attempt {review_iterations})")
            save_state(state, project_root)
            return

        rejection_feedback = feedback
        emitter.activity_update("Decomposition rejected, retrying...")
        state.subtasks = []  # Clear for retry

    raise DecomposeReviewError(
        f"Decomposition rejected after {MAX_REVIEW_ITERATIONS} attempts. "
        f"Last feedback: {rejection_feedback}"
    )


async def _plan_all_recursively(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter",
) -> None:
    """
    Recursively run magnitude + decomposition for all subtasks before execution.

    After this completes:
    - SMALL subtasks: phase=EXECUTE
    - LARGE subtasks: phase=DECOMPOSE, subtasks[] populated
    """
    for i, sub in enumerate(state.subtasks):
        if sub.status != Status.PENDING:
            continue
        embedded = sub.embedded_state
        if embedded is None or embedded.magnitude is not None:
            continue  # Already planned or invalid

        # Emit planning event
        emitter.planning_subtask(
            sub.task_id,
            state.task_id,
            sub.description,
            i,
            len(state.subtasks),
        )

        # Run magnitude estimation
        emitter.activity_update(f"Planning [{i+1}/{len(state.subtasks)}]: {sub.description[:50]}...")
        await run_magnitude(embedded, project_root, claude, emitter)
        save_state(state, project_root)

        if embedded.magnitude == Magnitude.LARGE:
            # Decompose this subtask
            emitter.activity_update("LARGE: decomposing into subtasks")
            await _create_initial_subtasks(embedded, project_root, claude, emitter)
            save_state(state, project_root)

            # Recurse into children
            await _plan_all_recursively(embedded, project_root, claude, emitter)
        else:
            emitter.activity_update("SMALL: ready for execution")


async def _replan_subtasks(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    failed_subtask: SubtaskState,
    emitter: "EventEmitter",
) -> None:
    """Re-plan subtasks after a failure."""
    completed = [s.description for s in state.subtasks if s.status == Status.COMPLETED]
    remaining = [s.description for s in state.subtasks
                 if s.status not in (Status.COMPLETED, Status.FAILED)]

    # Write large content to temp files to avoid command line length limits
    solution_approach_file = write_temp_file(
        project_root, "solution_approach.md", state.research.solution_approach
    )
    failure_reason_file = write_temp_file(
        project_root, "failure_reason.txt", failed_subtask.failure_reason
    )

    prompt = REPLAN_SUBTASKS.format(
        problem_description=state.problem.description,
        solution_approach_file=solution_approach_file,
        failed_subtask_description=failed_subtask.description,
        failure_reason_file=failure_reason_file,
        completed_subtasks="\n".join(f"- {d}" for d in completed) if completed else "(none)",
        remaining_subtasks="\n".join(f"- {d}" for d in remaining) if remaining else "(none)",
    )

    response = await claude.invoke(prompt, continue_session=False)  # Fresh session - all context in prompt

    new_subtask_data = parse_subtasks(response.result, section_marker="REVISED_SUBTASKS:")
    if not new_subtask_data:
        raise DecomposeError("Failed to parse revised subtasks from Claude response")

    # Filter out subtasks that are semantically similar to already-completed work
    filtered_subtask_data = []
    for description, verification in new_subtask_data:
        if _is_semantically_similar(description, completed):
            emitter.log_message("DEBUG", f"Skipping duplicate subtask: {description[:50]}...")
        else:
            filtered_subtask_data.append((description, verification))

    if not filtered_subtask_data:
        emitter.log_message("WARNING", "All re-planned subtasks were duplicates of completed work")
        # Keep at least one subtask to avoid infinite loops
        filtered_subtask_data = new_subtask_data[:1]

    emitter.activity_update(f"Re-planned: {len(filtered_subtask_data)} new subtasks (filtered from {len(new_subtask_data)})")

    # Remove failed and pending subtasks, keep completed ones
    state.subtasks = [s for s in state.subtasks if s.status == Status.COMPLETED]

    # Add new subtasks (embedded in parent)
    descriptions = [d for d, _ in filtered_subtask_data]
    for i, (description, verification) in enumerate(filtered_subtask_data):
        siblings = [d for j, d in enumerate(descriptions) if j != i]
        subtask_state = create_subtask_state(state, description, siblings, verification)

        subtask_entry = SubtaskState(
            task_id=subtask_state.task_id,
            description=description,
            status=Status.PENDING,
            embedded_state=subtask_state,
            verification_criteria=verification,
        )
        state.subtasks.append(subtask_entry)

    # Save parent state (includes all embedded subtasks)
    save_state(state, project_root)


async def _verify_parent_objectives(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
) -> Tuple[str, List[Tuple[str, str]]]:
    """
    Verify parent task objectives are met after all subtasks complete.

    Returns:
        Tuple of (result_type, additional_subtasks)
        - result_type: "OBJECTIVES_MET", "GAPS_ADDRESSABLE", "GAPS_UNADDRESSABLE"
        - additional_subtasks: List of (description, verification) for GAPS_ADDRESSABLE
    """
    completed = [s.description for s in state.subtasks if s.status == Status.COMPLETED]

    # Write solution approach to temp file to avoid command line length limits
    solution_approach_file = write_temp_file(
        project_root, "solution_approach.md", state.research.solution_approach
    )

    prompt = PARENT_VERIFY.format(
        problem_description=state.problem.description,
        requirements=format_requirements(state.problem.requirements),
        solution_approach_file=solution_approach_file,
        completed_subtasks="\n".join(f"- {d}" for d in completed) if completed else "(none)",
        verification_criteria=state.verification_criteria or "(none specified)",
    )

    response = await claude.invoke(prompt, continue_session=False)  # Fresh session - all context in prompt
    return _parse_parent_verify_response(response.result)


def _parse_parent_verify_response(response: str) -> Tuple[str, List[Tuple[str, str]]]:
    """Parse PARENT_VERIFY response to extract result and additional subtasks.

    Note: This function does not log because it lacks emitter access.
    Callers are responsible for error handling.
    """
    # Look for RESULT: line
    result_match = re.search(
        r"RESULT:\s*(OBJECTIVES_MET|GAPS_ADDRESSABLE|GAPS_UNADDRESSABLE)",
        response,
        re.IGNORECASE,
    )
    if not result_match:
        # Default to unaddressable if parse fails
        return ("GAPS_UNADDRESSABLE", [])

    result_type = result_match.group(1).upper()

    if result_type == "GAPS_ADDRESSABLE":
        # Parse ADDITIONAL_SUBTASKS section using existing parse_subtasks logic
        subtasks = parse_subtasks(response, section_marker="ADDITIONAL_SUBTASKS:")
        if not subtasks:
            return ("GAPS_UNADDRESSABLE", [])
        return (result_type, subtasks)

    return (result_type, [])


async def _amend_plan_with_subtasks(
    state: EpicState,
    project_root: Path,
    new_subtask_data: List[Tuple[str, str]],
    emitter: "EventEmitter",
) -> None:
    """Add additional subtasks to address gaps in parent objectives."""
    # Include completed subtasks in sibling context
    completed_descriptions = [s.description for s in state.subtasks if s.status == Status.COMPLETED]

    # Filter out subtasks that are semantically similar to already-completed work
    filtered_subtask_data = []
    for description, verification in new_subtask_data:
        if _is_semantically_similar(description, completed_descriptions):
            emitter.log_message("DEBUG", f"Skipping duplicate amendment: {description[:50]}...")
        else:
            filtered_subtask_data.append((description, verification))

    if not filtered_subtask_data:
        emitter.log_message("INFO", "All amendment subtasks were duplicates of completed work - skipping")
        return

    emitter.activity_update(f"Amending plan with {len(filtered_subtask_data)} additional subtasks (filtered from {len(new_subtask_data)})")

    # Add new subtasks (embedded in parent)
    descriptions = [d for d, _ in filtered_subtask_data]

    for i, (description, verification) in enumerate(filtered_subtask_data):
        siblings = [d for j, d in enumerate(descriptions) if j != i]
        siblings.extend(completed_descriptions)

        subtask_state = create_subtask_state(state, description, siblings, verification)

        subtask_entry = SubtaskState(
            task_id=subtask_state.task_id,
            description=description,
            status=Status.PENDING,
            embedded_state=subtask_state,
            verification_criteria=verification,
        )
        state.subtasks.append(subtask_entry)

    save_state(state, project_root)


def parse_subtasks(
    response: str,
    section_marker: str = "SUBTASKS:",
) -> List[Tuple[str, str]]:
    """
    Parse subtask list from SUBTASKS: format.

    Returns list of (description, verification_criteria) tuples.
    Format: "1. description | VERIFY: criteria" or just "1. description"
    """
    subtasks = []
    in_subtasks = False

    for line in response.split("\n"):
        line = line.strip()
        # Strip markdown formatting (bold, headers) before checking section marker
        clean_line = line.lstrip("*#").rstrip("*").strip()
        if clean_line.upper().startswith(section_marker.upper()):
            in_subtasks = True
            continue
        if in_subtasks:
            # Match numbered items: "1. description" or "- description"
            match = re.match(r"^\d+\.\s*(.+)$", line)
            if not match and line.startswith("-"):
                content = line[1:].strip()
            elif match:
                content = match.group(1).strip()
            else:
                continue

            # Parse verification criteria if present
            if " | VERIFY:" in content.upper():
                # Case-insensitive split
                idx = content.upper().find(" | VERIFY:")
                description = content[:idx].strip()
                verification = content[idx + len(" | VERIFY:"):].strip()
            elif "|VERIFY:" in content.upper():
                idx = content.upper().find("|VERIFY:")
                description = content[:idx].strip()
                verification = content[idx + len("|VERIFY:"):].strip()
            else:
                description = content
                verification = ""

            subtasks.append((description, verification))

    return subtasks


async def _verify_against_intent(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter",
) -> Tuple[str, str, List[Tuple[str, str]]]:
    """
    Verify implementation fulfills original user intent (WHY, not just WHAT).

    Runs in fresh Claude session after parent verification passes.
    This catches semantic drift where code works but doesn't fulfill the motivation.

    Returns:
        Tuple of (result_type, details, fix_subtasks) where:
        - result_type: "INTENT_VERIFIED" or "INTENT_CONCERN"
        - details: Full response text
        - fix_subtasks: List of (description, verification) tuples for INTENT_CONCERN
    """
    emitter.activity_update("Verifying implementation against original intent...")

    # Build implementation summary from completed subtasks
    completed = [s.description for s in state.subtasks if s.status == Status.COMPLETED]
    implementation_summary = "\n".join(f"- {d}" for d in completed) if completed else "(no subtasks completed)"

    # Get git diff summary
    import subprocess
    try:
        # Get diff from branch point
        diff_result = subprocess.run(
            ["git", "diff", "--stat", "main...HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        diff_summary = diff_result.stdout if diff_result.returncode == 0 else "(diff unavailable)"
    except Exception:
        diff_summary = "(diff unavailable)"

    # Format intent fields
    def format_list(items: list[str]) -> str:
        if not items:
            return "(not specified by user)"
        return "\n".join(f"- {item}" for item in items)

    prompt = VERIFY_AGAINST_INTENT.format(
        why_section=state.problem.why_intent or "(not specified by user)",
        negative_cases=format_list(state.problem.negative_cases),
        anti_patterns=format_list(state.problem.anti_patterns),
        what_section=state.problem.description,
        implementation_summary=implementation_summary,
        diff_summary=diff_summary,
    )

    response = await claude.invoke(prompt, continue_session=False)  # Fresh session
    result = response.result.strip()

    # Parse result
    if "INTENT_VERIFIED" in result:
        return ("INTENT_VERIFIED", result, [])
    elif "INTENT_CONCERN" in result:
        # Parse FIX_SUBTASKS section
        fix_subtasks = parse_subtasks(result, section_marker="FIX_SUBTASKS:")
        return ("INTENT_CONCERN", result, fix_subtasks)
    else:
        # If we can't parse, assume verified but log the raw response
        return ("INTENT_VERIFIED", result, [])


async def _verify_removal(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    emitter: "EventEmitter",
) -> Tuple[str, str]:
    """
    Verify removal task - ensure specified items do NOT exist.

    Runs for tasks with removal_verification items.
    Catches cases where content was renamed instead of removed.

    Returns:
        Tuple of (result_type, details) where result_type is:
        - "REMOVAL_VERIFIED" if all items are gone
        - "REMOVAL_INCOMPLETE" if content still exists
    """
    if not state.problem.removal_verification:
        return ("REMOVAL_VERIFIED", "No removal verification required")

    emitter.activity_update("Verifying removal completion...")

    # Build implementation summary from completed subtasks
    completed = [s.description for s in state.subtasks if s.status == Status.COMPLETED]
    implementation_summary = "\n".join(f"- {d}" for d in completed) if completed else "(no subtasks completed)"

    # Get git diff summary
    import subprocess
    try:
        diff_result = subprocess.run(
            ["git", "diff", "--stat", "main...HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        diff_summary = diff_result.stdout if diff_result.returncode == 0 else "(diff unavailable)"
    except Exception:
        diff_summary = "(diff unavailable)"

    should_not_exist = "\n".join(f"- {item}" for item in state.problem.removal_verification)

    prompt = VERIFY_REMOVAL.format(
        should_not_exist=should_not_exist,
        implementation_summary=implementation_summary,
        diff_summary=diff_summary,
    )

    response = await claude.invoke(prompt, continue_session=False)  # Fresh session
    result = response.result.strip()

    # Parse result
    if "REMOVAL_VERIFIED" in result:
        return ("REMOVAL_VERIFIED", result)
    elif "REMOVAL_INCOMPLETE" in result:
        return ("REMOVAL_INCOMPLETE", result)
    else:
        # If we can't parse, assume incomplete to be safe
        return ("REMOVAL_INCOMPLETE", result)


class DecomposeError(Exception):
    """Raised when decomposition fails."""
    pass
