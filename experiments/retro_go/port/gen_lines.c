// SPDX-License-Identifier: AGPL-3.0-or-later
// Partly clownmdemu's, Copyright Clownacy.
//
// The Mega Drive's video chip: clownmdemu's vdp.c, compiled here, and a way
// of drawing a line beside its own (VDP_EndScanline), to the same pixels.
//
// The core draws a line a pixel at a time through a table of every pixel on
// every other, from its own state. This draws from a record of the line
// (gen_lines.h), so a line can be drawn late and on another core, a tile row
// at a time: four bytes of video memory are eight pixels, and a row with
// none set, which is most of the front plane's, is passed over at once. A
// GEN_PLAIN_VDP build draws the core's way, the reference check_gen.py
// holds this one to.
#ifdef CLOWNMDEMU_VRAM_HOOK
#include <stdint.h>
void gen_vram_write(uint32_t where, uint32_t value);    // gen_beside.c: each byte of it that changes
#endif
#include "source/vdp.c"

#include "gen_lines.h"

#define PRIO 0x40u                      // a pixel's: its tile is of the front ones
#define LIT 0x80u                       // a pixel no shadow falls on
#define MARGIN 32                       // what a row may start or end past the line

typedef struct {
    const VDP_State *r;                 // the registers alone
    const uint8_t *vram;
    const gen_line_t *line;
    unsigned tall;                      // a tile's height, as a shift: 3, or 4 interlaced
    unsigned pairs;                     // the line's width in pairs of tiles
    int shade;                          // the chip's shadow and highlight are on
} view_t;

int gen_line_can(const VDP *vdp) {
    const VDP_State *s = &vdp->state;
    return !s->extended_vram_enabled && !s->debug.hide_layers && s->debug.forced_layer == 0;
}

void gen_line_take(VDP *vdp, gen_line_t *line, unsigned y) {
    line->sprites = vdp->state.sprite_row_cache.needs_updating;
    vdp->state.sprite_row_cache.needs_updating = cc_false;
    memcpy(line->head.regs, &vdp->state, sizeof line->head.regs);
    memcpy(line->full, vdp->state.vsram_cache, sizeof line->full);
    if (vdp->state.vscroll_mode != VDP_VSCROLL_MODE_FULL) {
        memcpy(line->vsram, vdp->state.vsram, sizeof line->vsram);
    }
    line->y = (uint16_t)y;
}

void gen_line_sprites(VDP *drawer, const gen_line_t *line) {
    if (line->sprites) {
        cc_bool masking = drawer->state.allow_sprite_masking;   // the last line's, and in the registers' head
        memcpy(&drawer->state, line->head.regs, sizeof line->head.regs);
        drawer->state.allow_sprite_masking = masking;
        drawer->state.sprite_row_cache.needs_updating = cc_true;
        UpdateSpriteCache(drawer);
    }
}

// What the sprites of the lines before left goes to the core's chip and back:
// their rows, which stand through a change of the registers they were made by.
static void sprites_give(VDP_State *to, const VDP_State *from) {
    memcpy(to->sprite_row_cache.rows, from->sprite_row_cache.rows, sizeof to->sprite_row_cache.rows);
    to->allow_sprite_masking = from->allow_sprite_masking;
}

void gen_line_core(VDP *vdp, VDP *drawer, cc_u16f scanline, VDP_ScanlineRenderedCallback done, const void *user) {
    sprites_give(&vdp->state, &drawer->state);
    VDP_EndScanline(vdp, scanline, done, user);
    sprites_give(&drawer->state, &vdp->state);
}

static inline unsigned word_at(const uint8_t *vram, unsigned at) {
    return (unsigned)vram[at & 0xFFFEu] << 8 | vram[(at & 0xFFFEu) + 1];
}

// A tile's row as its four bytes, the first the lowest.
static inline uint32_t row_at(const uint8_t *vram, unsigned at) {
    return *(const uint32_t *)(const void *)(vram + (at & 0xFFFCu));
}

// The shift of each of a row's eight pixels, left to right, and mirrored.
#define ROW(X) X(0, 4) X(1, 0) X(2, 12) X(3, 8) X(4, 20) X(5, 16) X(6, 28) X(7, 24)
#define MIRRORED(X) X(0, 24) X(1, 28) X(2, 16) X(3, 20) X(4, 8) X(5, 12) X(6, 0) X(7, 4)

// FOUR PIXELS A WORD, the leftmost its low byte. A chip of ours loads and
// stores one at any address, but its compiler, told that the type may stand
// anywhere, takes it a byte at a time: there it is not told. SEVEN makes a
// mask of a pixel's seven bits, its light left out, of a word with bit `b` set
// in some of its bytes.
#if defined __XTENSA__ || defined __riscv
typedef uint32_t __attribute__((may_alias)) four_t;
#else
typedef uint32_t __attribute__((may_alias, aligned(1))) four_t;
#endif
#define EACH(byte) ((byte) * 0x01010101u)
#define SEVEN(bits, b) (((bits) << (7 - (b))) - ((bits) >> (b)))

// Which pixels of a word have a colour.
static inline uint32_t coloured(uint32_t four) {
    return SEVEN((four & EACH(15u)) + EACH(15u) & EACH(0x10u), 4);
}

// The four pixels of two bytes of a tile's row, in order and mirrored.
static inline uint32_t spread(uint32_t two) {
    uint32_t t = (two | two << 8) & 0x00FF00FFu;
    return (t >> 4 & 0x000F000Fu) | (t & 0x000F000Fu) << 8;
}

static inline uint32_t spread_mirrored(uint32_t two) {
    uint32_t t = two >> 8 | (two & 0xFFu) << 16;
    return (t & 0x000F000Fu) | (t >> 4 & 0x000F000Fu) << 8;
}

// Four pixels of a tile onto the plane's: over the back plane (`over`) one
// shows but where a front one stands and it is none itself.
static inline __attribute__((always_inline)) void four_on(uint8_t *px, uint32_t four, uint32_t hi, int over) {
    uint32_t old = *(four_t *)px, on = coloured(four);
    if (over && !(hi & PRIO)) {
        on &= ~SEVEN(old & EACH(PRIO), 6);
    }
    *(four_t *)px = (old & ~on) | ((four | hi) & on);
}

// One tile's row onto the plane's pixels. On the back plane a pixel of no
// colour is one of the line's palette that stands for the background
// (gen_lines.h), so a tile that is not a front one is stored as it is.
static inline __attribute__((always_inline)) void tile(uint8_t *px, unsigned word, uint32_t row,
                                                       int over, int shade) {
    uint32_t hi = (word >> 9 & 0x70u) * EACH(1u);
    if (shade && (hi & PRIO)) {
        ((four_t *)px)[0] |= EACH(LIT);
        ((four_t *)px)[1] |= EACH(LIT);
    }
    if (row == 0) {
        return;
    }
    uint32_t left, right;
    if (word & 0x800u) {
        left = spread_mirrored(row >> 16);
        right = spread_mirrored(row & 0xFFFFu);
    } else {
        left = spread(row & 0xFFFFu);
        right = spread(row >> 16);
    }
    if (!over && !shade && !(hi & PRIO)) {
        ((four_t *)px)[0] = left | hi;
        ((four_t *)px)[1] = right | hi;
        return;
    }
    if (left != 0) {
        four_on(px, left, hi, over);
    }
    if (right != 0) {
        four_on(px + 4, right, hi, over);
    }
}

// Where a plane's tiles are read on a line: the row of the plane's table they
// are named in, and which of a tile's rows is shown, in bytes from its
// start, of one the right way up and of one upside down.
typedef struct {
    unsigned table, up, down;
} place_t;

static inline place_t place(const view_t *v, unsigned table, unsigned wide, unsigned high, unsigned y) {
    unsigned in = (y & ((1u << v->tall) - 1u)) * 4u;
    return (place_t){table + ((y >> v->tall & high) << wide) * 2u, in, (4u << v->tall) - 4u - in};
}

// Two tiles, which the table names in four bytes in line.
static inline __attribute__((always_inline)) void pair(const view_t *v, uint8_t *px, const place_t *at,
                                                       unsigned x, int over, int shade) {
    uint32_t words = row_at(v->vram, at->table + x * 2u);
    for (unsigned t = 0; t < 2; t++, px += 8, words >>= 16) {
        unsigned word = (words & 0xFFu) << 8 | (words >> 8 & 0xFFu);
        unsigned in = word & 0x1000u ? at->down : at->up;
        tile(px, word, row_at(v->vram, ((word & 0x7FFu) << (v->tall + 2u)) + in), over, shade);
    }
}

// A scrolling plane, from pair `start` to pair `end` of the line and the one
// it shows a part of. The first pair's vertical scroll is the column's
// before the line, and a plane that starts beside the window shows its
// second pair twice, as the chip does.
static inline __attribute__((always_inline)) void plane(const view_t *v, uint8_t *px, unsigned which,
                                                        unsigned start, unsigned end, int over, int shade) {
    const VDP_State *r = v->r;
    unsigned y = v->line->y;
    unsigned scroll = word_at(v->vram, r->hscroll_address + which * 2 +
                              ((y >> r->double_resolution_enabled) & r->hscroll_mask) * 4);
    unsigned from = 0u - scroll / 16u;
    unsigned table = which == 0 ? r->plane_a_address : r->plane_b_address;
    unsigned across = (1u << r->plane_width_shift) - 1u;
    int columns = r->vscroll_mode != VDP_VSCROLL_MODE_FULL;
    place_t at = place(v, table, r->plane_width_shift, r->plane_height_bitmask, y + v->line->full[which]);
    px += (int)(start * 16u) - (int)(16u - scroll % 16u);
    for (unsigned i = start; i <= end; i++, px += 16) {
        unsigned column = i - 1u;
        if (columns) {
            at = place(v, table, r->plane_width_shift, r->plane_height_bitmask,
                       y + v->line->vsram[(which + column * 2u) % 64u]);
        }
        pair(v, px, &at, (from + (start > column ? start : column)) * 2u & across, over, shade);
    }
}

static inline __attribute__((always_inline)) void window(const view_t *v, uint8_t *px, unsigned start,
                                                         unsigned end, int shade) {
    const VDP_State *r = v->r;
    unsigned y = v->line->y, wide = 5u + r->h40_enabled, across = (1u << wide) - 1u;
    place_t at = place(v, GetWindowPlaneTableAddress(r), wide, ~0u, y);
    for (unsigned i = start; i < end; i++) {
        pair(v, px + i * 16u, &at, i * 2u & across, 1, shade);
    }
}

// The line's sprites, the first of them in front, each pixel its colour,
// palette and priority. The chip draws so many sprites and pixels of them a
// line, those off its sides among them, and one at its far left hides the
// rest, unless none came before it on this line or the last ran out of
// pixels. True where any pixel is set.
static int sprites(VDP *vdp, const view_t *v, uint8_t *px) {
    const VDP_State *r = v->r;
    const VDP_SpriteRowCacheRow *row = &vdp->state.sprite_row_cache.rows[v->line->y];
    unsigned table = GetSpriteTableAddress(r), mask = (1u << v->tall) - 1u, width = v->pairs * 16u;
    unsigned left = v->pairs, pixels = v->pairs * 16u;
    int masked = 0, any = 0;
    for (unsigned i = 0; i < row->total; i++) {
        const VDP_SpriteRowCacheEntry *e = &row->sprites[i];
        unsigned at = table + e->table_index * 8u, wide = e->width * 8u;
        unsigned x = word_at(v->vram, at + 6) & 0x1FFu;
        if (x == 0) {
            masked = vdp->state.allow_sprite_masking;
        } else {
            vdp->state.allow_sprite_masking = cc_true;
        }
        if (masked || x + wide <= 0x80u || x >= 0x80u + width) {
            if (pixels <= wide) {
                return any;
            }
            pixels -= wide;
        } else {
            unsigned word = word_at(v->vram, at + 4), hi = word >> 9 & 0x70u, high = e->height;
            unsigned in = word & 0x1000u ? (high << v->tall) - e->y_in_sprite - 1u : e->y_in_sprite;
            uint8_t *to = px + x - 0x80;
            any = 1;
            for (unsigned t = 0; t < e->width; t++, to += 8) {
                unsigned column = word & 0x800u ? e->width - t - 1u : t;
                unsigned which = (word & 0x7FFu) + (in >> v->tall) + column * high;
                uint32_t bits = row_at(v->vram, ((which << v->tall) + (in & mask)) * 4);
                unsigned n = pixels < 8 ? pixels : 8;
#define PUT(i, shift)                                                               \
                if (i < n && (to[i] & 15u) == 0) {                                  \
                    to[i] = (uint8_t)(hi | (bits >> (shift) & 15u));                \
                }
                if (bits != 0) {
                    if (word & 0x800u) {
                        MIRRORED(PUT)
                    } else {
                        ROW(PUT)
                    }
                }
#undef PUT
                pixels -= n;
                if (pixels == 0) {
                    return any;
                }
            }
        }
        if (--left == 0) {
            break;
        }
    }
    vdp->state.allow_sprite_masking = cc_false;
    return any;
}

// Four pixels of the planes' with the sprites' on them: a sprite's shows but
// where the plane's is a front one and it is not.
static inline __attribute__((always_inline)) uint32_t top_of(const uint8_t *px, const uint8_t *sp) {
    uint32_t p = *(const four_t *)px, s = sp != NULL ? *(const four_t *)sp : 0;
    if (s != 0) {
        uint32_t on = coloured(s) & ~SEVEN(p & ~s & EACH(PRIO), 6);
        p = (p & ~on) | (s & on);
    }
    return p;
}

// The planes with the sprites on them, pixels `from` to `to`, in colours or
// their numbers.
static void mix(const view_t *v, uint8_t *px, const uint8_t *sp, int any, unsigned from, unsigned to) {
    const uint16_t *pal = v->line->pal;
    uint16_t *dst = v->line->dst;
    uint8_t *num = v->line->dst;
    to = to < v->line->room ? to : v->line->room;
    if (v->line->base >= 0) {
        const uint32_t base = (uint32_t)v->line->base;
        for (unsigned x = from; v->shade && x < to; x++) {
            num[x] = (uint8_t)(base + blit_lookup.shadow_highlight.lower[sp[x]].pixels[px[x]]);
        }
        for (unsigned x = from; !v->shade && x < to; x += 4) {
            *(four_t *)(num + x) = (top_of(px + x, any ? sp + x : NULL) & EACH(0x3Fu)) | EACH(base);
        }
        return;
    }
    if (v->shade) {
        for (unsigned x = from; x < to; x++) {
            dst[x] = pal[blit_lookup.shadow_highlight.lower[sp[x]].pixels[px[x]]];
        }
        return;
    }
    for (unsigned x = from; x < to; x += 4) {       // both are of whole tiles
        uint32_t p = top_of(px + x, any ? sp + x : NULL);
        dst[x] = pal[p & 0x3Fu];
        dst[x + 1] = pal[p >> 8 & 0x3Fu];
        dst[x + 2] = pal[p >> 16 & 0x3Fu];
        dst[x + 3] = pal[p >> 24 & 0x3Fu];
    }
}

static inline __attribute__((always_inline)) void planes(const view_t *v, uint8_t *px, const uint8_t *sp,
                                                         int any, int shade) {
    const VDP_State *r = v->r;
    if (r->display_enabled) {
        plane(v, px, 1, 0, v->pairs, 0, shade);
    }
    // The window has the whole line, or the columns to one side of its edge,
    // and the front plane the others.
    int whole = (v->line->y < r->window.vertical_boundary) != r->window.aligned_bottom;
    unsigned edge = r->window.horizontal_boundary < v->pairs ? r->window.horizontal_boundary : v->pairs;
    unsigned from = whole ? 0 : r->window.aligned_right ? edge : 0;
    unsigned to = whole || r->window.aligned_right ? v->pairs : edge;
    if (from < to) {
        if (r->display_enabled) {
            window(v, px, from, to, shade);
        }
        mix(v, px, sp, any && r->display_enabled, from * 16u, to * 16u);
    }
    if (!whole) {
        from = r->window.aligned_right ? 0 : edge;
        to = r->window.aligned_right ? edge : v->pairs;
        if (from < to) {
            if (r->display_enabled) {
                plane(v, px, 0, from, to, 1, shade);
            }
            mix(v, px, sp, any && r->display_enabled, from * 16u, to * 16u);
        }
    }
}

void gen_line_draw(VDP *vdp, const gen_line_t *line) {
    const VDP_State *r = (const VDP_State *)(const void *)line->head.regs;
    view_t v = {r, vdp->state.vram, line, 3u + r->double_resolution_enabled,
                VDP_GetScreenWidthInTilePairs(r), r->shadow_highlight_enabled && r->display_enabled};
    uint8_t planes_px[MARGIN + VDP_MAX_SCREEN_WIDTH_IN_PIXELS + MARGIN];
    uint8_t sprites_px[MARGIN + VDP_MAX_SCREEN_WIDTH_IN_PIXELS + MARGIN];
    if (vdp->state.sprite_row_cache.rows[line->y].total != 0 || v.shade) {
        memset(sprites_px, 0, sizeof sprites_px);
    }
    int any = sprites(vdp, &v, sprites_px + MARGIN);
    if (line->dst == NULL) {
        return;
    }
    memset(planes_px, r->background_colour, sizeof planes_px);
    if (v.shade) {
        planes(&v, planes_px + MARGIN, sprites_px + MARGIN, any, 1);
    } else {
        planes(&v, planes_px + MARGIN, sprites_px + MARGIN, any, 0);
    }
}
