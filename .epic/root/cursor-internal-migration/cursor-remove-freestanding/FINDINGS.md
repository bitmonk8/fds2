# Findings: Remove freestanding cursor function declarations and their forwarding implementations from cursor.h

## Discoveries During Implementation

As noted in the plan's scope findings, there are 15 remaining call sites in copy.cpp (1), dbi.cpp (7), and freelist.cpp (7) that still use the old freestanding function syntax. These files will now fail to compile until their call sites are migrated to the member function syntax (e.g., cursor_pop(&mc) → mc.pop()). The epic orchestrator's build step will reveal these compilation errors, which should be addressed by the pending call site migration tasks (cursor-callsites-freelist-cpp, cursor-callsites-dbi-cpp).

## Implications
These discoveries were made during implementation and may require plan adjustments.
