// moy_tpad: the touch pad's one body (runtime/shell/touch_pad.py is its
// console half). One pad a console.
//
// WHERE IT STANDS. The console lays the pad out (TouchPad._layout) and hands
// its geometry here, MOY_TPAD_GEO int16 words in glass pixels
// (moy_tpad_geo): the stick, A, B and pause, and a pill for each other
// button the game lists (x y l r select start; X's and Y's are buttons as A is, THE
// FACES). Which control a press at a
// point lands on (moy_tpad_at) and what the stick holds for a finger -- the
// knob's clamp to its travel, the dead zone, the eight sectors, where the ring
// stands (THE RING, moy_tpad_stick) -- are defined here alone: the console's pad calls them,
// so the console and the kernel's front hit one geometry through one body.
//
// WHILE THE KERNEL'S FRONT PLAYS BESIDE IT (native/moy_play's front). The
// console arms the pad, with the holds standing on it, when it binds the
// front with the pad painted still beside the game (moy_tpad_hand). The
// front's frame then hands the pad its fingers before the game reads them
// (moy_tpad_front): a press on the stick, A, B or a pill is the pad's to
// its release and presses the "tpad" source's buttons, as the console's pad
// does; a press on pause or on Start's pill is the console's
// (MOY_TPAD_BACK: the console's frame takes it -- the pause card, and Start,
// the console's own key, whose tap, hold and chord with Select its frames
// read; in a game's start of its own, which has no such frames, the pill is
// the pad's as the others are, and moy_game_in.h reads those). The compositor's present then
// draws what changed beside the game from the pad's FACES (moy_tpad_paint):
// the stick's ground without its knob, the knob dim and lit, A
// and B dim and lit, and each standing pill dim and lit, which the console
// draws with its toolkit and captures
// out of its own canvas (moy_tpad_face), so the front's pixels are the
// console's. A changed control is drawn into as many presents as the
// compositor keeps buffers, the console pad's retained rule. When the front
// gives the frame back the console takes the holds (moy_tpad_hand) and
// paints the pad again.

#ifndef MOY_TPAD_H
#define MOY_TPAD_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_input.h"
#include "moy_ring.h"

// The controls (touch_pad.py's G_*): the pills after pause, in SPEC.md
// 7.3's order (touch_pad.py's PILLS).
enum {
    MOY_TPAD_NONE = 0,
    MOY_TPAD_STICK = 1,
    MOY_TPAD_A = 2,
    MOY_TPAD_B = 3,
    MOY_TPAD_PAUSE = 4,
    MOY_TPAD_PILL = 5,                  // x, then y l r select start
    MOY_TPAD_X = 5,
    MOY_TPAD_Y = 6,
    MOY_TPAD_START = 10,
    MOY_TPAD_CONTROLS = 11,
};
#define MOY_TPAD_PILLS (MOY_TPAD_CONTROLS - MOY_TPAD_PILL)

// The direction bits the stick holds.
enum {
    MOY_TPAD_LEFT = 1,
    MOY_TPAD_RIGHT = 2,
    MOY_TPAD_UP = 4,
    MOY_TPAD_DOWN = 8,
};

// The dead zone, in thousandths of the knob's travel, and a direction holds
// within 67.5 degrees of its axis: |across| < along * tan(67.5), thousandths.
#define MOY_TPAD_DEAD 250
#define MOY_TPAD_TAN675 2414

// The geometry words: whether it fits, the stick, A and B show (else pause
// alone), the gap; the stick's zone, centre, ring and knob radii; A's, B's
// and pause's squares (x, y, side); the pills standing (bit i pill i), whether the stick goes on top of the game (touch_pad.py's ON
// TOP), the game's rect in the zone where a
// press on the picture is the game's (empty where the stick takes it),
// whether A, B and pause too are outlines over the game, which fills the
// glass (then no face is wanted and nothing is painted), and each pill's x, y,
// width and height (X's and Y's a square of A's side). Before those: whether THE
// FACES are outlines too, over a game that leaves them no band, and their names.
enum {
    MOY_TPAD_G_FITS, MOY_TPAD_G_FULL, MOY_TPAD_G_GAP,
    MOY_TPAD_G_ZX, MOY_TPAD_G_ZY, MOY_TPAD_G_ZW, MOY_TPAD_G_ZH,
    MOY_TPAD_G_CX, MOY_TPAD_G_CY, MOY_TPAD_G_RING, MOY_TPAD_G_KNOB,
    MOY_TPAD_G_AX, MOY_TPAD_G_AY, MOY_TPAD_G_AS,
    MOY_TPAD_G_BX, MOY_TPAD_G_BY, MOY_TPAD_G_BS,
    MOY_TPAD_G_PX, MOY_TPAD_G_PY, MOY_TPAD_G_PS,
    MOY_TPAD_G_PILLS,
    MOY_TPAD_G_BOTH,                    // THE FACES' between
    MOY_TPAD_G_TOP,                     // the stick lies over the game under a thumb
    MOY_TPAD_G_GX, MOY_TPAD_G_GY, MOY_TPAD_G_GW, MOY_TPAD_G_GH,     // the game
    MOY_TPAD_G_OVER,                    // the whole pad lies over the game, or pause alone
    MOY_TPAD_G_THEIRS,                  // a press on the game is the game's
    MOY_TPAD_G_LINED,                   // THE FACES lie partly over the game: outlines, as OVER's
    MOY_TPAD_G_NAMES,                   // what they print there (moy_ring.h's `names`)
    MOY_TPAD_G_PILL,                    // x, y, w, h a pill
    MOY_TPAD_GEO = MOY_TPAD_G_PILL + 4 * MOY_TPAD_PILLS
};

// THE FACES. A game that lists X or Y has A, B, X and Y as one group, a pad's
// four under the right thumb. A finger on them holds the nearest, and the next
// too where it lies between them: the two distances differ by less than BOTH, the
// geometry's word (0: no such place). It follows the finger, so a thumb rolls from one onto two and
// on to the other; off the group it keeps what it held until it lifts.

// THE RING. The stick's origin is where a finger lands in its zone (off the
// game's rect, over which a finger that landed there may slide), and
// follows a finger that slides past the knob's travel, one travel behind it,
// so turning back is felt at once. The ring is drawn around the origin while
// a finger holds the stick, kept whole inside the zone, and rests at the
// geometry's centre otherwise.

// moy_tpad_stick's answer words: the knob's offset, the direction bits, the
// magnitude (thousandths of the travel) and the angle (degrees, 0 right, 90
// up; -1 inside the dead zone, where the last one stands), the origin after
// the finger, and the ring's centre there.
enum { MOY_TPAD_S_KX, MOY_TPAD_S_KY, MOY_TPAD_S_DIRS, MOY_TPAD_S_MAG, MOY_TPAD_S_ANGLE,
       MOY_TPAD_S_OX, MOY_TPAD_S_OY, MOY_TPAD_S_CX, MOY_TPAD_S_CY, MOY_TPAD_STICK_OUT };

// The faces: the stick's ground (its square, no knob), the knob dim and lit
// (its square, drawn over a ground of one colour no knob pixel has, which
// its corner keeps), B and A dim and lit (their squares), and each pill dim
// and lit (its rect; a pill that does not stand has none).
enum {
    MOY_TPAD_F_GROUND, MOY_TPAD_F_KNOB, MOY_TPAD_F_KNOB_HOT,
    MOY_TPAD_F_B, MOY_TPAD_F_B_HOT, MOY_TPAD_F_A, MOY_TPAD_F_A_HOT,
    MOY_TPAD_F_PILL,                    // pill i dim at + 2 * i, lit at + 2 * i + 1
    MOY_TPAD_FACES = MOY_TPAD_F_PILL + 2 * MOY_TPAD_PILLS
};

// The holds the console and the front hand each other (moy_tpad_hand), as
// MOY_TPAD_KEPT int32 words: the control the primary finger holds, each
// control's contact id (stick, A, B, pause, the pills), where each holding
// contact was, the stick's origin, the knob, its directions, magnitude
// and angle, and the primary's second face. The console arms none while it owes a lift to the next merge (a
// press and its release inside one), and in front a lift always follows
// the merge that read its press.
typedef struct {
    int32_t grab;
    int32_t sec[MOY_TPAD_CONTROLS - 1], sx[MOY_TPAD_CONTROLS - 1], sy[MOY_TPAD_CONTROLS - 1];
    int32_t ox, oy, kx, ky, dirs, mag, angle;
    int32_t also;                       // the second of THE FACES the primary finger holds
} moy_tpad_hold_t;
#define MOY_TPAD_KEPT (1 + 3 * (MOY_TPAD_CONTROLS - 1) + 8)

// moy_tpad_front's answers: BACK negative, MINE positive (a front whose
// build has no pad reads the signs, native/moy_play/moy_play.c).
enum { MOY_TPAD_BACK = -1, MOY_TPAD_GAME = 0, MOY_TPAD_MINE = 1 };

// The rects moy_tpad_paint writes a present, at most: x, y, w, h each, int16
// glass pixels. A change past them is drawn into the next presents.
#define MOY_TPAD_RECTS 3

// -- the console's ---------------------------------------------------------------

// The geometry (MOY_TPAD_GEO int16 words): every face and the front's hold go,
// and a geometry without the stick, A and B (all zeros: the console's pad let
// go at its game's end, TouchPad.release) frees the faces' block.
// 0, or -1 for a short buffer or no room for the faces.
int moy_tpad_geo(const uint8_t *geo, size_t n);
// The control a press at glass (x, y) lands on, MOY_TPAD_NONE for none: A,
// B and pause with the gap around them, a standing pill's rect, THE FACES,
// then the stick's zone but the game's rect in it.
int moy_tpad_at(int32_t x, int32_t y);
// The second of THE FACES a finger there holds, MOY_TPAD_NONE for none.
int moy_tpad_also(int32_t x, int32_t y);
// A finger at glass (x, y) on the stick whose origin is (ox, oy), its own
// place as it lands: MOY_TPAD_STICK_OUT int16 words into `out` (2-aligned).
// 0, or -1 for a short or odd buffer.
int moy_tpad_stick(int32_t x, int32_t y, int32_t ox, int32_t oy, uint8_t *out, size_t n);
// Face `face` and an RGB565 canvas buffer (`stride` pixels a row, glass (x,
// y) at buffer (x + dx, y + dy)): op 0 and 1 fill the face's rect with
// 0x0000 and 0xffff, the grounds a knob face is drawn over; op 2 takes the
// rect as the face, and answers 1 where its centre is its corner's colour
// (a knob drawn over a ground its own colour). 0, or -1 where the rect is
// not inside the buffer or the face is of a pill that does not stand.
int moy_tpad_face(int face, int op, uint8_t *buf, size_t n, int stride, int dx, int dy);
// ON TOP of a game (touch_pad.py's ON TOP; moy_ring.h). What the outlines
// are drawn with: the light line's width, and the light, the dark and the
// light of one a finger holds, in the glass's own byte order.
void moy_tpad_pen(int w, int light, int dark, int hot);
// The console's composite about to begin shows the game with the outlines
// `parts` on it and those in `lit` held (a bit each, moy_ring.h's parts): the
// ring around (x, y), the knob (kx, ky) from it. 0: none.
void moy_tpad_lay(int parts, int lit, int x, int y, int kx, int ky);
// The outlines over the game now, the front's while it is armed, else the
// console's: false for none. The compositors ask as they show a frame.
bool moy_tpad_ring(moy_ring_t *o);
// ...drawn into an RGB565 buffer that is the glass, `stride` pixels a row:
// for a canvas no compositor draws it on. 1, or 0 for none.
int moy_tpad_over(uint8_t *buf, size_t n, int stride);
// The holds handed over (`kept`, MOY_TPAD_KEPT int32 words). `arm` 1: the
// front takes the pad's fingers, holding what `kept` says, and draws it --
// 1, or 0 where it cannot (pause alone beside the game, no pad, a face
// missing), and then it holds nothing. `arm` 0: the front's holds into `kept`, and the pad
// disarmed holding nothing -- 1 when it was armed (its glass may show what
// the front drew), else 0.
int moy_tpad_hand(int arm, uint8_t *kept, size_t n);

// -- a game's start's (native/moy_kernel/moy_game_boot.c) ---------------------------

// The pad as one block of bytes, for a start with no console to draw it: its
// geometry, its pen and every face it needs, as they stand. The bytes it takes,
// written into `out` where `cap` holds them; 0 with a face not taken yet.
size_t moy_tpad_pack(uint8_t *out, size_t cap);
// Such a block taken as the pad: 0, or -1 for one that is not whole or whose
// geometry does not lie on a glass of `w` by `h` (then there is no pad). Until
// the console's next geometry a press on Start's pill is the pad's.
int moy_tpad_load(const uint8_t *b, size_t n, int w, int h);
// Every control owes its picture to `nbufs` presents again.
void moy_tpad_owe(void);

// -- the front's ------------------------------------------------------------------

// The frame's fingers (glass pixels): the pointer sample `p` and the other
// contacts `c`, before the game maps them. A contact the pad holds comes back
// MOY_INPUT_C_OUT without its EDGE. MOY_TPAD_MINE: the pointer is the pad's
// this frame; MOY_TPAD_BACK: a press on pause or, beside a console, on Start's
// pill, the console's; else MOY_TPAD_GAME. Unarmed, MOY_TPAD_GAME and nothing touched.
int moy_tpad_front(moy_input_t *t, const moy_input_sample_t *p, moy_input_contact_t *c,
                   uint8_t nc);
// What changed into an RGB565 buffer about to be presented (`stride` pixels
// a row, `rows` rows, glass (0, 0) at its start), for a compositor that
// keeps `nbufs` buffers: the rects written into `out` (4 words each, at
// most MOY_TPAD_RECTS), their count. A control it began drawing comes before
// one that changed since, so each change reaches `nbufs` presents in a row.
int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, int16_t *out);

#endif
