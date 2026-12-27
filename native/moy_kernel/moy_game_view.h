// moy_game_view: the glass of a game's start (moy_game_boot.c): the game's
// frames, the touch pad beside or on top of them, and the pause card, put
// together on whichever of the panel's three buffers is not shown. The panel
// may be mounted turned; everything here is in the glass as it is seen, and
// the PPA turns it.
//
// The glass AROUND the game (its border, the pad beside it) stands in one
// picture, `around`, which moy_tpad.c draws into. A rect of it that changed is
// owed to each buffer until it has been put there.
#ifndef MOY_GAME_VIEW_H
#define MOY_GAME_VIEW_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "moy_game_card.h"
#include "moy_screen_slot.h"

#define MOY_VIEW_BUFS 3
#define MOY_VIEW_HALVES 2               // what is owed: a rect left of the middle, one right of it

typedef struct {
    int16_t x0, y0, x1, y1;             // empty: x1 <= x0
} moy_view_rect_t;

typedef struct {
    uint32_t pid;
    int w, h, scale, ox, oy;            // the game's screen on the glass, as it is seen
    int gw, gh, fw, fh, rot;            // the glass as it is seen, and its buffer
    uint8_t *snap;                      // the frame's copy, which the PPA reads
    size_t snap_n;
    long snap_at;                       // where in it the frame lies, -1 before the first
    int sw, sh;                         // its size
    moy_sized_t place;
    uint16_t *rgb;                      // an indexed frame's colours
    uint16_t *around;
    uint16_t bezel;
    moy_view_rect_t owe[MOY_VIEW_BUFS][MOY_VIEW_HALVES];
    const uint8_t *pads[2];             // the pad beside the game and on top (moy_tpad_pack's)
    uint32_t pad_n[2];
    bool pad_on, pad_top;
    moy_card_t card;
    uint16_t *card_px;                  // the card as it stands, NULL where none is up
    int back;
    const char *why;    // what kept the last frame that was not shown
    uint32_t shown;
} moy_view_t;

// Its buffers, for a game of w by h in process `pid`; false: no room.
bool moy_view_up(moy_view_t *v, uint32_t pid, int w, int h, uint16_t bezel);
// The two pads the launch file brought: moy_tpad_pack's block, then pause's picture.
void moy_view_pads(moy_view_t *v, const uint8_t *beside, uint32_t nb, const uint8_t *top,
                   uint32_t nt);
// The pad shows (`on`) or goes, its stick beside the game or on `top`.
void moy_view_pad(moy_view_t *v, bool on, bool top);
// Whether that pad came.
static inline bool moy_view_has_pad(const moy_view_t *v, bool top) {
    return v->pads[top] != NULL;
}
// The frame the game's slot gave (`rc`, its colours `wire`), shown with what
// stands around and on it at the next refresh. False where the PPA did not take it.
bool moy_view_frame(moy_view_t *v, int rc, const uint16_t *wire);
// The last frame again: dimmed under the card `px` (moy_card_draw's), or as it was.
bool moy_view_card(moy_view_t *v, uint16_t *px);
// Where the card stands.
void moy_view_card_at(const moy_view_t *v, int *x, int *y);

#endif // MOY_GAME_VIEW_H
