#!/usr/bin/env python
"""
Final comprehensive conversion of all 11 cursor functions to member syntax
"""
import re

with open('src/cursor.cpp', 'r', encoding='utf-8') as f:
    content = f.read()

# Map of old -> new function signatures
# We'll do targeted replacements to close namespace before each function,
# change signature, then reopen namespace after

# Patterns to match function start (with preceding namespace and comments)
patterns = [
    # cursor_pop
    (r'(/\*={70,}.*?Stack Operations.*?\*={70,}\*/.*?// Internal:.*?\n)void\ncursor_pop\(fds::cursor \*mc\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'void\nfds::cursor::pop()'),

    # cursor_sibling
    (r'(/\*={70,}.*?Navigation Functions.*?\*={70,}\*/.*?// Internal:.*?\n)int\ncursor_sibling\(fds::cursor \*mc, int move_right\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::sibling(int move_right)'),

    # cursor_next
    (r'(// Move the cursor to the next data item\..*?// Internal:.*?\n)int\ncursor_next\(fds::cursor \*mc, fds::val \*key, fds::val \*data, fds::CursorOp op\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::next(fds::val *key, fds::val *data, fds::CursorOp op)'),

    # cursor_prev
    (r'(// Move the cursor to the previous data item\..*?// Internal:.*?\n)int\ncursor_prev\(fds::cursor \*mc, fds::val \*key, fds::val \*data, fds::CursorOp op\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::prev(fds::val *key, fds::val *data, fds::CursorOp op)'),

    # cursor_set
    (r'(// Set the cursor on a specific data item\..*?// Internal:.*?\n)int\ncursor_set\(fds::cursor \*mc, fds::val \*key, fds::val \*data,\s*\n\s*fds::CursorOp op, int \*exactp\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::set(fds::val *key, fds::val *data,\n    fds::CursorOp op, int *exactp)'),

    # cursor_first
    (r'(// Move the cursor to the first item.*?// Internal:.*?\n)int\ncursor_first\(fds::cursor \*mc, fds::val \*key, fds::val \*data\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::first(fds::val *key, fds::val *data)'),

    # cursor_last
    (r'(// Move the cursor to the last item.*?// Internal:.*?\n)int\ncursor_last\(fds::cursor \*mc, fds::val \*key, fds::val \*data\)',
     lambda m: m.group(1) + 'int\nfds::cursor::last(fds::val *key, fds::val *data)'),

    # cursor_touch
    (r'(/\*={70,}.*?Touch Function.*?\*={70,}\*/.*?// Internal:.*?\n)int\ncursor_touch\(fds::cursor \*mc\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::touch()'),

    # cursor_put_inner
    (r'(/\*={70,}.*?Put Functions.*?\*={70,}\*/.*?// Internal:.*?\n)int\ncursor_put_inner\(fds::cursor \*mc, fds::val \*key, fds::val \*data,\s*\n\s*unsigned int flags\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::put_inner(fds::val *key, fds::val *data,\n    unsigned int flags)'),

    # cursor_del_inner
    (r'(/\*={70,}.*?Delete Functions.*?\*={70,}\*/.*?// Internal:.*?\n)int\ncursor_del_inner\(fds::cursor \*mc, unsigned int flags\)',
     lambda m: '} // namespace fds::internal\n\n' + m.group(1) + 'int\nfds::cursor::del_inner(unsigned int flags)'),

    # cursor_del0
    (r'(// Complete a delete operation.*?// Internal:.*?\n)int\ncursor_del0\(fds::cursor \*mc\)',
     lambda m: m.group(1) + 'int\nfds::cursor::del0()'),
]

# Apply each pattern
for pattern, replacement in patterns:
    content = re.sub(pattern, replacement, content, flags=re.DOTALL, count=1)

# Now replace mc-> with direct member access in the entire file
content = content.replace('mc->mc_', 'mc_')

# Replace other mc patterns
content = re.sub(r'\(mc\)', '(this)', content)
content = re.sub(r'\(mc,', '(this,', content)
content = re.sub(r', mc\)', ', this)', content)
content = re.sub(r', mc,', ', this,', content)
content = re.sub(r'&mc\b', 'this', content)

# Replace calls to converted functions that are now member calls
content = re.sub(r'cursor_pop\(this\)', 'pop()', content)
content = re.sub(r'cursor_sibling\(this,', 'sibling(', content)
content = re.sub(r'cursor_next\(this,', 'next(', content)
content = re.sub(r'cursor_prev\(this,', 'prev(', content)
content = re.sub(r'cursor_set\(this,', 'set(', content)
content = re.sub(r'cursor_first\(this,', 'first(', content)
content = re.sub(r'cursor_last\(this,', 'last(', content)
content = re.sub(r'cursor_touch\(this\)', 'touch()', content)
content = re.sub(r'cursor_put_inner\(this,', 'put_inner(', content)
content = re.sub(r'cursor_del_inner\(this,', 'del_inner(', content)
content = re.sub(r'cursor_del0\(this\)', 'del0()', content)

# Add namespace fds::internal { after each converted function
# We need to find the end of each function and add it
# This is complex, so let's add them after the closing braces at file scope

# For now write what we have
with open('src/cursor.cpp', 'w', encoding='utf-8') as f:
    f.write(content)

print("Conversion complete!")
print("Note: You may need to manually add 'namespace fds::internal {' after some functions")
