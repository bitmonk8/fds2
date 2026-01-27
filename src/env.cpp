// env.cpp - FDS Environment Functions Implementation
//
// This file contains foundational environment functions including version info,
// assertion handling, debug functions, and reader pid lock operations.
/*
 * Copyright 2011-2021 Howard Chu, Symas Corp.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted only as authorized by the OpenLDAP
 * Public License.
 *
 * A copy of this license is available in the file LICENSE in the
 * top-level directory of the distribution or, alternatively, at
 * <http://www.OpenLDAP.org/license.html>.
 */

#include "env.h"
#include "page.h"    /* For FDS_page, FDS_node, page macros */
#include "node.h"    /* For node macros like NODEPTR, NODEDATA, NODEDSZ */
#include "cursor.h"  /* For fds::cursor, cursor_init, cursor_sibling */
#include "xcursor.h" /* For FDS_xcursor */
#include "util.h"    /* For fds::errstr */
#include "scope_exit.h" /* For fds::internal::make_scope_exit - RAII cleanup */

// Bring internal namespace into scope for implementation
using namespace fds::internal;

#ifdef BROKEN_FDATASYNC
#include <sys/utsname.h>
#include <sys/vfs.h>
#endif

/*============================================================================
 * FDS_metabuf Union
 *============================================================================*/

// Buffer for a stack-allocated meta page.
// The members define size and alignment, and silence type aliasing warnings.
// They are not used directly; that could mean incorrectly using several union
// members in parallel. FDS_metabuf is defined in env.h.

/*============================================================================
 * Windows Security Globals
 *============================================================================*/

#ifdef _WIN32
SECURITY_DESCRIPTOR fds_null_sd;
SECURITY_ATTRIBUTES fds_all_sa;
int fds_sec_inited;
#endif

/*============================================================================
 * Version Info
 *============================================================================*/

namespace fds {

// Purpose: Return the FDS library version information and version string.
// Public: Output params may be NULL if not needed. Returns pointer to static version string.
//         Thread-safe, can be called at any time without an environment.
char * ESECT
lib_version(int *major, int *minor, int *patch)
{
	if (major) *major = FDS_VERSION_MAJOR;
	if (minor) *minor = FDS_VERSION_MINOR;
	if (patch) *patch = FDS_VERSION_PATCH;
	return (char *)FDS_VERSION_STRING;
}

} // namespace fds

namespace fds::internal {

/*============================================================================
 * Assertion Handling
 *============================================================================*/

#ifndef NDEBUG
// Purpose: Handle assertion failures by formatting message, calling user callback, and aborting.
// Internal: Called via fds_assert/fds_tassert macros when assertions are enabled (!NDEBUG).
//           User callback me_assert_func is invoked first if set, then aborts regardless.
void ESECT
assert_fail(fds::db *env, const char *expr_txt,
	const char *func, const char *file, int line)
{
	char buf[400];
	snprintf(buf, sizeof(buf), "%.100s:%d: Assertion '%.200s' failed in %.40s()",
		file, line, expr_txt, func);
	if (env->me_assert_func)
		env->me_assert_func(env, buf);
	fprintf(stderr, "%s\n", buf);
	abort();
}
#endif /* NDEBUG */

/*============================================================================
 * Debug Functions
 *============================================================================*/

#if FDS_DEBUG
// Purpose: Extract page number from a page structure for debug output.
// Internal: Handles both regular pages and sub-pages (which store pgno differently).
//           Only compiled when FDS_DEBUG is enabled.
pgno_t
dbg_pgno(FDS_page *mp)
{
	pgno_t ret = 0;
	COPY_PGNO(ret, MP_PGNO(mp));
	return ret;
}

// Purpose: Convert a key to hexadecimal string representation for debug output.
// Internal: Buffer must be DKBUF (allocated via DKBUF macro). Returns empty string for NULL key,
//           "FDS_MAXKEYSIZE" for oversized keys. Uses 2 hex chars per byte.
char *
dkey(fds::val *key, char *buf)
{
	if (!key)
		return (char *)"";

	if (key->mv_size > DKBUF_MAXKEYSIZE)
		return (char *)"FDS_MAXKEYSIZE";

	char *ptr = buf;
	const unsigned char *c = (const unsigned char *)key->mv_data;
	/* may want to make this a dynamic check: if the key is mostly
	 * printable characters, print it as-is instead of converting to hex.
	 */
#if 1
	buf[0] = '\0';
	for (unsigned int i = 0; i < key->mv_size; i++)
		ptr += sprintf(ptr, "%02x", *c++);
#else
	sprintf(buf, "%.*s", key->mv_size, key->mv_data);
#endif
	return buf;
}

namespace {
// Purpose: Format a data value for debug output, showing dupsort values in brackets.
// Internal: For DUPSORT databases, formats as "[hex_value]"; otherwise returns empty string.
//           Buffer must be large enough for hex-encoded data plus brackets.
char *
dval(fds::txn *txn, fds::tid dbi, fds::val *data, char *buf)
{
	if (txn->mt_dbs[dbi].md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) {
		dkey(data, buf+1);
		*buf = '[';
		strcpy(buf + data->mv_size * 2 + 1, "]");
	} else
		*buf = '\0';
	return buf;
}
} // anonymous namespace

// Purpose: Return a string describing the type of a leaf node for debug output.
// Internal: Returns ": overflow page", ": DB", ": sub-page", ": sub-DB", or empty string
//           based on node flags (NodeFlags::BigData, NodeFlags::DupData, NodeFlags::SubData combinations).
const char *
leafnode_type(FDS_node *n)
{
	static char *const tp[2][2] = {{"", ": DB"}, {": sub-page", ": sub-DB"}};
	return nodeIsBigData(n) ? ": overflow page" :
		tp[nodeIsDupData(n)][nodeIsSubData(n)];
}

// Purpose: Print detailed page contents to stderr for debugging.
// Internal: Handles all page types: branch, leaf, LEAF2, overflow, meta, sub-pages.
//           Shows page number, type, state (dirty), key count, and individual key details.
void
page_list(FDS_page *mp)
{
	const pgno_t pgno = dbg_pgno(mp);
	const char *const state = (MP_FLAGS(mp) & to_uint16(PageFlags::Dirty)) ? ", dirty" : "";
	const char *type = nullptr;
	unsigned int total = 0;
	DKBUF;

	constexpr uint16_t TypeMask = to_uint16(PageFlags::Branch | PageFlags::Leaf | PageFlags::Leaf2 | PageFlags::Meta | PageFlags::Overflow | PageFlags::Subp);
	switch (MP_FLAGS(mp) & TypeMask) {
	case to_uint16(PageFlags::Branch):              type = "Branch page";		break;
	case to_uint16(PageFlags::Leaf):                type = "Leaf page";			break;
	case to_uint16(PageFlags::Leaf | PageFlags::Subp):         type = "Sub-page";			break;
	case to_uint16(PageFlags::Leaf | PageFlags::Leaf2):        type = "LEAF2 page";		break;
	case to_uint16(PageFlags::Leaf | PageFlags::Leaf2 | PageFlags::Subp): type = "LEAF2 sub-page";	break;
	case to_uint16(PageFlags::Overflow):
		fprintf(stderr, "Overflow page %" Yu" pages %u%s\n",
			pgno, mp->mp_pages, state);
		return;
	case to_uint16(PageFlags::Meta):
		fprintf(stderr, "Meta-page %" Yu" txnid %" Yu"\n",
			pgno, ((FDS_meta *)METADATA(mp))->mm_txnid);
		return;
	default:
		fprintf(stderr, "Bad page %" Yu" flags 0x%X\n", pgno, MP_FLAGS(mp));
		return;
	}

	const unsigned int nkeys = NUMKEYS(mp);
	fprintf(stderr, "%s %" Yu" numkeys %d%s\n", type, pgno, nkeys, state);

	for (unsigned int i = 0; i < nkeys; i++) {
		fds::val key;
		if (IS_LEAF2(mp)) {	/* LEAF2 pages have no mp_ptrs[] or node headers */
			const unsigned int nsize = mp->mp_pad;
			key.mv_size = nsize;
			key.mv_data = LEAF2KEY(mp, i, nsize);
			total += nsize;
			fprintf(stderr, "key %d: nsize %d, %s\n", i, nsize, DKEY(&key));
			continue;
		}
		FDS_node *const node = NODEPTR(mp, i);
		key.mv_size = node->mn_ksize;
		key.mv_data = node->mn_data;
		unsigned int nsize = NODESIZE + key.mv_size;
		if (IS_BRANCH(mp)) {
			fprintf(stderr, "key %d: page %" Yu", %s\n", i, NODEPGNO(node),
				DKEY(&key));
			total += nsize;
		} else {
			if (nodeIsBigData(node))
				nsize += sizeof(pgno_t);
			else
				nsize += NODEDSZ(node);
			total += nsize;
			nsize += sizeof(indx_t);
			fprintf(stderr, "key %d: nsize %d, %s%s\n",
				i, nsize, DKEY(&key), leafnode_type(node));
		}
		total = EVEN(total);
	}
	fprintf(stderr, "Total: header %d + contents %d + unused %d\n",
		IS_LEAF2(mp) ? PAGEHDRSZ : PAGEBASE + MP_LOWER(mp), total, SIZELEFT(mp));
}
#endif /* FDS_DEBUG */

#if (FDS_DEBUG) > 2
namespace {
// Purpose: Verify database integrity by counting all pages and comparing to next_pgno.
// Internal: Iterates through freelist and all open DBs (including nested DUPSORT sub-DBs).
//           Only compiled when FDS_DEBUG > 2. All named DBs must be open for accurate count.
//           Prints mismatch to stderr if counts don't add up.
void audit(fds::txn *txn)
{
	fds::cursor mc;
	fds::val key, data;
	FDS_ID freecount = 0;
	int rc;

	cursor_init(&mc, txn, FREE_TID, nullptr);
	while ((rc = fds::cursor_get(&mc, &key, &data, fds::CursorOp::Next)) == 0)
		freecount += *(FDS_ID *)data.mv_data;
	fds_tassert(txn, rc == static_cast<int>(fds::Error::NotFound));

	FDS_ID count = 0;
	for (fds::tid i = 0; i < txn->mt_numdbs; i++) {
		FDS_xcursor mx;
		if (!(txn->mt_dbflags[i] & static_cast<unsigned char>(DbStateFlags::Valid)))
			continue;
		cursor_init(&mc, txn, i, &mx);
		if (txn->mt_dbs[i].md_root == P_INVALID)
			continue;
		count += txn->mt_dbs[i].md_branch_pages +
			txn->mt_dbs[i].md_leaf_pages +
			txn->mt_dbs[i].md_overflow_pages;
		if (txn->mt_dbs[i].md_flags & static_cast<uint16_t>(fds::TableFlags::DupSort)) {
			rc = page_search(&mc, nullptr, FDS_PS_FIRST);
			for (; rc == 0; rc = mc.sibling(1)) {
				FDS_page *const mp = mc.mc_pg[mc.mc_top];
				for (unsigned int j = 0; j < NUMKEYS(mp); j++) {
					FDS_node *const leaf = NODEPTR(mp, j);
					if (nodeIsSubData(leaf)) {
						FDS_dbi db;
						memcpy(&db, NODEDATA(leaf), sizeof(db));
						count += db.md_branch_pages + db.md_leaf_pages +
							db.md_overflow_pages;
					}
				}
			}
			fds_tassert(txn, rc == static_cast<int>(fds::Error::NotFound));
		}
	}
	if (freecount + count + NUM_METAS != txn->mt_next_pgno) {
		fprintf(stderr, "audit: %" Yu" freecount: %" Yu" count: %" Yu" total: %" Yu" next_pgno: %" Yu"\n",
			txn->mt_txnid, freecount, count+NUM_METAS,
			freecount+count+NUM_METAS, txn->mt_next_pgno);
	}
}
} // anonymous namespace
#endif /* (FDS_DEBUG) > 2 */

/*============================================================================
 * PID Lock Operations
 *============================================================================*/

// Purpose: Set or check a per-process lock to detect stale reader slots.
// Public: op=Pidset acquires lock (returns 0 on success). op=Pidcheck tests if process alive
//         (returns 0 if dead, nonzero if alive or unknown).
// Internal: Windows: uses OpenProcess/WaitForSingleObject. POSIX: uses fcntl byte-range lock
//           at offset=pid in lockfile. Used by reader slot cleanup (reader_check).
int
reader_pid(fds::db *env, enum Pidlock_op op, FDS_PID_T pid)
{
#if !(FDS_PIDLOCK)		/* Currently the same as defined(_WIN32) */
	int ret = 0;
	if (op == Pidcheck) {
		HANDLE h = OpenProcess(env->me_pidquery, FALSE, pid);
		/* No documented "no such process" code, but other program use this: */
		if (!h)
			return ErrCode() != ERROR_INVALID_PARAMETER;
		/* A process exists until all handles to it close. Has it exited? */
		ret = WaitForSingleObject(h, 0) != 0;
		CloseHandle(h);
	}
	return ret;
#else
	for (;;) {
		struct flock lock_info = {};
		lock_info.l_type = F_WRLCK;
		lock_info.l_whence = SEEK_SET;
		lock_info.l_start = pid;
		lock_info.l_len = 1;
		int rc;
		if ((rc = fcntl(env->me_lfd, op, &lock_info)) == 0) {
			if (op == F_GETLK && lock_info.l_type != F_UNLCK)
				rc = -1;
		} else if ((rc = ErrCode()) == EINTR) {
			continue;
		}
		return rc;
	}
#endif
}

/*============================================================================
 * Windows NTAPI Support
 *============================================================================*/

#ifdef _WIN32
// Purpose: Convert NTSTATUS error code from NT Native API to Win32 error code.
// Internal: Uses GetOverlappedResult trick to leverage OS's internal conversion.
//           Called after NtCreateSection/NtMapViewOfSection failures.
DWORD
nt2win32(NTSTATUS st)
{
	OVERLAPPED o = {};
	DWORD br;
	o.Internal = st;
	GetOverlappedResult(nullptr, &o, &br, FALSE);
	return GetLastError();
}
#endif

/*============================================================================
 * Filename Handling
 *============================================================================*/

#ifdef _WIN32
namespace {
// Purpose: Copy a wide-character filename string (Windows-only).
// Internal: Wrapper around wmemcpy that includes null terminator. POSIX uses strcpy directly.
void name_cpy(fds_nchar_t *dst, const fds_nchar_t *src) {
	const size_t len = wcslen(src) + 1;
	wmemcpy(dst, src, len);
}
} // anonymous namespace
#else
# define name_cpy	strcpy	// Copy name (fds_nchar_t string)
#endif

namespace {
// Filename suffixes [datafile,lockfile][without,with FDS_NOSUBDIR]
const fds_nchar_t *const fds_suffixes[2][2] = {
	{ FDS_FNAME("/data.mdb"), FDS_FNAME("")      },
	{ FDS_FNAME("/lock.mdb"), FDS_FNAME("-lock") }
};
} // anonymous namespace

// Purpose: Initialize filename structure from user-provided path, optionally allocating space for suffix.
// Public: Returns fds::Error::Success (0) or ENOMEM. Caller must call free() on fname->mn_val if mn_alloced is set.
// Internal: With FDS_NOSUBDIR|FDS_NOLOCK, uses path directly (no alloc). Otherwise allocates buffer
//           with space for suffix ("/data.mdb", "/lock.mdb", "-lock"). Windows version converts UTF-8 to UTF-16.
int ESECT
fname_init(const char *path, unsigned envflags, FDS_name *fname)
{
	const int no_suffix = F_ISSET(envflags, static_cast<unsigned>(fds::DbFlags::NoSubDir) | static_cast<unsigned>(fds::DbFlags::NoLock));
	fname->mn_alloced = 0;
#ifdef _WIN32
	return utf8_to_utf16(path, fname, no_suffix ? 0 : FDS_SUFFLEN);
#else
	fname->mn_len = strlen(path);
	if (no_suffix)
		fname->mn_val = (char *) path;
	else if ((fname->mn_val = (char *)malloc(fname->mn_len + FDS_SUFFLEN+1)) != NULL) {
		fname->mn_alloced = 1;
		strcpy(fname->mn_val, path);
	}
	else
		return ENOMEM;
	return 0;
#endif
}

/*============================================================================
 * File Operations
 *============================================================================*/

// Purpose: Get the size of an open file in bytes.
// Public: Returns fds::Error::Success (0) or system error code. Size returned via output parameter.
// Internal: Uses GetFileSizeEx on Windows, fstat on POSIX.
int ESECT
fsize(HANDLE fd, fds::size_t *size)
{
#ifdef _WIN32
	LARGE_INTEGER fsize = {};

	if (!GetFileSizeEx(fd, &fsize))
		return ErrCode();

	*size = fsize.QuadPart;
#else
	struct stat st = {};

	if (fstat(fd, &st))
		return ErrCode();

	*size = st.st_size;
#endif
	return 0;
}

// Purpose: Open a database or lock file with appropriate flags for the requested operation type.
// Public: Returns fds::Error::Success (0) or system error code. File handle returned via res parameter.
// Internal: Appends appropriate suffix to fname (data.mdb or lock.mdb based on FDS_NOSUBDIR).
//           Sets platform-specific flags: CLOEXEC for lock/meta files, O_DIRECT/F_NOCACHE for copies,
//           write-through for meta writes. which param selects: RDONLY, RDWR, META, COPY, LOCKS, OVERLAPPED.
int ESECT
fopen(const fds::db *env, FDS_name *fname,
	enum fds::internal::fds_fopen_type which, fds::mode_t mode,
	HANDLE *res)
{
	int rc = 0;
#ifdef _WIN32
	DWORD acc = GENERIC_READ | GENERIC_WRITE;
	DWORD share = FILE_SHARE_READ | FILE_SHARE_WRITE;
	DWORD disp = OPEN_ALWAYS;
	DWORD attrs = FILE_ATTRIBUTE_NORMAL;
	(void)mode;
#else
	int flags;
#endif

	if (fname->mn_alloced)		/* modifiable copy */
		name_cpy(fname->mn_val + fname->mn_len,
			fds_suffixes[which==fds::internal::FDS_O_LOCKS][F_ISSET(env->me_flags, static_cast<unsigned>(fds::DbFlags::NoSubDir))]);

	/* The directory must already exist.  Usually the file need not.
	 * FDS_O_META requires the file because we already created it using
	 * FDS_O_RDWR.  FDS_O_COPY must not overwrite an existing file.
	 *
	 * With FDS_O_COPY we do not want the OS to cache the writes, since
	 * the source data is already in the OS cache.
	 *
	 * The lockfile needs FD_CLOEXEC (close file descriptor on exec*())
	 * to avoid the flock() issues noted under Caveats in fds.h.
	 * Also set it for other filehandles which the user cannot get at
	 * and close himself, which he may need after fork().  I.e. all but
	 * me_fd, which programs do use via db_get_fd().
	 */

#ifdef _WIN32
	switch (which) {
	case fds::internal::FDS_O_OVERLAPPED: 	/* for unbuffered asynchronous writes (write-through mode)*/
		acc = GENERIC_WRITE;
		disp = OPEN_EXISTING;
		attrs = FILE_FLAG_OVERLAPPED|FILE_FLAG_WRITE_THROUGH;
		break;
	case fds::internal::FDS_O_RDONLY:			/* read-only datafile */
		acc = GENERIC_READ;
		disp = OPEN_EXISTING;
		break;
	case fds::internal::FDS_O_META:			/* for writing metapages */
		acc = GENERIC_WRITE;
		disp = OPEN_EXISTING;
		attrs = FILE_ATTRIBUTE_NORMAL|FILE_FLAG_WRITE_THROUGH;
		break;
	case fds::internal::FDS_O_COPY:			/* db_copy() & co */
		acc = GENERIC_WRITE;
		share = 0;
		disp = CREATE_NEW;
		attrs = FILE_FLAG_NO_BUFFERING|FILE_FLAG_WRITE_THROUGH;
		break;
	default: break;	/* silence gcc -Wswitch (not all enum values handled) */
	}
	HANDLE fd = CreateFileW(fname->mn_val, acc, share, nullptr, disp, attrs, nullptr);
#else
	HANDLE fd = open(fname->mn_val, which & fds::internal::FDS_O_MASK, mode);
#endif

	if (fd == INVALID_HANDLE_VALUE)
		rc = ErrCode();
#ifndef _WIN32
	else {
		if (which != fds::internal::FDS_O_RDONLY && which != fds::internal::FDS_O_RDWR) {
			/* Set CLOEXEC if we could not pass it to open() */
			if (!FDS_CLOEXEC && (flags = fcntl(fd, F_GETFD)) != -1)
				(void) fcntl(fd, F_SETFD, flags | FD_CLOEXEC);
		}
		if (which == fds::internal::FDS_O_COPY && env->me_psize >= env->me_os_psize) {
			/* This may require buffer alignment.  There is no portable
			 * way to ask how much, so we require OS pagesize alignment.
			 */
# ifdef F_NOCACHE	/* __APPLE__ */
			(void) fcntl(fd, F_NOCACHE, 1);
# elif defined O_DIRECT
			/* open(...O_DIRECT...) would break on filesystems without
			 * O_DIRECT support (ITS#7682). Try to set it here instead.
			 */
			if ((flags = fcntl(fd, F_GETFL)) != -1)
				(void) fcntl(fd, F_SETFL, flags | O_DIRECT);
# endif
		}
	}
#endif	/* !_WIN32 */

	*res = fd;
	return rc;
}

} // namespace fds::internal

/*============================================================================
 * Environment Creation (PUBLIC API)
 *============================================================================*/

namespace fds {

// Purpose: Allocate and initialize a new environment handle with default settings.
// Public: Returns fds::Error::Success (0) or ENOMEM. Must call db_open() before use, db_close() to free.
//         Default settings: 126 readers, 0 named DBs, invalid file handles.
// Internal: Zero-initializes struct, sets me_maxreaders=DEFAULT_READERS, me_maxdbs=CORE_DBS,
//           file handles to INVALID_HANDLE_VALUE, captures current PID and OS page size.
int ESECT
db_create(db **env)
{
	db *e = (db *)calloc(1, sizeof(db));
	if (!e)
		return ENOMEM;

	e->me_maxreaders = DEFAULT_READERS;
	e->me_maxdbs = e->me_numdbs = CORE_DBS;
	e->me_fd = INVALID_HANDLE_VALUE;
	e->me_lfd = INVALID_HANDLE_VALUE;
	e->me_mfd = INVALID_HANDLE_VALUE;
#ifdef FDS_USE_POSIX_SEM
	e->me_rmutex = SEM_FAILED;
	e->me_wmutex = SEM_FAILED;
#elif defined FDS_USE_SYSV_SEM
	e->me_rmutex->semid = -1;
	e->me_wmutex->semid = -1;
#endif
	e->me_pid = getpid();
	GET_PAGESIZE(e->me_os_psize);
	VGMEMP_CREATE(e,0,0);
	*env = e;
	FDS_TRACE(("%p", e));
	return 0;
}

} // namespace fds

namespace fds::internal {

/*============================================================================
 * Memory Mapping
 *============================================================================*/

// Purpose: Create memory mapping of the database file into process address space.
// Internal: Returns fds::Error::Success (0) or error (EBUSY if addr hint not honored). Called internally by db_open.
// Internal: Windows: uses NtCreateSection + NtMapViewOfSection with SEC_RESERVE for sparse allocation.
//           POSIX: uses mmap with MAP_SHARED, optionally ftruncate for WRITEMAP, madvise for NORDAHEAD.
//           Sets up env->me_map and env->me_metas[0..1] pointers. FDS_VL32 mode maps only meta pages.
int ESECT
db_map(fds::db *env, void *addr)
{
	const unsigned int flags = env->me_flags;
#ifdef _WIN32
	int rc;
	int access = SECTION_MAP_READ;
	HANDLE mh = nullptr;
	void *map = nullptr;
	SIZE_T msize = 0;
	ULONG pageprot = PAGE_READONLY;
	ULONG secprot = PAGE_READONLY;
	ULONG alloctype = 0;

	if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
		access |= SECTION_MAP_WRITE;
		pageprot = PAGE_READWRITE;
	}
	if (flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) {
		secprot = PAGE_READONLY;
		msize = 0;
		alloctype = 0;
	} else {
		secprot = PAGE_READWRITE;
		msize = env->me_mapsize;
		alloctype = MEM_RESERVE;
	}

	// Some users are afraid of seeing their disk space getting used all at once,
	// so the default is now to do incremental file growth. But that has a large
	// performance impact, so give the option of allocating the file up front.
#ifdef FDS_FIXEDSIZE
	LARGE_INTEGER fsize = {};
	fsize.LowPart = msize & 0xffffffff;
	fsize.HighPart = msize >> 16 >> 16;
	rc = NtCreateSection(&mh, access, NULL, &fsize, secprot, SEC_RESERVE, env->me_fd);
#else
	rc = NtCreateSection(&mh, access, nullptr, nullptr, secprot, SEC_RESERVE, env->me_fd);
#endif
	if (rc)
		return static_cast<int>(nt2win32(rc));
	map = addr;
#ifdef FDS_VL32
	msize = NUM_METAS * env->me_psize;
#endif
	rc = NtMapViewOfSection(mh, GetCurrentProcess(), &map, 0, 0, nullptr, &msize, ViewUnmap, alloctype, pageprot);
#ifdef FDS_VL32
	env->me_fmh = mh;
#else
	NtClose(mh);
#endif
	if (rc)
		return static_cast<int>(nt2win32(rc));
	env->me_map = (char *)map;
#else
	int mmap_flags = MAP_SHARED;
	int prot = PROT_READ;
#ifdef MAP_NOSYNC	/* Used on FreeBSD */
	if (flags & static_cast<unsigned>(fds::DbFlags::NoSync))
		mmap_flags |= MAP_NOSYNC;
#endif
#ifdef FDS_VL32
	(void) flags;
	env->me_map = (char *)mmap(addr, NUM_METAS * env->me_psize, prot, mmap_flags,
		env->me_fd, 0);
	if (env->me_map == MAP_FAILED) {
		env->me_map = NULL;
		return ErrCode();
	}
#else
	if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
		prot |= PROT_WRITE;
		if (ftruncate(env->me_fd, env->me_mapsize) < 0)
			return ErrCode();
	}
	env->me_map = (char *)mmap(addr, env->me_mapsize, prot, mmap_flags,
		env->me_fd, 0);
	if (env->me_map == MAP_FAILED) {
		env->me_map = NULL;
		return ErrCode();
	}

	if (flags & static_cast<unsigned>(fds::DbFlags::NoRdAhead)) {
		/* Turn off readahead. It's harmful when the DB is larger than RAM. */
#ifdef MADV_RANDOM
		madvise(env->me_map, env->me_mapsize, MADV_RANDOM);
#else
#ifdef POSIX_MADV_RANDOM
		posix_madvise(env->me_map, env->me_mapsize, POSIX_MADV_RANDOM);
#endif /* POSIX_MADV_RANDOM */
#endif /* MADV_RANDOM */
	}
#endif /* _WIN32 */

	/* Can happen because the address argument to mmap() is just a
	 * hint.  mmap() can pick another, e.g. if the range is in use.
	 * The MAP_FIXED flag would prevent that, but then mmap could
	 * instead unmap existing pages to make room for the new map.
	 */
	if (addr && env->me_map != addr)
		return EBUSY;	/* TODO: Make a new FDS_* error code? */
#endif

	FDS_page *const p = (FDS_page *)env->me_map;
	env->me_metas[0] = (FDS_meta *)METADATA(p);
	env->me_metas[1] = (FDS_meta *)((char *)env->me_metas[0] + env->me_psize);

	return 0;
}

} // namespace fds::internal

/*============================================================================
 * Internal Member Function Forwarding Implementations
 *============================================================================*/

namespace fds {

// Forward internal member function calls to freestanding functions
// Note: db_pick_meta, db_read_header, db_init_meta are at global scope (declared in meta.h)
// while db_map, db_share_locks, db_excl_lock, db_setup_locks are in fds::internal namespace
FDS_meta* db::pick_meta() const { return db_pick_meta(this); }
int db::map(void *addr) { return fds::internal::db_map(this, addr); }
int db::read_header(int prev, FDS_meta *meta) { return db_read_header(this, prev, meta); }
int db::init_meta(FDS_meta *meta) { return db_init_meta(this, meta); }
int db::share_locks(int *excl) { return fds::internal::db_share_locks(this, excl); }
int db::excl_lock(int *excl) { return fds::internal::db_excl_lock(this, excl); }
int db::setup_locks(FDS_name *fname, int mode, int *excl) { return fds::internal::db_setup_locks(this, fname, mode, excl); }
// Note: db::mname_init() is defined later, after the anonymous namespace where db_mname_init lives

} // namespace fds

/*============================================================================
 * Environment Configuration (PUBLIC API)
 *============================================================================*/

namespace fds {

// Purpose: Set the memory map size (maximum database size) for the environment.
// Public: Returns fds::Error::Success (0) or EINVAL (if active txn exists). Can be called before or after open.
//         If called after open with size=0, uses current DB size. Size is silently rounded up to fit existing data.
// Internal: Before open: just stores size. After open: unmaps and remaps with new size (not for FDS_VL32).
//           Updates me_maxpg based on new size. Thread safety: caller must ensure no active transactions.
int ESECT
db::set_mapsize(fds::size_t size)
{
	/* If env is already open, caller is responsible for making
	 * sure there are no active txns.
	 */
	if (this->me_map) {
		if (this->me_txn)
			return EINVAL;
		FDS_meta *const meta = this->pick_meta();
		if (!size)
			size = meta->mm_mapsize;
		{
			/* Silently round up to minimum if the size is too small */
			const fds::size_t minsize = (meta->mm_last_pg + 1) * this->me_psize;
			if (size < minsize)
				size = minsize;
		}
#ifndef FDS_VL32
		/* For FDS_VL32 this bit is a noop since we dynamically remap
		 * chunks of the DB anyway.
		 */
		munmap(this->me_map, this->me_mapsize);
		this->me_mapsize = size;
		void *const old = (this->me_flags & static_cast<unsigned>(fds::DbFlags::FixedMap)) ? this->me_map : nullptr;
		const int rc = this->map(old);
		if (rc)
			return rc;
#endif /* !FDS_VL32 */
	}
	this->me_mapsize = size;
	if (this->me_psize)
		this->me_maxpg = this->me_mapsize / this->me_psize;
	FDS_TRACE(("%p, %" Yu"", this, size));
	return 0;
}

// Purpose: Set the maximum number of named databases allowed in the environment.
// Public: Returns fds::Error::Success (0) or EINVAL (if env already open). Must be called before open().
//         Value of 0 means only the main unnamed database is available.
// Internal: Adds CORE_DBS (2) to requested count for internal FREE_TID and MAIN_TID.
int ESECT
db::set_max_tables(fds::tid dbs)
{
	if (this->me_map)
		return EINVAL;
	this->me_maxdbs = dbs + CORE_DBS;
	FDS_TRACE(("%p, %u", this, dbs));
	return 0;
}

// Purpose: Set the maximum number of concurrent reader slots in the lock table.
// Public: Returns fds::Error::Success (0) or EINVAL (if env open or readers < 1). Must be called before open().
//         Default is 126. First process to open env determines actual value stored in lock file.
// Internal: Affects size of reader table in shared lock file. Larger values use more shared memory.
int ESECT
db::set_max_readers(unsigned int readers)
{
	if (this->me_map || readers < 1)
		return EINVAL;
	this->me_maxreaders = readers;
	FDS_TRACE(("%p, %u", this, readers));
	return 0;
}

// Purpose: Get the maximum number of reader slots configured for the environment.
// Public: Returns fds::Error::Success (0) or EINVAL (if readers is NULL). Can be called at any time.
// Internal: Simply returns me_maxreaders field. Value reflects lock file setting after open.
int ESECT
db::get_max_readers(unsigned int *readers)
{
	if (!readers)
		return EINVAL;
	*readers = this->me_maxreaders;
	return 0;
}

// Purpose: Set or clear runtime-changeable environment flags.
// Public: Returns fds::Error::Success (0) or EINVAL (if flag not in CHANGEABLE set). Can be called after open.
//         Changeable flags: FDS_NOSYNC, FDS_NOMETASYNC, FDS_MAPASYNC, FDS_NOMEMINIT.
// Internal: Directly modifies me_flags. Thread safety: changes are not atomic with transactions.
int ESECT
db::set_flags(unsigned int flag, int onoff)
{
	if (flag & ~CHANGEABLE)
		return EINVAL;
	if (onoff)
		this->me_flags |= flag;
	else
		this->me_flags &= ~flag;
	return 0;
}

// Purpose: Get the current environment flags.
// Public: Returns fds::Error::Success (0) or EINVAL (if arg is NULL). Can be called at any time.
//         Returns only user-visible flags (CHANGEABLE|CHANGELESS), not internal flags.
// Internal: Masks me_flags to exclude internal-only flag bits.
int ESECT
db::get_flags(unsigned int *arg)
{
	if (!arg)
		return EINVAL;

	*arg = this->me_flags & (CHANGEABLE|CHANGELESS);
	return 0;
}

// Purpose: Store an arbitrary user-provided pointer in the environment for later retrieval.
// Public: Returns fds::Error::Success (0). Can be called at any time.
//         Useful for passing application context to comparison functions or callbacks.
// Internal: Simply stores pointer in me_userctx field. FDS does not dereference or free this pointer.
int ESECT
db::set_userctx(void *ctx)
{
	this->me_userctx = ctx;
	return 0;
}

// Purpose: Retrieve the user-provided context pointer previously stored via db_set_userctx.
// Public: Returns the stored pointer, or NULL if no context was set.
// Internal: Simply returns me_userctx field. No memory management is performed.
void * ESECT
db::get_userctx()
{
	return this->me_userctx;
}

// Purpose: Set a custom assertion failure callback for debugging.
// Public: Returns fds::Error::Success (0). Callback receives env and message string.
//         Only effective in debug builds (!NDEBUG). Callback is invoked before abort().
// Internal: Stores function pointer in me_assert_func. If NDEBUG defined, this is a no-op.
int ESECT
db::set_assert(fds::assert_func *func)
{
#ifndef NDEBUG
	this->me_assert_func = func;
#endif
	return 0;
}

// Purpose: Get the path that was used to open the environment.
// Public: Returns fds::Error::Success (0) or EINVAL (if arg is NULL). Only valid after open().
//         Returned pointer is valid until close(). Do not modify or free it.
// Internal: Returns me_path which is a strdup'd copy of the path passed to open.
int ESECT
db::get_path(const char **arg)
{
	if (!arg)
		return EINVAL;

	*arg = this->me_path;
	return 0;
}

// Purpose: Get the file descriptor/handle for the database file.
// Public: Returns fds::Error::Success (0) or EINVAL (if arg is NULL). Only valid after open().
//         Caller must not close this handle. Useful for flock() or other file operations.
// Internal: Returns me_fd, the main data file handle opened during open.
int ESECT
db::get_fd(fds::filehandle_t *arg)
{
	if (!arg)
		return EINVAL;

	*arg = this->me_fd;
	return 0;
}

// Purpose: Get the maximum key size supported by this environment.
// Public: Returns max key size in bytes. Can be called after db_create() (uses page size).
//         Default page size (4096) gives max key of 511 bytes. Formula: (pagesize/2) - 42 - sizeof(indx_t).
// Internal: Uses ENV_MAXKEY macro which depends on me_psize.
int ESECT
db::get_max_keysize()
{
	return ENV_MAXKEY(this);
}

} // namespace fds

namespace fds::internal {

/*============================================================================
 * UTF-8 to UTF-16 Conversion (Windows)
 *============================================================================*/

#if defined(_WIN32)
// Purpose: Convert UTF-8 string to UTF-16 wide string for Windows API calls.
// Internal: Windows-only. Returns fds::Error::Success (0), ENOMEM, or Windows error code.
//         Allocates dst->mn_val which caller must free. xtra reserves extra wchar_t slots.
// Internal: Two-pass: first call gets required length, second fills allocated buffer.
int ESECT
utf8_to_utf16(const char *src, FDS_name *dst, int xtra)
{
	int need = 0;
	wchar_t *result = nullptr;
	for (;;) {					/* malloc result, then fill it in */
		need = MultiByteToWideChar(CP_UTF8, 0, src, -1, result, need);
		if (!need) {
			const int rc = ErrCode();
			free(result);
			return rc;
		}
		if (!result) {
			result = (wchar_t *)malloc(sizeof(wchar_t) * (need + xtra));
			if (!result)
				return ENOMEM;
			continue;
		}
		dst->mn_alloced = 1;
		dst->mn_len = need - 1;
		dst->mn_val = result;
		return 0;
	}
}
#endif /* defined(_WIN32) */

} // namespace fds::internal

/*============================================================================
 * Meta Page Read/Write Operations (declared in meta.h at global scope)
 *============================================================================*/

// Purpose: Read and validate meta page(s) from database file during environment open.
// Public: Called by db_open(). Returns ENOENT for new file, fds::Error::Invalid for corrupt file.
// Internal: Reads both meta pages, validates magic/version, selects newest (or oldest if prev=1).
//   Does not require file to be mapped yet; uses pread() at fixed offsets.
int ESECT
db_read_header(fds::db *env, int prev, FDS_meta *meta)
{
	FDS_metabuf pbuf;
	enum { Size = sizeof(pbuf) };

	/* We don't know the page size yet, so use a minimum value.
	 * Read both meta pages so we can use the latest one.
	 */

	for (int i = 0, off = 0; i < NUM_METAS; i++, off += static_cast<int>(meta->mm_psize)) {
		int rc;
#ifdef _WIN32
		DWORD len;
		OVERLAPPED ov;
		memset(&ov, 0, sizeof(ov));
		ov.Offset = off;
		rc = ReadFile(env->me_fd, &pbuf, Size, &len, &ov) ? (int)len : -1;
		if (rc == -1 && ErrCode() == ERROR_HANDLE_EOF)
			rc = 0;
#else
		rc = pread(env->me_fd, &pbuf, Size, off);
#endif
		if (rc != Size) {
			if (rc == 0 && off == 0)
				return ENOENT;
			rc = rc < 0 ? (int)ErrCode() : static_cast<int>(fds::Error::Invalid);
			DPRINTF(("read: %s", fds::errstr(rc)));
			return rc;
		}

		FDS_page *const p = (FDS_page *)&pbuf;

		if (!(p->mp_flags & to_uint16(PageFlags::Meta))) {
			DPRINTF(("page %" Yu" not a meta page", p->mp_pgno));
			return static_cast<int>(fds::Error::Invalid);
		}

		FDS_meta *const m = (FDS_meta *)METADATA(p);
		if (m->mm_magic != FDS_MAGIC) {
			DPUTS("meta has invalid magic");
			return static_cast<int>(fds::Error::Invalid);
		}

		if (m->mm_version != FDS_DATA_VERSION) {
			DPRINTF(("database is version %u, expected version %u",
				m->mm_version, FDS_DATA_VERSION));
			return static_cast<int>(fds::Error::VersionMismatch);
		}

		if (off == 0 || (prev ? m->mm_txnid < meta->mm_txnid : m->mm_txnid > meta->mm_txnid))
			*meta = *m;
	}
	return 0;
}

// Purpose: Initialize meta page structure with default values for a new database.
// Public: Called when creating new database file. Sets magic, version, page size, empty roots.
// Internal: Sets FREE_TID flags to TableFlags::IntegerKey (txnid keys). Both md_root = P_INVALID (empty).
void ESECT
db_init_meta0(fds::db *env, FDS_meta *meta)
{
	meta->mm_magic = FDS_MAGIC;
	meta->mm_version = FDS_DATA_VERSION;
	meta->mm_mapsize = env->me_mapsize;
	meta->mm_psize = env->me_psize;
	meta->mm_last_pg = NUM_METAS-1;
	meta->mm_flags = env->me_flags & 0xffff;
	meta->mm_flags |= static_cast<unsigned>(fds::TableFlags::IntegerKey); /* this is mm_dbs[FREE_TID].md_flags */
	meta->mm_dbs[FREE_TID].md_root = P_INVALID;
	meta->mm_dbs[MAIN_TID].md_root = P_INVALID;
}

// Purpose: Write initial meta pages to a newly created database file.
// Public: Called once when creating database. Writes pages 0 and 1 with mm_txnid 0 and 1.
// Internal: Allocates page-aligned buffer, formats both meta pages, writes with pwrite/WriteFile.
//   Page 1 gets mm_txnid=1 so it becomes the "current" meta page.
int ESECT
db_init_meta(fds::db *env, FDS_meta *meta)
{
#ifdef _WIN32
	DWORD len;
	OVERLAPPED ov;
	memset(&ov, 0, sizeof(ov));
#define DO_PWRITE(rc, fd, ptr, size, len, pos)	do { \
	ov.Offset = (pos);	\
	(rc) = WriteFile((fd), (ptr), (size), &(len), &ov);	} while(0)
#else
	int len;
#define DO_PWRITE(rc, fd, ptr, size, len, pos)	do { \
	(len) = pwrite((fd), (ptr), (size), (pos));	\
	if ((len) == -1 && ErrCode() == EINTR) continue; \
	(rc) = ((len) >= 0); break; } while(1)
#endif
	DPUTS("writing new meta page");

	const unsigned int psize = env->me_psize;

	FDS_page *const p = (FDS_page *)calloc(NUM_METAS, psize);
	if (!p)
		return ENOMEM;
	p->mp_pgno = 0;
	p->mp_flags = to_uint16(PageFlags::Meta);
	*(FDS_meta *)METADATA(p) = *meta;

	FDS_page *const q = (FDS_page *)((char *)p + psize);
	q->mp_pgno = 1;
	q->mp_flags = to_uint16(PageFlags::Meta);
	*(FDS_meta *)METADATA(q) = *meta;

	int rc;
	DO_PWRITE(rc, env->me_fd, p, psize * NUM_METAS, len, 0);
	if (!rc)
		rc = ErrCode();
	else if ((unsigned)len == psize * NUM_METAS)
		rc = 0;
	else
		rc = ENOSPC;
	free(p);
	return rc;
}

namespace fds::internal {

// Purpose: Persist transaction commit by writing updated meta page to disk.
// Internal: Called internally at end of txn_commit(). Returns 0 on success, sets FDS_FATAL_ERROR on failure.
// Alternates between meta pages 0/1 based on txnid parity. WRITEMAP mode updates in-place with msync;
//   otherwise pwrite() to me_mfd (O_DSYNC fd) or me_fd. On write failure, writes old data back to invalidate cache.
int
db_write_meta(fds::txn* txn)
{
	const int toggle = static_cast<int>(txn->mt_txnid & 1);
	DPRINTF(("writing meta page %d for root page %" Yu,
		toggle, txn->mt_dbs[MAIN_TID].md_root));

	fds::db* const env = txn->mt_env;
	const unsigned flags = txn->mt_flags | env->me_flags;
	FDS_meta* const mp = env->me_metas[toggle];
	fds::size_t mapsize = env->me_metas[toggle ^ 1]->mm_mapsize;
	/* Persist any increases of mapsize config */
	if (mapsize < env->me_mapsize)
		mapsize = env->me_mapsize;

	/* Helper lambdas for common exit paths */
	auto success_exit = [&]() {
		/* Memory ordering issues are irrelevant; since the entire writer
		 * is wrapped by wmutex, all of these changes will become visible
		 * after the wmutex is unlocked. Since the DB is multi-version,
		 * readers will get consistent data regardless of how fresh or
		 * how stale their view of these values is.
		 */
		if (env->me_txns)
			env->me_txns->mti_txnid = txn->mt_txnid;
		return 0;
	};

	auto fail_exit = [&](int rc) {
		env->me_flags |= FDS_FATAL_ERROR;
		return rc;
	};

#ifndef _WIN32 /* We don't want to ever use MSYNC/FlushViewOfFile in Windows */
	if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
		mp->mm_mapsize = mapsize;
		mp->mm_dbs[FREE_TID] = txn->mt_dbs[FREE_TID];
		mp->mm_dbs[MAIN_TID] = txn->mt_dbs[MAIN_TID];
		mp->mm_last_pg = txn->mt_next_pgno - 1;
#if (__GNUC__ * 100 + __GNUC_MINOR__ >= 404) && /* TODO: portability */	\
	!(defined(__i386__) || defined(__x86_64__))
		/* LY: issue a memory barrier, if not x86. ITS#7969 */
		__sync_synchronize();
#endif
		mp->mm_txnid = txn->mt_txnid;
		if (!(flags & (static_cast<unsigned>(fds::DbFlags::NoMetaSync) | static_cast<unsigned>(fds::DbFlags::NoSync)))) {
			unsigned meta_size = env->me_psize;
			int sync_flags = (env->me_flags & static_cast<unsigned>(fds::DbFlags::MapAsync)) ? MS_ASYNC : MS_SYNC;
			char* ptr = (char*)mp - PAGEHDRSZ;
			/* POSIX msync() requires ptr = start of OS page */
			const int r2 = (ptr - env->me_map) & (env->me_os_psize - 1);
			ptr -= r2;
			meta_size += r2;
			if (FDS_MSYNC(ptr, meta_size, sync_flags)) {
				return fail_exit(ErrCode());
			}
		}
		return success_exit();
	}
#endif

	/* Save old meta values for rollback on failure */
	FDS_meta metab;
	metab.mm_txnid = mp->mm_txnid;
	metab.mm_last_pg = mp->mm_last_pg;

	FDS_meta meta;
	meta.mm_mapsize = mapsize;
	meta.mm_dbs[FREE_TID] = txn->mt_dbs[FREE_TID];
	meta.mm_dbs[MAIN_TID] = txn->mt_dbs[MAIN_TID];
	meta.mm_last_pg = txn->mt_next_pgno - 1;
	meta.mm_txnid = txn->mt_txnid;

	FDS_OFF_T off = offsetof(FDS_meta, mm_mapsize);
	char* ptr = (char*)&meta + off;
	const int len = static_cast<int>(sizeof(FDS_meta) - off);
	off += (char*)mp - env->me_map;

	/* Write to the SYNC fd unless FDS_NOSYNC/FDS_NOMETASYNC.
	 * (me_mfd goes to the same file as me_fd, but writing to it
	 * also syncs to disk.  Avoids a separate fdatasync() call.)
	 */
	const HANDLE mfd = (flags & (static_cast<unsigned>(fds::DbFlags::NoSync) | static_cast<unsigned>(fds::DbFlags::NoMetaSync))) ? env->me_fd : env->me_mfd;

	/* Helper to write old meta back on failure (prevents stale pagecache data) */
	auto write_old_meta_and_fail = [&](int rc) {
		DPUTS("write failed, disk error?");
		/* On a failure, the pagecache still contains the new data.
		 * Write some old data back, to prevent it from being used.
		 * Use the non-SYNC fd; we know it will fail anyway.
		 */
		meta.mm_last_pg = metab.mm_last_pg;
		meta.mm_txnid = metab.mm_txnid;
#ifdef _WIN32
		OVERLAPPED ov = {};
		ov.Offset = static_cast<DWORD>(off);
		WriteFile(env->me_fd, ptr, len, nullptr, &ov);
#else
		(void)pwrite(env->me_fd, ptr, len, off);
#endif
		return fail_exit(rc);
	};

#ifdef _WIN32
	{
		OVERLAPPED ov = {};
		ov.Offset = static_cast<DWORD>(off);
		DWORD written = 0;
		if (!WriteFile(mfd, ptr, len, &written, &ov) || static_cast<int>(written) != len) {
			int rc = (written == 0) ? static_cast<int>(ErrCode()) : EIO;
			return write_old_meta_and_fail(rc);
		}
	}
#else
	/* Loop handles EINTR retries on Unix */
	while (true) {
		ssize_t written = pwrite(mfd, ptr, len, off);
		if (written == len) {
			break;  /* Success */
		}
		int rc = written < 0 ? static_cast<int>(ErrCode()) : EIO;
		if (rc == EINTR) {
			continue;  /* Retry on interrupt */
		}
		return write_old_meta_and_fail(rc);
	}
#endif

	/* MIPS has cache coherency issues, this is a no-op everywhere else */
	CACHEFLUSH(env->me_map + off, len, DCACHE);

	return success_exit();
}

} // namespace fds::internal (db_write_meta)

// Purpose: Select the active meta page (newest transaction) for read operations.
// Public: Called at transaction start to get current database snapshot.
// Internal: Compares mm_txnid of both meta pages. FDS_PREVSNAPSHOT flag inverts selection
//   for recovery tools that need to access the previous snapshot.
FDS_meta *
db_pick_meta(const fds::db *env)
{
	FDS_meta *const *metas = env->me_metas;
	return metas[ (metas[0]->mm_txnid < metas[1]->mm_txnid) ^
		((env->me_flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot)) != 0) ];
}

namespace fds::internal {

/*============================================================================
 * Environment Sync Operations
 *============================================================================*/

// Purpose: Flush dirty pages to disk, syncing up to specified page count.
// Public: Internal helper for db_sync(). Returns 0 on success, EACCES if read-only, or ErrCode().
// Internal: WRITEMAP uses msync (MS_ASYNC if FDS_MAPASYNC and !force, else MS_SYNC).
//   Non-WRITEMAP uses fdatasync. On macOS/Windows, WRITEMAP also needs fdatasync after msync.
int
db_sync0(fds::db *env, int force, pgno_t numpgs)
{
	int rc = 0;
	if (env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly))
		return EACCES;
	if (force
#ifndef _WIN32	/* Sync is normally achieved in Windows by doing WRITE_THROUGH writes */
		|| !(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoSync))
#endif
		) {
		if (env->me_flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
			const int flags = ((env->me_flags & static_cast<unsigned>(fds::DbFlags::MapAsync)) && !force)
				? MS_ASYNC : MS_SYNC;
			if (FDS_MSYNC(env->me_map, env->me_psize * numpgs, flags))
				rc = ErrCode();
#if defined(_WIN32) || defined(__APPLE__)
			else if (flags == MS_SYNC && FDS_FDATASYNC(env->me_fd))
				rc = ErrCode();
#endif
		} else {
#ifdef BROKEN_FDATASYNC
			if (env->me_flags & FDS_FSYNCONLY) {
				if (fsync(env->me_fd))
					rc = ErrCode();
			} else
#endif
			if (FDS_FDATASYNC(env->me_fd))
				rc = ErrCode();
		}
	}
	return rc;
}

} // namespace fds::internal

namespace fds {

// Purpose: Flush all committed data to disk for durability.
// Public: API function. force=1 always syncs; force=0 syncs only if FDS_NOSYNC not set.
//         Returns 0 on success, EACCES if read-only. Call after commits if using FDS_NOSYNC.
// Internal: Delegates to db_sync0 with page count from current meta page.
int
db::sync(int force)
{
	FDS_meta *const m = this->pick_meta();
	return fds::internal::db_sync0(this, force, m->mm_last_pg+1);
}

} // namespace fds

namespace fds::internal {

/*============================================================================
 * Reader Thread Cleanup
 *============================================================================*/

// Purpose: Release a reader thread's slot when the thread exits.
// Internal: Called automatically via TLS destructor (pthread_key_create callback or Windows TLS).
//         Not called directly by application code.
// Internal: Clears mr_pid atomically to mark slot available. On Unix, guards against child process
//   calling pthread_exit() after fork() (pid would mismatch). Skips mr_txnid to avoid partial update.
void
db_reader_dest(void *ptr)
{
	FDS_reader *reader = (FDS_reader *)ptr;

#ifndef _WIN32
	if (reader->mr_pid == getpid()) /* catch pthread_exit() in child process */
#endif
		/* We omit the mutex, so do this atomically (i.e. skip mr_txnid) */
		reader->mr_pid = 0;
}

} // namespace fds::internal (before Windows TLS globals)

/*============================================================================
 * Windows TLS Callback Infrastructure (global scope)
 *============================================================================*/

#ifdef _WIN32
// Windows thread-specific callback infrastructure.
// Necessarily platform and compiler-specific. Windows supports up to 1088 keys.
// Assume nobody opens more than 64 environments in a single process; they can
// override MAX_TLS_KEYS if needed.
pthread_key_t fds_tls_keys[MAX_TLS_KEYS];
int fds_tls_nkeys;

namespace {
// Purpose: Windows TLS callback to clean up reader slots when threads exit.
// Public: Not called directly; registered in PE TLS directory via .CRT$XLB section.
// Internal: On DLL_THREAD_DETACH, iterates all registered TLS keys and calls db_reader_dest
//   for each reader slot. Mimics pthread_key_create destructor behavior missing on Windows.
void NTAPI tls_callback(PVOID module, DWORD reason, PVOID ptr)
{
	(void)module;
	(void)ptr;
	switch(reason) {
	case DLL_PROCESS_ATTACH: break;
	case DLL_THREAD_ATTACH: break;
	case DLL_THREAD_DETACH:
		for (int i = 0; i < fds_tls_nkeys; i++) {
			FDS_reader *const r = (FDS_reader *)pthread_getspecific(fds_tls_keys[i]);
			if (r) {
				fds::internal::db_reader_dest(r);
			}
		}
		break;
	case DLL_PROCESS_DETACH: break;
	default: break;
	}
}
} // anonymous namespace
#ifdef __GNUC__
#ifdef _WIN64
const PIMAGE_TLS_CALLBACK fds_tls_cbp __attribute__((section (".CRT$XLB"))) = tls_callback;
#else
PIMAGE_TLS_CALLBACK fds_tls_cbp __attribute__((section (".CRT$XLB"))) = tls_callback;
#endif
#else
#ifdef _WIN64
/* Force some symbol references.
 *	_tls_used forces the linker to create the TLS directory if not already done
 *	fds_tls_cbp prevents whole-program-optimizer from dropping the symbol.
 */
#pragma comment(linker, "/INCLUDE:_tls_used")
#pragma comment(linker, "/INCLUDE:fds_tls_cbp")
#pragma const_seg(".CRT$XLB")
extern "C" const PIMAGE_TLS_CALLBACK fds_tls_cbp;
extern "C" const PIMAGE_TLS_CALLBACK fds_tls_cbp = tls_callback;
#pragma const_seg()
#else	/* _WIN32 */
#pragma comment(linker, "/INCLUDE:__tls_used")
#pragma comment(linker, "/INCLUDE:_fds_tls_cbp")
#pragma data_seg(".CRT$XLB")
extern "C" PIMAGE_TLS_CALLBACK fds_tls_cbp = tls_callback;
#pragma data_seg()
#endif	/* WIN 32/64 */
#endif	/* !__GNUC__ */
#endif /* _WIN32 */

namespace fds::internal {

/*============================================================================
 * Lock Region Management
 *============================================================================*/

// Purpose: Downgrade the exclusive lock on the lock region to a shared lock.
// Public: Called after initializing a new lock region to allow other processes access.
//         Sets *excl to 0 on success, -1 on error (Unix only). Returns 0 or error code.
// Internal: On Windows, acquires shared then releases exclusive (atomic downgrade not supported).
//   On Unix, uses F_RDLCK to atomically replace write lock with read lock. Also publishes
//   the current transaction ID to the shared lock region for other readers.
int ESECT
db_share_locks(fds::db *env, int *excl)
{
	int rc = 0;
	FDS_meta *const meta = env->pick_meta();

	env->me_txns->mti_txnid = meta->mm_txnid;

#ifdef _WIN32
	{
		OVERLAPPED ov;
		/* First acquire a shared lock. The Unlock will
		 * then release the existing exclusive lock.
		 */
		memset(&ov, 0, sizeof(ov));
		if (!LockFileEx(env->me_lfd, 0, 0, 1, 0, &ov)) {
			rc = ErrCode();
		} else {
			UnlockFile(env->me_lfd, 0, 0, 1, 0);
			*excl = 0;
		}
	}
#else
	{
		struct flock lock_info;
		/* The shared lock replaces the existing lock */
		memset((void *)&lock_info, 0, sizeof(lock_info));
		lock_info.l_type = F_RDLCK;
		lock_info.l_whence = SEEK_SET;
		lock_info.l_start = 0;
		lock_info.l_len = 1;
		while ((rc = fcntl(env->me_lfd, F_SETLK, &lock_info)) &&
				(rc = ErrCode()) == EINTR) ;
		*excl = rc ? -1 : 0;	/* error may mean we lost the lock */
	}
#endif

	return rc;
}

// Purpose: Acquire file lock on the lock region, preferring exclusive but accepting shared.
// Public: Called during db_setup_locks to determine if we're the first/only opener.
//         Sets *excl: -1=no/unknown lock, 0=shared (another process has it), 1=exclusive (we're first).
//         Returns 0 on success, error code on failure.
// Internal: Tries exclusive (F_WRLCK/LockFile) first; if EAGAIN/fails, falls back to shared
//   (F_RDLCK/LockFileEx). Exclusive means we must initialize the lock region; shared means
//   we validate existing region. On Unix with POSIX mutex, only tries exclusive once.
int ESECT
db_excl_lock(fds::db *env, int *excl)
{
	int rc = 0;
#ifdef _WIN32
	if (LockFile(env->me_lfd, 0, 0, 1, 0)) {
		*excl = 1;
	} else {
		OVERLAPPED ov;
		memset(&ov, 0, sizeof(ov));
		if (LockFileEx(env->me_lfd, 0, 0, 1, 0, &ov)) {
			*excl = 0;
		} else {
			rc = ErrCode();
		}
	}
#else
	struct flock lock_info;
	memset((void *)&lock_info, 0, sizeof(lock_info));
	lock_info.l_type = F_WRLCK;
	lock_info.l_whence = SEEK_SET;
	lock_info.l_start = 0;
	lock_info.l_len = 1;
	while ((rc = fcntl(env->me_lfd, F_SETLK, &lock_info)) &&
			(rc = ErrCode()) == EINTR) ;
	if (!rc) {
		*excl = 1;
	} else
# ifndef FDS_USE_POSIX_MUTEX
	if (*excl < 0) /* always true when FDS_USE_POSIX_MUTEX */
# endif
	{
		lock_info.l_type = F_RDLCK;
		while ((rc = fcntl(env->me_lfd, F_SETLKW, &lock_info)) &&
				(rc = ErrCode()) == EINTR) ;
		if (rc == 0)
			*excl = 0;
	}
#endif
	return rc;
}


/*============================================================================
 * Hash Functions for Mutex Naming
 *============================================================================*/

#ifdef FDS_USE_HASH
/*
 * hash_64 - 64 bit Fowler/Noll/Vo-0 FNV-1a hash code
 *
 * @(#) $Revision: 5.1 $
 * @(#) $Id: hash_64a.c,v 5.1 2009/06/30 09:01:38 chongo Exp $
 * @(#) $Source: /usr/local/src/cmd/fnv/RCS/hash_64a.c,v $
 *
 *	  http://www.isthe.com/chongo/tech/comp/fnv/index.html
 *
 ***
 *
 * Please do not copyright this code.  This code is in the public domain.
 *
 * LANDON CURT NOLL DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE,
 * INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO
 * EVENT SHALL LANDON CURT NOLL BE LIABLE FOR ANY SPECIAL, INDIRECT OR
 * CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF
 * USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
 * OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
 * PERFORMANCE OF THIS SOFTWARE.
 *
 * By:
 *	chongo <Landon Curt Noll> /\oo/\
 *	  http://www.isthe.com/chongo/
 *
 * Share and Enjoy!	:-)
 */

namespace {
// Purpose: Compute a 64-bit FNV-1a hash of an arbitrary byte buffer.
// Public: Called internally to generate unique mutex/semaphore identifiers from file identity.
//         Takes buffer pointer and length; returns 64-bit hash value.
// Internal: Uses FNV-1a algorithm with standard FNV offset basis (0xcbf29ce484222325) and
//   prime (0x100000001b3). Hash is XOR-then-multiply for each byte. Public domain code from
//   Landon Curt Noll. Used to derive short, unique names for named synchronization objects.
fds_hash_t
hash(const void *val, size_t len)
{
	const unsigned char *s = (const unsigned char *) val;
	const unsigned char *const end = s + len;
	fds_hash_t hval = 0xcbf29ce484222325ULL;
	/*
	 * FNV-1a hash each octet of the buffer
	 */
	while (s < end) {
		hval = (hval ^ *s++) * 0x100000001b3ULL;
	}
	/* return our new hash value */
	return hval;
}

// Purpose: Encode a 64-bit hash value as a compact printable string using base85.
// Public: Called by db_mname_init to convert hash to mutex name suffix.
//         Output buffer must be at least 11 chars. Produces NUL-terminated string.
// Internal: Uses modified RFC1924 ASCII85 alphabet (85 safe printable chars). Repeatedly
//   divides by 85 and maps remainder to alphabet. Max 10 chars for 64-bit value.
//   Not reversible - only needs to be unique, not decodable.
const char fds_a85[]= "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";

void ESECT
pack85(unsigned long long l, char *out)
{
	for (int i = 0; i < 10 && l; i++) {
		*out++ = fds_a85[l % 85];
		l /= 85;
	}
	*out = '\0';
}

// Purpose: Initialize the mutex name buffer with prefix and hashed file identity.
// Public: Called after computing mti_mutexid to prepare for mutex creation/opening.
//         Sets up me_mutexname with prefix + base85-encoded hash; MUTEXNAME() macro adds suffix.
// Internal: Copies MUTEXNAME_PREFIX then appends base85 encoding of mti_mutexid.
//   Final character slot reserved for 'r' or 'w' suffix set by MUTEXNAME() macro.
//   Changes here must update FDS_LOCK_FORMAT to invalidate old lock files.
void ESECT
db_mname_init(fds::db *env)
{
	char *const nm = env->me_mutexname;
	memcpy(nm, MUTEXNAME_PREFIX, sizeof(MUTEXNAME_PREFIX));
	pack85(env->me_txns->mti_mutexid, nm + sizeof(MUTEXNAME_PREFIX));
}
} // anonymous namespace
} // namespace fds::internal

// Member function forwarding for db_mname_init (must be after anonymous namespace)
namespace fds {
void db::mname_init() { db_mname_init(this); }
} // namespace fds

namespace fds::internal {

#endif /* FDS_USE_HASH */


/*============================================================================
 * Lock Region Setup
 *============================================================================*/

// Purpose: Open/create the lock file and initialize or validate the shared lock region.
// Public: Called from db_open before opening the data file. Requires FDS_name from
//         fname_init. Sets *excl to indicate lock type obtained (1=exclusive/new, 0=shared/existing).
//         Returns 0 on success, fds::Error::Invalid if magic mismatch, fds::Error::VersionMismatch if format differs.
// Internal: Complex platform-specific logic:
//   1. Opens/creates lock file (me_lfd), skipped for read-only on read-only filesystem
//   2. Creates TLS key for reader slot cleanup (unless FDS_NOTLS)
//   3. Acquires exclusive lock (first opener) or shared lock (joining existing)
//   4. Sizes lock file for reader table: sizeof(fds::internal::txninfo) + (maxreaders-1)*sizeof(fds::internal::reader)
//   5. Memory-maps lock region to me_txns
//   6. If exclusive: initializes mutexes (platform-specific: Windows named mutex, POSIX sem,
//      SysV sem, or pshared pthread mutex), sets magic/format/txnid
//   7. If shared: validates magic/format, opens existing mutexes
//   Reader table allows up to me_maxreaders concurrent read transactions.
int ESECT
db_setup_locks(fds::db *env, FDS_name *fname, int mode, int *excl)
{
#ifdef _WIN32
#	define FDS_ERRCODE_ROFS	ERROR_WRITE_PROTECT
#else
#	define FDS_ERRCODE_ROFS	EROFS
#endif
#ifdef FDS_USE_SYSV_SEM
	int semid;
	union semun semu;
#endif

	int rc = fopen(env, fname, fds::internal::FDS_O_LOCKS, mode, &env->me_lfd);
	if (rc) {
		/* Omit lockfile if read-only env on read-only filesystem */
		if (rc == FDS_ERRCODE_ROFS && (env->me_flags & static_cast<unsigned>(fds::DbFlags::RdOnly))) {
			return 0;
		}
		return rc;
	}

	if (!(env->me_flags & static_cast<unsigned>(fds::DbFlags::NoTls))) {
		rc = pthread_key_create(&env->me_txkey, db_reader_dest);
		if (rc)
			return rc;
		env->me_flags |= FDS_ENV_TXKEY;
#ifdef _WIN32
		/* Windows TLS callbacks need help finding their TLS info. */
		if (fds_tls_nkeys >= MAX_TLS_KEYS) {
			return static_cast<int>(fds::Error::TlsFull);
		}
		fds_tls_keys[fds_tls_nkeys++] = env->me_txkey;
#endif
	}

	/* Try to get exclusive lock. If we succeed, then
	 * nobody is using the lock region and we should initialize it.
	 */
	if ((rc = env->excl_lock(excl))) return rc;

#ifdef _WIN32
	FDS_OFF_T size = GetFileSize(env->me_lfd, nullptr);
#else
	FDS_OFF_T size = lseek(env->me_lfd, 0, SEEK_END);
	if (size == -1) return ErrCode();
#endif
	FDS_OFF_T rsize = static_cast<FDS_OFF_T>((env->me_maxreaders-1) * sizeof(FDS_reader) + sizeof(FDS_txninfo));
	if (size < rsize && *excl > 0) {
#ifdef _WIN32
		if (SetFilePointer(env->me_lfd, (LONG)rsize, nullptr, FILE_BEGIN) != (DWORD)rsize
			|| !SetEndOfFile(env->me_lfd))
			return ErrCode();
#else
		if (ftruncate(env->me_lfd, rsize) != 0) return ErrCode();
#endif
	} else {
		rsize = size;
		size = rsize - static_cast<FDS_OFF_T>(sizeof(FDS_txninfo));
		env->me_maxreaders = (unsigned)(size/sizeof(FDS_reader) + 1);
	}
	{
#ifdef _WIN32
		HANDLE const mh = CreateFileMapping(env->me_lfd, nullptr, PAGE_READWRITE,
			0, 0, nullptr);
		if (!mh) return ErrCode();
		env->me_txns = (FDS_txninfo *)MapViewOfFileEx(mh, FILE_MAP_WRITE, 0, 0, rsize, nullptr);
		CloseHandle(mh);
		if (!env->me_txns) return ErrCode();
#else
		void *const m = mmap(NULL, rsize, PROT_READ|PROT_WRITE, MAP_SHARED,
			env->me_lfd, 0);
		if (m == MAP_FAILED) return ErrCode();
		env->me_txns = (FDS_txninfo *)m;
#endif
	}
	if (*excl > 0) {
#ifdef _WIN32
		BY_HANDLE_FILE_INFORMATION stbuf;
		struct {
			DWORD volume;
			DWORD nhigh;
			DWORD nlow;
		} idbuf;

		if (!fds_sec_inited) {
			InitializeSecurityDescriptor(&fds_null_sd,
				SECURITY_DESCRIPTOR_REVISION);
			SetSecurityDescriptorDacl(&fds_null_sd, TRUE, nullptr, FALSE);
			fds_all_sa.nLength = sizeof(SECURITY_ATTRIBUTES);
			fds_all_sa.bInheritHandle = FALSE;
			fds_all_sa.lpSecurityDescriptor = &fds_null_sd;
			fds_sec_inited = 1;
		}
		if (!GetFileInformationByHandle(env->me_lfd, &stbuf)) return ErrCode();
		idbuf.volume = stbuf.dwVolumeSerialNumber;
		idbuf.nhigh  = stbuf.nFileIndexHigh;
		idbuf.nlow   = stbuf.nFileIndexLow;
		env->me_txns->mti_mutexid = hash(&idbuf, sizeof(idbuf));
		env->mname_init();
		env->me_rmutex = CreateMutexA(&fds_all_sa, FALSE, MUTEXNAME(env, 'r'));
		if (!env->me_rmutex) return ErrCode();
		env->me_wmutex = CreateMutexA(&fds_all_sa, FALSE, MUTEXNAME(env, 'w'));
		if (!env->me_wmutex) return ErrCode();
#elif defined(FDS_USE_POSIX_SEM)
		struct stat stbuf;
		struct {
			dev_t dev;
			ino_t ino;
		} idbuf;

#if defined(__NetBSD__)
#define	FDS_SHORT_SEMNAMES	1	/* limited to 14 chars */
#endif
		if (fstat(env->me_lfd, &stbuf)) return ErrCode();
		memset(&idbuf, 0, sizeof(idbuf));
		idbuf.dev = stbuf.st_dev;
		idbuf.ino = stbuf.st_ino;
		env->me_txns->mti_mutexid = hash(&idbuf, sizeof(idbuf))
#ifdef FDS_SHORT_SEMNAMES
			/* Max 9 base85-digits.  We truncate here instead of in
			 * db_mname_init() to keep the latter portable.
			 */
			% ((fds_hash_t)85*85*85*85*85*85*85*85*85)
#endif
			;
		env->mname_init();
		/* Clean up after a previous run, if needed:  Try to
		 * remove both semaphores before doing anything else.
		 */
		sem_unlink(MUTEXNAME(env, 'r'));
		sem_unlink(MUTEXNAME(env, 'w'));
		env->me_rmutex = sem_open(MUTEXNAME(env, 'r'), O_CREAT|O_EXCL, mode, 1);
		if (env->me_rmutex == SEM_FAILED) return ErrCode();
		env->me_wmutex = sem_open(MUTEXNAME(env, 'w'), O_CREAT|O_EXCL, mode, 1);
		if (env->me_wmutex == SEM_FAILED) return ErrCode();
#elif defined(FDS_USE_SYSV_SEM)
		const unsigned short vals[2] = {1, 1};
		const key_t key = ftok(fname->mn_val, 'M'); /* fname is lockfile path now */
		if (key == -1)
			return ErrCode();
		semid = semget(key, 2, (mode & 0777) | IPC_CREAT);
		if (semid < 0)
			return ErrCode();
		semu.array = vals;
		if (semctl(semid, 0, SETALL, semu) < 0)
			return ErrCode();
		env->me_txns->mti_semid = semid;
		env->me_txns->mti_rlocked = 0;
		env->me_txns->mti_wlocked = 0;
#else	/* FDS_USE_POSIX_MUTEX: */
		/* Solaris needs this before initing a robust mutex.  Otherwise
		 * it may skip the init and return EBUSY "seems someone already
		 * inited" or EINVAL "it was inited differently".
		 */
		memset(env->me_txns->mti_rmutex, 0, sizeof(*env->me_txns->mti_rmutex));
		memset(env->me_txns->mti_wmutex, 0, sizeof(*env->me_txns->mti_wmutex));

		pthread_mutexattr_t mattr;
		int rc = pthread_mutexattr_init(&mattr);
		if (rc != 0)
			return rc;
		auto mattr_guard = fds::internal::make_scope_exit([&]{ pthread_mutexattr_destroy(&mattr); });

		rc = pthread_mutexattr_setpshared(&mattr, PTHREAD_PROCESS_SHARED);
#ifdef FDS_ROBUST_SUPPORTED
		if (!rc) rc = pthread_mutexattr_setrobust(&mattr, PTHREAD_MUTEX_ROBUST);
#endif
		if (!rc) rc = pthread_mutex_init(env->me_txns->mti_rmutex, &mattr);
		if (!rc) rc = pthread_mutex_init(env->me_txns->mti_wmutex, &mattr);
		if (rc)
			return rc;
#endif	/* _WIN32 || ... */

		env->me_txns->mti_magic = FDS_MAGIC;
		env->me_txns->mti_format = FDS_LOCK_FORMAT;
		env->me_txns->mti_txnid = 0;
		env->me_txns->mti_numreaders = 0;

	} else {
#ifdef FDS_USE_SYSV_SEM
		struct semid_ds buf;
#endif
		if (env->me_txns->mti_magic != FDS_MAGIC) {
			DPUTS("lock region has invalid magic");
			return static_cast<int>(fds::Error::Invalid);
		}
		if (env->me_txns->mti_format != FDS_LOCK_FORMAT) {
			DPRINTF(("lock region has format+version 0x%x, expected 0x%x",
				env->me_txns->mti_format, FDS_LOCK_FORMAT));
			return static_cast<int>(fds::Error::VersionMismatch);
		}
		int rc = ErrCode();
		if (rc && rc != EACCES && rc != EAGAIN) {
			return rc;
		}
#ifdef _WIN32
		env->mname_init();
		env->me_rmutex = OpenMutexA(SYNCHRONIZE, FALSE, MUTEXNAME(env, 'r'));
		if (!env->me_rmutex) return ErrCode();
		env->me_wmutex = OpenMutexA(SYNCHRONIZE, FALSE, MUTEXNAME(env, 'w'));
		if (!env->me_wmutex) return ErrCode();
#elif defined(FDS_USE_POSIX_SEM)
		env->mname_init();
		env->me_rmutex = sem_open(MUTEXNAME(env, 'r'), 0);
		if (env->me_rmutex == SEM_FAILED) return ErrCode();
		env->me_wmutex = sem_open(MUTEXNAME(env, 'w'), 0);
		if (env->me_wmutex == SEM_FAILED) return ErrCode();
#elif defined(FDS_USE_SYSV_SEM)
		semid = env->me_txns->mti_semid;
		semu.buf = &buf;
		/* check for read access */
		if (semctl(semid, 0, IPC_STAT, semu) < 0)
			return ErrCode();
		/* check for write access */
		if (semctl(semid, 0, IPC_SET, semu) < 0)
			return ErrCode();
#endif
	}
#ifdef FDS_USE_SYSV_SEM
	env->me_rmutex->semid = semid;
	env->me_wmutex->semid = semid;
	env->me_rmutex->semnum = 0;
	env->me_wmutex->semnum = 1;
	env->me_rmutex->locked = &env->me_txns->mti_rlocked;
	env->me_wmutex->locked = &env->me_txns->mti_wlocked;
#endif

	return 0;
}

/*============================================================================
 * Environment Open/Close Operations
 *============================================================================*/

// Purpose: Complete environment initialization after lock region setup: read/init meta, map data file.
// Public: Called from db_open after db_setup_locks. prev=1 for FDS_PREVSNAPSHOT recovery mode.
//         Returns 0 on success, or error code (ENOENT for new env if read-only, fds::Error::Problem on Windows).
// Internal: Sequence:
//   1. Windows: loads NTDLL functions (NtCreateSection, NtMapViewOfSection, NtClose)
//   2. Linux ext3/4: checks kernel version for broken fdatasync, sets FDS_FSYNCONLY if needed
//   3. Reads meta page header (db_read_header); if ENOENT, initializes new environment
//   4. Validates/sets me_mapsize: config value, meta value, or minimum for committed data
//   5. For new env without FIXEDMAP: writes initial meta pages before mapping (crash safety)
//   6. Memory-maps data file (db_map), sets up me_metas pointers
//   7. For new env with FIXEDMAP: writes meta after mapping to capture actual address
//   8. Computes derived limits: me_maxfree_1pg, me_nodemax, me_maxkey, me_maxpg
//   9. If prev mode and lock region exists: publishes meta txnid to lock region
int ESECT
db_open2(fds::db *env, int prev)
{
	const unsigned int flags = env->me_flags;
	int newenv = 0;
	int rc;
	FDS_meta meta;

#ifdef _WIN32
	/* Vista+ always use QueryLimited (Windows version > 5) */
	env->me_pidquery = FDS_PROCESS_QUERY_LIMITED_INFORMATION;
	/* Grab functions we need from NTDLL */
	if (!NtCreateSection) {
		HMODULE const h = GetModuleHandleW(L"NTDLL.DLL");
		if (!h)
			return static_cast<int>(fds::Error::Problem);
		NtClose = (NtCloseFunc *)GetProcAddress(h, "NtClose");
		if (!NtClose)
			return static_cast<int>(fds::Error::Problem);
		NtMapViewOfSection = (NtMapViewOfSectionFunc *)GetProcAddress(h, "NtMapViewOfSection");
		if (!NtMapViewOfSection)
			return static_cast<int>(fds::Error::Problem);
		NtCreateSection = (NtCreateSectionFunc *)GetProcAddress(h, "NtCreateSection");
		if (!NtCreateSection)
			return static_cast<int>(fds::Error::Problem);
	}
	env->ovs = 0;
#endif /* _WIN32 */

#ifdef BROKEN_FDATASYNC
	/* ext3/ext4 fdatasync is broken on some older Linux kernels.
	 * https://lkml.org/lkml/2012/9/3/83
	 * Kernels after 3.6-rc6 are known good.
	 * https://lkml.org/lkml/2012/9/10/556
	 * See if the DB is on ext3/ext4, then check for new enough kernel
	 * Kernels 2.6.32.60, 2.6.34.15, 3.2.30, and 3.5.4 are also known
	 * to be patched.
	 */
	{
		struct statfs st;
		fstatfs(env->me_fd, &st);
		while (st.f_type == 0xEF53) {
			struct utsname uts;
			int i;
			uname(&uts);
			if (uts.release[0] < '3') {
				if (!strncmp(uts.release, "2.6.32.", 7)) {
					i = atoi(uts.release+7);
					if (i >= 60)
						break;	/* 2.6.32.60 and newer is OK */
				} else if (!strncmp(uts.release, "2.6.34.", 7)) {
					i = atoi(uts.release+7);
					if (i >= 15)
						break;	/* 2.6.34.15 and newer is OK */
				}
			} else if (uts.release[0] == '3') {
				i = atoi(uts.release+2);
				if (i > 5)
					break;	/* 3.6 and newer is OK */
				if (i == 5) {
					i = atoi(uts.release+4);
					if (i >= 4)
						break;	/* 3.5.4 and newer is OK */
				} else if (i == 2) {
					i = atoi(uts.release+4);
					if (i >= 30)
						break;	/* 3.2.30 and newer is OK */
				}
			} else {	/* 4.x and newer is OK */
				break;
			}
			env->me_flags |= FDS_FSYNCONLY;
			break;
		}
	}
#endif

	const int readHeaderRc = env->read_header(prev, &meta);
	if (readHeaderRc != 0) {
		if (readHeaderRc != ENOENT)
			return readHeaderRc;
		DPUTS("new fds::db");
		newenv = 1;
		env->me_psize = env->me_os_psize;
		if (env->me_psize > MAX_PAGESIZE)
			env->me_psize = MAX_PAGESIZE;
		memset(&meta, 0, sizeof(meta));
		db_init_meta0(env, &meta);
		meta.mm_mapsize = DEFAULT_MAPSIZE;
	} else {
		env->me_psize = meta.mm_psize;
	}

	/* Was a mapsize configured? */
	if (!env->me_mapsize) {
		env->me_mapsize = meta.mm_mapsize;
	}
	{
		/* Make sure mapsize >= committed data size.  Even when using
		 * mm_mapsize, which could be broken in old files (ITS#7789).
		 */
		const fds::size_t minsize = (meta.mm_last_pg + 1) * meta.mm_psize;
		if (env->me_mapsize < minsize)
			env->me_mapsize = minsize;
	}
	meta.mm_mapsize = env->me_mapsize;

	if (newenv && !(flags & static_cast<unsigned>(fds::DbFlags::FixedMap))) {
		/* db_map() may grow the datafile.  Write the metapages
		 * first, so the file will be valid if initialization fails.
		 * Except with FIXEDMAP, since we do not yet know mm_address.
		 * We could fill in mm_address later, but then a different
		 * program might end up doing that - one with a memory layout
		 * and map address which does not suit the main program.
		 */
		rc = env->init_meta(&meta);
		if (rc)
			return rc;
		newenv = 0;
	}
#ifdef _WIN32
	/* For FIXEDMAP, make sure the file is non-empty before we attempt to map it */
	if (newenv) {
		const char dummy = 0;
		DWORD len;
		const BOOL writeOk = WriteFile(env->me_fd, &dummy, 1, &len, nullptr);
		if (!writeOk) {
			return ErrCode();
		}
	}
#endif

	rc = env->map((flags & static_cast<unsigned>(fds::DbFlags::FixedMap)) ? meta.mm_address : nullptr);
	if (rc)
		return rc;

	if (newenv) {
		if (flags & static_cast<unsigned>(fds::DbFlags::FixedMap))
			meta.mm_address = env->me_map;
		const int initMetaRc = env->init_meta(&meta);
		if (initMetaRc != 0) {
			return initMetaRc;
		}
	}

	env->me_maxfree_1pg = static_cast<int>((env->me_psize - PAGEHDRSZ) / sizeof(pgno_t) - 1);
	env->me_nodemax = (((env->me_psize - PAGEHDRSZ) / FDS_MINKEYS) & -2)
		- sizeof(indx_t);
#if !(FDS_MAXKEYSIZE)
	env->me_maxkey = env->me_nodemax - (NODESIZE + sizeof(FDS_dbi));
#endif
	env->me_maxpg = env->me_mapsize / env->me_psize;

	if (prev && env->me_txns)
		env->me_txns->mti_txnid = meta.mm_txnid;

#if FDS_DEBUG
	{
		FDS_meta *const debugMeta = env->pick_meta();
		FDS_dbi *const db = &debugMeta->mm_dbs[MAIN_TID];

		DPRINTF(("opened database version %u, pagesize %u",
			debugMeta->mm_version, env->me_psize));
		DPRINTF(("using meta page %d",  (int) (debugMeta->mm_txnid & 1)));
		DPRINTF(("depth: %u",           db->md_depth));
		DPRINTF(("entries: %" Yu,        db->md_entries));
		DPRINTF(("branch pages: %" Yu,   db->md_branch_pages));
		DPRINTF(("leaf pages: %" Yu,     db->md_leaf_pages));
		DPRINTF(("overflow pages: %" Yu, db->md_overflow_pages));
		DPRINTF(("root: %" Yu,           db->md_root));
	}
#endif

	return 0;
}

} // namespace fds::internal

#if VALID_FLAGS & PERSISTENT_FLAGS & (CHANGEABLE|CHANGELESS)
# error "Persistent DB flags & env flags overlap, but both go in mm_flags"
#endif

namespace {
/* Forward declaration for db_close0_internal, used by db_open on error cleanup */
void ESECT db_close0_internal(fds::db *env, int excl);
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED) /* Drop unused excl arg */
# define db_close0_internal(env, excl) db_close1_internal(env)
void ESECT db_close1_internal(fds::db *env);
#endif
} // anonymous namespace

namespace fds {

// Purpose: Open an FDS environment at the given path with specified flags and permissions.
// Public: Primary entry point for opening a database. Call db_create() first to allocate env.
//         path is either a directory (will contain data.mdb/lock.mdb) or the datafile path itself.
//         flags: FDS_RDONLY, FDS_NOLOCK, FDS_NOSYNC, FDS_WRITEMAP, FDS_PREVSNAPSHOT, etc.
//         mode: Unix file permissions (ignored on Windows). Returns 0 on success, or errno/FDS_ error.
// Internal: Sequence:
//   1. Validate env not already open and flags valid; merge with existing env->me_flags
//   2. Initialize filename structures (fname_init)
//   3. For read-write: allocate free page list and dirty page list
//   4. Allocate path copy, db arrays (me_dbxs, me_dbflags, me_dbiseqs)
//   5. Set up lock region (db_setup_locks) - order differs for RDONLY vs read-write
//   6. Open data file (fopen); Windows also opens overlapped I/O handle
//   7. Call db_open2 for meta/map setup
//   8. Open meta file handle for synchronous meta writes (unless RDONLY or WRITEMAP)
//   9. Downgrade exclusive lock to shared (db_share_locks)
//   10. Allocate write transaction structure (me_txn0) for read-write mode
//   On error: calls db_close0_internal for cleanup before returning
int ESECT
db::open(const char *path, unsigned int flags, fds::mode_t mode)
{
	if (this->me_fd!=INVALID_HANDLE_VALUE || (flags & ~(CHANGEABLE|CHANGELESS)))
		return EINVAL;

#ifdef FDS_VL32
	if (flags & static_cast<unsigned>(fds::DbFlags::WriteMap)) {
		/* silently ignore WRITEMAP in 32 bit mode */
		flags ^= static_cast<unsigned>(fds::DbFlags::WriteMap);
	}
	if (flags & static_cast<unsigned>(fds::DbFlags::FixedMap)) {
		/* cannot support FIXEDMAP */
		return EINVAL;
	}
#endif
	flags |= this->me_flags;

	FDS_name fname;
	int rc = fname_init(path, flags, &fname);
	if (rc)
		return rc;

	/* Set up RAII cleanup guard - excl starts at -1, updated by db_setup_locks */
	int excl = -1;
	auto cleanup = fds::internal::make_scope_exit([&] {
		FDS_TRACE(("%p, %s, %u, %04o", this, path, flags & (CHANGEABLE|CHANGELESS), mode));
		if (rc) {
			db_close0_internal(this, excl);
		}
		fds_fname_destroy(fname);
	});

#ifdef FDS_VL32
#ifdef _WIN32
	this->me_rpmutex = CreateMutex(NULL, FALSE, NULL);
	if (!this->me_rpmutex) {
		rc = ErrCode();
		return rc;
	}
#else
	rc = pthread_mutex_init(&this->me_rpmutex, NULL);
	if (rc)
		return rc;
#endif
#endif
	flags |= FDS_ENV_ACTIVE;	/* tell db_close0() to clean up */

	if (flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) {
		/* silently ignore WRITEMAP when we're only getting read access */
		flags &= ~static_cast<unsigned>(fds::DbFlags::WriteMap);
	} else {
		if (!((this->me_free_pgs = midl_alloc(fds::internal::FDS_IDL_UM_MAX)) &&
			  (this->me_dirty_list = (FDS_ID2L)calloc(fds::internal::FDS_IDL_UM_SIZE, sizeof(FDS_ID2))))) {
			rc = ENOMEM;
			return rc;
		}
	}

	this->me_flags = flags;

#ifdef FDS_VL32
	{
		this->me_rpages = malloc(FDS_ERPAGE_SIZE * sizeof(FDS_ID3));
		if (!this->me_rpages) {
			rc = ENOMEM;
			return rc;
		}
		this->me_rpages[0].mid = 0;
		this->me_rpcheck = FDS_ERPAGE_SIZE/2;
	}
#endif

	this->me_path = fds_strdup(path);
	this->me_dbxs = (FDS_dbx *)calloc(this->me_maxdbs, sizeof(FDS_dbx));
	this->me_dbflags = (uint16_t *)calloc(this->me_maxdbs, sizeof(uint16_t));
	this->me_dbiseqs = (unsigned int *)calloc(this->me_maxdbs, sizeof(unsigned int));
	if (!(this->me_dbxs && this->me_path && this->me_dbflags && this->me_dbiseqs)) {
		rc = ENOMEM;
		return rc;
	}
	this->me_dbxs[FREE_TID].md_cmp = cmp_long; /* aligned TableFlags::IntegerKey */

	/* For RDONLY, get lockfile after we know datafile exists */
	if (!(flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::NoLock)))) {
		rc = this->setup_locks(&fname, mode, &excl);
		if (rc)
			return rc;
		if ((flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot)) && !excl) {
			rc = EAGAIN;
			return rc;
		}
	}

	rc = fopen(this, &fname,
		(flags & static_cast<unsigned>(fds::DbFlags::RdOnly)) ? fds::internal::FDS_O_RDONLY : fds::internal::FDS_O_RDWR,
		mode, &this->me_fd);
	if (rc)
		return rc;
#ifdef _WIN32
	rc = fopen(this, &fname, fds::internal::FDS_O_OVERLAPPED, mode, &this->me_ovfd);
	if (rc)
		return rc;
#endif

	if ((flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::NoLock))) == static_cast<unsigned>(fds::DbFlags::RdOnly)) {
		rc = this->setup_locks(&fname, mode, &excl);
		if (rc)
			return rc;
	}

	rc = fds::internal::db_open2(this, static_cast<int>(flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot)));
	if (rc)
		return rc;

	/* Synchronous fd for meta writes. Needed even with
	 * FDS_NOSYNC/FDS_NOMETASYNC, in case these get reset.
	 */
	if (!(flags & (static_cast<unsigned>(fds::DbFlags::RdOnly) | static_cast<unsigned>(fds::DbFlags::WriteMap)))) {
		rc = fopen(this, &fname, fds::internal::FDS_O_META, mode, &this->me_mfd);
		if (rc)
			return rc;
	}
	DPRINTF(("opened dbenv %p", (void *) this));
	if (excl > 0 && !(flags & static_cast<unsigned>(fds::DbFlags::PrevSnapshot))) {
		rc = this->share_locks(&excl);
		if (rc)
			return rc;
	}
	if (!(flags & static_cast<unsigned>(fds::DbFlags::RdOnly))) {
		const int tsize = static_cast<int>(sizeof(fds::txn));
		const int size = tsize + static_cast<int>(this->me_maxdbs *
			(sizeof(FDS_dbi)+sizeof(fds::cursor *)+sizeof(unsigned int)+1));
		this->me_pbuf = calloc(1, this->me_psize);
		fds::txn* txn = (fds::txn *)calloc(1, size);
		if (!(this->me_pbuf && txn)) {
			free(txn);  /* txn may be non-null even if pbuf failed */
			rc = ENOMEM;
			return rc;
		}
		txn->mt_dbs = (FDS_dbi *)((char *)txn + tsize);
		txn->mt_cursors = (fds::cursor **)(txn->mt_dbs + this->me_maxdbs);
		txn->mt_dbiseqs = (unsigned int *)(txn->mt_cursors + this->me_maxdbs);
		txn->mt_dbflags = (unsigned char *)(txn->mt_dbiseqs + this->me_maxdbs);
		txn->mt_env = this;
#ifdef FDS_VL32
		txn->mt_rpages = malloc(FDS_TRPAGE_SIZE * sizeof(FDS_ID3));
		if (!txn->mt_rpages) {
			free(txn);
			rc = ENOMEM;
			return rc;
		}
		txn->mt_rpages[0].mid = 0;
		txn->mt_rpcheck = FDS_TRPAGE_SIZE/2;
#endif
		txn->mt_dbxs = this->me_dbxs;
		txn->mt_flags = static_cast<unsigned>(TxnFlags::Finished);
		this->me_txn0 = txn;
	}

	/* Success - rc is 0, cleanup guard runs but only destroys fname */
	return rc;
}

} // namespace fds

// Purpose: Internal cleanup of environment resources allocated by db_open().
// Public: Not public API. Called by db_close() and on db_open() error paths.
//         excl indicates if caller holds exclusive lock: -1=unknown, 0=shared, >0=exclusive.
// Internal: Cleanup sequence (only if FDS_ENV_ACTIVE set):
//   1. Free DB metadata arrays (me_dbxs with db names, me_dbflags, me_dbiseqs)
//   2. Free page buffer, dirty list, path string
//   3. VL32 mode: unmap remote pages, free page tracking arrays
//   4. Free write transaction structure (me_txn0) and free page list
//   5. Delete TLS key if allocated (me_txkey); Windows removes from global list
//   6. Unmap data file memory region
//   7. Close file handles: me_mfd (meta), me_ovfd (Windows overlapped), me_fd (data)
//   8. Clear reader slots owned by this process (atomically, without mutex)
//   9. Close/cleanup mutexes: Windows CloseHandle, POSIX sem_close + optional sem_unlink
//   10. Unmap lock region (me_txns), close lock file (me_lfd)
//   11. Clear FDS_ENV_ACTIVE and FDS_ENV_TXKEY flags
namespace {
void ESECT
#if defined(FDS_USE_POSIX_MUTEX) && !defined(FDS_ROBUST_SUPPORTED)
db_close1_internal(fds::db *env)
#else
db_close0_internal(fds::db *env, int excl)
#endif
{
	if (!(env->me_flags & FDS_ENV_ACTIVE))
		return;

	/* Doing this here since me_dbxs may not exist during db_close */
	if (env->me_dbxs) {
		for (unsigned i = env->me_maxdbs; i-- > CORE_DBS; )
			free(env->me_dbxs[i].md_name.mv_data);
		free(env->me_dbxs);
	}

	free(env->me_pbuf);
	free(env->me_dbiseqs);
	free(env->me_dbflags);
	free(env->me_path);
	free(env->me_dirty_list);
#ifdef FDS_VL32
	if (env->me_txn0 && env->me_txn0->mt_rpages)
		free(env->me_txn0->mt_rpages);
	if (env->me_rpages) {
		FDS_ID3L const el = env->me_rpages;
		for (unsigned int x = 1; x <= el[0].mid; x++)
			munmap(el[x].mptr, el[x].mcnt * env->me_psize);
		free(el);
	}
#endif
	free(env->me_txn0);
	midl_free(env->me_free_pgs);

	if (env->me_flags & FDS_ENV_TXKEY) {
		pthread_key_delete(env->me_txkey);
#ifdef _WIN32
		/* Delete our key from the global list */
		for (int i=0; i<fds_tls_nkeys; i++)
			if (fds_tls_keys[i] == env->me_txkey) {
				fds_tls_keys[i] = fds_tls_keys[fds_tls_nkeys-1];
				fds_tls_nkeys--;
				break;
			}
#endif
	}

	if (env->me_map) {
#ifdef FDS_VL32
		munmap(env->me_map, NUM_METAS*env->me_psize);
#else
		munmap(env->me_map, env->me_mapsize);
#endif
	}
	if (env->me_mfd != INVALID_HANDLE_VALUE)
		(void) close(env->me_mfd);
#ifdef _WIN32
	if (env->ovs > 0) {
		for (int i = 0; i < env->ovs; i++) {
			CloseHandle(env->ov[i].hEvent);
		}
		free(env->ov);
	}
	if (env->me_ovfd != INVALID_HANDLE_VALUE)
		(void) close(env->me_ovfd);
#endif
	if (env->me_fd != INVALID_HANDLE_VALUE)
		(void) close(env->me_fd);
	if (env->me_txns) {
		const FDS_PID_T pid = getpid();
		/* Clearing readers is done in this function because
		 * me_txkey with its destructor must be disabled first.
		 *
		 * We skip the the reader mutex, so we touch only
		 * data owned by this process (me_close_readers and
		 * our readers), and clear each reader atomically.
		 */
		for (int i = env->me_close_readers.load(std::memory_order_relaxed); --i >= 0; )
			if (env->me_txns->mti_readers[i].mr_pid == pid)
				env->me_txns->mti_readers[i].mr_pid = 0;
#ifdef _WIN32
		if (env->me_rmutex) {
			CloseHandle(env->me_rmutex);
			if (env->me_wmutex) CloseHandle(env->me_wmutex);
		}
		/* Windows automatically destroys the mutexes when
		 * the last handle closes.
		 */
#elif defined(FDS_USE_POSIX_SEM)
		if (env->me_rmutex != SEM_FAILED) {
			sem_close(env->me_rmutex);
			if (env->me_wmutex != SEM_FAILED)
				sem_close(env->me_wmutex);
			/* If we have the filelock:  If we are the
			 * only remaining user, clean up semaphores.
			 */
			if (excl == 0)
				env->excl_lock(&excl);
			if (excl > 0) {
				sem_unlink(MUTEXNAME(env, 'r'));
				sem_unlink(MUTEXNAME(env, 'w'));
			}
		}
#elif defined(FDS_USE_SYSV_SEM)
		if (env->me_rmutex->semid != -1) {
			/* If we have the filelock:  If we are the
			 * only remaining user, clean up semaphores.
			 */
			if (excl == 0)
				env->excl_lock(&excl);
			if (excl > 0)
				semctl(env->me_rmutex->semid, 0, IPC_RMID);
		}
#endif
		munmap((void *)env->me_txns, (env->me_maxreaders-1)*sizeof(FDS_reader)+sizeof(FDS_txninfo));
	}
	if (env->me_lfd != INVALID_HANDLE_VALUE) {
#ifdef _WIN32
		if (excl >= 0) {
			/* Unlock the lockfile.  Windows would have unlocked it
			 * after closing anyway, but not necessarily at once.
			 */
			UnlockFile(env->me_lfd, 0, 0, 1, 0);
		}
#endif
		(void) close(env->me_lfd);
	}
#ifdef FDS_VL32
#ifdef _WIN32
	if (env->me_fmh) CloseHandle(env->me_fmh);
	if (env->me_rpmutex) CloseHandle(env->me_rpmutex);
#else
	pthread_mutex_destroy(&env->me_rpmutex);
#endif
#endif

	env->me_flags &= ~(FDS_ENV_ACTIVE|FDS_ENV_TXKEY);
}
} // anonymous namespace

namespace fds {

// Purpose: Close the environment and release all associated resources.
// Public: Call after all transactions and cursors are closed.
//         After return, the env handle is invalid and must not be reused.
//         Does NOT sync data - call sync() first if durability needed.
// Internal: First frees the dirty page cache (me_dpages linked list), then calls
//           db_close0_internal() for full cleanup. The forwarding wrapper will free the env structure.
void ESECT
db::close_env()
{
	FDS_TRACE(("%p", this));
	VGMEMP_DESTROY(this);
	FDS_page *dp = nullptr;
	while ((dp = this->me_dpages) != nullptr) {
		VGMEMP_DEFINED(&dp->mp_next, sizeof(dp->mp_next));
		this->me_dpages = dp->mp_next;
		free(dp);
	}

	db_close0_internal(this, 0);
	// Note: we don't free(this) here because that will be done by the forwarding wrapper
}

} // namespace fds

namespace fds::internal {

/*============================================================================
 * Environment Statistics Functions
 *============================================================================*/

// Purpose: Populate fds::stat structure from environment and database metadata.
// Internal: Used internally by table_stat() and db_stat().
//         Always returns fds::Error::Success (0); caller must ensure valid pointers.
// Internal: Copies page size from env, depth/pages/entries from db structure.
//           No locking - caller responsible for consistent db snapshot.
int ESECT
table_stat0(fds::db *env, FDS_dbi *db, fds::stat *arg)
{
	arg->ms_psize = env->me_psize;
	arg->ms_depth = db->md_depth;
	arg->ms_branch_pages = db->md_branch_pages;
	arg->ms_leaf_pages = db->md_leaf_pages;
	arg->ms_overflow_pages = db->md_overflow_pages;
	arg->ms_entries = db->md_entries;

	return 0;
}

} // namespace fds::internal

namespace fds {

// Purpose: Return statistics about the main database in the environment.
// Public: Fills fds::stat with page size, B-tree depth, page counts, and entry count.
//         Returns EINVAL if arg is nullptr. Stats reflect latest committed txn.
// Internal: Reads from current meta page (db_pick_meta). No locking - provides
//           snapshot view. For stats on named databases, use table_stat() instead.
int ESECT
db::stat(fds::stat *arg)
{
	if (arg == nullptr)
		return EINVAL;

	FDS_meta *const meta = this->pick_meta();

	return fds::internal::table_stat0(this, &meta->mm_dbs[MAIN_TID], arg);
}

// Purpose: Return information about the environment configuration and state.
// Public: Fills fds::dbinfo with map address, map size, max readers, current readers,
//         last page number, and last transaction ID. Returns EINVAL if arg is nullptr.
// Internal: Reads map size and max readers from env struct. Last page/txnid from
//           current meta page. Reader count from lock region (0 if no lock region).
//           No locking - provides snapshot view of environment state.
int ESECT
db::info(fds::dbinfo *arg)
{
	if (arg == nullptr)
		return EINVAL;

	FDS_meta *const meta = this->pick_meta();
	arg->me_mapaddr = meta->mm_address;
	arg->me_last_pgno = meta->mm_last_pg;
	arg->me_last_txnid = meta->mm_txnid;

	arg->me_mapsize = this->me_mapsize;
	arg->me_maxreaders = this->me_maxreaders;
	arg->me_numreaders = this->me_txns ? this->me_txns->mti_numreaders : 0;
	return 0;
}

} // namespace fds

/*============================================================================
 * Reader Management Functions (PUBLIC API)
 *============================================================================*/

namespace fds {

// Purpose: Enumerate all active reader slots and report them via callback function.
// Public: Calls func for each line of output. Returns -1 if env or func is nullptr.
//         Output format: header line "pid thread txnid" then one line per active reader.
//         Returns last callback return value, or negative on callback error/nullptr args.
// Internal: Iterates mti_readers array up to mti_numreaders. Skips slots with mr_pid=0.
//           Shows "(no reader locks)" if no lock region, "(no active readers)" if all empty.
//           txnid=-1 displayed as "-" (reader between begin/end, hasn't read meta yet).
int ESECT
reader_list(db *env, fds::msg_func *func, void *ctx)
{
	if (!env || !func)
		return -1;
	if (!env->me_txns) {
		return func("(no reader locks)\n", ctx);
	}
	const unsigned int rdrs = env->me_txns->mti_numreaders;
	FDS_reader *const mr = env->me_txns->mti_readers;
	char buf[64];
	int rc = 0;
	int first = 1;
	for (unsigned int i = 0; i < rdrs; i++) {
		if (mr[i].mr_pid) {
			const txnid_t txnid = mr[i].mr_txnid;
			snprintf(buf, sizeof(buf), txnid == (txnid_t)-1 ?
				"%10d %" Z "x -\n" : "%10d %" Z "x %" Yu "\n",
				(int)mr[i].mr_pid, (size_t)mr[i].mr_tid, txnid);
			if (first) {
				first = 0;
				rc = func("    pid     thread     txnid\n", ctx);
				if (rc < 0)
					break;
			}
			rc = func(buf, ctx);
			if (rc < 0)
				break;
		}
	}
	if (first) {
		rc = func("(no active readers)\n", ctx);
	}
	return rc;
}

} // namespace fds

namespace fds::internal {

// Purpose: Insert a PID into a sorted array if not already present.
// Internal: Used by reader_check0 to track already-checked PIDs.
//         Returns 0 on success (inserted), -1 if pid already in list (duplicate).
// Implementation: Binary search for insertion point. ids[0] holds count, ids[1..n] are sorted PIDs.
//           Shifts elements right to make room for new pid. O(n) insertion, O(log n) search.
int ESECT
pid_insert(FDS_PID_T *ids, FDS_PID_T pid)
{
	/* binary search of pid in list */
	unsigned base = 0;
	unsigned cursor = 1;
	int val = 0;
	unsigned n = ids[0];

	while( 0 < n ) {
		unsigned pivot = n >> 1;
		cursor = base + pivot + 1;
		val = pid - ids[cursor];

		if( val < 0 ) {
			n = pivot;

		} else if ( val > 0 ) {
			base = cursor;
			n -= pivot + 1;

		} else {
			/* found, so it's a duplicate */
			return -1;
		}
	}

	if( val > 0 ) {
		++cursor;
	}
	ids[0]++;
	for (n = ids[0]; n > cursor; n--)
		ids[n] = ids[n-1];
	ids[n] = pid;
	return 0;
}

} // namespace fds::internal (pid_insert)

namespace fds {

// Purpose: Check for and clear stale reader slots left by crashed processes.
// Public: Call periodically to reclaim reader slots from dead processes.
//         *dead receives count of cleared slots (if non-null). Returns EINVAL if env null.
//         Safe to call concurrently; acquires reader mutex internally.
// Internal: Delegates to reader_check0 with rlocked=0. Returns success immediately
//           if no lock region (FDS_NOLOCK mode). Uses reader_pid for liveness check.
int ESECT
reader_check(db *env, int *dead)
{
	if (!env)
		return EINVAL;
	if (dead)
		*dead = 0;
	return env->me_txns ? fds::internal::reader_check0(env, 0, dead) : 0;
}

} // namespace fds

namespace fds::internal {

// Purpose: Internal worker for reader_check() with optional pre-acquired lock.
// Internal: Called by fds::reader_check() and mutex_failed().
//         rlocked=1 if caller already holds reader mutex, 0 otherwise.
// Internal: Algorithm:
//   1. Allocate array to track unique PIDs already checked (avoids redundant OS calls)
//   2. Iterate reader slots, for each non-zero PID from another process:
//      a. If PID not yet checked, call reader_pid(Pidcheck) to test if alive
//      b. If dead: acquire mutex (unless rlocked), recheck PID (process may have recycled),
//         then clear all slots with that PID (mr_pid=0)
//   3. On mutex failure, calls mutex_failed() for robust mutex recovery
//   Returns count of cleared slots in *dead if non-null.
int ESECT
reader_check0(fds::db *env, int rlocked, int *dead)
{
	const fds_mutexref_t rmutex = rlocked ? nullptr : env->me_rmutex;
	unsigned int rdrs = env->me_txns->mti_numreaders;
	FDS_PID_T *const pids = (FDS_PID_T *)malloc((rdrs+1) * sizeof(FDS_PID_T));
	if (!pids)
		return ENOMEM;
	pids[0] = 0;
	FDS_reader *const mr = env->me_txns->mti_readers;
	int rc = 0;
	int count = 0;
	for (unsigned int i = 0; i < rdrs; i++) {
		const FDS_PID_T pid = mr[i].mr_pid;
		if (pid && pid != env->me_pid) {
			if (pid_insert(pids, pid) == 0) {
				if (!reader_pid(env, Pidcheck, pid)) {
					/* Stale reader found */
					unsigned int j = i;
					if (rmutex) {
						if ((rc = LOCK_MUTEX0(rmutex)) != 0) {
							if ((rc = mutex_failed(env, rmutex, rc)))
								break;
							rdrs = 0; /* the above checked all readers */
						} else {
							/* Recheck, a new process may have reused pid */
							if (reader_pid(env, Pidcheck, pid))
								j = rdrs;
						}
					}
					for (; j<rdrs; j++)
							if (mr[j].mr_pid == pid) {
								DPRINTF(("clear stale reader pid %u txn %" Yd,
									(unsigned) pid, mr[j].mr_txnid));
								mr[j].mr_pid = 0;
								count++;
							}
					if (rmutex)
						UNLOCK_MUTEX(rmutex);
				}
			}
		}
	}
	free(pids);
	if (dead)
		*dead = count;
	return rc;
}

#ifdef FDS_ROBUST_SUPPORTED
// Purpose: Handle mutex lock failure, particularly EOWNERDEAD from robust mutexes.
// Internal: Called when LOCK_MUTEX0() fails (returns non-zero).
//         On success: returns 0 with mutex still held. On failure: returns error, mutex released.
// Internal: For FDS_OWNERDEAD (previous owner died holding mutex):
//   1. If write mutex: update mti_txnid from meta page to prevent data loss, mark env
//      with FDS_FATAL_ERROR if our own txn was active (it's now invalid)
//   2. Call reader_check0 to clear dead readers (with rlocked set appropriately)
//   3. Call mutex_consistent to mark mutex recovered
//   4. On any recovery failure, unlock mutex and return error
//   For other errors: just log and return the error code.
int ESECT
mutex_failed(fds::db *env, fds_mutexref_t mutex, int rc)
{
	if (rc == FDS_OWNERDEAD) {
		/* We own the mutex. Clean up after dead previous owner. */
		rc = 0;
		const int rlocked = (mutex == env->me_rmutex);
		if (!rlocked) {
			/* Keep mti_txnid updated, otherwise next writer can
			 * overwrite data which latest meta page refers to.
			 */
			FDS_meta *const meta = env->pick_meta();
			env->me_txns->mti_txnid = meta->mm_txnid;
			/* env is hosed if the dead thread was ours */
			if (env->me_txn) {
				env->me_flags |= FDS_FATAL_ERROR;
				env->me_txn = nullptr;
				rc = static_cast<int>(fds::Error::Panic);
			}
		}
		DPRINTF(("%cmutex owner died, %s", (rlocked ? 'r' : 'w'),
			(rc ? "this process' env is hosed" : "recovering")));
		int rc2 = reader_check0(env, rlocked, nullptr);
		if (rc2 == 0)
			rc2 = fds_mutex_consistent(mutex);
		if (rc || (rc = rc2)) {
			DPRINTF(("LOCK_MUTEX recovery failed, %s", fds::errstr(rc)));
			UNLOCK_MUTEX(mutex);
		}
	} else {
#ifdef _WIN32
		rc = ErrCode();
#endif
		DPRINTF(("LOCK_MUTEX failed, %s", fds::errstr(rc)));
	}

	return rc;
}
#endif	/* FDS_ROBUST_SUPPORTED */

} // namespace fds::internal

/*============================================================================
 * Forwarding Wrapper Functions (PUBLIC API)
 *============================================================================*/

// These non-inline forwarding functions implement the freestanding db_* API
// by delegating to the corresponding member functions. They satisfy the
// declarations in fds.h for code that doesn't include env.h.

namespace fds {

int db_open(db *env, const char *path, unsigned int flags, fds::mode_t mode) {
	return env->open(path, flags, mode);
}

void db_close(db *env) {
	if (env) {
		env->close_env();
		free(env);
	}
}

int db_sync(db *env, int force) {
	return env->sync(force);
}

int db_stat(db *env, fds::stat *stat) {
	return env->stat(stat);
}

int db_info(db *env, fds::dbinfo *stat) {
	return env->info(stat);
}

int db_set_flags(db *env, unsigned int flags, int onoff) {
	return env->set_flags(flags, onoff);
}

int db_get_flags(db *env, unsigned int *flags) {
	return env->get_flags(flags);
}

int db_get_path(db *env, const char **path) {
	return env->get_path(path);
}

int db_get_fd(db *env, fds::filehandle_t *fd) {
	return env->get_fd(fd);
}

int db_set_mapsize(db *env, fds::size_t size) {
	return env->set_mapsize(size);
}

int db_set_max_readers(db *env, unsigned int readers) {
	return env->set_max_readers(readers);
}

int db_get_max_readers(db *env, unsigned int *readers) {
	return env->get_max_readers(readers);
}

int db_set_max_tables(db *env, fds::tid dbs) {
	return env->set_max_tables(dbs);
}

int db_get_max_keysize(db *env) {
	return env->get_max_keysize();
}

int db_set_userctx(db *env, void *ctx) {
	return env->set_userctx(ctx);
}

void *db_get_userctx(db *env) {
	return env->get_userctx();
}

int db_set_assert(db *env, fds::assert_func *func) {
	return env->set_assert(func);
}

} // namespace fds
