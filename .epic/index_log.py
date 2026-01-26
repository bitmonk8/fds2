#!/usr/bin/env python3
"""Index epic log files for easier navigation.

Produces a markdown index file with line numbers for key events.
"""

import re
import sys
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TaskEvent:
    line: int
    time: str
    event: str  # START, COMPLETED, FAILED
    task_id: str
    description: str


@dataclass
class ClaudeCall:
    line: int
    time: str
    model: Optional[str] = None
    cost: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cached_tokens: Optional[int] = None


@dataclass
class GitCommit:
    line: int
    message: str


@dataclass
class Error:
    line: int
    description: str


@dataclass
class Section:
    line: int
    level: int
    title: str


@dataclass
class LogIndex:
    log_file: str
    task_id: Optional[str] = None
    started: Optional[str] = None
    platform: Optional[str] = None

    tasks: list[TaskEvent] = field(default_factory=list)
    claude_calls: list[ClaudeCall] = field(default_factory=list)
    commits: list[GitCommit] = field(default_factory=list)
    errors: list[Error] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)

    total_lines: int = 0


def parse_log(log_path: Path) -> LogIndex:
    """Parse a log file and extract key events."""
    index = LogIndex(log_file=log_path.name)

    # Patterns
    task_id_pat = re.compile(r'\*\*Task ID\*\*: `([^`]+)`')
    started_pat = re.compile(r'\*\*Started\*\*: (.+)')
    platform_pat = re.compile(r'\*\*Platform\*\*: (.+)')

    task_start_pat = re.compile(r'`(\d{2}:\d{2}:\d{2}\.\d+)`.*Starting task ([a-f0-9-]+): (.+)')
    task_complete_pat = re.compile(r'`(\d{2}:\d{2}:\d{2}\.\d+)`.*Task completed: ([a-f0-9-]+)')
    task_failed_pat = re.compile(r'Task failed: (.+)')

    claude_start_pat = re.compile(r'#### `(\d{2}:\d{2}:\d{2}\.\d+)` Claude invocation starting')
    claude_done_pat = re.compile(r'`(\d{2}:\d{2}:\d{2}\.\d+)`.*Claude completed \(([^)]+)\): \$([0-9.]+), [^,]+, (\d+)in/(\d+)out/(\d+)cached')

    commit_pat = re.compile(r'#### Subprocess: `git commit -m (.+)`')

    section_pat = re.compile(r'^(#{1,4}) (.+)')

    error_patterns = [
        re.compile(r'Task failed: (.+)'),
        re.compile(r'\*\*Return code\*\*: ([1-9]\d*)'),
        # MSVC errors: error C1234: message
        re.compile(r'error (C\d+): (.+)'),
        # GCC/Clang errors: file:line: error: message
        re.compile(r':\d+: error: (.+)'),
        # Rust errors
        re.compile(r'error\[E\d+\]: (.+)'),
    ]

    current_claude_call: Optional[ClaudeCall] = None
    task_descriptions: dict[str, str] = {}  # task_id -> description

    with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
        for line_num, line in enumerate(f, 1):
            line = line.rstrip()

            # Metadata
            if m := task_id_pat.search(line):
                index.task_id = m.group(1)
            elif m := started_pat.search(line):
                index.started = m.group(1)
            elif m := platform_pat.search(line):
                index.platform = m.group(1)

            # Task lifecycle
            if m := task_start_pat.search(line):
                time, task_id, desc = m.groups()
                task_descriptions[task_id] = desc
                index.tasks.append(TaskEvent(
                    line=line_num, time=time, event='START',
                    task_id=task_id[:8], description=desc[:80]
                ))
            elif m := task_complete_pat.search(line):
                time, task_id = m.groups()
                desc = task_descriptions.get(task_id, '???')
                index.tasks.append(TaskEvent(
                    line=line_num, time=time, event='COMPLETED',
                    task_id=task_id[:8], description=desc[:80]
                ))
            elif m := task_failed_pat.search(line):
                index.errors.append(Error(line=line_num, description=m.group(1)[:100]))
                # Find matching task
                for task in reversed(index.tasks):
                    if task.event == 'START':
                        index.tasks.append(TaskEvent(
                            line=line_num, time=task.time, event='FAILED',
                            task_id=task.task_id, description=task.description
                        ))
                        break

            # Claude calls
            if m := claude_start_pat.search(line):
                current_claude_call = ClaudeCall(line=line_num, time=m.group(1))
            elif m := claude_done_pat.search(line):
                if current_claude_call:
                    current_claude_call.model = m.group(2)
                    current_claude_call.cost = float(m.group(3))
                    current_claude_call.input_tokens = int(m.group(4))
                    current_claude_call.output_tokens = int(m.group(5))
                    current_claude_call.cached_tokens = int(m.group(6))
                    index.claude_calls.append(current_claude_call)
                    current_claude_call = None

            # Git commits
            if m := commit_pat.search(line):
                index.commits.append(GitCommit(line=line_num, message=m.group(1)[:100]))

            # Sections (only ## level for brevity - ### too verbose)
            if m := section_pat.match(line):
                level = len(m.group(1))
                if level == 2:
                    index.sections.append(Section(line=line_num, level=level, title=m.group(2)[:60]))

            # Errors (non-zero return codes, compiler errors)
            if '**Return code**:' in line:
                if m := error_patterns[1].search(line):
                    index.errors.append(Error(line=line_num, description=f"Non-zero return code: {m.group(1)}"))
            elif 'error C' in line:  # MSVC
                if m := error_patterns[2].search(line):
                    index.errors.append(Error(line=line_num, description=f"{m.group(1)}: {m.group(2)[:80]}"))
            elif ': error:' in line:  # GCC/Clang
                if m := error_patterns[3].search(line):
                    index.errors.append(Error(line=line_num, description=m.group(1)[:100]))
            elif 'error[E' in line:  # Rust
                if m := error_patterns[4].search(line):
                    index.errors.append(Error(line=line_num, description=m.group(1)[:100]))

            index.total_lines = line_num

    return index


def format_index(index: LogIndex) -> str:
    """Format the index as markdown."""
    lines = []

    # Header
    lines.append(f"# Index: {index.log_file}")
    lines.append("")

    # Summary
    completed = sum(1 for t in index.tasks if t.event == 'COMPLETED')
    failed = sum(1 for t in index.tasks if t.event == 'FAILED')
    started = sum(1 for t in index.tasks if t.event == 'START')
    total_cost = sum(c.cost or 0 for c in index.claude_calls)
    total_input = sum(c.input_tokens or 0 for c in index.claude_calls)
    total_output = sum(c.output_tokens or 0 for c in index.claude_calls)

    lines.append("## Summary")
    lines.append("")
    if index.task_id:
        lines.append(f"- **Task ID**: `{index.task_id[:8]}...`")
    if index.started:
        lines.append(f"- **Started**: {index.started}")
    lines.append(f"- **Total lines**: {index.total_lines:,}")
    lines.append(f"- **Tasks**: {started} started, {completed} completed, {failed} failed")
    lines.append(f"- **Claude calls**: {len(index.claude_calls)} (${total_cost:.2f} total, {total_input:,} in / {total_output:,} out)")
    lines.append(f"- **Commits**: {len(index.commits)}")
    lines.append(f"- **Errors**: {len(index.errors)}")
    lines.append("")

    # Task lifecycle
    if index.tasks:
        lines.append("## Task Lifecycle")
        lines.append("")
        lines.append("| Line | Time | Event | ID | Description |")
        lines.append("|-----:|------|-------|-------|-------------|")
        for t in index.tasks:
            event_icon = {'START': '>', 'COMPLETED': '+', 'FAILED': 'X'}.get(t.event, '?')
            lines.append(f"| {t.line} | {t.time[:8]} | {event_icon} {t.event} | {t.task_id} | {t.description} |")
        lines.append("")

    # Errors - summarized view
    if index.errors:
        lines.append("## Errors & Failures")
        lines.append("")

        # Separate build failures (non-zero return code) from other errors
        build_failures = [e for e in index.errors if e.description.startswith('Non-zero return code')]
        task_failures = [e for e in index.errors if 'Verification failed' in e.description or 'Task failed' in e.description]
        compiler_errors = [e for e in index.errors if e.description not in [b.description for b in build_failures + task_failures]]

        # Task failures (always show)
        if task_failures:
            lines.append("### Task Failures")
            lines.append("")
            for e in task_failures:
                lines.append(f"- **L{e.line}**: {e.description}")
            lines.append("")

        # Build failures with grouped compiler errors
        if build_failures:
            lines.append("### Build Failures")
            lines.append("")
            lines.append(f"**{len(build_failures)} build failure(s)** with {len(compiler_errors)} compiler errors")
            lines.append("")

            # Group errors by build failure (errors between consecutive build failures)
            prev_line = 0
            for i, bf in enumerate(build_failures):
                # Find compiler errors between prev_line and this build failure
                errors_in_build = [e for e in compiler_errors if prev_line < e.line <= bf.line]
                if errors_in_build:
                    # Show first 5 unique error types
                    unique_errors = []
                    seen = set()
                    for e in errors_in_build:
                        # Extract error code (e.g., C2819) for dedup
                        key = e.description.split(':')[0] if ':' in e.description else e.description[:20]
                        if key not in seen:
                            seen.add(key)
                            unique_errors.append(e)
                            if len(unique_errors) >= 5:
                                break

                    lines.append(f"**L{bf.line}**: Build failed ({len(errors_in_build)} errors)")
                    for e in unique_errors:
                        lines.append(f"  - L{e.line}: {e.description[:70]}")
                    if len(errors_in_build) > 5:
                        lines.append(f"  - ... and {len(errors_in_build) - 5} more")
                    lines.append("")
                else:
                    lines.append(f"**L{bf.line}**: Build failed (no compiler errors captured)")
                    lines.append("")

                prev_line = bf.line

        # Error type summary
        if compiler_errors:
            lines.append("### Error Type Summary")
            lines.append("")
            error_counts: dict[str, int] = {}
            for e in compiler_errors:
                # Extract error code
                code = e.description.split(':')[0] if ':' in e.description else 'other'
                error_counts[code] = error_counts.get(code, 0) + 1

            for code, count in sorted(error_counts.items(), key=lambda x: -x[1])[:15]:
                lines.append(f"- {code}: {count}")
            if len(error_counts) > 15:
                lines.append(f"- ... and {len(error_counts) - 15} more error types")
            lines.append("")

    # Git commits
    if index.commits:
        lines.append("## Git Commits")
        lines.append("")
        lines.append("| Line | Message |")
        lines.append("|-----:|---------|")
        for c in index.commits:
            lines.append(f"| {c.line} | {c.message} |")
        lines.append("")

    # Claude calls summary by model
    if index.claude_calls:
        lines.append("## Claude Calls by Model")
        lines.append("")
        model_stats: dict[str, dict] = {}
        for c in index.claude_calls:
            model = c.model or 'unknown'
            if model not in model_stats:
                model_stats[model] = {'count': 0, 'cost': 0.0, 'input': 0, 'output': 0}
            model_stats[model]['count'] += 1
            model_stats[model]['cost'] += c.cost or 0
            model_stats[model]['input'] += c.input_tokens or 0
            model_stats[model]['output'] += c.output_tokens or 0

        lines.append("| Model | Calls | Cost | Input | Output |")
        lines.append("|-------|------:|-----:|------:|-------:|")
        for model, stats in sorted(model_stats.items()):
            lines.append(f"| {model} | {stats['count']} | ${stats['cost']:.2f} | {stats['input']:,} | {stats['output']:,} |")
        lines.append("")

    # Sections (table of contents)
    if index.sections:
        lines.append("## Sections (Table of Contents)")
        lines.append("")
        for s in index.sections:
            indent = "  " * (s.level - 1)
            lines.append(f"- {indent}**L{s.line}**: {s.title}")
        lines.append("")

    return "\n".join(lines)


def main():
    if len(sys.argv) < 2:
        # Find most recent log
        log_dir = Path(__file__).parent / "logs"
        logs = sorted(log_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not logs:
            print("No log files found", file=sys.stderr)
            sys.exit(1)
        log_path = logs[0]
        print(f"Indexing most recent log: {log_path.name}", file=sys.stderr)
    else:
        log_path = Path(sys.argv[1])

    if not log_path.exists():
        print(f"Log file not found: {log_path}", file=sys.stderr)
        sys.exit(1)

    index = parse_log(log_path)
    output = format_index(index)

    # Write index file
    index_path = log_path.with_suffix('.index.md')
    index_path.write_text(output, encoding='utf-8')
    print(f"Index written to: {index_path}", file=sys.stderr)

    # Also print to stdout
    print(output)


if __name__ == '__main__':
    main()
