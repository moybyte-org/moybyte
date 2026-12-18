// moy_sd_recover: an SPI card that will not initialise, brought back on the
// bus (moy_sd.c's THE STUCK CARD). The policy alone, with no ESP-IDF, so the
// host compiles it (tests/test_moy_sd_recover.py).

#ifndef MOY_SD_RECOVER_H
#define MOY_SD_RECOVER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Unstick passes, each followed by a whole card_init (whose ACMD41 waits up to
// three seconds), before the bring-up gives up on the bus.
#define MOY_SD_RECOVER_PASSES 1

// GO_IDLE_STATE's answer from a card in SPI mode's idle state.
#define MOY_SD_R1_IDLE 0x01u

// The R1 among the `n` bytes clocked after a command: the first with its top
// bit clear, 0xFF where the card answered nothing.
static inline uint8_t moy_sd_r1(const uint8_t *b, size_t n) {
    for (size_t i = 0; i < n; i++) {
        if (!(b[i] & 0x80u)) {
            return b[i];
        }
    }
    return 0xFFu;
}

// `init` until it answers 0; before each retry one `unstick` pass, at most
// MOY_SD_RECOVER_PASSES, and none after a pass that found no card answering
// idle (no card in the slot: nothing to wait for). Answers init's last answer,
// counts the passes in `*passes`, and says in `*stuck` whether init still
// fails on a card that answered idle: one only a power cycle brings back.
static inline int moy_sd_init_recovering(int (*init)(void *), bool (*unstick)(void *),
                                         void *ctx, int *passes, bool *stuck) {
    int err = init(ctx);
    bool answered = false;
    *passes = 0;
    while (err != 0 && *passes < MOY_SD_RECOVER_PASSES) {
        (*passes)++;
        answered = unstick(ctx);
        if (!answered) {
            break;
        }
        err = init(ctx);
    }
    *stuck = err != 0 && answered;
    return err;
}

#endif // MOY_SD_RECOVER_H
