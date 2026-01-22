"""Interactive requirements capture using Rich console (pre-TUI)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text

from .constants import (
    get_conversation_state_output_format,
    get_document_generation_output_format,
    parse_conversation_state,
    parse_document_generation,
)
from .prompts import (
    CAPTURE_FINALIZE,
    CAPTURE_FOLLOWUP,
    CAPTURE_GREETING,
    CAPTURE_INITIAL,
    CAPTURE_REFINE,
)
from .state import REQUIREMENTS_PATH, get_epic_dir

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
            output_format=get_conversation_state_output_format(),
        )
        await conversation_agent.connect()
    except Exception as e:
        console.print(f"[red]Failed to create conversation agent: {e}[/red]")
        return None

    # Create document agent with structured output for document generation
    try:
        document_agent = factory.create_agent(
            model="sonnet",
            output_format=get_document_generation_output_format(),
        )
        await document_agent.connect()
    except Exception as e:
        console.print(f"[red]Failed to create document agent: {e}[/red]")
        await conversation_agent.disconnect()
        return None

    try:
        # Main conversation loop
        result = await _run_conversation_loop(
            conversation_agent, prompt, console, conversation_history
        )
        if result is None:
            return None

        # Finalization: generate document
        doc_content, filename = await _generate_document(document_agent, console)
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
            new_doc_content, new_filename = await _generate_document(document_agent, console)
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
        # Ensure agents are disconnected
        await conversation_agent.disconnect()
        await document_agent.disconnect()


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
                result = await agent.query_structured(prompt)
            except Exception as e:
                console.print(f"[red]Agent error: {e}[/red]")
                return None
            except KeyboardInterrupt:
                console.print("\n[yellow]Aborted by user.[/yellow]")
                return None

        message, ready_to_finalize = parse_conversation_state(result)

        # Check for finalization signal
        if ready_to_finalize:
            return True

        # Display agent message if provided
        if message:
            _display_agent_message(console, message)
            conversation_history.append(f"Agent: {message}")

        # Get user input
        user_response = _get_user_input(console)
        if user_response is None:  # User abort
            return None

        conversation_history.append(f"User: {user_response or 'Continue.'}")
        prompt = CAPTURE_FOLLOWUP.format(
            user_response=user_response or "Please proceed with what you have."
        )


async def _generate_document(agent, console: Console) -> tuple[str | None, str | None]:
    """Generate requirements document from conversation.

    Args:
        agent: Connected agent instance with document generation output format
        console: Rich console for output

    Returns:
        Tuple of (doc_content, filename), both may be None on failure
    """
    console.print()
    with console.status("[cyan]Generating requirements document...[/cyan]", spinner="dots"):
        try:
            result = await agent.query_structured(CAPTURE_FINALIZE)
        except Exception as e:
            console.print(f"[red]Agent error: {e}[/red]")
            return None, None

    filename, content = parse_document_generation(result)

    if not content:
        console.print("[yellow]Warning: Empty document content received.[/yellow]")
        return None, None

    if not filename:
        filename = _generate_filename("requirements")

    return content, filename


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
