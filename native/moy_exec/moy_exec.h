// moy_exec: code a native module writes, made ready to run: the board's TAKE
// (board.toml; native/moy_elf/README.md, Code a module makes). Taking it
// defines MOY_OS_EXEC for the native tier: moy_code_publish answers. On a P4 a
// store into published code turns it writable again (moy_umode.h, THE CODE);
// on an ESP32-S3, which has no U-mode, published code stays writable. A board
// without it answers the rows ENOTSUP.
#ifndef MOY_EXEC_H
#define MOY_EXEC_H

#include <stddef.h>
#include <stdint.h>

// [code, code+n) visible to instruction fetch: written back from the
// D-cache, dropped from both cores' I-caches under ESP-IDF's cache sync
// lock, and this core's fetch fenced. 0, or -1 when the sync failed.
int moy_exec_sync(uint32_t code, size_t n);

// Where code written at `code` runs: there on a P4, at the instruction bus's
// alias of the PSRAM on an ESP32-S3. 0 for what no code runs from.
uint32_t moy_exec_at(uint32_t code);

#ifdef CONFIG_IDF_TARGET_ESP32S3
// [code, code+n) out of the I-cache, before memory that held published code
// goes to somebody else.
void moy_exec_drop(uint32_t code, size_t n);
#endif

#endif
