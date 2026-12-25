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
struct Strip { uint32 w[2 + WORDS + 3]; uint8* dots() { return (uint8*)(w + 2); } };
static constexpr uint32 ONES = 0x01010101u, LOW7 = 0x7f7f7f7fu;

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

// The palette's colours with the fixed one: `With` of those that `WithOf` says
// were worked out since it, the palette or the math last changed.
static uint16 With[2][256];     // halved or not
static uint16 WithOf[2][256];
static uint32 WithWhat;
static uint16 WithNow = 1;
static void WithNew(void)
{
 if(!++WithNow) { memset(WithOf, 0, sizeof WithOf); WithNow = 1; }
}

static INLINE void LinesColor(unsigned i)
{
 WithNew();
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
   if(!ObjUsed) memset(&ObjDots, 0, sizeof ObjDots);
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

// A tile's row of eight dots: the bits of its planes at p, each dot with the
// palette `pal`, into the strip of its priority.
struct Put
{
 Strip* strips;
 unsigned used, shift;
 template<unsigned depth>
 INLINE void Tile(const uint16* p, unsigned flip, unsigned prio, unsigned pal, unsigned at)
 {
  const uint32 (* const sp)[2] = Spread[flip];
  const unsigned p1 = p[0], p2 = depth > 2 ? p[8] : 0;
  unsigned any = p1 | p2, p3 = 0, p4 = 0;
  if(depth == 8) { p3 = p[16]; p4 = p[24]; any |= p3 | p4; }
  if(!any) return;
  uint32 l = sp[p1 & 255][0] | sp[p1 >> 8][0] << 1, r = sp[p1 & 255][1] | sp[p1 >> 8][1] << 1;
  if(depth > 2)
  {
   l |= sp[p2 & 255][0] << 2 | sp[p2 >> 8][0] << 3;
   r |= sp[p2 & 255][1] << 2 | sp[p2 >> 8][1] << 3;
  }
  if(depth == 8)
  {
   l |= sp[p3 & 255][0] << 4 | sp[p3 >> 8][0] << 5 | sp[p4 & 255][0] << 6 | sp[p4 >> 8][0] << 7;
   r |= sp[p3 & 255][1] << 4 | sp[p3 >> 8][1] << 5 | sp[p4 & 255][1] << 6 | sp[p4 >> 8][1] << 7;
  }
  else if(pal)
  {
   const uint32* const is = sp[(any | any >> 8) & 255];
   l |= is[0] * pal;
   r |= is[1] * pal;
  }
  if(MDFN_UNLIKELY(!(used >> prio & 1)))
  {
   used |= 1u << prio;
   memset(&strips[prio], 0, sizeof strips[prio]);
  }
  uint32* const w = strips[prio].w + at;
  if(shift)
  {
   w[0] |= l << shift;
   w[1] = l >> (32 - shift) | r << shift;
   w[2] = r >> (32 - shift);
  }
  else { w[0] = l; w[1] = r; }
 }
};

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
// kept for as long as the lines are, and nothing is written to the VRAM.
struct Cell { uint16 from; uint8 col, turn, flip, prio, pal, spare; };
struct Cells { uint32 what, where, told; unsigned count; Cell cell[33]; };
static Cells Kept[4];

static NO_INLINE void FindCells(Cells* const k, unsigned sc, unsigned bits, unsigned chars, unsigned depth, unsigned first, unsigned x, unsigned y)
{
 // the map's row
 unsigned map = ((sc & 0xFC) << 8) + ((y >> bits & 31) << 5);
 if((y >> bits & 32) && (sc & 2)) map += sc & 1 ? 0x800 : 0x400;
 const unsigned wide = sc & 1 ? 0x400 : 0;
 Cell* c = k->cell;
 for(unsigned col = 0; col < 33; col++, x += 8)
 {
  const unsigned tile = VRAM[(map + (x >> bits & 31) + (x >> bits & 32 ? wide : 0)) & 0x7FFF];
  const unsigned from = TileAt(tile, bits, depth, chars, x, y);
  const uint16* p = &VRAM[from];
  const uint16* const end = p + depth * 4;
  while(p != end && !*p) p++;
  if(p == end) continue;
  *c++ = { (uint16)from, (uint8)col, (uint8)(tile & 0x8000 ? 7 : 0), (uint8)(tile >> 14 & 1), (uint8)(tile >> 13 & 1), (uint8)TilePal(tile, depth, first), 0 };
 }
 k->count = c - k->cell;
}

template<unsigned depth>
static NO_INLINE unsigned PutCells(const Cells* const k, unsigned y, unsigned at, unsigned shift, unsigned count, Strip strips[2])
{
 Put put = { strips, 0, shift };
 const Cell* c = k->cell;
 for(const Cell* const end = c + k->count; c != end && c->col < count; c++)
  put.Tile<depth>(&VRAM[c->from + (y ^ c->turn)], c->flip, c->prio, c->pal, at + 2 * c->col);
 return put.used;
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
  return depth == 2 ? PutCells<2>(k, y & 7, at, shift, count, strips) : depth == 4 ? PutCells<4>(k, y & 7, at, shift, count, strips)
                    : PutCells<8>(k, y & 7, at, shift, count, strips);
 }
 // The modes where a column has an offset of its own, by the words of
 // background 3's map.
 Put put = { strips, 0, shift };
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
  if(depth == 2) put.Tile<2>(p, tile >> 14 & 1, tile >> 13 & 1, pal, at);
  else if(depth == 4) put.Tile<4>(p, tile >> 14 & 1, tile >> 13 & 1, pal, at);
  else put.Tile<8>(p, tile >> 14 & 1, tile >> 13 & 1, 0, at);
 }
 return put.used;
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
  for(unsigned p = 0; p < 4; p++) if(used == 1u << p) l->obj[p] = ObjDots;
  return;
 }
 for(unsigned k = 2; k < 2 + WORDS; k++)
 {
  const uint32 c = ObjDots.w[k], of = c ? ObjPrios.w[k] : 0;
  for(unsigned p = 0; p < 4; p++)
   if(used >> p & 1) l->obj[p].w[k] = c ? c & ~Filled(of ^ p * ONES) : 0;
 }
}

// The strips `on` of the screen whose windows cut the layers `cuts`. `math`,
// where somebody asks: 1 in each dot that colour math takes.
static void DrawScreen(const Layers* l, unsigned on, unsigned cuts, uint32* color, uint32* math)
{
 uint32 mask[5][WORDS];
 unsigned cut = 0;
 for(unsigned n = 0; n < 5; n++)
  if(l->used[n] && (on & cuts) >> n & 1 && Windowed(n, mask[n])) cut |= 1u << n;
 memset(color, 0, 256);
 if(math) memset(math, CGADSUB >> 5 & 1, 256);
 const uint8* order = (BGMode & 0xF) == 9 ? FrontOrder : Order[BGMode & 7];
 for(; *order != END; order++)
 {
  const unsigned layer = *order >> 2, prio = *order & 3;
  if(!(l->used[layer] >> prio & 1) || !(on >> layer & 1)) continue;
  const uint32* const s = (layer == OBJ ? l->obj[prio] : l->bg[layer][prio]).w + 2;
  const uint32 takes = (CGADSUB >> layer & 1) * ONES;
  for(unsigned k = 0; k < WORDS; k++)
  {
   uint32 v = s[k];
   if(!v) continue;
   if(cut >> layer & 1 && !(v &= ~mask[layer][k])) continue;
   const uint32 m = Filled(v);
   color[k] = (color[k] & ~m) | v;
   // colour math leaves the sprites of the first four palettes
   if(math) math[k] = (math[k] & ~m) | (takes & m & (layer == OBJ ? v >> 6 : ~0u));
  }
 }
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

// `sub` NULL: every dot with the fixed colour. A dot the other screen has
// nothing at gets the fixed colour too, never halved; nor is one halved that
// the window made black.
template<bool subtract, bool half>
static void Mix(const uint32* main, const uint32* math, const uint32* sub, const uint32* win, uint16* out)
{
 const uint32 fixed = Apart(FixedColor), what = FixedColor | subtract << 16;
 if(what != WithWhat) { WithWhat = what; WithNew(); }
 const unsigned now = WithNow;
 auto with = [&](const unsigned c, const bool halved) __attribute__((always_inline)) -> unsigned
 {
  if(MDFN_UNLIKELY(WithOf[halved][c] != now))
  {
   With[halved][c] = Mixed(Parts[c], fixed, subtract, halved);
   WithOf[halved][c] = now;
  }
  return With[halved][c];
 };
 const unsigned black = CGWSEL >> 6 & 3, no = CGWSEL >> 4 & 3;  // 1 outside the window, 2 in it, 3 all
 uint32 pm = ~0u, pt = ~0u, ps = 0, pw = 0;
 for(unsigned k = 0; k < WORDS; k++, out += 4)
 {
  uint32 m = main[k], t = math[k], s = sub ? sub[k] : 0, w = win ? win[k] : 0;
  if(m == pm && t == pt && s == ps && w == pw)
  {
   ((uint32*)out)[0] = ((uint32*)out)[-2];
   ((uint32*)out)[1] = ((uint32*)out)[-1];
   continue;
  }
  pm = m; pt = t; ps = s; pw = w;
  // the dots where the window's side has the colour black, or no math
  const uint32 dark = (black & 1 ? ~w : 0) | (black & 2 ? w : 0);
  t &= ~((no & 1 ? ~w : 0) | (no & 2 ? w : 0));
  if(!t && !dark)
  {
   Out(out, Colors[m & 255], Colors[m >> 8 & 255], Colors[m >> 16 & 255], Colors[m >> 24]);
   continue;
  }
  for(unsigned i = 0; i < 4; i++, m >>= 8, t >>= 8, s >>= 8)
  {
   const bool d = dark >> (i * 8) & 1;
   if(!(t & 1)) { out[i] = d ? 0 : Colors[m & 255]; continue; }
   const uint32 c = d ? 0 : Parts[m & 255];
   if(!sub || !(s & 255)) out[i] = d ? Mixed(0, fixed, subtract, false) : with(m & 255, half && !sub);
   else out[i] = half && !d ? Mixed(c, Parts[s & 255], subtract, true) : Mixed(c, Parts[s & 255], subtract, false);
  }
 }
}

#ifdef FAUST_WIDE
// A console's whole frame, FAUST_WIDE dots a line: the picture's are 8:7 wide,
// so its 256 are 292 in the middle, by nearest.
static uint16 WideDots[256];
static void Widen(uint16* frame, unsigned line)
{
 uint16* to = frame + line * FAUST_WIDE + (FAUST_WIDE - 292) / 2;
 const uint16 *from = WideDots, *const end = WideDots + 256;
 unsigned over = 0;
 while(from != end)
 {
  const unsigned c = *from++;
  *to++ = c;
  over += 292 - 256;
  if(over >= 256) { over -= 256; *to++ = c; }
 }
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
 DrawScreen(&l, MSEnable, WMMainEnable, main, maths || black ? math : NULL);
 if(!maths && !black)
 {
  uint32 pm = ~main[0];
  for(unsigned k = 0; k < WORDS; k++, out += 4)
  {
   const uint32 m = main[k];
   if(m == pm) { ((uint32*)out)[0] = ((uint32*)out)[-2]; ((uint32*)out)[1] = ((uint32*)out)[-1]; continue; }
   pm = m;
   Out(out, Colors[m & 255], Colors[m >> 8 & 255], Colors[m >> 16 & 255], Colors[m >> 24]);
  }
  return;
 }
 if(both) DrawScreen(&l, SSEnable, WMSubEnable, sub, NULL);
 const uint32* const w = Windowed(5, win) ? win : NULL;
 const uint32* const s = both ? sub : NULL;
 switch(CGADSUB >> 6)
 {
  case 0: Mix<false, false>(main, math, s, w, out); break;
  case 1: Mix<false, true>(main, math, s, w, out); break;
  case 2: Mix<true, false>(main, math, s, w, out); break;
  case 3: Mix<true, true>(main, math, s, w, out); break;
 }
}
#undef AT
#undef END
#endif
