"""Interactive requirements capture using Rich console (pre-TUI)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text

from .agent import AgentEvents, AgentFactory, AgentMetrics
from .prompts import (
    CAPTURE_FINALIZE,
    CAPTURE_FOLLOWUP,
    CAPTURE_GREETING,
    CAPTURE_INITIAL,
    CAPTURE_REFINE,
)
from .state import REQUIREMENTS_PATH, get_epic_dir


@dataclass
class CapturedRequirements:
    """Result of interactive requirements capture."""

    problem_description: str
    requirements_doc_path: str
    doc_content: str
    # Token metrics from capture session
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    session_count: int = 0


async def run_interactive_capture(
    project_root: Path,
    initial_problem: str | None = None,
) -> CapturedRequirements | None:
    """
    Run interactive requirements capture session with Rich CLI output.

    This provides a Claude Code-like interactive experience for gathering
    requirements before switching to TUI mode for execution.

    Args:
        project_root: Project root directory
        initial_problem: Optional initial problem description from CLI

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

    # Create agent factory with silent events (no receiver)
    try:
        metrics = AgentMetrics()
        events = AgentEvents()  # No receiver = silent mode
        agent_factory = AgentFactory(
            project_root=project_root,
            metrics=metrics,
            events=events,
        )
    except Exception as e:
        console.print(f"[red]Failed to initialize agent factory: {e}[/red]")
        return None

    # Choose initial prompt
    if initial_problem:
        prompt = CAPTURE_INITIAL.format(problem_description=initial_problem)
    else:
        prompt = CAPTURE_GREETING

    conversation_history: list[str] = []

    # Create single agent for entire conversation
    try:
        agent = agent_factory.create_agent(model="sonnet")
        await agent.connect()
    except Exception as e:
        console.print(f"[red]Failed to create agent: {e}[/red]")
        return None

    try:
        # Main conversation loop
        result = await _run_conversation_loop(agent, prompt, console, conversation_history)
        if result is None:
            return None

        # Finalization: generate document
        doc_content, filename = await _generate_document(agent, console)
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
                agent, refine_prompt, console, conversation_history
            )
            if result is None:
                return None

            # Regenerate document
            new_doc_content, new_filename = await _generate_document(agent, console)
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

        # Get metrics from AgentMetrics
        metrics_summary = metrics.get_summary()

        return CapturedRequirements(
            problem_description=problem_description,
            requirements_doc_path=REQUIREMENTS_PATH,
            doc_content=doc_content,
            input_tokens=metrics_summary["input_tokens"],
            output_tokens=metrics_summary["output_tokens"],
            cached_tokens=metrics_summary["cached_tokens"],
            session_count=metrics_summary["session_count"],
        )
    finally:
        # Ensure agent is disconnected
        await agent.disconnect()


async def _run_conversation_loop(
    agent,
    initial_prompt: str,
    console: Console,
    conversation_history: list[str],
) -> bool | None:
    """Run conversation loop until READY_TO_FINALIZE or user abort.

    Args:
        agent: Connected agent instance
        initial_prompt: First prompt to send
        console: Rich console for output
        conversation_history: List to append conversation entries to

    Returns:
        True if reached READY_TO_FINALIZE, None if user aborted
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

        result = result.strip()

        # Check for finalization signal
        if "READY_TO_FINALIZE" in result:
            return True

        # Extract and display agent message
        message = _parse_agent_message(result)
        if message:
            _display_agent_message(console, message)
            conversation_history.append(f"Agent: {message}")
        else:
            _display_agent_message(console, result)
            conversation_history.append(f"Agent: {result}")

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
        agent: Connected agent instance
        console: Rich console for output

    Returns:
        Tuple of (doc_content, filename), both may be None on failure
    """
    console.print()
    with console.status("[cyan]Generating requirements document...[/cyan]", spinner="dots"):
        try:
            result = await agent.query(CAPTURE_FINALIZE)
        except Exception as e:
            console.print(f"[red]Agent error: {e}[/red]")
            return None, None

    result = result.strip()
    doc_content, filename = _parse_document(result)

    if not doc_content:
        # Parsing failed - retry with explicit format reminder
        console.print("[yellow]Warning: Could not parse document format. Retrying...[/yellow]")
        retry_prompt = "Please output the document in the exact format requested: FILENAME: followed by a markdown code block."
        try:
            retry_result = await agent.query(retry_prompt)
            doc_content, filename = _parse_document(retry_result.strip())
        except (Exception, KeyboardInterrupt):
            pass  # Fall through to use raw result

        if not doc_content:
            # Still failed - use raw result but warn user
            console.print("[yellow]Warning: Using raw response as document content.[/yellow]")
            doc_content = result

    if not filename:
        filename = _generate_filename("requirements")

    return doc_content, filename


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


def _parse_agent_message(response: str) -> str | None:
    """Extract message from agent response."""
    # Don't stop at \n\n - agent messages can have multiple paragraphs
    match = re.search(r"MESSAGE:\s*(.+?)(?=READY_TO_FINALIZE|$)", response, re.DOTALL)
    if match:
        return match.group(1).strip()
    if "READY_TO_FINALIZE" not in response:
        return response.strip()
    return None


def _parse_document(response: str) -> tuple[str | None, str | None]:
    """Extract document content and filename from response."""
    content = None
    filename = None

    filename_match = re.search(r"FILENAME:\s*(\S+\.md)", response)
    if filename_match:
        filename = filename_match.group(1)

    # Use greedy match anchored to end of string to handle nested code blocks.
    # The closing ``` should be the last thing in the response (after the markdown block).
    doc_match = re.search(r"```markdown\n(.+)```\s*$", response, re.DOTALL)
    if doc_match:
        content = doc_match.group(1).strip()
    else:
        doc_match = re.search(r"DOCUMENT:\s*\n(.+?)(?:\nFILENAME:|$)", response, re.DOTALL)
        if doc_match:
            content = doc_match.group(1).strip()

    return content, filename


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
