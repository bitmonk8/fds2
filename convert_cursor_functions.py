#!/usr/bin/env python
import re

# Read the file
with open('src/cursor.cpp', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Track which lines we're in
in_put_inner = False
in_del_inner = False
in_del0 = False
put_inner_start = 0
del_inner_start = 0
del0_start = 0

# Find function boundaries
for i, line in enumerate(lines):
    if 'cursor_put_inner(fds::cursor *mc' in line:
        in_put_inner = True
        put_inner_start = i
    elif 'cursor_del_inner(fds::cursor *mc' in line:
        in_del_inner = True
        del_inner_start = i
    elif 'cursor_del0(fds::cursor *mc' in line:
        in_del0 = True
        del0_start = i

# Convert function signatures
# cursor_put_inner
for i in range(max(0, put_inner_start - 10), put_inner_start):
    if 'namespace fds::internal {' in lines[i]:
        lines[i] = '} // namespace fds::internal\n'
        break

lines[put_inner_start] = 'fds::cursor::put_inner(fds::val *key, fds::val *data,\n'

# cursor_del_inner
for i in range(max(0, del_inner_start - 10), del_inner_start):
    if 'namespace fds::internal {' in lines[i]:
        lines[i] = '} // namespace fds::internal\n'
        break

lines[del_inner_start] = 'fds::cursor::del_inner(unsigned int flags)\n'

# cursor_del0
lines[del0_start] = 'fds::cursor::del0()\n'

# Now replace mc-> with direct member access and other mc references
# Do this for all three functions
for i in range(put_inner_start, len(lines)):
    # Replace mc-> with nothing (direct member access)
    lines[i] = lines[i].replace('mc->mc_', 'mc_')

    # Replace mc) with this)
    lines[i] = re.sub(r'\bmc\)', 'this)', lines[i])

    # Replace mc, with this,
    lines[i] = re.sub(r'\bmc,', 'this,', lines[i])

    # Replace &mc with &this - this is wrong, should be just this
    lines[i] = re.sub(r'&mc\b', 'this', lines[i])

    # Replace standalone mc (not part of mc_) with this
    lines[i] = re.sub(r'\bmc\b(?!_)', 'this', lines[i])

    # Replace cursor_last(mc, with last(
    lines[i] = re.sub(r'cursor_last\(this,', 'last(', lines[i])

    # Replace cursor_set(mc, with set(
    lines[i] = re.sub(r'cursor_set\(this,', 'set(', lines[i])

    # Replace cursor_touch(mc) with touch()
    lines[i] = re.sub(r'cursor_touch\(this\)', 'touch()', lines[i])

    # Replace cursor_del0(mc) with del0()
    lines[i] = re.sub(r'cursor_del0\(this\)', 'del0()', lines[i])

# Add namespace reopening after each function
# We need to find where each function ends and add namespace fds::internal {
# For now, let's just write the file and manually add those

with open('src/cursor.cpp', 'w', encoding='utf-8') as f:
    f.writelines(lines)

print("Conversion complete!")
