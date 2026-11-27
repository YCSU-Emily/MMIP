/* c_p1b.c: C equivalent of p1b.py — setsockopt SO_ATTACH_FILTER with a
 * 1-insn RET ALLOW classic BPF program. Run under strace for the kernel
 * view of the insns bytes. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <linux/filter.h>
#include <linux/netfilter.h>

int main(void)
{
	struct sock_filter insns[1];
	struct sock_fprog prog;
	int s, r;

	insns[0].code = BPF_RET | BPF_K;
	insns[0].jt = 0;
	insns[0].jf = 0;
	insns[0].k = 0x7fff0000;
	prog.len = 1;
	prog.filter = insns;

	s = socket(AF_INET, SOCK_DGRAM, 0);
	r = setsockopt(s, SOL_SOCKET, SO_ATTACH_FILTER, &prog, sizeof(prog));
	printf("C setsockopt ret=%d errno=%d errname=%s\n", r, errno,
	       strerror(errno));
	printf("C insns code=%04x k=%08x\n", insns[0].code, insns[0].k);
	close(s);
	return r < 0 ? 1 : 0;
}
