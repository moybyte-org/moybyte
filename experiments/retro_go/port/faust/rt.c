/* What C++ asks of a runtime that this core reaches: nothing is ever destroyed. */
#include <stdlib.h>
void *__dso_handle;
int __cxa_atexit(void (*f)(void *), void *a, void *d) { return 0; }
void __cxa_pure_virtual(void) { abort(); }
void _ZdlPv(void *p) { free(p); }
void _ZdlPvj(void *p, unsigned n) { free(p); }
void _ZdlPvm(void *p, unsigned long n) { free(p); }
