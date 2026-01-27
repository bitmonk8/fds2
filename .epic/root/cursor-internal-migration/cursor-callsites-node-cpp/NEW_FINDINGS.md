# Findings: Update cursor call sites in node.cpp from cursor_operation(mc, ...) to mc->operation(...) syntax

## Discoveries During Implementation

Confirmed scope violation: Task was generated for non-existent work. node.cpp has zero cursor operations matching the conversion pattern. The only cursor-related calls are 3 instances of cursor_copy(csrc, cdst) on lines 574, 681, and 712, which are intentionally freestanding utility functions taking two cursor parameters and do not fit the member function conversion pattern.

## Implications
These discoveries were made during implementation and may require plan adjustments.
