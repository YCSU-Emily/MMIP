/* dump_install.so: like variant_install but dumps the exact buffer
 * bytes to stderr BEFORE the prctl call, so we can compare what the
 * process believes it sent vs what strace/kernel sees.
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <sys/prctl.h>
#include <linux/filter.h>
#include <linux/seccomp.h>

static void fill(struct sock_filter *i)
{
	i->code = BPF_RET | BPF_K; /* 0x0600 = RET K */
	i->jt = 0;
	i->jf = 0;
	i->k = 0x7fff0000;
}

static void dump(const char *tag, struct sock_fprog *f)
{
	unsigned char *b = (unsigned char *)f;
	int i;
	fprintf(stderr, "%s: fprog@%p len=%u filter=%p\n", tag, (void *)f,
		f->len, (void *)f->filter);
	for (i = 0; i < 16; i++)
		fprintf(stderr, "  fprog[%02d]=%02x\n", i, b[i]);
	if (f->filter) {
		unsigned char *ib = (unsigned char *)f->filter;
		for (i = 0; i < 8; i++)
			fprintf(stderr, "  insn[%d]=%02x\n", i, ib[i]);
	}
	fflush(stderr);
}

int v_dump_stack(void)
{
	struct sock_filter insns[1];
	struct sock_fprog f;
	int r;
	fill(insns);
	f.len = 1;
	f.filter = insns;
	dump("v_dump_stack", &f);
	if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) {
		fprintf(stderr, "nnp failed: %s\n", strerror(errno));
		return -errno;
	}
	r = prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &f);
	if (r)
		return -errno;
	return 0;
}
