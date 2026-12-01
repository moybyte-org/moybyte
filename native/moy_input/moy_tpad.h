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
// console arms the pad when it binds the front with the pad standing still
// beside the game (moy_tpad_arm). The front's frame then hands the pad its
// fingers before the game reads them (moy_tpad_front): a press on the stick,
// A or B is the pad's to its release and presses the "tpad" source's
// buttons, as the console's pad does; a press on pause is the console's
// (MOY_TPAD_BACK: the console's frame takes it and opens the pause card).
// The compositor's present then draws what changed beside the game from the
// pad's FACES (moy_tpad_paint): the stick's ground without its knob, the
// knob dim and lit (a mask), and A and B dim and lit, which the console
// draws with its toolkit and captures out of its own canvas
// (moy_tpad_fill, moy_tpad_face), so the front's pixels are the console's.
// A changed control is drawn into as many presents as the compositor keeps
// buffers, the console pad's retained rule. When the front gives the frame
// back the console takes the pad's holds (moy_tpad_back) and paints it again.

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
// (its square and a mask), B and A dim and lit (their squares).
enum {
    MOY_TPAD_F_GROUND, MOY_TPAD_F_KNOB, MOY_TPAD_F_KNOB_HOT,
    MOY_TPAD_F_B, MOY_TPAD_F_B_HOT, MOY_TPAD_F_A, MOY_TPAD_F_A_HOT,
    MOY_TPAD_FACES
};

// moy_tpad_back's words (int32): what holds each control (the primary
// finger's control, then each control's contact id), where each holding
// contact was, the stick's press origin, the knob, its directions, magnitude
// and angle, and the lifts owed to the next merge (1 A, 2 B).
enum {
    MOY_TPAD_K_GRAB = 0,
    MOY_TPAD_K_SEC = 1,                     // + control, 1..4
    MOY_TPAD_K_SX = MOY_TPAD_K_SEC + 4,     // + control - 1
    MOY_TPAD_K_SY = MOY_TPAD_K_SX + 4,
    MOY_TPAD_K_OX = MOY_TPAD_K_SY + 4,
    MOY_TPAD_K_OY, MOY_TPAD_K_KX, MOY_TPAD_K_KY, MOY_TPAD_K_DIRS, MOY_TPAD_K_MAG,
    MOY_TPAD_K_ANGLE, MOY_TPAD_K_OWE,
    MOY_TPAD_KEPT
};

// moy_tpad_front's answers.
enum { MOY_TPAD_BACK = -1, MOY_TPAD_GAME = 0, MOY_TPAD_MINE = 1 };

// A rect the paint wrote, glass pixels.
typedef struct {
    int16_t x, y, w, h;
} moy_tpad_rect_t;

// -- the console's ---------------------------------------------------------------

// The geometry (MOY_TPAD_GEO int16 words): every face and the front's hold go.
// 0, or -1 for a short buffer or no room for the faces.
int moy_tpad_geo(const uint8_t *geo, size_t n);
// The control a press at glass (x, y) lands on, MOY_TPAD_NONE for none.
int moy_tpad_at(int32_t x, int32_t y);
// The knob `dx`, `dy` from the press's origin: MOY_TPAD_STICK_OUT int16
// words into `out`. 0, or -1 for a short buffer.
int moy_tpad_stick(int32_t dx, int32_t dy, uint8_t *out, size_t n);
// Face `face`'s square of an RGB565 canvas buffer (`stride` pixels a row,
// glass (x, y) at buffer (x + dx, y + dy)) filled with `v`: the ground a
// knob face is drawn over, 0 and then 0xffff, its mask the pixels both
// draws agree on. 0, or -1 where the square is not inside the buffer.
int moy_tpad_fill(int face, uint8_t *buf, size_t n, int stride, int dx, int dy, int v);
// ...and taken from the buffer as face `face`: a knob face's first take
// (`second` 0) is its pixels, its second its mask. 0, or -1 as moy_tpad_fill.
int moy_tpad_face(int face, int second, uint8_t *buf, size_t n, int stride, int dx, int dy);
// The front may take the pad's fingers and draw it (`on`): 1 armed, 0 not --
// no full pad laid out, or a face missing. Either way nothing is held.
int moy_tpad_arm(int on);
// The front's holds into `out` (MOY_TPAD_KEPT int32 words), and the pad
// disarmed and holding nothing: 1 when it was armed (its glass may show
// what the front drew), else 0. -1 for a short buffer.
int moy_tpad_back(uint8_t *out, size_t n);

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
// keeps `nbufs` buffers: the rects written into `out` (at most 3), their count.
int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, moy_tpad_rect_t *out);

#endif
