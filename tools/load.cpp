/* load.cpp - database load tool */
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
#include <cerrno>
#include <cstring>
#include <cctype>
#include "getopt_compat.h"
#include "fds.h"
#include "env.h"

#ifdef _WIN32
#define compat_strdup _strdup
#define compat_sscanf sscanf_s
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
#define compat_strdup strdup
#define compat_sscanf sscanf
#define compat_strerror strerror
#define compat_freopen freopen
#endif

#define PRINT	1
#define NOHDR	2
static int mode;

static char *subname = nullptr;

static fds::size_t lineno;
static int version;

static int flags;

static char *prog;

static int Eof;

static fds::dbinfo info;

static fds::val kbuf, dbuf;
static fds::val k0buf;

#define Yu	FDS_PRIy(u)

#define STRLENOF(s)	(sizeof(s)-1)

typedef struct flagbit {
	int bit;
	const char *name;
	int len;
} flagbit;

#define S(s)	(const char *)(s), STRLENOF(s)

flagbit dbflags[] = {
	{ static_cast<int>(fds::TableFlags::ReverseKey), S("reversekey") },
	{ static_cast<int>(fds::TableFlags::DupSort), S("dupsort") },
	{ static_cast<int>(fds::TableFlags::IntegerKey), S("integerkey") },
	{ static_cast<int>(fds::TableFlags::DupFixed), S("dupfixed") },
	{ static_cast<int>(fds::TableFlags::IntegerDup), S("integerdup") },
	{ static_cast<int>(fds::TableFlags::ReverseDup), S("reversedup") },
	{ 0, nullptr, 0 }
};

static void readhdr()
{
	flags = 0;
	while (fgets((char *)dbuf.mv_data, (int)dbuf.mv_size, stdin) != nullptr) {
		lineno++;
		if (strncmp((char *)dbuf.mv_data, "VERSION=", STRLENOF("VERSION=")) == 0) {
			version=atoi((char *)dbuf.mv_data+STRLENOF("VERSION="));
			if (version > 3) {
				fprintf(stderr, "%s: line %" Yu ": unsupported VERSION %d\n",
					prog, lineno, version);
				exit(EXIT_FAILURE);
			}
		} else if (strncmp((char *)dbuf.mv_data, "HEADER=END", STRLENOF("HEADER=END")) == 0) {
			break;
		} else if (strncmp((char *)dbuf.mv_data, "format=", STRLENOF("format=")) == 0) {
			if (strncmp((char *)dbuf.mv_data+STRLENOF("FORMAT="), "print", STRLENOF("print")) == 0)
				mode |= PRINT;
			else if (strncmp((char *)dbuf.mv_data+STRLENOF("FORMAT="), "bytevalue", STRLENOF("bytevalue")) != 0) {
				fprintf(stderr, "%s: line %" Yu ": unsupported FORMAT %s\n",
					prog, lineno, (char *)dbuf.mv_data+STRLENOF("FORMAT="));
				exit(EXIT_FAILURE);
			}
		} else if (strncmp((char *)dbuf.mv_data, "database=", STRLENOF("database=")) == 0) {
			char *ptr = (char *)memchr(dbuf.mv_data, '\n', dbuf.mv_size);
			if (ptr) *ptr = '\0';
			if (subname) free(subname);
			subname = compat_strdup((char *)dbuf.mv_data+STRLENOF("database="));
		} else if (strncmp((char *)dbuf.mv_data, "type=", STRLENOF("type=")) == 0) {
			if (strncmp((char *)dbuf.mv_data+STRLENOF("type="), "btree", STRLENOF("btree")) != 0)  {
				fprintf(stderr, "%s: line %" Yu ": unsupported type %s\n",
					prog, lineno, (char *)dbuf.mv_data+STRLENOF("type="));
				exit(EXIT_FAILURE);
			}
		} else if (strncmp((char *)dbuf.mv_data, "mapaddr=", STRLENOF("mapaddr=")) == 0) {
			char *ptr = (char *)memchr(dbuf.mv_data, '\n', dbuf.mv_size);
			if (ptr) *ptr = '\0';
			const int scanResult = compat_sscanf((char *)dbuf.mv_data+STRLENOF("mapaddr="), "%p", &info.me_mapaddr);
			if (scanResult != 1) {
				fprintf(stderr, "%s: line %" Yu ": invalid mapaddr %s\n",
					prog, lineno, (char *)dbuf.mv_data+STRLENOF("mapaddr="));
				exit(EXIT_FAILURE);
			}
		} else if (strncmp((char *)dbuf.mv_data, "mapsize=", STRLENOF("mapsize=")) == 0) {
			char *ptr = (char *)memchr(dbuf.mv_data, '\n', dbuf.mv_size);
			if (ptr) *ptr = '\0';
			const int scanResult = compat_sscanf((char *)dbuf.mv_data+STRLENOF("mapsize="),
				"%" FDS_SCNy(u), &info.me_mapsize);
			if (scanResult != 1) {
				fprintf(stderr, "%s: line %" Yu ": invalid mapsize %s\n",
					prog, lineno, (char *)dbuf.mv_data+STRLENOF("mapsize="));
				exit(EXIT_FAILURE);
			}
		} else if (strncmp((char *)dbuf.mv_data, "maxreaders=", STRLENOF("maxreaders=")) == 0) {
			char *ptr = (char *)memchr(dbuf.mv_data, '\n', dbuf.mv_size);
			if (ptr) *ptr = '\0';
			const int scanResult = compat_sscanf((char *)dbuf.mv_data+STRLENOF("maxreaders="), "%u", &info.me_maxreaders);
			if (scanResult != 1) {
				fprintf(stderr, "%s: line %" Yu ": invalid maxreaders %s\n",
					prog, lineno, (char *)dbuf.mv_data+STRLENOF("maxreaders="));
				exit(EXIT_FAILURE);
			}
		} else {
			int i = 0;
			for (i = 0; dbflags[i].bit; i++) {
				if (strncmp((char *)dbuf.mv_data, dbflags[i].name, dbflags[i].len) == 0 &&
					((char *)dbuf.mv_data)[dbflags[i].len] == '=') {
					flags |= dbflags[i].bit;
					break;
				}
			}
			if (!dbflags[i].bit) {
				char *ptr = (char *)memchr(dbuf.mv_data, '=', dbuf.mv_size);
				if (!ptr) {
					fprintf(stderr, "%s: line %" Yu ": unexpected format\n",
						prog, lineno);
					exit(EXIT_FAILURE);
				} else {
					*ptr = '\0';
					fprintf(stderr, "%s: line %" Yu ": unrecognized keyword ignored: %s\n",
						prog, lineno, (char *)dbuf.mv_data);
				}
			}
		}
	}
}

static void badend()
{
	fprintf(stderr, "%s: line %" Yu ": unexpected end of input\n",
		prog, lineno);
}

static unsigned char unhex(unsigned char *c2)
{
	int x = *c2++ & 0x4f;
	if (x & 0x40)
		x -= 55;
	int c = x << 4;
	x = *c2 & 0x4f;
	if (x & 0x40)
		x -= 55;
	c |= x;
	return static_cast<unsigned char>(c);
}

static int readline(fds::val *out, fds::val *buf)
{
	unsigned char *c1 = nullptr;
	unsigned char *c2 = nullptr;
	unsigned char *end = nullptr;
	size_t len = 0;
	size_t l2 = 0;

	if (!(mode & NOHDR)) {
		const int c = fgetc(stdin);
		if (c == EOF) {
			Eof = 1;
			return EOF;
		}
		if (c != ' ') {
			lineno++;
			if (fgets((char *)buf->mv_data, (int)buf->mv_size, stdin) == nullptr) {
badend:
				Eof = 1;
				badend();
				return EOF;
			}
			if (c == 'D' && strncmp((char *)buf->mv_data, "ATA=END", STRLENOF("ATA=END")) == 0)
				return EOF;
			goto badend;
		}
	}
	if (fgets((char *)buf->mv_data, (int)buf->mv_size, stdin) == nullptr) {
		Eof = 1;
		return EOF;
	}
	lineno++;

	c1 = (unsigned char *)buf->mv_data;
	len = strlen((char *)c1);
	l2 = len;

	/* Is buffer too short? */
	while (c1[len-1] != '\n') {
		void *new_data = realloc(buf->mv_data, buf->mv_size*2);
		if (!new_data) {
			free(buf->mv_data);
			buf->mv_data = nullptr;
			Eof = 1;
			fprintf(stderr, "%s: line %" Yu ": out of memory, line too long\n",
				prog, lineno);
			return EOF;
		}
		buf->mv_data = new_data;
		c1 = (unsigned char *)buf->mv_data;
		c1 += l2;
		if (fgets((char *)c1, (int)(buf->mv_size+1), stdin) == nullptr) {
			Eof = 1;
			badend();
			return EOF;
		}
		buf->mv_size *= 2;
		len = strlen((char *)c1);
		l2 += len;
	}
	c1 = c2 = (unsigned char *)buf->mv_data;
	len = l2;
	c1[--len] = '\0';
	end = c1 + len;

	if (mode & PRINT) {
		while (c2 < end) {
			if (*c2 == '\\') {
				if (c2[1] == '\\') {
					*c1++ = *c2;
				} else {
					if (c2+3 > end || !isxdigit(c2[1]) || !isxdigit(c2[2])) {
						Eof = 1;
						badend();
						return EOF;
					}
					*c1++ = unhex(++c2);
				}
				c2 += 2;
			} else {
				/* copies are redundant when no escapes were used */
				*c1++ = *c2++;
			}
		}
	} else {
		/* odd length not allowed */
		if (len & 1) {
			Eof = 1;
			badend();
			return EOF;
		}
		while (c2 < end) {
			if (!isxdigit(*c2) || !isxdigit(c2[1])) {
				Eof = 1;
				badend();
				return EOF;
			}
			*c1++ = unhex(c2);
			c2 += 2;
		}
	}
	c2 = (unsigned char *)(out->mv_data = buf->mv_data);
	out->mv_size = c1 - c2;

	return 0;
}

static void usage()
{
	fprintf(stderr, "usage: %s [-V] [-a] [-f input] [-n] [-s name] [-N] [-T] dbpath\n", prog);
	exit(EXIT_FAILURE);
}

static int greater(const fds::val *a, const fds::val *b)
{
	(void)a;
	(void)b;
	return 1;
}

int main(int argc, char *argv[])
{
	unsigned envflags = static_cast<unsigned>(fds::DbFlags::NoSync);
	int putflags = 0;
	int dohdr = 0;
	int append = 0;

	prog = argv[0];

	if (argc < 2) {
		usage();
	}

	/* -a: append records in input order
	 * -f: load file instead of stdin
	 * -n: use NOSUBDIR flag on env_open
	 * -s: load into named subDB
	 * -N: use NOOVERWRITE on puts
	 * -Q: quick mode using NOSYNC
	 * -T: read plaintext
	 * -V: print version and exit
	 */
	int opt = 0;
	while ((opt = getopt(argc, argv, "af:ns:NQTV")) != EOF) {
		switch(opt) {
		case 'V':
			printf("%s\n", FDS_VERSION_STRING);
			exit(0);
			break;
		case 'a':
			append = 1;
			break;
		case 'f':
			if (compat_freopen(optarg, "r", stdin) == nullptr) {
				fprintf(stderr, "%s: %s: reopen: %s\n",
					prog, optarg, compat_strerror(errno));
				exit(EXIT_FAILURE);
			}
			break;
		case 'n':
			envflags |= static_cast<unsigned>(fds::DbFlags::NoSubDir);
			break;
		case 's':
			subname = compat_strdup(optarg);
			break;
		case 'N':
			putflags = static_cast<int>(fds::WriteFlags::NoOverwrite | fds::WriteFlags::NoDupData);
			break;
		case 'Q':
			envflags |= static_cast<unsigned>(fds::DbFlags::NoSync);
			break;
		case 'T':
			mode |= NOHDR | PRINT;
			break;
		default:
			usage();
		}
	}

	if (optind != argc - 1)
		usage();

	dbuf.mv_size = 4096;
	dbuf.mv_data = malloc(dbuf.mv_size);

	if (!(mode & NOHDR))
		readhdr();

	char *const envname = argv[optind];
	fds::db_handle env;
	fds::txn_handle txn;
	fds::cursor_handle mc;
	fds::tid dbi = 0;
	fds::val prevk;

	int rc = fds::db_create(env);
	if (rc) {
		fprintf(stderr, "fds::db_create failed, error %d %s\n", rc, fds::errstr(rc));
		return EXIT_FAILURE;
	}

	env.set_max_tables(2);

	if (info.me_maxreaders)
		env.set_max_readers(info.me_maxreaders);

	if (info.me_mapsize)
		env.set_mapsize(info.me_mapsize);

	if (info.me_mapaddr)
		envflags |= static_cast<unsigned>(fds::DbFlags::FixedMap);

	rc = env.open(envname, envflags, 0664);
	if (rc) {
		fprintf(stderr, "env.open failed, error %d %s\n", rc, fds::errstr(rc));
		goto env_close;
	}

	kbuf.mv_size = env.get_max_keysize() * 2 + 2;
	kbuf.mv_data = malloc(kbuf.mv_size * 2);
	k0buf.mv_size = kbuf.mv_size;
	k0buf.mv_data = (char *)kbuf.mv_data + kbuf.mv_size;
	prevk.mv_data = k0buf.mv_data;

	while(!Eof) {
		fds::val key, data;
		int batch = 0;
		int appflag = 0;

		if (!dohdr) {
			dohdr = 1;
		} else if (!(mode & NOHDR))
			readhdr();

		rc = fds::txn_begin(env, nullptr, 0, txn);
		if (rc) {
			fprintf(stderr, "fds::txn_begin failed, error %d %s\n", rc, fds::errstr(rc));
			goto env_close;
		}

		rc = fds::table_open(txn.internal_ptr(), subname, flags | static_cast<unsigned>(fds::TableFlags::Create), &dbi);
		if (rc) {
			fprintf(stderr, "fds::table_open failed, error %d %s\n", rc, fds::errstr(rc));
			goto txn_abort;
		}
		prevk.mv_size = 0;
		if (append) {
			fds::set_compare(txn.internal_ptr(), dbi, greater);
			if (flags & static_cast<int>(fds::TableFlags::DupSort))
				fds::set_dupsort(txn.internal_ptr(), dbi, greater);
		}

		rc = fds::cursor_open(txn.internal_ptr(), dbi, mc);
		if (rc) {
			fprintf(stderr, "fds::cursor_open failed, error %d %s\n", rc, fds::errstr(rc));
			goto txn_abort;
		}

		while(1) {
			rc = readline(&key, &kbuf);
			if (rc)  /* rc == EOF */
				break;

			rc = readline(&data, &dbuf);
			if (rc) {
				fprintf(stderr, "%s: line %" Yu ": failed to read key value\n", prog, lineno);
				goto txn_abort;
			}

			if (append) {
				appflag = static_cast<int>(fds::WriteFlags::Append);
				if (flags & static_cast<int>(fds::TableFlags::DupSort)) {
					if (prevk.mv_size == key.mv_size && !memcmp(prevk.mv_data, key.mv_data, key.mv_size))
						appflag = static_cast<int>(fds::WriteFlags::Current | fds::WriteFlags::AppendDup);
					else {
						memcpy(prevk.mv_data, key.mv_data, key.mv_size);
						prevk.mv_size = key.mv_size;
					}
				}
			} else {
				appflag = 0;
			}
			rc = mc.put(&key, &data, putflags|appflag);
			if (rc == static_cast<int>(fds::Error::KeyExist) && putflags)
				continue;
			if (rc) {
				fprintf(stderr, "%s: line %" Yu ": fds::cursor_put failed, error %d %s\n", prog, lineno, rc, fds::errstr(rc));
				goto txn_abort;
			}
			batch++;
			if (batch == 100) {
				rc = txn.commit();
				if (rc) {
					fprintf(stderr, "%s: line %" Yu ": fds::txn_commit: %s\n",
						prog, lineno, fds::errstr(rc));
					goto env_close;
				}
				rc = fds::txn_begin(env, nullptr, 0, txn);
				if (rc) {
					fprintf(stderr, "fds::txn_begin failed, error %d %s\n", rc, fds::errstr(rc));
					goto env_close;
				}
				rc = fds::cursor_open(txn.internal_ptr(), dbi, mc);
				if (rc) {
					fprintf(stderr, "fds::cursor_open failed, error %d %s\n", rc, fds::errstr(rc));
					goto txn_abort;
				}
				if (append) {
					fds::val k, d;
					mc.get(&k, &d, fds::CursorOp::Last);
					memcpy(prevk.mv_data, k.mv_data, k.mv_size);
					prevk.mv_size = k.mv_size;
				}
				batch = 0;
			}
		}
		rc = txn.commit();
		txn = fds::txn_handle();
		if (rc) {
			fprintf(stderr, "%s: line %" Yu ": fds::txn_commit: %s\n",
				prog, lineno, fds::errstr(rc));
			goto env_close;
		}
		if (envflags & static_cast<unsigned>(fds::DbFlags::NoSync)) {
			rc = env.sync(1);
			if (rc) {
				fprintf(stderr, "env.sync failed, error %d %s\n", rc, fds::errstr(rc));
				goto env_close;
			}
		}
		fds::table_close(env, dbi);
	}

txn_abort:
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
