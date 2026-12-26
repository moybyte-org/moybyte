// moy_usb_keep: the USB host library's blocks kept across a stop of the host
// (moy_usb_host.c, THE STOP), on a P4.
//
// ESP-IDF's library frees all it holds at an uninstall and makes it again at
// the next install: semaphores, the client's queue, the port's and each
// device's records, two dozen small blocks of internal SRAM. A host started
// again under a running cart's heap put them in the middle of what is free
// once the cart goes, for as long as it ran. So from the stop to the start a
// block the library frees is parked, and one it asks for is a parked one of
// that size where there is one: they stand where the boot put them, in the
// internal SRAM its interrupt gives semaphores in. A block nobody took by the
// next stop is freed then.
//
// The library's files call these for theirs
// (patches/p4_usb_host_blocks_kept.patch). Its DMA memory stays its own: the
// controller's in ESP-IDF's DMA reserve and in PSRAM, which no run's heap is
// beside.
#ifndef MOY_USB_KEEP_H
#define MOY_USB_KEEP_H

#include <stdbool.h>
#include <stddef.h>

// true: the library's frees are parked, what an earlier stop left parked and
// no start took freed first. false: they are frees again.
void moy_usb_keep(bool on);
// A block, zeroed, and its return. NULL is no block to give.
void *moy_usb_keep_take(size_t size);
void moy_usb_keep_give(void *p);

#endif
