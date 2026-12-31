// The run's context: the one context a Lua or compiled app's UI tree draws in
// (moy_uitree.h's uit_run_frame over moy_ui_run_with), over
// native/moy_ui/moy_ui_api.h, where the console's Python passes its own
// (moy_ui_api.h's moy_ui_api_<verb>).
//
// A frame draws into the run's draw target through the RUN sink: the canvas a
// cart's own verbs draw on (for a compiled app moycore_ui_target, an owed or
// kept frame on the screen written in first, as libmoy's verbs do), lent to
// the primitives as a canvas row of its own -- its pixels, its size, the
// whole canvas as the clip, no camera, the canvas's index-to-pixel words as
// the palette. How it draws is the snapshot's face word (SNAP_FACE, the
// console's AppFace.ui_face): the font scale of the canvas, the desk's rows,
// and for a responsive app (one that defines `_layout`) the shell's look --
// a ROW sink in MOY_UI_LOOK_APP, the theme's faces and icons, its block at
// the palette's 64..127 -- where a game's or a fixed app's draws as a cart's,
// in petme128 and the look below. Around each frame the run's libmoy draw
// state (camera, clip, pal, palt, the screen palette, fillp) is saved, reset,
// and restored after, so the page looks the same whatever the cart left set
// and the cart finds its state as it left it.
//
// A cart's colours are the RUN look's (MOY_UI_LOOK_RUN): the style resolved
// against the live theme's token row, rebuilt when its generation moves and
// read under native/moy_app's seqlock, so a frame runs on the run's own
// thread with no hop and no upcall.
//
// The engine's state is the RUN's own, not the app's memory: one context
// (one run at a time), reset when a run opens (moycore_ui_snap's serial) and
// begun by the first frame of each tick over the run's snapshot, so a page
// moves focus and takes its keys from the input the cart's btnp reads.

#ifndef MOY_UI_RUN_H
#define MOY_UI_RUN_H

#include <stddef.h>
#include <stdint.h>

#include "moy_ui.h"

#include "moy_ui_api.h"

// The run's draw target, from the module that drives the run (moycore_wasm.c on
// an image, runtime/host/moyhost_wasm.c on the host): a libmoy moy_canvas, or NULL
// while no compiled run is open.
void *moycore_ui_target(void);
// A compiled app's canvas draw, from that module: its exported
// `_uitree_draw(node, x, y, w, h)` called inside the frame (native/moy_uitree's
// face calls it for each canvas the walk draws). 1 drawn, 0 the module exports
// none, -1 it trapped.
int moycore_ui_draw_call(int32_t node, int32_t x, int32_t y, int32_t w, int32_t h);
// A compiled app's canvas keys=, from that module: its exported
// `_uitree_keys(node)`, called before the frame while that canvas holds focus.
// 1 it took the tick's keys, 0 it left them (or the module exports none), -1
// it trapped.
int moycore_ui_keys_call(int32_t node);

// The run's snapshot (native/moycore/moycore_run.h: SNAP_LEN words, NULL
// with no run), the tick it is of and the run's serial: moycore_run.c's.
const int32_t *moycore_ui_snap(uint32_t *tick, uint32_t *serial);
// The run's ticks' dt in ms since the last call (the host's injected clock,
// moycore_run.c's), which the frame begun next takes as its motion's.
int32_t moycore_ui_dt_take(void);
// The snapshot's slots the engine reads (moycore_run.h's SNAP_*).
enum {
    MOYCORE_UI_SNAP_BTN = 0, MOYCORE_UI_SNAP_BTNP = 1, MOYCORE_UI_SNAP_X = 6,
    MOYCORE_UI_SNAP_Y = 7, MOYCORE_UI_SNAP_PTR = 8, MOYCORE_UI_SNAP_KEY = 10,
    MOYCORE_UI_SNAP_FACE = 14, MOYCORE_UI_SNAP_ROOM_X = 15, MOYCORE_UI_SNAP_ROOM_Y = 16,
    MOYCORE_UI_SNAP_ROOM_W = 17, MOYCORE_UI_SNAP_ROOM_H = 18, MOYCORE_UI_SNAP_KEY_PRESS = 32,
    MOYCORE_UI_SNAP_MODS = 33,
    MOYCORE_UI_SNAP_WHEEL_X = 34, MOYCORE_UI_SNAP_WHEEL_Y = 35
};
// The face word's bits: the surface is a window's body (the page's ground is
// the window's), the frame lays out on the desk's rows (MOY_UI_DESK), it is a
// responsive app's (the shell's look), the board's tap floor stands
// (moy_ui.h's MOY_UI_TAP), and from FS_SHIFT the font scale its text draws at
// (0: 1). A game's is its window bit alone.
enum {
    MOYCORE_UI_FACE_WINDOW = 1, MOYCORE_UI_FACE_DESK = 2, MOYCORE_UI_FACE_LOOK = 4,
    MOYCORE_UI_FACE_TAP = 8, MOYCORE_UI_FACE_FS_SHIFT = 8
};

// Whether the run open now drew a page whose focus is a field
// (moy_ui_api_typing): 0 where it drew none. Begins no frame.
int moy_ui_run_typing(void);
// The press the run's page holds ends untapped (moy_ui_api_press_end).
void moy_ui_run_press_end(void);
// The field whose edit is open in the run's frame drawn last
// (moy_ui_api_typed): 0 where none is or no run is open.
int moy_ui_run_typed(int32_t out[2]);
// The on-screen keyboard's Show over the run's focused field, and the run's
// focused stop scrolled into view by its next frame (moy_ui_api_reveal,
// moy_ui_api_show_focus).
void moy_ui_run_reveal(int on);
// The on-screen keyboard's key over the run's context (moy_ui_api_glass_key).
void moy_ui_run_glass_key(int key);
void moy_ui_run_show_focus(void);
// The host's back over the run's frame drawn last (moy_ui_api_back): 1 where
// the app takes it, 0 where the host leaves the app; `take` 0 only asks.
int moy_ui_run_back(int take);
// Whether the host took the way back the run's frame drawn last offered
// (moy_ui_api_way_taken): 1 once, then 0.
int moy_ui_run_way_taken(void);
// The title of the top page of the run's frame drawn last
// (moy_ui_api_page_title), NULL with no run open.
const char *moy_ui_run_page_title(void);
// Whether that page stands without the host's bar (moy_ui_api_page_barless), 0 with no run open.
int moy_ui_run_page_barless(void);
// MOY_UI_PAGE_* of that page (moy_ui_api_page_over), 0 with no run open.
int moy_ui_run_page_over(void);
// The engine whose page the run's frame drew, and how it answers its band's
// hints (uit_hints' shape): the UI tree's run frame names it each frame
// (moy_uitree_run.c), and moy_ui_run_hints asks it only when called.
void moy_ui_run_hinter(int (*fn)(void *e, char *buf, size_t cap), void *e);
// Who takes a tick's keys ahead of the page (a text editor's document): the UI tree's run frame
// names it each frame (moy_uitree_run.c), and the next tick's begin hands it the input and the
// key pressed (moy_input.h's event: its code, its modifiers << 16); answering nonzero, the page
// sees none of them. `fn` NULL, or a call naming `e`, lets it go.
void moy_ui_run_keyer(int (*fn)(void *e, const int32_t *in, int32_t press), void *e);
void moy_ui_run_forget(void *e);
// The band's hints of the run's frame drawn last, each verb then its words,
// every one ended by a newline ("more\nPlayer\n"): what the console's
// system menu offers for the pad's X and Y. NULL with no run open, "" with
// no page or more hints than its buffer holds.
const char *moy_ui_run_hints(void);
// The console's Paste fired: the run's frame begun next takes `text`
// (moy_ui_api_paste), its focused field inserting it. The console's host
// calls it for a Lua or compiled run.
void moy_ui_run_paste(const uint8_t *text, size_t n);
// The frame's steps beyond its presses, for the run's frame begun next
// (moy_ui_api.h's MOY_UI_IN_REP and MOY_UI_IN_KEYREP: a held key's repeats,
// the trackball's steps, a held key's typing): the console's host calls it
// each frame of a Lua or compiled app, as an app's own host fills them.
void moy_ui_run_steps(int32_t rep, int32_t keyrep);
// The pad buttons no cart reads pressed this tick, for the run's frame begun
// next: bit 1 its X, bit 2 its Y (moy_uitree.h's UIT_PAD_X and UIT_PAD_Y), which
// a page's menu and more roles answer. The console's host calls it each frame
// of a Lua or compiled app, beside moy_ui_run_steps.
void moy_ui_run_pad(int32_t pressed);
// The role keys of the run's frame begun this tick into out: its typed key (0
// where the app took the tick's keys) and its pad presses (moy_ui_run_pad).
// Each is handed out once: a second frame in the tick reads 0s.
void moy_ui_run_role_keys(int32_t out[2]);
// The app took this tick's keys (a canvas's keys= while it holds focus): the
// run's frame begun next sees no press, typed key or step, its pointer as it is.
void moy_ui_run_keys_taken(void);

// A game's page's pass of the run's frame begun next (moy_uitree_run.c), of
// which a tick may have several (a match's, one a player): the buttons
// pressed, and of the snapshot's other input its keys, its pointer, neither;
// MOY_UI_RUN_MATCH is a match's, with no tap floor, which is one console's.
enum { MOY_UI_RUN_KEYS = 1, MOY_UI_RUN_POINTER = 2, MOY_UI_RUN_MATCH = 4 };
void moy_ui_run_own(int32_t btnp, int what);
// Whether the frame after the one drawn last shows what it did not: the input
// it took acts after its pass, or the pass owes the next (moy_ui_api_owes).
int moy_ui_run_owes(void);
// The canvas of the frame begun next is one only the run draws on, holding the
// page as its last frame left it (a window's own): `pf` the console's frame
// words (MOY_UI_PF_*), `cost` what a move costs it (MOY_UI_HP_COST). A frame
// not told so draws whole.
void moy_ui_run_keeps(const int32_t *pf, int cost);
// The canvas of the frame begun next is one of `k` buffers a full screen presents in turn, `pf`
// the console's frame words: where its page is alone on them, a frame of which a picture alone
// moved draws that place and what the buffer lacks (moy_ui_api_host_lacks).
void moy_ui_run_turns(const int32_t *pf, int k);
// What the run's last frame changed of its canvas (moy_ui_api_change_box).
int moy_ui_run_changed(int32_t out[8]);
// Whether the canvas of the frame begun last holds the page as the frame
// before drew it, under the theme it has now: a frame that shows nothing new
// may stand (moy_ui_api_host_rest).
int moy_ui_run_holds(void);
// The pages' slide (moy_ui_api.h's THE PAGES' SLIDE) of the run's page: whether the console can
// show one in the next frame begun, and moy_ui_api_pan's answer (0 with no run open).
void moy_ui_run_pans(int on);
int moy_ui_run_pan(int32_t out[MOY_UI_PAN_LEN]);
// The side the next frame begun is a peek of (moy_ui_api_peek's word), before it begins.
int moy_ui_run_peek(void);
moy_ui_ctx_t *moy_ui_run_now(void);             // the run's context, NULL with no run open
// What the run's page shows moved since its last frame drew (a state written on
// a tick that draws nothing): the frame begun next shows it.
void moy_ui_run_moved(void);
// Whether an app on the UI tree has a frame to draw now: the one drawn last
// owes the next, its page moved since (moy_ui_run_moved, or what `fn` says of
// the page `e` its last frame drew: uit_due) or moves on its own, or it has
// drawn none.
int moy_ui_run_due(void);
void moy_ui_run_duer(int (*fn)(void *e), void *e);
// The inks the open run's look takes in place of its theme's, palette indices
// (-1: the theme's): its text, its dim text and the focused part's.
void moy_ui_run_inks(const int16_t ink[3]);

// A drawing of the caller's over the run's frame, as a row draws: `fn` is
// called with the run's context (begun for this tick), the RUN sink over
// `target`, the surface the frame lays out in (the run's content rect) and
// the snapshot's face word, the run's draw state saved around it. Answers
// what `fn` answers, or -MOY_UI_STALE / -MOY_UI_NOMEM where no run or context
// could be had. The UI tree engine's frame on a run (moy_uitree.h's
// uit_run_frame) is its caller.
typedef int (*moy_ui_run_fn)(void *ud, moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t surface,
                             int32_t face);
int moy_ui_run_with(void *target, moy_ui_run_fn fn, void *ud);

// Where the run's frame lies: 1 on a desk, else 0, and its content rect's
// size into `size`. 0, 0 and 0 where no run is open.
int moy_ui_run_place(int32_t size[2]);

#endif // MOY_UI_RUN_H
