/* mplay.c - memory-mapped database log replay */
/*
 * Copyright 2011-2023 Howard Chu, Symas Corp.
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
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <time.h>
#include <string.h>
#include <ctype.h>
#include <assert.h>
#include <sys/types.h>
#include <sys/wait.h>

#include "fds.h"
#include "env.h"
#include "cursor.h"

#define E(expr) CHECK((rc = (expr)) == 0, #expr)
#define RES(err, expr) ((rc = expr) == (err) || (CHECK(!rc, #expr), 0))
#define CHECK(test, msg) ((test) ? (void)0 : ((void)fprintf(stderr, \
	"%s:%d: %s: %s\n", __FILE__, __LINE__, msg, fds::errstr(rc)), abort()))

#define SCMP(s)	s, (sizeof(s)-1)
char inbuf[8192];
char *dbuf, *kbuf;
size_t dbufsize;
int maxkey;

#define SOFF(s)	(sizeof(s)+1)

#define MAXENVS	16
#define MAXTXNS	16
#define MAXCRSS	16

#define MAXPIDS	16

typedef struct crspair {
	void *tcrs;	/* scanned text pointer */
	fds::cursor *rcrs;
} crspair;

typedef struct txnpair {
	void *ttxn;	/* scanned text pointer */
	fds::txn *rtxn;
	crspair cursors[MAXCRSS];
	int ncursors;
} txnpair;

typedef struct envpair {
	void *tenv;
	fds::db_handle renv;
	txnpair txns[MAXTXNS];
	int ntxns;
} envpair;

envpair envs[MAXENVS];
int nenvs;

envpair *lastenv;
txnpair *lasttxn;
crspair *lastcrs;

typedef struct pidpair {
	int tpid;
	pid_t rpid;
	int fdout, fdin;
} pidpair;

pidpair *lastpid;

pidpair pids[MAXPIDS];
int npids;

unsigned long lcount;

static int unhex(unsigned char *c2)
{
	int x = *c2++ & 0x4f;
	if (x & 0x40)
		x -= 55;
	int c = x << 4;
	x = *c2 & 0x4f;
	if (x & 0x40)
		x -= 55;
	c |= x;
	return c;
}

int inhex(char *in, char *out)
{
	char *const start = out;
	while (isxdigit(*in)) {
		*out++ = unhex((unsigned char *)in);
		in += 2;
	}
	return out - start;
}

static void addenv(void *tenv, fds::db_handle& renv)
{
	assert(nenvs < MAXENVS);
	envs[nenvs].tenv = tenv;
	envs[nenvs].renv = renv;
	envs[nenvs].ntxns = 0;
	lastenv = envs+nenvs;
	nenvs++;
}

static envpair *findenv(void *tenv)
{
	int i;
	if (!lastenv || lastenv->tenv != tenv) {
		for (i=0; i<nenvs; i++)
			if (envs[i].tenv == tenv)
				break;
		assert(i < nenvs);
		lastenv = &envs[i];
	}
	return lastenv;
}

static void delenv(envpair *ep)
{
	int i = ep - envs;
	for (; i<nenvs-1; i++)
		envs[i] = envs[i+1];
	nenvs--;
	lastenv = NULL;
}

static void addtxn(void *tenv, void *ttxn, fds::txn *rtxn)
{
	envpair *const ep = findenv(tenv);
	assert(ep->ntxns < MAXTXNS);
	txnpair *const tp = ep->txns + ep->ntxns;
	tp->ttxn = ttxn;
	tp->rtxn = rtxn;
	tp->ncursors = 0;
	ep->ntxns++;
	lasttxn = tp;
}

static txnpair *findtxn(void *ttxn)
{
	int i, j;
	if (lasttxn && lasttxn->ttxn == ttxn)
		return lasttxn;
	if (lastenv) {
		for (i=0; i<lastenv->ntxns; i++) {
			if (lastenv->txns[i].ttxn == ttxn) {
				lasttxn = lastenv->txns+i;
				return lasttxn;
			}
		}
	}
	for (i=0; i<nenvs; i++) {
		if (envs+i == lastenv) continue;
		for (j=0; j<envs[i].ntxns; j++) {
			if (envs[i].txns[j].ttxn == ttxn) {
				lastenv = envs+i;
				lasttxn = envs[i].txns+j;
				return lasttxn;
			}
		}
	}
	assert(0);	/* should have found it */
}

static void deltxn(txnpair *tp)
{
	int i = tp - lastenv->txns;
	for (; i<lastenv->ntxns-1; i++)
		lastenv->txns[i] = lastenv->txns[i+1];
	lastenv->ntxns--;
	lasttxn = NULL;
}

static void addcrs(txnpair *tp, void *tcrs, fds::cursor *rcrs)
{
	const int j = tp->ncursors;
	assert(tp->ncursors < MAXCRSS);

	tp->cursors[j].tcrs = tcrs;
	tp->cursors[j].rcrs = rcrs;
	tp->ncursors++;
	lastcrs = tp->cursors + j;
}

static crspair *findcrs(void *tcrs)
{
	int i, j, k;
	envpair *ep;
	txnpair *tp;
	crspair *cp;
	if (lastcrs && lastcrs->tcrs == tcrs)
		return lastcrs;
	if (lasttxn) {
		for (k=0, cp=lasttxn->cursors; k<lasttxn->ncursors; k++, cp++) {
			if (cp->tcrs == tcrs) {
				lastcrs = cp;
				return lastcrs;
			}
		}
	}
	if (lastenv) {
		for (j=0, tp=lastenv->txns; j<lastenv->ntxns; j++, tp++){
			if (tp == lasttxn)
				continue;
			for (k=0, cp = tp->cursors; k<tp->ncursors; k++, cp++) {
				if (cp->tcrs == tcrs) {
					lastcrs = cp;
					lasttxn = tp;
					return lastcrs;
				}
			}
		}
	}
	for (i=0, ep=envs; i<nenvs; i++, ep++) {
		for (j=0, tp=ep->txns; j<ep->ntxns; j++, tp++) {
			if (tp == lasttxn)
				continue;
			for (k=0, cp = tp->cursors; k<tp->ncursors; k++, cp++) {
				if (cp->tcrs == tcrs) {
					lastcrs = cp;
					lasttxn = tp;
					lastenv = ep;
					return lastcrs;
				}
			}
		}
	}
	assert(0);	/* should have found it already */
}

static void delcrs(void *tcrs)
{
	crspair *const cp = findcrs(tcrs);
#pragma push_macro("close")
#undef close
	cp->rcrs->close();
#pragma pop_macro("close")
	for (int i = cp - lasttxn->cursors; i < lasttxn->ncursors - 1; i++)
		lasttxn->cursors[i] = lasttxn->cursors[i+1];
	lasttxn->ncursors--;
	lastcrs = NULL;
}

void child()
{
	int rc = 0;
	fds::val key, data;

	while (fgets(inbuf, sizeof(inbuf), stdin)) {
		char *ptr = inbuf;
		if (!strncmp(ptr, SCMP("exit")))
			break;

		if (!strncmp(ptr, SCMP("fds::db_create"))) {
			void *tenv = NULL;
			fds::db_handle renv;
			sscanf(ptr+SOFF("fds::db_create"), "%p", &tenv);
			E(fds::db_create(renv));
			addenv(tenv, renv);
		} else if (!strncmp(ptr, SCMP("fds::db_set_max_tables"))) {
			void *tenv = NULL;
			unsigned int maxdbs = 0;
			sscanf(ptr+SOFF("fds::db_set_max_tables"), "%p, %u", &tenv, &maxdbs);
			envpair *const ep = findenv(tenv);
			E(ep->renv.set_max_tables(maxdbs));
		} else if (!strncmp(ptr, SCMP("fds::db_set_mapsize"))) {
			void *tenv = NULL;
			fds::size_t mapsize = 0;
			sscanf(ptr+SOFF("fds::db_set_mapsize"), "%p, %"FDS_SCNy(u), &tenv, &mapsize);
			envpair *const ep = findenv(tenv);
			E(ep->renv.set_mapsize(mapsize));
		} else if (!strncmp(ptr, SCMP("fds::db_open"))) {
			void *tenv = NULL;
			int len = 0;
			unsigned int flags = 0;
			unsigned int mode = 0;
			sscanf(ptr+SOFF("fds::db_open"), "%p, %n", &tenv, &len);
			char *path = ptr+SOFF("fds::db_open")+len;
			ptr = strchr(path, ',');
			*ptr++ = '\0';
			sscanf(ptr, "%u, %o", &flags, &mode);
			envpair *const ep = findenv(tenv);
			E(ep->renv.open(path, flags, mode));
			if (!maxkey) {
				maxkey = ep->renv.get_max_keysize();
				kbuf = malloc(maxkey+2);
				dbuf = malloc(maxkey+2);
				dbufsize = maxkey;
			}
		} else if (!strncmp(ptr, SCMP("fds::db_close"))) {
			void *tenv = NULL;
			sscanf(ptr+SOFF("fds::db_close"), "%p", &tenv);
			envpair *const ep = findenv(tenv);
			ep->renv.close();
			delenv(ep);
			if (!nenvs)	/* if no other envs left, this process is done */
				break;
		} else if (!strncmp(ptr, SCMP("fds::txn_begin"))) {
			unsigned int flags = 0;
			void *tenv = NULL;
			void *ttxn = NULL;
			fds::txn_handle rtxn_h;
			sscanf(ptr+SOFF("fds::txn_begin"), "%p, %*p, %u = %p", &tenv, &flags, &ttxn);
			envpair *const ep = findenv(tenv);
			E(fds::txn_begin(ep->renv, NULL, flags, rtxn_h));
			addtxn(tenv, ttxn, rtxn_h.internal_ptr());
		} else if (!strncmp(ptr, SCMP("fds::txn_commit"))) {
			void *ttxn = NULL;
			sscanf(ptr+SOFF("fds::txn_commit"), "%p", &ttxn);
			txnpair *const tp = findtxn(ttxn);
			E(fds::txn_commit(tp->rtxn));
			deltxn(tp);
		} else if (!strncmp(ptr, SCMP("fds::txn_abort"))) {
			void *ttxn = NULL;
			sscanf(ptr+SOFF("fds::txn_abort"), "%p", &ttxn);
			txnpair *const tp = findtxn(ttxn);
			fds::txn_abort(tp->rtxn);
			deltxn(tp);
		} else if (!strncmp(ptr, SCMP("fds::table_open"))) {
			void *ttxn = NULL;
			unsigned int flags = 0;
			unsigned int tdbi = 0;
			fds::tid dbi = 0;
			sscanf(ptr+SOFF("fds::table_open"), "%p, ", &ttxn);
			char *dbname = strchr(ptr+SOFF("fds::table_open"), ',');
			dbname += 2;
			ptr = strchr(dbname, ',');
			*ptr++ = '\0';
			if (!strcmp(dbname, "(null)"))
				dbname = NULL;
			sscanf(ptr, "%u = %u", &flags, &tdbi);
			txnpair *const tp = findtxn(ttxn);
			E(fds::table_open(tp->rtxn, dbname, flags, &dbi));
		} else if (!strncmp(ptr, SCMP("fds::table_close"))) {
			void *tenv = NULL;
			unsigned int tdbi = 0;
			sscanf(ptr+SOFF("fds::table_close"), "%p, %u", &tenv, &tdbi);
			envpair *const ep = findenv(tenv);
			fds::table_close(ep->renv, tdbi);
		} else if (!strncmp(ptr, SCMP("fds::cursor_open"))) {
			void *ttxn = NULL;
			void *tcrs = NULL;
			fds::cursor *rcrs = NULL;
			unsigned int tdbi = 0;
			sscanf(ptr+SOFF("fds::cursor_open"), "%p, %u = %p", &ttxn, &tdbi, &tcrs);
			txnpair *const tp = findtxn(ttxn);
			E(fds::internal::cursor_open_raw(tp->rtxn, tdbi, &rcrs));
			addcrs(tp, tcrs, rcrs);
		} else if (!strncmp(ptr, SCMP("fds::cursor_close"))) {
			void *tcrs = NULL;
			sscanf(ptr+SOFF("fds::cursor_close"), "%p", &tcrs);
			delcrs(tcrs);
		} else if (!strncmp(ptr, SCMP("fds::cursor_put"))) {
			void *tcrs = NULL;
			unsigned int flags = 0;
			int len = 0;
			sscanf(ptr+SOFF("fds::cursor_put"), "%p, ", &tcrs);
			crspair *const cp = findcrs(tcrs);
			ptr = strchr(ptr+SOFF("fds::cursor_put"), ',');
			sscanf(ptr+1, "%"FDS_SCNy(u)",", &key.mv_size);
			if (key.mv_size) {
				ptr = strchr(ptr, '[');
				inhex(ptr+1, kbuf);
				key.mv_data = kbuf;
				ptr += key.mv_size * 2 + 2;
			}
			ptr = strchr(ptr+1, ',');
			sscanf(ptr+1, "%"FDS_SCNy(u)"%n", &data.mv_size, &len);
			if (data.mv_size > dbufsize) {
				dbuf = realloc(dbuf, data.mv_size+2);
				assert(dbuf != NULL);
				dbufsize = data.mv_size;
			}
			ptr += len+1;
			if (*ptr == '[') {
				inhex(ptr+1, dbuf);
				data.mv_data = dbuf;
				ptr += data.mv_size * 2 + 2;
			} else {
				sprintf(dbuf, "%09ld", (long)fds::txn_id(lasttxn->rtxn));
			}
			sscanf(ptr+1, "%u", &flags);
			E(cp->rcrs->put(&key, &data, flags));
		} else if (!strncmp(ptr, SCMP("fds::cursor_del"))) {
			void *tcrs = NULL;
			unsigned int flags = 0;
			sscanf(ptr+SOFF("fds::cursor_del"), "%p, %u", &tcrs, &flags);
			crspair *const cp = findcrs(tcrs);
			E(cp->rcrs->del(flags));
		} else if (!strncmp(ptr, SCMP("fds::put"))) {
			void *ttxn = NULL;
			unsigned int tdbi = 0;
			unsigned int flags = 0;
			int len = 0;
			sscanf(ptr+SOFF("fds::put"),"%p, %u, %"FDS_SCNy(u), &ttxn, &tdbi, &key.mv_size);
			txnpair *const tp = findtxn(ttxn);
			ptr = strchr(ptr+SOFF("fds::put"), '[');
			inhex(ptr+1, kbuf);
			key.mv_data = kbuf;
			ptr += key.mv_size * 2 + 2;
			sscanf(ptr+1, "%"FDS_SCNy(u)"%n", &data.mv_size, &len);
			if (data.mv_size > dbufsize) {
				dbuf = realloc(dbuf, data.mv_size+2);
				assert(dbuf != NULL);
				dbufsize = data.mv_size;
			}
			ptr += len+1;
			if (*ptr == '[') {
				inhex(ptr+1, dbuf);
				ptr += data.mv_size * 2 + 2;
			} else {
				sprintf(dbuf, "%09ld", (long)fds::txn_id(tp->rtxn));
			}
			data.mv_data = dbuf;
			sscanf(ptr+1, "%u", &flags);
			RES(static_cast<int>(fds::Error::KeyExist),fds::put(tp->rtxn, tdbi, &key, &data, flags));
		} else if (!strncmp(ptr, SCMP("fds::del"))) {
			void *ttxn = NULL;
			unsigned int tdbi = 0;
			int len = 0;
			sscanf(ptr+SOFF("fds::del"),"%p, %u, %"FDS_SCNy(u), &ttxn, &tdbi, &key.mv_size);
			txnpair *const tp = findtxn(ttxn);
			ptr = strchr(ptr+SOFF("fds::del"), '[');
			inhex(ptr+1, kbuf);
			key.mv_data = kbuf;
			ptr += key.mv_size * 2 + 2;
			sscanf(ptr+1, "%"FDS_SCNy(u)"%n", &data.mv_size, &len);
			if (data.mv_size > dbufsize) {
				dbuf = realloc(dbuf, data.mv_size+2);
				assert(dbuf != NULL);
				dbufsize = data.mv_size;
			}
			ptr += len+1;
			if (*ptr == '[') {
				inhex(ptr+1, dbuf);
			} else {
				sprintf(dbuf, "%09ld", (long)fds::txn_id(tp->rtxn));
			}
			data.mv_data = dbuf;
			RES(static_cast<int>(fds::Error::NotFound),fds::del(tp->rtxn, tdbi, &key, &data));
		}
		write(1, "\n", 1);
	}
	exit(0);
}

static pidpair *addpid(int tpid)
{
	int fdout[2], fdin[2];
	pid_t pid;
	assert(npids < MAXPIDS);
	pids[npids].tpid = tpid;
	pipe(fdout);
	pipe(fdin);
	if ((pid = fork()) == 0) {
		/* child */
		fflush(stdin);
		fflush(stdout);
		dup2(fdout[0], 0);
		dup2(fdin[1], 1);
		child();
		return 0;	/* NOTREACHED */
	} else {
		pids[npids].rpid = pid;
		pids[npids].fdout = fdout[1];
		pids[npids].fdin = fdin[0];
		lastpid = pids+npids;
		npids++;
		return lastpid;
	}
}

static pidpair *findpid(int tpid)
{
	int i;
	if (!lastpid || lastpid->tpid != tpid) {
		for (i=0; i<npids; i++)
			if (pids[i].tpid == tpid)
				break;
		if (i == npids)
			return NULL;
		lastpid = &pids[i];
	}
	return lastpid;
}

volatile pid_t killpid;

static void delpid(int tpid)
{
	pidpair *const pp = findpid(tpid);
	if (pp) {
		const pid_t kpid = pp->rpid;
		killpid = kpid;
		write(pp->fdout, "exit\n", sizeof("exit"));
		while (killpid == kpid)
			usleep(10000);
	}
}

static void reaper(int sig)
{
	(void)sig;
	int status = 0;
	const pid_t pid = waitpid(-1, &status, 0);
	if (pid > 0) {
		fprintf(stderr, "# %s %d\n", WIFEXITED(status) ? "exited" : "killed", pid);
		int i = 0;
		for (i = 0; i < npids; i++)
			if (pids[i].rpid == pid)
				break;
		assert(i < npids);
		close(pids[i].fdout);
		close(pids[i].fdin);
		for (; i < npids - 1; i++)
			pids[i] = pids[i+1];
		npids--;
		killpid = 0;
	}
}

int main(int argc,char * argv[])
{
	(void)argc;
	(void)argv;
	signal(SIGCHLD, reaper);

	while (fgets(inbuf, sizeof(inbuf), stdin)) {
		pidpair *pp = NULL;
		int tpid = 0;
		int len = 0;
		char c = 0;
		char *ptr = NULL;
		lcount++;

		if (inbuf[0] == '#' && !strncmp(inbuf+1, SCMP(" killed"))) {
			sscanf(inbuf+SOFF("killed"),"%d", &tpid);
			delpid(tpid);
			continue;
		}

		if (inbuf[0] != '>')
			continue;
		ptr = inbuf+1;
		sscanf(ptr, "%d:%n", &tpid, &len);
		pp = findpid(tpid);
		if (!pp)
			pp = addpid(tpid);	/* new process */

		ptr = inbuf+len+1;
		len = strlen(ptr);
		write(pp->fdout, ptr, len);	/* send command and wait for ack */
		read(pp->fdin, &c, 1);
	}
	while (npids)
		delpid(pids[0].tpid);
}
