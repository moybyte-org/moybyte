// SPDX-License-Identifier: GPL-2.0-or-later
// pages.h's fetch and its hand.
#ifdef FAUST_PAGED
#include "snes_faust/snes.h"
#include "snes_faust/cart.h"
#include "snes_faust/cart-private.h"

namespace MDFN_IEN_SNES_FAUST
{
struct Pages Pages;

// What the console sees past the cartridge's end, up to a whole bank of 32 KB,
// is what lies before it again, a power of two at a time (CART_Init's way).
void Pages::Fill(uint32 at, uint8* to, uint32 n)
{
 while(n)
 {
  uint32 from = at, some = n;
  while(from >= Size)
   for(uint32 s = Size, i = 0; ; i++)
   {
    const uint32 k = 1u << i;
    if(!(s & k)) continue;
    s += k;
    if(from >= s) continue;
    if(some > s - from) some = s - from;
    from -= k;
    break;
   }
  if(some > Size - from) some = Size - from;
  Read(from + Skip, to, some);
  at += some; to += some; n -= some;
 }
}

void Pages::Start(void)
{
 const unsigned pages = (Size + 0x7FFF) / 0x8000 * (0x8000 / SIZE);

 if(Count > pages) Count = pages;
 memset(SlotOf, 0xFF, sizeof(SlotOf));
 memset(PageIn, 0xFF, sizeof(PageIn));
 memset(Seen, 0, sizeof(Seen));
 Hand = Misses = 0;
 LastPage = ~0u;
 // Four pages lie together in a piece, and a card reads them as fast as one.
 for(unsigned s = 0; s < Count; )
 {
  unsigned n = 4 - s % 4;
  if(n > Count - s) n = Count - s;
  Fill(s * SIZE, Slot(s), n * SIZE);
  for(; n; n--, s++) SlotOf[s] = PageIn[s] = s;
 }
}

unsigned Pages::Free(void)
{
 for(;;)
 {
  const unsigned s = Hand;
  if(++Hand == Count) Hand = 0;
  if(PageIn[s] == LastPage) LastPage = ~0u;
  if(Slot(s) == CPUM.CodeBlock) continue;
  if(!Seen[s]) return s;
  Seen[s] = 0;
  for(unsigned b = PageIn[s] == NONE ? 0 : First[PageIn[s]]; b; b = CPUM.Plain[b - 1].Link) CPUM.Plain[b - 1].Read = 0;
 }
}

NO_INLINE unsigned Pages::Fetch(unsigned page)
{
 const unsigned s = Free();

 if(PageIn[s] != NONE) SlotOf[PageIn[s]] = NONE;
 PageIn[s] = NONE;
 Misses++;
 Fill(page * SIZE, Slot(s), SIZE);
 PageIn[s] = page;
 SlotOf[page] = s;
 return s;
}

NO_INLINE uint8* Pages::Find(uint32 at)
{
 unsigned s = SlotOf[at / SIZE];
 if(MDFN_UNLIKELY(s == NONE)) s = Fetch(at / SIZE);
 Seen[s] = 1;
 LastPage = at / SIZE;
 Last = Slot(s);
 return Last + at % SIZE;
}

NO_INLINE uintptr_t CPU_Misc::Hold(uint32 block)
{
 static_assert((unsigned)BLOCK == (unsigned)Pages::SIZE, "a page a block");
 PlainBlock* const b = &Plain[block];

 if(!b->Page) return 0;
 return b->Read = (uintptr_t)Pages.At((b->Page - 1) * BLOCK) - block * BLOCK;
}

}
#endif
