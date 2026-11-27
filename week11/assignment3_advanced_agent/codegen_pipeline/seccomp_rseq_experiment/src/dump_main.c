/* standalone C main that calls the same v_dump_stack install path.
 * Compare with the Python-process .so run: identical buffer bytes,
 * different process. strace both. */
#include <stdio.h>
#include <stdlib.h>

int v_dump_stack(void);
int main(void)
{
	int r = v_dump_stack();
	fprintf(stderr, "standalone-C install rc=%d\n", r);
	return r < 0 ? 1 : 0;
}
