// SPDX-License-Identifier: AGPL-3.0-or-later
// Partly clownmdemu's, Copyright Clownacy.
//
// The Mega Drive's PSG: clownmdemu's psg.c, compiled here, and a way of
// making its samples (PSG_Update) a level at a time, to the same samples and
// leaving the chip the same.
//
// The core makes each of the chip's 224 thousand samples a second, each
// channel's counter counted down by one every time. A channel's output only
// moves where its counter ends, so between two such ends of any channel that
// is heard the chip's level stands, and gen_psg_run gives that level and how
// many samples it lasts. A silent channel's counter goes on with nobody to
// hear it, its ends counted at once. A GEN_PLAIN_PSG build makes every
// sample the core's way, the reference check_gen.py holds this to.
#include "source/psg.c"

#include "gen_psg.h"
#ifndef GEN_PLAIN_PSG

#define SILENT 0xF
#define TONES 3
#define NEVER UINT32_MAX

// The noise's register, which moves at every second end of its counter.
static inline __attribute__((always_inline)) void noise_shift(PSG_NoiseState *z) {
    uint32_t bit = z->shift_register >> 15 & 1u, reg = z->shift_register << 1 | bit;
    if (z->type == PSG_NOISE_TYPE_WHITE) {
        reg ^= reg >> 13 & 1u;
    }
    z->real_output_bit = (cc_bool)bit;
    z->shift_register = (cc_u16l)reg;
}

static inline uint32_t first_of(const uint32_t *ends) {
    uint32_t e = ends[0] < ends[1] ? ends[0] : ends[1];
    return e < ends[2] ? e : ends[2];
}

// The noise's counter as a run ends: with nothing to count again from, one
// that has ended (0) stays so.
static cc_u16l noise_left(const PSG_NoiseState *z, uint32_t again, uint32_t left) {
    return again == 0 && z->countdown == 0 ? 0 : (cc_u16l)left;
}

void gen_psg_run(PSG *psg, uint32_t frames, void (*level)(int32_t v, uint32_t n)) {
    if (frames == 0) {
        return;
    }
    PSG_State *s = &psg->state;
    PSG_NoiseState *z = &s->noise;
    // The sample, counted from 1, at which each channel's counter next ends:
    // a sample has what its own end made.
    uint32_t ends[TONES], noise = z->countdown > 1 ? z->countdown : 1;
    uint32_t again = z->frequency_mode == 3 ? s->tones[TONES - 1].countdown_master : 0x10u << z->frequency_mode;
    int32_t out[TONES + 1], sum = 0;
    for (int i = 0; i < TONES; i++) {
        PSG_ToneState *t = &s->tones[i];
        uint32_t end = t->countdown > 1 ? t->countdown : 1;
        out[i] = psg_volumes[t->attenuation][t->output_bit];
        sum += out[i];
        ends[i] = NEVER;
        if (t->countdown_master == 0) {     // it holds its phase
            t->countdown = t->countdown > frames ? (cc_u16l)(t->countdown - frames) : 0;
        } else if (t->attenuation != SILENT) {
            ends[i] = end;
        } else {
            if (end <= frames) {
                uint32_t n = 1 + (frames - end) / t->countdown_master;
                t->output_bit ^= n & 1u;
                end += n * t->countdown_master;
            }
            t->countdown = (cc_u16l)(end - frames);
        }
    }
    out[TONES] = psg_volumes[z->attenuation][z->real_output_bit];
    sum += out[TONES];
    // The noise's register next moves at `moves`, and every second end after.
    const uint32_t step = again > 0 ? again : 1;
    uint32_t moves = z->fake_output_bit ? noise + step : noise;
    if (noise <= frames) {
        const uint32_t n = 1 + (frames - noise) / step;
        z->fake_output_bit ^= n & 1u;
        noise += n * step;
        z->countdown = 0;
    }
    z->countdown = noise_left(z, again, noise - frames);
    if (z->attenuation == SILENT) {
        for (; moves <= frames; moves += 2 * step) {
            noise_shift(z);
        }
        moves = NEVER;
    }
    uint32_t done = 0, tone = first_of(ends);
    for (;;) {
        const uint32_t next = moves < tone ? moves : tone;
        if (next > frames) {
            break;
        }
        const int32_t was = sum;
        if (tone == next) {
            for (int i = 0; i < TONES; i++) {
                if (ends[i] == next) {
                    PSG_ToneState *t = &s->tones[i];
                    t->output_bit = !t->output_bit;
                    ends[i] += t->countdown_master;
                    sum -= out[i];
                    sum += out[i] = psg_volumes[t->attenuation][t->output_bit];
                }
            }
            tone = first_of(ends);
        }
        if (moves == next) {
            noise_shift(z);
            moves += 2 * step;
            sum -= out[TONES];
            sum += out[TONES] = psg_volumes[z->attenuation][z->real_output_bit];
        }
        if (sum != was && next - 1 > done) {
            level(was, next - 1 - done);
            done = next - 1;
        }
    }
    if (frames > done) {
        level(sum, frames - done);
    }
    for (int i = 0; i < TONES; i++) {
        if (ends[i] != NEVER) {
            s->tones[i].countdown = (cc_u16l)(ends[i] - frames);
        }
    }
}
#endif
