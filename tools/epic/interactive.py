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

from .agent import AgentFactory, AgentMetrics, AgentEvents
from .model_config import resolve_model
from .prompts import CAPTURE_GREETING, CAPTURE_INITIAL, CAPTURE_FOLLOWUP, CAPTURE_FINALIZE, CAPTURE_REFINE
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
        agent = agent_factory.create_agent(model=resolve_model("sonnet"))
        await agent.connect()
    except Exception as e:
        console.print(f"[red]Failed to create agent: {e}[/red]")
        return None

    try:
        # Main conversation loop
        while True:
            # Show thinking indicator
            with console.status("[cyan]Agent is thinking...[/cyan]", spinner="dots"):
                try:
                    result = await agent.query(prompt)
                except Exception as e:
                    console.print(f"[red]Agent error: {e}[/red]")
                    await agent.disconnect()
                    return None
                except KeyboardInterrupt:
                    console.print("\n[yellow]Aborted by user.[/yellow]")
                    await agent.disconnect()
                    return None

            result = result.strip()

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
                    await agent.disconnect()
                    return None

                conversation_history.append(f"User: {user_response}")
                prompt = CAPTURE_FOLLOWUP.format(user_response=user_response or "Please proceed with what you have.")
            else:
                # Unexpected format - show raw
                _display_agent_message(console, result)
                conversation_history.append(f"Agent: {result}")

                user_response = _get_user_input(console)
                if user_response is None:
                    await agent.disconnect()
                    return None

                conversation_history.append(f"User: {user_response or 'Continue.'}")
                prompt = CAPTURE_FOLLOWUP.format(user_response=user_response or "Continue.")

        # Finalization: generate document
        console.print()
        with console.status("[cyan]Generating requirements document...[/cyan]", spinner="dots"):
            try:
                result = await agent.query(CAPTURE_FINALIZE)
            except Exception as e:
                console.print(f"[red]Agent error: {e}[/red]")
                await agent.disconnect()
                return None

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
                pass  # Fall through to generate default filename

            if not doc_content:
                # Still failed - use raw result but warn user
                console.print("[yellow]Warning: Using raw response as document content.[/yellow]")
                doc_content = result

        if not filename:
            filename = _generate_filename(initial_problem or "requirements")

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

            # User rejected - enter refinement conversation loop
            console.print("[yellow]Please describe what needs to change:[/yellow]")
            feedback = _get_user_input(console)
            if feedback is None:
                await agent.disconnect()
                return None
            if not feedback:
                continue  # No feedback given, show document again

            # Start refinement conversation with CAPTURE_REFINE
            prompt = CAPTURE_REFINE.format(user_feedback=feedback)

            # Refinement conversation loop (same structure as main conversation)
            while True:
                with console.status("[cyan]Agent is thinking...[/cyan]", spinner="dots"):
                    try:
                        result = await agent.query(prompt)
                    except Exception as e:
                        console.print(f"[red]Agent error: {e}[/red]")
                        await agent.disconnect()
                        return None
                    except KeyboardInterrupt:
                        console.print("\n[yellow]Aborted by user.[/yellow]")
                        await agent.disconnect()
                        return None

                result = result.strip()

                # Check for finalization signal
                if "READY_TO_FINALIZE" in result:
                    break

                # Extract and display agent message
                message = _parse_agent_message(result)
                if message:
                    _display_agent_message(console, message)

                    user_response = _get_user_input(console)
                    if user_response is None:
                        await agent.disconnect()
                        return None

                    prompt = CAPTURE_FOLLOWUP.format(user_response=user_response or "Please proceed with what you have.")
                else:
                    _display_agent_message(console, result)

                    user_response = _get_user_input(console)
                    if user_response is None:
                        await agent.disconnect()
                        return None

                    prompt = CAPTURE_FOLLOWUP.format(user_response=user_response or "Continue.")

            # Generate new document after refinement conversation
            console.print()
            with console.status("[cyan]Regenerating requirements document...[/cyan]", spinner="dots"):
                try:
                    result = await agent.query(CAPTURE_FINALIZE)
                except Exception as e:
                    console.print(f"[red]Agent error: {e}[/red]")
                    await agent.disconnect()
                    return None

            result = result.strip()
            new_doc_content, new_filename = _parse_document(result)

            if new_doc_content:
                doc_content = new_doc_content
                if new_filename:
                    filename = new_filename
            else:
                # Parsing failed - log warning but don't save garbage
                console.print("[yellow]Warning: Could not parse document format. Retrying...[/yellow]")
                # Retry once with explicit format reminder
                retry_prompt = "Please output the document in the exact format requested: FILENAME: followed by a markdown code block."
                try:
                    retry_result = await agent.query(retry_prompt)
                    new_doc_content, new_filename = _parse_document(retry_result.strip())
                    if new_doc_content:
                        doc_content = new_doc_content
                        if new_filename:
                            filename = new_filename
                    else:
                        console.print("[red]Failed to parse document after retry. Please try again.[/red]")
                except (Exception, KeyboardInterrupt):
                    console.print("[red]Failed to regenerate document.[/red]")
            # Loop back to show new document for approval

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
        console.print(Panel.fit(
            "[bold green]Requirements captured successfully![/bold green]\n"
            "[dim]Switching to TUI mode for execution...[/dim]",
            border_style="green",
        ))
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
