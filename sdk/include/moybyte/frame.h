// A program's frame loop (native/moy_elf/moy_os.h, A GAME): moy_game_frame
// waits on the event descriptor for the console's next frame message and
// reads its buttons, and an app's input words after them. A native game
// includes it through game.h.

#ifndef MOYBYTE_FRAME_H
#define MOYBYTE_FRAME_H

#include <poll.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>

#include "moybyte/os.h"

// A button's bit in a frame's masks (moy.h's moy_button order).
#define MOY_BIT(b) (1u << (b))

// An app's input words (moy_os.h's MOY_OS_FRAME_IN_*): the pointer's x and
// y on the screen, its state (0 none), the key typed this frame (0 none),
// how its frame draws (a word of flags and the font scale: a window's body,
// the desk's rows, the shell's look),
// whether the console's RGB565 words
// are byte-swapped, the rect its ui frame lies in (its content_rect():
// the screen less the host's bars; a width of 0, the whole screen), and the
// surface it lays out for, `_layout`'s (w, h, fs) (a width of 0, none
// told), and the frame's steps beyond its presses (a held direction's
// repeats and the trackball's steps, four bytes: left, right, up, down; a
// held key's typing repeats: the key, and their count << 16); word 15 is
// 0. A game's frames carry none: 0.
//
// THE SEATS, the words after them: how many players the run has (0 or 1:
// one), the seed a match's frame starts its random stream from (0 outside
// a match), and each other player's buttons held and pressed, player p's at
// MOY_FRAME_SEAT(p), for players 1 to MOY_FRAME_PLAYERS_MAX - 1. Player 0's
// are the frame's own held and pressed. A frame of a run with more than one
// player is read alone (moy_game_frame): in a match it is one tick.
//
// The words are only ever appended to: a module reads 0 for a word its
// console does not send (one player), and the console's words past those
// its module knows are never read, the message being text it parses into
// its own frame.
#define MOY_FRAME_IN 16
#define MOY_FRAME_PLAYERS 16
#define MOY_FRAME_SEED 17
#define MOY_FRAME_SEAT(p) (18 + 2 * ((p) - 1))
#define MOY_FRAME_PLAYERS_MAX 4
#define MOY_FRAME_WORDS MOY_FRAME_SEAT(MOY_FRAME_PLAYERS_MAX)
#define MOY_FRAME_X 0
#define MOY_FRAME_Y 1
#define MOY_FRAME_PTR 2
#define MOY_FRAME_KEY 3
#define MOY_FRAME_FACE 4
#define MOY_FRAME_SWAP 5
#define MOY_FRAME_ROOM_X 6
#define MOY_FRAME_ROOM_Y 7
#define MOY_FRAME_ROOM_W 8
#define MOY_FRAME_ROOM_H 9
#define MOY_FRAME_LAYOUT_W 10
#define MOY_FRAME_LAYOUT_H 11
#define MOY_FRAME_LAYOUT_FS 12
#define MOY_FRAME_REP 13
#define MOY_FRAME_KEYREP 14

// A frame: the buttons held and those pressed since the last frame, a bit
// each in moy_button's order (MOY_BIT(MOY_BTN_A)), its milliseconds, and
// the input words and the seats.
typedef struct {
    uint32_t held;
    uint32_t pressed;
    uint32_t ms;
    int32_t in[MOY_FRAME_WORDS];
} moy_frame_t;

// The run's players: 1 or more.
static inline int32_t moy_frame_players(const moy_frame_t *f) {
    int32_t n = f->in[MOY_FRAME_PLAYERS];
    return n < 1 ? 1 : n > MOY_FRAME_PLAYERS_MAX ? MOY_FRAME_PLAYERS_MAX : n;
}

// Player p's buttons held (pressed: 0) or pressed (1); 0 for no such player.
static inline uint32_t moy_frame_buttons(const moy_frame_t *f, int32_t p, int pressed) {
    if (p == 0) {
        return pressed ? f->pressed : f->held;
    }
    if (p < 0 || p >= moy_frame_players(f)) {
        return 0;
    }
    return (uint32_t)f->in[MOY_FRAME_SEAT(p) + (pressed ? 1 : 0)];
}

// The next number at or after `s` into *out (0 for none): the text after it.
static inline const char *moy_game_num_(const char *s, int32_t *out) {
    int32_t v = 0, neg = 0;
    while (*s != 0 && *s != '-' && (*s < '0' || *s > '9')) {
        s++;
    }
    if (*s == '-') {
        neg = 1;
        s++;
    }
    while (*s >= '0' && *s <= '9') {
        v = (int32_t)((uint32_t)v * 10u + (uint32_t)(*s++ - '0'));
    }
    *out = neg ? -v : v;
    return s;
}

// The console's next frame into *f: 1, or 0 once the program is stopped.
// Every other message read on the way goes to `other` (NULL: dropped).
// Frames that queued while the program was busy are read as one: the last
// one's held buttons and input words, every one's presses and milliseconds.
// A frame carrying a key, a pointer state, steps or an ask ends the read,
// so a later one never writes over its input words, and so does a frame of
// more than one player's run (THE SEATS).
static inline int moy_game_frame(moy_frame_t *f,
                                 void (*other)(const moy_evq_ev_t *ev, const char *args)) {
    static union {
        moy_evq_ev_t ev;
        char b[sizeof(moy_evq_ev_t) + 512];
    } m;
    int got = 0;
    uint32_t pressed = 0, ms = 0;
    for (;;) {
        struct pollfd p = { MOY_EVQ_FD, POLLIN, 0 };
        if (poll(&p, 1, got ? 0 : -1) < 0) {
            return 0;
        }
        if (p.revents & POLLHUP) {
            return 0;
        }
        if (!(p.revents & POLLIN)) {
            if (got) {
                f->pressed = pressed;
                f->ms = ms;
                return 1;
            }
            continue;
        }
        ssize_t n = read(MOY_EVQ_FD, m.b, sizeof m.b - 1);
        if (n == 0) {
            return 0;
        }
        if (n < (ssize_t)sizeof m.ev) {
            continue;
        }
        m.b[n] = 0;
        const char *args = m.b + sizeof m.ev;
        if (m.ev.from <= 1u && strcmp(m.ev.name, "frame") == 0) {
            int32_t v[3 + MOY_FRAME_WORDS];
            for (int i = 0; i < 3 + MOY_FRAME_WORDS; i++) {
                args = moy_game_num_(args, &v[i]);
            }
            f->held = (uint32_t)v[0];
            pressed |= (uint32_t)v[1];
            ms += (uint32_t)v[2];
            memcpy(f->in, v + 3, sizeof f->in);
            got = 1;
            if (f->in[MOY_FRAME_KEY] != 0 || f->in[MOY_FRAME_PTR] != 0
                || f->in[MOY_FRAME_REP] != 0 || f->in[MOY_FRAME_KEYREP] != 0
                || f->in[MOY_FRAME_PLAYERS] > 1) {
                f->pressed = pressed;
                f->ms = ms;
                return 1;
            }
        } else if (other != NULL) {
            other(&m.ev, args);
        }
    }
}

#endif // MOYBYTE_FRAME_H
