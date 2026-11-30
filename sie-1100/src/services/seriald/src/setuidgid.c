/*
 * setuidgid - drop privileges and exec a command.
 *
 * The appliance init script has to start the product services under
 * their own accounts: seriald as root, the management worker as the
 * "mgmt" account, the web gateway as "www". The initramfs BusyBox has
 * no usable privilege-dropping utility (its setpriv applet only knows
 * --nnp/--no-new-privs, and there is no su applet), so this small
 * helper does the job.
 *
 * Usage:
 *     setuidgid UID:GID[,GID...] PROG [ARGS...]
 *
 * The supplementary group list is given explicitly, because the
 * appliance relies on a shared "appliance" group (gid 1002) to gate
 * access to the management socket: the management worker and the web
 * gateway both need it, and they must not be able to reach each
 * other's files beyond that.
 *
 * The helper is installed into the root filesystem as a normal
 * executable (mode 0755), not setuid-root. It is started by init,
 * which already runs as root, so no extra privilege is needed to drop
 * to a lower one.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <grp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>

#define MAX_GROUPS 32

static void die(const char *what, const char *detail)
{
	fprintf(stderr, "setuidgid: %s: %s\n", what, detail);
	exit(1);
}

int main(int argc, char **argv)
{
	if (argc < 3) {
		fprintf(stderr, "usage: setuidgid UID:GID[,GID...] PROG [ARGS...]\n");
		return 2;
	}

	const char *spec = argv[1];
	const char *colon = strchr(spec, ':');
	if (!colon) {
		fprintf(stderr, "setuidgid: bad credential spec '%s'\n", spec);
		return 2;
	}

	char uid_buf[32];
	size_t uid_len = (size_t)(colon - spec);
	if (uid_len == 0 || uid_len >= sizeof(uid_buf)) {
		fprintf(stderr, "setuidgid: bad uid in '%s'\n", spec);
		return 2;
	}
	memcpy(uid_buf, spec, uid_len);
	uid_buf[uid_len] = '\0';

	uid_t uid = (uid_t)strtoul(uid_buf, NULL, 10);
	gid_t gid = (gid_t)strtoul(colon + 1, NULL, 10);

	/* Supplementary groups: the comma-separated list in the gid part.
	 * The primary gid is NOT implied here (the caller passes it
	 * explicitly), and the caller decides whether the primary gid is
	 * also in the supplementary list. */
	gid_t groups[MAX_GROUPS];
	int ngroups = 0;

	const char *g = colon + 1;
	const char *p = g;
	for (;;) {
		if (*p == ',' || *p == '\0') {
			if (p > g) {
				char tmp[32];
				size_t len = (size_t)(p - g);
				if (len >= sizeof(tmp))
					len = sizeof(tmp) - 1;
				memcpy(tmp, g, len);
				tmp[len] = '\0';
				if (ngroups >= MAX_GROUPS) {
					fprintf(stderr, "setuidgid: too many groups\n");
					return 2;
				}
				groups[ngroups++] = (gid_t)strtoul(tmp, NULL, 10);
			}
			if (*p == '\0')
				break;
			g = p + 1;
		}
		p++;
	}

	if (ngroups > 0) {
		if (setgroups((size_t)ngroups, groups) != 0)
			die("setgroups", strerror(errno));
	}

	if (setgid(gid) != 0)
		die("setgid", strerror(errno));

	if (setuid(uid) != 0)
		die("setuid", strerror(errno));

	/* Verify the drop actually took: a setuid() that silently failed
	 * to change the effective uid would leave the service running as
	 * root. */
	if (uid != 0 && (getuid() != uid || geteuid() != uid)) {
		fprintf(stderr, "setuidgid: failed to drop privileges\n");
		return 1;
	}

	execvp(argv[2], &argv[2]);
	die("exec", strerror(errno));
	return 127;
}
