#!/usr/bin/env python
"""
Convert cursor internal functions to member functions in cursor.cpp
"""
import re

# Read the entire file
with open('src/cursor.cpp', 'r', encoding='utf-8') as f:
    content = f.read()

# Define the conversions for each function
conversions = [
    # (old_signature_pattern, new_signature, function_name)
    (r'(namespace fds::internal \{.*?/\*={70,}\s*\* Stack Operations\s*\*={70,}\*/.*?)void\ncursor_pop\(fds::cursor \*mc\)',
     r'} // namespace fds::internal\n\n/*============================================================================\n * Stack Operations\n *============================================================================*/\n\n// Pop a page off the top of the cursor\'s stack.\n// Purpose: Remove top page from cursor\'s navigation stack during tree traversal\n// Public: Not directly called; used internally by sibling navigation\n// Internal: Decrements mc_snum/mc_top; clears CursorFlags::Initialized when stack empty\nvoid\nfds::cursor::pop()',
     'cursor_pop'),

    (r'(/\*={70,}\s*\* Navigation Functions\s*\*={70,}\*/.*?)int\ncursor_sibling\(fds::cursor \*mc, int move_right\)',
     r'} // namespace fds::internal\n\n/*============================================================================\n * Navigation Functions\n *============================================================================*/\n\n// Move the cursor to a sibling node.\n// mc: The cursor for this operation.\n// move_right: Non-zero if the right sibling is requested, otherwise the left sibling.\n// Returns 0 on success, non-zero on failure.\n// Purpose: Navigate horizontally to adjacent page at same tree level\n// Public: Returns 0 on success or fds::Error::NotFound if no sibling exists\n// Internal: Pops stack, moves parent index, pushes sibling; recursive if parent exhausted\nint\nfds::cursor::sibling(int move_right)',
     'cursor_sibling'),
]

# Apply conversions
for old_pat, new_sig, func_name in conversions:
    content = re.sub(old_pat, new_sig, content, flags=re.DOTALL, count=1)

# Write back
with open('src/cursor.cpp', 'w', encoding='utf-8') as f:
    f.write(content)

print("Basic conversions applied. Now applying mc-> replacements...")

# Now do a second pass to replace mc-> throughout the functions
# Read again
with open('src/cursor.cpp', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Write with replacements
with open('src/cursor.cpp', 'w', encoding='utf-8') as f:
    for line in lines:
        # Replace mc-> with direct access (remove mc->)
        line = line.replace('mc->mc_', 'mc_')
        # Write the line
        f.write(line)

print("Replacements complete!")
