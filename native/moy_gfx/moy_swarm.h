// moy_swarm: many small lights over a still picture of 256 colours
// (docs/surface_model_v1.md §14.8). Every light has a place it wants to be, and
// each step it flies a little way there: about the meadow while they wander,
// to a dot of a small drawing while they gather, back while they let go.
//
// A light is written into the picture's own pixels, a colour number looked up
// from the number it lies on, over what it covers, which it keeps and puts back
// at the next step. So a step changes the picture in a few small places, and
// hands them out: whoever shows the picture lays those and nothing else.

#ifndef MOY_SWARM_H
#define MOY_SWARM_H

#include <stddef.h>
#include <stdint.h>

#define MOY_SWARM_MOST 600       // lights
#define MOY_SWARM_ART 24         // the drawing is 24 x 24 dots
#define MOY_SWARM_INKS 6         // a light's colours
#define MOY_SWARM_GLOW (MOY_SWARM_INKS * 4 * 256) // [ink][level][colour under it] -> colour
#define MOY_SWARM_NO_DOT 255     // an ink map's word for a colour that is no dot
#define MOY_SWARM_SPOT 4         // int16 each: x, y, w, h, in the picture's pixels

// What a step goes by, int16 each.
enum {
    MOY_SWARM_MANY,              // how many lights
    MOY_SWARM_FAST,              // how fast, 1..20
    MOY_SWARM_WANDER,            // seconds they wander
    MOY_SWARM_HOLD,              // ...and hold the drawing
    MOY_SWARM_NUMS,
};

size_t mg_swarm_bytes(void);

// A swarm in `mem` (mg_swarm_bytes() of it, eight-aligned) over a picture of
// w x h pixels, each `scale` x `scale` of the dw-wide buffer it is kept in.
// `place`, int16 each: the meadow's x0, y0, x1, y1, and the drawing's x, y and
// the pixels between two dots. 0, or -1 for a place outside the picture.
int mg_swarm_start(void *mem, int w, int h, int scale, const int16_t place[7], uint32_t seed);

// `dt` seconds on. `pix` is the buffer (w * scale wide), `art` the drawing in
// a sheet `stride` wide, each of its colours an ink by `inks` (16 of them). The
// places that changed go into `spots`, `cap` of them at the most, and their count
// is the answer: -1 where there were more, and the picture changed all over.
int mg_swarm_step(void *mem, uint8_t *pix, const uint8_t *glow, const uint8_t *art, int stride,
                  const uint8_t *inks, const int16_t *nums, float dt, int16_t *spots, int cap);

// The strokes (moy_table.h) that lay m places again, each `scale` times as large,
// where the n of `plan` lay the picture: cut to each it meets, and of its kind.
// Their count, or -1 where `rows` holds `cap` and there are more.
int mg_spots(int16_t *rows, int cap, const int16_t *plan, int n, const int16_t *spots, int m,
             int scale);

// What they do now: 0 they wander, 1 they gather, 2 they hold the drawing.
int mg_swarm_phase(const void *mem);

#endif // MOY_SWARM_H
