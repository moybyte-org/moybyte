// The buttons of a game's own start (moy_game_boot.c): what the merged input
// table (native/moy_input/moy_input.h) holds this frame as the game's thirteen
// buttons (SPEC.md 7.3) and the console's key, with no console to say so. The
// rules are the console's own, which its Python states beside a game:
//   the keys are the game's (moy_input.h, CART KEYS): a keyboard's letters,
//     Space and Tab press its buttons;
//   Start is a listing game's on an input with a Select -- a pad, the touch
//     pad's pill -- to its release, and Enter is on the keys, which have none,
//     unless the game reads `run` itself (cart_api.cart_buttons);
//   there Start with Select, either first, pauses, and so does Start held alone
//     (console_input._route_keys; the pause card is all the console there is);
//   for every other game, and on the keys, Start (Super) pauses, as Esc and the
//     touch pad's pause do.
#ifndef MOY_GAME_IN_H
#define MOY_GAME_IN_H

#include <stdbool.h>
#include <stdint.h>

#include "moy_input.h"

#define MOY_GAME_IN_HOLD_MS 500u        // console_input.START_HOLD_MS

typedef struct {
    int32_t buttons;            // the game's "buttons", a mask of 7.3's bits
    bool select;                // the input in use has a Select
    bool armed;                 // Start went down, with nothing pressed since
    uint32_t since;             // when it did, ms
    uint32_t owed;              // the presses no frame of the game carried yet
    // the last frame's
    uint32_t held, pressed;     // the game's buttons, 7.3's bits
    uint32_t keys;              // the presses, the input table's bits
    bool pause;
} moy_game_in_t;

// The game's glass: its rect, and whether the touch pad is up.
typedef struct {
    int x, y, w, h;
    bool pad;
} moy_game_glass_t;

// A game that lists `buttons` starts on table `t`; `touch`: it is played by
// finger until another input is used.
void moy_game_in_up(moy_game_in_t *s, moy_input_t *t, int32_t buttons, bool touch);
// The frame `t` merged last, at `now` ms. `glass` NULL: the pause card is up,
// and the frame is no press of the game's.
void moy_game_in_frame(moy_game_in_t *s, moy_input_t *t, uint32_t now,
                       const moy_game_glass_t *glass);
// The game took the buttons of a frame: what it was owed is given. Until then a
// button let go again stays in `held` and `pressed`, so a game slower than the
// input, which asks only what is held, sees every tap.
void moy_game_in_taken(moy_game_in_t *s);

#endif
