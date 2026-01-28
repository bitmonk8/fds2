/* getopt_compat.h - portable getopt for MSVC and Unix */
/*
 * Copyright 2024 FDS2 contributors.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted only as authorized by the OpenLDAP
 * Public License.
 */
#ifndef GETOPT_COMPAT_H
#define GETOPT_COMPAT_H

#ifdef _MSC_VER
/* MSVC: provide minimal getopt implementation and POSIX types */

#include <stdio.h>
#include <string.h>
#include <BaseTsd.h>
// Undefine Windows 'close' macro which conflicts with cursor_handle::close()
#ifdef close
#undef close
#endif
typedef SSIZE_T ssize_t;

static char *optarg = nullptr;
static int optind = 1;
static int opterr = 1;
static int optopt = 0;

static int getopt(int argc, char * const argv[], const char *optstring)
{
	static int optpos = 1;

	optarg = nullptr;

	if (optind >= argc)
		return -1;

	const char *const arg = argv[optind];

	if (arg[0] != '-' || arg[1] == '\0')
		return -1;

	if (arg[1] == '-' && arg[2] == '\0') {
		optind++;
		return -1;
	}

	optopt = static_cast<unsigned char>(arg[optpos]);
	const char *const opt = strchr(optstring, optopt);

	if (!opt) {
		if (opterr)
			fprintf(stderr, "%s: unknown option '-%c'\n", argv[0], optopt);
		optpos++;
		if (arg[optpos] == '\0') {
			optind++;
			optpos = 1;
		}
		return '?';
	}

	if (opt[1] == ':') {
		/* option requires argument */
		if (arg[optpos + 1] != '\0') {
			optarg = (char *)&arg[optpos + 1];
			optind++;
			optpos = 1;
		} else if (optind + 1 < argc) {
			optarg = (char *)argv[optind + 1];
			optind += 2;
			optpos = 1;
		} else {
			if (opterr)
				fprintf(stderr, "%s: option '-%c' requires an argument\n",
						argv[0], optopt);
			optpos = 1;
			optind++;
			return '?';
		}
	} else {
		optpos++;
		if (arg[optpos] == '\0') {
			optind++;
			optpos = 1;
		}
	}

	return optopt;
}

#else
/* Unix: use system getopt from unistd.h */
#include <unistd.h>
#endif

#endif /* GETOPT_COMPAT_H */
