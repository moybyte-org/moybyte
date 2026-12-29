// moy_table: a picture of 256 colours whose colours move
// (docs/surface_model_v1.md §14.8). Its pixels are indices, laid onto RGB565
// through a table of 256 words; a new table is a new picture of it, and no
// pixel of its own changes. A P4 lays one with the PPA's blend engine
// (native/p4/moy_ppa's `lay`, which takes the same strokes); what is here is
// the table's making, for every tier, and the same strokes on the CPU: the
// host's, and a P4's for a block too small to hand to an engine.

#ifndef MOY_TABLE_H
#define MOY_TABLE_H

#include <stddef.h>
#include <stdint.h>

#define MOY_TABLE_LIGHT 768      // a light: 256 colours of r, g, b

// A move: `count` entries from `first` turned by `turn` 256ths of an entry,
// the colours going up the entries; `blend` between two entries, else in
// whole ones.
#define MOY_TABLE_MOVE 4         // int16 each: first, count, turn, blend

// A tint: `count` entries from `first` in one colour, each as light or dark
// as it was, `share` 256ths of the way there.
#define MOY_TABLE_TINT 6         // int16 each: first, count, r, g, b, share

// A lamp: `count` entries from `first` as light `light` has them, `share` 256ths
// of the way there.
#define MOY_TABLE_LAMP 4         // int16 each: first, count, light, share

// The table's 256 words (0xFFRRGGBB, each channel the value its RGB565 word
// widens to, so an engine that cuts them back gives that word) into `out`:
// `lights` (n of them) weighed by `mix`, n_mix pairs of (light, 256ths), the
// n_tints in `tints` over that, the n_lamps in `lamps` lit, and each of the
// n_moves in `moves` turned last.
// 0, or -1 for an argument outside its table.
int mg_table(uint32_t out[256], const uint8_t *lights, size_t len, const int16_t *mix,
             int n_mix, const int16_t *tints, int n_tints, const int16_t *lamps, int n_lamps,
             const int16_t *moves, int n_moves);

// The moves `dt` seconds on: `spins` holds three floats a move, its turn in
// entries, its rate in entries a second and its sway in entries (0: it only
// turns). Each turn goes on, and `moves` takes where it stands.
#define MOY_TABLE_SPIN 3
int mg_spin(int16_t *moves, float *spins, int n_moves, float dt);

// A plane over the picture: ARGB8888 words (0xAARRGGBB, not premultiplied),
// w wide and h high, with its (0, 0) at (x, y) of the destination.
typedef struct {
    const uint32_t *px;
    int x, y, w, h;
} moy_table_plane_t;

// A stroke: what of the destination, and what goes there.
#define MOY_TABLE_STROKE 5       // int16 each: kind, x, y, w, h
enum {
    MOY_TABLE_OVER = 1,          // the plane `over` on the picture
    MOY_TABLE_EDGE = 2,          // ...and the plane `edge` on both
};

// Whether the n strokes stay inside the dw x dh destination, each inside the
// planes its kind names. What both layers of `lay` ask before either draws.
int mg_strokes_ok(const int16_t *strokes, int n, int dw, int dh, const uint8_t *pix,
                  const moy_table_plane_t *over, const moy_table_plane_t *edge);

// One stroke on the CPU. `pix` is dw x dh indices.
void mg_stroke(uint16_t *dst, int dw, const uint8_t *pix, const uint32_t words[256],
               const moy_table_plane_t *over, const moy_table_plane_t *edge,
               const int16_t stroke[MOY_TABLE_STROKE]);

// A plane's block (x, y, w, h), in the destination's places, read out of
// what was drawn: first drawn over black (`second` 0), then the same drawn
// over white (`second` 1), which says how much of what lay under each pixel
// it lets through. `src` is dw x dh RGB565.
void mg_plane_take(uint32_t *px, const moy_table_plane_t *at, const uint16_t *src, int dw,
                   int dh, int x, int y, int w, int h, int second);

#endif // MOY_TABLE_H
