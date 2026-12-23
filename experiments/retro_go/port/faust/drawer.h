// SPDX-License-Identifier: GPL-2.0-or-later
// Partly Supafaust's, Copyright Mednafen Team.
//
// Who draws the picture (ppu_mtrender.cpp includes this). The emulator logs
// every write to the picture's registers and memory, each line and each
// picture's start, and the drawer plays the log into a copy of its own, so what
// a game reads never depends on when a line is drawn.
//
// The drawer is a thread that sleeps and is woken every WAKE_LINES lines, at a
// picture's end, and when the log is full: a picture's drawing goes on beside
// the frames after it. With no thread the emulator draws where it would wake it.
//
// A word has one writer: a count is the emulator's or the drawer's, and an
// atomic load or store is all either needs of the other's.
#ifndef FAUST_DRAWER_H
#define FAUST_DRAWER_H

#ifndef __wasm__
#include <pthread.h>

// One side's sleep and the other's wake: a mutex held empty, whose unlock is
// the wake (the SDK has no condition variable, and its mutex any thread may
// give). A sleep said is woken once and always slept, so a mutex is never
// unlocked twice; what was missed is found by the look after it was said.
struct Bell
{
 pthread_mutex_t m;
 std::atomic_uint_least32_t said;
 uint32 rung;
 bool open;                     // said, and not slept
 INLINE void Ring(void)
 {
  if(said.load(std::memory_order_seq_cst) == rung) return;
  rung++;
  pthread_mutex_unlock(&m);
 }
 template<typename F> INLINE void Sleep(F more)
 {
  if(!open)
  {
   open = true;
   said.store(said.load(std::memory_order_relaxed) + 1, std::memory_order_seq_cst);
  }
  if(more()) return;
  pthread_mutex_lock(&m);
  open = false;
 }
};
static Bell Work = { PTHREAD_MUTEX_INITIALIZER }, Room = { PTHREAD_MUTEX_INITIALIZER };
#endif

static bool Beside;                             // there is a drawer
static uint16* Pictures[4];
static uint32 Asked;                            // the emulator's count
static std::atomic_uint_least32_t Drawn;        // the drawer's

static INLINE bool LogEmpty(void)
{
 return ITC.TMP_ReadPos.load(std::memory_order_seq_cst) == ITC.TMP_WritePos.load(std::memory_order_seq_cst);
}

#ifndef __wasm__
static void* DrawerThread(void*)
{
 for(;;)
 {
  while(!LogEmpty()) Drain();
  Room.Ring();
  Work.Sleep([]{ return !LogEmpty(); });
 }
 return NULL;
}
#endif

bool MTIF_Beside(void)
{
#ifndef __wasm__
 pthread_t t;
 if(Beside) return true;
 pthread_mutex_lock(&Work.m);
 pthread_mutex_lock(&Room.m);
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
 if(Beside) { Work.Ring(); return; }
#endif
 Drain();
}

// All of it is drawn.
void MTIF_Settle(void)
{
 MTIF_Go();
#ifndef __wasm__
 while(Beside && !LogEmpty()) Room.Sleep(LogEmpty);
#endif
 ITC.ReadPos = ITC.TMP_ReadPos.load(std::memory_order_acquire);
}

void MTIF_Picture(uint16* pic)
{
 Pictures[Asked & 3] = pic;
 WWQ(COMMAND_PICTURE, Asked & 3);
 Asked++;
}
uint32 MTIF_Asked(void) { return Asked; }
uint32 MTIF_Drawn(void) { return Drawn.load(std::memory_order_acquire); }
#endif
