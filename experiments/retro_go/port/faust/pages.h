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
// page is held; one without takes the way of memory with a handler, which
// fetches the page, and the read is then made as if it had always been there:
// the same cycles, the same bus, no Doings.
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
 uint32 Misses;

 INLINE uint8* Slot(unsigned s) const { return Slots[s / (PIECE / SIZE)] + s % (PIECE / SIZE) * SIZE; }

 // Byte `at` of the cartridge, its page held.
 INLINE uint8* At(uint32 at)
 {
  unsigned s = SlotOf[at / SIZE];
  if(MDFN_UNLIKELY(s == NONE)) s = Fetch(at / SIZE);
  Seen[s] = 1;
  return Slot(s) + at % SIZE;
 }

 void Start(void) MDFN_COLD;            // the first pages, as many as the pool has
 unsigned Fetch(unsigned page);         // a slot with the page, which had none
 unsigned Free(void);                   // a slot whose page is let go
 void Fill(uint32 at, uint8* to, uint32 n);
};

MDFN_HIDE extern struct Pages Pages;
#endif
