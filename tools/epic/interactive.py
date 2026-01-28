"""Interactive requirements capture using Rich console (pre-TUI)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text

from .schemas import get_output_format
from .state import REQUIREMENTS_PATH, get_epic_dir

# --- Schemas (single-use, co-located) ---


class ConversationState(BaseModel):
    """State of interactive requirements capture conversation."""

    ready_to_finalize: bool = Field(description="True when ready to generate document")
    message: str | None = Field(default=None, description="Question for the user")


class DocumentGeneration(BaseModel):
    """Generated requirements document."""

    filename: str = Field(description="Filename in format epic_<slug>_requirements.md")
    content: str = Field(description="Full markdown document content")


# --- Prompts (single-use, co-located) ---

# Used when no problem description provided - start fresh
CAPTURE_GREETING = """You are an agent helping to plan and execute a software task.

EPIC CAPABILITIES (do not ask the user about these - they are automatic):
- Build validation: Epic runs `please build` automatically after implementation
- Linting: Epic runs `please lint` automatically to check code quality
- Testing: Epic runs `please test` automatically to verify correctness
- Iteration: If build/lint/test fails, epic automatically attempts fixes

Your job is to have a conversation with the user to understand their task:
1. WHAT - What they want to accomplish (the problem/task description)
2. WHY - The motivation, business value, or problem being solved
3. SUCCESS CRITERIA - Specific, verifiable conditions that define completion
4. NEGATIVE CASES - What outcomes would mean FAILURE even if code compiles and tests pass
5. ANTI-PATTERNS - What would a "technically correct but wrong" implementation look like

Ask focused questions one at a time. Be conversational but efficient.
Don't ask about implementation details or testing infrastructure - focus on requirements and outcomes.
Never ask if tests exist or how to run them - epic handles this automatically.

IMPORTANT: After understanding the basic WHAT/WHY, ask about negative cases and anti-patterns:
- "What outcomes would indicate this task FAILED even if the code compiles and tests pass?"
- "What would a technically correct but wrong implementation look like?"

For tasks involving REMOVAL or DELETION of code/features, also ask:
- "Why does this code/feature exist currently? What problem was it solving?"
- "After completion, what should NOT exist in any form?"

Start by greeting the user and briefly explaining that epic will handle build/lint/test automatically, then ask what they want to accomplish. If they ask how epic works, explain the automatic verification process."""

# Used when problem description already provided via CLI argument
CAPTURE_INITIAL = """You are helping create a requirements document for a software task.

EPIC CAPABILITIES (do not ask the user about these - they are automatic):
- Build validation: Epic runs `please build` automatically after implementation
- Linting: Epic runs `please lint` automatically to check code quality
- Testing: Epic runs `please test` automatically to verify correctness
- Iteration: If build/lint/test fails, epic automatically attempts fixes

USER'S INITIAL DESCRIPTION:
{problem_description}

Your job is to have a conversation with the user to understand:
1. WHY - The motivation, business value, or problem being solved
2. WHAT - The concrete deliverables and scope
3. SUCCESS CRITERIA - Specific, verifiable conditions that define completion
4. NEGATIVE CASES - What outcomes would mean FAILURE even if code compiles and tests pass
5. ANTI-PATTERNS - What would a "technically correct but wrong" implementation look like

Ask focused questions one at a time. Be conversational but efficient.
Don't ask about implementation details or testing infrastructure - focus on requirements and outcomes.
Never ask if tests exist or how to run them - epic handles this automatically.

IMPORTANT: After understanding the basic WHAT/WHY, ask about negative cases and anti-patterns:
- "What outcomes would indicate this task FAILED even if the code compiles and tests pass?"
- "What would a technically correct but wrong implementation look like?"

For tasks involving REMOVAL or DELETION of code/features, also ask:
- "Why does this code/feature exist currently? What problem was it solving?"
- "After completion, what should NOT exist in any form?"

Start by asking about the WHY - what problem is being solved or what value will this provide?"""

CAPTURE_FOLLOWUP = """The user responded:

{user_response}

Continue the conversation. Ask follow-up questions to clarify:
- WHY (motivation/business value) - if not yet clear
- WHAT (concrete deliverables) - if not yet clear
- SUCCESS CRITERIA (how to verify completion) - if not yet clear"""

# Used when user rejects the generated document and provides feedback
CAPTURE_REFINE = """The user reviewed the requirements document you generated but it doesn't match their intentions.

USER'S FEEDBACK:
{user_feedback}

Continue the conversation to understand what needs to change. Ask clarifying questions if needed.
The goal is to refine the requirements until the user is satisfied."""

CAPTURE_FINALIZE = """Based on the following conversation, create a requirements document.

CONVERSATION TRANSCRIPT:
{conversation_transcript}

---

Create a markdown document with this structure:
1. A descriptive title based on the task
2. WHY section - motivation and value
3. WHAT section - concrete deliverables
4. SUCCESS CRITERIA section - checkboxes with verifiable conditions (state-based, not action-based)
5. NEGATIVE CASES section - what outcomes would mean FAILURE even if code works
6. ANTI-PATTERNS section - what would be "technically correct but wrong"

If the user mentioned removal/deletion tasks, also include:
7. REMOVAL VERIFICATION section - what should NOT exist in any form after completion

IMPORTANT for Success Criteria:
- Frame criteria as OBSERVABLE END STATE, not actions
- Bad: "Remove BACKWARD COMPATIBILITY SECTION from fds.h"
- Good: "grep 'typedef.*FDS_tid' fds.h returns nothing"
- Good: "The ONLY way to use these types is via fds::tid, fds::val"

Also generate a filename in the format: epic_<short-slug>_requirements.md
The slug should be 2-4 words capturing the essence of the task.

The document content should follow this structure:
# <Title>

## Why
<motivation and business value>

## What
<concrete deliverables and scope>

## Success Criteria
- [ ] <specific verifiable observable state 1>
- [ ] <specific verifiable observable state 2>
- [ ] <specific verifiable observable state 3>

## Negative Cases (What Would Mean Failure)
<even if code compiles and tests pass, these outcomes indicate failure>
- <outcome 1>
- <outcome 2>

## Anti-Patterns (Technically Correct But Wrong)
<implementations that satisfy the literal request but miss the intent>
- <anti-pattern 1>
- <anti-pattern 2>

If this is a removal task, also include:
## Removal Verification
After completion, these should NOT exist in any form:
- <specific content/functionality that must be gone>"""

if TYPE_CHECKING:
    from .agent import AgentFactory


@dataclass
class CapturedRequirements:
    """Result of interactive requirements capture."""

    problem_description: str
    requirements_doc_path: str
    doc_content: str


async def run_interactive_capture(
    project_root: Path,
    initial_problem: str | None,
    factory: AgentFactory,
) -> CapturedRequirements | None:
    """
    Run interactive requirements capture session with Rich CLI output.

    This provides a Claude Code-like interactive experience for gathering
    requirements before switching to TUI mode for execution.

    Args:
        project_root: Project root directory
        initial_problem: Optional initial problem description from CLI
        factory: AgentFactory for creating agents (metrics accumulated automatically)

    Returns:
        CapturedRequirements if successful, None if user aborted
    """
    console = Console()

    # Welcome banner
    console.print()
    console.print(
        Panel.fit(
            "[bold cyan]Epic Requirements Capture[/bold cyan]\n"
            "[dim]Interactive session to define your task[/dim]",
            border_style="cyan",
        )
    )
    console.print()

    # Choose initial prompt
    if initial_problem:
        prompt = CAPTURE_INITIAL.format(problem_description=initial_problem)
    else:
        prompt = CAPTURE_GREETING

    conversation_history: list[str] = []

    # Create conversation agent with structured output for conversation state
    # Metrics are accumulated in the shared AgentMetrics via the factory
    try:
        conversation_agent = factory.create_agent(
            model="sonnet",
            output_format=get_output_format(ConversationState),
        )
        await conversation_agent.connect()
    except Exception as e:
        console.print(f"[red]Failed to create conversation agent: {e}[/red]")
        return None

    # Create document agent with structured output for document generation
    try:
        document_agent = factory.create_agent(
            model="sonnet",
            output_format=get_output_format(DocumentGeneration),
        )
        await document_agent.connect()
    except Exception as e:
        console.print(f"[red]Failed to create document agent: {e}[/red]")
        try:
            await conversation_agent.disconnect()
        except Exception as disconnect_err:
            conversation_agent.config.events.log_message(
                "WARNING",
                f"Exception during agent disconnect: {type(disconnect_err).__name__}: {disconnect_err}",
            )
        return None

    try:
        # Main conversation loop
        result = await _run_conversation_loop(
            conversation_agent, prompt, console, conversation_history
        )
        if result is None:
            return None

        # Finalization: generate document
        doc_content, filename = await _generate_document(
            document_agent, console, conversation_history
        )
        if doc_content is None or filename is None:
            return None

        # Document approval loop
        while True:
            _display_document(console, doc_content, filename)

            console.print("[yellow]Does this document match your intentions?[/yellow]")
            approval = Prompt.ask(
                "[green bold]You[/green bold]",
                choices=["yes", "no", "y", "n"],
                default="yes",
            )

            if approval in ("yes", "y"):
                break

            # User rejected - get feedback and refine
            console.print("[yellow]Please describe what needs to change:[/yellow]")
            feedback = _get_user_input(console)
            if feedback is None:
                return None
            if not feedback:
                continue  # No feedback given, show document again

            # Refinement conversation
            refine_prompt = CAPTURE_REFINE.format(user_feedback=feedback)
            result = await _run_conversation_loop(
                conversation_agent, refine_prompt, console, conversation_history
            )
            if result is None:
                return None

            # Regenerate document
            new_doc_content, new_filename = await _generate_document(
                document_agent, console, conversation_history
            )
            if new_doc_content:
                doc_content = new_doc_content
                if new_filename:
                    filename = new_filename

        # Extract problem description from document or conversation
        problem_description = initial_problem or _extract_title(doc_content)
        if not problem_description and conversation_history:
            for entry in conversation_history:
                if entry.startswith("User: ") and len(entry) > 10:
                    problem_description = entry[6:].strip()[:200]
                    break

        if not problem_description:
            problem_description = "Task from interactive capture"

        # Write to deterministic path for reproducible state
        get_epic_dir(project_root)  # Ensure .epic/ exists
        doc_path = project_root / REQUIREMENTS_PATH
        doc_path.write_text(doc_content, encoding="utf-8")

        console.print()
        console.print(f"[green]Requirements document written to:[/green] {REQUIREMENTS_PATH}")
        console.print()
        console.print(
            Panel.fit(
                "[bold green]Requirements captured successfully![/bold green]\n"
                "[dim]Switching to TUI mode for execution...[/dim]",
                border_style="green",
            )
        )
        console.print()

        # Metrics are accumulated in the shared AgentMetrics via the factory
        # No need to extract and return them - caller accesses factory.metrics
        return CapturedRequirements(
            problem_description=problem_description,
            requirements_doc_path=REQUIREMENTS_PATH,
            doc_content=doc_content,
        )
    finally:
        # Ensure agents are disconnected (log errors during cleanup)
        try:
            await conversation_agent.disconnect()
        except Exception as e:
            conversation_agent.config.events.log_message(
                "WARNING",
                f"Exception during agent disconnect: {type(e).__name__}: {e}",
            )
        try:
            await document_agent.disconnect()
        except Exception as e:
            document_agent.config.events.log_message(
                "WARNING",
                f"Exception during agent disconnect: {type(e).__name__}: {e}",
            )


async def _run_conversation_loop(
    agent,
    initial_prompt: str,
    console: Console,
    conversation_history: list[str],
) -> bool | None:
    """Run conversation loop until ready_to_finalize or user abort.

    Args:
        agent: Connected agent instance with conversation state output format
        initial_prompt: First prompt to send
        console: Rich console for output
        conversation_history: List to append conversation entries to

    Returns:
        True if ready to finalize, None if user aborted
    """
    prompt = initial_prompt

    while True:
        # Show thinking indicator
        with console.status("[cyan]Agent is thinking...[/cyan]", spinner="dots"):
            try:
                result = await agent.query(prompt)
            except Exception as e:
                console.print(f"[red]Agent error: {e}[/red]")
                return None
            except KeyboardInterrupt:
                console.print("\n[yellow]Aborted by user.[/yellow]")
                return None

        state = ConversationState.model_validate(result)

        # Check for finalization signal
        if state.ready_to_finalize:
            return True

        # Display agent message if provided
        if state.message:
            _display_agent_message(console, state.message)
            conversation_history.append(f"Agent: {state.message}")

        # Get user input
        user_response = _get_user_input(console)
        if user_response is None:  # User abort
            return None

        conversation_history.append(f"User: {user_response or 'Continue.'}")
        prompt = CAPTURE_FOLLOWUP.format(
            user_response=user_response or "Please proceed with what you have."
        )


async def _generate_document(
    agent, console: Console, conversation_history: list[str]
) -> tuple[str | None, str | None]:
    """Generate requirements document from conversation.

    Args:
        agent: Connected agent instance with document generation output format
        console: Rich console for output
        conversation_history: List of conversation entries (e.g., "Agent: ...", "User: ...")

    Returns:
        Tuple of (doc_content, filename), both may be None on failure
    """
    console.print()
    conversation_transcript = "\n".join(conversation_history)
    prompt = CAPTURE_FINALIZE.format(conversation_transcript=conversation_transcript)
    with console.status("[cyan]Generating requirements document...[/cyan]", spinner="dots"):
        try:
            result = await agent.query(prompt)
        except Exception as e:
            console.print(f"[red]Agent error: {e}[/red]")
            return None, None

    doc = DocumentGeneration.model_validate(result)

    if not doc.content:
        console.print("[yellow]Warning: Empty document content received.[/yellow]")
        return None, None

    filename = doc.filename if doc.filename else _generate_filename("requirements")

    return doc.content, filename


def _display_agent_message(console: Console, message: str) -> None:
    """Display an agent message with styling."""
    console.print()
    console.print("[cyan bold]Agent:[/cyan bold]")
    # Wrap in panel for visual distinction
    console.print(Text(message, style="none"))
    console.print()


def _get_user_input(console: Console) -> str | None:
    """
    Get user input with multiline support via backslash continuation.

    Returns None if user sends Ctrl+C/Ctrl+D to abort.
    """
    lines: list[str] = []
    prompt_text = "[green bold]You[/green bold]"
    continuation_prompt = "[dim]...[/dim]"

    try:
        while True:
            current_prompt = prompt_text if not lines else continuation_prompt
            line = console.input(f"{current_prompt} ")

            if line.endswith("\\"):
                # Continuation - remove backslash and continue
                lines.append(line[:-1])
            else:
                lines.append(line)
                break

        return "\n".join(lines)
    except (KeyboardInterrupt, EOFError):
        console.print("\n[yellow]Aborted by user.[/yellow]")
        return None


def _display_document(console: Console, content: str, filename: str) -> None:
    """Display the requirements document for approval."""
    console.print()
    console.print(
        Panel(
            Markdown(content),
            title="[bold]Requirements Document[/bold]",
            subtitle=f"[dim]{filename}[/dim]",
            border_style="magenta",
            expand=True,
        )
    )
    console.print()


def _generate_filename(problem_description: str) -> str:
    """Generate a filename from problem description."""
    words = re.findall(r"\b[a-z]+\b", problem_description.lower())
    stop_words = {
        "the",
        "a",
        "an",
        "to",
        "for",
        "and",
        "or",
        "in",
        "on",
        "of",
        "is",
        "it",
        "this",
        "that",
    }
    words = [w for w in words if w not in stop_words][:4]
    slug = "-".join(words) if words else "requirements"
    return f"epic_{slug}_requirements.md"


def _extract_title(doc_content: str) -> str | None:
    """Extract title from markdown document (first # heading)."""
    if not doc_content:
        return None
    match = re.search(r"^#\s+(.+)$", doc_content, re.MULTILINE)
    if match:
        return match.group(1).strip()
    return None
