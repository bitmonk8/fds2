/** @file mdb_copy.cpp
 *	@brief LMDB Database Copy/Backup Operations
 *
 *	This file contains the implementation of environment copy/backup
 *	operations including compacting copy and direct copy.
 */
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

#include "mdb_copy.h"
#include "mdb_env.h"
#include "mdb_txn.h"
#include "mdb_cursor.h"
#include "mdb_page.h"
#include "mdb_node.h"
#include "mdb_meta.h"
#include "mdb_lock.h"
#include "mdb_scope_exit.h"

/** Limit of write size per call for copy operations */
#define MAX_WRITE		(0x40000000U >> (int)(sizeof(ssize_t) == 4))

// Purpose: Dedicated writer thread for compacting copy, consuming filled buffers from provider
// Public: Internal only; spawned by mdb_env_copyfd1, terminates on MDB_EOF signal
// Internal: Waits on mc_cond for buffers, writes via WriteFile/write, handles overflow tails,
//   sets mc_error on failure, blocks SIGPIPE on POSIX to prevent process termination
	/** Dedicated writer thread for compacting copy. */
static THREAD_RET ESECT CALL_CONV
mdb_env_copythr(void *arg)
{
	mdb_copy *const my = (mdb_copy *)arg;
	int toggle = 0;
#ifdef _WIN32
	DWORD len;
#define DO_WRITE(rc, fd, ptr, w2, len)	(rc) = WriteFile((fd), (ptr), (w2), &(len), NULL)
#else
	int len;
#define DO_WRITE(rc, fd, ptr, w2, len)	(len) = write((fd), (ptr), (w2)); (rc) = ((len) >= 0)
#ifdef SIGPIPE
	sigset_t set;
	sigemptyset(&set);
	sigaddset(&set, SIGPIPE);
	{
		const int sigmaskRc = pthread_sigmask(SIG_BLOCK, &set, NULL);
		if (sigmaskRc != 0)
			my->mc_error.store(sigmaskRc, std::memory_order_relaxed);
	}
#endif
#endif

	pthread_mutex_lock(&my->mc_mutex);
	for(;;) {
		while (!my->mc_new)
			pthread_cond_wait(&my->mc_cond, &my->mc_mutex);
		if (my->mc_new == 0 + MDB_EOF) /* 0 buffers, just EOF */
			break;
		size_t wsize = my->mc_wlen[toggle];
		char *ptr = my->mc_wbuf[toggle];
again:
		int rc = MDB_SUCCESS;
		while (wsize > 0 && !my->mc_error.load(std::memory_order_relaxed)) {
			DO_WRITE(rc, my->mc_fd, ptr, (DWORD)wsize, len);
			if (!rc) {
				rc = ErrCode();
#if defined(SIGPIPE) && !defined(_WIN32)
				if (rc == EPIPE) {
					/* Collect the pending SIGPIPE, otherwise at least OS X
					 * gives it to the process on thread-exit (ITS#8504).
					 */
					int tmp;
					sigwait(&set, &tmp);
				}
#endif
				break;
			} else if (len > 0) {
				rc = MDB_SUCCESS;
				ptr += len;
				wsize -= len;
				continue;
			} else {
				rc = EIO;
				break;
			}
		}
		if (rc) {
			my->mc_error.store(rc, std::memory_order_relaxed);
		}
		/* If there's an overflow page tail, write it too */
		if (my->mc_olen[toggle]) {
			wsize = my->mc_olen[toggle];
			ptr = my->mc_over[toggle];
			my->mc_olen[toggle] = 0;
			goto again;
		}
		my->mc_wlen[toggle] = 0;
		toggle ^= 1;
		/* Return the empty buffer to provider */
		my->mc_new--;
		pthread_cond_signal(&my->mc_cond);
	}
	pthread_mutex_unlock(&my->mc_mutex);
	return (THREAD_RET)0;
#undef DO_WRITE
}

// Purpose: Hand off filled buffer to writer thread and wait for an empty buffer
// Public: Called by mdb_env_cwalk when buffer full; adjust=1 for buffer handoff, |MDB_EOF to terminate
// Internal: Increments mc_new, signals mc_cond, waits while both buffers in use, returns mc_error
	/** Give buffer and/or #MDB_EOF to writer thread, await unused buffer.
	 *
	 * @param[in] my control structure.
	 * @param[in] adjust (1 to hand off 1 buffer) | (MDB_EOF when ending).
	 */
int ESECT
mdb_env_cthr_toggle(mdb_copy *my, int adjust)
{
	pthread_mutex_lock(&my->mc_mutex);
	my->mc_new += adjust;
	pthread_cond_signal(&my->mc_cond);
	while (my->mc_new & 2)		/* both buffers in use */
		pthread_cond_wait(&my->mc_cond, &my->mc_mutex);
	pthread_mutex_unlock(&my->mc_mutex);

	my->mc_toggle ^= (adjust & 1);
	/* Both threads reset mc_wlen, to be safe from threading errors */
	my->mc_wlen[my->mc_toggle] = 0;
	return my->mc_error.load(std::memory_order_relaxed);
}

// Purpose: Traverse B-tree depth-first, copying pages with new sequential page numbers
// Public: Called by mdb_env_copyfd1 to walk and compact the main database tree
// Internal: Post-order traversal; handles overflow pages, sub-DBs, updates parent pointers;
//   uses writable cursor stack copy for in-place pointer updates during compaction

namespace {
// RAII helper for mdb_env_copyfd1 platform-specific resource cleanup.
// Handles thread join and platform resources (mutex, condvar, buffer).
struct CopyfdResources {
	mdb_copy* my;
	pthread_t thr{};
	bool thread_started = false;
#ifdef _WIN32
	bool mutex_created = false;
	bool cond_created = false;
#else
	bool mutex_initialized = false;
	bool cond_initialized = false;
#endif

	explicit CopyfdResources(mdb_copy* copy_state) : my(copy_state) {}

	~CopyfdResources() {
		// Join thread first - it uses mutex/cond
		if (thread_started) {
			mdb_env_cthr_toggle(my, 1 | MDB_EOF);
			THREAD_FINISH(thr);
		}

		// Platform-specific cleanup in reverse acquisition order
#ifdef _WIN32
		if (my->mc_wbuf[0]) _aligned_free(my->mc_wbuf[0]);
		if (cond_created) CloseHandle(my->mc_cond);
		if (mutex_created) CloseHandle(my->mc_mutex);
#else
		free(my->mc_wbuf[0]);  // free(nullptr) is safe
		if (cond_initialized) pthread_cond_destroy(&my->mc_cond);
		if (mutex_initialized) pthread_mutex_destroy(&my->mc_mutex);
#endif
	}

	CopyfdResources(const CopyfdResources&) = delete;
	CopyfdResources& operator=(const CopyfdResources&) = delete;
};
} // anonymous namespace

	/** Depth-first tree traversal for compacting copy.
	 * @param[in] my control structure.
	 * @param[in,out] pg database root.
	 * @param[in] flags includes #F_DUPDATA if it is a sorted-duplicate sub-DB.
	 */
int ESECT
mdb_env_cwalk(mdb_copy *my, pgno_t *pg, int flags)
{
	MDB_cursor mc = {};

	/* Empty DB, nothing to do */
	if (*pg == P_INVALID)
		return MDB_SUCCESS;

	mc.mc_snum = 1;
	mc.mc_txn = my->mc_txn;
	mc.mc_flags = my->mc_txn->mt_flags & (C_ORIG_RDONLY|C_WRITEMAP);

	int rc = mdb_page_get(&mc, *pg, &mc.mc_pg[0], nullptr);
	if (rc)
		return rc;
	rc = mdb_page_search_root(&mc, nullptr, MDB_PS_FIRST);
	if (rc)
		return rc;

	/* Make cursor pages writable */
	char *const buf = (char *)malloc(my->mc_env->me_psize * mc.mc_snum);
	if (buf == nullptr)
		return ENOMEM;
	auto buf_guard = mdb::make_scope_exit([buf]{ free(buf); });

	char *ptr = buf;
	for (unsigned int i = 0; i < mc.mc_top; i++) {
		mdb_page_copy((MDB_page *)ptr, mc.mc_pg[i], my->mc_env->me_psize);
		mc.mc_pg[i] = (MDB_page *)ptr;
		ptr += my->mc_env->me_psize;
	}

	/* This is writable space for a leaf page. Usually not needed. */
	MDB_page *const leaf = (MDB_page *)ptr;

	int toggle = my->mc_toggle;
	while (mc.mc_snum > 0) {
		MDB_page *mp = mc.mc_pg[mc.mc_top];
		const unsigned int n = NUMKEYS(mp);

		if (IS_LEAF(mp)) {
			if (!IS_LEAF2(mp) && !(flags & F_DUPDATA)) {
				for (unsigned int i = 0; i < n; i++) {
					MDB_node *ni = NODEPTR(mp, i);
					if (ni->mn_flags & F_BIGDATA) {
						/* Need writable leaf */
						if (mp != leaf) {
							mc.mc_pg[mc.mc_top] = leaf;
							mdb_page_copy(leaf, mp, my->mc_env->me_psize);
							mp = leaf;
							ni = NODEPTR(mp, i);
						}

						pgno_t ovpg;
						memcpy(&ovpg, NODEDATA(ni), sizeof(ovpg));
						memcpy(NODEDATA(ni), &my->mc_next_pgno, sizeof(pgno_t));
						MDB_page *omp = nullptr;
						rc = mdb_page_get(&mc, ovpg, &omp, nullptr);
						if (rc)
							return rc;
						if (my->mc_wlen[toggle] >= MDB_WBUF) {
							rc = mdb_env_cthr_toggle(my, 1);
							if (rc)
								return rc;
							toggle = my->mc_toggle;
						}
						MDB_page *const mo = (MDB_page *)(my->mc_wbuf[toggle] + my->mc_wlen[toggle]);
						memcpy(mo, omp, my->mc_env->me_psize);
						mo->mp_pgno = my->mc_next_pgno;
						my->mc_next_pgno += omp->mp_pages;
						my->mc_wlen[toggle] += my->mc_env->me_psize;
						if (omp->mp_pages > 1) {
							my->mc_olen[toggle] = my->mc_env->me_psize * (omp->mp_pages - 1);
							my->mc_over[toggle] = (char *)omp + my->mc_env->me_psize;
							rc = mdb_env_cthr_toggle(my, 1);
							if (rc)
								return rc;
							toggle = my->mc_toggle;
						}
					} else if (ni->mn_flags & F_SUBDATA) {
						MDB_db db;

						/* Need writable leaf */
						if (mp != leaf) {
							mc.mc_pg[mc.mc_top] = leaf;
							mdb_page_copy(leaf, mp, my->mc_env->me_psize);
							mp = leaf;
							ni = NODEPTR(mp, i);
						}

						memcpy(&db, NODEDATA(ni), sizeof(db));
						my->mc_toggle = toggle;
						rc = mdb_env_cwalk(my, &db.md_root, ni->mn_flags & F_DUPDATA);
						if (rc)
							return rc;
						toggle = my->mc_toggle;
						memcpy(NODEDATA(ni), &db, sizeof(db));
					}
				}
			}
		} else {
			mc.mc_ki[mc.mc_top]++;
			if (mc.mc_ki[mc.mc_top] < n) {
again:
				MDB_node *const branchNode = NODEPTR(mp, mc.mc_ki[mc.mc_top]);
				const pgno_t branchPg = NODEPGNO(branchNode);
				rc = mdb_page_get(&mc, branchPg, &mp, nullptr);
				if (rc)
					return rc;
				mc.mc_top++;
				mc.mc_snum++;
				mc.mc_ki[mc.mc_top] = 0;
				if (IS_BRANCH(mp)) {
					/* Whenever we advance to a sibling branch page,
					 * we must proceed all the way down to its first leaf.
					 */
					mdb_page_copy(mc.mc_pg[mc.mc_top], mp, my->mc_env->me_psize);
					goto again;
				} else
					mc.mc_pg[mc.mc_top] = mp;
				continue;
			}
		}
		if (my->mc_wlen[toggle] >= MDB_WBUF) {
			rc = mdb_env_cthr_toggle(my, 1);
			if (rc)
				return rc;
			toggle = my->mc_toggle;
		}
		MDB_page *const mo = (MDB_page *)(my->mc_wbuf[toggle] + my->mc_wlen[toggle]);
		mdb_page_copy(mo, mp, my->mc_env->me_psize);
		mo->mp_pgno = my->mc_next_pgno++;
		my->mc_wlen[toggle] += my->mc_env->me_psize;
		if (mc.mc_top) {
			/* Update parent if there is one */
			MDB_node *const parentNode = NODEPTR(mc.mc_pg[mc.mc_top-1], mc.mc_ki[mc.mc_top-1]);
			SETPGNO(parentNode, mo->mp_pgno);
			mdb_cursor_pop(&mc);
		} else {
			/* Otherwise we're done */
			*pg = mo->mp_pgno;
			break;
		}
	}
	return rc;
}

// Purpose: Copy environment with compaction, removing free pages and defragmenting data
// Public: Called via mdb_env_copyfd2 with MDB_CP_COMPACT flag; produces minimal-size copy
// Internal: Spawns writer thread, traverses B-tree via mdb_env_cwalk, reassigns page numbers
//   sequentially, verifies final page count matches expected (detects corruption/leaks)
	/** Copy environment with compaction. */
int ESECT
mdb_env_copyfd1(MDB_env *env, HANDLE fd)
{
	mdb_copy my = {};
	my.mc_env = env;
	my.mc_fd = fd;
	my.mc_next_pgno = NUM_METAS;

	CopyfdResources guard(&my);

#ifdef _WIN32
	my.mc_mutex = CreateMutex(nullptr, FALSE, nullptr);
	if (!my.mc_mutex)
		return ErrCode();
	guard.mutex_created = true;

	my.mc_cond = CreateEvent(nullptr, FALSE, FALSE, nullptr);
	if (!my.mc_cond)
		return ErrCode();
	guard.cond_created = true;

	my.mc_wbuf[0] = (char *)_aligned_malloc(MDB_WBUF*2, env->me_os_psize);
	if (!my.mc_wbuf[0])
		return ERROR_NOT_ENOUGH_MEMORY;
#else
	int rc = pthread_mutex_init(&my.mc_mutex, NULL);
	if (rc != 0)
		return rc;
	guard.mutex_initialized = true;

	rc = pthread_cond_init(&my.mc_cond, NULL);
	if (rc != 0)
		return rc;
	guard.cond_initialized = true;

#ifdef HAVE_MEMALIGN
	my.mc_wbuf[0] = (char *)memalign(env->me_os_psize, MDB_WBUF*2);
	if (!my.mc_wbuf[0])
		return errno;
#else
	{
		void* p;
		rc = posix_memalign(&p, env->me_os_psize, MDB_WBUF*2);
		if (rc != 0)
			return rc;
		my.mc_wbuf[0] = (char *)p;
	}
#endif
#endif

	memset(my.mc_wbuf[0], 0, MDB_WBUF*2);
	my.mc_wbuf[1] = my.mc_wbuf[0] + MDB_WBUF;

#ifdef _WIN32
	int rc = THREAD_CREATE(guard.thr, mdb_env_copythr, &my);
#else
	rc = THREAD_CREATE(guard.thr, mdb_env_copythr, &my);
#endif
	if (rc)
		return rc;
	guard.thread_started = true;

	MDB_txn* txn = nullptr;
	rc = mdb_txn_begin(env, nullptr, MDB_RDONLY, &txn);
	if (rc) {
		my.mc_error.store(rc, std::memory_order_relaxed);
		return rc;
	}
	auto txn_guard = mdb::make_scope_exit([txn]{ mdb_txn_abort_inner(txn); });
	my.mc_txn = txn;

	MDB_page* mp = (MDB_page *)my.mc_wbuf[0];
	memset(mp, 0, NUM_METAS * env->me_psize);
	mp->mp_pgno = 0;
	mp->mp_flags = P_META;
	MDB_meta* mm = (MDB_meta *)METADATA(mp);
	mdb_env_init_meta0(env, mm);
	mm->mm_address = env->me_metas[0]->mm_address;

	mp = (MDB_page *)(my.mc_wbuf[0] + env->me_psize);
	mp->mp_pgno = 1;
	mp->mp_flags = P_META;
	*(MDB_meta *)METADATA(mp) = *mm;
	mm = (MDB_meta *)METADATA(mp);

	/* Set metapage 1 with current main DB */
	pgno_t root = txn->mt_dbs[MAIN_DBI].md_root;
	pgno_t new_root = root;
	if (root != P_INVALID) {
		/* Count free pages + freeDB pages.  Subtract from last_pg
		 * to find the new last_pg, which also becomes the new root.
		 */
		MDB_ID freecount = 0;
		MDB_cursor mc;
		MDB_val key = {};
		MDB_val data = {};
		mdb_cursor_init(&mc, txn, FREE_DBI, nullptr);
		while ((rc = mdb_cursor_get(&mc, &key, &data, MDB_NEXT)) == 0)
			freecount += *(MDB_ID *)data.mv_data;
		if (rc != MDB_NOTFOUND) {
			my.mc_error.store(rc, std::memory_order_relaxed);
			return rc;
		}
		freecount += txn->mt_dbs[FREE_DBI].md_branch_pages +
			txn->mt_dbs[FREE_DBI].md_leaf_pages +
			txn->mt_dbs[FREE_DBI].md_overflow_pages;

		new_root = txn->mt_next_pgno - 1 - freecount;
		mm->mm_last_pg = new_root;
		mm->mm_dbs[MAIN_DBI] = txn->mt_dbs[MAIN_DBI];
		mm->mm_dbs[MAIN_DBI].md_root = new_root;
	} else {
		/* When the DB is empty, handle it specially to
		 * fix any breakage like page leaks from ITS#8174.
		 */
		mm->mm_dbs[MAIN_DBI].md_flags = txn->mt_dbs[MAIN_DBI].md_flags;
	}
	if (root != P_INVALID || mm->mm_dbs[MAIN_DBI].md_flags) {
		mm->mm_txnid = 1;		/* use metapage 1 */
	}

	my.mc_wlen[0] = env->me_psize * NUM_METAS;
	rc = mdb_env_cwalk(&my, &root, 0);
	if (rc == MDB_SUCCESS && root != new_root) {
		rc = MDB_INCOMPATIBLE;	/* page leak or corrupt DB */
	}

	if (rc)
		my.mc_error.store(rc, std::memory_order_relaxed);

	return rc ? rc : my.mc_error.load(std::memory_order_relaxed);
}

// Purpose: Copy environment as-is without compaction, preserving free pages and layout
// Public: Called via mdb_env_copyfd2 without MDB_CP_COMPACT; fast but preserves fragmentation
// Internal: Acquires write mutex briefly for meta page consistency, then streams remaining pages;
//   uses MAX_WRITE chunks to handle platform write size limits
	/** Copy environment as-is. */
int ESECT
mdb_env_copyfd0(MDB_env *env, HANDLE fd)
{
#ifdef _WIN32
#define DO_WRITE(rc, fd, ptr, w2, len)	(rc) = WriteFile((fd), (ptr), (w2), &(len), NULL)
#else
#define DO_WRITE(rc, fd, ptr, w2, len)	(len) = write((fd), (ptr), (w2)); (rc) = ((len) >= 0)
#endif

	/* Do the lock/unlock of the reader mutex before starting the
	 * write txn.  Otherwise other read txns could block writers.
	 */
	MDB_txn* txn = nullptr;
	int rc = mdb_txn_begin(env, nullptr, MDB_RDONLY, &txn);
	if (rc)
		return rc;

	// RAII guard - abort transaction on any exit path
	auto txn_guard = mdb::make_scope_exit([txn]{ mdb_txn_abort_inner(txn); });

	if (env->me_txns) {
		/* We must start the actual read txn after blocking writers */
		mdb_txn_end(txn, MDB_END_RESET_TMP);

		/* Temporarily block writers until we snapshot the meta pages */
		mdb_mutexref_t wmutex = env->me_wmutex;
		if (LOCK_MUTEX(rc, env, wmutex))
			return rc;

		rc = mdb_txn_renew0(txn);
		if (rc) {
			UNLOCK_MUTEX(wmutex);
			return rc;
		}
	}

	const mdb_size_t meta_size = env->me_psize * NUM_METAS;
	char* ptr = env->me_map;
#ifdef _WIN32
	DWORD w2 = (DWORD)meta_size;
#else
	size_t w2 = meta_size;
#endif
	while (w2 > 0) {
#ifdef _WIN32
		DWORD len;
#else
		ssize_t len;
#endif
		DO_WRITE(rc, fd, ptr, w2, len);
		if (!rc) {
			rc = ErrCode();
			break;
		} else if (len > 0) {
			rc = MDB_SUCCESS;
			ptr += len;
			w2 -= len;
			continue;
		} else {
			/* Non-blocking or async handles are not supported */
			rc = EIO;
			break;
		}
	}
	if (env->me_txns)
		UNLOCK_MUTEX(env->me_wmutex);

	if (rc)
		return rc;

	mdb_size_t w3 = txn->mt_next_pgno * env->me_psize;
	{
		mdb_size_t fsize = 0;
		if ((rc = mdb_fsize(env->me_fd, &fsize)))
			return rc;
		if (w3 > fsize)
			w3 = fsize;
	}
	mdb_size_t wsize = w3 - meta_size;
	while (wsize > 0) {
#ifdef _WIN32
		DWORD len;
#else
		ssize_t len;
#endif
		if (wsize > MAX_WRITE)
			w2 = MAX_WRITE;
		else
			w2 = (DWORD)wsize;
		DO_WRITE(rc, fd, ptr, w2, len);
		if (!rc) {
			rc = ErrCode();
			break;
		} else if (len > 0) {
			rc = MDB_SUCCESS;
			ptr += len;
			wsize -= len;
			continue;
		} else {
			rc = EIO;
			break;
		}
	}

	return rc;
#undef DO_WRITE
}

// Purpose: Copy environment to file descriptor with optional compaction
// Public: Entry point for fd-based copy; MDB_CP_COMPACT flag selects compacting vs direct copy
// Internal: Dispatches to mdb_env_copyfd1 (compact) or mdb_env_copyfd0 (direct) based on flags
int ESECT
mdb_env_copyfd2(MDB_env *env, HANDLE fd, unsigned int flags)
{
	if (flags & MDB_CP_COMPACT)
		return mdb_env_copyfd1(env, fd);
	else
		return mdb_env_copyfd0(env, fd);
}

// Purpose: Copy environment to file descriptor without compaction
// Public: Convenience wrapper for mdb_env_copyfd2(env, fd, 0)
// Internal: Delegates to mdb_env_copyfd2 with flags=0
int ESECT
mdb_env_copyfd(MDB_env *env, HANDLE fd)
{
	return mdb_env_copyfd2(env, fd, 0);
}

// Purpose: Copy environment to filesystem path with optional compaction
// Public: Primary path-based copy API; creates file at path, MDB_CP_COMPACT for compaction
// Internal: Opens destination file (mode 0666), delegates to mdb_env_copyfd2, closes fd
int ESECT
mdb_env_copy2(MDB_env *env, const char *path, unsigned int flags)
{
	MDB_name fname;
	HANDLE newfd = INVALID_HANDLE_VALUE;

	int rc = mdb_fname_init(path, env->me_flags | MDB_NOLOCK, &fname);
	if (rc == MDB_SUCCESS) {
		rc = mdb_fopen(env, &fname, MDB_O_COPY, 0666, &newfd);
		mdb_fname_destroy(fname);
	}
	if (rc == MDB_SUCCESS) {
		rc = mdb_env_copyfd2(env, newfd, flags);
		if (close(newfd) < 0 && rc == MDB_SUCCESS)
			rc = ErrCode();
	}
	return rc;
}

// Purpose: Copy environment to filesystem path without compaction
// Public: Convenience wrapper for mdb_env_copy2(env, path, 0)
// Internal: Delegates to mdb_env_copy2 with flags=0
int ESECT
mdb_env_copy(MDB_env *env, const char *path)
{
	return mdb_env_copy2(env, path, 0);
}
