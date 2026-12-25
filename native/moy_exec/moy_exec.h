// moy_exec: executable memory for a native module on the P4s, the board's
// TAKE (board.toml; native/moy_elf/README.md, Code a module makes). Taking
// it defines MOY_OS_EXEC for the native tier: moy_code_publish answers, and
// a store into published code turns it writable again (moy_umode.h, THE
// CODE). A board without it answers the row ENOTSUP.
#ifndef MOY_EXEC_H
#define MOY_EXEC_H

#include <stddef.h>
#include <stdint.h>

// [code, code+n) visible to instruction fetch: written back from the
// D-cache, dropped from both cores' I-caches under ESP-IDF's cache sync
// lock, and this core's fetch fenced. 0, or -1 when the sync failed.
int moy_exec_sync(uint32_t code, size_t n);

#endif
