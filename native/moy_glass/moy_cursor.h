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
// - FOLLOW, between frames: the scanned buffer is stamped again where the
//   pointer moved since its stamp (`moy_cursor_stale`), by the plane's
//   follower -- on a board a task (`moy_cursor`, moy_tasks.h) that every
//   mouse's motion wakes, which stamps at most once a MOY_CURSOR_FOLLOW_MS --
//   and by the kernel's loop after each frame. The place is the pointer's
//   AHEAD of the frame (moy_input.h's moy_input_pointer_ahead: its place plus
//   the mice's motion no frame took yet), at every stamp, the shows' too: the
//   pointer moves at the mice's rate whatever the console paints, and a show
//   never puts it back where the frame took it.
// - THE LOCK (modmoy_glass_int.h's glass_plane_lock): the console's shows,
//   claims, copies out of a scan buffer with their scrubs, and the plane's own
//   changes hold it; the follower stamps only under it, and only the buffer
//   its compositor names as scanned with no show waiting (the compositor's
//   `front` word), never one a copy still reads (a flying shift's, a carry's).
// - BACK: a buffer that becomes the one the console paints into has its
//   stamp put back first, so nothing the console reads from it holds one.
// - COPY: a copy out of the scanned buffer into another (copy_last,
//   shift_last, copy_last_into) carries the stamp along; it is scrubbed from
//   the copy (`moy_cursor_scrub`), the pixels under it put in its place. A
//   copy still in flight (a queued shift, the rotated engine's carries, each
//   said before it reads) holds its source's stamp still until it lands.
//
// A ROTATED compositor scans portrait buffers it rotates a landscape desk
// into: the box is in the desk's (landscape) pixels and every pixel of it is
// addressed through the angle (`moy_rot_rect`'s mapping). Its console paints
// and copies landscape buffers the plane never touches.
//
// THE STICK. The touch pad's outlines on top of a game (moy_ring.h) are
// stamped by the same rules, under the pointer: where the console or the
// kernel's front says they are as a buffer is shown (`ring_on`, `ring`), their
// pixels alone kept and put back. So a game's composite stays the one write
// of its rect, in the background where it was, and no frame path knows of it.
// BACK leaves the ones inside a full-screen game's rect (`whole`), which every
// frame shown from that buffer paints anew.
//
// Pure C over RGB565 pictures in the panel's own byte order: the host builds
// it into the glass library, and tests/test_cursor_plane.py drives it.

#ifndef MOY_CURSOR_H
#define MOY_CURSOR_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_ring.h"

#define MOY_CURSOR_SIDE 64          // the sprite's largest side; a larger one is cut
#define MOY_CURSOR_PX (MOY_CURSOR_SIDE * MOY_CURSOR_SIDE)
#define MOY_CURSOR_SLOTS 4          // the buffers one compositor stamps into
#define MOY_CURSOR_RING_PX 12288    // the pad's outlines at most, pixels; past them they are cut
#define MOY_CURSOR_FOLLOW_MS 12     // FOLLOW's rest after a stamp: under a refresh at 60-70 Hz

typedef struct {
    int16_t x, y, w, h;             // the stamped box, desk pixels; w 0: none stamped
    int16_t px, py;                 // the pointer's place it was stamped for
    bool shown;                     // ...shown, or put back alone
    bool fresh;                     // stamped since the buffer was last made clean
    uint32_t gen;                   // the sprite it drew
    uint16_t saved[MOY_CURSOR_PX];  // what lay under the box
    uint16_t drawn[MOY_CURSOR_PX];  // the box as stamped
    moy_ring_t ring;                // the pad's outlines stamped, and what lay under
    uint16_t nring, end[MOY_RING_PARTS];    // them in the order they are drawn: how
    uint16_t under[MOY_CURSOR_RING_PX];     // many pixels, and where each part's end
} moy_cursor_slot_t;

typedef struct {
    int16_t lw, lh;                 // the desk, in pixels
    int16_t sw, sh;                 // the sprite
    int16_t hx, hy;                 // the box's corner from the hotspot (<= 0)
    uint32_t gen;                   // moves with each new sprite
    bool on;                        // the console shows a pointer
    bool swap;                      // the pictures' RGB565 is byte-swapped
    int16_t whole[4];               // the outlines' pixels in here are not put back: the
                                    // next frame paints this rect (x, y, w, h) whole
    bool ring_on;                   // the next stamp shows the stick, here
    moy_ring_t ring;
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
// then the stick, where `ring_on`, and, where `show`, the pointer at (x, y). `angle` 0 for a buffer that is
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
