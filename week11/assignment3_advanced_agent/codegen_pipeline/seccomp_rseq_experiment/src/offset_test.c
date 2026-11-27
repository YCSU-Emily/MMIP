#include <stdio.h>
#include <stddef.h>
#include <linux/filter.h>
#include <linux/seccomp.h>

int main(void)
{
	printf("sizeof(sock_fprog)=%zu\n", sizeof(struct sock_fprog));
	printf("offsetof(filter)=%zu\n", offsetof(struct sock_fprog, filter));
	printf("offsetof(len)=%zu\n", offsetof(struct sock_fprog, len));
	printf("sizeof(sock_filter)=%zu\n", sizeof(struct sock_filter));
	return 0;
}
