// moy_chime: the boot chime's decoder and mixer. The header has the design.

#include "moy_chime.h"

#include "moy_chime_data.h"

static const int16_t STEPS[89] = {
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230,
    253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963,
    1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327,
    3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442,
    11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794,
    32767,
};
static const int8_t INDEX[8] = {-1, -1, -1, -1, 2, 4, 6, 8};

uint32_t moy_chime_ms(void) {
    return (uint32_t)((MOY_CHIME_FRAMES * 1000u + MOY_CHIME_RATE - 1u) / MOY_CHIME_RATE);
}

// The next chime frame, 0 past the end (counted all the same).
static int16_t decode(moy_chime_t *c) {
    uint32_t i = c->next++;
    if (i >= MOY_CHIME_FRAMES) {
        return 0;
    }
    int nib = (moy_chime_adpcm[i >> 1] >> (4 * (i & 1u))) & 15;
    int32_t step = STEPS[c->idx];
    int32_t diff = step >> 3;
    if (nib & 1) {
        diff += step >> 2;
    }
    if (nib & 2) {
        diff += step >> 1;
    }
    if (nib & 4) {
        diff += step;
    }
    int32_t p = (nib & 8) ? c->pred - diff : c->pred + diff;
    c->pred = p < -32768 ? -32768 : (p > 32767 ? 32767 : p);
    int32_t x = c->idx + INDEX[nib & 7];
    c->idx = x < 0 ? 0 : (x > 88 ? 88 : x);
    return (int16_t)c->pred;
}

void moy_chime_start(moy_chime_t *c, int out_rate) {
    c->step = out_rate > 0 ? ((uint32_t)MOY_CHIME_RATE << 16) / (uint32_t)out_rate
                           : 1u << 16;
    c->frac = 0;
    c->next = 0;
    c->pred = 0;
    c->idx = 0;
    c->a = 0;
    c->b = decode(c);
    c->a = c->b;
    c->b = decode(c);
}

// Ended once both frames the position lies between are past the last.
bool moy_chime_mix(moy_chime_t *c, int16_t *out, int n, int ch, int level) {
    if (c->next > MOY_CHIME_FRAMES + 1u) {
        return false;
    }
    level = level < 0 ? 0 : (level > 7 ? 7 : level);
    for (int i = 0; i < n; i++) {
        int32_t v = c->a + (((int32_t)c->b - c->a) * (int32_t)(c->frac >> 1) >> 15);
        v = v * level / 7;
        for (int k = 0; k < ch; k++) {
            int32_t s = out[i * ch + k] + v;
            out[i * ch + k] = (int16_t)(s < -32768 ? -32768 : (s > 32767 ? 32767 : s));
        }
        c->frac += c->step;
        while (c->frac >= (1u << 16)) {
            c->frac -= 1u << 16;
            c->a = c->b;
            c->b = decode(c);
        }
        if (c->next > MOY_CHIME_FRAMES + 1u) {
            return false;
        }
    }
    return true;
}
