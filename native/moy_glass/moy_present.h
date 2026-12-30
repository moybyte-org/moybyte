// Present: the compositors' frame state machines (docs/history/kernel_survival_2026-10.md
// §3.4, docs/surface_model_v1.md §4).
//
// The ENGINE owns the frame state -- which buffer is drawn into, which ships,
// what is still in flight -- and the BOARD owns the transport, through an ops
// table: native/moy_flush's split one tier up. Pure C over the ops, so the host
// drives every state machine here with a fake transport (moy_glass_host.c) and
// a board with its panel module's kernel entries (MOY_KERNEL_PANEL).
//
// BANDED (T-Deck, Guition S3): a ping-pong of PSRAM framebuffers a panel
// module ships band by band from its core-0 feeder. present() is three steps:
// drain the previous frame's residue, swap so the buffer just drawn becomes the
// front, kick it and return, so the next frame renders while the panel reads.
// With one buffer, or a transport with no kick, present() ships synchronously.

#ifndef MOY_PRESENT_H
#define MOY_PRESENT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_l2.h"
#include "moy_screen_slot.h"           // moy_sized_t
#if __has_include("sdkconfig.h")
#include "sdkconfig.h"
#endif

#define MOY_PRESENT_MAX_FBS 4

typedef struct {
    // Wait out the frame in flight; false when it did not go out cleanly.
    bool (*drain)(void *ctx);
    // Hand framebuffer `n` to the feeder and return; nonzero is the PREVIOUS
    // frame's transport error, raised before this one is handed over (and then
    // nothing is kicked). NULL: the transport cannot overlap.
    int (*kick)(void *ctx, int n);
    // Ship framebuffer `n` and wait it out; nonzero on failure.
    int (*show)(void *ctx, int n);
    void *ctx;
    // Copy framebuffer `src` into `dst`, whole: started, and on its way until
    // `copied`, which waits for it. A transport with no engine copies here.
    // NULL: the run's frames alternate as the shell's do (THE RUN'S GROUND).
    void (*copy)(void *ctx, int dst, int src);
    void (*copied)(void *ctx);
    // Whether framebuffers `a` and `b` differ, read at every fourth row
    // starting at row `phase` (0..3), but the `skip_h` rows from `skip_y`: a
    // run's drawing before its cover.
    bool (*differ)(void *ctx, int a, int b, int phase, int skip_y, int skip_h);
} moy_banded_ops_t;

// THE RUN'S GROUND. A game that fills the panel draws straight into these
// buffers, and what its last frame left is under its next one, as on a board
// whose games have a canvas of their own: a cart may paint once and then add
// to it. So a run's frame starts on `ground`, the buffer with its last picture
// (moy_banded_frame), and moves to the other one at the first thing that
// paints over all of it (moy_banded_cover: a cls, a layer, a rectangle or a
// map over the whole canvas). Such a frame copies nothing and waits for
// nothing. A frame with no cover draws on the picture itself, once, while the
// panel may still be reading it; from then on each present copies the ground
// ahead into the buffer the next frame draws into, for as long as frames go
// uncovered and MOY_BANDED_BARE covered ones after them.
//
// What the console draws over a run (a banner, a menu, a chip) is not the
// run's: moy_banded_over puts it on a copy and the ground stays clean. The
// pointer alone is stamped on the ground, since the console keeps what lies
// under it (runtime/toolkit/pointers.py's Under) and puts it back: `skip_y`
// and `skip_h` are its rows. The on-screen keyboard, up over a game for
// minutes, is drawn on the picture itself while the run paints over all of it
// every frame (moy_banded_keys). A run that stops to under the keyboard has
// the keyboard's rows in its picture (`keys`) until it next covers, and the
// console paints them over once the keyboard is gone.
//
// A cart that draws BEFORE it covers would show that drawing where the panel
// has not read the ground yet. The copies of its first MOY_BANDED_BARE frames
// find it: a difference at the cover keeps them coming. A cart that starts to
// after those shows it until a frame goes uncovered; looking for it then would
// cost a copy and a compare in a game that needs neither.
#define MOY_BANDED_BARE 8

enum { MOY_BANDED_SHELL = 0, MOY_BANDED_OPEN, MOY_BANDED_COVERED };

typedef struct {
    const moy_banded_ops_t *ops;
    uint8_t nfbs;
    uint8_t back;               // the buffer this frame draws into
    uint8_t overlap;            // kick/drain, or show
    uint32_t presents;
    int8_t front;               // the buffer last shipped, or -1
    int8_t ground;              // a run's last picture with nothing over it, or -1
    uint8_t turn;               // MOY_BANDED_*: whose frame this is, and whether it covered
    bool ahead;                 // `back` has, or is taking, a copy of the ground
    bool over;                  // the console draws on a copy of this frame
    bool keys;                  // the run's picture has the keyboard's rows in it
    uint8_t bare;               // presents that still copy ahead
    int16_t skip_y, skip_h;     // the ground's rows the pointer is stamped in
    uint32_t copies;            // copies ahead and for an overlay, since init
} moy_banded_t;

void moy_banded_init(moy_banded_t *b, const moy_banded_ops_t *ops, int nfbs,
                     bool overlap);
// The frame is drawn: ship it. Returns the transport's error, 0 when none.
int moy_banded_present(moy_banded_t *b);
// Leave no panel transfer in flight.
bool moy_banded_fence(moy_banded_t *b);
// A run's frame starts, and again changes nothing until it is presented:
// `back` is its picture from here. One that is not presented goes on.
// `skip_y`, `skip_h`: the rows the pointer is stamped in, 0 rows for none.
void moy_banded_frame(moy_banded_t *b, int skip_y, int skip_h);
// Everything is about to be painted over: `back` is where. Nothing outside a
// run's frame, or after the first in one.
void moy_banded_cover(moy_banded_t *b);
// The console is about to draw over the run's frame. `sure`: the run's next
// frame starts with a cover (its declared background), so nothing is kept.
void moy_banded_over(moy_banded_t *b, bool sure);
// The on-screen keyboard is about to be drawn: whether it goes on the picture
// itself, this frame and the last MOY_BANDED_BARE having covered.
bool moy_banded_keys(moy_banded_t *b);
// The keyboard is gone and the run's frame begun: whether its rows are in the
// picture, for the caller to paint over.
bool moy_banded_unkey(moy_banded_t *b);
// The frame is not in `back` (a compiled cart's, shown from its memory), or
// is the shell's: no picture is kept of it, and no copy is on its way.
void moy_banded_shell(moy_banded_t *b);
// Whether `back` holds nothing anybody will read: a predicted layer copy may
// land in it before the frame starts.
bool moy_banded_spare(const moy_banded_t *b);
// The buffer the last presented frame drew into, for a copy out of it into
// the one this frame draws into (`copy_last`): the drawn-into buffer itself
// with one, and in a run's frame its ground; -1 before a frame was presented.
// A feeder still reading it reads alongside the copy.
int moy_banded_last(const moy_banded_t *b);

// DSI (Waveshare P4): moy_dsi SCANS a PSRAM framebuffer continuously, so a
// present is a zero-copy switch of the scanned buffer, not a transfer. With
// three buffers a frame whose async composite (the PPA's game blit, a window
// stamp) still flies is QUEUED: its show waits for the composite, drawing
// moves to the next buffer, and a buffer still read by a queued op is fenced
// before it is drawn into again. A show takes effect at the panel's next
// refresh, so with three the buffer the next frame draws into is never the one
// on glass: a queued window stamp that has landed is shown before the next
// frame draws (the loop's `landed` stage), or before or after a drag frame's
// restore (`show_landed`, asked by the WM at both), or, landing later still,
// when that frame flushes, a whole frame before the buffer it leaves is drawn
// into; when every other buffer still holds a queued show they are fenced and
// shown; and the pre-frame hook waits out the refresh that takes the
// drawn-into buffer off glass (the panel's refresh count, `refreshes`). With
// two the deferred frame is shown at the loop's pre-frame hook
// (present_pending); with one, present is the cache writeback alone.

// The async-overlap meters, in order: every DSI compositor returns
// THIS field set from `overlap_stats()`, whatever its path does internally.
// `runtime/frame_loop.PerfSampler` deltas the tuple and the PERF line prints
// five of the slots as `ppa=` with `fence_us`/`game_us` as fence_ms/gfence_ms,
// so a compositor that answered a slot with some other counter would print one
// board's number under every board's label. A slot whose mechanism this path
// does not have is None -- the absence rule, because 0 is also what a broken
// meter reads as.
//
//   deferred  composites kicked async whose scan-out switch was held a loop --
//             the denominator for the rest.
//   obsolete  queued shows a newer full paint replaced: composited, unseen.
//   fences    blocking waits that free the next paint target -- a fence of the
//             DMA still reading it, or of the refresh still scanning it -- and
//             fence_us their cost. One per deferred frame means the extra
//             framebuffer buys nothing.
//   game_n    the blocking fence in present_pending() -- the one that must land
//             before the cart's tick overwrites the composite's source -- and
//             game_us its cost. It runs inside FrameLoop's UNTIMED present()
//             hook, so this is the only place it is visible.
//   timeouts  moy_ppa fences that gave up. Must stay 0, and a fence cannot
//             RAISE (it runs where a throw would take the desktop down), so
//             this is the only sign of a wedge.

enum { MOY_DSI_GAME = 0, MOY_DSI_STAMP = 1 };

typedef struct {
    void (*show)(void *ctx, int n);         // msync + switch scan-out to n
    void (*msync)(void *ctx);               // single buffer: the writeback alone
    void (*ppa_sync)(void *ctx);            // every PPA op landed
    bool (*ppa_done)(void *ctx);            // ...without waiting; NULL: unknown
    // A compiled cart's frame snapshot has landed (moy_ppa.snap); NULL: none.
    void (*snap_wait)(void *ctx);
    uint32_t (*ticks_us)(void *ctx);
    // Panel refreshes since init (moy_dsi.refreshes); NULL: a show takes
    // effect when it returns.
    int32_t (*refreshes)(void *ctx);
    // The buffer the next frame draws into, off glass: the pointer's plane
    // puts its stamp back (moy_cursor.h). NULL: none.
    void (*claim)(void *ctx, int n);
    void *ctx;
} moy_dsi_ops_t;

typedef struct {
    const moy_dsi_ops_t *ops;
    uint8_t nfbs;
    uint8_t back;
    bool composite_pending;     // this frame's composite flies (the canvas sets it)
    int8_t pending;             // two buffers: the deferred show, or -1
    uint8_t npend, nbusy;
    uint8_t pend[MOY_PRESENT_MAX_FBS];      // queued shows, oldest first
    uint8_t kind[MOY_PRESENT_MAX_FBS];      // ...and what each one waits for
    uint8_t busy[MOY_PRESENT_MAX_FBS];      // buffers a queued op still reads
    bool game_late;             // the queued game show reads no cart memory (below)
    uint32_t deferred, obsolete, fences, fence_us, game_n, game_us;
    uint8_t front;                          // the buffer last shown
    uint32_t shows;                         // shows since init
    uint32_t seq[MOY_PRESENT_MAX_FBS];      // each buffer's last show, by `shows`
    int32_t rseq[MOY_PRESENT_MAX_FBS];      // ...and the refresh count it was made at
    int8_t last;                            // the buffer the last frame drew into, or -1
} moy_dsi_t;

void moy_dsi_init(moy_dsi_t *d, const moy_dsi_ops_t *ops, int nfbs);
// The frame is drawn: show it, or queue it behind its composite. `stamp`
// says the binding just kicked a deferred window stamp into this buffer.
void moy_dsi_present(moy_dsi_t *d, bool stamp);
// Before a frame kicks its own composite: show the queued frames whose
// composites have landed, so their shows reach a refresh while this one's
// DMA flies.
void moy_dsi_show_landed(moy_dsi_t *d);
// The layer a queued stamp is read from is about to be drawn on: the stamp
// fenced and its frame shown.
void moy_dsi_land_stamp(moy_dsi_t *d);
// The loop's pre-frame hook: show what the last present deferred, fencing
// only when the cart's next draw would overwrite a composite's source -- the
// game composite, and the snapshot of a compiled cart's frame beside it.
void moy_dsi_present_pending(moy_dsi_t *d);
// A LATE GAME SHOW. A game frame composited from the compositor's own copy
// (`game_late`, set with `composite_pending` before its present) leaves
// nothing reading the cart's memory, so the pre-frame hook does not wait for
// it: it shows it if its composite has landed, and otherwise leaves it
// queued for moy_dsi_show_game, which the front calls once the cart's next
// frame is under way, and which waits for the composite and shows it.
void moy_dsi_show_game(moy_dsi_t *d);
// No PPA op in flight and no deferred show unpresented.
void moy_dsi_fence(moy_dsi_t *d);
// The buffer the last presented frame drew into, for a copy out of it into
// the one this frame draws into (`copy_last`): a queued op still writing it
// has landed. The drawn-into buffer itself where there is one; -1 before a
// frame was drawn, or while it is the drawn-into buffer still (two buffers,
// a deferred show).
int moy_dsi_last(moy_dsi_t *d);
// Copy the w x h block at (x, y) of one RGB565 picture into the same place of
// another, both `stride` bytes a row: copy_last's CPU half.
void moy_present_copy_rect(void *dst, const void *src, int stride, int x, int y,
                           int w, int h);

// ROTATED DSI (Guition P4): a LANDSCAPE desk on PORTRAIT glass. The console
// paints one of two persistent landscape paint buffers and present ROTATES it
// onto a portrait scan buffer on the PPA -- the whole buffer for an
// undescribed frame, the rects the WM noted for a damage frame, ONE scale+
// rotate op straight from the game canvas for a quiet game frame -- with a
// stale list per scan buffer so a rect frame never lands on a buffer missing
// what the frame before painted. Every frame's ops are queued; its show waits
// for the loop's pre-frame hook. moy_present_rot.c's header is the why of
// each rule.
//
// Buffers are named, not pointed at: the binding maps each id to its own.

typedef struct {
    int16_t x, y, w, h;
} moy_rect_t;

enum {
    MOY_ROT_FB0 = 0,            // the scan buffers 0..2
    MOY_ROT_PAINT0 = 3,         // the paint buffers 3..4
    MOY_ROT_SCRATCH = 5,        // the game canvas's copy a queued rotate reads
    MOY_ROT_GAME = 6,           // the game canvas, or a compiled cart's snapshot
    MOY_ROT_PIC = 7,            // a compiled cart's patch picture
    MOY_ROT_STAMP_DST = 8,      // the deferred window stamp
    MOY_ROT_STAMP_SRC = 9,
};

#define MOY_ROT_STALE_LIMIT 6           // more distinct stale rects: a full rotate
#define MOY_ROT_STALE_CAP 8
#define MOY_ROT_DAMAGE 32               // noted rects a frame keeps
#define MOY_ROT_DAMAGE_RECTS 3          // above this many, their bounding box
#define MOY_ROT_DAMAGE_TENTHS 6         // a description over 6/10 of the frame: full
#define MOY_ROT_STRIPS 4                // bar strips a quiet frame may carry
#define MOY_ROT_BESIDE 3                // rects written beside a quiet game a frame may carry
#define MOY_ROT_RECTS 8                 // game + damage + strips, after coalescing
#define MOY_ROT_BOUNCE_MIN_PX (384L * 1024L)
// An RGB565 picture the PPA writes is this many pixels wide a row at least
// as often: its rows start and end on the PSRAM cache line (moy_ppa.h's
// MOY_CACHE_LINE, the same line).
#define MOY_ROT_ALIGN_PX (MOY_L2_LINE / 2)

typedef struct {
    void (*show)(void *ctx, int n);
    int32_t (*refreshes)(void *ctx);    // NULL: the panel has no refresh count
    void (*ppa_sync)(void *ctx);
    bool (*ppa_done)(void *ctx);
    void (*ppa_wait)(void *ctx, int keep);
    void (*snap_wait)(void *ctx);
    // A rotate; queued when nb. -1: the full queue refused a queued submit (a
    // blocking one that fails raises in the binding).
    int (*rotate)(void *ctx, bool nb, bool wb, int dst, int dw, int dh, int dx,
                  int dy, int src, int sw, int sh, int sx, int sy, int w, int h,
                  int angle);
    int (*rotate_scale)(void *ctx, bool nb, bool wb, int dst, int dw, int dh, int dx,
                        int dy, int src, int sw, int sh, int scale, int angle,
                        const int16_t *blk);  // blk: x, y, w, h of src, or NULL
    // The SRAM-bounce rotate: its transactions, 0 for a refused queue, <0 when
    // the pipeline is not to be had. NULL: none.
    int (*bounce)(void *ctx, int fb, int pw, int ph, int fx, int fy, int paint,
                  int w, int h, int sx, int sy, int bw, int bh, int angle, bool nb);
    // A quiet game frame's copy and scale in one queued job: MOY_ROT_GAME
    // (sw x sh) copied into MOY_ROT_SCRATCH, then scaled and turned by
    // `angle` into scan buffer `fb` at (px, py). Its transactions (2, the
    // copy's first), 0 when this frame takes the engine's copy, <0 when it
    // is not to be had. NULL: none.
    int (*copy_scale)(void *ctx, int fb, int pw, int ph, int px, int py, int sw, int sh,
                      int scale, int angle);
    // A sized frame (THE SIZED FRAME, below), or a game canvas a fraction of
    // sixteenths big, from `src` (sw x sh) into scan buffer `fb` at (px, py),
    // scaled by sx and sy sixteenths and turned by `angle`. As rotate_scale: queued when nb, -1 for a refused queue.
    // NULL: none.
    int (*rotate_sized)(void *ctx, bool nb, int fb, int pw, int ph, int px, int py, int src,
                        int sw, int sh, int sx, int sy, int angle);
    void (*paint)(void *ctx);           // composite the game into the paint buffer
    bool (*quiet)(void *ctx);           // nothing but the game drew this frame
    void (*scratch)(void *ctx, size_t n);   // MOY_ROT_SCRATCH holds n bytes
    uint32_t (*ticks_us)(void *ctx);
    // The scan buffer a frame is rotated into, before any op writes it: the
    // pointer's plane puts its stamp back (moy_cursor.h). NULL: none.
    void (*claim)(void *ctx, int fb);
    // A stale rect of scan buffer `src` about to be copied into `dst` at the
    // same place, in portrait pixels, said before the copy reads `src`: what
    // it carries of the plane's stamp is scrubbed at dst's show, and the
    // plane stamps `src` no more until then. NULL: none.
    void (*carried)(void *ctx, int dst, int src, int x, int y, int w, int h);
    void *ctx;
} moy_rot_ops_t;

typedef struct {
    int sw, sh, ox, oy, scale;
    int sx, sy;                 // a sized frame's or a fraction's scales, sixteenths; 0: `scale`
    bool direct, frame;
    int16_t bx, by, bw, bh;     // a compiled cart's view block of the snapshot
    int rows;                   // ...its patch picture's rows
    int npatch;
    int16_t patches[6 * 4];     // (bx, by, bw, bh, landing x, landing y) each
} moy_rot_game_t;

typedef struct {
    int dw, dh, x, y, sw, sh;
} moy_rot_stamp_t;

typedef struct {
    const moy_rot_ops_t *ops;
    int pw, ph, w, h, angle;
    int32_t seq[3], rseq[3], shows;
    int front, back, pi, pending, keep;
    bool async, bounce, copy_scale, has_game, has_stamp;
    bool game_painted;          // the marked game is in the paint buffer already
    int32_t bounce_min_px;      // a block this big goes through the bounce
    bool stale_full[3];
    uint8_t nstale[3];
    moy_rect_t stale[3][MOY_ROT_STALE_CAP];
    int ndamage;
    moy_rect_t damage[MOY_ROT_DAMAGE];
    int nbeside;
    moy_rect_t beside[MOY_ROT_BESIDE];
    int nstrips;
    uint8_t strip_moved;        // bit i: strips[i] changed since it was last presented
    moy_rect_t strips[MOY_ROT_STRIPS];
    moy_rot_game_t game;
    moy_rot_stamp_t stamp;
    uint32_t vsync_waits, full_n, full_us, rect_n, rect_us, copies, grown;
    uint32_t dmg_n, dmg_rects, dmg_declined, bounced, stamp_n, refused;
    uint32_t def_n, pres_n, late_n, fences, fence_us, wait_n, wait_us;
    uint32_t strip_n, strip_covered, copied;
    bool flushed, flushed_stamp;    // a frame was flushed; its first op a stamp
} moy_rot_t;

moy_rect_t moy_rot_rect(int x, int y, int w, int h, int angle, int lw, int lh);
moy_rect_t moy_unrot_rect(int px, int py, int pw, int ph, int angle, int lw, int lh);
void moy_rot_init(moy_rot_t *r, const moy_rot_ops_t *ops, int pw, int ph, int angle,
                  bool async, bool bounce);
void moy_rot_set_angle(moy_rot_t *r, int angle);
void moy_rot_note_damage(moy_rot_t *r, int x, int y, int w, int h);
// The game this frame marked, composited into the paint buffer NOW rather
// than at the flush: the console paints over it (the pause card, a toast
// over a fullscreen game; the S3 fold's `disarm_scale_fold`), and the
// flush then rotates the paint buffer that holds both, never the game
// alone and never the game composited over them. No-op with none marked.
void moy_rot_paint_game(moy_rot_t *r);
// Before a frame marks the game given: one it marked elsewhere (another
// window's) lands in the paint buffer, under this one, and its rect is noted
// beside it. The compositor holds one marked game, and one marked again in
// its own place is replaced.
void moy_rot_next_game(moy_rot_t *r, int sw, int sh, int ox, int oy, int s16);
// The marked game's size, place and scale in sixteenths; `direct`: a quiet
// frame may scale it straight to the glass (a fraction only where the engine
// has rotate_sized and the game's rows are whole cache lines).
void moy_rot_place(moy_rot_t *r, int sw, int sh, int ox, int oy, int s16, bool direct);
// A rect the frame wrote beside the game, inside the paint buffer (the
// touch pad the kernel's front draws, native/moy_input/moy_tpad.h): clear
// of the game they ride a quiet game frame, rotated from the paint buffer;
// a frame that is not one rotates the whole buffer, which holds them.
void moy_rot_note_beside(moy_rot_t *r, int x, int y, int w, int h);
void moy_rot_set_strips(moy_rot_t *r, const moy_rect_t *rects, int n);
void moy_rot_strip_moved(moy_rot_t *r, int x, int y, int w, int h);
int moy_rot_on_glass(const moy_rot_t *r);
// The landscape pixels past which a frame's description is declined and the
// frame is rotated whole (MOY_ROT_DAMAGE_TENTHS of the frame).
long moy_rot_full_px(const moy_rot_t *r);
void moy_rot_flush(moy_rot_t *r);
void moy_rot_present_pending(moy_rot_t *r);
void moy_rot_fence(moy_rot_t *r);
// The paint buffer (0 or 1) the last flushed frame drew into, for a copy out
// of it into the one this frame paints (`copy_last`): a deferred stamp it
// queued into that buffer has landed. -1 before a frame was flushed.
int moy_rot_last(moy_rot_t *r);

// THE GAME COMPOSITE (moy_present_game.c): a game canvas, scaled by `s16`
// sixteenths, into a P4 compositor's picture -- the console's canvas, the rotated
// compositor's paint route and the kernel's front all take it. Settings' Game
// picture, Sharp (moy_game_crisp), picks the PPA's banded nearest, else the PPA's
// bilinear scale, and the CPU kernel's nearest where the PPA does not take
// it; an error on the bilinear scale demotes the composite to the CPU
// kernel for the kernel's life. `frame`: a compiled cart's direct-colour
// frame, which keeps the bilinear scale under Sharp. Picture sizes in
// pixels.
enum {
    MOY_GAME_DONE = 0,          // composited, nothing in flight
    MOY_GAME_QUEUED = 1,        // a PPA op still writes dst: the show waits for it
    MOY_GAME_DEMOTED = -1,      // the PPA failed, now demoted; composited on the CPU
};
void moy_game_crisp(bool on);
// Whether the PPA's bilinear scale would take this composite: what a quiet
// frame of the rotated compositor scales straight from the game canvas.
bool moy_game_direct(int dw, int dh, int dx, int dy, int sw, int sh, int s16);
int moy_game_composite(uint16_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
                       const uint16_t *src, size_t scap, int sw, int sh, int s16,
                       bool defer, bool frame);

// THE SIZED FRAME (moy_present_game.c): a game's frame of another size than
// its canvas on a P4's glass, at moy_sized_place's place (moy_screen_slot.h).
// The canvas's box (x, y, w, h) of a picture `stride` pixels a row, black
// around the frame's place in it.
void moy_sized_box(uint16_t *dst, int stride, int x, int y, int w, int h, const moy_sized_t *p);
// The frame at its place by nearest, on the CPU: what a whole rotate of the
// paint buffer shows of it.
void moy_sized_paint(uint16_t *dst, int stride, const uint16_t *src, int sw, int sh,
                     const moy_sized_t *p);

#endif // MOY_PRESENT_H
