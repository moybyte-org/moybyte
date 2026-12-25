// SPDX-License-Identifier: GPL-2.0-or-later
//
// THE CARTRIDGE IN PAGES (a FAUST_PAGED build, the ESP32-S3's). A cartridge is
// up to 6 MB and the console's memory may have room for one, so a page of 8 KB
// of it is read from its file where the game first reads there, into a pool of
// slots. A pool as large as the cartridge has it whole: every page is read at
// the start and none is ever let go.
//
// The core reads plain memory through a pointer for each block of 8 KB of the
// console's addresses (cpu.h's Plain), and runs code from one kept beside it
// (CodeAt). So a block of the cartridge's has its page's pointer only while the
// page is held; one without takes the way of memory with a handler, the
// cartridge's own, which fetches the page and gives the pointer back. The read
// is the same but for the Doings it counts, which let no wait be passed over
// that once; the pass is exact, so the machine is the same.
//
// Letting a page go takes back the pointer of every block that shows it (a
// page's blocks are a chain from First, linked in Plain[].Link). Two things
// hold a page: a pointer given since the hand last came by (Seen; the pointers
// go first, and the page only if the game has not come back for them), and the
// code that runs. A byte of the cartridge is read as soon as At has found it:
// the next At may let its page go.
#ifndef FAUST_PAGES_H
#define FAUST_PAGES_H

struct Pages
{
 enum { SIZE = 8192, MOST = 8192 / 8, PIECE = 65536, NONE = 0xFFFF };

 uint8* Slots[MOST / (PIECE / SIZE)];   // the pool, in pieces of 64 KB
 unsigned Count;                        // of its slots
 void (*Read)(uint32 at, uint8* to, uint32 n);  // does not return where it cannot
 uint32 Size, Skip;                     // the cartridge's bytes, after a copier's
 uint16 SlotOf[MOST], PageIn[MOST];     // a page's slot, a slot's page: NONE for none
 uint16 First[MOST];                    // a page's first block, and 1
 uint8 Seen[MOST];                      // by slot
 unsigned Hand;
 uint32 LastPage;
 uint8* Last;
 uint32 Misses;

 INLINE uint8* Slot(unsigned s) const { return Slots[s / (PIECE / SIZE)] + s % (PIECE / SIZE) * SIZE; }

 // Byte `at` of the cartridge, its page held. A chip beside the console's
 // processor reads one page a byte at a time, so the last is kept until the
 // hand comes to its slot.
 INLINE uint8* At(uint32 at)
 {
  return MDFN_LIKELY(at / SIZE == LastPage) ? Last + at % SIZE : Find(at);
 }
 uint8* Find(uint32 at);

 void Start(void) MDFN_COLD;            // the first pages, as many as the pool has
 unsigned Fetch(unsigned page);         // a slot with the page, which had none
 unsigned Free(void);                   // a slot whose page is let go
 void Fill(uint32 at, uint8* to, uint32 n);
};

MDFN_HIDE extern struct Pages Pages;
#endif
