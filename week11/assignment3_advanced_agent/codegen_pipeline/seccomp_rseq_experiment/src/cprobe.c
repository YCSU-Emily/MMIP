/*
 * cprobe.c — controlled seccomp install probe (groups A/B/C)
 *
 * Usage: cprobe <A|B|C>
 *   A: no rseq, install RET-ALLOW filter
 *   B: rseq register, install RET-ALLOW filter
 *   C: rseq register, rseq unregister, install RET-ALLOW filter
 *
 * Every run prints a single structured record (JSON) to stdout and exits 0.
 * Filter is ALWAYS: 1 instruction, RET K ALLOW (identical bytes in all groups).
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <linux/rseq.h>
#include <linux/seccomp.h>
#include <linux/filter.h>
#include <sys/prctl.h>

#define RSEQ_MAGIC 0x52534543u

struct rseq __attribute__((aligned(8))) rseq_area;

static int seccomp_state(void) {
    /* parse "Seccomp:" and "Seccomp_filters:" from /proc/self/status */
    FILE *f = fopen("/proc/self/status", "r");
    if (!f) return -1;
    char line[256];
    int mode = -1, nfilters = -1;
    while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, "Seccomp:\t", 9))
            mode = atoi(line + 9);
        else if (!strncmp(line, "Seccomp_filters:", 16))
            nfilters = atoi(line + 16);
    }
    fclose(f);
    return (nfilters << 8) | mode;
}

static void emit(const char *group, int rseq_r, int rseq_errno,
                 int nnp_r, int install_r, int install_errno) {
    int st = seccomp_state();
    printf("{\"group\":\"%s\",\"pid\":%d,\"tid\":%d,"
           "\"rseq_result\":%d,\"rseq_errno\":%d,"
           "\"no_new_privs_result\":%d,"
           "\"install_result\":%d,\"install_errno\":%d,"
           "\"install_errname\":\"%s\","
           "\"seccomp_mode_after\":%d,\"seccomp_filters_after\":%d}\n",
           group, (int)getpid(), (int)gettid(),
           rseq_r, rseq_errno, nnp_r,
           install_r, install_errno, strerror(install_errno),
           st & 0xff, (st >> 8) & 0xff);
    fflush(stdout);
}

int main(int argc, char **argv) {
    if (argc < 2 || (argv[1][0] != 'A' && argv[1][0] != 'B' && argv[1][0] != 'C')) {
        fprintf(stderr, "usage: cprobe <A|B|C>\n");
        return 2;
    }
    char group = argv[1][0];

    int rseq_r = -1000, rseq_errno = -1;

    if (group == 'B' || group == 'C') {
        errno = 0;
        rseq_r = (int)syscall(SYS_rseq, &rseq_area, sizeof(rseq_area),
                              0, RSEQ_MAGIC);
        rseq_errno = errno;
    }
    if (group == 'C') {
        errno = 0;
        syscall(SYS_rseq, NULL, 0, 0, RSEQ_MAGIC); /* unregister */
    }

    int nnp_r = prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);

    struct sock_filter f[1];
    f[0].code = BPF_RET | BPF_K;
    f[0].jt = 0; f[0].jf = 0;
    f[0].k = SECCOMP_RET_ALLOW;
    struct sock_fprog prog = { .len = 1, .filter = f };

    int install_r = prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &prog, 0, 0);
    int install_errno = errno;

    char gname[2] = { group, 0 };
    emit(gname, rseq_r, rseq_errno, nnp_r, install_r, install_errno);
    return 0;
}
