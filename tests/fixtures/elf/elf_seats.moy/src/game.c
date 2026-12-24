// seats: a native game whose state is every frame it has read (THE SEATS,
// sdk/include/moybyte/frame.h): each frame folds its players, every
// player's buttons held and pressed, its milliseconds and its seed into an
// FNV-1a hash, counts the frames, and writes both into its screen's first
// eight pixels, low byte first, then presents. Run as a cart whose id ends in
// ".slow", it sleeps 80 ms on every tenth frame before it presents: a
// console whose game falls behind. One whose id ends in ".hang" stops taking
// frames after its thirtieth, until it is stopped. In a match it says the
// hash as its world (moy_match_digest) where the consoles look at one; a
// copy whose id ends in ".parted" says another from its hundredth frame. A
// row of its own chosen on the pause card it folds into the hash too.
#include <poll.h>
#include <stdint.h>
#include <string.h>
#include <time.h>

#include "moybyte/game.h"
#include "moybyte/os.h"

static int ends(const char *s, const char *end) {
    size_t n = strlen(s), k = strlen(end);
    return n >= k && strcmp(s + n - k, end) == 0;
}

// Waits, taking no frame, until its descriptor is hung up (its stop).
static void hang(void) {
    for (;;) {
        struct pollfd p = { MOY_EVQ_FD, 0, 0 };
        if (poll(&p, 1, 0) < 0 || (p.revents & POLLHUP)) {
            return;
        }
        struct timespec ts = {0, 10 * 1000 * 1000};
        nanosleep(&ts, NULL);
    }
}

// Its state is the module's data, so two loads of it are two games only
// where each maps its own (runtime/host/moyhost_elf.c).
static uint32_t h = 2166136261u, frames;

static uint32_t fold(uint32_t h, uint32_t v) {
    for (int i = 0; i < 4; i++) {
        h = (h ^ ((v >> (8 * i)) & 0xFFu)) * 16777619u;
    }
    return h;
}

static void row(const moy_evq_ev_t *ev, const char *args) {
    if (ev->from <= 1u && strcmp(ev->name, "moy_menu") == 0) {
        int32_t index = 0;
        moy_game_num_(args, &index);
        h = fold(h, 0x6d656e75u + (uint32_t)index);
    }
}

int main(int argc, char **argv) {
    moy_canvas c;
    uint8_t *px = moy_game_screen(&c);
    if (px == NULL) {
        return 2;
    }
    int slow = argc > 0 && ends(argv[0], ".slow");
    int hangs = argc > 0 && ends(argv[0], ".hang");
    int parted = argc > 0 && ends(argv[0], ".parted");
    moy_frame_t f;
    moy_on("moy_menu", 1);
    while (moy_game_frame(&f, row)) {
        int32_t players = moy_frame_players(&f);
        h = fold(h, (uint32_t)players);
        for (int32_t p = 0; p < players; p++) {
            h = fold(h, moy_frame_buttons(&f, p, 0));
            h = fold(h, moy_frame_buttons(&f, p, 1));
        }
        h = fold(h, f.ms);
        h = fold(h, (uint32_t)f.in[MOY_FRAME_SEED]);
        frames++;
        if (frames % 32u == 28u) {
            moy_match_digest((int32_t)frames, (int32_t)(h + (parted && frames > 100u ? 1u : 0u)));
        }
        if (slow && frames % 10u == 0u) {
            struct timespec ts = {0, 80 * 1000 * 1000};
            nanosleep(&ts, NULL);
        }
        for (int i = 0; i < 4; i++) {
            px[i] = (uint8_t)(h >> (8 * i));
            px[4 + i] = (uint8_t)(frames >> (8 * i));
        }
        moy_present(px, (size_t)c.w * (size_t)c.h);
        if (hangs && frames == 30u) {
            hang();
            return 0;
        }
    }
    return 0;
}
