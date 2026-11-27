/* diag_stack.so: fill a caller-provided buffer with a canonical
 * fprog+insns layout built on the C stack:
 *   [0..15]  struct sock_fprog {len=1, filter=&insns (offset 16)}
 *   [16..23] 1 x sock_filter RET K ALLOW
 * Returns 0 on success.
 */
#include <string.h>
#include <stdint.h>
#include <linux/filter.h>
#include <linux/seccomp.h>

int diag_fill(void *dst)
{
	struct {
		struct sock_fprog f;
		struct sock_filter i;
	} b;

	b.i.code = BPF_RET | BPF_K;
	b.i.jt = 0;
	b.i.jf = 0;
	b.i.k = SECCOMP_RET_ALLOW;
	b.f.len = 1;
	b.f.filter = &b.i; /* absolute addr of b.i; caller interprets */

	memcpy(dst, &b.f, sizeof(b.f));
	memcpy((char *)dst + 16, &b.i, sizeof(b.i));
	return 0;
}
