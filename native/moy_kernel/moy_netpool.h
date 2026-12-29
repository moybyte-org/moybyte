// THE NET'S POOL: PSRAM of its own for the small blocks the Wi-Fi driver and
// lwIP keep, and for the stack of a connection's task (moy_tasks.h, a row
// whose stack is MOY_TASK_NETPOOL).
//
// The driver makes such blocks whenever the radio starts, and a live
// connection's task lasts as long as the service that opened it. A service
// holds the radio past the app it belongs to: made while that app was up,
// they lay above its memory and parted PSRAM once it had gone, so a game that
// needs 1.3 MB in one piece was refused with 3.6 MB free.
//
// The pool is a heap of ESP-IDF's inside a block the kernel takes at its
// start, below every VM heap area. Its one capability is its own, so nothing
// draws from it by accident, and heap_caps_free, free and lwIP's own frees
// give a block back to it wherever they are called. A block it cannot take (a
// miss, moy_kernel.netpool()) comes from where it came before. Frames over
// 1 KB stay out: they are short-lived.
//
// A board takes it by its size, MOY_NETPOOL_BYTES in its mpconfigboard.h: the
// S3 consoles. A P4's radio is on its companion chip and its lwIP in internal
// SRAM, a C3 has no PSRAM, and a Zero runs no game that asks for one piece.

#ifndef MOY_NETPOOL_H
#define MOY_NETPOOL_H

#include "moy_platform.h"

#if defined(MOY_ON_BOARD) && __has_include("py/mpconfig.h")
#include "py/mpconfig.h"        // the board's MOY_NETPOOL_BYTES (mpconfigboard.h)
#endif

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#if defined(MOY_NETPOOL_BYTES) && defined(MOY_HAS_PSRAM) && CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP
#define MOY_NETPOOL 1
#define MOY_NETPOOL_CAP (1u << 9)       // MALLOC_CAP_PID7, which ESP-IDF gives no memory

// Made once, at the kernel's start.
void moy_netpool_reserve(void);
// A block of the pool, NULL (a miss) where it has no room: heap_caps_free's.
void *moy_netpool_take(size_t n, bool zero);
// The driver's allocator turned to the pool, before its first initialising.
void moy_netpool_wifi(void);
// (its bytes, those in use, their high water, the blocks it could not take);
// false: none. The high water is read at each block the driver and lwIP take.
bool moy_netpool_stats(size_t *size, size_t *used, size_t *high, uint32_t *misses);
// The kernel's frame (moy_wifi_frame): the first miss, said once in the log.
void moy_netpool_frame(void);
#endif

#endif
