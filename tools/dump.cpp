/* dump.cpp - database dump tool */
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
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <cctype>
#include "getopt_compat.h"
#include <csignal>
#include "fds.h"
#include "env.h"

// On Windows, platform.h defines close(fd) as a macro for CloseHandle.
// This conflicts with cursor_handle::close() calls. Undef it.
#ifdef close
#undef close
#endif

#ifdef _WIN32
static char *compat_strerror(int errnum) {
	static char buf[256];
	strerror_s(buf, sizeof(buf), errnum);
	return buf;
}
static FILE *compat_freopen(const char *filename, const char *mode, FILE *stream) {
	FILE *result = nullptr;
	if (freopen_s(&result, filename, mode, stream) != 0)
		return nullptr;
	return result;
}
#else
#define compat_strerror strerror
#define compat_freopen freopen
#endif

#define Yu	FDS_PRIy(u)

#define PRINT	1
static int mode;

typedef struct flagbit {
	int bit;
	const char *name;
} flagbit;

flagbit dbflags[] = {
	{ static_cast<int>(fds::TableFlags::ReverseKey), (const char *)"reversekey" },
	{ static_cast<int>(fds::TableFlags::DupSort), (const char *)"dupsort" },
	{ static_cast<int>(fds::TableFlags::IntegerKey), (const char *)"integerkey" },
	{ static_cast<int>(fds::TableFlags::DupFixed), (const char *)"dupfixed" },
	{ static_cast<int>(fds::TableFlags::IntegerDup), (const char *)"integerdup" },
	{ static_cast<int>(fds::TableFlags::ReverseDup), (const char *)"reversedup" },
	{ 0, nullptr }
};

static volatile sig_atomic_t gotsig;

static void dumpsig( int sig )
{
	(void)sig;
	gotsig=1;
}

static const char hexc[] = "0123456789abcdef";

static void hex(unsigned char c)
{
	putchar(hexc[c >> 4]);
	putchar(hexc[c & 0xf]);
}

static void text(fds::val *v)
{
	putchar(' ');
	unsigned char *c = (unsigned char *)v->mv_data;
	unsigned char *const end = c + v->mv_size;
	while (c < end) {
		if (isprint(*c)) {
			if (*c == '\\')
				putchar('\\');
			putchar(*c);
		} else {
			putchar('\\');
			hex(*c);
		}
		c++;
	}
	putchar('\n');
}

static void dump_byte(fds::val *v)
{
	putchar(' ');
	unsigned char *c = (unsigned char *)v->mv_data;
	unsigned char *const end = c + v->mv_size;
	while (c < end) {
		hex(*c++);
	}
	putchar('\n');
}

/* Dump in BDB-compatible format */
static int dumpit(fds::txn *txn, fds::tid dbi, char *name)
{
	unsigned int flags = 0;
	int rc = fds::table_flags(txn, dbi, &flags);
	if (rc) return rc;

	fds::stat ms;
	rc = fds::table_stat(txn, dbi, &ms);
	if (rc) return rc;

	fds::dbinfo info;
	rc = fds::txn_db(txn)->info(&info);
	if (rc) return rc;

	printf("VERSION=3\n");
	printf("format=%s\n", mode & PRINT ? "print" : "bytevalue");
	if (name)
		printf("database=%s\n", name);
	printf("type=btree\n");
	printf("mapsize=%" Yu "\n", info.me_mapsize);
	if (info.me_mapaddr)
		printf("mapaddr=%p\n", info.me_mapaddr);
	printf("maxreaders=%u\n", info.me_maxreaders);

	if (flags & static_cast<unsigned>(fds::TableFlags::DupSort))
		printf("duplicates=1\n");

	for (int i = 0; dbflags[i].bit; i++)
		if (flags & dbflags[i].bit)
			printf("%s=1\n", dbflags[i].name);

	printf("db_pagesize=%d\n", ms.ms_psize);
	printf("HEADER=END\n");

	fds::cursor_handle mc;
	rc = fds::cursor_open(txn, dbi, mc);
	if (rc) return rc;

	fds::val key, data;
	while ((rc = mc.get(&key, &data, fds::CursorOp::Next) == 0)) {
		if (gotsig) {
			rc = EINTR;
			break;
		}
		if (mode & PRINT) {
			text(&key);
			text(&data);
		} else {
			dump_byte(&key);
			dump_byte(&data);
		}
	}
	printf("DATA=END\n");
	if (rc == static_cast<int>(fds::Error::NotFound))
		rc = 0;

	return rc;
}

static void usage(char *prog)
{
	fprintf(stderr, "usage: %s [-V] [-f output] [-l] [-n] [-p] [-v] [-a|-s subdb] dbpath\n", prog);
	exit(EXIT_FAILURE);
}

int main(int argc, char *argv[])
{
	char *const prog = argv[0];
	char *subname = nullptr;
	int alldbs = 0;
	int envflags = 0;
	int list = 0;

	if (argc < 2) {
		usage(prog);
	}

	/* -a: dump main DB and all subDBs
	 * -s: dump only the named subDB
	 * -n: use NOSUBDIR flag on env_open
	 * -p: use printable characters
	 * -f: write to file instead of stdout
	 * -v: use previous snapshot
	 * -V: print version and exit
	 * (default) dump only the main DB
	 */
	int opt = 0;
	while ((opt = getopt(argc, argv, "af:lnps:vV")) != EOF) {
		switch(opt) {
		case 'V':
			printf("%s\n", FDS_VERSION_STRING);
			exit(0);
			break;
		case 'l':
			list = 1;
			/*FALLTHROUGH*/
		case 'a':
			if (subname)
				usage(prog);
			alldbs++;
			break;
		case 'f':
			if (compat_freopen(optarg, "w", stdout) == nullptr) {
				fprintf(stderr, "%s: %s: reopen: %s\n",
					prog, optarg, compat_strerror(errno));
				exit(EXIT_FAILURE);
			}
			break;
		case 'n':
			envflags |= static_cast<int>(fds::DbFlags::NoSubDir);
			break;
		case 'v':
			envflags |= static_cast<int>(fds::DbFlags::PrevSnapshot);
			break;
		case 'p':
			mode |= PRINT;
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

#ifdef SIGPIPE
	signal(SIGPIPE, dumpsig);
#endif
#ifdef SIGHUP
	signal(SIGHUP, dumpsig);
#endif
	signal(SIGINT, dumpsig);
	signal(SIGTERM, dumpsig);

	char *const envname = argv[optind];
	fds::db *env = nullptr;
	fds::txn_handle txn;
	fds::tid dbi = 0;

	int rc = fds::db_create(&env);
	if (rc) {
		fprintf(stderr, "fds::db_create failed, error %d %s\n", rc, fds::errstr(rc));
		return EXIT_FAILURE;
	}

	if (alldbs || subname) {
		env->set_max_tables(2);
	}

	rc = env->open(envname, envflags | static_cast<int>(fds::DbFlags::RdOnly), 0664);
	if (rc) {
		fprintf(stderr, "env->open failed, error %d %s\n", rc, fds::errstr(rc));
		goto env_close;
	}

	rc = fds::txn_begin(env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
	if (rc) {
		fprintf(stderr, "fds::txn_begin failed, error %d %s\n", rc, fds::errstr(rc));
		goto env_close;
	}

	rc = fds::table_open(txn.internal_ptr(), subname, 0, &dbi);
	if (rc) {
		fprintf(stderr, "fds::table_open failed, error %d %s\n", rc, fds::errstr(rc));
		goto txn_abort;
	}

	if (alldbs) {
		fds::cursor_handle cursor;
		fds::val key;
		int count = 0;

		rc = fds::cursor_open(txn.internal_ptr(), dbi, cursor);
		if (rc) {
			fprintf(stderr, "fds::cursor_open failed, error %d %s\n", rc, fds::errstr(rc));
			goto txn_abort;
		}
		while ((rc = cursor.get(&key, nullptr, fds::CursorOp::NextNodup)) == 0) {
			char *str;
			fds::tid db2;
			if (memchr(key.mv_data, '\0', key.mv_size))
				continue;
			count++;
			str = (char *)malloc(key.mv_size+1);
			memcpy(str, key.mv_data, key.mv_size);
			str[key.mv_size] = '\0';
			rc = fds::table_open(txn.internal_ptr(), str, 0, &db2);
			if (rc == 0) {
				if (list) {
					printf("%s\n", str);
					list++;
				} else {
					rc = dumpit(txn.internal_ptr(), db2, str);
					if (rc)
						break;
				}
				fds::table_close(env, db2);
			}
			free(str);
			if (rc) continue;
		}
		cursor.close();
		if (!count) {
			fprintf(stderr, "%s: %s does not contain multiple databases\n", prog, envname);
			rc = static_cast<int>(fds::Error::NotFound);
		} else if (rc == static_cast<int>(fds::Error::NotFound)) {
			rc = 0;
		}
	} else {
		rc = dumpit(txn.internal_ptr(), dbi, subname);
	}
	if (rc && rc != static_cast<int>(fds::Error::NotFound))
		fprintf(stderr, "%s: %s: %s\n", prog, envname, fds::errstr(rc));

	fds::table_close(env, dbi);
txn_abort:
	txn.abort();
env_close:
	env->close_env();

	return rc ? EXIT_FAILURE : EXIT_SUCCESS;
}
