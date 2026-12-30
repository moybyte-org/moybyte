// moy_hot: the frame's hot code, packed at the head of the S3's flash text
// and served from PSRAM (moy_hot.c has the design, #77).

#ifndef MOY_HOT_H
#define MOY_HOT_H

#include <stdint.h>

#define MOY_HOT_PAGE 0x10000u           // the MMU's, 64 KB
#define MOY_HOT_LEAST 0x2000u           // what a region's last page holds at least to be worth one of PSRAM

// How many pages of a packed region, from the one `lo` is in, are served from PSRAM: all it touches, but the last
// where it holds less than MOY_HOT_LEAST. That one stays in flash like everything after it, and each S3 build says
// what the last page holds and where it is read (tools/hot_code.py, which reads the two numbers here).
static inline uint32_t moy_hot_pages(uint32_t lo, uint32_t hi) {
    uint32_t n = (hi + MOY_HOT_PAGE - 1) / MOY_HOT_PAGE - lo / MOY_HOT_PAGE;
    return n > 1 && (hi - 1) % MOY_HOT_PAGE + 1 < MOY_HOT_LEAST ? n - 1 : n;
}

// The packed pages of the hot text and read-only data copied into one PSRAM
// block of the ledger's KERNEL row and the MMU pointed at the copy, before
// the heap is cut. A board takes it with MOY_HOT_PSRAM in its
// mpconfigboard.h; an image without it resolves to no call.
void moy_hot_boot(void);

#endif
