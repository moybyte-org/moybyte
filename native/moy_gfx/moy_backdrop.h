/* moy_backdrop: a theme's backdrop rasterised (docs/media/look_2026-10/GAPS.md
 * gap 9) -- the shapes the loader reads from a theme's `backdrop.home` and
 * `backdrop.desk` (native/moy_ui/moy_theme.c, moy_theme_backdrop), drawn over
 * the surface's fill into the one wallpaper bake (docs/theme_and_shell_2026-11.md D6),
 * or straight onto a canvas, clipped, where no bake is kept.
 *
 * A record, little-endian, one per shape:
 *   kind, mode, steps, alpha (0..255), n_stops (1..4), n_at
 *   n_stops x (t: int16 thousandths of the shape's rows, r, g, b)
 *   n_at x int16 coordinates, in thousandths of the surface: x and widths of
 *   its width; y, heights and radii of its height
 * kind is style.json's theme.look.backdrop.kinds in order, then text
 * (a drawing's alone, below), each with its coordinate count:
 *   fill 0 | band y0 y1 | circle cx cy r | ellipse cx cy rx ry |
 *   rrect x y w h r | pie cx cy r a0 a1 (degrees, clockwise from 3 o'clock) |
 *   wave x0 y0 .. xn yn (2..8 points; the area under the curve through them)
 *   poly x0 y0 .. xn yn (3..8 points; straight sides, a line across it in at
 *   most two pieces; a backdrop's on an upright surface keeps its shape: its
 *   coordinates are those of a 5:3 surface half as wide again as this one, the
 *   bottom right corner theirs both)
 *   text x y size align face c0 .. cn (1..40 Latin-1 characters; y the
 *   baseline, size the em of the height, align 0 from x, 1 about it, 2 up to
 *   it; face a moy_path.h face; in its first stop, its alpha unread; an image
 *   without the outlines draws none)
 *   move n x y vx vy sx sy sway every from cx0 cy0 cx1 cy1 (a drawing's alone: the n shapes after it stand
 *   (x + vx t) mod sx to the right of where they say and (y + vy t) mod sy below it, vx and vy
 *   a second's way in tenths of the unit, a sx or sy of 0 no loop: with one of them alone the
 *   other way begins anew as it comes round; and they sway by so much to either side, once in
 *   `every` tenths of a second, `from` thousandths of a round on; and they are drawn within the
 *   clip alone, where cx1 is not 0. Its paint is unread, and it
 *   is none of MG_DRAWING_SHAPES; a wave and a text among them stand)
 *   ease n ms cx cy flat turn (a drawing's alone: `turn` 0, the n shapes after it are each followed by the
 *   shape it becomes in `ms` ms, straight on and evenly: its numbers, its colours and its alpha. One of
 *   another kind, or with another count of numbers or stops, stands, and is the other when the time is up; so do
 *   the kinds but circle, ellipse, rrect, pie and poly. What is to jump stands outside an ease. Else the n
 *   shapes after it go round (cx, cy) by `turn` tenths of a degree in `ms`, clockwise, the circle `flat`
 *   thousandths as high as it is wide, a box and a circle upright. The time is the drawing's own from when it is first shown;
 *   when it is up they stay. An ease holds no move and no other ease; its paint is unread, and the second
 *   shapes are none of MG_DRAWING_SHAPES)
 * mode is a paint's (smooth: one colour per row; steps:N, N flat bands;
 * dither: the 4x4 ordered blend of the two nearest stops; 3, a drawing's: smooth,
 * and what RGB565 drops of a row's colour spread over its pixels by the same
 * 4x4 order, so that a long pale or dark gradient shows no bands), its stops spread
 * over the shape's own rows; or a colour run over the shape's box, each of its stops with an alpha of its own
 * behind its blue: 4, across it, `steps` 256ths of a turn clockwise from left to right; 5, round,
 * from its middle to its rim and that colour past it, the middle moved by `steps`: its high four bits to the right
 * and its low four down, each -8 to 7 eighths of half the box. A wave and a text have no run and take its
 * stops down their rows, or its first. Edges are anti-aliased at 16 coverage levels and
 * a shape's coverage is scaled by its alpha. What a drawing mixes, whatever its
 * paint, is spread by the 4x4 order too, each of its shapes by an order of its own,
 * so that many faint ones on one place add up to their mix.
 *
 * The paint and the coverage are this file's own; the paints and AA shapes
 * of the toolkit (GAPS gaps 5 and 7) are separate kernels. */

#ifndef MOY_BACKDROP_H
#define MOY_BACKDROP_H

#include <stddef.h>
#include <stdint.h>

enum {
    MG_BD_FILL, MG_BD_BAND, MG_BD_CIRCLE, MG_BD_ELLIPSE, MG_BD_RRECT, MG_BD_PIE, MG_BD_WAVE,
    MG_BD_POLY, MG_BD_TEXT, MG_BD_MOVE, MG_BD_EASE, MG_BD_KINDS
};

enum { MG_BD_ACROSS = 4, MG_BD_ROUND };  // the modes that are a colour run

#define MG_BD_SHAPES 16         // a theme's surface
#define MG_DRAWING_SHAPES 256   // a drawing
#define MG_BD_STOPS 4
#define MG_BD_POINTS 8
#define MG_BD_CHARS 40

/* Fill the w x h surface at (ox, oy) of `px` (`cap` words, `stride` per row)
 * with `bg`, then draw the records `rec` over it, all within the clip
 * [cx0, cx1) x [cy0, cy1) of `px`. bg is a word as `px` holds it; `swap` set
 * when `px` holds byte-swapped RGB565. The shapes drawn, or -1: the records
 * are malformed and only the fill is drawn. */
int mg_backdrop(uint16_t *px, size_t cap, int stride, int ox, int oy, int w, int h,
                const uint8_t *rec, size_t n, uint16_t bg, int swap,
                int cx0, int cy0, int cx1, int cy1);

/* A drawing: a picture made of these shapes, smooth at any size it is asked
 * at (a scene, an illustration), as a file of a few hundred bytes to a few KB:
 *   "MSHP", version 1, r, g, b (the ground), then records as above, at most
 *   MG_DRAWING_SHAPES.
 * mg_drawing fills the w x h buffer px (as mg_backdrop's px) within the clip as it
 * stands at `t` ms of its own time, which only its moves read, and its eases, whose time begins at `t0`:
 * the shapes drawn, or -1: the file is malformed and nothing is drawn. */
int mg_is_drawing(const uint8_t *f, size_t n);
/* Why mg_drawing draws nothing of a file, for the app's log: the record it can't read, or how many shapes too many. */
void mg_drawing_fault(const uint8_t *f, size_t n, char *out, size_t cap);
/* Whether a drawing that mg_drawing drew holds moves or eases, and where its first ease is, 0 none. */
int mg_drawing_moves(const uint8_t *f, size_t n);
size_t mg_drawing_eases(const uint8_t *f, size_t n);
int mg_drawing(uint16_t *px, int w, int h, const uint8_t *f, size_t n, int swap, uint32_t t, uint32_t t0,
               int cx0, int cy0, int cx1, int cy1);

/* Where drawing `b` (its eases from `b0` on) differs from drawing `a` at `t`, w x h, into box (x0, y0, x1,
 * y1; empty where they are alike): the shapes that differ, where each was and
 * is, in the two files' order. 0 where the files do not match shape for shape:
 * the whole drawing differs. */
int mg_drawing_moved(const uint8_t *a, size_t an, uint32_t a0, const uint8_t *b, size_t bn, uint32_t b0,
                     int w, int h, uint32_t t, int box[4]);

/* Where each shape of a drawing stands at one time: its record, its move's way (1/256 pixels), how far its
 * ease has it (`e` of 1024 to the record `to`, or round the ease there) and the pixels it may touch. */
typedef struct {
    uint32_t k;
    int32_t mx, my;
    uint32_t to;
    int32_t e;
    int16_t box[4];
} mg_placed_t;

/* The first `most` shapes placed at `t`: how many, or -1, the file is malformed. */
int mg_drawing_place(const uint8_t *f, size_t n, int w, int h, uint32_t t, uint32_t t0, mg_placed_t *out, int most);

/* The places that differ between two times of the same `np` shapes, at most `most` boxes
 * (x0, y0, x1, y1), which may lie over one another: how many. */
int mg_drawing_drift(const mg_placed_t *a, const mg_placed_t *b, int np, int (*boxes)[4], int most);

/* `was`, where the `np` shapes of drawing `a` stand, said of drawing `b` as its eases begin, into `out`: one
 * that looks different has no record there (`k` MG_NO_SHAPE), so that mg_drawing_drift finds it. 0 where the
 * files do not match shape for shape. */
#define MG_NO_SHAPE UINT32_MAX
int mg_drawing_follow(const uint8_t *a, size_t an, const mg_placed_t *was, int np, const uint8_t *b, size_t bn,
                      int w, int h, mg_placed_t *out);

/* Shapes `from` to `to` of a placed drawing within `box`, its corner at (ox, oy) of px, `stride` words a
 * row: on the ground where `from` is 0, else over what is there. */
void mg_drawing_at(uint16_t *px, int stride, int ox, int oy, int w, int h, const uint8_t *f, size_t n, int swap,
                   const mg_placed_t *p, int from, int to, const int box[4]);

/* The first shape that moves quickly, or with `eased` the first that eases, np where none does, and into
 * `box` where it and those after it that do may come: what lies under them there is worth keeping as a
 * picture. */
int mg_drawing_quick(const uint8_t *f, size_t n, int w, int h, int np, int eased, int box[4]);

#endif
