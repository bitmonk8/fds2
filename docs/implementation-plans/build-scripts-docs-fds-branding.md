# Implementation Plan: Update Build Config, Scripts, and Docs with FDS Branding

## Overview

This plan documents all changes needed to update build configuration, scripts, and documentation files to complete the FDS branding migration. The goal is to replace all LMDB/MDB references with FDS equivalents in non-source files.

## Current State Analysis

### Files Already Updated (No Changes Needed)

| File | Status | Notes |
|------|--------|-------|
| `meson.build` | ✅ Complete | Project name is `'fds'`, library names are `'fds'`, dependency is `fds_dep` |
| `src/fds.h` | ✅ Complete | `FDS_VERSTR` already says `"FDS "` (line 249) |
| `docs/sample-fds.txt` | ✅ Complete | Already renamed from `sample-mdb.txt` and uses `fds::` namespace |
| `please.py` | ✅ Complete | Uses `fds_{name}_` prefix for temp directories (line 113) |

### Files Requiring Updates

#### 1. Man Pages (5 files)

All man pages in `docs/man/` have LMDB references in their headers and descriptions.

**File: `docs/man/fds_stat.1`**
- Line 1: `.TH FDS_STAT 1 "2017/07/31" "LMDB 0.9.70"` → `"FDS 0.9.70"`
- Line 5: `fds_stat \- LMDB environment status tool` → `FDS environment status tool`
- Line 27: `displays the status of an LMDB environment` → `FDS environment`
- Line 42: `an LMDB database which does not use subdirectories` → `an FDS database`

**File: `docs/man/fds_copy.1`**
- Line 1: `"LMDB 0.9.70"` → `"FDS 0.9.70"`
- Line 5: `LMDB environment copy tool` → `FDS environment copy tool`
- Line 22: `copies an LMDB environment` → `copies an FDS environment`
- Line 44: `Open LDMB environment(s)` → `Open FDS environment(s)` (also fix typo LDMB)

**File: `docs/man/fds_drop.1`**
- Line 1: `"LMDB 0.9.70"` → `"FDS 0.9.70"`
- Line 5: `LMDB database delete tool` → `FDS database delete tool`
- Line 28: `an LMDB database which does not use subdirectories` → `an FDS database`

**File: `docs/man/fds_dump.1`**
- Line 1: `"LMDB 0.9.70"` → `"FDS 0.9.70"`
- Line 5: `LMDB environment export tool` → `FDS environment export tool`
- Line 45: `Dump an LMDB database` → `Dump an FDS database`

**File: `docs/man/fds_load.1`**
- Line 1: `"LMDB 0.9.17"` → `"FDS 0.9.70"` (also update version)
- Line 5: `LMDB environment import tool` → `FDS environment import tool`
- Lines 28-29: `LMDB environment` → `FDS environment`
- Line 55: `Load an LMDB database` → `Load an FDS database`

#### 2. Root Documentation Files (2 files)

**File: `CLAUDE.md` (root)**
- Line 1: `# FDS2 - LMDB Fork` → `# FDS2 - Fast Data Store`
- Line 3: `Fork of LMDB (Lightning Memory-Mapped Database)` → Update to describe FDS
- Line 49: `│   ├── mdb.c            # Main LMDB implementation` → Remove outdated reference
- Lines 79-80: `liblmdb.a`, `lmdb-0.dll / liblmdb.so` → `libfds.a`, `fds.dll / libfds.so`

**File: `src/CLAUDE.md`**
- Line 1: `# CLAUDE.md - AI Agent Guide for LMDB Codebase` → `FDS Codebase`
- Line 3: `understand the LMDB codebase` → `FDS codebase`
- Line 208: `Memory management: LMDB uses memory-mapped files` → `FDS uses`
- Line 321: `LMDB maps the entire database file` → `FDS maps`
- Multiple other references throughout (see grep results)

#### 3. Source File Comments (Reference only - handled by sibling tasks)

These files have LMDB references in comments but are handled by other sibling tasks:
- `src/btree.cpp` line 1
- `src/cursor.cpp` lines 1, 1232, 1279, 1562
- `src/btree.h` line 1
- `src/env.h` lines 34, 289, 382
- `src/env.cpp` lines 1, 59, 827, 2082
- `src/lock.cpp` line 1
- `src/lock.h` lines 1, 69, 151
- `src/meta.cpp` line 1
- `src/meta.h` lines 1, 78
- `src/platform.cpp` line 1
- `src/platform.h` line 1
- `src/txn.cpp` line 1
- `src/internal.h` line 273
- Various `.md` files in `src/`

#### 4. Test File Comments (Reference only)

These files have LMDB references in comments:
- `tests/doctest/test_backup.cpp` line 3
- `tests/doctest/test_comparison.cpp` line 3
- `tests/doctest/test_cursor_ops.cpp` lines 3, 670
- `tests/doctest/test_database.cpp` lines 3, 538
- `tests/doctest/test_env_config.cpp` line 2
- `tests/doctest/test_errors.cpp` lines 3, 17
- `tests/doctest/test_readers.cpp` lines 3, 169
- `tests/doctest/test_txn.cpp` lines 2, 167, 261
- `tests/doctest/test_utils.h` lines 3, 7, 100, 113
- `tests/doctest/test_write_flags.cpp` lines 3, 19

#### 5. Scripts (1 file - low priority)

**File: `tools/convert_doxygen.py`**

This file contains LMDB references in the "old" template strings that it searches for and replaces. These are search patterns, not output text, so they may need to remain as-is if the source files still have those patterns. However, if the source files have already been updated, this script may need updating.

Current status: The script searches for old Doxygen comments containing "LMDB" and replaces them with FDS equivalents. If the source files have already been updated, this script is obsolete. If not, the script correctly replaces LMDB with FDS in its output.

**Recommendation**: Leave as-is since it's a one-time conversion tool, or delete if no longer needed.

---

## Implementation Order

### Phase 1: Man Pages (Required)

Update all 5 man pages with FDS branding:

```bash
# Order of operations
1. docs/man/fds_stat.1
2. docs/man/fds_copy.1
3. docs/man/fds_drop.1
4. docs/man/fds_dump.1
5. docs/man/fds_load.1
```

### Phase 2: Root Documentation (Required)

```bash
1. CLAUDE.md (root)
2. src/CLAUDE.md
```

### Phase 3: Source Documentation (Handled by sibling tasks)

The `.md` files in `src/` and comments in source files are handled by other tasks in the parent epic.

### Phase 4: Scripts Cleanup (Optional)

```bash
1. tools/convert_doxygen.py - Delete or update as needed
```

---

## Detailed Changes by File

### docs/man/fds_stat.1

| Line | Current | New |
|------|---------|-----|
| 1 | `.TH FDS_STAT 1 "2017/07/31" "LMDB 0.9.70"` | `.TH FDS_STAT 1 "2017/07/31" "FDS 0.9.70"` |
| 5 | `fds_stat \- LMDB environment status tool` | `fds_stat \- FDS environment status tool` |
| 27 | `displays the status of an LMDB environment` | `displays the status of an FDS environment` |
| 42 | `an LMDB database which` | `an FDS database which` |

### docs/man/fds_copy.1

| Line | Current | New |
|------|---------|-----|
| 1 | `"LMDB 0.9.70"` | `"FDS 0.9.70"` |
| 5 | `LMDB environment copy tool` | `FDS environment copy tool` |
| 22 | `copies an LMDB environment` | `copies an FDS environment` |
| 44 | `Open LDMB environment(s)` | `Open FDS environment(s)` |

### docs/man/fds_drop.1

| Line | Current | New |
|------|---------|-----|
| 1 | `"LMDB 0.9.70"` | `"FDS 0.9.70"` |
| 5 | `LMDB database delete tool` | `FDS database delete tool` |
| 28 | `an LMDB database which` | `an FDS database which` |

### docs/man/fds_dump.1

| Line | Current | New |
|------|---------|-----|
| 1 | `"LMDB 0.9.70"` | `"FDS 0.9.70"` |
| 5 | `LMDB environment export tool` | `FDS environment export tool` |
| 45 | `Dump an LMDB database` | `Dump an FDS database` |

### docs/man/fds_load.1

| Line | Current | New |
|------|---------|-----|
| 1 | `"LMDB 0.9.17"` | `"FDS 0.9.70"` |
| 5 | `LMDB environment import tool` | `FDS environment import tool` |
| 29 | `LMDB environment` | `FDS environment` |
| 55 | `Load an LMDB database` | `Load an FDS database` |

### CLAUDE.md (root)

| Line | Current | New |
|------|---------|-----|
| 1 | `# FDS2 - LMDB Fork` | `# FDS2 - Fast Data Store` |
| 3 | `Fork of LMDB (Lightning Memory-Mapped Database) - a fast, compact key-value store using memory-mapped files.` | `A fast, compact key-value store using memory-mapped files.` |
| 49 | `│   ├── mdb.c            # Main LMDB implementation` | `│   ├── core.cpp         # Main FDS implementation` |
| 79 | `- \`liblmdb.a\` - Static library` | `- \`libfds.a\` - Static library` |
| 80 | `- \`lmdb-0.dll\` / \`liblmdb.so\` - Shared library` | `- \`fds.dll\` / \`libfds.so\` - Shared library` |

### src/CLAUDE.md

Multiple occurrences of LMDB to replace with FDS:
- Line 1: Title
- Line 3: Description
- Line 208: Memory management note
- Line 321: Memory mapping description
- Various other references in module descriptions and architecture notes

---

## Edge Cases and Considerations

### 1. Database Format Strings - DO NOT CHANGE

The following strings must NOT be changed as they affect database file compatibility:
- `"/data.mdb"` - data file suffix
- `"/lock.mdb"` - lock file suffix
- `"-lock"` - lock file suffix for NOSUBDIR mode
- Magic numbers in meta pages

These are in `src/env.cpp` and other source files, NOT in documentation.

### 2. Version Numbers

When updating man pages, consider whether to:
- Keep the original version dates (documents when the tool was last modified)
- Update to match `FDS_VERSION_PATCH` (0.9.70)

**Recommendation**: Update version to 0.9.70 but keep original dates unless content was substantially changed.

### 3. convert_doxygen.py Script

This script is a one-time conversion tool. Options:
1. Delete it (preferred if conversions are complete)
2. Update the old/new patterns (if still needed)
3. Leave as historical reference

**Recommendation**: Leave as-is or delete. Do not invest time updating.

---

## Verification Checklist

After implementation, verify:

- [ ] `grep -rn "LMDB" docs/man/` returns no matches
- [ ] `grep -rn "LMDB" CLAUDE.md` returns no matches
- [ ] `grep -rn "LMDB" src/CLAUDE.md` returns no matches
- [ ] `grep -rn "liblmdb" CLAUDE.md` returns no matches
- [ ] Build succeeds: `please build`
- [ ] Tests pass: `please test`
- [ ] Man pages render correctly: `man docs/man/fds_stat.1`

---

## Summary Statistics

| Category | Files | Changes |
|----------|-------|---------|
| Man pages | 5 | ~15 string replacements |
| Root docs | 2 | ~10 string replacements |
| Scripts | 1 | Delete or leave as-is |
| **Total** | **8** | **~25 changes** |

This is a low-risk, mechanical change with no impact on code functionality.
