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

static void noise_end(PSG_NoiseState *z) {
    z->fake_output_bit = !z->fake_output_bit;
    if (z->fake_output_bit) {
        z->real_output_bit = (z->shift_register & 0x8000) >> 15;
        z->shift_register = (cc_u16l)(z->shift_register << 1 | z->real_output_bit);
        if (z->type == PSG_NOISE_TYPE_WHITE) {
            z->shift_register ^= (z->shift_register & 0x2000) >> 13;
        }
    }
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
    if (z->attenuation == SILENT) {
        uint32_t step = again > 0 ? again : 1;
        for (; noise <= frames; noise += step) {
            noise_end(z);
            z->countdown = 0;
        }
        z->countdown = noise_left(z, again, noise - frames);
        noise = NEVER;
    }
    uint32_t done = 0;
    for (;;) {
        uint32_t next = noise;
        for (int i = 0; i < TONES; i++) {
            next = ends[i] < next ? ends[i] : next;
        }
        if (next > frames) {
            break;
        }
        int32_t was = sum;
        for (int i = 0; i < TONES; i++) {
            if (ends[i] == next) {
                PSG_ToneState *t = &s->tones[i];
                t->output_bit = !t->output_bit;
                ends[i] += t->countdown_master;
                sum -= out[i];
                sum += out[i] = psg_volumes[t->attenuation][t->output_bit];
            }
        }
        if (noise == next) {
            noise_end(z);
            noise += again > 0 ? again : 1;
            sum -= out[TONES];
            sum += out[TONES] = psg_volumes[z->attenuation][z->real_output_bit];
            z->countdown = 0;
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
    if (noise != NEVER) {
        z->countdown = noise_left(z, again, noise - frames);
    }
}
#endif
