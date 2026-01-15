"""Phase 0: Requirements capture - interactive document creation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from ..event_emitter import EventEmitter

from ..claude_client import ClaudeClient
from ..prompts import CAPTURE_GREETING, CAPTURE_INITIAL, CAPTURE_FOLLOWUP, CAPTURE_FINALIZE
from ..state import EpicState, Phase


async def run_requirements_capture(
    state: EpicState,
    project_root: Path,
    claude: ClaudeClient,
    user_input_fn: Callable[[str], str],
    user_output_fn: Callable[[str], None],
    emitter: "EventEmitter",
) -> None:
    """
    Phase 0: Requirements Capture

    Interactive multi-turn conversation to create a requirements document.
    Gathers problem description (if not provided) and requirements.
    Produces a markdown file with WHY, WHAT, and success criteria.
    """
    emitter.activity_update("Phase 0: Requirements Capture")

    # Choose initial prompt based on whether we have a problem description
    if state.problem.description:
        prompt = CAPTURE_INITIAL.format(problem_description=state.problem.description)
    else:
        prompt = CAPTURE_GREETING

    continue_session = False
    conversation_history: list[str] = []  # Track for extracting problem description

    while True:
        emitter.activity_update("Invoking Claude Code...")
        response = await claude.invoke(prompt, continue_session=continue_session)
        continue_session = True

        result = response.result.strip()

        # Check if agent wants to finalize
        if "READY_TO_FINALIZE" in result:
            emitter.activity_update("Agent ready to finalize document")
            break

        # Extract message for user
        message = parse_agent_message(result)
        if message:
            user_output_fn(f"\n{message}\n")
            conversation_history.append(f"Agent: {message}")
            user_response = user_input_fn("> ")
            if not user_response:
                # Empty input in TUI means abort or use default
                user_response = "Please proceed with what you have."
            conversation_history.append(f"User: {user_response}")
            prompt = CAPTURE_FOLLOWUP.format(user_response=user_response)
        else:
            # Unexpected format, show raw and continue
            emitter.log_message("WARNING", "Unexpected response format")
            user_output_fn(f"\n{result}\n")
            conversation_history.append(f"Agent: {result}")
            user_response = user_input_fn("> ")
            conversation_history.append(f"User: {user_response or 'Continue.'}")
            prompt = CAPTURE_FOLLOWUP.format(user_response=user_response or "Continue.")

    # Finalization: generate document and get approval
    emitter.activity_update("Generating requirements document")
    response = await claude.invoke(CAPTURE_FINALIZE, continue_session=True)
    result = response.result.strip()

    # Parse document content and filename
    doc_content, filename = parse_document(result)

    if not doc_content:
        emitter.log_message("WARNING", "Failed to parse document, using raw response")
        doc_content = result
        filename = generate_filename(state.problem.description)

    # Show document to user for approval
    user_output_fn("\n" + "=" * 60 + "\n")
    user_output_fn("REQUIREMENTS DOCUMENT:\n")
    user_output_fn("=" * 60 + "\n")
    user_output_fn(doc_content)
    user_output_fn("\n" + "=" * 60 + "\n")
    user_output_fn(f"Filename: {filename}\n")
    user_output_fn("\nDoes this document match your intentions? (yes/no/edit)\n")

    while True:
        approval = user_input_fn("> ").strip().lower()
        if not approval:
            approval = "yes"  # Default to yes in TUI

        if approval in ("yes", "y"):
            break
        elif approval in ("no", "n"):
            user_output_fn("Please describe what needs to change:\n")
            feedback = user_input_fn("> ")
            if feedback:
                prompt = f"The user wants changes to the document:\n\n{feedback}\n\nPlease regenerate the document with these changes."
                response = await claude.invoke(prompt, continue_session=True)
                doc_content, new_filename = parse_document(response.result.strip())
                if new_filename:
                    filename = new_filename
                user_output_fn("\n" + "=" * 60 + "\n")
                user_output_fn("UPDATED DOCUMENT:\n")
                user_output_fn("=" * 60 + "\n")
                user_output_fn(doc_content or response.result.strip())
                user_output_fn("\n" + "=" * 60 + "\n")
                user_output_fn("\nDoes this document match your intentions? (yes/no/edit)\n")
        elif approval == "edit":
            user_output_fn("Please provide your edits or additional requirements:\n")
            edits = user_input_fn("> ")
            if edits:
                prompt = f"User edits:\n\n{edits}\n\nIncorporate these into the document."
                response = await claude.invoke(prompt, continue_session=True)
                doc_content, new_filename = parse_document(response.result.strip())
                if new_filename:
                    filename = new_filename
                user_output_fn("\n" + "=" * 60 + "\n")
                user_output_fn("UPDATED DOCUMENT:\n")
                user_output_fn("=" * 60 + "\n")
                user_output_fn(doc_content or response.result.strip())
                user_output_fn("\n" + "=" * 60 + "\n")
                user_output_fn("\nDoes this document match your intentions? (yes/no/edit)\n")
        else:
            user_output_fn("Please answer yes, no, or edit:\n")

    # Extract problem description from document title if not already set
    if not state.problem.description:
        title = extract_title(doc_content)
        if title:
            state.problem.description = title
            emitter.activity_update(f"Problem description set from document: {title}")
        elif conversation_history:
            # Fallback: use first substantive user response
            for entry in conversation_history:
                if entry.startswith("User: ") and len(entry) > 10:
                    state.problem.description = entry[6:].strip()[:200]
                    break

    # Write document to file
    doc_path = project_root / filename
    doc_path.write_text(doc_content, encoding="utf-8")
    state.problem.requirements_document_path = filename
    emitter.activity_update(f"Requirements document written to {filename}")

    # Advance to next phase
    state.phase = Phase.SETUP
    emitter.activity_update("Requirements capture complete")


def parse_agent_message(response: str) -> str | None:
    """Extract message from agent response."""
    # Look for MESSAGE: prefix
    match = re.search(r"MESSAGE:\s*(.+?)(?:\n\n|READY_TO_FINALIZE|$)", response, re.DOTALL)
    if match:
        return match.group(1).strip()
    # If no prefix, treat whole response as message (unless it's a control signal)
    if "READY_TO_FINALIZE" not in response:
        return response.strip()
    return None


def parse_document(response: str) -> tuple[str | None, str | None]:
    """Extract document content and filename from response."""
    content = None
    filename = None

    # Look for FILENAME: line
    filename_match = re.search(r"FILENAME:\s*(\S+\.md)", response)
    if filename_match:
        filename = filename_match.group(1)

    # Look for document content between markers
    doc_match = re.search(r"```markdown\n(.+?)```", response, re.DOTALL)
    if doc_match:
        content = doc_match.group(1).strip()
    else:
        # Try DOCUMENT: prefix
        doc_match = re.search(r"DOCUMENT:\s*\n(.+?)(?:\nFILENAME:|$)", response, re.DOTALL)
        if doc_match:
            content = doc_match.group(1).strip()

    return content, filename


def generate_filename(problem_description: str) -> str:
    """Generate a filename from problem description."""
    # Extract key words
    words = re.findall(r"\b[a-z]+\b", problem_description.lower())
    # Filter common words
    stop_words = {"the", "a", "an", "to", "for", "and", "or", "in", "on", "of", "is", "it", "this", "that"}
    words = [w for w in words if w not in stop_words][:4]
    slug = "-".join(words) if words else "requirements"
    return f"epic_{slug}_requirements.md"


def extract_title(doc_content: str) -> str | None:
    """Extract title from markdown document (first # heading)."""
    if not doc_content:
        return None
    match = re.search(r"^#\s+(.+)$", doc_content, re.MULTILINE)
    if match:
        return match.group(1).strip()
    return None
