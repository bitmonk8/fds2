# Known Bugs

This file tracks bugs discovered during test development. Tests for these bugs are disabled pending investigation.

## Format

```markdown
## BUG-XXX: Brief title
- **Discovered**: YYYY-MM-DD
- **Test File**: test_xxx.cpp
- **Test Case**: "Test case name"
- **Symptoms**: What actually happens
- **Expected**: What should happen
- **Root Cause**: (if known)
- **Status**: Open | Investigating | Fixed (version)
```

---

## Active Bugs

### BUG-001: fds_txn_commit with open child transaction doesn't return FDS_BAD_TXN
- **Discovered**: 2026-01-06
- **Test File**: test_mdb_errors.cpp
- **Test Case**: "FDS_BAD_TXN - child transaction still open"
- **Symptoms**: When `fds_txn_commit()` is called on a parent transaction while a child transaction is still open, it returns `FDS_SUCCESS` (0) instead of `FDS_BAD_TXN` (-30782). Subsequent cleanup of the child transaction causes a crash (SIGSEGV).
- **Expected**: Per LMDB documentation, `fds_txn_commit()` should return `FDS_BAD_TXN` when the transaction has an active child.
- **Root Cause**: Unknown - needs investigation of fds_txn_commit() logic.
- **Status**: Open

---

## Fixed Bugs

*No bugs fixed yet.*
