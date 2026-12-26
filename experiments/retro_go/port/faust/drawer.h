// SPDX-License-Identifier: GPL-2.0-or-later
// Partly Supafaust's, Copyright Mednafen Team.
//
// Who draws the picture (ppu_mtrender.cpp includes this). The emulator logs
// every write to the picture's registers and memory, each line and each
// picture's start, and the drawer plays the log into a copy of its own, so what
// a game reads never depends on when a line is drawn.
//
// The drawer is a thread that sleeps and is woken every WAKE_LINES lines, at a
// frame's end, and when the log is full: a picture's drawing goes on beside the
// frames after it, and one of them waits for it only where the log has no room
// at all, and then for some. With no thread the emulator draws where it would wake it.
//
// A word has one writer: a count is the emulator's or the drawer's, and an
// atomic load or store is all either needs of the other's.
#ifndef FAUST_DRAWER_H
#define FAUST_DRAWER_H

#include "../bell.h"
#ifndef __wasm__
static bell_t Work, Room, Pic;
#endif

static bool Beside;                             // there is a drawer
static uint16* Pictures[4];
static uint32 Asked;                            // the emulator's count
static std::atomic_uint_least32_t Drawn;        // the drawer's

static INLINE bool LogEmpty(void)
{
 return ITC.TMP_ReadPos.load(std::memory_order_seq_cst) == ITC.TMP_WritePos.load(std::memory_order_seq_cst);
}

// The drawer has done the writes before `to`.
static INLINE void LogRead(size_t to)
{
 ITC.TMP_ReadPos.store(to, std::memory_order_seq_cst);
#ifndef __wasm__
 if(Beside) bell_ring(&Room);
#endif
}

#ifndef __wasm__
static void* DrawerThread(void*)
{
 for(;;)
 {
  while(!LogEmpty()) { Drain(); bell_ring(&Pic); }
  bell_ring(&Room);
  bell_say(&Work);
  if(LogEmpty()) bell_sleep(&Work);
 }
 return NULL;
}
#endif

bool MTIF_Beside(void)
{
#ifndef __wasm__
 pthread_t t;
 if(Beside) return true;
 bell_init(&Work);
 bell_init(&Room);
 bell_init(&Pic);
 if(pthread_create(&t, NULL, DrawerThread, NULL)) return false;
 pthread_detach(t);
 Beside = true;
#endif
 return Beside;
}

// The log so far is the drawer's to draw.
void MTIF_Go(void)
{
 ITC.TMP_WritePos.store(ITC.WritePos, std::memory_order_seq_cst);
#ifndef __wasm__
 if(Beside) { bell_ring(&Work); return; }
#endif
 PART(PART_DRAW);
 Drain();
}

// There is room for the write before `next`: what the emulator last knew of the
// drawer's place is an old one, so most often there is.
void MTIF_Room(size_t next)
{
 for(;;)
 {
  ITC.ReadPos = ITC.TMP_ReadPos.load(std::memory_order_seq_cst);
  if(ITC.ReadPos != next) return;
  MTIF_Go();
#ifndef __wasm__
  if(!Beside) continue;
  bell_say(&Room);
  if((size_t)ITC.TMP_ReadPos.load(std::memory_order_seq_cst) == next) bell_sleep(&Room);
#endif
 }
}

// All of it is drawn.
void MTIF_Settle(void)
{
 MTIF_Go();
#ifndef __wasm__
 while(Beside && !LogEmpty())
 {
  bell_say(&Room);
  if(!LogEmpty()) bell_sleep(&Room);
 }
#endif
 ITC.ReadPos = ITC.TMP_ReadPos.load(std::memory_order_acquire);
}

void MTIF_Picture(uint16* pic)
{
 Pictures[Asked & 3] = pic;
 WWQ(COMMAND_PICTURE, Asked & 3);
 Asked++;
}
// The picture after the first `seen` is drawn: one asked for, or about to be.
void MTIF_Await(uint32 seen)
{
#ifndef __wasm__
 while(Beside && Drawn.load(std::memory_order_seq_cst) == seen)
 {
  bell_say(&Pic);
  if(Drawn.load(std::memory_order_seq_cst) == seen) bell_sleep(&Pic);
 }
#endif
}
uint32 MTIF_Asked(void) { return Asked; }
uint32 MTIF_Drawn(void) { return Drawn.load(std::memory_order_acquire); }
#endif
