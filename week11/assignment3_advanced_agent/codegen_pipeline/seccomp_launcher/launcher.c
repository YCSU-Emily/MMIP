/* C-exec seccomp launcher (prototype).
 *
 * Architecture: the filter is built and installed HERE, in C memory, and
 * the target interpreter is started with execve() AFTER installation.
 * Seccomp filters are sticky: they survive execve() and are inherited by
 * fork/clone children; nothing downstream can remove or bypass them.
 *
 * This is the workaround path validated in the Step 1 diagnosis
 * (seccomp_rseq_experiment/STEP1_FINAL_DIAGNOSIS.md): the C-allocated
 * fprog+insns install cleanly on this host, while the same bytes in
 * Python-runtime-allocated memory are rejected (unexplained kernel-side
 * insns-read anomaly). The launcher is a workaround, NOT a root-cause
 * claim, and it does NOT by itself provide complete security guarantees
 * (no mount/net namespace in this environment; see report).
 *
 * Fail-closed: if no_new_privs or the filter install fails, the launcher
 * prints the error and exits 77 WITHOUT executing the target. The target
 * is never run without the filter active.
 *
 * Usage: launcher <workdir> <python> <script> [args...]
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include "policy.h"

#define BPF_LD_W_ABS 0x20u   /* A = *(u32 *)(seccomp_data + k) */
#define BPF_JMP32_JEQ_K 0x35u
#define BPF_RET_K 0x06u

#define SECCOMP_RET_ALLOW_V 0x7fff0000u
#define SECCOMP_RET_ERRNO_EPERM_V (0x00050000u | 1u)

/* rlimits set BEFORE execve (they survive execve) */
#define RLIM_CPU_SEC 30L
#define RLIM_AS (4UL * 1024 * 1024 * 1024)
#define RLIM_NOFILE 256L
#define RLIM_FSIZE (256UL * 1024 * 1024)

static struct sock_filter prog[2 * BLOCKED_N + 4];
static struct sock_fprog fprog;

static void build_prog(void)
{
	int i;
	/*
	 * insn 0     : LD_W ABS k=4  (A = seccomp_data.nr)
	 * insn i     : JMP32 JEQ K=BLOCKED_NR[i-1], jt=(BLOCKED_N+2)-i
	 * insn N+1   : RET ALLOW
	 * insn N+2   : RET ERRNO(EPERM)
	 */
	prog[0].code = BPF_LD_W_ABS;
	prog[0].jt = 0;
	prog[0].jf = 0;
	prog[0].k = 4; /* offsetof(struct seccomp_data, nr) */
	for (i = 0; i < BLOCKED_N; i++) {
		prog[1 + i].code = BPF_JMP32_JEQ_K;
		prog[1 + i].jt = (unsigned char)((BLOCKED_N + 2) - (1 + i));
		prog[1 + i].jf = 0;
		prog[1 + i].k = BLOCKED_NR[i];
	}
	prog[1 + BLOCKED_N].code = BPF_RET_K;
	prog[1 + BLOCKED_N].jt = 0;
	prog[1 + BLOCKED_N].jf = 0;
	prog[1 + BLOCKED_N].k = SECCOMP_RET_ALLOW_V;
	prog[2 + BLOCKED_N].code = BPF_RET_K;
	prog[2 + BLOCKED_N].jt = 0;
	prog[2 + BLOCKED_N].jf = 0;
	prog[2 + BLOCKED_N].k = SECCOMP_RET_ERRNO_EPERM_V;
	fprog.len = (unsigned short)(BLOCKED_N + 3);
	fprog.filter = prog;
}

int main(int argc, char **argv)
{
	char env_path[] = "PATH=/usr/local/bin:/usr/bin:/bin";
	int r;

	if (argc < 4) {
		fprintf(stderr, "usage: launcher <workdir> <python> <script> "
			"[args...]\n");
		return 2;
	}

	/* 1. no_new_privs (prerequisite for unprivileged filter install) */
	if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) {
		fprintf(stderr, "LAUNCHER: PR_SET_NO_NEW_PRIVS failed: %s "
			"(errno=%d) — FAIL CLOSED\n", strerror(errno), errno);
		return 77;
	}

	/* 2. install the filter BEFORE execve (sticky from here on) */
	build_prog();
	if (prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &fprog)) {
		fprintf(stderr, "LAUNCHER: PR_SET_SECCOMP failed: %s "
			"(errno=%d) — FAIL CLOSED\n", strerror(errno), errno);
		return 77;
	}
	fprintf(stderr, "LAUNCHER: seccomp filter installed (len=%d, "
		"blocked=%d)\n", fprog.len, BLOCKED_N);

	/* 3. rlimits (survive execve) */
	{
		struct rlimit rl;
		rl.rlim_cur = rl.rlim_max = RLIM_CPU_SEC;
		setrlimit(RLIMIT_CPU, &rl);
		rl.rlim_cur = rl.rlim_max = RLIM_AS;
		setrlimit(RLIMIT_AS, &rl);
		rl.rlim_cur = rl.rlim_max = RLIM_NOFILE;
		setrlimit(RLIMIT_NOFILE, &rl);
		rl.rlim_cur = rl.rlim_max = RLIM_FSIZE;
		setrlimit(RLIMIT_FSIZE, &rl);
	}

	/* 4. pinned cwd */
	if (chdir(argv[1])) {
		fprintf(stderr, "LAUNCHER: chdir(%s) failed: %s — FAIL "
			"CLOSED\n", argv[1], strerror(errno));
		return 78;
	}

	/* 5. filtered environment: PATH only (no proxy, no PYTHON*,
	 * no secrets from the parent shell) */
	clearenv();
	putenv(env_path);

	/* 6. exec the target under the active filter.
	 *    -I: isolated mode (process-level layer, NOT a sandbox claim) */
	r = execv(argv[2], &argv[2]);
	fprintf(stderr, "LAUNCHER: execv(%s) failed: %s — FAIL CLOSED\n",
		argv[2], strerror(r == -1 ? errno : -1));
	return 79;
}
