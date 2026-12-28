// moy_glass's MicroPython binding, inside: what modmoy_glass.c and the
// compositors' bindings (modmoy_glass_banded.c, modmoy_glass_dsi.c,
// modmoy_glass_rot.c, one per moy_present_*.c) share -- the build's switches,
// the Buf and compositor objects the kernel's frame reads, and the helpers one
// file defines and another calls. Only those files include it.

#ifndef MODMOY_GLASS_INT_H
#define MODMOY_GLASS_INT_H

#include "moy_platform.h"

#include <string.h>

#include "py/binary.h"
#include "py/gc.h"
#include "py/objarray.h"
#include "py/objlist.h"
#include "py/objtuple.h"
#include "py/runtime.h"
#include "py/mphal.h"

#include "moy_light.h"

#ifdef MOY_ON_BOARD
#include "esp_heap_caps.h"
#else
#include <stdlib.h>
#endif

#include "moy_buf.h"
#include "moy_canvas.h"
#include "moy_present.h"
#include "moy_cursor.h"

// The compositors (moy_present.h) and front(): every console's present. A
// build that presents through something else -- the browser's worker blits
// its own framebuffer -- sets MOY_GLASS_PRESENT=0 and has none of them: no
// BandedCompositor, DsiCompositor, RotatedCompositor or front, absent, so
// `hasattr(moy_glass, "front")` is the probe.
#ifndef MOY_GLASS_PRESENT
#define MOY_GLASS_PRESENT 1
#endif

// The panel's backlight, the entry its module gives the recovery floor
// (MOY_KERNEL_PANEL), on every console: a level, moy_light.h's.
#ifdef MOY_KERNEL_PANEL
extern void MOY_KERNEL_PANEL(backlight)(int level);
#endif

// A Buf: its row, and the view it hands out (modmoy_glass.c's -- Buf).
typedef struct {
    mp_obj_base_t base;
    uint32_t h;
    mp_obj_t view;              // the memoryview handed out
    mp_obj_t heap;              // a HEAP row's bytearray, or MP_OBJ_NULL
} glass_buf_obj_t;

// glass_buf, the module's buf(): a compositor takes its buffers through it.
mp_obj_t glass_buf(size_t n_args, const mp_obj_t *a);

#if MOY_GLASS_PRESENT

#ifndef MOY_GLASS_BANDED
#define MOY_GLASS_BANDED 0
#endif

#if MOY_GLASS_BANDED
// A banded board's panel transport (MOY_KERNEL_PANEL's kwait/kkick/kship):
// the banded compositor's, and the wait the VM's teardown takes.
extern bool MOY_KERNEL_PANEL(wait)(void);
extern int MOY_KERNEL_PANEL(kick)(int n);
extern int MOY_KERNEL_PANEL(ship)(int n);
#endif

// The banded compositor is built on a banded board and on the desktop
// MicroPython (a test's panel module double); a DSI board has none.
#if MOY_GLASS_BANDED || !defined(MOY_ON_BOARD)
#define MOY_GLASS_BANDED_TYPE 1

// The compositors' objects, which the kernel's frame reads too.
typedef struct {
    mp_obj_base_t base;
    moy_banded_t b;
    moy_banded_ops_t ops;
    mp_obj_t panel;
    mp_obj_t gfx;
    mp_obj_t fbs[MOY_PRESENT_MAX_FBS];
    uint16_t *px[MOY_PRESENT_MAX_FBS];  // their pixels, which never move
    mp_int_t w, h;
    bool dma_copy;                      // its copies of a picture ride the GDMA
    bool flying;                        // ...and one is on its way
    uint8_t copy_dst, copy_src;
} glass_banded_obj_t;
void glass_banded_frame(glass_banded_obj_t *c, int skip_y, int skip_h);
// The VM ends, and the compositor with it: a run's cover names none.
void glass_banded_vm_stop(void);
#endif

// The pointer's plane over a compositor (modmoy_glass_cursor.c).
#define GLASS_PLANE_CARRY 8
typedef struct {
    moy_cursor_t *c;            // off the heap; NULL until the console turns it on
    mp_obj_t ptr;               // the bound Pointer, or MP_OBJ_NULL: off
    uint16_t *px[MOY_CURSOR_SLOTS];     // each slot's buffer, as its last stamp found it
    // The compositor's word on its scanned buffer, under the plane's lock:
    // its slot and angle while FOLLOW may stamp it (no show waits), else false.
    bool (*front)(void *ctx, int *n, int *angle);
    void *ctx;
    int8_t scrub_slot;          // a flying copy out of this buffer, scrubbed at its fence
    int scrub_b[6];
    mp_obj_t scrub_dst;
    int scrub_stride;
    int8_t carry_to, carry_from;    // the rotated engine's copies between scan buffers
    uint8_t ncarry;
    int16_t carry[4 * GLASS_PLANE_CARRY];
    uint32_t stamps, moves, ticks, follows;
} glass_plane_t;

// THE PLANE'S LOCK (moy_cursor.h, FOLLOW): held by the VM around everything
// that shows, claims, copies out of or scrubs a scan buffer, and by the
// follower around its stamp. Recursive.
void glass_plane_lock(void);
void glass_plane_unlock(void);

void glass_plane_init(glass_plane_t *p, bool (*front)(void *ctx, int *n, int *angle),
                      void *ctx);
void glass_plane_free(glass_plane_t *p);
void glass_plane_show(glass_plane_t *p, int n, mp_obj_t fb, int angle);
void glass_plane_claim(glass_plane_t *p, int n, mp_obj_t fb, int angle, bool game);
void glass_plane_tick(glass_plane_t *p);
mp_obj_t glass_plane_follow_once(void);
void glass_plane_scrub(glass_plane_t *p, int n, mp_obj_t dst, int stride, const int *b);
void glass_plane_defer(glass_plane_t *p, int n, mp_obj_t dst, int stride, const int *b);
void glass_plane_landed(glass_plane_t *p);
void glass_plane_carry(glass_plane_t *p, int dst, int src, int x, int y, int w, int h);
mp_obj_t glass_plane_on(glass_plane_t *p, mp_obj_t ptr, int w, int h);
mp_obj_t glass_plane_sprite(glass_plane_t *p, const mp_obj_t *a);
mp_obj_t glass_plane_state(glass_plane_t *p, int n);

typedef struct {
    mp_obj_base_t base;
    moy_dsi_t d;
    moy_dsi_ops_t ops;
    mp_obj_t dsi;
    mp_obj_t ppa;
    mp_obj_t gfx;
    mp_obj_t fbs;               // list of the scan buffers' memoryviews
    mp_obj_t stamp;             // the deferred stamp's argument tuple, or None
    mp_obj_t strokes;           // the wallpaper's, ppa.strokes' arguments, or None
    mp_obj_t refreshes;         // the panel's refresh count, or None
    mp_int_t w, h;
    bool shift_fly;             // a shift_last's copy is queued
    glass_plane_t plane;        // the pointer
} glass_dsi_obj_t;

typedef struct {
    mp_obj_base_t base;
    moy_rot_t r;
    moy_rot_ops_t ops;
    mp_obj_t dsi, ppa, gfx;
    mp_obj_t bufs[10];          // by the engine's buffer ids
    mp_obj_t paint, quiet;      // this frame's game callables (paint None: the game composite)
    mp_obj_t stamp;             // the deferred stamp's tuple, or None
    mp_obj_t held;              // the glass Bufs the paint buffers are
    mp_obj_t rotate, rotate_scale, bounce, copy_scale, refreshes;   // the transport's verbs
    mp_obj_t scratch;           // the scratch's glass Buf, or None (drop_scratch)
    size_t scratch_n;
    bool shift_fly;             // a shift_last's copy is queued
    uint32_t shifts, shift_refused;     // shift_last: taken, refused behind a rotate
    glass_plane_t plane;        // the pointer
} glass_rot_obj_t;

// The compositors' types, for the kernel's frame and the module table.
extern const mp_obj_type_t glass_banded_type;   // modmoy_glass_banded.c
extern const mp_obj_type_t glass_dsi_type;   // modmoy_glass_dsi.c
extern const mp_obj_type_t glass_rot_type;   // modmoy_glass_rot.c

// modmoy_glass.c: shift_last and copy_last_into, every compositor's
void glass_shift_fence(mp_obj_t ppa, bool *fly);
bool glass_fbcpy(mp_obj_t ppa, mp_obj_t dst, mp_int_t dw, mp_int_t dh, mp_obj_t src,
                 mp_int_t sw, mp_int_t sh, const int *b, bool nb);
bool glass_shift(mp_obj_t ppa, mp_obj_t dst, mp_obj_t src, mp_int_t W, mp_int_t H,
                 const mp_obj_t *a, bool *fly, int *b);
bool glass_copy_into(mp_obj_t ppa, mp_obj_t src, mp_int_t W, mp_int_t H,
                     size_t n_args, const mp_obj_t *a, int *b);
// ...and the game composite (moy_present_game.c) over two pictures.
int glass_s16(mp_obj_t scale);
int glass_game(mp_obj_t dst, int dw, int dh, int dx, int dy, mp_obj_t src, int sw, int sh,
               int s16, bool defer, bool frame);

// modmoy_glass_banded.c
void glass_banded_light(mp_obj_t panel, bool on);

// modmoy_glass_dsi.c
mp_obj_t glass_dsi_call0(mp_obj_t mod, qstr verb);
uint32_t glass_dsi_ticks(void *ctx);
bool glass_kernel_lit(void);
bool glass_copy(mp_obj_t ppa, mp_obj_t dst, mp_obj_t src, mp_int_t W, mp_int_t H,
                mp_int_t *r);
mp_obj_t glass_ppa_timeouts(mp_obj_t ppa);
mp_obj_t glass_dsi_overlap_stats(mp_obj_t self_in);

void glass_dsi_cursor_tick(glass_dsi_obj_t *c);

// modmoy_glass_rot.c
mp_obj_t glass_rot_overlap_stats(mp_obj_t self_in);
void glass_rot_cursor_tick(glass_rot_obj_t *c);

#endif // MOY_GLASS_PRESENT

#endif
