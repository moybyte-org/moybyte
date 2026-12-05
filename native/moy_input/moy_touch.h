// moy_touch: what every touch driver is the same about -- the raw-to-glass
// mapping and the no-news contract -- in one body for the GT911 (T-Deck,
// Waveshare P4), the GSL3680 (Guition P4) and the AXS15231 (Guition S3).
//
// THE MAPPING: stretch the edges, swap the axes, scale the controller's own
// space (an origin and a span, where it is not the glass's) onto the panel's,
// flip, clamp both ends. A touch past the panel edge reads bigger than its
// axis, which a flip turns negative, so the lower clamp matters as much as the
// upper.
//
// THE EDGES, where a board gives them (the controller's span `edge_w` x
// `edge_h`, in its own counts and axes; 0 is none): a finger's centroid near
// an edge reads pulled in, since the sensor has no electrode past it, so each
// edge's last counts are stretched back out. An edge is up to
// MOY_TOUCH_EDGE_BANDS bands, each its inner bound (counts from the edge,
// ascending) and its gain (1/128): a point past the last bound is as read, and
// one inside is moved out by each band it crosses, the band's width times its
// gain, so a band whose gain is 160 makes 10 counts of finger travel 12.5 on the
// glass. Silead's panel configurations carry such tables (the GSL3680's
// `gsl_config_data_id`), which the controller's host algorithm applies.
//
// THE NO-NEWS CONTRACT, all three clauses:
//   1. HOLD the point while the finger is down and the hardware said nothing
//      this pass: a phantom release mid-drag ends the gesture (#74, #113).
//   2. Mark the repeat STALE (fresh = false): kinetic scrolling must not
//      average a delta the hardware never measured into a fling.
//   3. BOUND the hold (MOY_TOUCH_HOLD_MS): a missed finger-up frees the
//      pointer well under a second later, never wedges it down.
// Extrapolation is opt-in per board: a held pass glides the last point along
// the finger's measured velocity (fresh stays false); a press edge resets the
// velocity, and a fresh sample that trails the glide by under 32 px keeps the
// glide's point so the pointer never steps backwards.
//
// THE CONTACTS (docs/multitouch_2026-12.md). A controller's report is a set
// of up to MOY_TOUCH_CONTACTS raw points (moy_touch_raw_t), which
// moy_touch_track follows into contacts that keep an id from press to lift:
// by the chip's track id where it gives one, else by the nearest point of
// the last set. A fresh report is the authority: a contact it lacks has
// lifted. The no-news contract covers the set whole (moy_touch_hold).
//
// THE PRIMARY is the pointer's contact. The pointer binds to a contact as it
// presses while the pointer is free, and stays bound until that contact
// lifts; a contact that pressed while it was bound never drives it, so a
// second finger never moves the pointer (the shell reads it as a contact:
// runtime/shell/two_fingers.py) and the first finger's lift is a lift,
// never a jump. The primary alone runs through the held point above.
//
// PALM REJECTION, where the board gives thresholds in the chip's size unit
// (moy_touch_palm_t; 0 is none, and a chip that reports no size is never
// classed): a contact is SMALL (a stylus) once its first MOY_TOUCH_SMALL_RUN
// sizes are all under `small`, and LARGE (a palm) from its first size at or
// over `large`, both for good. A LARGE contact is rejected, stylus or none:
// a flat hand never presses, taps or plays. Drawing is a SMALL contact down,
// or one lifted within MOY_TOUCH_DRAWING_MS; while drawing, every contact
// but the SMALL ones is rejected while the chip flags a palm (the GT911's
// large detect). A rejected contact stays rejected to its
// lift, and a new contact within `near` px of one, or of where one lifted in
// the last MOY_TOUCH_NEAR_MS, is rejected with it. A rejected primary is
// cancelled: the pointer lets go with `cancel` set (moy_touch_pt_t), which
// the input table carries to the frame's pointer (moy_input_point_cancel),
// so the lift taps nothing, and binds the stylus at once, if one is down.
// A source that knows a contact is a stylus by its type (a browser's pen)
// reports MOY_TOUCH_SIZE_STYLUS: SMALL from its press, never LARGE, never
// rejected with a rejected contact near it.
//
// THE HAND, where a board gives it (moy_touch_hand_t; bounce_ms 0 is
// none): palm rejection for a chip that reports no size, by how a hand
// arrives. A contact the reports drop BOUNCES (MOY_TOUCH_C_LOST, still down
// to every reader, the pointer included) for `bounce_ms` before it lifts,
// and a press within `near` px of a bouncing contact is that contact again,
// so a contact the chip drops and finds again is one press, never a run of
// taps. A touch -- from a press on bare glass to `quiet_ms` of bare glass --
// is a hand once `bounces` presses came back onto bouncing contacts, or
// once `crowd` contacts are down at once: every contact of it is rejected
// to the touch's end, new ones included, and the primary is cancelled as
// above, so a hand taps nothing.
//
// THE PAGE: a browser page's touch and pen pointers on its canvas are a set
// of their own, its reports the pointers down at each of the page's pointer
// events (moy_touch_page, for runtime/shell/web_input.py's PageContacts), so
// a page rejects palms by the rules above. A pointer's size is its
// PointerEvent width or height, the larger, in CSS px, and none at 1 or less
// (the browser's default, a device that measures nothing); a pen is a
// stylus. The page's bounds are MOY_TOUCH_PAGE_*: no SMALL by size, since a
// passive stylus and a fingertip overlap in CSS px, and LARGE past a flat
// thumb.

#ifndef MOY_TOUCH_H
#define MOY_TOUCH_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_input.h"

#define MOY_TOUCH_HOLD_MS 400   // #74-measured: rides out the 20-45 ms stall clusters
#define MOY_TOUCH_HOLD_MS_STREAM 90  // a controller that streams while touched (the AXS)

#define MOY_TOUCH_EDGE_BANDS 4

// One edge's bands (THE EDGES): unused bands trail with a bound of 0.
typedef struct {
    uint16_t at[MOY_TOUCH_EDGE_BANDS];
    uint16_t gain[MOY_TOUCH_EDGE_BANDS];
} moy_touch_edge_t;

typedef struct {
    int32_t w, h;               // the glass
    int32_t raw_w, raw_h;       // the controller's span; 0 when it is the glass's
    int32_t raw_x0, raw_y0;
    bool swap, flip_x, flip_y;
    int32_t edge_w, edge_h;     // THE EDGES' span, the controller's; 0: none
    moy_touch_edge_t edges[4];  // x's low and high end, then y's, in the controller's axes
} moy_touch_map_t;

typedef struct {
    bool down;
    bool fresh;
    bool has_last;
    bool extrapolate;
    bool gliding;
    int32_t lx, ly;             // the last measured point
    int32_t gx, gy;             // the last displayed glide point
    int32_t w, h;               // the glide's clamp, 0 for none
    int32_t hold_ms;            // the hold's bound
    uint32_t ms;                // when (lx, ly) landed
    float vx, vy;               // px/ms over fresh samples
    float damp;
} moy_touch_held_t;

// What a poll answers: no pointer, or a point and whether it is the press
// edge; `cancel` when the pointer let go because its contact was rejected.
typedef struct {
    bool down;
    bool edge;
    bool cancel;
    int32_t x, y;
} moy_touch_pt_t;

#define MOY_TOUCH_CONTACTS 5
#define MOY_TOUCH_SIZE_NONE 0xFFFFu   // the chip reports no size
#define MOY_TOUCH_SIZE_STYLUS 0xFFFEu // the source says a stylus (PALM REJECTION)
#define MOY_TOUCH_ID_NONE 0xFFu       // the chip reports no track id
#define MOY_TOUCH_SMALL_RUN 3
#define MOY_TOUCH_DRAWING_MS 1500
#define MOY_TOUCH_NEAR_MS 100

// A contact as the controller reported it, mapped to the glass.
typedef struct {
    int32_t x, y;
    uint16_t size;              // the chip's unit, or MOY_TOUCH_SIZE_NONE
    uint8_t chip_id;            // the chip's track id, or MOY_TOUCH_ID_NONE
} moy_touch_raw_t;

enum {
    MOY_TOUCH_C_NEW = 1,        // pressed in the last report
    MOY_TOUCH_C_SMALL = 2,
    MOY_TOUCH_C_LARGE = 4,
    MOY_TOUCH_C_REJECT = 8,
    MOY_TOUCH_C_LOST = 16,      // gone from the reports since `lost_ms` (THE HAND)
};

typedef struct {
    int32_t x, y;
    uint32_t id;                // moy_input_contact_id()
    uint16_t size;              // the last size reported
    uint8_t chip_id;
    uint8_t flags;              // MOY_TOUCH_C_*
    uint8_t samples, smalls;    // sizes seen, and how many were small
    uint32_t lost_ms;
} moy_touch_contact_t;

typedef struct {
    uint16_t small, large;      // the size classes' bounds, in the chip's unit; 0 none
    int32_t near;               // px: a new contact this close to a rejected one is one
} moy_touch_palm_t;

typedef struct {
    uint16_t bounce_ms;         // a contact gone this long has lifted; 0: THE HAND is off
    uint16_t quiet_ms;          // a hand ends once the glass has been bare this long
    int32_t near;               // px: a press this close to a contact still bouncing is it
    uint8_t bounces;            // this many presses back onto a bouncing contact is a hand
    uint8_t crowd;              // this many contacts down at once is a hand; 0: none
} moy_touch_hand_t;

typedef struct {
    uint8_t n;                  // contacts down, rejected ones included
    uint8_t max;                // what the controller tracks, after the cap
    bool large;                 // the chip's palm flag at the last report
    bool drew;                  // a SMALL contact was down at `drew_ms` or later
    bool cancel;                // the last report cancelled the primary
    uint32_t primary;           // the id the pointer is bound to, 0 free
    uint32_t drew_ms;
    uint32_t gone_ms;           // when a rejected contact last lifted, at (gone_x, gone_y)
    int32_t gone_x, gone_y;
    bool gone;
    int32_t reach;              // px: the farthest an id-less contact moves between reports
    moy_touch_palm_t palm;
    moy_touch_hand_t hand;
    bool is_hand;               // THE HAND: this touch is a hand, every contact rejected
    uint8_t bounced;            // presses back onto a bouncing contact this touch
    bool bare;                  // no contact down since `bare_ms`
    uint32_t bare_ms;
    moy_touch_contact_t c[MOY_TOUCH_CONTACTS];      // earliest press first
} moy_touch_set_t;

void moy_touch_map(const moy_touch_map_t *m, int32_t rx, int32_t ry, int32_t *x, int32_t *y);

// `reach` is the farthest a contact the chip gives no id moves between two
// reports and stays itself, in px.
void moy_touch_set_init(moy_touch_set_t *s, uint8_t max, int32_t reach);
// A fresh report: `n` raw contacts (0: every finger up) and the chip's palm
// flag, at `now` ms. Returns the primary's index in s->c, -1 for none.
int moy_touch_track(moy_touch_set_t *s, const moy_touch_raw_t *raw, uint8_t n, bool large,
                    uint32_t now);
// The contacts a reader sees (rejected ones left out), as moy_input's, the
// primary marked: how many.
uint8_t moy_touch_contacts(const moy_touch_set_t *s, moy_input_contact_t *out);
// A pass with no news: the set stands, its presses spent.
void moy_touch_set_hold(moy_touch_set_t *s);

// THE PAGE's set, in its caller's buffer of MOY_TOUCH_PAGE_BYTES (4-aligned),
// and its report rows: MOY_TOUCH_PAGE_ROW int32 words a pointer down, its id
// (0..254, the page's own while it is down), x, y on the glass, its size in
// CSS px and 1 for a pen.
#define MOY_TOUCH_PAGE_BYTES 256
#define MOY_TOUCH_PAGE_ROW 5
#define MOY_TOUCH_PAGE_LARGE 120    // CSS px: a palm, past a flat thumb
#define MOY_TOUCH_PAGE_NEAR 32      // glass px
// A page's set, empty: 0, or -1 for a short or unaligned buffer.
int moy_touch_page_init(uint8_t *st, size_t n);
// A report of the `count` pointers down now (`rows`), at `now` ms on the VM's
// tick clock: the contacts a reader sees into `out` (MOY_INPUT_CONTACTS rows
// of 4 int32 words: x, y, id, MOY_INPUT_C_* flags, the pointer's contact
// PRIMARY, a press EDGE), and how many; -1 for a bad buffer or count.
int moy_touch_page(uint8_t *st, size_t n, const uint8_t *rows, size_t rn, int count,
                   uint8_t *out, size_t on, int32_t now);

void moy_touch_held_init(moy_touch_held_t *hp, bool extrapolate, int32_t w, int32_t h, float damp,
                         int32_t hold_ms);
// Exactly one of the three per poll pass; `now` is ms on the VM's tick clock
// (moy_input.h's MOY_INPUT_TICKS_PERIOD).
void moy_touch_sample(moy_touch_held_t *hp, int32_t x, int32_t y, uint32_t now, moy_touch_pt_t *out);
void moy_touch_release(moy_touch_held_t *hp, moy_touch_pt_t *out);
void moy_touch_hold(moy_touch_held_t *hp, uint32_t now, moy_touch_pt_t *out);

#endif // MOY_TOUCH_H
