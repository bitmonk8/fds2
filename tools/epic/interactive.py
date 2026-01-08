"""Interactive requirements capture using Rich console (pre-TUI)."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.prompt import Prompt
from rich.text import Text

from .claude_client import ClaudeClient, ClaudeInvocationError
from .prompts import CAPTURE_GREETING, CAPTURE_INITIAL, CAPTURE_FOLLOWUP, CAPTURE_FINALIZE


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
    initial_problem: Optional[str] = None,
) -> Optional[CapturedRequirements]:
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
    console.print(Panel.fit(
        "[bold cyan]Epic Requirements Capture[/bold cyan]\n"
        "[dim]Interactive session to define your task[/dim]",
        border_style="cyan",
    ))
    console.print()

    try:
        claude = ClaudeClient(project_root, emitter=None)
    except Exception as e:
        console.print(f"[red]Failed to initialize Claude client: {e}[/red]")
        return None

    # Choose initial prompt
    if initial_problem:
        prompt = CAPTURE_INITIAL.format(problem_description=initial_problem)
    else:
        prompt = CAPTURE_GREETING

    continue_session = False
    conversation_history: list[str] = []

    # Token and session tracking
    total_input_tokens = 0
    total_output_tokens = 0
    total_cached_tokens = 0
    session_count = 0

    # Main conversation loop
    while True:
        # Show thinking indicator
        with console.status("[cyan]Agent is thinking...[/cyan]", spinner="dots"):
            try:
                response = await claude.invoke(prompt, continue_session=continue_session)
                session_count += 1
            except ClaudeInvocationError as e:
                console.print(f"[red]Claude error: {e}[/red]")
                return None
            except KeyboardInterrupt:
                console.print("\n[yellow]Aborted by user.[/yellow]")
                return None

        # Track tokens
        total_input_tokens += response.input_tokens
        total_output_tokens += response.output_tokens
        total_cached_tokens += response.cached_tokens

        continue_session = True
        result = response.result.strip()

        # Check for finalization signal
        if "READY_TO_FINALIZE" in result:
            break

        # Extract and display agent message
        message = _parse_agent_message(result)
        if message:
            _display_agent_message(console, message)
            conversation_history.append(f"Agent: {message}")

            # Get user input
            user_response = _get_user_input(console)
            if user_response is None:  # User abort
                return None

            conversation_history.append(f"User: {user_response}")
            prompt = CAPTURE_FOLLOWUP.format(user_response=user_response or "Please proceed with what you have.")
        else:
            # Unexpected format - show raw
            _display_agent_message(console, result)
            conversation_history.append(f"Agent: {result}")

            user_response = _get_user_input(console)
            if user_response is None:
                return None

            conversation_history.append(f"User: {user_response or 'Continue.'}")
            prompt = CAPTURE_FOLLOWUP.format(user_response=user_response or "Continue.")

    # Finalization: generate document
    console.print()
    with console.status("[cyan]Generating requirements document...[/cyan]", spinner="dots"):
        try:
            response = await claude.invoke(CAPTURE_FINALIZE, continue_session=True)
            session_count += 1
        except ClaudeInvocationError as e:
            console.print(f"[red]Claude error: {e}[/red]")
            return None

    # Track tokens from finalization
    total_input_tokens += response.input_tokens
    total_output_tokens += response.output_tokens
    total_cached_tokens += response.cached_tokens

    result = response.result.strip()
    doc_content, filename = _parse_document(result)

    if not doc_content:
        doc_content = result
        filename = _generate_filename(initial_problem or "requirements")

    if not filename:
        filename = _generate_filename(initial_problem or "requirements")

    # Document approval loop
    while True:
        _display_document(console, doc_content, filename)

        console.print("[yellow]Does this document match your intentions?[/yellow]")
        approval = Prompt.ask(
            "[green bold]You[/green bold]",
            choices=["yes", "no", "edit", "y", "n"],
            default="yes",
        )

        if approval in ("yes", "y"):
            break
        elif approval in ("no", "n"):
            console.print("[yellow]Please describe what needs to change:[/yellow]")
            feedback = _get_user_input(console)
            if feedback is None:
                return None
            if feedback:
                with console.status("[cyan]Regenerating document...[/cyan]", spinner="dots"):
                    regen_prompt = f"The user wants changes to the document:\n\n{feedback}\n\nPlease regenerate the document with these changes."
                    response = await claude.invoke(regen_prompt, continue_session=True)
                    session_count += 1
                total_input_tokens += response.input_tokens
                total_output_tokens += response.output_tokens
                total_cached_tokens += response.cached_tokens
                doc_content, new_filename = _parse_document(response.result.strip())
                if not doc_content:
                    doc_content = response.result.strip()
                if new_filename:
                    filename = new_filename
        elif approval == "edit":
            console.print("[yellow]Please provide your edits or additional requirements:[/yellow]")
            edits = _get_user_input(console)
            if edits is None:
                return None
            if edits:
                with console.status("[cyan]Incorporating edits...[/cyan]", spinner="dots"):
                    edit_prompt = f"User edits:\n\n{edits}\n\nIncorporate these into the document."
                    response = await claude.invoke(edit_prompt, continue_session=True)
                    session_count += 1
                total_input_tokens += response.input_tokens
                total_output_tokens += response.output_tokens
                total_cached_tokens += response.cached_tokens
                doc_content, new_filename = _parse_document(response.result.strip())
                if not doc_content:
                    doc_content = response.result.strip()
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

    # Write document to file
    doc_path = project_root / filename
    doc_path.write_text(doc_content, encoding="utf-8")

    console.print()
    console.print(f"[green]Requirements document written to:[/green] {filename}")
    console.print()
    console.print(Panel.fit(
        "[bold green]Requirements captured successfully![/bold green]\n"
        "[dim]Switching to TUI mode for execution...[/dim]",
        border_style="green",
    ))
    console.print()

    return CapturedRequirements(
        problem_description=problem_description,
        requirements_doc_path=filename,
        doc_content=doc_content,
        input_tokens=total_input_tokens,
        output_tokens=total_output_tokens,
        cached_tokens=total_cached_tokens,
        session_count=session_count,
    )


def _display_agent_message(console: Console, message: str) -> None:
    """Display an agent message with styling."""
    console.print()
    console.print("[cyan bold]Agent:[/cyan bold]")
    # Wrap in panel for visual distinction
    console.print(Text(message, style="none"))
    console.print()


def _get_user_input(console: Console) -> Optional[str]:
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
    console.print(Panel(
        Markdown(content),
        title=f"[bold]Requirements Document[/bold]",
        subtitle=f"[dim]{filename}[/dim]",
        border_style="magenta",
        expand=True,
    ))
    console.print()


def _parse_agent_message(response: str) -> Optional[str]:
    """Extract message from agent response."""
    # Don't stop at \n\n - agent messages can have multiple paragraphs
    match = re.search(r"MESSAGE:\s*(.+?)(?=READY_TO_FINALIZE|$)", response, re.DOTALL)
    if match:
        return match.group(1).strip()
    if "READY_TO_FINALIZE" not in response:
        return response.strip()
    return None


def _parse_document(response: str) -> tuple[Optional[str], Optional[str]]:
    """Extract document content and filename from response."""
    content = None
    filename = None

    filename_match = re.search(r"FILENAME:\s*(\S+\.md)", response)
    if filename_match:
        filename = filename_match.group(1)

    doc_match = re.search(r"```markdown\n(.+?)```", response, re.DOTALL)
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
    stop_words = {"the", "a", "an", "to", "for", "and", "or", "in", "on", "of", "is", "it", "this", "that"}
    words = [w for w in words if w not in stop_words][:4]
    slug = "-".join(words) if words else "requirements"
    return f"epic_{slug}_requirements.md"


def _extract_title(doc_content: str) -> Optional[str]:
    """Extract title from markdown document (first # heading)."""
    if not doc_content:
        return None
    match = re.search(r"^#\s+(.+)$", doc_content, re.MULTILINE)
    if match:
        return match.group(1).strip()
    return None
