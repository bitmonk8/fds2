# Findings: Remove freestanding cursor_* function declarations from fds.h except cursor_open

## Discoveries During Implementation

tools/mplay.cpp contains a replay mechanism that parses 'fds::cursor_open' strings from log files, but it already calls fds::internal::cursor_open_raw directly, so it continues to work correctly even after removing the freestanding function.

## Implications
These discoveries were made during implementation and may require plan adjustments.
