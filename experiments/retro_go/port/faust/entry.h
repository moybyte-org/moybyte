// SPDX-License-Identifier: GPL-2.0-or-later
// Partly Supafaust's, Copyright Mednafen Team.
//
// The core's calls (port/faust/faust.h), at the end of its snes.cpp, whose own
// functions they are over.
#include "faust.h"

namespace MDFN_IEN_SNES_FAUST
{
static MDFNGI Info;
static EmulateSpecStruct Spec;
static Px Surface;
static int32 Widths[256];
static uint8 Pads[2][8];

const uint8* APU_RAM(void);             // port/faust/voices.h
namespace PPU_MTRENDER                  // port/faust/drawer.h
{
void MTIF_Go(void);
bool MTIF_Beside(void);
void MTIF_Picture(uint16* pic);
uint32 MTIF_Asked(void);
uint32 MTIF_Drawn(void);
void MTIF_Await(uint32 seen);
}
}
using namespace MDFN_IEN_SNES_FAUST;

#ifdef FAUST_PAGED
uint32_t faust_fetched(void) { return Pages.Misses; }

int faust_load_pages(const faust_pages_t *pages, uint32_t size)
{
 for(unsigned i = 0; i * (Pages::PIECE / Pages::SIZE) < pages->slots; i++) Pages.Slots[i] = pages->blocks[i];
 Pages.Count = pages->slots;
 Pages.Read = pages->read;
 uint8_t *const rom = NULL;
#else
int faust_load(uint8_t *rom, uint32_t size)
{
#endif
 if(!LoadReal(rom, size, &Info)) return 0;
 Spec.surface = &Surface;
 Spec.LineWidths = Widths;
 Spec.VideoFormatChanged = true;
 for(int p = 0; p < 2; p++) INPUT_Set(p, "gamepad", Pads[p]);
 return Info.fps >> 24 == 50 ? 50 : 60;
}

void faust_pad(int port, unsigned buttons)
{
 Pads[port][0] = buttons;
 Pads[port][1] = buttons >> 8;
}

int faust_frame(uint16_t *pic, int16_t *sound)
{
 PART(PART_CPU);
 if(pic) PPU_MTRENDER::MTIF_Picture(pic);
 Spec.skip = !pic;
 Spec.SoundBuf = sound;
 EmulateReal(&Spec);
 PPU_MTRENDER::MTIF_Go();
 Spec.VideoFormatChanged = false;
 return Spec.SoundBufSize;
}

uint32_t faust_asked(void) { return PPU_MTRENDER::MTIF_Asked(); }
uint32_t faust_drawn(void) { return PPU_MTRENDER::MTIF_Drawn(); }
void faust_await(uint32_t seen) { PPU_MTRENDER::MTIF_Await(seen); }
int faust_drawer(void) { return PPU_MTRENDER::MTIF_Beside(); }

uint8_t *faust_save(uint32_t *size)
{
 *size = 0;
 uint8 *mem = GetNV(size);
 return *size ? mem : NULL;
}

const uint8_t *faust_ram(int sound, uint32_t *size)
{
 *size = sound ? 65536 : sizeof(WRAM);
 return sound ? APU_RAM() : WRAM;
}

uint64_t faust_state(void)
{
 StateMem sm = { 14695981039346656037ull };
 StateAction(&sm, 0, true);
 return sm.sum;
}

namespace Mednafen
{
// The variables' bytes in the order of the walk, into the sum.
bool MDFNSS_StateAction(StateMem *sm, unsigned, bool, SFORMAT *sf, const char *, bool)
{
 for(; sf->name; sf++)
  for(uint32 r = 0; r <= sf->repcount && sf->data; r++)
  {
   const uint8 *b = (const uint8 *)sf->data + (size_t)r * sf->repstride;
   for(uint32 i = 0; i < sf->size; i++) sm->sum = (sm->sum ^ b[i]) * 1099511628211ull;
  }
 return true;
}
}
