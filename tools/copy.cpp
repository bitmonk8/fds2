/* copy.cpp - database backup tool */
/*
 * Copyright 2012-2021 Howard Chu, Symas Corp.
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
#ifdef _WIN32
#include <windows.h>
#define	FDS_STDOUT	GetStdHandle(STD_OUTPUT_HANDLE)
#else
#define	FDS_STDOUT	1
#endif
#include <cstdio>
#include <cstdlib>
#include <csignal>
#include "fds.h"
#include "env.h"

static void
sighandle(int /*sig*/)
{
}

int main(int argc,char * argv[])
{
	const char *const progname = argv[0];
	unsigned flags = static_cast<unsigned>(fds::DbFlags::RdOnly);
	unsigned cpflags = 0;

	for (; argc > 1 && argv[1][0] == '-'; argc--, argv++) {
		if (argv[1][1] == 'n' && argv[1][2] == '\0')
			flags |= static_cast<unsigned>(fds::DbFlags::NoSubDir);
		else if (argv[1][1] == 'v' && argv[1][2] == '\0')
			flags |= static_cast<unsigned>(fds::DbFlags::PrevSnapshot);
		else if (argv[1][1] == 'c' && argv[1][2] == '\0')
			cpflags |= static_cast<unsigned>(fds::CopyFlags::Compact);
		else if (argv[1][1] == 'V' && argv[1][2] == '\0') {
			printf("%s\n", FDS_VERSION_STRING);
			exit(0);
		} else
			argc = 0;
	}

	if (argc<2 || argc>3) {
		fprintf(stderr, "usage: %s [-V] [-c] [-n] [-v] srcpath [dstpath]\n", progname);
		exit(EXIT_FAILURE);
	}

#ifdef SIGPIPE
	signal(SIGPIPE, sighandle);
#endif
#ifdef SIGHUP
	signal(SIGHUP, sighandle);
#endif
	signal(SIGINT, sighandle);
	signal(SIGTERM, sighandle);

	const char *act = "opening environment";
	fds::db_handle env;
	int rc = fds::db_create(env);
	if (rc == 0) {
		rc = env.open(argv[1], flags, 0600);
	}
	if (rc == 0) {
		act = "copying";
		if (argc == 2)
			rc = env.copyfd2(FDS_STDOUT, cpflags);
		else
			rc = env.copy2(argv[2], cpflags);
	}
	if (rc)
		fprintf(stderr, "%s: %s failed, error %d (%s)\n",
			progname, act, rc, fds::errstr(rc));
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
