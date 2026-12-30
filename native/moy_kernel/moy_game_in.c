#include "moy_platform.h"

#ifdef MOY_ON_BOARD
#include "moy_l2.h"
#endif

#if !defined(MOY_ON_BOARD) || defined(MOY_GAME_STARTS)
#include "moy_game_in.h"

#include <string.h>

#include "moy_tpad.h"
#include "moy_play.h"

enum { RUN = 6, STOP = 10, SELECT = 13, START = MOY_PLAY_START_BIT };
#define MASK(i) (1u << (i))

// The table's bit the game's Start reads (cart_api.cart_buttons), -1 for none.
static int start_of(const moy_game_in_t *s) {
    return !(s->buttons & (int32_t)MASK(MOY_PLAY_CART_START)) ? -1
           : s->select ? START : s->buttons & (int32_t)MASK(RUN) ? -1 : RUN;
}

// The input in use (Workstation.input_used), by its source's name.
static void used(moy_game_in_t *s, moy_input_t *t) {
    uint32_t h;
    char name[MOY_INPUT_NAME + 1];
    if (!moy_input_news(t, &h) || moy_input_source_name(t, h, name, sizeof name) != MOY_INPUT_OK) {
        return;
    }
    if (strcmp(name, "touch") == 0 || strstr(name, "pad") != NULL) {
        s->select = true;               // touch, tpad, pad, usbpad, blepad
    } else if (strcmp(name, "kbd") == 0 || strcmp(name, "ble") == 0
               || strcmp(name, "usbhid") == 0) {
        s->select = false;
    }
    moy_play_cart_start(start_of(s));
}

// Whether Start pauses this frame.
static bool start_pauses(moy_game_in_t *s, moy_input_t *t, uint32_t held, uint32_t press,
                         uint32_t now) {
    if (start_of(s) != START) {
        s->armed = false;
        return (press & MASK(START)) != 0;
    }
    if (press & MASK(START)) {
        s->armed = true;
        s->since = now;
        return (held & MASK(SELECT)) != 0;
    }
    if (!s->armed || !(held & MASK(START))) {
        s->armed = false;
        return false;
    }
    if (press != 0 || moy_input_key_event(t) != 0) {
        s->armed = false;               // a chord: the hold is spent
        return (press & MASK(SELECT)) != 0;
    }
    return moy_input_ticks_diff(now, s->since) >= (int32_t)MOY_GAME_IN_HOLD_MS;
}

void moy_game_in_up(moy_game_in_t *s, moy_input_t *t, int32_t buttons, bool touch) {
    memset(s, 0, sizeof *s);
    s->buttons = buttons;
    s->select = touch;
    moy_input_set_cart_keys(t, true);
    moy_play_cart_start(start_of(s));
}

void moy_game_in_frame(moy_game_in_t *s, moy_input_t *t, uint32_t now,
                       const moy_game_glass_t *glass) {
    uint32_t held, press;
    used(s, t);
    moy_input_masks(t, MOY_INPUT_UNION, &held, &press);
    s->keys = press;
    s->pause = (press & MASK(STOP)) != 0;
    if (glass == NULL) {
        s->pause |= (press & MASK(START)) != 0;
        s->armed = false;
        s->held = s->pressed = s->owed = 0;
        return;
    }
    if (glass->pad) {
        moy_input_sample_t p;
        moy_input_contact_t c[MOY_INPUT_CONTACTS];
        moy_input_sample(t, &p);
        int whose = moy_tpad_front(t, &p, c, moy_input_sample_contacts(t, c, MOY_INPUT_CONTACTS));
        bool on_game = p.x >= glass->x && p.x < glass->x + glass->w && p.y >= glass->y
                       && p.y < glass->y + glass->h;
        s->pause |= whose == MOY_TPAD_BACK || (whose == MOY_TPAD_GAME && p.edge && !on_game);
    }
    s->pause |= start_pauses(s, t, held, press, now);
    s->armed &= !s->pause;
    s->owed |= moy_play_cart_mask(press, s->buttons);
    s->pressed = s->owed;
    s->held = moy_play_cart_mask(held, s->buttons) | s->owed;
}

void moy_game_in_taken(moy_game_in_t *s) {
    s->owed = 0;
}
#endif
