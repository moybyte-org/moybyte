// moy_cursor: the pointer as a compositor plane (docs/surface_model_v1.md §5.2).
//
// The DSI compositors stamp the pointer into the scan buffer they show, from
// the kernel's pointer, and take it out of every buffer the console paints or
// copies from: the console's frames never hold it, so a move is no change to
// anything the console draws and costs it nothing, and a run in the kernel's
// front shows it too. It is an overlay of the compositor's, not a surface:
// nothing in it is damage, and no invalidation follows it.
//
// The rules, each a case the plane would otherwise get wrong:
//
// - SHOW: the buffer about to be scanned gets the pointer at the pointer's
//   place (`moy_cursor_stamp`); what lay under the box is kept, and the
//   stamp's own pixels beside it.
// - PUT BACK, never blindly: a pixel goes back to what lay under it only
//   where it still holds the stamp. Whatever was written over the box since
//   (a rotate, a game frame, a paint) stays.
// - MOVE between frames: the kernel's loop stamps the scanned buffer again
//   when the pointer moved and nothing was shown (`moy_cursor_stale`): a
//   pointer moves at the loop's rate whatever the console paints.
// - BACK: a buffer that becomes the one the console paints into has its
//   stamp put back first, so nothing the console reads from it holds one.
// - COPY: a copy out of the scanned buffer into another (copy_last,
//   shift_last, copy_last_into) carries the stamp along; it is scrubbed from
//   the copy (`moy_cursor_scrub`), the pixels under it put in its place.
//
// A ROTATED compositor scans portrait buffers it rotates a landscape desk
// into: the box is in the desk's (landscape) pixels and every pixel of it is
// addressed through the angle (`moy_rot_rect`'s mapping). Its console paints
// and copies landscape buffers the plane never touches.
//
// Pure C over RGB565 pictures in the panel's own byte order: the host builds
// it into the glass library, and tests/test_cursor_plane.py drives it.

#ifndef MOY_CURSOR_H
#define MOY_CURSOR_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_CURSOR_SIDE 64          // the sprite's largest side; a larger one is cut
#define MOY_CURSOR_PX (MOY_CURSOR_SIDE * MOY_CURSOR_SIDE)
#define MOY_CURSOR_SLOTS 4          // the buffers one compositor stamps into

typedef struct {
    int16_t x, y, w, h;             // the stamped box, desk pixels; w 0: none stamped
    int16_t px, py;                 // the pointer's place it was stamped for
    bool shown;                     // ...shown, or put back alone
    bool fresh;                     // stamped since the buffer was last made clean
    uint32_t gen;                   // the sprite it drew
    uint16_t saved[MOY_CURSOR_PX];  // what lay under the box
    uint16_t drawn[MOY_CURSOR_PX];  // the box as stamped
} moy_cursor_slot_t;

typedef struct {
    int16_t lw, lh;                 // the desk, in pixels
    int16_t sw, sh;                 // the sprite
    int16_t hx, hy;                 // the box's corner from the hotspot (<= 0)
    uint32_t gen;                   // moves with each new sprite
    bool on;                        // the console shows a pointer
    bool swap;                      // the pictures' RGB565 is byte-swapped
    // The CPU cache around the plane's own reads and writes of a buffer's
    // pixels lo..hi-1: written back and dropped, so a read sees what a DMA
    // wrote and a DMA sees what the plane wrote. NULL: no cache (the host).
    void (*sync)(uint16_t *fb, size_t lo, size_t hi);
    uint16_t o0[MOY_CURSOR_PX];     // the sprite drawn over black
    uint16_t o1[MOY_CURSOR_PX];     // ...and over white
    moy_cursor_slot_t slot[MOY_CURSOR_SLOTS];
} moy_cursor_t;

// A plane over a lw x lh desk: no sprite, shown, nothing stamped.
void moy_cursor_init(moy_cursor_t *c, int lw, int lh);

// The sprite from two renders of it, `over0` drawn over black (0x0000) and
// `over1` over white (0xFFFF), w x h, `stride` pixels a row, the hotspot at
// (hx, hy) inside them: a stamp over a ground is the render over black plus
// the ground times what the two differ by, channel by channel -- the render
// over that ground, for a sprite drawn by covering what it lies on.
// `swap`: the pictures' RGB565 is byte-swapped (the canvas's `swapped565`).
void moy_cursor_sprite(moy_cursor_t *c, const uint16_t *over0, const uint16_t *over1,
                       int stride, int w, int h, int hx, int hy, bool swap);

// Buffer `fb` (slot `n`) as it is to be scanned: its old stamp put back,
// then, where `show`, the pointer at (x, y). `angle` 0 for a buffer that is
// the desk, else 90 or 270 for a portrait buffer of a landscape desk.
void moy_cursor_stamp(moy_cursor_t *c, int n, uint16_t *fb, int angle, int x, int y, bool show);

// Buffer `fb`'s (slot `n`) stamp put back where it is still there.
void moy_cursor_put_back(moy_cursor_t *c, int n, uint16_t *fb, int angle);

// Whether slot `n` holds something else than the pointer at (x, y), shown
// as `show` says: the scanned buffer wants stamping again.
bool moy_cursor_stale(const moy_cursor_t *c, int n, int x, int y, bool show);

// A block copied out of slot `n`'s buffer (unrotated): `b` is (dx, dy, sx,
// sy, w, h), the block at (sx, sy) put at (dx, dy) of `dst`, `dstride`
// pixels a row and `drows` rows. Where the copy carried the stamp, what lay
// under it goes in its place.
void moy_cursor_scrub(const moy_cursor_t *c, int n, uint16_t *dst, int dstride, int drows,
                      const int *b);

// Buffer `fb`, scanned at `angle`, took copies of slot `n`'s buffer at the
// same places: the `nr` rects `r` (x, y, w, h each, in `fb`'s own pixels:
// portrait for a rotated buffer), or everywhere when `r` is NULL. Where a
// copy carried the stamp, what lay under it goes in its place.
void moy_cursor_scrub_carried(const moy_cursor_t *c, int n, uint16_t *fb, int angle,
                              const int16_t *r, int nr);

#endif // MOY_CURSOR_H
