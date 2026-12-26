// SPDX-License-Identifier: GPL-2.0-or-later
// Partly Supafaust's, Copyright Mednafen Team.
//
// The SNES's picture a line at a time, on the state Supafaust's renderer keeps
// (ppu_mtrender.cpp, which includes this): the same dots as the core's own way,
// a tile's row and then four dots at a time.
//
// Each background's line is worked out once, as the colours of its dots, a
// byte each and 0 where it has none: a strip for the tiles of either priority,
// and one for each priority the line's sprites have. A screen (the main one,
// and the one colour math adds) is the strips it shows laid over one another,
// the lowest first, a word of four dots at a time; beside it goes whether
// colour math takes each dot.
//
// What it leaves to the core's own way: modes 5 and 6 and the half dots (512
// dots a line), and colours that are not the palette's.
#ifndef FAUST_LINES_H
#define FAUST_LINES_H

enum { WORDS = 64, OBJ = 4 };
// A line's dots, with room for the tiles that stick out at either end.
struct Strip { uint32 w[2 + WORDS + 6]; uint8* dots() { return (uint8*)(w + 2); } };
static constexpr uint32 ONES = 0x01010101u, LOW7 = 0x7f7f7f7fu;

// n words of v, n a multiple of 4: the compiler would make a call of it, or a
// loop over its bytes.
static INLINE void Fill(uint32* p, const uint32 v, unsigned n)
{
 for(uint32* const end = p + n; p != end; p += 4)
 {
  p[0] = v; p[1] = v; p[2] = v; p[3] = v;
  __asm__("" : : : "memory");
 }
}
static INLINE void Copy(uint32* p, const uint32* from, unsigned n)
{
 for(uint32* const end = p + n; p != end; p += 4, from += 4)
 {
  const uint32 a = from[0], b = from[1], c = from[2], d = from[3];
  p[0] = a; p[1] = b; p[2] = c; p[3] = d;
  __asm__("" : : : "memory");
 }
}

// A byte of a tile's row as eight bytes of a bit each, the leftmost first, and
// the same mirrored.
static uint32 Spread[2][256][2];
static uint16 Shade[3][32];     // a colour's five bits at this brightness, in place
static uint16 Colors[256];      // the palette so
static uint32 Parts[256];       // and its three parts apart
static int ShadeOf = -1;
static ObjLines Objs;
static uint32 TilesTold = 1;    // the writes to the VRAM (Kept)

// A colour's three parts apart, a bit's room over each.
enum : uint32 { APART = 0x03e07c1f, ROOM = 0x04008020 };
static INLINE uint32 Apart(uint32 c) { return (c | c << 16) & APART; }

// Colours that colour math has made, worked out when they are first asked for.
// `With`: the palette's with the fixed one, halved or not, each under the turn
// it was made in: another palette, fixed colour or kind of math is a new turn.
// `Pairs`: one of the palette with another, under the two, in a place of
// their sum's; all go with the palette.
static uint32 With[2][256];
static uint32 WithWhat;
static unsigned WithNow = 1;
enum { PAIRS = 256 * 5 };
static uint32 Pairs[PAIRS];
static unsigned PairsWhat;
static bool PairsOld;
static void WithNew(void)
{
 if(++WithNow == 0x10000) { memset(With, 0, sizeof With); WithNow = 1; }
}

static INLINE void LinesColor(unsigned i)
{
 WithNew();
 PairsOld = true;
 const uint32 c = CGRAM[i];
 Parts[i] = Apart(c);
 if(ShadeOf >= 0) Colors[i] = Shade[0][c & 31] | Shade[1][c >> 5 & 31] | Shade[2][c >> 10 & 31];
}

// The start, and a state that did not come by the log: the palette and the
// sprites are no longer those that were written here.
static void LinesForget(void)
{
 for(unsigned b = 0; b < 256; b++)
  for(unsigned i = 0; i < 8; i++)
   if(b >> (7 - i) & 1)
   {
    Spread[0][b][i >> 2] |= 1u << (i & 3) * 8;
    Spread[1][b][(7 - i) >> 2] |= 1u << ((7 - i) & 3) * 8;
   }
 ShadeOf = -1;
 Objs.Known = false;
 TilesTold++;
}

static void SetShade(void)
{
 ShadeOf = INIDisp & 0xF;
 const unsigned mul = (ShadeOf * 128 + 15) / 30;
 for(unsigned c = 0; c < 32; c++)
 {
  const bool full = ShadeOf == 15;
  Shade[0][c] = (full ? c : c * mul >> 6) << 11;
  Shade[1][c] = (full ? c << 1 | c >> 4 : c * mul >> 5) << 5;
  Shade[2][c] = full ? c : c * mul >> 6;
 }
 for(unsigned i = 0; i < 256; i++) LinesColor(i);
}

// 0xff in each byte of v that is not 0.
static INLINE uint32 Filled(uint32 v)
{
 const uint32 top = (((v & LOW7) + LOW7) | v) & ~LOW7;
 return (top - (top >> 7)) | top;
}

// -- the sprites --------------------------------------------------------------
//
// Worked out where the core fetches them, at the end of the line before.
static Strip ObjDots, ObjPrios;
static unsigned ObjUsed;        // a bit for each priority there is

static INLINE void PutObj(uint32* c, uint32* p, uint32 v, uint32 base, uint32 prio)
{
 const uint32 m = Filled(v);
 *c = (*c & ~m) | v | (base & m);
 *p = (*p & ~m) | (prio & m);
}

static void LinesFetchObjs(unsigned line)
{
 ObjUsed = 0;
 if(INIDisp & 0x80) return;
 Objs.Line(OAM, OAMHI, OBSEL >> 5, ObjLines::First(OAMADDH, OAM_Addr, line), line);
 unsigned tiles = 0;
 for(int n = Objs.Count[line] - 1; n >= 0; n--)
 {
  const unsigned i = Objs.List[line][n];
  const uint8* const o = &OAM[i * 4];
  const unsigned high = OAMHI[i >> 2] >> ((i & 3) * 2);
  const unsigned w = ObjSizes[OBSEL >> 5][high >> 1 & 1][0], h = ObjSizes[OBSEL >> 5][high >> 1 & 1][1];
  const int x = (int)(o[0] | (high & 1) << 8) - (int)((high & 1) << 9);
  if(x == -256) { tiles += w / 8; if(tiles >= 34) return; continue; }
  unsigned row = (uint8)(line - o[1]);
  if(o[3] & 0x80) row ^= (h - 1) & ~w;          // a tall one turns each half over
  const bool flip = o[3] & 0x40;
  const uint32 (* const sp)[2] = Spread[flip];
  unsigned page = (OBSEL & 7) << 13;
  if(o[3] & 1) page += ((OBSEL & 0x18) + 8) << 9;
  page = (page & 0x7000) + ((o[2] + (row >> 3 << 4)) & 0xF0) * 16 + (row & 7);
  const uint32 base = (0x80 + ((o[3] & 0xE) << 3)) * ONES, prio = (o[3] >> 4 & 3) * ONES;
  for(int col = 0; col < (int)w; col += 8)
  {
   const int at = x + col;
   if(at <= -8 || at >= 256) continue;
   if(tiles++ == 34) return;
   const uint16* const t = &VRAM[page + ((o[2] + ((flip ? (int)w - 1 - col : col) >> 3)) & 15) * 16];
   const unsigned p1 = t[0], p2 = t[8];
   if(!(p1 | p2)) continue;
   if(!ObjUsed) Fill(ObjDots.w, 0, sizeof ObjDots / 4);
   ObjUsed |= 1u << (prio & 3);
   const uint32 l = sp[p1 & 255][0] | sp[p1 >> 8][0] << 1 | sp[p2 & 255][0] << 2 | sp[p2 >> 8][0] << 3;
   const uint32 r = sp[p1 & 255][1] | sp[p1 >> 8][1] << 1 | sp[p2 & 255][1] << 2 | sp[p2 >> 8][1] << 3;
   uint32 *c = ObjDots.w + 2 + (at >> 2), *p = ObjPrios.w + 2 + (at >> 2);
   const unsigned s = (at & 3) * 8;
   PutObj(c, p, l << s, base, prio);
   if(s)
   {
    PutObj(c + 1, p + 1, l >> (32 - s) | r << s, base, prio);
    PutObj(c + 2, p + 2, r >> (32 - s), base, prio);
   }
   else PutObj(c + 1, p + 1, r, base, prio);
  }
 }
}

// The same as the core's own way wants them.
static void LinesObjsToCore(void)
{
 const uint32 math = CGADSUB >> 4 & 1, sub = SSEnable & 0x10 ? 0xF000 : 0, main = MSEnable & 0x10 ? 0xF0 : 0;
 memset(PPU.objbuf + 8, 0, sizeof(PPU.objbuf[0]) * 256);
 for(unsigned x = 0; x < 256 && ObjUsed; x++)
 {
  const unsigned c = ObjDots.dots()[x];
  if(c) PPU.objbuf[8 + x] = CGRAM[c] << 16 | ((ObjPrios.dots()[x] + 1) * 0x3030 & (sub | main)) | 2 | (c >> 6 & math);
 }
 ObjUsed = 0;
}

// -- the backgrounds ------------------------------------------------------------
//
// The map's word for a dot of a background.
static INLINE unsigned MapAt(unsigned sc, unsigned bits, unsigned x, unsigned y)
{
 x >>= bits; y >>= bits;
 unsigned adr = ((sc & 0xFC) << 8) + ((y & 31) << 5) + (x & 31);
 if((x & 32) && (sc & 1)) adr += 0x400;
 if((y & 32) && (sc & 2)) adr += sc & 1 ? 0x800 : 0x400;
 return VRAM[adr & 0x7FFF];
}

// A tile's row of eight dots, the bits of its planes at p, as four each in two
// words: each dot with the palette `pal`. False: it has none.
template<unsigned depth>
static INLINE bool Row(const uint16* p, const uint32 (* const sp)[2], const unsigned pal, uint32& left, uint32& right)
{
 const unsigned p1 = p[0], p2 = depth > 2 ? p[8] : 0, p3 = depth == 8 ? p[16] : 0, p4 = depth == 8 ? p[24] : 0;
 const unsigned any = p1 | p2 | p3 | p4;
 if(!any) return false;
 // An ESP32-S3 adds twice, four or eight times a register at once.
 auto four = [&](unsigned a, unsigned b, uint32& l, uint32& r) __attribute__((always_inline))
 {
  const uint32 *const s0 = sp[a & 255], *const s1 = sp[a >> 8];
  l = s1[0] * 2 + s0[0];
  r = s1[1] * 2 + s0[1];
  if(depth == 2) return;
  const uint32 *const s2 = sp[b & 255], *const s3 = sp[b >> 8];
  l = s2[0] * 4 + l;
  r = s2[1] * 4 + r;
  l = s3[0] * 8 + l;
  r = s3[1] * 8 + r;
 };
 uint32 l, r;
 four(p1, p2, l, r);
 if(depth == 8)
 {
  uint32 hl, hr;
  four(p3, p4, hl, hr);
  l |= hl << 4;
  r |= hr << 4;
 }
 else if(pal)
 {
  const uint32* const is = sp[(any | any >> 8) & 255];
  l += is[0] * pal;
  r += is[1] * pal;
 }
 left = l;
 right = r;
 return true;
}

// Those into the strip at w, `shift` bits on.
static INLINE void PutRow(uint32* const w, uint32 l, uint32 r, const unsigned shift)
{
 if(!shift) { w[0] = l; w[1] = r; return; }
#ifdef __XTENSA__
 uint32 a, b, c;
 __asm__("ssl %5\n src %0, %3, %6\n src %1, %4, %3\n src %2, %6, %4"
         : "=&a"(a), "=&a"(b), "=&a"(c) : "a"(l), "a"(r), "a"(shift), "a"(0));
 w[0] |= a; w[1] = b; w[2] = c;
#else
 w[0] |= l << shift;
 w[1] = l >> (32 - shift) | r << shift;
 w[2] = r >> (32 - shift);
#endif
}

// Where the dots of a tile of the map are: its first row's word, and what turns
// a line's row over.
static INLINE unsigned TileAt(unsigned tile, unsigned bits, unsigned depth, unsigned chars, unsigned x, unsigned y)
{
 unsigned num = tile;
 if(bits == 4)
 {
  if(!(x & 8) != !(tile & 0x4000)) num += 1;
  if(!(y & 8) != !(tile & 0x8000)) num += 16;
 }
 return (chars + (num & 0x3FF) * depth * 4) & 0x7FFF;
}
static INLINE unsigned TilePal(unsigned tile, unsigned depth, unsigned first)
{
 return depth == 2 ? first + ((tile & 0x1C00) >> 8) : depth == 4 ? (tile & 0x1C00) >> 6 : 0;
}

// The tiles eight lines of a background are made of, but for the empty ones:
// kept for as long as the lines are, and nothing is written to the VRAM. Those
// of the one priority are from the start on, the other's from the end back.
struct Cell { const uint32 (*spread)[2]; uint16 row; uint8 at, pal; };  // row: its first, or of a tile upside down its last
struct Cells { uint32 what, where, told; unsigned count[2]; Cell cell[34]; };
static Cells Kept[4];

static NO_INLINE void FindCells(Cells* const k, unsigned sc, unsigned bits, unsigned chars, unsigned depth, unsigned first, unsigned x, unsigned y)
{
 // the map's row
 unsigned map = ((sc & 0xFC) << 8) + ((y >> bits & 31) << 5);
 if((y >> bits & 32) && (sc & 2)) map += sc & 1 ? 0x800 : 0x400;
 const unsigned wide = sc & 1 ? 0x400 : 0;
 Cell *low = k->cell, *high = k->cell + 34;
 for(unsigned col = 0; col < 33; col++, x += 8)
 {
  const unsigned tile = VRAM[(map + (x >> bits & 31) + (x >> bits & 32 ? wide : 0)) & 0x7FFF];
  const unsigned from = TileAt(tile, bits, depth, chars, x, y);
  const uint32* p = (const uint32*)&VRAM[from];
  const uint32* const end = p + depth * 2;
  while(p != end && !*p) p++;
  if(p == end) continue;
  Cell* const c = tile & 0x2000 ? --high : low++;
  *c = { Spread[tile >> 14 & 1], (uint16)(from | (tile & 0x8000 ? 7 : 0)), (uint8)(2 * col), (uint8)TilePal(tile, depth, first) };
 }
 k->count[0] = low - k->cell;
 k->count[1] = k->cell + 34 - high;
}

template<unsigned depth>
static NO_INLINE void PutCells(const Cell* c, unsigned count, const int step, const uint16* const tiles, const unsigned y, uint32* const w, const unsigned shift)
{
 // from the left on: a row's last word is its neighbour's first
 for(; count; count--, c += step)
 {
  uint32 l, r;
  if(Row<depth>(tiles + (c->row ^ y), c->spread, c->pal, l, r)) PutRow(w + c->at, l, r, shift);
 }
}

// A background's line into a strip for each priority; a bit for each there is.
static unsigned DrawTiles(unsigned n, unsigned depth, bool offs, Strip strips[2])
{
 const unsigned bits = BGMode & (0x10 << n) ? 4 : 3, sc = BGSC[n];
 const unsigned chars = (BGNBA[n >> 1] >> ((n & 1) * 4) & 0xF) << 12;
 const unsigned line = scanline - (Mosaic >> n & 1 ? MosaicYOffset : 0);
 unsigned x = BGHOFS[n], y = line + BGVOFS[n];
 // the first dot's word, and the bits the tiles are off a word's edge
 unsigned at = 2 - ((x & 7) + 3) / 4;
 const unsigned shift = (0 - x & 3) * 8, count = x & 7 ? 33 : 32;
 const unsigned first = (BGMode & 7) == 0 ? 32 * n : 0;
 if(!offs)
 {
  Cells* const k = &Kept[n];
  const uint32 what = sc | bits << 8 | depth << 12 | chars << 4 | first << 20, where = (x >> 3 & 127) | (y >> 3 & 127) << 8;
  if(k->told != TilesTold || k->what != what || k->where != where)
  {
   FindCells(k, sc, bits, chars, depth, first, x, y);
   k->what = what; k->where = where; k->told = TilesTold;
  }
  unsigned used = 0;
  for(unsigned prio = 0; prio < 2; prio++)
  {
   if(!k->count[prio]) continue;
   const Cell* const from = &k->cell[prio * 33];
   const int step = prio ? -1 : 1;
   uint32* const w = strips[prio].w;
   Fill(w, 0, sizeof(Strip) / 4);
   if(depth == 2) PutCells<2>(from, k->count[prio], step, VRAM, y & 7, w + at, shift);
   else if(depth == 4) PutCells<4>(from, k->count[prio], step, VRAM, y & 7, w + at, shift);
   else PutCells<8>(from, k->count[prio], step, VRAM, y & 7, w + at, shift);
   used |= 1u << prio;
  }
  return used;
 }
 // The modes where a column has an offset of its own, by the words of
 // background 3's map.
 unsigned used = 0;
 for(unsigned c = 0; c < count; c++, x += 8, at += 2)
 {
  if(c)
  {
   const unsigned b3 = BGMode & 0x40 ? 4 : 3, ox = BGHOFS[2] + (c - 1) * 8, oy = BGVOFS[2];
   const unsigned o = MapAt(BGSC[2], b3, ox, oy);
   unsigned h = o, v;
   if((BGMode & 7) == 4) { v = o & 0x8000 ? o : 0; h = o & 0x8000 ? 0 : o; }
   else v = MapAt(BGSC[2], b3, ox, oy + 8);
   x = (h & (0x2000 << n) ? h : BGHOFS[n]) + c * 8;
   y = line + (v & (0x2000 << n) ? v : BGVOFS[n]);
  }
  const unsigned tile = MapAt(sc, bits, x, y), pal = TilePal(tile, depth, first);
  const uint16* const p = &VRAM[TileAt(tile, bits, depth, chars, x, y) + (tile & 0x8000 ? 7 - (y & 7) : y & 7)];
  const uint32 (* const sp)[2] = Spread[tile >> 14 & 1];
  uint32 l, r;
  if(!(depth == 2 ? Row<2>(p, sp, pal, l, r) : depth == 4 ? Row<4>(p, sp, pal, l, r) : Row<8>(p, sp, 0, l, r))) continue;
  const unsigned prio = tile >> 13 & 1;
  if(!(used >> prio & 1)) { used |= 1u << prio; Fill(strips[prio].w, 0, sizeof(Strip) / 4); }
  PutRow(strips[prio].w + at, l, r, shift);
 }
 return used;
}

// Mode 7: one tile map turned and scaled. `ext`: its colours' top bit is the
// second background's priority.
static INLINE int M7Origin(int offset, int center)
{
 const int v = offset - center;
 return v & 0x2000 ? v | ~0x3FF : v & 0x3FF;
}
static void DrawMode7(bool ext, Strip bg1[2], Strip bg2[2])
{
 const int line = (scanline - (Mosaic & 1 ? MosaicYOffset : 0)) ^ (M7SEL & 2 ? 0xFF : 0);
 const int ox = M7Origin(M7HOFS, M7Center[0]), oy = M7Origin(M7VOFS, M7Center[1]);
 int dx = M7Matrix[0], dy = M7Matrix[2];
 int px = ((dx * ox) & ~63) + ((M7Matrix[1] * line) & ~63) + ((M7Matrix[1] * oy) & ~63) + M7Center[0] * 256;
 int py = ((dy * ox) & ~63) + ((M7Matrix[3] * line) & ~63) + ((M7Matrix[3] * oy) & ~63) + M7Center[1] * 256;
 if(M7SEL & 1) { px += 255 * dx; py += 255 * dy; dx = -dx; dy = -dy; }
 uint8 *d = bg1[0].dots(), *d0 = bg2[0].dots(), *d1 = bg2[1].dots();
 for(unsigned i = 0; i < 256; i++, px += dx, py += dy)
 {
  const unsigned mx = px >> 8, my = py >> 8;
  unsigned tile = 0, v = 0;
  const bool out = (M7SEL & 0x80) && ((mx | my) & ~0x3FF);
  if(!out) tile = VRAM[(my & 0x3F8) << 4 | (mx & 0x3F8) >> 3] & 0xFF;
  if(!out || (M7SEL & 0x40)) v = VRAM[tile << 6 | (my & 7) << 3 | (mx & 7)] >> 8;
  d[i] = v;
  if(ext) { d0[i] = v & 0x80 ? 0 : v; d1[i] = v & 0x80 ? v & 0x7F : 0; }
 }
}

// -- the windows ----------------------------------------------------------------
//
// 0xff in each dot of the line that is in the layer's window (5: colour math's);
// whether it has one.
static bool Windowed(unsigned layer, uint32* mask)
{
 const unsigned set = WMSettings[layer >> 1] >> ((layer & 1) * 4) & 0xF, logic = WMLogic >> (layer * 2) & 3;
 if(!(set & 0xA)) return false;
 const unsigned l0 = WindowPos[0][0], r0 = WindowPos[0][1], l1 = WindowPos[1][0], r1 = WindowPos[1][1];
 const unsigned edge[4] = { l0, r0 + 1, l1, r1 + 1 };
 for(unsigned x = 0; x < 256;)
 {
  unsigned to = 256;
  for(unsigned i = 0; i < 4; i++) if(edge[i] > x && edge[i] < to) to = edge[i];
  const bool a = (x >= l0 && x <= r0) != (bool)(set & 1), b = (x >= l1 && x <= r1) != (bool)(set & 4);
  bool in;
  if((set & 0xA) != 0xA) in = set & 2 ? a : b;
  else in = logic == 0 ? a || b : logic == 1 ? a && b : (a != b) == (logic == 2);
  memset((uint8*)mask + x, in ? 0xFF : 0, to - x);
  x = to;
 }
 return true;
}

// -- the screens ----------------------------------------------------------------
//
// The strips of each mode, the lowest first: the layer, 4 the sprites, and a
// priority of it. Mode 1's last is there where background 3 is in front.
#define AT(layer, prio) (uint8)((layer) << 2 | (prio))
#define END 0xFF
static const uint8 Order[8][13] = {
 { AT(3, 0), AT(2, 0), AT(OBJ, 0), AT(3, 1), AT(2, 1), AT(OBJ, 1), AT(1, 0), AT(0, 0), AT(OBJ, 2), AT(1, 1), AT(0, 1), AT(OBJ, 3), END },
 { AT(2, 0), AT(OBJ, 0), AT(2, 1), AT(OBJ, 1), AT(1, 0), AT(0, 0), AT(OBJ, 2), AT(1, 1), AT(0, 1), AT(OBJ, 3), END },
 { AT(1, 0), AT(OBJ, 0), AT(0, 0), AT(OBJ, 1), AT(1, 1), AT(OBJ, 2), AT(0, 1), AT(OBJ, 3), END },
 { AT(1, 0), AT(OBJ, 0), AT(0, 0), AT(OBJ, 1), AT(1, 1), AT(OBJ, 2), AT(0, 1), AT(OBJ, 3), END },
 { AT(1, 0), AT(OBJ, 0), AT(0, 0), AT(OBJ, 1), AT(1, 1), AT(OBJ, 2), AT(0, 1), AT(OBJ, 3), END },
 { END }, { END },
 { AT(1, 0), AT(OBJ, 0), AT(0, 0), AT(OBJ, 1), AT(1, 1), AT(OBJ, 2), AT(OBJ, 3), END }};
static const uint8 FrontOrder[] = {
 AT(2, 0), AT(OBJ, 0), AT(OBJ, 1), AT(1, 0), AT(0, 0), AT(OBJ, 2), AT(1, 1), AT(0, 1), AT(OBJ, 3), AT(2, 1), END };
// A mode's backgrounds and the bits of their dots.
static const uint8 Depths[8][4] = { { 2, 2, 2, 2 }, { 4, 4, 2 }, { 4, 4 }, { 8, 4 }, { 8, 2 }, {}, {}, { 8 } };

// What a line has to show: each layer's strips, and the priorities it has.
struct Layers
{
 Strip bg[4][2], obj[4];
 unsigned used[5];
};

static void DrawLayers(unsigned on, Layers* l)
{
 const unsigned mode = BGMode & 7;
 memset(l->used, 0, sizeof l->used);
 if(mode == 7)
 {
  const bool ext = ScreenMode & 0x40;
  if(on & (ext ? 3 : 1)) DrawMode7(ext, l->bg[0], l->bg[1]);
  l->used[0] = on & 1;
  l->used[1] = ext && (on & 2) ? 3 : 0;
 }
 else for(unsigned n = 0; n < 4; n++)
 {
  if(!Depths[mode][n] || !(on >> n & 1)) continue;
  l->used[n] = DrawTiles(n, Depths[mode][n], mode == 2 || mode == 4, l->bg[n]);
 }
 const unsigned size = (Mosaic >> 4) + 1;
 for(unsigned n = 0; size > 1 && n < 4; n++)
  for(unsigned p = 0; Mosaic >> n & 1 && p < 2; p++)
  {
   uint8* const d = l->bg[n][p].dots();
   for(unsigned x = 0; l->used[n] >> p & 1 && x < 256; x += size)
    memset(d + x, d[x], x + size > 256 ? 256 - x : size);
  }
 const unsigned used = on & 0x10 ? ObjUsed : 0;
 l->used[OBJ] = used;
 if(!(used & (used - 1)))               // one priority, as most lines have, or none
 {
  for(unsigned p = 0; p < 4; p++) if(used == 1u << p) Copy(l->obj[p].w, ObjDots.w, sizeof ObjDots / 4);
  return;
 }
 for(unsigned k = 2; k < 2 + WORDS; k++)
 {
  const uint32 c = ObjDots.w[k], of = c ? ObjPrios.w[k] : 0;
  for(unsigned p = 0; p < 4; p++)
   if(used >> p & 1) l->obj[p].w[k] = c ? c & ~Filled(of ^ p * ONES) : 0;
 }
}

// Where a strip is laid over what is there: `math`, where somebody asks, takes
// `takes` in its dots; colour math leaves the sprites of the first four palettes.
template<bool maths, bool obj, bool cuts>
static NO_INLINE void LayIt(const uint32* s, const uint32* cut, const uint32 takes, uint32* color, uint32* math)
{
 for(unsigned k = 0; k < WORDS; k++)
 {
  uint32 v = s[k];
  if(cuts) v &= ~cut[k];
  if(!v) continue;
  const uint32 m = Filled(v);
  if(m == ~0u) color[k] = v;
  else color[k] = (color[k] & ~m) | v;
  if(maths) math[k] = (math[k] & ~m) | (takes & m & (obj ? v >> 6 : ~0u));
 }
}

template<bool maths, bool obj>
static INLINE void Lay(const uint32* s, const uint32* cut, const uint32 takes, uint32* color, uint32* math)
{
 if(cut) LayIt<maths, obj, true>(s, cut, takes, color, math);
 else LayIt<maths, obj, false>(s, cut, takes, color, math);
}

// The strips `on` of the screen whose windows cut the layers `cuts`: in `color`,
// or the one strip it is. `math`, where somebody asks: 1 in each dot that colour
// math takes.
static const uint32* DrawScreen(const Layers* l, unsigned on, unsigned cuts, uint32* color, uint32* math)
{
 static uint32 mask[5][WORDS];
 const uint32* cut[5] = { 0 };
 for(unsigned n = 0; n < 5; n++)
  if(l->used[n] && (on & cuts) >> n & 1 && Windowed(n, mask[n])) cut[n] = mask[n];
 // Those there are; and whether math takes all that shows, or nothing
 const unsigned floor = CGADSUB >> 5 & 1;
 uint8 there[12];
 unsigned count = 0;
 bool alike = true;
 for(const uint8* order = (BGMode & 0xF) == 9 ? FrontOrder : Order[BGMode & 7]; *order != END; order++)
 {
  const unsigned layer = *order >> 2, takes = CGADSUB >> layer & 1;
  if(!(l->used[layer] >> (*order & 3) & 1) || !(on >> layer & 1)) continue;
  there[count++] = *order;
  alike &= takes == floor && !(takes && layer == OBJ);
 }
 if(math) Fill(math, floor * ONES, WORDS);
 const bool maths = math && !alike;
 for(unsigned i = 0; i < count; i++)
 {
  const unsigned layer = there[i] >> 2, prio = there[i] & 3;
  const uint32* const s = (layer == OBJ ? l->obj[prio] : l->bg[layer][prio]).w + 2;
  const uint32 takes = (CGADSUB >> layer & 1) * ONES;
  if(!i && !maths && !cut[layer])
  {
   if(count == 1) return s;
   Copy(color, s, WORDS);
   continue;
  }
  if(!i) Fill(color, 0, WORDS);
  if(!maths) Lay<false, false>(s, cut[layer], takes, color, math);
  else if(layer == OBJ) Lay<true, true>(s, cut[layer], takes, color, math);
  else Lay<true, false>(s, cut[layer], takes, color, math);
 }
 if(!count) Fill(color, 0, WORDS);
 return color;
}

// One dot's colour with the other screen's, or the fixed one, added to it or
// taken from it.
static INLINE uint32 Mixed(uint32 c, uint32 o, bool subtract, bool half)
{
 if(subtract)
 {
  c = (c | ROOM) - o;
  const uint32 kept = c & ROOM;
  c &= kept - (kept >> 5);
  if(half) c = c >> 1 & APART;
 }
 else
 {
  c += o;
  if(half) c = c >> 1 & APART;
  else
  {
   const uint32 over = c & ROOM;
   c = (c | (over - (over >> 5))) & APART;
  }
 }
 return Shade[0][c & 31] | Shade[1][c >> 21] | Shade[2][c >> 10 & 31];
}

static INLINE void Out(uint16* out, unsigned a, unsigned b, unsigned c, unsigned d)
{
 ((uint32*)out)[0] = a | b << 16;
 ((uint32*)out)[1] = c | d << 16;
}

// What the math makes of a colour of the palette and the fixed one, of two of
// the palette, or of black and either.
template<bool subtract, bool half>
static NO_INLINE uint32 MakeFixed(const unsigned c)
{
 return With[half][c] = WithNow << 16 | Mixed(Parts[c], Apart(FixedColor), subtract, half);
}
template<bool subtract, bool half>
static NO_INLINE uint32 MakePair(const unsigned c, const unsigned o)
{
 return Pairs[o * 4 + c] = o << 24 | c << 16 | Mixed(Parts[c], Parts[o], subtract, half);
}
template<bool subtract, bool half>
static INLINE uint32 Fixed(const unsigned now, const unsigned c)
{
 const uint32 e = With[half][c];
 return MDFN_LIKELY(e >> 16 == now) ? e : MakeFixed<subtract, half>(c);
}
template<bool subtract, bool half>
static INLINE uint32 Pair(const unsigned c, const unsigned o)       // o not 0, and so no key
{
 const uint32 e = Pairs[o * 4 + c];
 return MDFN_LIKELY(e >> 16 == o * 256 + c) ? e : MakePair<subtract, half>(c, o);
}
static INLINE void Out4(uint16* out, uint32 a, uint32 b, uint32 c, uint32 d)
{
 ((uint32*)out)[0] = (a & 0xFFFF) | b << 16;
 ((uint32*)out)[1] = (c & 0xFFFF) | d << 16;
}
static INLINE void Plain(uint16* out, uint32 m)
{
 Out(out, Colors[m & 255], Colors[m >> 8 & 255], Colors[m >> 16 & 255], Colors[m >> 24]);
}
static INLINE void Again(uint16* out)
{
 ((uint32*)out)[0] = ((uint32*)out)[-2];
 ((uint32*)out)[1] = ((uint32*)out)[-1];
}

// The dots of `math` with the fixed colour.
template<bool subtract, bool half>
static NO_INLINE void MixFixed(const uint32* main, const uint32* math, uint16* out)
{
 const unsigned now = WithNow;
 uint32 pm = ~0u, pt = ~0u;
 for(const uint32* const end = main + WORDS; main != end; main++, math++, out += 4)
 {
  const uint32 m = *main, t = *math;
  if(!((m ^ pm) | (t ^ pt))) { Again(out); continue; }
  pm = m; pt = t;
  if(t == ONES) { Out4(out, Fixed<subtract, half>(now, m & 255), Fixed<subtract, half>(now, m >> 8 & 255), Fixed<subtract, half>(now, m >> 16 & 255), Fixed<subtract, half>(now, m >> 24)); continue; }
  Plain(out, m);
  for(unsigned i = 0; t >> (i * 8) && i < 4; i++) if(t >> (i * 8) & 1) out[i] = Fixed<subtract, half>(now, m >> (i * 8) & 255);
 }
}

// The dots of `math` with the other screen's; the fixed colour where that has
// nothing, never halved.
template<bool subtract, bool half>
static NO_INLINE void MixSub(const uint32* main, const uint32* math, const uint32* sub, uint16* out)
{
 const unsigned now = WithNow;
 uint32 pm = ~0u, pt = ~0u, ps = 0;
 for(const uint32* const end = main + WORDS; main != end; main++, math++, sub++, out += 4)
 {
  const uint32 m = *main, t = *math, s = *sub;
  if(!((m ^ pm) | (t ^ pt) | (s ^ ps))) { Again(out); continue; }
  pm = m; pt = t; ps = s;
  if(t == ONES)
  {
   if(!s) { Out4(out, Fixed<subtract, false>(now, m & 255), Fixed<subtract, false>(now, m >> 8 & 255), Fixed<subtract, false>(now, m >> 16 & 255), Fixed<subtract, false>(now, m >> 24)); continue; }
   if(Filled(s) == ~0u)
   {
    Out4(out, Pair<subtract, half>(m & 255, s & 255), Pair<subtract, half>(m >> 8 & 255, s >> 8 & 255), Pair<subtract, half>(m >> 16 & 255, s >> 16 & 255), Pair<subtract, half>(m >> 24, s >> 24));
    continue;
   }
  }
  Plain(out, m);
  for(unsigned i = 0; t >> (i * 8) && i < 4; i++)
  {
   const unsigned c = m >> (i * 8) & 255, o = s >> (i * 8) & 255;
   if(t >> (i * 8) & 1) out[i] = o ? Pair<subtract, half>(c, o) : Fixed<subtract, false>(now, c);
  }
 }
}

// Either, where colour math's window has a side black or without the math; a
// dot it made black is never halved.
template<bool subtract, bool half>
static NO_INLINE void MixCut(const uint32* main, const uint32* math, const uint32* sub, const uint32* win, uint16* out)
{
 const unsigned now = WithNow;
 // 1 outside the window, 2 in it, 3 all
 const unsigned black = CGWSEL >> 6 & 3, no = CGWSEL >> 4 & 3;
 for(unsigned k = 0; k < WORDS; k++, out += 4)
 {
  const uint32 m = main[k], s = sub ? sub[k] : 0, w = win ? win[k] : 0;
  const uint32 dark = (black & 1 ? ~w : 0) | (black & 2 ? w : 0), t = math[k] & ~((no & 1 ? ~w : 0) | (no & 2 ? w : 0));
  Plain(out, m);
  if(!(t | dark)) continue;
  for(unsigned i = 0; i < 4; i++)
  {
   const bool d = dark >> (i * 8) & 1;
   const unsigned c = m >> (i * 8) & 255, o = s >> (i * 8) & 255;
   if(!(t >> (i * 8) & 1)) { if(d) out[i] = 0; }
   else if(d) out[i] = Mixed(0, o ? Parts[o] : Apart(FixedColor), subtract, false);
   else out[i] = o ? Pair<subtract, half>(c, o) : sub ? Fixed<subtract, false>(now, c) : Fixed<subtract, half>(now, c);
  }
 }
}

// `sub` NULL: every dot with the fixed colour.
template<bool subtract, bool half>
static void Mix(const uint32* main, const uint32* math, const uint32* sub, const uint32* win, uint16* out)
{
 const uint32 what = FixedColor | subtract << 16;
 if(what != WithWhat) { WithWhat = what; WithNew(); }
 if(sub && (PairsOld || PairsWhat != (subtract | half << 1)))
 {
  memset(Pairs, 0, sizeof Pairs);
  PairsOld = false;
  PairsWhat = subtract | half << 1;
 }
 if(CGWSEL & 0xF0) MixCut<subtract, half>(main, math, sub, win, out);
 else if(sub) MixSub<subtract, half>(main, math, sub, out);
 else MixFixed<subtract, half>(main, math, out);
}

#ifdef FAUST_WIDE
// A console's whole frame, FAUST_WIDE dots a line: the picture's are 8:7 wide,
// so its 256 are 292 in the middle, by nearest.
static uint16 WideDots[256];
enum : unsigned { MORE = 292 - 256, TURN = 256 / 4 };   // the steps come round after a quarter
template<unsigned i>
static INLINE void WideDot(uint16* to, const uint16* from)
{
 const unsigned c = from[i], at = i + i * MORE / 256;
 to[at] = c;
 if constexpr((i + 1) * MORE / 256 != i * MORE / 256) to[at + 1] = c;
 if constexpr(i + 1 < TURN) WideDot<i + 1>(to, from);
}
static void Widen(uint16* frame, unsigned line)
{
 uint16* const to = frame + line * FAUST_WIDE + (FAUST_WIDE - 292) / 2;
 for(unsigned n = 0; n < 4; n++) WideDot<0>(to + n * (TURN + MORE / 4), WideDots + n * TURN);
}
#endif

// Whether this line is one of ours.
static INLINE bool LinesTake(void)
{
 const unsigned mode = BGMode & 7;
 return mode != 5 && mode != 6 && !(ScreenMode & 0x08) && !((CGWSEL & 1) && (mode == 3 || mode == 4 || mode == 7));
}

static void LinesDraw(uint16* out)
{
 static Layers l;
 static uint32 main[WORDS], math[WORDS], sub[WORDS], win[WORDS];
 if(ShadeOf != (INIDisp & 0xF)) SetShade();
 const bool maths = (CGWSEL & 0x30) != 0x30 && (CGADSUB & 0x3F), black = CGWSEL & 0xC0;
 const bool both = maths && (CGWSEL & 2);
 DrawLayers(MSEnable | (both ? SSEnable : 0), &l);
 ObjUsed = 0;
 const uint32* const top = DrawScreen(&l, MSEnable, WMMainEnable, main, maths || black ? math : NULL);
 if(!maths && !black)
 {
  uint32 pm = ~top[0];
  for(unsigned k = 0; k < WORDS; k++, out += 4)
  {
   const uint32 m = top[k];
   if(m == pm) { ((uint32*)out)[0] = ((uint32*)out)[-2]; ((uint32*)out)[1] = ((uint32*)out)[-1]; continue; }
   pm = m;
   Out(out, Colors[m & 255], Colors[m >> 8 & 255], Colors[m >> 16 & 255], Colors[m >> 24]);
  }
  return;
 }
 const uint32* const s = both ? DrawScreen(&l, SSEnable, WMSubEnable, sub, NULL) : NULL;
 const uint32* const w = Windowed(5, win) ? win : NULL;
 switch(CGADSUB >> 6)
 {
  case 0: Mix<false, false>(top, math, s, w, out); break;
  case 1: Mix<false, true>(top, math, s, w, out); break;
  case 2: Mix<true, false>(top, math, s, w, out); break;
  case 3: Mix<true, true>(top, math, s, w, out); break;
 }
}
#undef AT
#undef END
#endif
