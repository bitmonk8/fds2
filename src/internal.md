# mdb_internal

## Purpose
Provides shared internal definitions, platform detection, and compatibility macros used across all LMDB internal modules. This is the foundational header that normalizes platform differences and defines common types, constants, and debugging infrastructure.

## Public
This module is **internal only** - not part of the public LMDB API. Other internal modules include this header to access:

**Key Types:**
| Type | Description |
|------|-------------|
| `pgno_t` | Page number type (alias for `FDS_ID`) |
| `txnid_t` | Transaction ID type (alias for `FDS_ID`) |
| `indx_t` | 16-bit offset within a page |
| `fds_hash_t` | Hash type for file/environment identification |

**Platform Types:**
| Type | Windows | POSIX | Purpose |
|------|---------|-------|---------|
| `FDS_PID_T` | `int` | `pid_t` | Process ID |
| `FDS_THR_T` | `DWORD` | `pthread_t` | Thread ID |
| `FDS_OFF_T` | `int64_t` | `off_t` | File offset |

**Key Constants:**
| Constant | Value | Description |
|----------|-------|-------------|
| `FDS_MAGIC` | `0xBEEFC0DE` | File format magic number |
| `FDS_MINKEYS` | `2` | Minimum keys per B-tree page |
| `MAX_PAGESIZE` | 32KB/64KB | Maximum database page size |
| `DEFAULT_MAPSIZE` | 1MB | Default memory map size |
| `DEFAULT_READERS` | `126` | Default reader table slots |
| `CACHELINE` | `64` | CPU cache line size for alignment |
| `P_INVALID` | `~0` | Invalid page number sentinel |
| `MAXDATASIZE` | `0xFFFFFFFF` | Maximum data value size |

**Key Macros:**
| Macro | Purpose |
|-------|---------|
| `F_ISSET(w, f)` | Test if all flags `f` are set in word `w` |
| `ENV_MAXKEY(env)` | Get maximum key size for environment |
| `EVEN(n)` | Round up to even number |
| `LOW_BIT(n)` | Extract least significant 1-bit |
| `ALIGNOF2(type)` | Portable alignment-of operator |

**Debug Macros (active when `FDS_DEBUG > 0`):**
| Macro | Purpose |
|-------|---------|
| `DPRINTF((...))` | Debug printf with function/line context |
| `FDS_TRACE(...)` | Trace output for replay debugging |
| `DPUTS(s)` | Debug print literal string |
| `DKBUF` | Declare key debug buffer |
| `DKEY(x)` | Format key as hex for debug output |
| `DDBI(mc)` | Format cursor DBI for debug |

## Internal

**Architecture:**
This header must be included first by all internal modules. It establishes:
1. Feature test macros (`_GNU_SOURCE`, `_FILE_OFFSET_BITS`)
2. Platform-specific includes and type definitions
3. Synchronization primitive selection
4. Debug output infrastructure
5. Forward declarations for all major structures

**Platform Detection Flow:**
```
┌─────────────────────────────────────────────────────────────┐
│ Feature Test Macros (_GNU_SOURCE, _FILE_OFFSET_BITS)        │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ #ifdef _WIN32                                               │
│   → Windows headers, HANDLE-based I/O                       │
│ #else                                                       │
│   → POSIX headers, file descriptor I/O                      │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ Synchronization Primitive Selection                         │
│   → Windows: Native Win32 synchronization                   │
│   → FreeBSD 11+: POSIX robust mutexes                       │
│   → macOS/BSD: System V semaphores                          │
│   → Linux: POSIX mutexes (default)                          │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ Byte Order Detection & Validation                           │
│   → Compile-time error if ambiguous endianness              │
│   → Compile-time error if not two's complement              │
└─────────────────────────────────────────────────────────────┘
```

**Synchronization Selection Logic:**
```cpp
// Exactly one of these must be defined:
// - _WIN32                  → Windows primitives
// - FDS_USE_POSIX_SEM      → POSIX named semaphores
// - FDS_USE_SYSV_SEM       → System V semaphores
// - FDS_USE_POSIX_MUTEX    → POSIX mutexes (default on Linux)
```

| Platform | Default Sync | Robust Mutex Support |
|----------|--------------|---------------------|
| Windows | Win32 Events | N/A (uses WAIT_ABANDONED) |
| FreeBSD 11+ | POSIX Mutex | Yes |
| macOS/BSD | SysV Semaphore | Yes (inherent) |
| Linux (glibc 2.4+) | POSIX Mutex | Yes |
| Linux (glibc < 2.4) | POSIX Mutex | No |
| Android | POSIX Mutex | No |

**Debug Infrastructure:**
- `FDS_DEBUG=0`: All debug output compiled out (production)
- `FDS_DEBUG=1`: Info-level debug messages enabled
- `FDS_DEBUG=2`: Full trace including IDL (free page list) dumps

Debug output format:
```
function_name:line_number message
```

Trace output format (for replay):
```
>pid:function_name: message
```

**Known Platform Workarounds:**
| Issue | Affected | Workaround |
|-------|----------|------------|
| `BROKEN_FDATASYNC` | Linux ext3/ext4, kernel < 3.6 | Use fsync instead |
| Incorrect `pid_t` typedef | MinGW64 | Define `FDS_PID_T` as `int` |
| Missing robust mutexes | Android, glibc < 2.4 | `FDS_USE_ROBUST=0` |
| Cache coherency | MIPS/Linux | `CACHEFLUSH` macro |
| Unaligned access | Non-x86 | `MISALIGNED_OK` only on x86 |

**Compile-Time Validation:**
The header includes static assertions that fail compilation if:
- Byte order cannot be determined
- System is not two's complement
- `CHAR_BIT` is not 8
- `UINT_MAX` is not `0xFFFFFFFF`
- `FDS_SIZE_MAX` is not a multiple of `UINT_MAX`

**Forward Declarations:**
All major internal structures are forward-declared to minimize header dependencies:
- `FDS_db`, `FDS_txn`, `FDS_cursor`, `FDS_xcursor`
- `FDS_page`, `FDS_page2`, `FDS_node`
- `FDS_dbi`, `FDS_meta`, `FDS_dbx`
- `FDS_reader`, `FDS_rxbody`, `FDS_txbody`, `FDS_txninfo`
- `FDS_ntxn`, `FDS_pgstate`
- `FDS_metabuf` (union)

**Gotchas:**
1. **Include order matters** - This header defines feature test macros that must come before system headers
2. **Sync primitive ambiguity** - Exactly one sync mechanism must be selected; compile error otherwise
3. **Robust mutex portability** - Code must handle `FDS_OWNERDEAD` even when `FDS_USE_ROBUST=0`
4. **Debug builds change sizes** - `fds_debug` and `fds_debug_start` are only defined when `FDS_DEBUG > 0`
5. **PAGEBASE dependency** - `MAX_PAGESIZE` value depends on `PAGEBASE` defined in `mdb_page.h`

**Version Constants:**
| Constant | Development | Production | Purpose |
|----------|-------------|------------|---------|
| `FDS_DATA_VERSION` | 999 | 1 | Data file format version |
| `FDS_LOCK_VERSION` | 999 | 2 | Lock file format version |
| `FDS_LOCK_VERSION_BITS` | 12 | 12 | Bits for version in lock format |

**Related Files:**
- `lmdb.h` - Public API types (`FDS_ID`, `fds_size_t`, error codes)
- `midl.h` - ID list types (`FDS_IDL`)
- `mdb_platform.h` - Higher-level platform abstractions
- `mdb_lock.h` - Lock table structures and operations
