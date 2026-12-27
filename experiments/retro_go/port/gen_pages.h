// SPDX-License-Identifier: AGPL-3.0-or-later
//
// THE CARTRIDGE IN PAGES. A cartridge is up to 5 MB, and the console may have
// room for a part of it (moy_rg_opened_kib): then a page of GEN_PAGE bytes is
// read from its file where the game first reads there, into a pool of slots.
//
// The CPUs read it through the pointers of gen_bus.h's blocks, a page each, so
// a page that is held costs nothing. A block without its pointer comes here,
// and so does the core's own bus, which the video chip's DMA reads through.
// Letting a page go takes its blocks' pointers back first, and the page only
// at the hand's next turn, if nothing came for it since. The page whose code
// the 68000 runs is kept. A pointer given is good until the next page is asked
// for.
//
// READING AHEAD. The page after one that was missing is likely next, a DMA's
// source and a song's samples above all: a thread of its own reads it, while
// the game goes on. The emulator's thread alone gives a slot away or takes one.
#ifndef GEN_PAGES_H
#define GEN_PAGES_H

#include <stdint.h>

#include "clownmdemu.h"

#define GEN_PAGE_BITS 13
#define GEN_PAGE (1u << GEN_PAGE_BITS)

extern int gen_paged;                   // the cartridge is one in pages

// Page `page`'s words, read first where it is not held.
const cc_u16l *gen_page(uint32_t page);
// The 68000 runs code of `page`, which is held.
void gen_page_code(uint32_t page);
// Its blocks' pointers are taken back (gen_m68k.c).
void gen_bus_unmap(uint32_t page);

// Up to `slots` pages of a cartridge of `bytes` bytes held at a time, two of
// them at least; 0 where there is no memory for `least`. `read` puts the bytes
// of a file from one on somewhere as the cartridge's words, and answers 0
// where the file fails; `must` does not return then.
typedef struct {
    int (*read)(uint32_t at, cc_u16l *to, uint32_t bytes);
    void (*must)(uint32_t at, cc_u16l *to, uint32_t bytes);
} gen_pages_file_t;
int gen_pages_open(const gen_pages_file_t *file, uint32_t bytes, uint32_t slots, uint32_t least);

// Since the last call: the pages read while the game waited, those the thread
// read, the longest wait in us and all of them.
typedef struct {
    uint32_t missed, ahead, longest, waited;
} gen_pages_said_t;
gen_pages_said_t gen_pages_said(void);

#endif
