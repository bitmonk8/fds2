/* drop.cpp - memory-mapped database delete tool */
/*
 * Copyright 2016-2021 Howard Chu, Symas Corp.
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
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <cctype>
#include "getopt_compat.h"
#include <csignal>
#include "fds.h"
#include "env.h"

static volatile sig_atomic_t gotsig;

static void dumpsig( int sig )
{
	(void)sig;
	gotsig=1;
}

static void usage(char *prog)
{
	fprintf(stderr, "usage: %s [-V] [-n] [-d] [-s subdb] dbpath\n", prog);
	exit(EXIT_FAILURE);
}

int main(int argc, char *argv[])
{
	char *const prog = argv[0];
	char *subname = nullptr;
	unsigned envflags = 0;
	int do_delete = 0;

	if (argc < 2) {
		usage(prog);
	}

	/* -d: delete the db, don't just empty it
	 * -s: drop the named subDB
	 * -n: use NOSUBDIR flag on env_open
	 * -V: print version and exit
	 * (default) empty the main DB
	 */
	int opt = 0;
	while ((opt = getopt(argc, argv, "dns:V")) != EOF) {
		switch(opt) {
		case 'V':
			printf("%s\n", FDS_VERSION_STRING);
			exit(0);
			break;
		case 'd':
			do_delete = 1;
			break;
		case 'n':
			envflags |= static_cast<unsigned>(fds::DbFlags::NoSubDir);
			break;
		case 's':
			subname = optarg;
			break;
		default:
			usage(prog);
		}
	}

	if (optind != argc - 1)
		usage(prog);

#ifdef SIGPIPE
	signal(SIGPIPE, dumpsig);
#endif
#ifdef SIGHUP
	signal(SIGHUP, dumpsig);
#endif
	signal(SIGINT, dumpsig);
	signal(SIGTERM, dumpsig);

	char *const envname = argv[optind];
	fds::db_handle env;
	fds::txn_handle txn;
	fds::tid dbi = 0;

	int rc = fds::db_create(env);
	if (rc) {
		fprintf(stderr, "fds::db_create failed, error %d %s\n", rc, fds::errstr(rc));
		return EXIT_FAILURE;
	}

	env.set_max_tables(2);

	rc = env.open(envname, envflags, 0664);
	if (rc) {
		fprintf(stderr, "env.open failed, error %d %s\n", rc, fds::errstr(rc));
		goto env_close;
	}

	rc = fds::txn_begin(env, nullptr, 0, txn);
	if (rc) {
		fprintf(stderr, "fds::txn_begin failed, error %d %s\n", rc, fds::errstr(rc));
		goto env_close;
	}

	rc = fds::table_open(txn.internal_ptr(), subname, 0, &dbi);
	if (rc) {
		fprintf(stderr, "fds::table_open failed, error %d %s\n", rc, fds::errstr(rc));
		goto txn_abort;
	}

	rc = fds::table_drop(txn.internal_ptr(), dbi, do_delete);
	if (rc) {
		fprintf(stderr, "fds::table_drop failed, error %d %s\n", rc, fds::errstr(rc));
		goto txn_abort;
	}
	rc = txn.commit();
	if (rc) {
		fprintf(stderr, "fds::txn_commit failed, error %d %s\n", rc, fds::errstr(rc));
		goto txn_abort;
	}
	txn = fds::txn_handle();

txn_abort:
	if (txn)
		txn.abort();
env_close:
#ifdef _WIN32
#pragma push_macro("close")
#undef close
#endif
	env.close();
#ifdef _WIN32
#pragma pop_macro("close")
#endif

	return rc ? EXIT_FAILURE : EXIT_SUCCESS;
}
