// moy_tpad: the touch pad's one body (runtime/shell/touch_pad.py is its
// console half). One pad a console.
//
// WHERE IT STANDS. The console lays the pad out (TouchPad._layout) and hands
// its geometry here, MOY_TPAD_GEO int16 words in glass pixels
// (moy_tpad_geo). Which control a press at a point lands on
// (moy_tpad_at) and what the stick holds for a knob offset -- its clamp to
// the knob's travel, the dead zone, the eight sectors (moy_tpad_stick) --
// are defined here alone: the console's pad calls them.
//
// WHILE THE KERNEL'S FRONT PLAYS BESIDE IT (native/moy_play's front). The
// console arms the pad, with the holds standing on it, when it binds the
// front with the pad painted still beside the game (moy_tpad_hand). The
// front's frame then hands the pad its fingers before the game reads them
// (moy_tpad_front): a press on the stick, A or B is the pad's to its
// release and presses the "tpad" source's buttons, as the console's pad
// does; a press on pause is the console's (MOY_TPAD_BACK: the console's
// frame takes it and opens the pause card). The compositor's present then
// draws what changed beside the game from the pad's FACES (moy_tpad_paint):
// the stick's ground without its knob, the knob dim and lit, and A
// and B dim and lit, which the console draws with its toolkit and captures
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

// The controls (touch_pad.py's G_*).
enum {
    MOY_TPAD_NONE = 0,
    MOY_TPAD_STICK = 1,
    MOY_TPAD_A = 2,
    MOY_TPAD_B = 3,
    MOY_TPAD_PAUSE = 4,
    MOY_TPAD_CONTROLS = 5,
};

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
// and pause's squares (x, y, side).
enum {
    MOY_TPAD_G_FITS, MOY_TPAD_G_FULL, MOY_TPAD_G_GAP,
    MOY_TPAD_G_ZX, MOY_TPAD_G_ZY, MOY_TPAD_G_ZW, MOY_TPAD_G_ZH,
    MOY_TPAD_G_CX, MOY_TPAD_G_CY, MOY_TPAD_G_RING, MOY_TPAD_G_KNOB,
    MOY_TPAD_G_AX, MOY_TPAD_G_AY, MOY_TPAD_G_AS,
    MOY_TPAD_G_BX, MOY_TPAD_G_BY, MOY_TPAD_G_BS,
    MOY_TPAD_G_PX, MOY_TPAD_G_PY, MOY_TPAD_G_PS,
    MOY_TPAD_GEO
};

// moy_tpad_stick's answer words: the knob's offset, the direction bits, the
// magnitude (thousandths of the travel) and the angle (degrees, 0 right, 90
// up; -1 inside the dead zone, where the last one stands).
enum { MOY_TPAD_S_KX, MOY_TPAD_S_KY, MOY_TPAD_S_DIRS, MOY_TPAD_S_MAG, MOY_TPAD_S_ANGLE,
       MOY_TPAD_STICK_OUT };

// The faces: the stick's ground (its square, no knob), the knob dim and lit
// (its square, drawn over a ground of one colour no knob pixel has, which
// its corner keeps), B and A dim and lit (their squares).
enum {
    MOY_TPAD_F_GROUND, MOY_TPAD_F_KNOB, MOY_TPAD_F_KNOB_HOT,
    MOY_TPAD_F_B, MOY_TPAD_F_B_HOT, MOY_TPAD_F_A, MOY_TPAD_F_A_HOT,
    MOY_TPAD_FACES
};

// The holds the console and the front hand each other (moy_tpad_hand), as
// MOY_TPAD_KEPT int32 words: the control the primary finger holds, each
// control's contact id (stick, A, B, pause), where each holding contact
// was, the stick's press origin, the knob, its directions, magnitude and
// angle. The console arms none while it owes a lift to the next merge (a
// press and its release inside one), and in front a lift always follows
// the merge that read its press.
typedef struct {
    int32_t grab;
    int32_t sec[4], sx[4], sy[4];
    int32_t ox, oy, kx, ky, dirs, mag, angle;
} moy_tpad_hold_t;
#define MOY_TPAD_KEPT 20

// moy_tpad_front's answers: BACK negative, MINE positive (a front whose
// build has no pad reads the signs, native/moy_play/moy_play.c).
enum { MOY_TPAD_BACK = -1, MOY_TPAD_GAME = 0, MOY_TPAD_MINE = 1 };

// The rects moy_tpad_paint writes, at most: x, y, w, h each, int16 glass pixels.
#define MOY_TPAD_RECTS 3

// -- the console's ---------------------------------------------------------------

// The geometry (MOY_TPAD_GEO int16 words): every face and the front's hold go,
// and a geometry without the stick, A and B (all zeros: the console's pad let
// go at its game's end, TouchPad.release) frees the faces' block.
// 0, or -1 for a short buffer or no room for the faces.
int moy_tpad_geo(const uint8_t *geo, size_t n);
// The control a press at glass (x, y) lands on, MOY_TPAD_NONE for none.
int moy_tpad_at(int32_t x, int32_t y);
// The knob `dx`, `dy` from the press's origin: MOY_TPAD_STICK_OUT int16
// words into `out` (2-aligned). 0, or -1 for a short or odd buffer.
int moy_tpad_stick(int32_t dx, int32_t dy, uint8_t *out, size_t n);
// Face `face` and an RGB565 canvas buffer (`stride` pixels a row, glass (x,
// y) at buffer (x + dx, y + dy)): op 0 and 1 fill the face's square with
// 0x0000 and 0xffff, the grounds a knob face is drawn over; op 2 takes the
// square as the face, and answers 1 where its centre is its corner's colour
// (a knob drawn over a ground its own colour). 0, or -1 where the square is
// not inside the buffer.
int moy_tpad_face(int face, int op, uint8_t *buf, size_t n, int stride, int dx, int dy);
// The holds handed over (`kept`, MOY_TPAD_KEPT int32 words). `arm` 1: the
// front takes the pad's fingers, holding what `kept` says, and draws it --
// 1, or 0 where it cannot (no full pad laid out, a face missing), and then
// it holds nothing. `arm` 0: the front's holds into `kept`, and the pad
// disarmed holding nothing -- 1 when it was armed (its glass may show what
// the front drew), else 0.
int moy_tpad_hand(int arm, uint8_t *kept, size_t n);

// -- the front's ------------------------------------------------------------------

// The frame's fingers (glass pixels): the pointer sample `p` and the other
// contacts `c`, before the game maps them. A contact the pad holds comes back
// MOY_INPUT_C_OUT without its EDGE. MOY_TPAD_MINE: the pointer is the pad's
// this frame; MOY_TPAD_BACK: a press on pause, the console's; else
// MOY_TPAD_GAME. Unarmed, MOY_TPAD_GAME and nothing touched.
int moy_tpad_front(moy_input_t *t, const moy_input_sample_t *p, moy_input_contact_t *c,
                   uint8_t nc);
// What changed into an RGB565 buffer about to be presented (`stride` pixels
// a row, `rows` rows, glass (0, 0) at its start), for a compositor that
// keeps `nbufs` buffers: the rects written into `out` (4 words each, at
// most MOY_TPAD_RECTS), their count.
int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, int16_t *out);

#endif
