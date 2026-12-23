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
void gen_vram_write(void);              // gen.c: before any byte of video memory changes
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

void gen_line_take(VDP *vdp, gen_line_t *line, unsigned y, void (*settle)(void)) {
    if (vdp->state.sprite_row_cache.needs_updating) {
        settle();
        UpdateSpriteCache(vdp);
    }
    memcpy(line->head.regs, &vdp->state, sizeof line->head.regs);
    memcpy(line->full, vdp->state.vsram_cache, sizeof line->full);
    if (vdp->state.vscroll_mode != VDP_VSCROLL_MODE_FULL) {
        memcpy(line->vsram, vdp->state.vsram, sizeof line->vsram);
    }
    line->y = (uint16_t)y;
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

// One tile's row onto the plane's pixels: over the back plane (`over`) a
// pixel shows but where a front one stands and it is none itself.
static inline __attribute__((always_inline)) void tile(uint8_t *px, unsigned word, uint32_t row,
                                                       int over, int shade) {
    unsigned hi = word >> 9 & 0x70u;
    if (shade && (hi & PRIO)) {
        for (int i = 0; i < 8; i++) {
            px[i] |= LIT;
        }
    }
    if (row == 0) {
        return;
    }
#define PUT(i, shift) {                                                             \
        unsigned c = row >> (shift) & 15u;                                          \
        if (c != 0 && (!over || (hi & PRIO) || !(px[i] & PRIO))) {                  \
            px[i] = (uint8_t)(hi | c | (shade ? px[i] & LIT : 0u));                 \
        }                                                                           \
    }
    if (word & 0x800u) {
        MIRRORED(PUT)
    } else {
        ROW(PUT)
    }
#undef PUT
}

static inline __attribute__((always_inline)) void pair(const view_t *v, uint8_t *px, unsigned at,
                                                       unsigned y, int over, int shade) {
    unsigned mask = (1u << v->tall) - 1u;
    for (unsigned t = 0; t < 2; t++, px += 8) {
        unsigned word = word_at(v->vram, at + t * 2);
        unsigned in = (y & mask) ^ (word & 0x1000u ? mask : 0u);
        tile(px, word, row_at(v->vram, (((word & 0x7FFu) << v->tall) + in) * 4), over, shade);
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
    px += (int)(start * 16u) - (int)(16u - scroll % 16u);
    for (unsigned i = start; i <= end; i++, px += 16) {
        unsigned column = i - 1u;
        unsigned at_y = y + (r->vscroll_mode == VDP_VSCROLL_MODE_FULL ? v->line->full[which]
                                                                      : v->line->vsram[(which + column * 2u) % 64u]);
        unsigned x = (from + (start > column ? start : column)) * 2u & across;
        unsigned down = at_y >> v->tall & r->plane_height_bitmask;
        pair(v, px, table + ((down << r->plane_width_shift) + x) * 2, at_y, over, shade);
    }
}

static inline __attribute__((always_inline)) void window(const view_t *v, uint8_t *px, unsigned start,
                                                         unsigned end, int shade) {
    const VDP_State *r = v->r;
    unsigned y = v->line->y, wide = 5u + r->h40_enabled, across = (1u << wide) - 1u;
    unsigned table = GetWindowPlaneTableAddress(r) + ((y >> v->tall) << wide) * 2;
    for (unsigned i = start; i < end; i++) {
        pair(v, px + i * 16u, table + (i * 2u & across) * 2, y, 1, shade);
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

// The planes with the sprites on them, pixels `from` to `to`, in colours.
static void mix(const view_t *v, const uint8_t *px, const uint8_t *sp, int any, unsigned from, unsigned to) {
    const uint16_t *pal = v->line->pal;
    uint16_t *dst = v->line->dst;
    to = to < v->line->room ? to : v->line->room;
    if (v->shade) {
        for (unsigned x = from; x < to; x++) {
            dst[x] = pal[blit_lookup.shadow_highlight.lower[sp[x]].pixels[px[x]]];
        }
    } else if (any) {
        for (unsigned x = from; x < to; x++) {
            unsigned p = px[x], s = sp[x];
            dst[x] = pal[((s & 15u) != 0 && (!(p & PRIO) || (s & PRIO)) ? s : p) & 0x3Fu];
        }
    } else {
        for (unsigned x = from; x < to; x++) {
            dst[x] = pal[px[x] & 0x3Fu];
        }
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
