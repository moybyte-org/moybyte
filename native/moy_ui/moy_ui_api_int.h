// The public UI API's engine, inside (moy_ui_api.h is its outside): what
// its files share -- the stop flags, the floor's rects and clips, and the
// helpers one file defines and another calls, each named mua_*. Only the
// engine's files include it (README.md's file map).

#ifndef MOY_UI_API_INT_H
#define MOY_UI_API_INT_H

#include "moy_platform.h"

#include <string.h>

#include "moy_kmem.h"

// An instance's tables, kept from their first use: the main instance's for
// the board's life (nothing frees it), in the region (moy_kmem.h).
#define KEPT_ALLOC(I, n) ((I) == moy_ui_inst_main()                                   \
    ? moy_kalloc((n), MOY_LIFE_BOARD, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK)           \
    : moy_kalloc((n), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK))
#define KEPT_FREE(p) moy_kfree(p)

#include "moy_ui_api.h"
#include "moy_canvas.h"
#include "moy_theme.h"

#define MAGIC 0x6d756931u           // "mui1"
#define PAGE_SALT 0x9e3779b9u
#define SCROLL_SALT 0x85ebca6bu
#define DIALOG_SALT 0xc2b2ae35u
#define POPOVER_SALT 0x27d4eb2fu
#define NO_PAGE 0xffu
// A fade's rows at the scale: its first two barely tint, so ten read as
// D-09's eight (docs/history/look_2026-10.md).
#define FADE_H 10

// A stop's flags.
enum {
    STOP_PAGE = 1,          // a page's content rect: never focused, what a drag scrolls
    STOP_KEEP_LR = 2,       // a slider: left and right are its own
    STOP_KEEP_UD = 4,       // a list: up and down are its own...
    STOP_AT_TOP = 8,        // ...but up at its first row
    STOP_AT_END = 16,       // ...and down at its last
    STOP_HOLD = 32,         // nav = false on a part: focus, the keys, a held press are its
    STOP_NAV_OFF = 64,      // nav = false on a page: the engine moves no focus in it
    STOP_MODAL = 128,       // a dialog's or a popover's: while one is drawn, the others take no input
    STOP_DLG_BTN = 256,     // a dialog's button (focus opens on its body first)
    STOP_FIELD = 512,       // a text field: it takes the typed keys, and `a` is a letter
    STOP_ROWS = 1024,       // a list's or a table's rows on its page: `row` and `top` hold
    STOP_CARD = 2048,       // a dialog's or a popover's body: its scroll into view lands at once
    STOP_AT = 4096,         // placed by ui.at
    STOP_PIC = 8192,        // the app draws a picture in it (a card, a part)
    STOP_GEN = 16384,       // ...whose gen it gave
    STOP_GRID = 32768,      // a card of a grid
    STOP_QUIET = 65536,     // mua_stop's: a press or a hover draws no mark on it (its quiet)
};

// A rect by its edges: the floor's (moy_ui_api.c's floor section).
typedef struct {
    int32_t x0, y0, x1, y1;
} rc_t;

// The state bits whose marks a stop draws: a stop whose bits moved is
// drawn again on a shift frame.
#define MARKS (MOY_UI_ST_FOCUS | MOY_UI_ST_ACTIVATED | MOY_UI_ST_PRESSED | MOY_UI_ST_HOVER)

// What a stacked row draws inside: the page's content rect; on a shift
// frame, each piece of the frame's region in turn.
typedef struct {
    moy_canvas_row_t *row;
    int32_t saved[4];
    int on;
    moy_ui_ctx_t *c;                // NULL: one clip, no pieces
    int i, stacked;
    rc_t in, ext;
} clip_t;

// A draw over box b that no row clips (a fade, a hint band, a page's
// ground): through every piece it reaches on a shift frame, once otherwise.
#define EACH_PIECE(c, k, s, b) \
    for (int k##_ok = mua_clip_row((c), &(k), (s), (b), 0, (b)); k##_ok; k##_ok = mua_clip_next(&(k)))
// A stacked row's draw: clipped to `in`, through every piece it reaches.
#define EACH_ROW(c, k, s, b, stacked, in) \
    for (int k##_ok = mua_clip_row((c), &(k), (s), (b), (stacked), (in)); k##_ok; \
         k##_ok = mua_clip_next(&(k)))

// A text view's (moy_ui_api_text.c).
#define TEXT_SALT 0x27d4eb2fu
#define TEXT_PAD 8                  // the text's inset from the view's left, at the scale
#define TEXT_MARK 3                 // the current line's mark, in from the view's left
#define TEXT_WRAP_ROWS MOY_UI_TEXT_BREAKS

// A context's kept ring (moy_ui_api_kept.c).
typedef struct {
    const moy_ui_ctx_t *owner;          // NULL: free
    uint32_t used;                      // its last begin (kept_mem_t's count)
    uint8_t ri, n;                      // the newest slot, the slots held
    moy_ui_kept_t kt[MOY_UI_KEPT_RING];
} kept_ring_t;

// moy_ui_api.c
uint32_t mua_hash(const uint8_t *p, size_t n, uint32_t salt);
int mua_kmetric(int kind, int slot);
int mua_row_h(const moy_ui_ctx_t *c);
int mua_vrow_h(const moy_ui_ctx_t *c);
int mua_ctl_h(const moy_ui_ctx_t *c);
int mua_inside(moy_ui_box_t b, int x, int y);
int32_t mua_word(const uint8_t *w, int i);
const moy_ui_over_t *mua_over(const moy_ui_over_t *o);
int mua_find(const moy_ui_stop_t *v, int n, uint32_t id);
int mua_page_at(const moy_ui_stop_t *v, int n, int x, int y);
int mua_gap(int a0, int a1, int b0, int b1);
// The kept state of `id`; a fresh one of kind `kind` (MOY_UI_KEEP_*) where
// it has none and `kind` is not 0, counted as lost where every id is taken.
moy_ui_keep_t *mua_keep(moy_ui_ctx_t *c, uint32_t id, int kind);
// The edits' starts of context c in its instance given back: every one, or
// (id not 0) field id's (moy_ui_api_table.c).
void mua_edits_drop(moy_ui_inst_t *I, const moy_ui_ctx_t *c, uint32_t id);
moy_ui_keep_t *mua_keep_of(moy_ui_ctx_t *c, uint32_t id);
// The states context c keeps, by index below mua_kept_n: its own, then its lent block's.
int mua_kept_n(const moy_ui_ctx_t *c);
moy_ui_keep_t *mua_kept(const moy_ui_ctx_t *c, int i);
// Whether the keys type in field stop `f` (its record `k`, or NULL): its edit is open, or it is an
// edit="open" field whose edit opens as it draws.
int mua_field_types(const moy_ui_stop_t *f, const moy_ui_keep_t *k);
const moy_ui_stop_t *mua_page_of_keep(const moy_ui_stop_t *v, int n,
                                      const moy_ui_keep_t *k);
int mua_aim(moy_ui_keep_t *k, const moy_ui_stop_t *p, int32_t to);
const moy_ui_stop_t *mua_table_of(const moy_ui_stop_t *v, int n, uint32_t id);
int mua_same_box(moy_ui_box_t a, moy_ui_box_t b);
int mua_ground_of(const moy_ui_ctx_t *c);
moy_ui_keep_t *mua_page_keep(moy_ui_ctx_t *c);
// The open top-level page's rows, where they run past its view by no more
// than the gap a stacked row leaves under it: its view's height, so a page
// that holds its rows neither scrolls nor draws a thumb.
void mua_page_fit(moy_ui_ctx_t *c);
moy_ui_box_t mua_page_view(const moy_ui_ctx_t *c);
moy_ui_box_t mua_place_row(moy_ui_ctx_t *c, int h, int *stacked, int row);
moy_ui_box_t mua_place(moy_ui_ctx_t *c, int h, int *stacked);
rc_t mua_rc_of(moy_ui_box_t b);
int mua_rc_cut(rc_t *a, rc_t b);
int mua_rc_meets(rc_t a, rc_t b);
moy_ui_box_t mua_box_of(rc_t r);
int mua_armed(const moy_ui_ctx_t *c);
// Where a picture in `b` draws (moy_ui_api_card_clip): the page or scroll region it stands in,
// on a shift frame cut to the floor's rect it lies in (mua_floor_of).
moy_ui_box_t mua_pic_clip(const moy_ui_ctx_t *c, moy_ui_box_t b);
int mua_floor_holds(const moy_ui_ctx_t *c, moy_ui_box_t b);
int mua_floor_meets(const moy_ui_ctx_t *c, moy_ui_box_t b);
moy_ui_box_t mua_floor_of(const moy_ui_ctx_t *c, moy_ui_box_t b);

// -- moy_ui_api_pan.c: the pages' slide ----------------------------------------------------

int mua_pan_can(const moy_ui_ctx_t *c, int dx);     // whether a drag by dx takes the page along
void mua_pan_take(moy_ui_ctx_t *c, int x);
void mua_pan_move(moy_ui_ctx_t *c, int x, int dt);
void mua_pan_let(moy_ui_ctx_t *c);
void mua_pan_back(moy_ui_ctx_t *c);
void mua_pan_land(moy_ui_ctx_t *c);
int mua_pan_late(moy_ui_ctx_t *c, int p, int *x, int *y);     // the frame's pointer word, a press that waits set in
void mua_pan_tick(moy_ui_ctx_t *c, int dt);         // a begin's
int mua_outside_floor(const moy_ui_ctx_t *c, moy_ui_box_t b);
void mua_floor_add(moy_ui_ctx_t *c, rc_t b, int ground);
void mua_floor_rows(moy_ui_ctx_t *c, int y0, int y1, int ground);
// What a stop or a page draws before R opens on a shift frame, where the
// last frame drew no stop of its id at its box (moy_ui_api.c's comment).
void mua_floor_late(moy_ui_ctx_t *c, uint32_t id, int flags, int st, moy_ui_box_t b,
                    moy_ui_box_t in);
void mua_dlg_widen(moy_ui_ctx_t *c, int y0, int y1);
void mua_ground_fill(const moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b);
void mua_ground_due(moy_ui_ctx_t *c, const moy_ui_sink_t *s);
void mua_plan_moved(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int leaf);
int mua_clip_in(clip_t *k, const moy_ui_sink_t *s, moy_ui_box_t b);
void mua_clip_out(clip_t *k);
int mua_clip_meets(const moy_ui_sink_t *s, int y, int h, int m);
int mua_clip_row(moy_ui_ctx_t *c, clip_t *k, const moy_ui_sink_t *s, moy_ui_box_t b,
                 int stacked, moy_ui_box_t in);
int mua_clip_next(clip_t *k);
moy_ui_box_t mua_card_of(const moy_ui_ctx_t *c);
void mua_band_mark(moy_ui_ctx_t *c, moy_ui_box_t b, int stacked, int marks);
void mua_band(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int stacked);
void mua_group_close(moy_ui_ctx_t *c, const moy_ui_sink_t *s);
int mua_in_dialog(const moy_ui_ctx_t *c);
// Whether the frame records another stop where it is drawn: the page's stop
// leaves MOY_UI_API_MODAL of them to a dialog's or a popover's.
int mua_stop_room(moy_ui_ctx_t *c);
void mua_sig_mix(moy_ui_ctx_t *c, const void *p, size_t n);
void mua_sig_int(moy_ui_ctx_t *c, int32_t v);
int mua_stop(moy_ui_ctx_t *c, uint32_t id, moy_ui_box_t b, int flags, moy_ui_span_t name);
int mua_grey_hover(const moy_ui_ctx_t *c, moy_ui_box_t b);
// The last frame's stop of R (a shift frame's region) that this frame's stop
// i is, by its id, else NULL: the stops past a view come and go as it
// scrolls (mua_beyond), so the two frames' stops are matched by id, never
// by place.
const moy_ui_stop_t *mua_r_prev(const moy_ui_ctx_t *c, int i);
int mua_pic_note(moy_ui_ctx_t *c, const moy_ui_over_t *o, int pic);
void mua_pic_redraw(moy_ui_ctx_t *c, moy_ui_box_t r);
int mua_interact(int st);
int mua_mark_flags(int st, const moy_ui_over_t *o);
uint32_t mua_id_of(const moy_ui_ctx_t *c, const moy_ui_over_t *o, moy_ui_span_t label);
moy_ui_span_t mua_name_of(const moy_ui_over_t *o, moy_ui_span_t label);
void mua_vrow_init(const moy_ui_ctx_t *c, moy_ui_vrow_t *r, moy_ui_span_t label);
void mua_vrow_draw(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t b, int stacked,
                   int kind, int st, const moy_ui_over_t *o, const moy_ui_vrow_t *r);
int mua_vrow_stop(moy_ui_ctx_t *c, uint32_t id, moy_ui_box_t b, int flags,
                  const moy_ui_over_t *o, moy_ui_span_t label);
int mua_mark_room(const moy_ui_ctx_t *c);
void mua_table_strip(moy_ui_ctx_t *c, int y0, int y1, int base, int rh, int pic);
void mua_table_in_floor(moy_ui_ctx_t *c, int base, int rh, int was, int was_mark, int now,
                        int mark, int of);
void mua_view_in_floor(moy_ui_ctx_t *c, int of);
void mua_table_floor(moy_ui_ctx_t *c, int base, int rh, int was, int was_mark, int now,
                     int mark, int pic, int of);
void mua_page_close(moy_ui_ctx_t *c, const moy_ui_sink_t *s);
int mua_rule_h(const moy_ui_ctx_t *c);
void mua_rows_note(moy_ui_ctx_t *c, uint32_t id, int row, int top);
void mua_rows_pitch(moy_ui_ctx_t *c, int i, int kind, int across, int org, int from, int rh, int n);
void mua_grey_note(moy_ui_ctx_t *c, moy_ui_box_t b);
int mua_cards_at(int look, const int32_t *g, const int32_t *b, int32_t off, int n, int x, int y);
void mua_deck_note(moy_ui_ctx_t *c, int i, int32_t off, int n);
int mua_pmetric(const moy_ui_ctx_t *c, int slot);
void mua_nest_open(moy_ui_ctx_t *c, int kind, uint32_t id, moy_ui_box_t b, int used,
                   int flags, const moy_ui_over_t *o);
void mua_edge_fades(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t v, int rows,
                    int scroll, int ci, int head, int h);
void mua_thumb_track(moy_ui_ctx_t *c, moy_ui_keep_t *k, moy_ui_box_t v, int rows, int scroll);
void mua_thumb(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t v, int rows,
               int scroll);
void mua_foot_fade(moy_ui_ctx_t *c, const moy_ui_sink_t *s);
// The open group's card parts' `desk`: the ground, and MOY_UI_CARDED where
// it is a desk's card.
int mua_card_flags(const moy_ui_ctx_t *c);
int mua_nest_close(moy_ui_ctx_t *c, const moy_ui_sink_t *s, int kind);

// moy_ui_api_kept.c
kept_ring_t *mua_ring_of(const moy_ui_ctx_t *c, int make);
void mua_kept_drop(const moy_ui_ctx_t *c);
void mua_kept_begin(moy_ui_ctx_t *c, int32_t f, int k);
void mua_kept_table(moy_ui_ctx_t *c, kept_ring_t *r, const moy_ui_over_t *o, uint32_t id,
                    uint32_t geo, moy_ui_box_t view, int32_t offset, int rh, int count,
                    int cur, int at, int mark, int vis0, int nk, int np, const uint32_t *hv,
                    int base, int sp, int xa);

// moy_ui_api_table.c
void mua_parts_close(moy_ui_ctx_t *c, const moy_ui_sink_t *s);
void mua_wash(const moy_ui_ctx_t *c, const moy_ui_sink_t *s);
// A frame that closed a dialog owes the next, whose begin hands its focus back to the stop the
// dialog took it from.
void mua_dialog_gone(moy_ui_ctx_t *c);
// A dim over the whole surface drawn (moy_ui_api_dims): noted where it
// runs to the surface's foot, no hint band left lit under it.
void mua_dims(const moy_ui_ctx_t *c);

// moy_ui_api_pop.c
// A popover's or a dialog's first frame, its card drawn tall over what it
// covers and moved to its place once its body closes (moy_ui_inst_t's
// `lent`). mua_lent: the one context `c` draws (NULL: none); mua_lent_of:
// that, where it is the nest `kind` (2 a dialog, 3 a popover) open at the
// depth `c` is at now; mua_lent_drop gives it back.
struct moy_ui_lent *mua_lent(const moy_ui_ctx_t *c);
struct moy_ui_lent *mua_lent_of(const moy_ui_ctx_t *c, int kind);
void mua_lent_drop(moy_ui_ctx_t *c);
// Whether the canvas lends a card `t` (as tall as the surface lets it,
// opening the nest `kind`) the room to draw at once: `t` whole on it and
// inside its clip, so all its body draws lands, and the memory to keep what
// it covers. mua_lend_keep keeps that (what is drawn there now), sets the
// pointer aside (no row hovers or presses where the tall card puts it) and
// notes the first stop the card records.
int mua_lend(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t t, int kind);
void mua_lend_keep(moy_ui_ctx_t *c, const moy_ui_sink_t *s);
// The body has closed: what the tall card covered goes back whole, and with
// `ok` the card is drawn at `card` (as wide, no taller) with what was drawn
// on the tall card put on it, its row o from the tall card's row o above
// `split` and from as far above the tall card's foot below it, but for the
// corners its rounding blends and the `e` rows at its foot it shows none of.
// mua_lend_stops moves the stops it recorded with it (a dialog's buttons by
// `dy_btn`, the others by `dy`); mua_lend_end gives the pointer back and
// the memory up.
void mua_lend_put(moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t card, int split, int e,
                  int ok);
void mua_lend_stops(moy_ui_ctx_t *c, int dy, int dy_btn);
void mua_lend_end(moy_ui_ctx_t *c);
void mua_card_finish(moy_ui_ctx_t *c, const moy_ui_sink_t *s);
void mua_grid_end(moy_ui_ctx_t *c, const moy_ui_sink_t *s);

#endif
