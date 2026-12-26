// SPDX-License-Identifier: GPL-2.0-or-later
//
// SOUND OF A GAME THAT RUNS BEHIND ITS CLOCK, which makes less of it than is
// played: one of its own waves is played again, so it lasts longer at the same
// pitch and no gap is heard. A frame's samples go through longer(); where it
// is asked to, it starts them with a repeat of the last 8 to 20 ms, as long as
// the wave that is nearest to what follows and faded into it, and else gives
// them as they are. It holds nothing back, so it adds no delay of its own.
#ifndef MOY_LONGER_H
#define MOY_LONGER_H
#include <math.h>
#include <stdint.h>
#include <string.h>

enum { LONGER_LEAST = 184, LONGER_MOST = 440, LONGER_FADE = 128 };
static int16_t g_heard[LONGER_MOST];    // the last samples given, as the game made them

// How far back the wave nearest to the next LONGER_FADE samples began.
static int longer_lag(const int16_t *x) {
    int best = LONGER_MOST;
    float most = -1e30f;
    for (int lag = LONGER_LEAST; lag <= LONGER_MOST; lag += 2) {
        float with = 0, own = 1;
        for (int i = 0; i < LONGER_FADE; i += 2) {
            float past = i < lag ? g_heard[LONGER_MOST - lag + i] : x[i - lag];
            with += past * (float)x[i];
            own += past * past;
        }
        float near = with * fabsf(with) / own;
        if (near > most) {
            most = near;
            best = lag;
        }
    }
    return best;
}

// `n` samples of `x` (LONGER_MOST or more to be made longer) to `out`, which
// has room for LONGER_MOST more. How many it is given.
static int longer(int16_t *out, const int16_t *x, int n, int more_of_it) {
    int more = 0;
    if (more_of_it && n >= LONGER_FADE) {
        more = longer_lag(x);
        for (int i = 0; i < LONGER_FADE; i++) {
            int past = i < more ? g_heard[LONGER_MOST - more + i] : x[i - more];
            out[i] = (int16_t)((x[i] * (LONGER_FADE - i) + past * i) / LONGER_FADE);
        }
        for (int i = LONGER_FADE; i < more; i++) {
            out[i] = g_heard[LONGER_MOST - more + i];
        }
        int from = more > LONGER_FADE ? more : LONGER_FADE;
        memcpy(out + from, x + from - more, (size_t)(n + more - from) * sizeof *out);
    } else {
        memcpy(out, x, (size_t)n * sizeof *out);
    }
    if (n >= LONGER_MOST) {
        memcpy(g_heard, x + n - LONGER_MOST, sizeof g_heard);
    } else {
        memmove(g_heard, g_heard + n, (size_t)(LONGER_MOST - n) * sizeof *g_heard);
        memcpy(g_heard + LONGER_MOST - n, x, (size_t)n * sizeof *g_heard);
    }
    return n + more;
}
#endif
