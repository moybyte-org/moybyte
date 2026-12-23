// SPDX-License-Identifier: GPL-2.0-or-later
// Partly Supafaust's, Copyright Mednafen Team.
//
// Which sprites each line of the SNES's picture has, found once for all lines
// after a change to the sprites' memory, in the place of a look at all 128 of
// them on every line: for the side a game reads (more than 32 sprites on a
// line, $213E; the core never says the other thing there, more than 34 tiles)
// and for the one that draws (port/faust/lines.h).
#ifndef FAUST_OBJS_H
#define FAUST_OBJS_H

static const uint8 ObjSizes[8][2][2] = {        // width and height of either size
 { {  8,  8 }, { 16, 16 } }, { {  8,  8 }, { 32, 32 } }, { {  8,  8 }, { 64, 64 } }, { { 16, 16 }, { 32, 32 } },
 { { 16, 16 }, { 64, 64 } }, { { 32, 32 }, { 64, 64 } }, { { 16, 32 }, { 32, 64 } }, { { 16, 32 }, { 32, 32 } }};

struct ObjLines
{
 enum { RANGE_OVER = 0x40, BUILDS = 3 };
 bool Known;
 unsigned Key, Built, Last;
 uint8 Count[256], Over[256];
 uint8 List[256][32];

 // A sprite on the lines from..to that it is on.
 INLINE void Add(const uint8* oam, const uint8* hi, unsigned size, unsigned i, unsigned from, unsigned to)
 {
  const uint8* const o = oam + i * 4;
  const unsigned high = hi[i >> 2] >> ((i & 3) * 2);
  const unsigned w = ObjSizes[size][high >> 1 & 1][0], h = ObjSizes[size][high >> 1 & 1][1];
  if(from == to && (uint8)(from - o[1]) >= h) return;
  const int x = (int)(o[0] | (high & 1) << 8) - (int)((high & 1) << 9);
  if(x != -256 && x <= -(int)w) return;
  for(unsigned k = from == to ? 0 : h, y = from == to ? from : o[1];; y = (y + 1) & 255)
  {
   if(Count[y] == 32) Over[y] |= RANGE_OVER;
   else List[y][Count[y]++] = i;
   if(k <= 1) break;
   k--;
  }
 }
 // The sprites of `line` with sprite `first` in front: its row of Count, Over and List.
 void Line(const uint8* oam, const uint8* hi, unsigned size, unsigned first, unsigned line)
 {
  const unsigned key = size | first << 3;
  if(line <= Last) Built = 0;   // another picture
  Last = line;
  if(Known && Key == key) return;
  // Changed on line after line: this one alone.
  const bool one = Built == BUILDS;
  const unsigned from = one ? line : 0, to = one ? line : 255;
  memset(Count + from, 0, to - from + 1);
  memset(Over + from, 0, to - from + 1);
  for(unsigned i = 0; i < 128; i++) Add(oam, hi, size, (first + i) & 127, from, to);
  Known = !one;
  Key = key;
  if(!one) Built++;
 }
 // The sprite in front, by the two registers a game sets it with.
 static INLINE unsigned First(unsigned oamaddh, unsigned oam_addr, unsigned line)
 {
  if(!(oamaddh & 0x80)) return 0;
  return ((oam_addr >> 2) + ((oam_addr & 3) == 3 ? line : 0)) & 127;
 }
};
#endif
