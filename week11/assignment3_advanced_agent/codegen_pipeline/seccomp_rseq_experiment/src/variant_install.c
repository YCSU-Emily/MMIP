/* variant_install.so: install the standard 1-insn RET ALLOW filter from
 * C code *running inside* the Python process, via three allocation
 * strategies. Distinguishes process-level vs memory-level failure.
 *
 * Each variant is meant to run in a FRESH process (install is sticky).
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <linux/filter.h>
#include <linux/seccomp.h>

static int do_install(struct sock_fprog *f)
{
	if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
		return -errno;
	if (prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, f))
		return -errno;
	return 0;
}

static void fill(struct sock_filter *i)
{
	i->code = BPF_RET | BPF_K; /* comment in old build said 0x0600 — WRONG;
	                               BPF_RET|BPF_K = 0x0006 (see bpf_common.h) */
	i->jt = 0;
	i->jf = 0;
	i->k = 0x7fff0000; /* SECCOMP_RET_ALLOW */
}

/* dump8: print the 8 insns bytes exactly as C sees them, at install time.
 * Phase 2 verification instrument (spec: verify the bytes actually passed
 * to the kernel, not just the Python variable). */
static void dump8(const void *p)
{
	const unsigned char *b = (const unsigned char *)p;
	int i;
	fprintf(stderr, "INSN8:");
	for (i = 0; i < 8; i++)
		fprintf(stderr, "%02x", b[i]);
	fprintf(stderr, "\n");
	fflush(stderr);
}

int v_stack(void)
{
	struct sock_filter insns[1];
	struct sock_fprog f;
	fill(insns);
	f.len = 1;
	f.filter = insns;
	return do_install(&f);
}

int v_malloc(void)
{
	struct sock_fprog *f = malloc(sizeof(*f));
	struct sock_filter *i = malloc(sizeof(*i));
	fill(i);
	f->len = 1;
	f->filter = i;
	int r = do_install(f);
	free(f);
	free(i);
	return r;
}

int v_mmap(void)
{
	void *p = mmap(0, 4096, PROT_READ | PROT_WRITE,
		      MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	if (p == MAP_FAILED)
		return -errno;
	struct sock_filter *i = p;
	struct sock_fprog *f = (void *)(p + 256);
	fill(i);
	f->len = 1;
	f->filter = i;
	int r = do_install(f);
	munmap(p, 4096);
	return r;
}

/* variant that takes a user-provided fprog (ctypes buffer from Python) */
int v_userptr(void *fprog)
{
	return do_install((struct sock_fprog *)fprog);
}

/* diag: dump the 16 bytes at p AS SEEN BY C, then install p */
int v_diag_install(void *p)
{
	unsigned char *b = (unsigned char *)p;
	struct sock_fprog *fp = (struct sock_fprog *)p;
	int i;
	for (i = 0; i < 16; i++)
		fprintf(stderr, "%02x", b[i]);
	fprintf(stderr, "\n");
	fflush(stderr);
	dump8(fp->filter);
	return do_install((struct sock_fprog *)p);
}

/* control: EXACTLY v_stack's allocation (C stack), plus the 16-byte dump.
 * If this succeeds, the dump/shim path is innocent. */
int v_diag_stack(void)
{
	struct sock_filter insns[1];
	struct sock_fprog f;
	unsigned char *b = (unsigned char *)&f;
	int i;
	fill(insns);
	f.len = 1;
	f.filter = insns;
	for (i = 0; i < 16; i++)
		fprintf(stderr, "%02x", b[i]);
	fprintf(stderr, "\n");
	fflush(stderr);
	dump8(insns);
	return do_install(&f);
}

/* C-malloc'd buffer passed through the SAME v_diag_install path as the
 * Python buffer (same function, same dump, same do_install). Never freed:
 * filter install is sticky; the process exits right after. */
int v_diag_cbuf(void)
{
	struct sock_filter *i = malloc(sizeof(*i));
	struct sock_fprog *f = malloc(sizeof(*f));
	if (!i || !f)
		return -ENOMEM;
	fill(i);
	f->len = 1;
	f->filter = i;
	dump8(i);
	return v_diag_install((void *)f);
}

/* mixed A: fprog on C stack, insns at a USER (ctypes) address */
int v_c_fprog_u_insns(unsigned long insns)
{
	struct sock_fprog f;
	f.len = 1;
	f.filter = (struct sock_filter *)insns;
	dump8((const void *)insns);
	return do_install(&f);
}

/* mixed B: fprog BYTES read from a USER (ctypes) buffer, insns on C stack */
int v_u_fprog_c_insns(unsigned long fprog)
{
	struct sock_fprog uf;
	struct sock_filter i;
	memcpy(&uf, (const void *)fprog, sizeof uf);
	fill(&i);
	uf.filter = &i;
	dump8(&i);
	return do_install(&uf);
}
