/*
 * xmatrix.c — kernel-read diagnostic matrix (prctl PR_SET_SECCOMP)
 *
 * Each case runs in a FRESH process (argv[1] selects the case):
 *   X1: len=1,  filter=valid ptr   -> expect success (RET ALLOW)
 *   X2: len=1,  filter=0x1 (unmapped) -> expect EFAULT (proves kernel reads
 *                                        the fprog struct and filter ptr)
 *   X3: len=0,  filter=valid ptr   -> expect EINVAL (len check)
 *   X4: len=5000, filter=valid ptr -> expect EINVAL (len > BPF_MAXINSNS=4096)
 *   X5: len=1,  filter=valid, flags=0x80 (invalid) -> expect EINVAL (flags)
 *   X6: len=2,  2x RET ALLOW        -> expect success
 *
 * Prints one JSON line with the result.
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <linux/seccomp.h>
#include <linux/filter.h>
#include <sys/prctl.h>

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    char c = argv[1][0];

    /* 2 insns buffer, valid for X1/X5/X6 */
    struct sock_filter insns[2];
    for (int i = 0; i < 2; i++) {
        insns[i].code = BPF_RET | BPF_K;
        insns[i].jt = insns[i].jf = 0;
        insns[i].k = SECCOMP_RET_ALLOW;
    }

    struct sock_fprog prog;
    unsigned int flags = 0;
    switch (c) {
    case '1': prog.len = 1;  prog.filter = insns; break;
    case '2': prog.len = 1;  prog.filter = (void *)0x1; break;
    case '3': prog.len = 0;  prog.filter = insns; break;
    case '4': prog.len = 5000; prog.filter = insns; break;
    case '5': prog.len = 1;  prog.filter = insns; flags = 0x80; break;
    case '6': prog.len = 2;  prog.filter = insns; break;
    default:
        fprintf(stderr, "unknown case %c\n", c);
        return 2;
    }

    int r = prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);
    if (r != 0) {
        printf("{\"case\":\"X%c\",\"nnp\":-1,\"errno\":%d}\n", c, errno);
        return 0;
    }
    errno = 0;
    int res = prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &prog, flags, 0);
    printf("{\"case\":\"X%c\",\"result\":%d,\"errno\":%d,\"errname\":\"%s\"}\n",
           c, res, errno, strerror(errno));
    return 0;
}
