// SPDX-License-Identifier: AGPL-3.0-or-later
// Partly clownmdemu's, Copyright Clownacy.
//
// The Mega Drive's FM chip: clownmdemu's fm-operator.c, compiled here, and a
// way of making its samples (FM_OutputSamples) many at a time, to the same
// samples and leaving the chip the same, for the second chip (gen_beside.c).
//
// The core makes a sample of all six channels, then the next, each of its 24
// operators asked everything every time. Between two writes to the chip a
// channel is alone with itself, so this makes a run of one channel's samples,
// one operator after another in the order its algorithm joins them:
//
//   - an operator's envelope is the core's own step (UpdateEnvelope) at each
//     sample where it may move. One that moved nothing says the next moves
//     nothing either until the envelope's counter comes round, and the
//     samples between are the same loudness, their counting done at once;
//   - an operator too quiet to give a bit is not worked out, nor is one that
//     is heard only through it; the first keeps its last two samples, which
//     feed it back;
//   - a sine's sign goes with its table's entry.
//
// The low-frequency oscillator moves every channel, so a run ends where it
// does. The CSM mode, where a timer presses a channel's keys, and the test
// bits are the core's own to make. A GEN_PLAIN_FM build makes every sample
// the core's way, the reference check_gen.py holds this to.
#include "source/fm-operator.c"

#include <string.h>

#include "gen_beside.h"
#ifndef GEN_PLAIN_FM

#define RUN GEN_FM_RUN
#define SILENT (13u << 8)               // an attenuation that leaves no bit of a sample

// The sine as the core's table has it, for a whole turn, the sign the top bit.
static uint16_t g_sine[1024];

static void sine_make(void) {
    for (unsigned i = 0; i < 1024; i++) {
        unsigned quarter = (i & 0xFFu) ^ ((i & 0x100u) != 0 ? 0xFFu : 0);
        g_sine[i] = (uint16_t)(logarithmic_attenuation_sine_table[quarter] | (i & 0x200u) << 6);
    }
}

// A run of one operator: where its wave is at each sample, and how much is
// taken off it, in the sine table's unit.
typedef struct {
    uint32_t at, step;                  // the phase before the first sample, or `turn` where the envelope moves it
    uint16_t off[RUN];                  // or `level`, where all of them are that
    uint16_t turn[RUN];
    int turns, level;
    int loud;                           // some sample may be other than 0
} run_t;

// `n` samples of an envelope that stands: its counters as GetEnvelopeDelta
// leaves them, with no step of it due, or one that would change nothing.
static void clocks_run(FM_Operator *op, uint32_t n, uint32_t mask, unsigned shift, int counted) {
    if (n < op->countdown) {
        op->countdown = (cc_u16l)(op->countdown - n);
        return;
    }
    uint32_t over = n - op->countdown, times = 1 + over / 3, from = op->cycle_counter;
    op->countdown = (cc_u16l)(3 - over % 3);
    op->cycle_counter = (cc_u16l)(from + times);
    if (counted) {                      // the steps due among them, each a turn of the delta's index
        op->delta_index = (cc_u16l)(op->delta_index + ((from + times + mask) >> shift) - ((from + mask) >> shift));
    }
}

static void envelope_run(FM_Operator *op, unsigned am, unsigned am_shift, run_t *r, unsigned n) {
    unsigned shift = FM_SATURATION_SUBTRACT(11, CalculateRate(op) / 4);
    uint32_t mask = (1u << shift) - 1;
    r->at = op->phase.position;
    r->step = op->phase.step;
    r->turns = op->ssgeg.enabled;
    r->loud = 0;
    r->level = -1;
    if (!op->ssgeg.enabled && op->attenuation == 0x3FF && op->envelope_mode == FM_OPERATOR_ENVELOPE_MODE_RELEASE) {
        op->phase.position += op->phase.step * n;       // died away: its clocks alone
        clocks_run(op, n, mask, shift, 1);
        return;
    }
    if (r->turns) {                     // the SSG envelope starts the wave again as it goes round
        for (unsigned i = 0; i < n; i++) {
            r->turn[i] = (uint16_t)(FM_Phase_Increment(&op->phase) >> 10 & 0x3FFu);
            r->off[i] = (uint16_t)(UpdateEnvelope(op, am, am_shift) << 2);
            r->loud |= r->off[i] < SILENT;
        }
        return;
    }
    op->phase.position += op->phase.step * n;
    for (unsigned i = 0; i < n;) {
        unsigned level = op->attenuation, mode = op->envelope_mode;
        uint16_t off = (uint16_t)(UpdateEnvelope(op, am, am_shift) << 2);
        r->off[i++] = off;
        r->loud |= off < SILENT;
        if (level != op->attenuation || mode != (unsigned)op->envelope_mode) {
            shift = FM_SATURATION_SUBTRACT(11, CalculateRate(op) / 4);
            mask = (1u << shift) - 1;
            continue;
        }
        // Nothing moved, so nothing will before the counter's next step.
        uint32_t still = op->countdown - 1 + 3 * ((0u - op->cycle_counter) & mask);
        still = still < n - i ? still : n - i;
        if (still != 0) {
            clocks_run(op, still, mask, shift, 0);
            if (i == 1 && still == n - 1) {
                r->level = off;
                return;
            }
            while (still-- != 0) {
                r->off[i++] = off;
            }
        }
    }
}

static inline int32_t wave(uint32_t turn, uint32_t off) {
    uint32_t s = g_sine[turn & 0x3FFu], down = (s & 0x7FFFu) + off;
    int32_t v = (int32_t)((uint32_t)(power_table[down & 0xFFu] << 2) >> (down >> 8)), sign = -(int32_t)(s >> 15);
    return (v ^ sign) - sign;
}

// The operator's samples, its wave bent by those of `a` and of `b`, where
// there are such; one loop for each of the shapes that come often.
static inline __attribute__((always_inline)) void bent_run(const run_t *r, const int16_t *a, const int16_t *b,
                                                           int16_t *out, unsigned n) {
    uint32_t at = r->at, step = r->step;
    if (r->level >= 0) {
        uint32_t off = (uint32_t)r->level;
        for (unsigned i = 0; i < n; i++) {
            at += step;
            int32_t by = (a != NULL ? a[i] : 0) + (b != NULL ? b[i] : 0);
            out[i] = (int16_t)wave((at >> 10) + (uint32_t)(by >> 1), off);
        }
        return;
    }
    for (unsigned i = 0; i < n; i++) {
        at += step;
        int32_t by = (a != NULL ? a[i] : 0) + (b != NULL ? b[i] : 0);
        out[i] = (int16_t)wave((r->turns ? r->turn[i] : at >> 10) + (uint32_t)(by >> 1), r->off[i]);
    }
}

static void operator_run(const run_t *r, const int16_t *a, const int16_t *b, int16_t *out, unsigned n) {
    if (b != NULL) {
        bent_run(r, a, b, out, n);
    } else if (a != NULL) {
        bent_run(r, a, NULL, out, n);
    } else {
        bent_run(r, NULL, NULL, out, n);
    }
}

// The first operator, bent by its own last two samples.
static void first_run(FM_Channel *c, const run_t *r, int16_t *out, unsigned n) {
    int32_t last = (int16_t)c->operator_1_previous_samples[0], before = (int16_t)c->operator_1_previous_samples[1];
    unsigned back = c->feedback_divisor;
    if (!r->loud) {
        memset(out, 0, n * sizeof *out);
    } else if (back == 9) {             // no feedback
        operator_run(r, NULL, NULL, out, n);
    } else {
        uint32_t at = r->at;
        for (unsigned i = 0; i < n; i++) {
            at += r->step;
            int32_t v = wave((r->turns ? r->turn[i] : at >> 10) + (uint32_t)((last + before) >> back >> 1),
                             r->level >= 0 ? (uint32_t)r->level : r->off[i]);
            before = last;
            last = v;
            out[i] = (int16_t)v;
        }
    }
    c->operator_1_previous_samples[1] = (cc_u16l)(n > 1 ? out[n - 2] : (int16_t)c->operator_1_previous_samples[0]);
    c->operator_1_previous_samples[0] = (cc_u16l)out[n - 1];
}

// How an algorithm joins the four: the operators that bend each, a bit each,
// and the ones that are heard (fm-channel.c's FM_Channel_GetSample).
static const struct {
    uint8_t bent[4], heard;
} JOINED[8] = {
    {{0, 1, 2, 4}, 8}, {{0, 0, 3, 4}, 8}, {{0, 0, 2, 5}, 8}, {{0, 1, 0, 6}, 8},
    {{0, 1, 0, 4}, 10}, {{0, 1, 1, 1}, 14}, {{0, 1, 0, 0}, 14}, {{0, 0, 0, 0}, 15},
};

// A channel's samples, of nine bits; NULL where all are 0.
static const int16_t *channel_run(FM_Channel *c, unsigned am, unsigned n, int heard) {
    static run_t run[4];
    static int16_t out[4][RUN], mix[RUN];
    unsigned loud = 0, want = heard ? JOINED[c->algorithm].heard : 0;
    for (unsigned o = 0; o < 4; o++) {
        envelope_run(&c->operators[o], am, c->amplitude_modulation_shift, &run[o], n);
        loud |= run[o].loud ? 1u << o : 0;
    }
    want &= loud;
    for (unsigned o = 3; o > 0; o--) {
        want |= (want >> o & 1u) != 0 ? JOINED[c->algorithm].bent[o] & loud : 0;
    }
    first_run(c, &run[0], out[0], n);
    for (unsigned o = 1; o < 4; o++) {
        if ((want >> o & 1u) != 0) {
            const int16_t *by[2] = {NULL, NULL};
            unsigned bent = JOINED[c->algorithm].bent[o] & want, k = 0;
            for (unsigned m = 0; m < o; m++) {
                if ((bent >> m & 1u) != 0) {
                    by[k++] = out[m];
                }
            }
            operator_run(&run[o], by[0], by[1], out[o], n);
        }
    }
    int any = 0;
    for (unsigned o = 0; o < 4; o++) {
        if ((want & JOINED[c->algorithm].heard & 1u << o) == 0) {
            continue;
        }
        if (!any) {
            for (unsigned i = 0; i < n; i++) {
                mix[i] = (int16_t)(out[o][i] >> 5);
            }
        } else {
            for (unsigned i = 0; i < n; i++) {
                int v = mix[i] + (out[o][i] >> 5);
                mix[i] = (int16_t)(v > 255 ? 255 : v < -256 ? -256 : v);
            }
        }
        any = 1;
    }
    return any ? mix : NULL;
}

// The timers as FM_OutputSamples leaves them, the CSM mode off.
static void timers_run(FM_State *s, uint32_t n) {
    for (unsigned t = 0; t < CC_COUNT_OF(s->timers); t++) {
        FM_Timer *timer = &s->timers[t];
        uint32_t left = n;
        while (left >= timer->counter) {
            left -= timer->counter;
            s->status |= timer->enabled ? 1u << t : 0;
            timer->counter = timer->value;
        }
        timer->counter -= left;
    }
}

// What a sample of a channel adds to a side, in sixteenths: GetFinalSample's
// (fm.c), the chip's step either side of 0 with it.
static inline int32_t side(int32_t s, int on) {
    return ((on ? s + (s < 0) : 0) + (s < 0 ? -4 : 4));
}
#define UNIT ((1 << (16 - 9)) / FM_VOLUME_DIVISOR)

// The samples the oscillator leaves the channels as they are for, up to
// `most`, their steps of it taken.
static uint32_t still_run(FM_State *s, uint32_t most) {
    if (FM_LFO_Advance(&s->lfo)) {
        for (unsigned c = 0; c < CC_COUNT_OF(s->channels); c++) {
            FM_Channel_SetPhaseModulation(&s->channels[c].state, s->lfo.phase_modulation);
        }
    }
    uint32_t n = 1;
    if (!s->lfo.enabled) {
        for (; n < most; n++) {
            FM_LFO_Advance(&s->lfo);
        }
    }
    while (n < most) {
        FM_LFO next = s->lfo;
        if (FM_LFO_Advance(&next) || next.amplitude_modulation != s->lfo.amplitude_modulation) {
            break;
        }
        s->lfo = next;
        n++;
    }
    return n;
}

void gen_fm_samples(FM *fm, cc_s16l *out, uint32_t frames, const uint16_t *dac) {
    FM_State *s = &fm->state;
    if (s->channel_3_metadata.csm_mode_enabled || s->dac_test || fm->configuration.ladder_effect_disabled) {
        const cc_u16l last = s->dac_sample;
        for (uint32_t i = 0; i < frames; i++) {
            s->dac_sample = dac != NULL ? dac[i] : last;
            FM_OutputSamples(fm, out + 2 * i, 1);
        }
        s->dac_sample = last;
        return;
    }
    if (g_sine[0] == 0) {
        sine_make();
    }
    while (frames > 0) {
        static int32_t sum[RUN], one[2][RUN];           // both sides', and one's alone
        const uint32_t n = still_run(s, frames < RUN ? frames : RUN);
        int32_t all = 0;
        int alone[2] = {0, 0};
        memset(sum, 0, n * sizeof sum[0]);
        for (unsigned c = 0; c < CC_COUNT_OF(s->channels); c++) {
            FM_ChannelMetadata *m = &s->channels[c];
            const int is_dac = c == 5 && s->dac_enabled;
            const int16_t *mix = channel_run(&m->state, s->lfo.amplitude_modulation, n, !is_dac);
            static int16_t played[RUN];
            if (is_dac) {
                for (uint32_t i = 0; i < n; i++) {
                    played[i] = (int16_t)(((dac != NULL ? dac[i] : s->dac_sample) & 0x1FF) - 0x100);
                }
                mix = played;
            }
            if (mix == NULL) {
                all += side(0, 0);
            } else if (m->pan_left && m->pan_right) {
                for (uint32_t i = 0; i < n; i++) {
                    sum[i] += side(mix[i], 1);
                }
            } else {
                const int on[2] = {m->pan_left, m->pan_right};
                for (unsigned k = 0; k < 2; k++) {
                    if (!alone[k]) {
                        alone[k] = 1;
                        memset(one[k], 0, n * sizeof one[k][0]);
                    }
                    for (uint32_t i = 0; i < n; i++) {
                        one[k][i] += side(mix[i], on[k]);
                    }
                }
            }
        }
        for (unsigned k = 0; k < 2; k++) {
            for (uint32_t i = 0; i < n; i++) {
                out[2 * i + k] = (cc_s16l)(out[2 * i + k] + (sum[i] + all + (alone[k] ? one[k][i] : 0)) * UNIT);
            }
        }
        timers_run(s, n);
        out += 2 * n;
        dac = dac != NULL ? dac + n : NULL;
        frames -= n;
    }
}
#else
void gen_fm_samples(FM *fm, cc_s16l *out, uint32_t frames, const uint16_t *dac) {
    (void)dac;
    FM_OutputSamples(fm, out, frames);
}
#endif
