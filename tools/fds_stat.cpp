/* stat.cpp - memory-mapped database status tool */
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
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "getopt_compat.h"
#include "fds.h"
#include "env.h"

// On Windows, platform.h defines close(fd) as a macro for CloseHandle.
// This conflicts with cursor_handle::close() calls. Undef it.
#ifdef close
#undef close
#endif

#define Z	FDS_FMT_Z
#define Yu	FDS_PRIy(u)

static void prstat(fds::stat *ms)
{
#if 0
	printf("  Page size: %u\n", ms->ms_psize);
#endif
	printf("  Tree depth: %u\n", ms->ms_depth);
	printf("  Branch pages: %" Yu "\n",   ms->ms_branch_pages);
	printf("  Leaf pages: %" Yu "\n",     ms->ms_leaf_pages);
	printf("  Overflow pages: %" Yu "\n", ms->ms_overflow_pages);
	printf("  Entries: %" Yu "\n",        ms->ms_entries);
}

static void usage(const char *prog)
{
	fprintf(stderr, "usage: %s [-V] [-n] [-e] [-r[r]] [-f[f[f]]] [-v] [-a|-s subdb] dbpath\n", prog);
	exit(EXIT_FAILURE);
}

int main(int argc, char *argv[])
{
	const char *const prog = argv[0];
	const char *subname = nullptr;
	int alldbs = 0;
	int envinfo = 0;
	int envflags = 0;
	int freinfo = 0;
	int rdrinfo = 0;

	if (argc < 2) {
		usage(prog);
	}

	/* -a: print stat of main DB and all subDBs
	 * -s: print stat of only the named subDB
	 * -e: print env info
	 * -f: print freelist info
	 * -r: print reader info
	 * -n: use NOSUBDIR flag on env_open
	 * -v: use previous snapshot
	 * -V: print version and exit
	 * (default) print stat of only the main DB
	 */
	int opt = 0;
	while ((opt = getopt(argc, argv, "Vaefnrs:v")) != EOF) {
		switch(opt) {
		case 'V':
			printf("%s\n", FDS_VERSION_STRING);
			exit(0);
			break;
		case 'a':
			if (subname)
				usage(prog);
			alldbs++;
			break;
		case 'e':
			envinfo++;
			break;
		case 'f':
			freinfo++;
			break;
		case 'n':
			envflags |= static_cast<int>(fds::DbFlags::NoSubDir);
			break;
		case 'v':
			envflags |= static_cast<int>(fds::DbFlags::PrevSnapshot);
			break;
		case 'r':
			rdrinfo++;
			break;
		case 's':
			if (alldbs)
				usage(prog);
			subname = optarg;
			break;
		default:
			usage(prog);
		}
	}

	if (optind != argc - 1)
		usage(prog);

	const char *const envname = argv[optind];
	fds::db *env = nullptr;
	int rc = fds::db_create(&env);
	if (rc) {
		fprintf(stderr, "fds::db_create failed, error %d %s\n", rc, fds::errstr(rc));
		return EXIT_FAILURE;
	}

	if (alldbs || subname) {
		env->set_max_tables(4);
	}

	// Declare variables that must survive goto jumps before the first goto
	fds::txn_handle txn;
	fds::tid dbi = 0;
	fds::stat mst;

	rc = env->open(envname, envflags | static_cast<int>(fds::DbFlags::RdOnly), 0664);
	if (rc) {
		fprintf(stderr, "env->open failed, error %d %s\n", rc, fds::errstr(rc));
		goto env_close;
	}

	if (envinfo) {
		fds::stat envMst;
		fds::dbinfo mei;
		(void)env->stat(&envMst);
		(void)env->info(&mei);
		printf("Environment Info\n");
		printf("  Map address: %p\n", mei.me_mapaddr);
		printf("  Map size: %" Yu "\n", mei.me_mapsize);
		printf("  Page size: %u\n", envMst.ms_psize);
		printf("  Max pages: %" Yu "\n", mei.me_mapsize / envMst.ms_psize);
		printf("  Number of pages used: %" Yu "\n", mei.me_last_pgno+1);
		printf("  Last transaction ID: %" Yu "\n", mei.me_last_txnid);
		printf("  Max readers: %u\n", mei.me_maxreaders);
		printf("  Number of readers used: %u\n", mei.me_numreaders);
	}

	if (rdrinfo) {
		printf("Reader Table Status\n");
		rc = fds::reader_list(env, (fds::msg_func *)fputs, stdout);
		if (rdrinfo > 1) {
			int dead = 0;
			fds::reader_check(env, &dead);
			printf("  %d stale readers cleared.\n", dead);
			rc = fds::reader_list(env, (fds::msg_func *)fputs, stdout);
		}
		if (!(subname || alldbs || freinfo))
			goto env_close;
	}

	rc = fds::txn_begin(env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
	if (rc) {
		fprintf(stderr, "fds::txn_begin failed, error %d %s\n", rc, fds::errstr(rc));
		goto env_close;
	}

	if (freinfo) {
		fds::val key;
		fds::val data;
		fds::size_t pages = 0;

		printf("Freelist Status\n");
		fds::cursor_handle cursor;
		rc = fds::cursor_open(txn.internal_ptr(), dbi, cursor);
		if (rc) {
			fprintf(stderr, "fds::cursor_open failed, error %d %s\n", rc, fds::errstr(rc));
			goto txn_abort;
		}
		rc = fds::table_stat(txn.internal_ptr(), dbi, &mst);
		if (rc) {
			fprintf(stderr, "fds::table_stat failed, error %d %s\n", rc, fds::errstr(rc));
			goto txn_abort;
		}
		prstat(&mst);
		while ((rc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
			fds::size_t *iptr = static_cast<fds::size_t *>(data.mv_data);
			pages += *iptr;
			if (freinfo > 1) {
				const char *bad = "";
				fds::size_t prev = 1;
				ssize_t span = 0;
				ssize_t count = static_cast<ssize_t>(*iptr++);
				for (ssize_t idx = count; --idx >= 0; ) {
					fds::size_t pg = iptr[idx];
					if (pg <= prev)
						bad = " [bad sequence]";
					prev = pg;
					pg += span;
					for (; idx >= span && iptr[idx-span] == pg; span++, pg++) ;
				}
				printf("    Transaction %" Yu ", %" Z "d pages, maxspan %" Z "d%s\n",
					*static_cast<fds::size_t *>(key.mv_data), count, span, bad);
				if (freinfo > 2) {
					for (--count; count >= 0; ) {
						fds::size_t pg = iptr[count];
						for (span=1; ; span++) {
							--count;
							if (count < 0 || iptr[count] != pg+span)
								break;
						}
						printf(span>1 ? "     %9" Yu "[%" Z "d]\n" : "     %9" Yu "\n",
							pg, span);
					}
				}
			}
		}
		cursor.close();
		printf("  Free pages: %" Yu "\n", pages);
	}

	rc = fds::table_open(txn.internal_ptr(), subname, 0, &dbi);
	if (rc) {
		fprintf(stderr, "fds::table_open failed, error %d %s\n", rc, fds::errstr(rc));
		goto txn_abort;
	}

	rc = fds::table_stat(txn.internal_ptr(), dbi, &mst);
	if (rc) {
		fprintf(stderr, "fds::table_stat failed, error %d %s\n", rc, fds::errstr(rc));
		goto txn_abort;
	}
	printf("Status of %s\n", subname ? subname : "Main DB");
	prstat(&mst);

	if (alldbs) {
		fds::val key;
		fds::cursor_handle cursor;
		rc = fds::cursor_open(txn.internal_ptr(), dbi, cursor);
		if (rc) {
			fprintf(stderr, "fds::cursor_open failed, error %d %s\n", rc, fds::errstr(rc));
			goto txn_abort;
		}
		while ((rc = cursor.get(&key, nullptr, fds::CursorOp::NextNodup)) == 0) {
			if (memchr(key.mv_data, '\0', key.mv_size))
				continue;
			char *const str = static_cast<char *>(malloc(key.mv_size+1));
			memcpy(str, key.mv_data, key.mv_size);
			str[key.mv_size] = '\0';
			fds::tid subDb = 0;
			rc = fds::table_open(txn.internal_ptr(), str, 0, &subDb);
			if (rc == 0)
				printf("Status of %s\n", str);
			free(str);
			if (rc) continue;
			rc = fds::table_stat(txn.internal_ptr(), subDb, &mst);
			if (rc) {
				fprintf(stderr, "fds::table_stat failed, error %d %s\n", rc, fds::errstr(rc));
				goto txn_abort;
			}
			prstat(&mst);
			fds::table_close(env, subDb);
		}
		cursor.close();
	}

	if (rc == static_cast<int>(fds::Error::NotFound))
		rc = 0;

	fds::table_close(env, dbi);
txn_abort:
	txn.abort();
env_close:
	env->close_env();

	return rc ? EXIT_FAILURE : EXIT_SUCCESS;
}
