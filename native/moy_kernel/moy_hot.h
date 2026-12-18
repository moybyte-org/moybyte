// moy_hot: the frame's hot code, packed at the head of the S3's flash text
// and served from PSRAM (moy_hot.c has the design, #77).

#ifndef MOY_HOT_H
#define MOY_HOT_H

// The packed pages of the hot text and read-only data copied into one PSRAM
// block of the ledger's KERNEL row and the MMU pointed at the copy, before
// the heap is cut. A board takes it with MOY_HOT_PSRAM in its
// mpconfigboard.h; an image without it resolves to no call.
void moy_hot_boot(void);

#endif
