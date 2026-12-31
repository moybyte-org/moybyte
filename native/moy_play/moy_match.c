// moy_match: the link's protocol and the lockstep session (moy_match.h has
// the contract and the measurements behind it).

#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

#include "moy_match.h"
#include "moy_json.h"
#include "moy_kmem.h"
#include "moy_radio.h"

const uint8_t MOY_MATCH_BROADCAST[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};

// BEAMING A FILE (the end of this file).
static void on_beam(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg, size_t n,
                    uint32_t now);
static void beam_tick(moy_match_t *m, uint32_t now);
static void beam_power(moy_match_t *m, uint32_t now);
static bool beam_holds_channel(const moy_match_t *m);
static bool beam_hears(const moy_match_t *m, uint32_t now);
static bool beam_keeps(const moy_match_t *m, uint32_t now);
static bool beam_listens(const moy_match_t *m);
static bool beam_receives(const moy_match_t *m);
static bool beam_offers(const moy_match_t *m);
static bool beam_takes(const moy_match_t *m);
static int beam_rests(moy_match_t *m, uint32_t now);

static void say(moy_match_t *m, const char *fmt, ...) {
    char line[160];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof(line), fmt, ap);
    va_end(ap);
    if (m->io != NULL && m->io->say != NULL) {
        m->io->say(m->io->ctx, line);
    } else {
        printf("%s\n", line);
    }
}

static void copy_str(char *dst, size_t cap, const char *src, size_t n) {
    if (src == NULL) {
        n = 0;
    }
    if (n >= cap) {
        n = cap - 1u;
    }
    if (n) {
        memcpy(dst, src, n);
    }
    dst[n] = 0;
}

// -- the session's tapes ---------------------------------------------------------
//
// A ring of masks by frame, a cart's thirteen buttons in SPEC.md 7.3's order
// and the chosen row above them (MOY_MATCH_ROW_SHIFT): each slot keeps the
// frame it holds, so a stale slot reads as ABSENT, never as a plausible old
// input.

static void tape_put(int32_t *fr, uint16_t *mk, int32_t f, uint16_t mask) {
    unsigned i = (unsigned)f & (MOY_MATCH_TAPE - 1u);
    fr[i] = f;
    mk[i] = mask;
}

static int tape_get(const int32_t *fr, const uint16_t *mk, int32_t f) {
    unsigned i = (unsigned)f & (MOY_MATCH_TAPE - 1u);
    return fr[i] == f ? mk[i] : -1;
}

static void tape_clear(int32_t *fr) {
    for (unsigned i = 0; i < MOY_MATCH_TAPE; i++) {
        fr[i] = -1;
    }
}

// -- the transport ---------------------------------------------------------------

static bool send_to(moy_match_t *m, const uint8_t mac[6], const uint8_t *p, size_t n) {
    if (!m->active || m->io == NULL || m->io->send == NULL) {
        return false;
    }
    if (m->io->send(m->io->ctx, mac, p, n) != 0) {
        m->drops++;
        copy_str(m->error, sizeof(m->error), "send failed", 11);
        return false;
    }
    m->tx++;
    return true;
}

static bool broadcast(moy_match_t *m, const uint8_t *p, size_t n) {
    return send_to(m, MOY_MATCH_BROADCAST, p, n);
}

bool moy_match_broadcast(moy_match_t *m, const uint8_t *p, size_t n) {
    return broadcast(m, p, n);
}

static void tune(moy_match_t *m, uint32_t now);

// A frame of the console's own ports or game: held while it glances
// (THE GATHER), sent where it rests when it is back; a glance whose hold is
// full ends now.
static bool send_own(moy_match_t *m, const uint8_t *p, size_t n) {
    if (m->glance && n <= sizeof(m->held[0])) {
        if (m->held_n < MOY_MATCH_GLANCE_HELD) {
            memcpy(m->held[m->held_n], p, n);
            m->held_len[m->held_n++] = (uint8_t)n;
            return true;
        }
        tune(m, m->polled);
    }
    return broadcast(m, p, n);
}

static void add_peer(moy_match_t *m, const uint8_t mac[6]) {
    if (m->io != NULL && m->io->add_peer != NULL) {
        m->io->add_peer(m->io->ctx, mac);
    }
}

// -- the lockstep session ----------------------------------------------------------

uint32_t moy_lockstep_seed_of(uint32_t seed, int32_t f) {
    // Mixed rather than seed ^ frame, so a cart that asks for one number a
    // frame does not see the low bits of a counter.
    uint32_t x = (seed ^ ((uint32_t)f * 0x9E3779B1u)) & 0x7FFFFFFFu;
    x ^= x >> 15;
    x = (x * 0x2545F491u) & 0x7FFFFFFFu;
    return x ? x : 1u;
}

int moy_lockstep_begin(moy_match_t *m, int index, uint32_t seed, uint8_t session,
                       const char *cfg) {
    if (index != 0 && index != 1) {
        return -1;
    }
    moy_lockstep_t *s = &m->s;
    memset(s, 0, sizeof(*s));
    s->live = true;
    s->index = index;
    s->peer = 1 - index;
    s->seed = seed;
    s->session = session;
    s->delay = MOY_MATCH_DELAY;
    s->redundancy = MOY_MATCH_REDUNDANCY;
    s->last_peer_frame = -1;
    s->peer_need = -1;
    tape_clear(s->mine_f);
    tape_clear(s->theirs_f);
    for (int i = 0; i < 64; i++) {
        s->arr_f[i] = -1;
    }
    // The match's seed is the frame-zero state both consoles agree on: the
    // cart's _init draws from it.
    s->frame_seed = seed;
    s->hist = MOY_LOCKSTEP_HASH0;
    s->world_f = -1;
    s->told_f = -1;
    s->tree_f = -1;
    s->ck_last = -1;
    s->peer_ck_f = -1;
    s->peer_ck_cmp = -1;
    s->desync = -1;
    s->peer_margin = 255;
    s->rep_min = 255;
    s->last_win = 255;
    s->peer_win = 255;
    for (int i = 0; i < MOY_MATCH_CHECKS; i++) {
        s->ck_f[i] = -1;
    }
    if (cfg != NULL) {
        copy_str(s->config, sizeof(s->config), cfg, strlen(cfg));
    }
    moy_lockstep_rate(m, MOY_MATCH_TICK_HZ);
    return 0;
}

// The pace and what is a time at `hz`: the period, the delay's ceiling and
// the escalation window.
static void pace(moy_lockstep_t *s, int hz) {
    s->tick_hz = (uint16_t)hz;
    s->tick_ms = 1000u / (uint32_t)hz;
    s->tick_rem = 0;
    s->delay_max = (MOY_MATCH_DELAY_MAX_MS * hz + 999) / 1000;
    if (s->delay_max < 1) {
        s->delay_max = 1;
    }
    s->escalate_ticks = MOY_MATCH_ESCALATE_S * hz;
    s->escalate_at = (uint32_t)((MOY_MATCH_ESCALATE_AT * hz + MOY_MATCH_TICK_HZ / 2)
                                / MOY_MATCH_TICK_HZ);
}

void moy_lockstep_rate(moy_match_t *m, int hz) {
    moy_lockstep_t *s = &m->s;
    if (hz < 10) {
        hz = 10;
    } else if (hz > MOY_MATCH_TICK_FAST) {
        hz = MOY_MATCH_TICK_FAST;
    }
    pace(s, hz);
    s->hz0 = (uint16_t)hz;
    s->base_f = s->base_ms = 0;
    s->step_hz = 0;
    s->stepped = false;
    s->has_rate = false;
}

int moy_lockstep_hz_at(const moy_match_t *m, int32_t f) {
    const moy_lockstep_t *s = &m->s;
    if (s->step_hz != 0 && f >= s->step_from) {
        return s->step_hz;
    }
    return s->hz0 ? s->hz0 : MOY_MATCH_TICK_HZ;
}

int32_t moy_lockstep_ms(const moy_match_t *m, int32_t f) {
    const moy_lockstep_t *s = &m->s;
    int64_t hz0 = s->hz0 ? s->hz0 : MOY_MATCH_TICK_HZ;
    if (s->step_hz == 0 || f <= s->step_from) {
        return (int32_t)(s->base_ms + (int64_t)(f - s->base_f) * 1000 / hz0);
    }
    int64_t base = s->base_ms + (int64_t)(s->step_from - s->base_f) * 1000 / hz0;
    return (int32_t)(base + (int64_t)(f - s->step_from) * 1000 / s->step_hz);
}

// A step to `hz` from frame `from` on, on both consoles. One this console
// has taken already becomes the rate before it.
static void name_step(moy_match_t *m, int hz, int32_t from) {
    moy_lockstep_t *s = &m->s;
    if (s->stepped) {
        s->base_ms = moy_lockstep_ms(m, s->step_from);
        s->base_f = s->step_from;
        s->hz0 = s->step_hz;
        s->stepped = false;
    }
    s->step_hz = (uint8_t)hz;
    s->step_from = from;
}

// The host's step down (STEP_*), asked at each tick that ran: lockstep ticks
// both consoles at the slower one's pace, and a lower rate gives its frame
// the time it takes.
static void step_down(moy_match_t *m, uint32_t now) {
    static const uint8_t RATES[] = { 50, 45, 40, MOY_MATCH_TICK_HZ };
    moy_lockstep_t *s = &m->s;
    uint32_t gap = now - s->rate_at;
    s->rate_at = now;
    if (!s->has_rate || gap > MOY_MATCH_STEP_SETTLE_MS) {
        s->has_rate = true;             // the first tick, or the first after a pause
        s->rate_f = -1;
        s->rate_ms = now;
        return;
    }
    if (s->rate_f < 0) {
        if (now - s->rate_ms >= MOY_MATCH_STEP_SETTLE_MS) {
            s->rate_f = s->frame;
            s->rate_ms = now;
            s->rate_long = 0;
        }
        return;
    }
    s->rate_long = gap > s->rate_long ? gap : s->rate_long;
    uint32_t ms = now - s->rate_ms;
    if (ms < MOY_MATCH_STEP_WINDOW_MS) {
        return;
    }
    ms -= s->rate_long;
    uint32_t ticks = (uint32_t)(s->frame - s->rate_f - 1);
    s->rate_f = s->frame;
    s->rate_ms = now;
    s->rate_long = 0;
    if (ms < MOY_MATCH_STEP_WINDOW_MS / 2u
            || ticks * 100000u >= (uint32_t)s->tick_hz * MOY_MATCH_STEP_BAR * ms) {
        return;
    }
    int hz = MOY_MATCH_TICK_HZ;
    for (size_t i = 0; i < sizeof(RATES) && s->peer_steps && !s->whole; i++) {
        if (RATES[i] < s->tick_hz && ticks * 1000u >= RATES[i] * ms) {
            hz = RATES[i];
            break;
        }
    }
    say(m, "Moybyte link: %d ticks/s of %d, stepping to %d Hz at frame %ld",
        (int)(ticks * 1000u / ms), (int)s->tick_hz, hz, (long)(s->frame + MOY_MATCH_STEP_LEAD));
    name_step(m, hz, s->frame + MOY_MATCH_STEP_LEAD);
}

// This console reached the step's frame: its pace and its delay move to the
// new rate, the delay keeping its ms (rounded up), and the window opens anew.
static void take_step(moy_match_t *m) {
    moy_lockstep_t *s = &m->s;
    int was = s->tick_hz;
    pace(s, s->step_hz);
    int d = (s->delay * s->step_hz + was - 1) / was;
    s->delay = d < MOY_MATCH_DELAY ? MOY_MATCH_DELAY : d > s->delay_max ? s->delay_max : d;
    s->stepped = true;
    s->delay_mark = s->frame;
    s->win_mark = s->frame;
    s->win_stalls = 0;
    s->last_win = 255;
    s->has_rate = false;
    say(m, "Moybyte link: %d Hz from frame %ld, input delay %d (%d ms)", s->step_hz,
        (long)s->step_from, s->delay, (int)(s->delay * 1000 / s->tick_hz));
}

// One period: tick_ms, plus the ms the fraction has gathered (60 Hz is
// 16 ms twice and 17 once).
static uint32_t period(moy_lockstep_t *s) {
    uint32_t hz = s->tick_hz ? s->tick_hz : MOY_MATCH_TICK_HZ;
    s->tick_rem = (uint16_t)(s->tick_rem + 1000u % hz);
    if (s->tick_rem >= hz) {
        s->tick_rem = (uint16_t)(s->tick_rem - hz);
        return s->tick_ms + 1u;
    }
    return s->tick_ms;
}

bool moy_lockstep_gate(moy_match_t *m, uint32_t now, bool due) {
    moy_lockstep_t *s = &m->s;
    bool ready = s->waiting && tape_get(s->theirs_f, s->theirs_m, s->frame) >= 0;
    if (!due && !ready && s->has_lock && now - s->lock_at < MOY_MATCH_LOCK_MS) {
        return false;
    }
    s->has_lock = true;
    s->lock_at = now;
    return true;
}

// The BYE a live, bound session says as the console lets go of it, into
// p[3]; 0 where there is none.
static size_t bye_frame(const moy_match_t *m, uint8_t p[3]) {
    if (!m->s.live || !m->s.bound) {
        return 0;
    }
    p[0] = MOY_MATCH_PROTO;
    p[1] = MOY_MATCH_T_BYE;
    p[2] = m->s.session;
    return 3;
}

void moy_lockstep_close(moy_match_t *m) {
    moy_lockstep_t *s = &m->s;
    // The console lets go of a live match: the peer hears it now rather
    // than stalling to GIVE_UP. A few copies, the air having no ack.
    uint8_t bye[4];
    size_t n = bye_frame(m, bye);
    if (n > 0 && m->bye_why != MOY_MATCH_BYE_LEFT) {
        bye[n++] = m->bye_why;          // why, after the session it names
    }
    for (int i = 0; n > 0 && i < MOY_MATCH_BYE_SENDS; i++) {
        broadcast(m, bye, n);
    }
    tape_clear(s->mine_f);
    tape_clear(s->theirs_f);
    s->live = false;
    s->held[0] = s->held[1] = s->prev[0] = s->prev[1] = 0;
    s->pressed[0] = s->pressed[1] = 0;
    s->choice[0] = s->choice[1] = 0;
}

bool moy_lockstep_pending(const moy_match_t *m, uint32_t now) {
    const moy_lockstep_t *s = &m->s;
    return !s->has_next || (int32_t)(now - s->next_ms) >= 0;
}

bool moy_lockstep_due(moy_match_t *m, uint32_t now) {
    moy_lockstep_t *s = &m->s;
    if (!s->has_next) {
        s->has_next = true;
        s->next_ms = now + period(s);
        if (!s->has_tps) {
            // The rate's window opens at the first tick, so a match formed
            // mid-window never reports a frozen first rate.
            s->has_tps = true;
            s->tps_ms = now;
        }
        return true;
    }
    if ((int32_t)(now - s->next_ms) < 0) {
        return false;
    }
    uint32_t step = period(s);
    uint32_t nx = s->next_ms + step;
    // A slot a stalled frame takes ticks nothing, and a dropped debt moves
    // every later slot: both are ticks the match never gets back.
    uint32_t lost = s->waiting ? step : 0u;
    if ((int32_t)(now - nx) >= 0) {
        lost += now - s->next_ms;
        nx = now + step;                // any debt of a full tick is dropped
    }
    if (s->waiting) {
        s->stall_ms += lost;
    } else {
        s->late_ms += lost;
    }
    s->next_ms = nx;
    return true;
}

uint32_t moy_lockstep_hash(uint32_t h, const uint8_t *p, size_t n) {
    for (size_t i = 0; i < n; i++) {
        h = (h ^ p[i]) * 16777619u;
    }
    return h;
}

bool moy_lockstep_world_due(const moy_match_t *m) {
    const moy_lockstep_t *s = &m->s;
    return m->world_check && s->live && s->frame > 0 && s->frame % MOY_MATCH_CHECK_EVERY == 0
           && s->world_f != s->frame && s->ck_last != s->frame;
}

void moy_match_world_check(moy_match_t *m, bool on) {
    m->world_check = on;
}

void moy_lockstep_world(moy_match_t *m, int32_t frame, uint32_t digest) {
    moy_lockstep_t *s = &m->s;
    if (s->live && frame == s->frame && s->ck_last != frame) {
        s->world_f = frame;
        s->world_d = digest;
    }
}

bool moy_lockstep_told(moy_match_t *m, int32_t ticks, uint32_t digest) {
    moy_lockstep_t *s = &m->s;
    if (!s->live || ticks <= 0 || ticks > s->frame) {
        return false;
    }
    s->told_f = ticks;
    s->told_d = digest;
    return true;
}

void moy_lockstep_tree(moy_match_t *m, int32_t ticks, uint32_t digest) {
    m->s.tree_f = ticks;
    m->s.tree_d = digest;
}

// What a checkpoint at `f` says of the world: 0 nothing.
static uint32_t world_of(const moy_lockstep_t *s, int32_t f) {
    int32_t at = f - MOY_MATCH_TOLD_LAG;
    uint32_t told = s->told_f == at ? s->told_d : 0u;
    if (s->tree_f == at) {
        uint32_t h = moy_lockstep_hash(told ? told : MOY_LOCKSTEP_HASH0, (const uint8_t *)&s->tree_d,
                                       sizeof s->tree_d);
        return h ? h : 1u;
    }
    return told ? told : s->world_f == f ? s->world_d : 0u;
}

// One checkpoint against another: the first disagreement is the match's
// desync, said once.
static void compare(moy_match_t *m, int32_t f, uint32_t in_a, uint32_t w_a, uint32_t in_b,
                    uint32_t w_b) {
    moy_lockstep_t *s = &m->s;
    uint8_t kind = in_a != in_b ? 1 : (w_a != 0 && w_b != 0 && w_a != w_b) ? 2 : 0;
    if (kind == 0) {
        s->checks++;
        return;
    }
    if (s->desync < 0) {
        s->desync = f;
        s->desync_kind = kind;
        say(m, "Moybyte link: OUT OF SYNC at frame %ld (%s differ)", (long)f,
            kind == 1 ? "inputs" : "worlds");
    }
}

static void check_peer(moy_match_t *m) {
    moy_lockstep_t *s = &m->s;
    if (s->peer_ck_f <= s->peer_ck_cmp) {
        return;
    }
    for (int i = 0; i < MOY_MATCH_CHECKS; i++) {
        if (s->ck_f[i] == s->peer_ck_f) {
            compare(m, s->peer_ck_f, s->ck_in[i], s->ck_w[i], s->peer_ck_in, s->peer_ck_w);
            s->peer_ck_cmp = s->peer_ck_f;
            return;
        }
    }
}

static void checkpoint(moy_match_t *m) {
    moy_lockstep_t *s = &m->s;
    int32_t f = s->frame;
    if (f <= 0 || f % MOY_MATCH_CHECK_EVERY != 0 || s->ck_last == f) {
        return;
    }
    unsigned i = (unsigned)(f / MOY_MATCH_CHECK_EVERY) % MOY_MATCH_CHECKS;
    s->ck_f[i] = f;
    s->ck_in[i] = s->hist;
    s->ck_w[i] = world_of(s, f);
    s->ck_last = f;
    check_peer(m);
}

static void fold(moy_lockstep_t *s) {
    uint16_t a = (uint16_t)(s->held[0] | (s->choice[0] << MOY_MATCH_ROW_SHIFT));
    uint16_t c = (uint16_t)(s->held[1] | (s->choice[1] << MOY_MATCH_ROW_SHIFT));
    uint8_t b[8] = {(uint8_t)s->frame, (uint8_t)(s->frame >> 8), (uint8_t)(s->frame >> 16),
                    (uint8_t)(s->frame >> 24), (uint8_t)a, (uint8_t)(a >> 8),
                    (uint8_t)c, (uint8_t)(c >> 8)};
    s->hist = moy_lockstep_hash(s->hist, b, 8);
}

static void put16(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xFF);
    p[1] = (uint8_t)((v >> 8) & 0xFF);
}

static void put32(uint8_t *p, uint32_t v) {
    put16(p, v);
    put16(p + 2, v >> 16);
}

static uint32_t get32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16)
           | ((uint32_t)p[3] << 24);
}

static void emit(moy_match_t *m, int32_t newest) {
    moy_lockstep_t *s = &m->s;
    s->has_sent = true;
    s->last_sent = newest;
    int32_t lo = newest - (s->redundancy - 1);
    int32_t need = s->peer_need;
    if (need >= 0 && need < lo) {
        lo = need;
        if (newest - lo >= MOY_MATCH_MAX_SPAN) {
            lo = newest - MOY_MATCH_MAX_SPAN + 1;
        }
    }
    int32_t n = newest - lo + 1;
    if (n < 1) {
        n = 1;
    }
    uint8_t p[MOY_MATCH_IN_HDR + 2 * MOY_MATCH_MAX_SPAN];
    p[0] = MOY_MATCH_PROTO;
    p[1] = MOY_MATCH_T_INPUT;
    p[2] = s->session;
    put16(p + 3, (uint32_t)newest);
    put16(p + 5, (uint32_t)s->frame);       // ...and what I am waiting for
    // ...and my newest checkpoint (frame 0 is never one: none yet)
    int ck = -1;
    for (int i = 0; i < MOY_MATCH_CHECKS; i++) {
        if (s->ck_last >= 0 && s->ck_f[i] == s->ck_last) {
            ck = i;
        }
    }
    put16(p + 7, ck < 0 ? 0u : (uint32_t)s->ck_last);
    put32(p + 9, ck < 0 ? 0u : s->ck_in[ck]);
    put32(p + 13, ck < 0 ? 0u : s->ck_w[ck]);
    // ...and how early the peer's inputs reach me, for its delay's way down
    float e = s->m_ema < 0.0f ? 0.0f : s->m_ema > 254.0f ? 254.0f : s->m_ema;
    p[17] = s->has_ema ? (uint8_t)e : 255u;
    p[18] = s->last_win;                    // ...and how often I stalled on you
    p[19] = s->step_hz;                     // ...and the rate we step down to
    put16(p + 20, (uint32_t)s->step_from);
    p[22] = (uint8_t)((s->local_paused ? MOY_MATCH_IN_PAUSED : 0u)
                      | (tape_get(s->theirs_f, s->theirs_m, s->frame) < 0 ? MOY_MATCH_IN_WANT : 0u)
                      | MOY_MATCH_IN_STEPS);
    for (int32_t i = 0; i < n; i++) {
        int v = tape_get(s->mine_f, s->mine_m, newest - i);
        put16(p + MOY_MATCH_IN_HDR + 2 * i, v < 0 ? 0u : (uint32_t)v);
    }
    s->packets_out++;
    broadcast(m, p, (size_t)(MOY_MATCH_IN_HDR + 2 * n));
}

void moy_lockstep_pause(moy_match_t *m, bool on) {
    moy_lockstep_t *s = &m->s;
    if (s->local_paused == on) {
        return;
    }
    s->local_paused = on;
    if (!s->live) {
        return;
    }
    if (!on) {
        // Resuming after sitting in the pause menu: re-base the tick clock and
        // stall counter so the pause time is not billed as dropped ticks.
        s->has_next = false;
        s->stall_mark = s->stalls;
    }
    emit(m, s->has_sent ? s->last_sent : s->frame);
}

void moy_lockstep_choose(moy_match_t *m, int index) {
    if (m->s.live && index > 0 && index < (1 << (16 - MOY_MATCH_ROW_SHIFT))) {
        m->s.choose = (uint8_t)index;
    }
}

static void apply(moy_lockstep_t *s, int player, uint16_t mask) {
    s->choice[player] = (uint8_t)(mask >> MOY_MATCH_ROW_SHIFT);
    mask &= (1u << MOY_MATCH_ROW_SHIFT) - 1u;
    s->held[player] = mask;
    s->pressed[player] = (uint16_t)(mask & ~s->prev[player]);
    s->prev[player] = mask;
}

int moy_lockstep_hold(moy_match_t *m) {
    moy_lockstep_t *s = &m->s;
    if (!s->live) {
        return -1;
    }
    if (!s->waiting) {
        s->stall_ticks++;
        s->win_stalls++;
    }
    s->waiting = true;
    s->stalls++;
    if (s->stalls - s->stall_mark > MOY_MATCH_GIVE_UP) {
        s->dead = true;
    }
    return 0;
}

int moy_lockstep_advance(moy_match_t *m, uint16_t held, uint32_t now, bool timed) {
    moy_lockstep_t *s = &m->s;
    if (!s->live) {
        return -1;
    }
    if (s->local_paused) {
        // Paused: do not sample or advance; keep emitting the newest frame
        // with MOY_MATCH_IN_PAUSED set so the peer stalls without give-up.
        emit(m, s->has_sent ? s->last_sent : s->frame);
        s->waiting = true;
        s->stall_mark = s->stalls;
        return 0;
    }
    // A frame's local input is sampled ONCE: a stalled tick retries this call
    // with whatever is held by then, and the first sample may already be on
    // the air, where the peer keeps the first copy it hears. Every frame up
    // to `due` is written before it is emitted, so a raise's skipped frame
    // never goes out as a placeholder a later write contradicts.
    if (s->step_hz != 0 && !s->stepped && s->frame >= s->step_from) {
        take_step(m);
    }
    checkpoint(m);
    int32_t due = s->frame + s->delay;
    for (int32_t f = s->frame + 1; f <= due; f++) {
        if (tape_get(s->mine_f, s->mine_m, f) < 0) {
            // a chosen row is one frame's, where a raise writes two
            tape_put(s->mine_f, s->mine_m, f,
                     (uint16_t)(held | (s->choose << MOY_MATCH_ROW_SHIFT)));
            s->choose = 0;
        }
    }
    emit(m, due);
    int theirs = tape_get(s->theirs_f, s->theirs_m, s->frame);
    if (theirs < 0) {
        if (s->peer_paused) {
            if (timed && (int32_t)(now - s->peer_heard_at) > MOY_MATCH_PEER_TTL_MS) {
                s->peer_paused = false;
            } else {
                s->waiting = true;
                s->stall_mark = s->stalls;
                return 0;
            }
        }
        if (!s->waiting) {
            s->stall_ticks++;
            s->win_stalls++;
        }
        s->waiting = true;
        s->stalls++;
        // A match that cannot move is over: the console shows the End card
        // rather than hold a frozen screen.
        if (s->stalls - s->stall_mark > MOY_MATCH_GIVE_UP) {
            s->dead = true;
        }
        return 0;
    }
    s->stall_mark = s->stalls;
    if (s->frame - s->win_mark >= s->escalate_ticks) {
        // The first window is match formation and changes nothing, nor
        // does the first at a stepped rate. The peer's stalls are what this
        // console's delay buys down, so the peer's report steers it.
        bool settled = s->win_mark >= s->escalate_ticks
                       && !(s->stepped && s->win_mark == s->delay_mark && s->last_win == 255u);
        s->last_win = settled ? (uint8_t)(s->win_stalls > 254u ? 254u : s->win_stalls) : 255u;
        uint32_t pw = s->peer_win;
        if (settled && pw != 255u && pw >= s->escalate_at && s->delay < s->delay_max) {
            s->delay++;
            s->delay_mark = s->frame;
            s->raises++;
            say(m, "Moybyte link: input delay -> %d (%d ms, the peer stalled %d ticks)",
                s->delay, (int)(s->delay * 1000 / s->tick_hz), (int)pw);
        } else if (settled && s->delay > MOY_MATCH_DELAY && pw != 255u
                   && pw * 4u <= s->escalate_at
                   && s->frame - s->delay_mark >= MOY_MATCH_LOWER_HOLD * s->escalate_ticks
                   && s->rep_min != 255u
                   && s->rep_min >= s->tick_ms + MOY_MATCH_LOWER_GUARD_MS) {
            s->delay--;
            s->delay_mark = s->frame;
            s->lowers++;
            say(m, "Moybyte link: input delay -> %d (%d ms, peer margin %d ms)", s->delay,
                (int)(s->delay * 1000 / s->tick_hz), (int)s->rep_min);
        }
        s->win_mark = s->frame;
        s->win_stalls = 0;
        s->rep_min = 255;
    }
    if (timed && s->index == 0 && !s->hold && s->tick_hz > MOY_MATCH_TICK_HZ
            && (s->step_hz == 0 || s->stepped)) {
        step_down(m, now);
    }
    if (timed && s->has_next) {
        unsigned i = (unsigned)s->frame & 63u;
        if (s->arr_f[i] == s->frame) {
            float margin = (float)(int32_t)(now - s->arr_t[i]);
            float e = s->has_ema ? s->m_ema * 0.9f + margin * 0.1f : margin;
            s->m_ema = e;
            s->has_ema = true;
            // The guest's phase at delay one, one-sided: a thin margin pushes
            // it later; a fat one is left alone (pulling it earlier chased the
            // stall cliff). The host is the anchor.
            if (s->delay == 1 && s->index != 0
                    && e < (float)(MOY_MATCH_SLEW_TARGET_MS - MOY_MATCH_SLEW_BAND_MS)) {
                s->next_ms += 1u;
                s->slew_ms++;
            }
        }
    }
    int mine = tape_get(s->mine_f, s->mine_m, s->frame);
    apply(s, s->index, mine < 0 ? 0 : (uint16_t)mine);   // frames before the delay: nobody moved
    apply(s, s->peer, (uint16_t)theirs);
    fold(s);
    s->waiting = false;
    s->frame++;
    s->frame_seed = moy_lockstep_seed_of(s->seed, s->frame);
    return 1;
}

void moy_lockstep_resend(moy_match_t *m) {
    if (m->s.live && (m->s.has_sent || m->s.local_paused)) {
        emit(m, m->s.has_sent ? m->s.last_sent : m->s.frame);
    }
}

int32_t moy_lockstep_expand(const moy_match_t *m, uint32_t f16) {
    // The peer is within delay + redundancy frames of us, so the nearest
    // congruent value is the right one: the counter survives its 16-bit wrap.
    int32_t base = m->s.frame;
    int32_t f = (int32_t)(((uint32_t)base & ~0xFFFFu) | (f16 & 0xFFFFu));
    if (f - base > 32768) {
        f -= 65536;
    } else if (base - f > 32768) {
        f += 65536;
    }
    return f;
}

int moy_match_rt_peek(const uint8_t *p, size_t n, uint8_t *session, bool *want,
                      uint16_t *newest, uint16_t *wait) {
    if (n < MOY_MATCH_IN_HDR || p[0] != MOY_MATCH_PROTO || p[1] != MOY_MATCH_T_INPUT) {
        return 0;
    }
    *session = p[2];
    *newest = (uint16_t)(p[3] | (p[4] << 8));
    *wait = (uint16_t)(p[5] | (p[6] << 8));
    *want = (p[22] & MOY_MATCH_IN_WANT) != 0u;
    return 1;
}

int moy_lockstep_packet(moy_match_t *m, const uint8_t *data, size_t n, uint32_t now,
                        bool timed) {
    moy_lockstep_t *s = &m->s;
    if (!s->live || n < MOY_MATCH_IN_HDR || data[0] != MOY_MATCH_PROTO
            || data[1] != MOY_MATCH_T_INPUT) {
        return 0;
    }
    // A stale packet from the previous match carries its session id.
    if (data[2] != s->session) {
        return 0;
    }
    s->peer_paused = (data[22] & MOY_MATCH_IN_PAUSED) != 0;
    if (timed) {
        s->peer_heard_at = now;
    }
    int32_t newest = moy_lockstep_expand(m, (uint32_t)data[3] | ((uint32_t)data[4] << 8));
    s->peer_need = moy_lockstep_expand(m, (uint32_t)data[5] | ((uint32_t)data[6] << 8));
    s->peer_win = data[18];
    s->peer_steps = (data[22] & MOY_MATCH_IN_STEPS) != 0;
    if (data[19] >= MOY_MATCH_TICK_HZ && data[19] < s->tick_hz && s->index != 0
            && (s->step_hz == 0 || s->stepped)) {
        name_step(m, data[19],
                  moy_lockstep_expand(m, (uint32_t)data[20] | ((uint32_t)data[21] << 8)));
    }
    s->peer_margin = data[17];
    if (data[17] < s->rep_min) {
        s->rep_min = data[17];
    }
    uint32_t ck16 = (uint32_t)data[7] | ((uint32_t)data[8] << 8);
    if (ck16 != 0u) {
        int32_t ck = moy_lockstep_expand(m, ck16);
        if (ck > s->peer_ck_f) {
            s->peer_ck_f = ck;
            s->peer_ck_in = get32(data + 9);
            s->peer_ck_w = get32(data + 13);
            check_peer(m);
        }
    }
    size_t k = (n - (size_t)MOY_MATCH_IN_HDR) / 2u;
    if (k > MOY_MATCH_MAX_SPAN) {
        k = MOY_MATCH_MAX_SPAN;
    }
    for (size_t i = 0; i < k; i++) {
        int32_t f = newest - (int32_t)i;
        if (f >= 0 && tape_get(s->theirs_f, s->theirs_m, f) < 0) {
            const uint8_t *v = data + MOY_MATCH_IN_HDR + 2 * i;
            tape_put(s->theirs_f, s->theirs_m, f, (uint16_t)(v[0] | (v[1] << 8)));
            if (timed) {
                unsigned j = (unsigned)f & 63u;
                s->arr_f[j] = f;
                s->arr_t[j] = now;
            }
        }
    }
    if (newest > s->last_peer_frame) {
        s->last_peer_frame = newest;
    }
    s->packets_in++;
    return 1;
}

uint32_t moy_lockstep_tps(moy_match_t *m, uint32_t now) {
    moy_lockstep_t *s = &m->s;
    int32_t f0 = s->tps_f;
    bool had = s->has_tps;
    uint32_t t0 = s->tps_ms;
    s->tps_f = s->frame;
    s->tps_ms = now;
    s->has_tps = true;
    if (!had) {
        return 0;               // no tick has run yet: matched, not advancing
    }
    int32_t ms = (int32_t)(now - t0);
    if (ms <= 0) {
        return 0;
    }
    return (uint32_t)(((s->frame - f0) * 1000 + ms / 2) / ms);
}

// -- the link ----------------------------------------------------------------------

void moy_match_init(moy_match_t *m, const moy_match_io_t *io, const char *name,
                    const char *board, uint32_t entropy) {
    memset(m, 0, sizeof(*m));
    m->io = io;
    copy_str(m->board, sizeof(m->board), board, board ? strlen(board) : 0);
    if (name == NULL || !*name) {
        name = m->board;
    }
    copy_str(m->name, sizeof(m->name), name, strlen(name));
    copy_str(m->cfg, sizeof(m->cfg), "{}", 2);
    m->ports_budget.credit = MOY_MATCH_PORTS_BURST * 1000u;
    m->rng = entropy ? entropy : 0x6D6F7962u;
    m->frame_max = MOY_MATCH_FRAME;
    tape_clear(m->s.mine_f);
    tape_clear(m->s.theirs_f);
}

void moy_match_set_frame(moy_match_t *m, uint32_t n) {
    m->frame_max = (uint16_t)(n < MOY_MATCH_FRAME ? MOY_MATCH_FRAME
                              : n > MOY_MATCH_FRAME_MAX ? MOY_MATCH_FRAME_MAX : n);
}

void moy_match_start(moy_match_t *m, const uint8_t mac[6]) {
    if (mac != NULL) {
        memcpy(m->mac, mac, 6);
    }
    if (m->active) {
        return;
    }
    m->active = true;
    m->error[0] = 0;
    m->company_known = false;
    m->glance = false;
    m->held_n = 0;
    add_peer(m, MOY_MATCH_BROADCAST);
}

void moy_match_end_why(moy_match_t *m, uint8_t why) {
    m->bye_why = why;
    moy_match_end(m);
    m->bye_why = MOY_MATCH_BYE_LEFT;
}

void moy_match_end(moy_match_t *m) {
    if (m->s.live) {
        moy_lockstep_close(m);
    }
    if (m->state == 2) {
        m->state = m->lobby.role == MOY_LOBBY_HOST ? 3 : (m->cart[0] ? 1 : 0);
    }
}

void moy_match_stop(moy_match_t *m) {
    moy_match_lobby_leave(m, MOY_LEAVE_PLAIN);
    moy_match_end(m);
    moy_match_beam_end(m);
    memset(m->peers, 0, sizeof(m->peers));
    memset(&m->lobby, 0, sizeof(m->lobby));
    m->defer_n = 0;
    // A request the console never synced belongs to the run that stopped
    // the link.
    m->act = MOY_MATCH_ACT_NONE;
    m->act_why[0] = 0;
    m->active = false;
    beam_power(m, m->polled);
}

static moy_match_peer_t *peer_of(moy_match_t *m, const uint8_t mac[6]);

static bool follow_fresh(const moy_match_t *m, uint32_t now) {
    return m->follow_ch != 0 && (int32_t)(now - m->follow_at) <= MOY_MATCH_FOLLOW_HOLD_MS;
}

static bool split_fresh(const moy_match_t *m, uint32_t now) {
    return m->split_ch != 0 && (int32_t)(now - m->split_at) <= MOY_MATCH_SPLIT_HOLD_MS;
}

// THE GATHER's tail of a free console's beacon: "|g<ch>", the pinned channel
// it follows, heard itself; "|x<ch>:<name>", a pinned console on another
// channel than the one the beacon goes out on (the followed one's while it
// glances, else the split's). Its length, 0 with nothing to say.
static int gather_tail(moy_match_t *m, char *out, size_t cap) {
    uint32_t now = m->polled;
    out[0] = 0;
    if (m->pinned || !m->follow_heard || !follow_fresh(m, now)) {
        return 0;
    }
    int n = snprintf(out, cap, "|g%u", (unsigned)m->follow_ch);
    const char *name = NULL;
    unsigned xch = 0;
    if (m->away) {
        moy_match_peer_t *f = peer_of(m, m->follow_mac);
        if (f != NULL && f->name[0]) {
            name = f->name;
            xch = m->follow_ch;
        }
    } else if (split_fresh(m, now)) {
        name = m->split_name;
        xch = m->split_ch;
    }
    if (name != NULL && n > 0 && (size_t)n < cap) {
        n += snprintf(out + n, cap - (size_t)n, "|x%u:%s", xch, name);
    }
    return n < 0 ? 0 : (size_t)n >= cap ? (int)cap - 1 : n;
}

static void beacon(moy_match_t *m) {
    uint8_t p[MOY_MATCH_FRAME];
    p[0] = MOY_MATCH_PROTO;
    p[1] = MOY_MATCH_T_BEACON;
    p[2] = m->state;
    char body[MOY_MATCH_FRAME - 3];
    int ch = m->pinned ? -(int)m->ch
           : m->away ? (m->rest ? m->rest : MOY_MATCH_HOME_CH) : (int)m->ch;
    int hz = m->rate ? m->rate : MOY_MATCH_TICK_HZ;
    int n;
    if (m->state == 3 && m->lobby.role == MOY_LOBBY_HOST) {
        int have = m->lobby.has_guest ? 2 : 1;
        n = snprintf(body, sizeof(body), "%s|%s|%s|%d|%d|%s|%lu|%08lx|%d/2|%lu",
                     m->name, m->board, m->cart, hz, ch,
                     m->lobby.cart_id, (unsigned long)m->lobby.cart_version,
                     (unsigned long)m->lobby.id, have,
                     (unsigned long)m->lobby.cart_size);
    } else {
        n = snprintf(body, sizeof(body), "%s|%s|%s|%d|%d", m->name, m->board, m->cart, hz, ch);
    }
    if (n < 0) {
        n = 0;
    }
    if (n > (int)(MOY_MATCH_FRAME - 3)) {
        n = MOY_MATCH_FRAME - 3;
    }
    char tail[64];
    int t = gather_tail(m, tail, sizeof(tail));
    if (beam_receives(m) && t + 2 < (int)sizeof(tail)) {
        tail[t++] = '|';                // its receive state: a pinned one's sender comes to it
        tail[t++] = 'r';
    }
    if (t > 0 && n + t <= (int)(MOY_MATCH_FRAME - 3)) {
        memcpy(body + n, tail, (size_t)t);
        n += t;
    }
    memcpy(p + 3, body, (size_t)n);
    broadcast(m, p, (size_t)(3 + n));
}

void moy_match_set_rate(moy_match_t *m, int hz, bool hold) {
    m->rate = (uint8_t)(hz == MOY_MATCH_TICK_FAST ? MOY_MATCH_TICK_FAST : MOY_MATCH_TICK_HZ);
    m->hold = hold;
}

void moy_match_set_config(moy_match_t *m, const char *cfg) {
    size_t n = cfg != NULL ? strlen(cfg) : 0;
    // The seed matters more than the tuning: an oversized config is dropped
    // whole and both sides keep their own defaults.
    if (cfg == NULL || n > MOY_MATCH_CFG || moy_json_valid(cfg, n) != MOY_JSON_OK) {
        copy_str(m->cfg, sizeof(m->cfg), "{}", 2);
    } else {
        copy_str(m->cfg, sizeof(m->cfg), cfg, n);
    }
}

void moy_match_announce(moy_match_t *m, const char *cart, int state) {
    copy_str(m->cart, sizeof(m->cart), cart, cart ? strlen(cart) : 0);
    // A live match outranks whatever the caller thinks the state is.
    m->state = m->s.live ? 2 : (m->lobby.role == MOY_LOBBY_HOST ? 3 : (uint8_t)state);
    if (m->active) {
        beacon(m);
    }
}

static moy_match_peer_t *peer_of(moy_match_t *m, const uint8_t mac[6]) {
    for (int i = 0; i < MOY_MATCH_PEERS; i++) {
        if (m->peers[i].used && memcmp(m->peers[i].mac, mac, 6) == 0) {
            return &m->peers[i];
        }
    }
    return NULL;
}

static uint32_t draw_seed(moy_match_t *m) {
    uint32_t x = m->rng;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    m->rng = x;
    return x & 0x3FFFFFFFu;
}

static void ask_act(moy_match_t *m, uint8_t kind, const char *cart, const char *why) {
    m->act = kind;
    memset(m->act_hash, 0, MOY_MATCH_START_HASH);
    copy_str(m->act_cart, sizeof(m->act_cart), cart, cart ? strlen(cart) : 0);
    copy_str(m->act_why, sizeof(m->act_why), why, why ? strlen(why) : 0);
}

// A config is carried only when it is a non-empty JSON object.
static const char *cfg_or_null(const char *cfg) {
    if (cfg == NULL || !*cfg || moy_json_valid(cfg, strlen(cfg)) != MOY_JSON_OK) {
        return NULL;
    }
    const char *p = moy_json_ws(cfg, cfg + strlen(cfg));
    if (*p != '{') {
        return NULL;
    }
    p = moy_json_ws(p + 1, cfg + strlen(cfg));
    return *p == '}' ? NULL : cfg;
}

static void bind_peer(moy_match_t *m, const uint8_t mac[6]) {
    memcpy(m->s.peer_mac, mac, 6);
    m->s.bound = true;
}

// The delay a match opens at, once its rate is set: MOY_MATCH_PAGE_DELAY_MS
// across a page (moy_match.h), else MOY_MATCH_DELAY.
static void open_delay(moy_match_t *m, const uint8_t mac[6]) {
    const moy_match_peer_t *p = peer_of(m, mac);
    if (strcmp(m->board, MOY_MATCH_PAGE_BOARD) != 0
            && (p == NULL || strcmp(p->board, MOY_MATCH_PAGE_BOARD) != 0)) {
        return;
    }
    moy_lockstep_t *s = &m->s;
    int d = (MOY_MATCH_PAGE_DELAY_MS * (int)s->tick_hz + 999) / 1000;
    s->delay = d > s->delay_max ? s->delay_max : d;
}

// The live match's peer (WHO IS HEARD in moy_match.h).
static bool from_partner(const moy_match_t *m, const uint8_t mac[6]) {
    return m->s.live && m->s.bound && memcmp(mac, m->s.peer_mac, 6) == 0;
}

static const char *partner_name(const moy_match_t *m) {
    if (m->lobby.role == MOY_LOBBY_HOST && m->lobby.guest_name[0]) {
        return m->lobby.guest_name;
    }
    if (m->lobby.role == MOY_LOBBY_GUEST && m->lobby.host_name[0]) {
        return m->lobby.host_name;
    }
    if (m->s.bound) {
        for (int i = 0; i < MOY_MATCH_PEERS; i++) {
            if (m->peers[i].used && memcmp(m->peers[i].mac, m->s.peer_mac, 6) == 0
                    && m->peers[i].name[0]) {
                return m->peers[i].name;
            }
        }
    }
    return "Peer";
}

// -- lobby wire helpers (#350, docs/netplay_lobby_2026-12.md §3.3) ----------------

// A guest's JOIN and READY say, in one byte: ready (1), lacking the lobby's
// file (2) and holding it (4, THE LOBBY'S FILE).
#define LOBBY_READY 1u
#define LOBBY_WANT 2u
#define LOBBY_HAS 4u
// START: [proto, 3, session, index, seed (4), destination (6), tick, lobby
// id (4), the lobby's file hash's first START_HASH bytes (0s for none),
// title, 0, tuning].
#define START_TITLE (19u + MOY_MATCH_START_HASH)

static uint8_t lobby_flags(const moy_match_t *m) {
    return (uint8_t)((m->lobby.guest_ready ? LOBBY_READY : 0u)
                     | (m->lobby.file_want ? LOBBY_WANT : 0u)
                     | (m->lobby.file_has ? LOBBY_HAS : 0u));
}

// The host's view of its guest from the byte: ready only once it holds the
// lobby's file, where there is one.
static void guest_flags(moy_match_t *m, uint8_t f) {
    m->lobby.file_want = (f & LOBBY_WANT) != 0;
    m->lobby.file_has = (f & LOBBY_HAS) != 0;
    m->lobby.guest_ready = (f & LOBBY_READY) != 0 && (!m->lobby.file[0] || m->lobby.file_has);
}

static void send_join(moy_match_t *m) {
    if (m->lobby.role != MOY_LOBBY_GUEST || m->lobby.closed) {
        return;
    }
    uint8_t j[14 + 24];
    j[0] = MOY_MATCH_PROTO;
    j[1] = MOY_MATCH_T_JOIN;
    memcpy(j + 2, m->lobby.host_mac, 6);
    put32(j + 8, m->lobby.id);
    j[12] = m->rate ? m->rate : (uint8_t)MOY_MATCH_TICK_HZ;
    j[13] = lobby_flags(m);
    size_t nl = strlen(m->name);
    if (nl > 23) {
        nl = 23;
    }
    memcpy(j + 14, m->name, nl);
    broadcast(m, j, 14u + nl);
}

static void send_roster(moy_match_t *m) {
    if (m->lobby.role != MOY_LOBBY_HOST) {
        return;
    }
    // [.., count, flags, guest mac (6), name length, name, file length,
    // file, file size (4), file hash (FILE_HASH), its module's number (4)]
    uint8_t r[16 + 23 + 1 + MOY_MATCH_FILE + 4 + MOY_MATCH_FILE_HASH + 4];
    _Static_assert(sizeof(r) <= MOY_MATCH_FRAME, "a ROSTER is one frame");
    r[0] = MOY_MATCH_PROTO;
    r[1] = MOY_MATCH_T_LOBBY;
    r[2] = MOY_LOBBY_ROSTER;
    put32(r + 3, m->lobby.id);
    r[7] = m->lobby.has_guest ? 2u : 1u;
    r[8] = (uint8_t)(1u | (m->lobby.has_guest && m->lobby.guest_ready ? 2u : 0u));
    size_t at = 15, nl = 0;
    if (m->lobby.has_guest) {
        memcpy(r + 9, m->lobby.guest_mac, 6);
        nl = strlen(m->lobby.guest_name);
        if (nl > 23) {
            nl = 23;
        }
    } else {
        memset(r + 9, 0, 6);
    }
    r[at++] = (uint8_t)nl;
    memcpy(r + at, m->lobby.guest_name, nl);
    at += nl;
    size_t fl = strlen(m->lobby.file);
    r[at++] = (uint8_t)fl;
    memcpy(r + at, m->lobby.file, fl);
    at += fl;
    put32(r + at, m->lobby.file_size);
    at += 4;
    memcpy(r + at, m->lobby.file_hash, MOY_MATCH_FILE_HASH);
    at += MOY_MATCH_FILE_HASH;
    put32(r + at, m->lobby.file_module);
    at += 4;
    broadcast(m, r, at);
}

static void send_lobby_full(moy_match_t *m, const uint8_t dst[6]) {
    uint8_t f[13];
    f[0] = MOY_MATCH_PROTO;
    f[1] = MOY_MATCH_T_LOBBY;
    f[2] = MOY_LOBBY_FULL;
    put32(f + 3, m->lobby.id);
    memcpy(f + 7, dst, 6);
    broadcast(m, f, sizeof(f));
}

static void send_lobby_ready(moy_match_t *m) {
    if (m->lobby.role != MOY_LOBBY_GUEST || m->lobby.closed) {
        return;
    }
    uint8_t p[14];
    p[0] = MOY_MATCH_PROTO;
    p[1] = MOY_MATCH_T_LOBBY;
    p[2] = MOY_LOBBY_READY;
    put32(p + 3, m->lobby.id);
    memcpy(p + 7, m->lobby.host_mac, 6);
    p[13] = lobby_flags(m);
    broadcast(m, p, sizeof(p));
}

// What leaving the lobby says (moy_match_lobby_leave): a host's CLOSE, a
// guest's LEAVE while its host has not closed, `why` a MOY_LEAVE_*, into
// p[14]; its length, 0 with nothing to say.
static size_t lobby_leave_frame(const moy_match_t *m, uint8_t p[14], uint8_t why) {
    if (m->lobby.role != MOY_LOBBY_HOST
            && (m->lobby.role != MOY_LOBBY_GUEST || m->lobby.closed)) {
        return 0;
    }
    p[0] = MOY_MATCH_PROTO;
    p[1] = MOY_MATCH_T_LOBBY;
    put32(p + 3, m->lobby.id);
    if (m->lobby.role == MOY_LOBBY_HOST) {
        p[2] = MOY_LOBBY_CLOSE;
        return 7;
    }
    p[2] = MOY_LOBBY_LEAVE;
    memcpy(p + 7, m->lobby.host_mac, 6);
    if (why == MOY_LEAVE_PLAIN) {
        return 13;
    }
    p[13] = why;
    return 14;
}

static void send_lobby_leave(moy_match_t *m, uint8_t why) {
    uint8_t p[14];
    size_t n = lobby_leave_frame(m, p, why);
    for (int i = 0; n > 0 && i < MOY_MATCH_BYE_SENDS; i++) {
        broadcast(m, p, n);
    }
}

// `n` bytes of frame `f` to the broadcast address as `copies` records
// {len(2) mac(6) frame} at out[at, cap): the new end, `at` where they do not fit.
static size_t goodbye_put(uint8_t *out, size_t cap, size_t at, const uint8_t *f, size_t n,
                          int copies) {
    for (int i = 0; n > 0 && i < copies && at + 8 + n <= cap; i++) {
        out[at] = (uint8_t)n;
        out[at + 1] = (uint8_t)(n >> 8);
        memcpy(out + at + 2, MOY_MATCH_BROADCAST, 6);
        memcpy(out + at + 8, f, n);
        at += 8 + n;
    }
    return at;
}

size_t moy_match_goodbye(const moy_match_t *m, uint8_t *out, size_t cap) {
    uint8_t f[14];
    size_t at = goodbye_put(out, cap, 0, f, lobby_leave_frame(m, f, MOY_LEAVE_PLAIN), MOY_MATCH_BYE_SENDS);
    return goodbye_put(out, cap, at, f, bye_frame(m, f), MOY_MATCH_BYE_SENDS);
}

static void send_lobby_back(moy_match_t *m, const uint8_t dst[6]) {
    uint8_t p[13 + 24];
    p[0] = MOY_MATCH_PROTO;
    p[1] = MOY_MATCH_T_LOBBY;
    p[2] = MOY_LOBBY_BACK;
    put32(p + 3, m->lobby.id);
    memcpy(p + 7, dst, 6);
    size_t nl = strlen(m->name);
    if (nl > 23) {
        nl = 23;
    }
    memcpy(p + 13, m->name, nl);
    for (int i = 0; i < MOY_MATCH_BYE_SENDS; i++) {
        broadcast(m, p, 13u + nl);
    }
}

int moy_match_lobby_host(moy_match_t *m, const char *title, const char *cart_id,
                         uint32_t version, uint32_t size, uint32_t now) {
    if (!m->active || m->s.live) {
        return 0;
    }
    moy_match_beam_end(m);
    memset(&m->lobby, 0, sizeof(m->lobby));
    m->lobby.role = MOY_LOBBY_HOST;
    m->lobby.id = draw_seed(m) | 1u;
    memcpy(m->lobby.host_mac, m->mac, 6);
    copy_str(m->lobby.host_name, sizeof(m->lobby.host_name), m->name, strlen(m->name));
    copy_str(m->lobby.cart_id, sizeof(m->lobby.cart_id), cart_id,
             cart_id ? strlen(cart_id) : 0);
    m->lobby.cart_version = version;
    m->lobby.cart_size = size;
    m->lobby.heard_at = now;
    copy_str(m->cart, sizeof(m->cart), title, title ? strlen(title) : 0);
    m->state = 3;
    m->start_len = 0;
    beacon(m);
    return 1;
}

int moy_match_lobby_join(moy_match_t *m, const uint8_t host_mac[6], uint32_t lobby_id,
                         const char *title, const char *cart_id, uint32_t version,
                         uint8_t host_ch, uint32_t now) {
    if (!m->active || m->s.live || host_mac == NULL || lobby_id == 0) {
        return 0;
    }
    moy_match_beam_end(m);
    memset(&m->lobby, 0, sizeof(m->lobby));
    m->lobby.role = MOY_LOBBY_GUEST;
    m->lobby.id = lobby_id;
    memcpy(m->lobby.host_mac, host_mac, 6);
    m->lobby.guest_ready = true;
    m->lobby.heard_at = now;
    const moy_match_peer_t *p = peer_of(m, host_mac);
    if (p != NULL && p->name[0]) {
        copy_str(m->lobby.host_name, sizeof(m->lobby.host_name), p->name, strlen(p->name));
    } else {
        copy_str(m->lobby.host_name, sizeof(m->lobby.host_name), "Host", 4);
    }
    m->lobby.host_ch = host_ch ? host_ch : (p != NULL ? p->ch : 0);
    copy_str(m->lobby.guest_name, sizeof(m->lobby.guest_name), m->name, strlen(m->name));
    copy_str(m->lobby.cart_id, sizeof(m->lobby.cart_id), cart_id,
             cart_id ? strlen(cart_id) : 0);
    m->lobby.cart_version = version;
    copy_str(m->cart, sizeof(m->cart), title, title ? strlen(title) : 0);
    m->state = 1;
    add_peer(m, host_mac);
    if (m->lobby.host_ch != 0 && m->io != NULL && m->io->channel != NULL && !m->pinned
            && m->ch != m->lobby.host_ch) {
        int got = m->io->channel(m->io->ctx, m->lobby.host_ch);
        m->pinned = got < 0;
        m->ch = (uint8_t)(got < 0 ? -got : got);
    }
    send_join(m);
    return 1;
}

void moy_match_lobby_ready(moy_match_t *m, bool ready) {
    if (m->lobby.role != MOY_LOBBY_GUEST || m->lobby.closed) {
        return;
    }
    m->lobby.guest_ready = ready;
    if (m->lobby.joined) {
        m->lobby.host_saw_ready = false;
        send_lobby_ready(m);
    } else {
        send_join(m);
    }
}

void moy_match_lobby_file(moy_match_t *m, const char *file, uint32_t size, const uint8_t *hash,
                          uint32_t module) {
    if (m->lobby.role != MOY_LOBBY_HOST) {
        return;
    }
    size_t fl = file != NULL ? strlen(file) : 0u;
    copy_str(m->lobby.file, sizeof(m->lobby.file), file, fl > MOY_MATCH_FILE ? MOY_MATCH_FILE : fl);
    m->lobby.file_size = fl ? size : 0u;
    m->lobby.file_module = fl ? module : 0u;
    memset(m->lobby.file_hash, 0, MOY_MATCH_FILE_HASH);
    if (fl && hash != NULL) {
        memcpy(m->lobby.file_hash, hash, MOY_MATCH_FILE_HASH);
    }
    if (fl && !m->lobby.file_has) {
        m->lobby.guest_ready = false;   // ...until it says it holds this one
    }
    send_roster(m);
}

void moy_match_lobby_has(moy_match_t *m, bool has) {
    if (m->lobby.role != MOY_LOBBY_GUEST || m->lobby.closed) {
        return;
    }
    m->lobby.file_has = has;
    m->lobby.file_want = !has;
    moy_match_lobby_ready(m, m->lobby.guest_ready);
}

int moy_match_lobby_start(moy_match_t *m, uint32_t now, bool has_seed, uint32_t seed) {
    (void)now;
    if (!m->active || m->lobby.role != MOY_LOBBY_HOST || !m->lobby.has_guest
            || !m->lobby.guest_ready || !m->cart[0]) {
        return 0;
    }
    if (!has_seed) {
        seed = draw_seed(m);
    }
    m->session_id = (uint8_t)(m->session_id + 1u);
    if (m->session_id == 0) {
        m->session_id = 1;
    }
    uint8_t *f = m->start_frame;
    f[0] = MOY_MATCH_PROTO;
    f[1] = MOY_MATCH_T_START;
    f[2] = m->session_id;
    f[3] = 1;
    put32(f + 4, seed);
    memcpy(f + 8, m->lobby.guest_mac, 6);
    uint8_t hz = m->rate ? m->rate : (uint8_t)MOY_MATCH_TICK_HZ;
    uint8_t theirs = m->lobby.guest_hz ? m->lobby.guest_hz : (uint8_t)MOY_MATCH_TICK_HZ;
    f[14] = m->hold || hz <= theirs ? hz : theirs;
    put32(f + 15, m->lobby.id);
    memcpy(f + 19, m->lobby.file_hash, MOY_MATCH_START_HASH);
    size_t at = START_TITLE;
    size_t cn = strlen(m->cart);
    if (cn > MOY_MATCH_CART) {
        cn = MOY_MATCH_CART;
    }
    memcpy(f + at, m->cart, cn);
    at += cn;
    f[at++] = 0;
    size_t gn = strlen(m->cfg);
    if (at + gn > MOY_MATCH_FRAME) {
        gn = MOY_MATCH_FRAME - at;
    }
    memcpy(f + at, m->cfg, gn);
    at += gn;
    m->start_len = (uint16_t)at;
    memcpy(m->start_peer, m->lobby.guest_mac, 6);
    m->start_tries = 0;
    broadcast(m, m->start_frame, at);
    // Do not send BYE when restarting an active match: the new START carries
    // the next session id and replaces the running session on both sides.
    moy_lockstep_begin(m, 0, seed, m->session_id, cfg_or_null(m->cfg));
    bind_peer(m, m->lobby.guest_mac);
    m->s.lobby_id = m->lobby.id;
    moy_lockstep_rate(m, f[14]);
    open_delay(m, m->lobby.guest_mac);
    m->s.hold = m->hold;
    m->s.whole = m->lobby.file[0] != 0;
    m->state = 2;
    return 1;
}

void moy_match_lobby_back(moy_match_t *m) {
    if (m->lobby.role == MOY_LOBBY_NONE) {
        return;
    }
    if (m->lobby.role == MOY_LOBBY_HOST && m->lobby.has_guest) {
        send_lobby_back(m, m->lobby.guest_mac);
    } else if (m->lobby.role == MOY_LOBBY_GUEST && !m->lobby.closed) {
        send_lobby_back(m, m->lobby.host_mac);
    }
    if (m->s.live) {
        m->s.bound = false;             // BACK TO LOBBY, not BYE
        moy_lockstep_close(m);
    }
    m->start_len = 0;
    m->lobby.heard_at = m->polled;
    m->lobby.note[0] = 0;
    m->state = m->lobby.role == MOY_LOBBY_HOST ? 3 : 1;
    if (m->lobby.role == MOY_LOBBY_HOST && m->active) {
        send_roster(m);
        beacon(m);
    }
}

void moy_match_lobby_leave(moy_match_t *m, uint8_t why) {
    send_lobby_leave(m, why);
    if (m->s.live) {
        moy_match_end(m);
    }
    memset(&m->lobby, 0, sizeof(m->lobby));
    m->start_len = 0;
    if (m->state == 3 || m->state == 2) {
        m->state = m->cart[0] ? 1 : 0;
    }
}

static void end_match_card(moy_match_t *m, const char *why) {
    say(m, "Moybyte link: %s", why);
    m->s.bound = false;                 // the peer left or fell silent: no BYE to say
    moy_match_end(m);
    m->start_len = 0;
    if (m->lobby.role == MOY_LOBBY_HOST) {
        m->lobby.has_guest = false;
        m->lobby.guest_ready = false;
        memset(m->lobby.guest_mac, 0, 6);
        m->lobby.guest_name[0] = 0;
    } else if (m->lobby.role == MOY_LOBBY_GUEST) {
        m->lobby.closed = true;
        m->lobby.joined = false;
    }
    ask_act(m, MOY_MATCH_ACT_END, m->cart, why);
}

static void chase_start(moy_match_t *m) {
    moy_lockstep_t *s = &m->s;
    if (!s->live || s->index != 0 || m->start_len == 0) {
        return;                         // only the host chases
    }
    if (s->packets_in) {
        m->start_len = 0;               // answered: stop chasing, keep the match
        return;
    }
    m->start_tries++;
    if (m->start_tries > MOY_MATCH_START_TRIES) {
        char why[48];
        snprintf(why, sizeof(why), "%s didn't answer", partner_name(m));
        say(m, "Moybyte link: %s", why);
        m->s.bound = false;
        moy_lockstep_close(m);
        m->start_len = 0;
        if (m->lobby.role == MOY_LOBBY_HOST) {
            m->lobby.has_guest = false;
            m->lobby.guest_ready = false;
            memset(m->lobby.guest_mac, 0, 6);
            m->lobby.guest_name[0] = 0;
            copy_str(m->lobby.note, sizeof(m->lobby.note), why, strlen(why));
            m->state = 3;
            ask_act(m, MOY_MATCH_ACT_LOBBY, m->cart, why);
        } else {
            m->state = m->cart[0] ? 1 : 0;
            ask_act(m, MOY_MATCH_ACT_END, m->cart, why);
        }
        return;
    }
    broadcast(m, m->start_frame, m->start_len);
}

static void lobby_tick(moy_match_t *m, uint32_t now) {
    if (m->s.live) {
        if (m->s.local_paused) {
            moy_lockstep_resend(m);
        }
        if (m->s.dead) {
            char why[48];
            snprintf(why, sizeof(why), "Lost %s", partner_name(m));
            end_match_card(m, why);
            return;
        }
        chase_start(m);
        return;
    }
    if (m->lobby.role == MOY_LOBBY_HOST) {
        if (m->lobby.has_guest && (int32_t)(now - m->lobby.heard_at) > MOY_MATCH_LOBBY_HOLD_MS) {
            snprintf(m->lobby.note, sizeof(m->lobby.note), "Lost %s",
                     m->lobby.guest_name[0] ? m->lobby.guest_name : "guest");
            m->lobby.has_guest = false;
            m->lobby.guest_ready = false;
            memset(m->lobby.guest_mac, 0, 6);
            m->lobby.guest_name[0] = 0;
        }
        send_roster(m);
        return;
    }
    if (m->lobby.role == MOY_LOBBY_GUEST && !m->lobby.closed) {
        if ((int32_t)(now - m->lobby.heard_at) > MOY_MATCH_LOBBY_HOLD_MS) {
            snprintf(m->lobby.note, sizeof(m->lobby.note), "Lost %s",
                     m->lobby.host_name[0] ? m->lobby.host_name : "host");
            m->lobby.closed = true;
            m->lobby.joined = false;
            return;
        }
        if (!m->lobby.joined) {
            send_join(m);
        } else if (m->lobby.guest_ready && !m->lobby.host_saw_ready) {
            send_lobby_ready(m);
        }
    }
}

static uint32_t parse_u32(const char **bp, const char *e) {
    const char *b = *bp;
    uint32_t v = 0;
    while (b < e && *b >= '0' && *b <= '9') {
        v = v * 10u + (uint32_t)(*b++ - '0');
    }
    *bp = b;
    return v;
}

static uint32_t parse_hex32(const char **bp, const char *e) {
    const char *b = *bp;
    uint32_t v = 0;
    while (b < e) {
        char c = *b;
        uint32_t d;
        if (c >= '0' && c <= '9') {
            d = (uint32_t)(c - '0');
        } else if (c >= 'a' && c <= 'f') {
            d = (uint32_t)(c - 'a' + 10);
        } else if (c >= 'A' && c <= 'F') {
            d = (uint32_t)(c - 'A' + 10);
        } else {
            break;
        }
        v = (v << 4) | d;
        b++;
    }
    *bp = b;
    return v;
}

static void follow(moy_match_t *m, const uint8_t mac[6], unsigned ch, bool heard,
                   uint32_t now) {
    memcpy(m->follow_mac, mac, 6);
    m->follow_ch = (uint8_t)ch;
    m->follow_at = now;
    m->follow_heard = heard;
}

static void note_split(moy_match_t *m, const char *name, unsigned ch, uint32_t now) {
    copy_str(m->split_name, sizeof(m->split_name), name, strlen(name));
    m->split_ch = (uint8_t)ch;
    m->split_at = now;
}

static void split_from_followed(moy_match_t *m, uint32_t now) {
    const moy_match_peer_t *f = peer_of(m, m->follow_mac);
    if (f != NULL && f->name[0]) {
        note_split(m, f->name, m->follow_ch, now);
    }
}

// THE CHANNEL and THE GATHER (moy_match.h) from peer `p`'s beacon: a pinned
// peer is followed, unless this console follows another channel, when the
// lower channel wins and the other is the split;
// a free peer that follows a pinned channel it heard (`g`) is followed there
// by a free console that follows none fresh, or a higher one; and a pinned
// console another names (`xch`, `xname`) on another channel than this one's
// group is the split.
static void gather(moy_match_t *m, const moy_match_peer_t *p, unsigned g, unsigned xch,
                   const char *xname, uint32_t now) {
    bool fresh = follow_fresh(m, now);
    bool same = m->follow_ch != 0 && memcmp(m->follow_mac, p->mac, 6) == 0;
    if (p->pinned) {
        if (m->pinned && m->ch != 0 && p->ch != m->ch) {
            note_split(m, p->name, p->ch, now);     // a frame heard a channel away
        } else if (!m->pinned && fresh && !same && p->ch != m->follow_ch) {
            if (p->ch < m->follow_ch) {
                if (m->follow_heard) {
                    split_from_followed(m, now);
                }
                follow(m, p->mac, p->ch, true, now);
            } else {
                note_split(m, p->name, p->ch, now);
            }
        } else {
            follow(m, p->mac, p->ch, true, now);
        }
    } else if (same) {
        if (g == 0 || g != m->follow_ch) {
            m->follow_ch = 0;           // its station let go, or it follows none: it rests where it says
        }
    } else if (g != 0 && !m->pinned && (!fresh || g < m->follow_ch)) {
        if (fresh && m->follow_heard) {
            split_from_followed(m, now);
        }
        follow(m, p->mac, g, false, now);
    }
    if (xch != 0 && xname[0]) {
        unsigned ours = m->pinned ? m->ch : follow_fresh(m, now) ? m->follow_ch : 0;
        if (ours != 0 && xch != ours) {
            note_split(m, xname, xch, now);
        }
    }
}

static void on_beacon(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg, size_t n,
                      uint32_t now, bool has_rssi, int8_t rssi) {
    if (memcmp(mac, m->mac, 6) == 0 || n < 3) {
        return;
    }
    moy_match_peer_t *p = peer_of(m, mac);
    bool back = p == NULL || (int32_t)(now - p->seen) > MOY_MATCH_PEER_TTL_MS;
    if (p == NULL) {
        // A new peer takes a free row, or the one heard from longest ago.
        int at = -1;
        for (int i = 0; i < MOY_MATCH_PEERS; i++) {
            if (!m->peers[i].used) {
                at = i;
                break;
            }
            if (at < 0 || (int32_t)(m->peers[at].seen - m->peers[i].seen) > 0) {
                at = i;
            }
        }
        p = &m->peers[at];
        memset(p, 0, sizeof(*p));
        p->used = true;
        memcpy(p->mac, mac, 6);
        // Registered with the radio too: ESP-NOW delivers a unicast only
        // from a registered peer.
        add_peer(m, mac);
    }
    p->proto = msg[0];
    if (has_rssi) {
        if (!p->has_rssi) {
            p->rssi = rssi;
            p->has_rssi = true;
        } else {
            p->rssi = (int8_t)(((int)p->rssi * 3 + (int)rssi) / 4);
        }
    }
    // "name|board|cart|hz|ch[|cart_id|version|lobby_id|have/want|size]"
    const char *b = (const char *)msg + 3;
    const char *e = (const char *)msg + n;
    char *dst[3] = {p->name, p->board, p->cart};
    size_t cap[3] = {sizeof(p->name), sizeof(p->board), sizeof(p->cart)};
    for (int k = 0; k < 3; k++) {
        const char *bar = b;
        while (bar < e && *bar != '|') {
            bar++;
        }
        copy_str(dst[k], cap[k], b, (size_t)(bar - b));
        b = bar < e ? bar + 1 : e;
    }
    int hz = 0;
    while (b < e && *b >= '0' && *b <= '9' && hz < 1000) {
        hz = hz * 10 + (*b++ - '0');
    }
    p->hz = (uint8_t)(hz == MOY_MATCH_TICK_FAST ? MOY_MATCH_TICK_FAST : MOY_MATCH_TICK_HZ);
    b = b < e && *b == '|' ? b + 1 : e;
    bool neg = b < e && *b == '-';
    b += neg ? 1 : 0;
    int ch = 0;
    while (b < e && *b >= '0' && *b <= '9' && ch < 100) {
        ch = ch * 10 + (*b++ - '0');
    }
    p->ch = (uint8_t)(ch <= 14 ? ch : 0);
    p->pinned = neg && p->ch != 0;
    p->state = msg[2];
    p->seen = now;
    m->company_at = now;
    m->company_known = true;
    for (int i = 0; i < MOY_MATCH_PORTS; i++) {
        moy_match_port_t *q = &m->ports[i];
        if (q->has_anchor && q->anchor_one && memcmp(q->anchor_mac, mac, 6) == 0) {
            q->has_anchor = false;      // it was a console all along (THE GATHER)
        }
    }
    // A free console on its cart arriving where this pinned one rests may be
    // probing (THE CHANNEL, moy_match.h): it stays one tick, and follows only
    // a pinned peer it hears in it, so this console's beacon goes now rather
    // than at its own tick, which can fall outside that tick or be lost. One
    // with a port open answers any free console so, which may be glancing
    // (THE GATHER), and so does one whose beam listens, as the sender of an
    // offer probing for it may be (BEAMING A FILE).
    if (back && m->pinned && !p->pinned && !m->s.live
            && ((m->cart[0] && strcmp(p->cart, m->cart) == 0) || moy_match_ports_open(m) > 0
                || beam_listens(m))) {
        beacon(m);
    }
    if (p->proto == MOY_MATCH_PROTO && p->state == 3 && b < e && *b == '|') {
        b++;
        const char *bar = b;
        while (bar < e && *bar != '|') {
            bar++;
        }
        copy_str(p->cart_id, sizeof(p->cart_id), b, (size_t)(bar - b));
        b = bar < e ? bar + 1 : e;
        p->cart_version = parse_u32(&b, e);
        b = b < e && *b == '|' ? b + 1 : e;
        p->lobby_id = parse_hex32(&b, e);
        b = b < e && *b == '|' ? b + 1 : e;
        uint32_t have = parse_u32(&b, e);
        uint32_t want = 2;
        if (b < e && *b == '/') {
            b++;
            want = parse_u32(&b, e);
        }
        p->have = (uint8_t)(have > 255 ? 255 : have);
        p->want = (uint8_t)(want > 255 ? 255 : want);
        b = b < e && *b == '|' ? b + 1 : e;
        p->cart_size = parse_u32(&b, e);
    } else {
        p->cart_id[0] = 0;
        p->cart_version = 0;
        p->lobby_id = 0;
        p->cart_size = 0;
        p->have = 0;
        p->want = 0;
    }
    unsigned g = 0, xch = 0;
    char xname[sizeof(p->name)] = "";
    p->receiving = false;
    while (b < e && *b == '|') {
        b++;
        char tag = b < e ? *b++ : 0;
        if (tag == 'r') {
            p->receiving = true;
        } else if (tag == 'g') {
            g = parse_u32(&b, e);
        } else if (tag == 'x') {
            xch = parse_u32(&b, e);
            if (b < e && *b == ':') {
                const char *bar = ++b;
                while (bar < e && *bar != '|') {
                    bar++;
                }
                copy_str(xname, sizeof(xname), b, (size_t)(bar - b));
                b = bar;
            }
        } else {
            while (b < e && *b != '|') {
                b++;
            }
        }
    }
    gather(m, p, g <= 14 ? g : 0, xch <= 14 ? xch : 0, xname, now);
    // Keep lobby liveness fresh from partner beacons.
    if (m->lobby.role == MOY_LOBBY_GUEST && !m->lobby.closed
            && memcmp(mac, m->lobby.host_mac, 6) == 0) {
        if (p->state == 3 && p->lobby_id == m->lobby.id) {
            m->lobby.heard_at = now;
            if (p->ch != 0) {
                m->lobby.host_ch = p->ch;
            }
            if (p->name[0]) {
                copy_str(m->lobby.host_name, sizeof(m->lobby.host_name), p->name,
                         strlen(p->name));
            }
        }
    } else if (m->lobby.role == MOY_LOBBY_HOST && m->lobby.has_guest
               && memcmp(mac, m->lobby.guest_mac, 6) == 0) {
        m->lobby.heard_at = now;
    }
}

static bool for_us(const moy_match_t *m, const uint8_t *msg, size_t n, size_t at) {
    return n >= at + 6u && memcmp(msg + at, m->mac, 6) == 0;
}

static void on_start(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg, size_t n,
                     uint32_t now) {
    if (n < START_TITLE || m->lobby.role != MOY_LOBBY_GUEST || m->lobby.closed
            || memcmp(mac, m->lobby.host_mac, 6) != 0) {
        return;
    }
    uint32_t lid = get32(msg + 15);
    if (lid != m->lobby.id) {
        return;
    }
    uint8_t session = msg[2];
    bool restart = m->s.live;
    if (restart && session == m->s.session) {
        return;                         // duplicate START resend for the running session
    }
    int index = msg[3];
    uint32_t seed = get32(msg + 4);
    int hz = msg[14];
    const char *body = (const char *)msg + START_TITLE;
    size_t bn = n - START_TITLE;
    size_t cut = 0;
    while (cut < bn && body[cut] != 0) {
        cut++;
    }
    char cart[MOY_MATCH_CART + 1];
    copy_str(cart, sizeof(cart), body, cut);
    if (!cart[0]) {
        return;
    }
    char cfg[MOY_MATCH_CFG + 1] = "";
    if (cut < bn) {
        copy_str(cfg, sizeof(cfg), body + cut + 1, bn - cut - 1u);
    }
    add_peer(m, mac);
    // The session is built before the cart opens, so the run finds it.
    if (moy_lockstep_begin(m, index, seed, session, cfg_or_null(cfg)) != 0) {
        return;
    }
    bind_peer(m, mac);
    m->s.lobby_id = lid;
    moy_lockstep_rate(m, hz);
    open_delay(m, mac);
    m->lobby.joined = true;
    m->lobby.heard_at = now;
    copy_str(m->cart, sizeof(m->cart), cart, strlen(cart));
    m->state = 2;
    char why[48] = "";
    if (restart) {
        snprintf(why, sizeof(why), "%s restarted the match", partner_name(m));
    }
    ask_act(m, MOY_MATCH_ACT_LAUNCH, cart, why);
    memcpy(m->act_hash, msg + 19, MOY_MATCH_START_HASH);
}

static void on_join(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg, size_t n,
                    uint32_t now) {
    if (n < 14 || m->lobby.role != MOY_LOBBY_HOST) {
        return;
    }
    uint32_t lid = get32(msg + 8);
    if (lid != m->lobby.id) {
        return;
    }
    if (m->s.live) {
        // Already started with this guest and it still asks: resend START.
        if (m->s.index == 0 && m->start_len != 0 && memcmp(mac, m->start_peer, 6) == 0) {
            broadcast(m, m->start_frame, m->start_len);
        } else {
            send_lobby_full(m, mac);
        }
        return;
    }
    if (m->lobby.has_guest && memcmp(m->lobby.guest_mac, mac, 6) != 0) {
        send_lobby_full(m, mac);
        return;
    }
    memcpy(m->lobby.guest_mac, mac, 6);
    m->lobby.has_guest = true;
    m->lobby.guest_hz = msg[12] == MOY_MATCH_TICK_FAST ? MOY_MATCH_TICK_FAST : MOY_MATCH_TICK_HZ;
    guest_flags(m, msg[13]);
    if (n > 14) {
        copy_str(m->lobby.guest_name, sizeof(m->lobby.guest_name), (const char *)msg + 14,
                 n - 14u);
    } else {
        const moy_match_peer_t *p = peer_of(m, mac);
        const char *nm = p != NULL && p->name[0] ? p->name : "Guest";
        copy_str(m->lobby.guest_name, sizeof(m->lobby.guest_name), nm, strlen(nm));
    }
    m->lobby.heard_at = now;
    m->lobby.note[0] = 0;
    add_peer(m, mac);
    send_roster(m);
}

// The lobby's file as a ROSTER names it (send_roster's layout); a ROSTER
// short of it names none.
static void roster_file(moy_match_t *m, const uint8_t *msg, size_t n) {
    size_t at = 16u + (n > 15 ? msg[15] : 0u);
    size_t fl = at < n ? msg[at] : 0u;
    if (at >= n || at + 1u + fl + 4u + MOY_MATCH_FILE_HASH > n || fl > MOY_MATCH_FILE) {
        m->lobby.file[0] = 0;
        m->lobby.file_size = 0;
        m->lobby.file_module = 0;
        memset(m->lobby.file_hash, 0, MOY_MATCH_FILE_HASH);
        return;
    }
    at++;
    copy_str(m->lobby.file, sizeof(m->lobby.file), (const char *)msg + at, fl);
    at += fl;
    m->lobby.file_size = get32(msg + at);
    memcpy(m->lobby.file_hash, msg + at + 4, MOY_MATCH_FILE_HASH);
    at += 4u + MOY_MATCH_FILE_HASH;
    m->lobby.file_module = at + 4u <= n ? get32(msg + at) : 0u;
}

static void on_lobby(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg, size_t n,
                     uint32_t now) {
    if (n < 7 || m->lobby.role == MOY_LOBBY_NONE) {
        return;
    }
    uint8_t sub = msg[2];
    uint32_t lid = get32(msg + 3);
    if (lid != m->lobby.id) {
        return;
    }
    switch (sub) {
        case MOY_LOBBY_ROSTER:
            if (m->lobby.role != MOY_LOBBY_GUEST || m->lobby.closed
                    || memcmp(mac, m->lobby.host_mac, 6) != 0 || n < 15) {
                return;
            }
            m->lobby.heard_at = now;
            roster_file(m, msg, n);
            if (msg[7] >= 2 && memcmp(msg + 9, m->mac, 6) == 0) {
                m->lobby.joined = true;
                m->lobby.has_guest = true;
                memcpy(m->lobby.guest_mac, m->mac, 6);
                m->lobby.host_saw_ready = (msg[8] & 2u) != 0;
                size_t nl = n > 15 ? msg[15] : 0u;
                if (nl > 0 && 16u + nl <= n) {
                    copy_str(m->lobby.guest_name, sizeof(m->lobby.guest_name),
                             (const char *)msg + 16, nl);
                }
            } else if (msg[7] < 2 && m->lobby.joined && !m->s.live) {
                m->lobby.joined = false;
                m->lobby.has_guest = false;
            }
            return;
        case MOY_LOBBY_FULL:
            if (m->lobby.role != MOY_LOBBY_GUEST || memcmp(mac, m->lobby.host_mac, 6) != 0
                    || !for_us(m, msg, n, 7)) {
                return;
            }
            m->lobby.full = true;
            m->lobby.closed = true;
            m->lobby.joined = false;
            copy_str(m->lobby.note, sizeof(m->lobby.note), "Lobby is full", 13);
            return;
        case MOY_LOBBY_READY:
            if (m->lobby.role != MOY_LOBBY_HOST || !for_us(m, msg, n, 7) || n < 14
                    || !m->lobby.has_guest || memcmp(mac, m->lobby.guest_mac, 6) != 0) {
                return;
            }
            guest_flags(m, msg[13]);
            m->lobby.heard_at = now;
            send_roster(m);
            return;
        case MOY_LOBBY_LEAVE: {
            // A guest reads the module's number in the first ROSTER it hears,
            // which may be before its JOIN is heard here.
            bool module = n >= 14 && msg[13] == MOY_LEAVE_MODULE;
            bool guest = m->lobby.has_guest && memcmp(mac, m->lobby.guest_mac, 6) == 0;
            if (m->lobby.role != MOY_LOBBY_HOST || !for_us(m, msg, n, 7)
                    || (!guest && (m->lobby.has_guest || !module))) {
                return;
            }
            if (module) {
                snprintf(m->lobby.note, sizeof(m->lobby.note),
                         "Both consoles need the same version of %s", m->cart);
            } else {
                snprintf(m->lobby.note, sizeof(m->lobby.note), "%s left",
                         m->lobby.guest_name[0] ? m->lobby.guest_name : "Guest");
            }
            m->lobby.has_guest = false;
            m->lobby.guest_ready = false;
            memset(m->lobby.guest_mac, 0, 6);
            m->lobby.guest_name[0] = 0;
            send_roster(m);
            beacon(m);
            return;
        }
        case MOY_LOBBY_CLOSE:
            if (m->lobby.role != MOY_LOBBY_GUEST || memcmp(mac, m->lobby.host_mac, 6) != 0) {
                return;
            }
            snprintf(m->lobby.note, sizeof(m->lobby.note), "%s closed the lobby",
                     m->lobby.host_name[0] ? m->lobby.host_name : "Host");
            m->lobby.closed = true;
            m->lobby.joined = false;
            if (m->s.live) {
                end_match_card(m, m->lobby.note);
            }
            return;
        case MOY_LOBBY_BACK: {
            if (!for_us(m, msg, n, 7)) {
                return;
            }
            bool ok = (m->lobby.role == MOY_LOBBY_HOST && m->lobby.has_guest
                       && memcmp(mac, m->lobby.guest_mac, 6) == 0)
                      || (m->lobby.role == MOY_LOBBY_GUEST && !m->lobby.closed
                          && memcmp(mac, m->lobby.host_mac, 6) == 0);
            if (!ok) {
                return;
            }
            m->lobby.heard_at = now;
            if (m->s.live) {
                char why[48];
                snprintf(why, sizeof(why), "%s returned to lobby", partner_name(m));
                m->s.bound = false;
                moy_lockstep_close(m);
                m->start_len = 0;
                m->state = m->lobby.role == MOY_LOBBY_HOST ? 3 : 1;
                copy_str(m->lobby.note, sizeof(m->lobby.note), why, strlen(why));
                ask_act(m, MOY_MATCH_ACT_LOBBY, m->cart, why);
                if (m->lobby.role == MOY_LOBBY_HOST) {
                    send_roster(m);
                    beacon(m);
                }
            }
            return;
        }
        default:
            return;
    }
}

static moy_match_port_t *port_of(moy_match_t *m, uint16_t port) {
    for (int i = 0; port != 0 && i < MOY_MATCH_PORTS; i++) {
        if (m->ports[i].port == port) {
            return &m->ports[i];
        }
    }
    return NULL;
}

// A T_PORT frame: queued on its port where the port is open and hears the
// sender (WHO IS HEARD), and the port marked as heard at `now` (THE CHANNEL).
static void on_port(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg, size_t n,
                    uint32_t now) {
    if (n < MOY_MATCH_PORT_HDR || n - MOY_MATCH_PORT_HDR > MOY_MATCH_MSG_MAX) {
        return;
    }
    moy_match_port_t *q = port_of(m, (uint16_t)(msg[2] | (msg[3] << 8)));
    if (q == NULL || (q->from == MOY_MATCH_FROM_MATCH && !from_partner(m, mac))) {
        return;
    }
    q->heard = now;
    q->has_heard = true;
    m->company_at = now;
    m->company_known = true;
    const moy_match_peer_t *sender = peer_of(m, mac);
    if (sender == NULL || (int32_t)(now - sender->seen) > MOY_MATCH_PEER_TTL_MS) {
        // No console beacons from there (THE GATHER): a Zero button, or a
        // console whose first beacon is still to come, which takes it back.
        bool other = q->has_anchor && memcmp(q->anchor_mac, mac, 6) != 0
                     && (int32_t)(now - q->anchored) <= MOY_MATCH_PORT_HOLD_MS;
        q->anchor_one = !other && (!q->has_anchor || q->anchor_one
                                   || (int32_t)(now - q->anchored) > MOY_MATCH_PORT_HOLD_MS);
        memcpy(q->anchor_mac, mac, 6);
        q->anchored = now;
        q->has_anchor = true;
    }
    if (q->n >= MOY_MATCH_PORT_DEPTH) {
        q->drops++;
        return;
    }
    unsigned at = (q->head + q->n) % MOY_MATCH_PORT_DEPTH;
    memcpy(q->mac[at], mac, 6);
    q->len[at] = (uint8_t)(n - MOY_MATCH_PORT_HDR);
    memcpy(q->data[at], msg + MOY_MATCH_PORT_HDR, n - MOY_MATCH_PORT_HDR);
    q->n++;
}

void moy_match_dispatch_rssi(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg,
                             size_t n, uint32_t now, bool has_rssi, int8_t rssi) {
    if (n < 2) {
        return;
    }
    if (m->follow_ch != 0 && memcmp(mac, m->follow_mac, 6) == 0) {
        m->follow_at = now;             // any frame of a pinned peer says it is still there
    }
    if (msg[0] >= MOY_MATCH_PROTO_OLD && msg[0] < MOY_MATCH_PROTO
            && msg[1] == MOY_MATCH_T_BEACON && n <= MOY_MATCH_FRAME) {
        on_beacon(m, mac, msg, n, now, has_rssi, rssi);
        return;
    }
    if ((msg[0] == MOY_MATCH_PORT_PROTO || msg[0] == MOY_MATCH_PROTO)
            && msg[1] == MOY_MATCH_T_PORT && n <= MOY_MATCH_FRAME) {
        on_port(m, mac, msg, n, now);   // THE PORT WIRE (moy_match.h)
        return;
    }
    if (msg[0] != MOY_MATCH_PROTO
            || (n > MOY_MATCH_FRAME && msg[1] != MOY_MATCH_T_BEAM)) {
        return;                         // only a beam's chunk is longer than a frame
    }
    switch (msg[1]) {
        case MOY_MATCH_T_INPUT:
            if (from_partner(m, mac)) {
                moy_lockstep_packet(m, msg, n, now, true);
            }
            return;
        case MOY_MATCH_T_BEACON:
            on_beacon(m, mac, msg, n, now, has_rssi, rssi);
            return;
        case MOY_MATCH_T_BEAM:
            on_beam(m, mac, msg, n, now);
            return;
        case MOY_MATCH_T_LOBBY:
            on_lobby(m, mac, msg, n, now);
            return;
        case MOY_MATCH_T_START:
            // 8 header bytes, then the destination.
            if (for_us(m, msg, n, 8)) {
                on_start(m, mac, msg, n, now);
            }
            return;
        case MOY_MATCH_T_BYE: {
            moy_match_peer_t *p = peer_of(m, mac);
            if (p != NULL) {
                p->used = false;
            }
            // A BYE names its session (a sender older than that sends none).
            if (from_partner(m, mac) && (n < 3 || msg[2] == m->s.session)) {
                char why[48];
                uint8_t bye = n > 3 ? msg[3] : MOY_MATCH_BYE_LEFT;
                snprintf(why, sizeof(why),
                         bye == MOY_MATCH_BYE_NO_START  ? "%s couldn't start the game"
                         : bye == MOY_MATCH_BYE_STOPPED ? "%s's game stopped"
                                                        : "%s left the game",
                         partner_name(m));
                end_match_card(m, why);
            }
            return;
        }
        case MOY_MATCH_T_JOIN:
            if (for_us(m, msg, n, 2)) {
                on_join(m, mac, msg, n, now);
            }
            return;
        default:
            return;
    }
}

void moy_match_dispatch(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg,
                        size_t n, uint32_t now) {
    moy_match_dispatch_rssi(m, mac, msg, n, now, false, 0);
}

static void recover(moy_match_t *m) {
    m->recovers++;
    if (m->io != NULL && m->io->recover != NULL && m->io->recover(m->io->ctx) != 0) {
        say(m, "Moybyte espnow recover failed");
        m->active = false;
    }
}

int moy_match_drain_input(moy_match_t *m, uint32_t now, int budget) {
    if (!m->active || m->io == NULL || m->io->recv == NULL) {
        return 0;
    }
    int n = 0;
    uint8_t mac[6], *buf = m->frame;
    for (int i = 0; i < budget; i++) {
        int len = m->io->recv(m->io->ctx, mac, buf, sizeof(m->frame));
        if (len == -1) {
            break;
        }
        if (len < 0) {
            copy_str(m->error, sizeof(m->error), "recv failed", 11);
            say(m, "Moybyte espnow recv: %d", len);
            recover(m);
            break;
        }
        n++;
        m->rx++;
        if (len >= 2 && buf[0] == MOY_MATCH_PROTO && buf[1] == MOY_MATCH_T_INPUT) {
            if (from_partner(m, mac)) {
                moy_lockstep_packet(m, buf, (size_t)len, now, true);
            }
        } else if (len > MOY_MATCH_FRAME) {
            m->drops++;                 // a beam's chunk: no beam runs beside a match
        } else if (m->defer_n < MOY_MATCH_DEFER) {
            memcpy(m->defer_mac[m->defer_n], mac, 6);
            memcpy(m->defer[m->defer_n], buf, (size_t)len);
            m->defer_len[m->defer_n] = (uint8_t)len;
            m->defer_n++;
        } else {
            m->drops++;
        }
    }
    return n;
}

static void expire(moy_match_t *m, uint32_t now) {
    for (int i = 0; i < MOY_MATCH_PEERS; i++) {
        if (m->peers[i].used && (int32_t)(now - m->peers[i].seen) > MOY_MATCH_PEER_TTL_MS) {
            m->peers[i].used = false;
        }
    }
}

static const uint8_t PROBE[] = {6, 11, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13};
// THE GATHER's glance list: every channel, the common ones first. The free
// consoles resting together share it out by their MACs' order, so two sweep
// it in half the time.
static const uint8_t GLANCE[] = {6, 11, 1, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13};

static uint8_t glance_next(moy_match_t *m, uint8_t rest, uint32_t now) {
    unsigned rank = 0, n = 1;
    for (int i = 0; i < MOY_MATCH_PEERS; i++) {
        const moy_match_peer_t *p = &m->peers[i];
        if (p->used && !p->pinned && (int32_t)(now - p->seen) <= MOY_MATCH_PEER_TTL_MS) {
            n++;
            rank += memcmp(p->mac, m->mac, 6) < 0;
        }
    }
    for (unsigned tries = 0; tries < sizeof(GLANCE); tries++) {
        unsigned j = m->probe_at % sizeof(GLANCE);
        m->probe_at = (uint8_t)((j + 1u) % sizeof(GLANCE));
        if (j % n == rank % n && GLANCE[j] != rest) {
            return GLANCE[j];
        }
    }
    return GLANCE[0] != rest ? GLANCE[0] : GLANCE[1];
}

// The channel of the pinned peer heard last whose beacon says its beam
// listens, 0 for none: the one receiver that cannot come to an offer.
static int receiver_pinned(const moy_match_t *m, uint32_t now) {
    const moy_match_peer_t *best = NULL;
    for (int i = 0; i < MOY_MATCH_PEERS; i++) {
        const moy_match_peer_t *p = &m->peers[i];
        if (p->used && p->pinned && p->receiving && p->ch != 0
                && (int32_t)(now - p->seen) <= MOY_MATCH_PEER_TTL_MS
                && (best == NULL || (int32_t)(p->seen - best->seen) > 0)) {
            best = p;
        }
    }
    return best != NULL ? best->ch : 0;
}

static bool nearby_scans(const moy_match_t *m) {
    return m->state == 1 && m->lobby.role == MOY_LOBBY_NONE && !m->s.live;
}

static void set_channel(moy_match_t *m, int want) {
    int got = m->io->channel(m->io->ctx, want);
    m->pinned = got < 0;
    m->ch = (uint8_t)(got < 0 ? -got : got);
}

// The beacon tick's channel (MOY_MATCH_HOME_CH): read where the radio is;
// a free station follows its joined lobby's host, else goes where its bound
// beam's peer rests, else where a pinned peer was heard in the last
// FOLLOW_HOLD_MS, else stays where a beam's peer was last heard, else home,
// else probes the other channels. A hosting console probes as a free one
// does until a guest has joined, so it finds a guest pinned elsewhere (a page
// a Zero serves sits on its router's channel), then holds its channel; a
// live match never tunes. While Nearby is open (state 1,
// no lobby) or a beam listens, probe at BEAM_PROBE_MS (150 ms). A console
// whose only company is consoles on its ports glances instead (THE GATHER),
// and a glance ends where it began.
static void tune(moy_match_t *m, uint32_t now) {
    bool back = m->glance;
    m->tuned_at = now;
    m->away = false;
    m->glance = false;
    if (m->io == NULL || m->io->channel == NULL) {
        return;
    }
    if (back) {
        // Back where it rests: what it held goes there, and a pinned channel
        // the glance found is said there before the tick that goes to it.
        if (m->rest != 0 && m->rest != m->ch && !m->pinned) {
            set_channel(m, m->rest);
        }
        for (uint8_t i = 0; i < m->held_n; i++) {
            broadcast(m, m->held[i], m->held_len[i]);
        }
        m->held_n = 0;
        if (!m->s.live && follow_fresh(m, now) && m->follow_heard && m->follow_ch != m->ch) {
            beacon(m);
        }
        return;
    }
    if (m->s.live) {
        return;
    }
    if (m->ch != 0 && beam_hears(m, now)) {
        int rests = beam_rests(m, now);
        if (rests == 0 || rests == m->ch) {
            return;
        }
    }
    int c = m->io->channel(m->io->ctx, 0);
    m->pinned = c < 0;
    m->ch = (uint8_t)(c < 0 ? -c : c);
    if (m->pinned || c == 0) {
        return;
    }
    int want = 0;
    // `held`: company that keeps this console where it is; `talks`: a port
    // heard a frame, which holds it only from a sender beaconing no console.
    bool held = m->lobby.role == MOY_LOBBY_HOST && m->lobby.has_guest;
    bool talks = false;
    if (m->lobby.role == MOY_LOBBY_GUEST && !m->lobby.closed) {
        held = true;
        if (m->lobby.host_ch != 0) {
            want = m->lobby.host_ch;
        }
    }
    for (int i = 0; i < MOY_MATCH_PEERS; i++) {
        const moy_match_peer_t *p = &m->peers[i];
        if (!p->used || (int32_t)(now - p->seen) > MOY_MATCH_PEER_TTL_MS) {
            continue;
        }
        if (m->lobby.role == MOY_LOBBY_NONE && p->state == 3 && m->cart[0]
                && strcmp(p->cart, m->cart) == 0) {
            held = true;
        }
    }
    bool gathers = false;
    for (int i = 0; i < MOY_MATCH_PORTS; i++) {
        const moy_match_port_t *q = &m->ports[i];
        gathers = gathers || (q->port != 0 && !q->closed);
        if (q->port != 0 && q->has_heard
                && (int32_t)(now - q->heard) <= MOY_MATCH_PORT_HOLD_MS) {
            talks = true;
            if (q->has_anchor && (int32_t)(now - q->anchored) <= MOY_MATCH_PORT_HOLD_MS) {
                held = true;
            }
        }
    }
    held = held || beam_holds_channel(m);
    bool kin = held || talks;
    bool glances = talks && !held && gathers && (int32_t)(now - m->glance_due) >= 0;
    int follows = 0;
    if (want == 0 && beam_holds_channel(m)) {
        want = beam_rests(m, now);      // its peer's, before a pinned console it only follows
        want = want != 0 ? want : beam_hears(m, now) ? m->ch : 0;
    }
    if (want == 0 && follow_fresh(m, now)) {
        want = follows = m->follow_ch;
    }
    if (want == 0) {
        want = beam_rests(m, now);
    }
    if (want == 0 && (beam_hears(m, now) || beam_keeps(m, now))) {
        want = m->ch;
    }
    if (beam_offers(m) && !held) {
        // An offer goes where a pinned receiver listens, which cannot come
        // to it; with none heard, a sender following a pinned console
        // still probes, so it hears one on another channel than that one.
        int r = receiver_pinned(m, now);
        if (r != 0) {
            want = r;
            follows = 0;
        } else if (want != 0 && want == follows && ++m->probe >= MOY_MATCH_PROBE_EVERY) {
            m->probe = 0;
            m->away = true;
            m->rest = (uint8_t)want;
            want = PROBE[m->probe_at % sizeof(PROBE)];
            m->probe_at = (uint8_t)((m->probe_at + 1u) % sizeof(PROBE));
        }
    }
    if (beam_listens(m) && !held && want != 0 && want == follows) {
        // A receive state its person watches walks while it follows a pinned
        // console too: an offer pinned to another channel cannot come to it.
        m->probe = (uint8_t)((m->probe + 1u) % MOY_MATCH_BEAM_PROBE_HOME);
        if (m->probe != 0) {
            m->away = true;
            m->rest = (uint8_t)want;
            uint8_t to = GLANCE[m->probe_at % sizeof(GLANCE)];
            m->probe_at = (uint8_t)((m->probe_at + 1u) % sizeof(GLANCE));
            want = to;
        }
    }
    if (want == 0) {
        want = MOY_MATCH_HOME_CH;
        bool go = false;
        if (!kin && (beam_listens(m) || nearby_scans(m))) {
            m->probe = (uint8_t)((m->probe + 1u) % MOY_MATCH_BEAM_PROBE_HOME);
            go = m->probe != 0;
        } else if (!kin && ++m->probe >= MOY_MATCH_PROBE_EVERY) {
            m->probe = 0;
            go = true;
        }
        if (go) {
            m->away = true;
            m->rest = (uint8_t)want;
            want = PROBE[m->probe_at % sizeof(PROBE)];
            m->probe_at = (uint8_t)((m->probe_at + 1u) % sizeof(PROBE));
        }
    } else if (!m->away && want == follows && want != m->ch && m->ch == m->rest) {
        // Leaving the channel it rested on for the one a pinned console is
        // on: the free consoles there hear where it goes (THE GATHER).
        beacon(m);
    }
    if (!m->away && glances && (want == MOY_MATCH_HOME_CH || want == follows)) {
        m->rest = (uint8_t)want;
        uint8_t to = glance_next(m, (uint8_t)want, now);
        uint32_t jitter = (now ^ ((uint32_t)m->mac[5] << 8 | m->mac[4])) * 2654435761u;
        m->glance_due = now + MOY_MATCH_GLANCE_EVERY_MS + (jitter >> 16) % MOY_MATCH_BEACON_MS;
        beacon(m);                      // the tick's own, where it rests
        m->away = m->glance = true;
        set_channel(m, to);
        beacon(m);
        return;
    }
    if (!m->away) {
        m->rest = (uint8_t)want;
    }
    if (want != m->ch) {
        set_channel(m, want);
    }
}

int moy_match_poll(moy_match_t *m, uint32_t now) {
    if (!m->active) {
        return 0;
    }
    int n = 0;
    m->polled = now;
    for (uint8_t i = 0; i < m->defer_n; i++) {
        moy_match_dispatch(m, m->defer_mac[i], m->defer[i], m->defer_len[i], now);
    }
    m->defer_n = 0;
    if (m->io != NULL && m->io->recv != NULL) {
        uint8_t mac[6], *buf = m->frame;
        int most = beam_takes(m) ? MOY_MATCH_BEAM_DRAIN : MOY_MATCH_DRAIN_MAX;
        for (int i = 0; i < most; i++) {
            int len = m->io->recv(m->io->ctx, mac, buf, sizeof(m->frame));
            if (len == -1) {
                break;
            }
            if (len < 0) {
                // The documented failure is a desynced ring, and its cure an
                // active cycle -- not a retry, which fails forever.
                copy_str(m->error, sizeof(m->error), "recv failed", 11);
                say(m, "Moybyte espnow recv: %d", len);
                recover(m);
                break;
            }
            int8_t rssi = 0;
            bool has_rssi = m->io->last_rssi != NULL && m->io->last_rssi(m->io->ctx, &rssi);
            n++;
            m->rx++;
            moy_match_dispatch_rssi(m, mac, buf, (size_t)len, now, has_rssi, rssi);
        }
    }
    beam_tick(m, now);
    if (!m->company_known) {
        m->company_known = true;
        m->company_at = now;
    }
    bool fast_scan = beam_listens(m) || nearby_scans(m);
    if (m->glance) {
        if ((uint32_t)(now - m->tuned_at) >= MOY_MATCH_GLANCE_MS) {
            tune(m, now);
        }
    } else if (fast_scan && (uint32_t)(now - m->tuned_at) >= MOY_MATCH_BEAM_PROBE_MS) {
        tune(m, now);
    }
    int32_t since = (int32_t)(now - m->beacon_at);
    if (since >= MOY_MATCH_BEACON_MS || since < 0) {
        m->beacon_at = now;
        if (!fast_scan) {
            tune(m, now);
        }
        if (!m->glance) {
            beacon(m);                  // a glance said its own
        }
        expire(m, now);
        lobby_tick(m, now);
    }
    beam_power(m, now);
    return n;
}

int moy_match_port_open(moy_match_t *m, uint16_t port, int from) {
    if (port == 0 || (from != MOY_MATCH_FROM_ANY && from != MOY_MATCH_FROM_MATCH)) {
        return MOY_MATCH_PORT_BAD;
    }
    if (port_of(m, port) != NULL) {
        return MOY_MATCH_PORT_BUSY;
    }
    for (int i = 0; i < MOY_MATCH_PORTS; i++) {
        moy_match_port_t *q = &m->ports[i];
        if (q->port == 0) {
            q->port = port;
            q->from = (uint8_t)from;
            q->n = q->head = 0;
            q->drops = q->sent = q->refused = 0;
            q->budget.credit = MOY_MATCH_PORT_BURST * 1000u;
            q->budget.has_at = false;
            q->has_heard = false;
            q->has_anchor = false;
            q->closed = false;
            m->company_known = false;
            return 0;
        }
    }
    return MOY_MATCH_PORT_FULL;
}

int moy_match_port_close(moy_match_t *m, uint16_t port) {
    moy_match_port_t *q = port_of(m, port);
    if (q == NULL) {
        return MOY_MATCH_PORT_ABSENT;
    }
    q->port = 0;
    q->n = 0;
    return 0;
}

// `b` refilled to `now` at `rate` frames/s, held to `burst` frames: whether
// it holds a whole frame.
static bool budget_has(moy_match_budget_t *b, uint32_t now, uint32_t rate, uint32_t burst) {
    uint32_t cap = burst * 1000u;
    int32_t dt = (int32_t)(now - b->at);
    if (b->has_at && dt > 0) {
        uint64_t c = (uint64_t)b->credit + (uint64_t)dt * rate;
        b->credit = c > cap ? cap : (uint32_t)c;
    }
    if (!b->has_at || dt > 0) {
        b->at = now;
        b->has_at = true;
    }
    if (b->credit > cap) {
        b->credit = cap;
    }
    return b->credit >= 1000u;
}

int moy_match_port_send(moy_match_t *m, uint16_t port, const uint8_t *body, size_t n,
                        uint32_t now) {
    if (port == 0 || n > MOY_MATCH_MSG_MAX) {
        return MOY_MATCH_PORT_BAD;
    }
    moy_match_port_t *q = port_of(m, port);
    if (q == NULL) {
        return MOY_MATCH_PORT_ABSENT;
    }
    if (!m->active) {
        return MOY_MATCH_PORT_DOWN;
    }
    bool live = m->s.live;
    bool mine = budget_has(&q->budget, now, MOY_MATCH_PORT_RATE, MOY_MATCH_PORT_BURST);
    bool all = budget_has(&m->ports_budget, now,
                          live ? MOY_MATCH_LIVE_RATE : MOY_MATCH_PORTS_RATE,
                          live ? MOY_MATCH_LIVE_BURST : MOY_MATCH_PORTS_BURST);
    if (!mine || !all) {
        q->refused++;
        return MOY_MATCH_PORT_AGAIN;
    }
    uint8_t p[MOY_MATCH_PORT_HDR + MOY_MATCH_MSG_MAX];
    p[0] = MOY_MATCH_PORT_PROTO;
    p[1] = MOY_MATCH_T_PORT;
    p[2] = (uint8_t)(port & 0xFF);
    p[3] = (uint8_t)(port >> 8);
    if (n) {
        memcpy(p + MOY_MATCH_PORT_HDR, body, n);
    }
    if (!send_own(m, p, MOY_MATCH_PORT_HDR + n)) {
        return MOY_MATCH_PORT_DOWN;
    }
    q->budget.credit -= 1000u;
    m->ports_budget.credit -= 1000u;
    q->sent++;
    return 0;
}

int moy_match_port_take(moy_match_t *m, uint16_t port, uint8_t mac[6], uint8_t *out,
                        size_t cap) {
    moy_match_port_t *q = port_of(m, port);
    if (q == NULL) {
        return MOY_MATCH_PORT_ABSENT;
    }
    if (q->n == 0) {
        return -1;
    }
    unsigned at = q->head;
    size_t n = q->len[at];
    if (n > cap) {
        return MOY_MATCH_PORT_FULL;
    }
    memcpy(mac, q->mac[at], 6);
    memcpy(out, q->data[at], n);
    q->head = (uint8_t)((at + 1u) % MOY_MATCH_PORT_DEPTH);
    q->n--;
    return (int)n;
}

int32_t moy_match_port_drops(const moy_match_t *m, uint16_t port) {
    const moy_match_port_t *q = port_of((moy_match_t *)m, port);
    return q == NULL ? -1 : (int32_t)q->drops;
}

int32_t moy_match_port_sent(const moy_match_t *m, uint16_t port) {
    const moy_match_port_t *q = port_of((moy_match_t *)m, port);
    return q == NULL ? -1 : (int32_t)q->sent;
}

int32_t moy_match_port_refused(const moy_match_t *m, uint16_t port) {
    const moy_match_port_t *q = port_of((moy_match_t *)m, port);
    return q == NULL ? -1 : (int32_t)q->refused;
}

int moy_match_port_waiting(const moy_match_t *m, uint16_t port) {
    const moy_match_port_t *q = port_of((moy_match_t *)m, port);
    return q == NULL ? -1 : q->n;
}

int moy_match_channel_note(moy_match_t *m, uint32_t now, char *name, size_t cap, int *ch) {
    if (name != NULL && cap > 0) {
        name[0] = 0;
    }
    if (!m->active) {
        return 0;
    }
    if (split_fresh(m, now)) {
        if (name != NULL) {
            copy_str(name, cap, m->split_name, strlen(m->split_name));
        }
        *ch = m->split_ch;
        return 1;
    }
    if (m->pinned && m->ch != 0 && m->company_known && !m->s.live
            && (moy_match_ports_open(m) > 0 || m->cart[0])
            && (int32_t)(now - m->company_at) >= MOY_MATCH_ALONE_MS) {
        *ch = m->ch;
        return 2;
    }
    return 0;
}

int moy_match_port_gather(moy_match_t *m, uint16_t port, bool on) {
    moy_match_port_t *q = port_of(m, port);
    if (q == NULL) {
        return MOY_MATCH_PORT_ABSENT;
    }
    q->closed = !on;
    return 0;
}

int moy_match_ports_open(const moy_match_t *m) {
    int n = 0;
    for (int i = 0; i < MOY_MATCH_PORTS; i++) {
        n += m->ports[i].port != 0;
    }
    return n;
}

int moy_match_action_why(moy_match_t *m, char *cart, size_t cap, char *why, size_t wcap) {
    int a = m->act;
    if (a != MOY_MATCH_ACT_NONE) {
        if (cart != NULL && cap) {
            copy_str(cart, cap, m->act_cart, strlen(m->act_cart));
        }
        if (why != NULL && wcap) {
            copy_str(why, wcap, m->act_why, strlen(m->act_why));
        }
    }
    m->act = MOY_MATCH_ACT_NONE;
    m->act_why[0] = 0;
    return a;
}

int moy_match_action_file(moy_match_t *m, char *cart, size_t cap, char *why, size_t wcap,
                          uint8_t *hash) {
    if (hash != NULL) {
        memcpy(hash, m->act_hash, MOY_MATCH_START_HASH);
    }
    memset(m->act_hash, 0, MOY_MATCH_START_HASH);
    return moy_match_action_why(m, cart, cap, why, wcap);
}

int moy_match_action(moy_match_t *m, char *cart, size_t cap) {
    return moy_match_action_why(m, cart, cap, NULL, 0);
}

int moy_match_peer_count(const moy_match_t *m, uint32_t now) {
    (void)now;
    int n = 0;
    for (int i = 0; i < MOY_MATCH_PEERS; i++) {
        n += m->peers[i].used;
    }
    return n;
}

const moy_match_peer_t *moy_match_peer_at(const moy_match_t *m, int i) {
    int k = 0;
    for (int j = 0; j < MOY_MATCH_PEERS; j++) {
        if (m->peers[j].used) {
            if (k == i) {
                return &m->peers[j];
            }
            k++;
        }
    }
    return NULL;
}

size_t moy_match_size(void) {
    return sizeof(moy_match_t);
}

size_t moy_match_offset_s(void) {
    return offsetof(moy_match_t, s);
}

// -- beaming a file (moy_match.h, BEAMING A FILE) ----------------------------------

#define CHUNK MOY_MATCH_BEAM_CHUNK
#define RING MOY_MATCH_BEAM_RING

// The beam's session over the reliable lane's stream (moy_radio.h, A
// STREAM), which holds the window, the acks, the resend and the pace.
typedef struct moy_beam {
    uint8_t role, state, why, what;
    bool bound, has_sent, has_ring, has_sum, summing, looked;
    bool only;                          // `peer` is the one console it deals with
    uint8_t peer[6];                    // the offer's sender, else the bound receiver
    uint32_t id, hash, sum;
    uint32_t began, heard, sent_at, tended;
    uint32_t out0, in0;                 // send: chunks said, and held by the peer, at power_at
    char title[MOY_MATCH_CART + 1];
    char name[24];                      // the peer's console name
    // The bytes: an offer's size and chunk until the ring (the stream's,
    // RING bytes) is made and the stream begins on it.
    moy_radio_stream_t s;
    uint8_t frame[MOY_MATCH_FRAME_MAX]; // send: the DATA frame being said
    uint8_t ring[];                     // MOY_MATCH_BEAM_RING bytes once it has one
} moy_beam_t;

// The chunk a console's link carries whole: its largest frame's, at least a
// frame's and at most BEAM_CHUNK_MAX.
static uint32_t own_chunk(const moy_match_t *m) {
    uint32_t c = m->frame_max > MOY_MATCH_BEAM_HDR ? (uint32_t)(m->frame_max - MOY_MATCH_BEAM_HDR) : 0u;
    return c < CHUNK ? CHUNK : c > MOY_MATCH_BEAM_CHUNK_MAX ? MOY_MATCH_BEAM_CHUNK_MAX : c;
}

static size_t beam_head(uint8_t *p, uint32_t id, uint8_t kind, const uint8_t to[6]) {
    p[0] = MOY_MATCH_PROTO;
    p[1] = MOY_MATCH_T_BEAM;
    p[2] = kind;
    put32(p + 3, id);
    if (to == NULL) {
        return 7;
    }
    memcpy(p + 7, to, 6);
    return 13;
}

static bool beam_say_id(moy_match_t *m, uint32_t id, uint8_t kind, const uint8_t to[6],
                        const uint8_t *tail, size_t n) {
    uint8_t p[MOY_MATCH_FRAME];
    size_t at = beam_head(p, id, kind, to);
    if (n) {
        memcpy(p + at, tail, n);
    }
    return broadcast(m, p, at + n);
}

static bool beam_say(moy_match_t *m, const moy_beam_t *b, uint8_t kind, const uint8_t to[6],
                     const uint8_t *tail, size_t n) {
    return beam_say_id(m, b->id, kind, to, tail, n);
}

// A NO with its why, said as often as a DONE: neither is answered, and one
// frame is lost often enough.
static void beam_no(moy_match_t *m, const moy_beam_t *b, const uint8_t to[6], uint8_t why) {
    for (int k = 0; k < MOY_MATCH_BEAM_DONES; k++) {
        beam_say(m, b, MOY_MATCH_BEAM_NO, to, &why, 1);
    }
}

// The NO just said to the beam's peer, kept to be said again (moy_match.h).
static void beam_keep_no(moy_match_t *m, const moy_beam_t *b, uint8_t why) {
    m->kept = 3;
    m->kept_why = why;
    m->kept_id = b->id;
    m->kept_at = m->kept_said = m->polled;
    memcpy(m->kept_peer, b->peer, 6);
}

static bool beam_keeps(const moy_match_t *m, uint32_t now) {
    return m->kept != 0 && (int32_t)(now - m->kept_at) < MOY_MATCH_BEAM_KEEP_MS;
}

static void beam_fail(moy_match_t *m, moy_beam_t *b, uint8_t why, bool tell) {
    if (tell && (b->bound || b->state == MOY_BEAM_OFFERED)) {
        beam_no(m, b, b->peer, why);
        beam_keep_no(m, b, why);
    }
    b->state = MOY_BEAM_FAILED;
    b->why = why;
}

static bool beam_busy(const moy_beam_t *b) {
    return b->state != MOY_BEAM_NONE && b->state != MOY_BEAM_DONE
           && b->state != MOY_BEAM_FAILED;
}

static bool beam_holds_channel(const moy_match_t *m) {
    const moy_beam_t *b = m->beam;
    return b != NULL && (b->state == MOY_BEAM_OFFERED || b->state == MOY_BEAM_MOVING);
}

// The channel the beam's peer -- the one bound or offering, else the one a
// kept verdict is for -- last said it rests on (its beacon's), 0 unknown: a
// frame is heard a channel away at times, and an answer goes where its
// reader is.
static int beam_rests(moy_match_t *m, uint32_t now) {
    const uint8_t *mac = beam_holds_channel(m) ? m->beam->peer
                         : beam_keeps(m, now) ? m->kept_peer : NULL;
    const moy_match_peer_t *p = mac != NULL ? peer_of(m, mac) : NULL;
    if (p == NULL || (int32_t)(now - p->seen) > MOY_MATCH_PEER_TTL_MS) {
        return 0;
    }
    return p->ch;
}

static bool beam_listens(const moy_match_t *m) {
    return m->beam != NULL && m->beam->state == MOY_BEAM_LISTENING;
}

// The receive state, listening or holding the offer its person is asked
// about: what its beacon says ("|r"), so the sender stays while it asks.
static bool beam_receives(const moy_match_t *m) {
    return beam_listens(m) || (m->beam != NULL && m->beam->state == MOY_BEAM_OFFERED);
}

// A sender's offer on the air, nobody bound yet.
static bool beam_offers(const moy_match_t *m) {
    return m->beam != NULL && m->beam->role == MOY_BEAM_SEND
           && m->beam->state == MOY_BEAM_OFFERING;
}

// A bound receiver: its poll drains a window's chunks, not DRAIN_MAX frames.
static bool beam_takes(const moy_match_t *m) {
    return m->beam != NULL && m->beam->role == MOY_BEAM_RECEIVE
           && m->beam->state == MOY_BEAM_MOVING;
}

// The beam's peer was heard on this channel within BEAM_HERE_MS.
static bool beam_hears(const moy_match_t *m, uint32_t now) {
    return beam_holds_channel(m) && (int32_t)(now - m->beam->heard) < MOY_MATCH_BEAM_HERE_MS;
}

// -- the power (moy_match.h, THE POWER IS FOUND)

// Something got through at this power.
static void beam_through(moy_match_t *m, uint32_t now) {
    m->power_at = now;
}

// Nothing did: after `ms` of it, the other power.
static void beam_unheard(moy_match_t *m, uint32_t now, int32_t ms) {
    if ((int32_t)(now - m->power_at) >= ms) {
        m->power_other = !m->power_other;
        m->power_at = now;
        if (m->beam != NULL) {
            m->beam->s.has_acked = false;   // a receiver's ack goes at once at the new one
        }
    }
}

// A beam opened, or bound: the power it starts at.
static void beam_power_start(moy_match_t *m, uint32_t now) {
    m->power_other = false;
    m->power_at = now;
}

// The one place the station's power follows the beam's state.
static void beam_power(moy_match_t *m, uint32_t now) {
    bool beams = m->active && !m->s.live
                 && ((m->beam != NULL && beam_busy(m->beam)) || beam_keeps(m, now));
    bool quiet = beams && m->power_other == m->pinned;  // free: starts low; joined: at full
    if ((quiet || m->quiet) && m->io != NULL && m->io->quiet != NULL) {
        m->io->quiet(m->io->ctx, quiet);
    }
    m->quiet = quiet;
}

static moy_beam_t *beam_new(moy_match_t *m, uint8_t role, bool ring, uint32_t now) {
    moy_match_beam_end(m);
    moy_beam_t *b = moy_kalloc(sizeof(moy_beam_t) + (ring ? RING : 0u), MOY_LIFE_KEPT,
                               MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (b != NULL) {
        b->role = role;
        b->has_ring = ring;
        b->began = b->tended = now;
        m->beam = b;
        beam_power_start(m, now);
    }
    return b;
}

static uint32_t beam_ram(const moy_beam_t *b) {
    return (uint32_t)sizeof(moy_beam_t) + (b->has_ring ? RING : 0u);
}

// -- the receiver ---------------------------------------------------------------

// The receiver's ack (the stream's NEED): the lowest chunk it lacks, the top
// of what it holds, the end of its room, which of the window's chunks from
// the lowest it lacks and the chunk it takes.
static void beam_need(moy_match_t *m, moy_beam_t *b, uint32_t now) {
    uint8_t t[MOY_RADIO_ACK_LEN];
    size_t n = moy_radio_stream_ack(&b->s, t, now);
    beam_say(m, b, MOY_MATCH_BEAM_NEED, b->peer, t, n);
}

static void beam_done(moy_match_t *m, const moy_beam_t *b) {
    uint8_t ok = b->state == MOY_BEAM_DONE;
    beam_say(m, b, MOY_MATCH_BEAM_DONE, b->peer, &ok, 1);
}

// Every chunk in, every byte taken and the sender's hash heard: the verdict,
// said BEAM_DONES times and kept for a SUM that comes after.
static void beam_verdict(moy_match_t *m, moy_beam_t *b, uint32_t now) {
    if (b->state != MOY_BEAM_MOVING || !moy_radio_stream_whole(&b->s)
            || b->s.bytes < b->s.size || !b->has_sum) {
        return;
    }
    if (b->hash == b->sum) {
        b->state = MOY_BEAM_DONE;
    } else {
        b->state = MOY_BEAM_FAILED;
        b->why = MOY_BEAM_WHY_DAMAGED;
    }
    m->kept = b->state == MOY_BEAM_DONE ? 1 : 2;
    m->kept_id = b->id;
    m->kept_at = now;
    memcpy(m->kept_peer, b->peer, 6);
    for (int k = 0; k < MOY_MATCH_BEAM_DONES; k++) {
        beam_done(m, b);
    }
}

// An OFFER heard while listening: held, and its sender's name and title
// read from "name|board|title".
static void beam_heard_offer(moy_beam_t *b, const uint8_t mac[6], const uint8_t *msg,
                             size_t n, uint32_t now) {
    if (n < 14) {
        return;
    }
    uint32_t id = get32(msg + 3), size = get32(msg + 7);
    uint8_t what = msg[11];
    uint32_t chunk = (uint32_t)msg[12] | ((uint32_t)msg[13] << 8);
    if (b->state == MOY_BEAM_OFFERED || b->state == MOY_BEAM_MOVING) {
        if (id == b->id && memcmp(mac, b->peer, 6) == 0) {  // bound: its NEED is unheard yet
            b->heard = now;
        }
        return;
    }
    bool to_one = (what & MOY_BEAM_TO_ONE) != 0;
    what = (uint8_t)(what & ~MOY_BEAM_TO_ONE);
    if (b->state != MOY_BEAM_LISTENING || to_one != b->only
            || (b->only && memcmp(mac, b->peer, 6) != 0)
            || size == 0 || size > MOY_MATCH_BEAM_MAX
            || (what != MOY_BEAM_CART && what != MOY_BEAM_FILE)
            || chunk < CHUNK || chunk > MOY_MATCH_BEAM_CHUNK_MAX) {
        return;
    }
    const char *s = (const char *)msg + 14, *e = (const char *)msg + n;
    const char *bar = s;
    while (bar < e && *bar != '|') {
        bar++;
    }
    copy_str(b->name, sizeof(b->name), s, (size_t)(bar - s));
    s = bar < e ? bar + 1 : e;
    bar = s;
    while (bar < e && *bar != '|') {
        bar++;
    }
    s = bar < e ? bar + 1 : e;
    copy_str(b->title, sizeof(b->title), s, (size_t)(e - s));
    memcpy(b->peer, mac, 6);
    b->id = id;
    b->s.size = size;
    b->s.chunk = chunk;                 // the sender's; the accept takes the smaller
    b->what = what;
    b->heard = now;
    b->state = MOY_BEAM_OFFERED;
}

static void beam_heard_data(moy_match_t *m, moy_beam_t *b, const uint8_t *msg, size_t n,
                            uint32_t now) {
    if (b->state == MOY_BEAM_DONE || b->state == MOY_BEAM_FAILED) {
        if (b->why == 0 || b->why == MOY_BEAM_WHY_DAMAGED) {
            beam_done(m, b);
        }
        return;
    }
    if (b->state != MOY_BEAM_MOVING || n < MOY_MATCH_BEAM_HDR) {
        return;
    }
    int got = moy_radio_stream_heard(&b->s, msg + 13, n - 13);
    if (got < 0) {
        return;
    }
    b->heard = now;
    beam_through(m, now);               // chunks come only while the acks are heard
    if (got > 0) {
        beam_need(m, b, now);           // all in: the sender's SUM is asked for at once
    }
}

uint32_t moy_match_beam_held(const moy_match_t *m) {
    const moy_beam_t *b = m->beam;
    if (b == NULL || b->role != MOY_BEAM_RECEIVE || b->state != MOY_BEAM_MOVING) {
        return 0;
    }
    return moy_radio_stream_held(&b->s);
}

size_t moy_match_beam_take(moy_match_t *m, uint8_t *out, size_t n, uint32_t now) {
    moy_beam_t *b = m->beam;
    uint32_t held = moy_match_beam_held(m);
    if (n > held) {
        n = held;
    }
    if (n == 0) {
        return 0;
    }
    n = moy_radio_stream_take(&b->s, out, (uint32_t)n);
    b->hash = moy_lockstep_hash(b->hash, out, n);
    beam_verdict(m, b, now);
    if (b->state == MOY_BEAM_MOVING && moy_radio_stream_ack_due(&b->s, now)) {
        beam_need(m, b, now);           // a quarter of the ring's room taken: offered at once
    }
    return n;
}

// -- the sender ----------------------------------------------------------------

static void beam_send_chunks(moy_match_t *m, moy_beam_t *b, uint32_t now);

uint32_t moy_match_beam_room(const moy_match_t *m) {
    const moy_beam_t *b = m->beam;
    if (b == NULL || b->role != MOY_BEAM_SEND
            || (b->state != MOY_BEAM_OFFERING && b->state != MOY_BEAM_MOVING)) {
        return 0;
    }
    return moy_radio_stream_room(&b->s);
}

int moy_match_beam_fill(moy_match_t *m, const uint8_t *p, size_t n, uint32_t now) {
    moy_beam_t *b = m->beam;
    if (b == NULL || b->role != MOY_BEAM_SEND
            || (b->state != MOY_BEAM_OFFERING && b->state != MOY_BEAM_MOVING)) {
        return MOY_BEAM_E_STATE;
    }
    n = moy_radio_stream_fill(&b->s, p, (uint32_t)n);
    b->hash = moy_lockstep_hash(b->hash, p, n);
    if (b->state == MOY_BEAM_MOVING) {
        beam_send_chunks(m, b, now);    // what it filled leaves now, not at the next poll
    }
    return (int)n;
}

static void beam_offer_frame(moy_match_t *m, moy_beam_t *b, uint32_t now) {
    uint8_t t[7 + sizeof(m->name) + sizeof(m->board) + MOY_MATCH_CART + 2];
    put32(t, b->s.size);
    t[4] = (uint8_t)(b->what | (b->only ? MOY_BEAM_TO_ONE : 0u));
    t[5] = (uint8_t)b->s.chunk;
    t[6] = (uint8_t)(b->s.chunk >> 8);
    int n = snprintf((char *)t + 7, sizeof(t) - 7, "%s|%s|%s", m->name, m->board, b->title);
    size_t len = 7 + (n < 0 ? 0u : (size_t)n >= sizeof(t) - 7 ? sizeof(t) - 8 : (size_t)n);
    if (len > MOY_MATCH_FRAME - 7) {
        len = MOY_MATCH_FRAME - 7;
    }
    beam_say(m, b, MOY_MATCH_BEAM_OFFER, NULL, t, len);
    b->sent_at = now;
    b->has_sent = true;
}

static void beam_sum(moy_match_t *m, moy_beam_t *b, uint32_t now) {
    uint8_t t[4];
    put32(t, b->hash);
    beam_say(m, b, MOY_MATCH_BEAM_SUM, b->peer, t, sizeof(t));
    b->sent_at = now;
}

// No ack has come for three of a receiver's: what the sender says is judged
// by acks alone, and it holds its chunks until one comes.
static bool beam_unacked(const moy_beam_t *b, uint32_t now) {
    return (int32_t)(now - b->heard) > 3 * MOY_MATCH_BEAM_NEED_MS;
}

// An ack heard: of what the sender said since power_at the receiver holds a
// quarter or more, or the other power is due. A poor link loses a third, a
// deafened console nine tenths.
static void beam_acked(moy_match_t *m, moy_beam_t *b, uint32_t held, uint32_t now) {
    uint32_t out = b->s.sent - b->out0, in = held - b->in0;
    if (beam_unacked(b, now) || (b->summing ? held != b->in0 : out == 0)) {
        beam_through(m, now);           // no ack told of this power, or nothing was said at it
    } else if ((int32_t)(now - m->power_at) < MOY_MATCH_BEAM_POWER_ACKS_MS) {
        return;
    } else if (!b->summing && in * 4u >= out) {
        beam_through(m, now);
    } else {
        beam_unheard(m, now, MOY_MATCH_BEAM_POWER_ACKS_MS);
    }
    b->out0 = b->s.sent;
    b->in0 = held;
}

// A NEED at the sender: the first binds its receiver and takes its chunk;
// each is the stream's ack, and one that says every chunk is in is answered
// with the hash.
static void beam_heard_need(moy_match_t *m, moy_beam_t *b, const uint8_t mac[6],
                            const uint8_t *msg, size_t n, uint32_t now) {
    uint32_t chunk = moy_radio_ack_chunk(msg + 13, n - 13);
    if (chunk == 0) {
        return;
    }
    if (b->state == MOY_BEAM_OFFERING) {
        if (chunk < CHUNK || chunk > b->s.chunk) {
            return;                     // a chunk this sender never offered
        }
        moy_radio_stream_chunk(&b->s, chunk);  // the receiver's: what its link carries
        memcpy(b->peer, mac, 6);
        b->bound = true;
        const moy_match_peer_t *p = peer_of(m, mac);
        copy_str(b->name, sizeof(b->name), p != NULL ? p->name : "",
                 p != NULL ? strlen(p->name) : 0);
        b->state = MOY_BEAM_MOVING;
        beam_power_start(m, now);
    } else if (b->state != MOY_BEAM_MOVING) {
        return;
    }
    if (memcmp(mac, b->peer, 6) != 0) {
        uint8_t why = MOY_BEAM_WHY_STOPPED;
        beam_say(m, b, MOY_MATCH_BEAM_NO, mac, &why, 1);
        return;
    }
    int got = moy_radio_stream_acked(&b->s, msg + 13, n - 13);
    if (got < 0) {
        return;
    }
    beam_acked(m, b, got > 0 ? b->s.chunks : get32(msg + 17) - b->s.holes, now);
    b->heard = now;
    if (got > 0) {
        b->summing = true;
        beam_sum(m, b, now);
    }
}

static bool beam_data_out(void *ctx, const uint8_t *frame, size_t n) {
    return broadcast((moy_match_t *)ctx, frame, n);
}

static void beam_send_chunks(moy_match_t *m, moy_beam_t *b, uint32_t now) {
    if (b->summing) {
        if ((int32_t)(now - b->sent_at) >= MOY_MATCH_BEAM_NEED_MS) {
            beam_sum(m, b, now);
        }
        return;
    }
    if (beam_unacked(b, now)) {
        return;                         // the receiver's chunks stop: its acks are unheard
    }
    size_t head = beam_head(b->frame, b->id, MOY_MATCH_BEAM_DATA, b->peer);
    moy_radio_stream_pump(&b->s, now, b->frame, head, beam_data_out, m);
}

// -- the frames ----------------------------------------------------------------

// A SUM at a receiver: kept for the verdict, or answered from the verdict
// this console keeps.
static void beam_heard_sum(moy_match_t *m, moy_beam_t *b, const uint8_t mac[6],
                           const uint8_t *msg, size_t n, uint32_t now) {
    uint32_t id = get32(msg + 3);
    if (b != NULL && b->role == MOY_BEAM_RECEIVE && b->state == MOY_BEAM_MOVING
            && id == b->id && memcmp(mac, b->peer, 6) == 0) {
        b->heard = now;
        b->sum = get32(msg + 13);
        b->has_sum = true;
        beam_through(m, now);
        beam_verdict(m, b, now);
        return;
    }
    if (m->kept != 3 && m->kept && id == m->kept_id && memcmp(mac, m->kept_peer, 6) == 0
            && (int32_t)(now - m->kept_at) < MOY_MATCH_BEAM_KEEP_MS) {
        uint8_t ok = m->kept == 1;
        beam_unheard(m, now, MOY_MATCH_BEAM_POWER_MS);
        beam_say_id(m, id, MOY_MATCH_BEAM_DONE, mac, &ok, 1);
    }
    (void)n;
}

static void on_beam(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg, size_t n,
                    uint32_t now) {
    if (n < 7) {
        return;
    }
    moy_beam_t *b = m->beam;
    uint8_t kind = msg[2];
    if (kind == MOY_MATCH_BEAM_SUM) {
        if (n >= 17 && for_us(m, msg, n, 7)) {
            beam_heard_sum(m, b, mac, msg, n, now);
        }
        return;
    }
    // A beam this console said NO to, whose peer still sends: NO again.
    if (m->kept == 3 && beam_keeps(m, now) && get32(msg + 3) == m->kept_id
            && memcmp(mac, m->kept_peer, 6) == 0
            && (kind == MOY_MATCH_BEAM_OFFER || for_us(m, msg, n, 7))) {
        if (kind != MOY_MATCH_BEAM_NO
                && (int32_t)(now - m->kept_said) >= MOY_MATCH_BEAM_NEED_MS) {
            m->kept_said = now;
            beam_unheard(m, now, MOY_MATCH_BEAM_POWER_MS);
            beam_say_id(m, m->kept_id, MOY_MATCH_BEAM_NO, mac, &m->kept_why, 1);
        }
        return;
    }
    if (b == NULL) {
        return;
    }
    if (kind == MOY_MATCH_BEAM_OFFER) {
        if (b->role == MOY_BEAM_RECEIVE) {
            beam_heard_offer(b, mac, msg, n, now);
        }
        return;
    }
    // Every other kind is addressed: to this console, from the peer, on its
    // beam (a NO to everyone ends a held offer).
    bool to_me = for_us(m, msg, n, 7);
    bool to_all = n >= 13 && memcmp(msg + 7, MOY_MATCH_BROADCAST, 6) == 0;
    if (get32(msg + 3) != b->id || !(to_me || (to_all && kind == MOY_MATCH_BEAM_NO))) {
        return;
    }
    bool from_peer = memcmp(mac, b->peer, 6) == 0;
    uint8_t why = n >= 14 ? msg[13] : 0;
    if (b->role == MOY_BEAM_SEND) {
        if (b->only && memcmp(mac, b->peer, 6) != 0) {
            return;                     // an offer to one console: another's word is not for it
        }
        if (kind == MOY_MATCH_BEAM_NEED) {
            beam_heard_need(m, b, mac, msg, n, now);
        } else if (kind == MOY_MATCH_BEAM_NO && b->state == MOY_BEAM_OFFERING) {
            const moy_match_peer_t *p = peer_of(m, mac);
            copy_str(b->name, sizeof(b->name), p != NULL ? p->name : "",
                     p != NULL ? strlen(p->name) : 0);
            beam_fail(m, b, why == MOY_BEAM_WHY_ROOM ? MOY_BEAM_WHY_ROOM
                      : MOY_BEAM_WHY_DECLINED, false);
        } else if (kind == MOY_MATCH_BEAM_NO && b->state == MOY_BEAM_MOVING && from_peer) {
            beam_fail(m, b, MOY_BEAM_WHY_STOPPED, false);
        } else if (kind == MOY_MATCH_BEAM_DONE && b->state == MOY_BEAM_MOVING && from_peer
                   && n >= 14) {
            if (msg[13]) {
                b->s.base = b->s.chunks;
                b->state = MOY_BEAM_DONE;
            } else {
                beam_fail(m, b, MOY_BEAM_WHY_DAMAGED, false);
            }
        }
        return;
    }
    if (!from_peer) {
        return;
    }
    if (kind == MOY_MATCH_BEAM_DATA) {
        beam_heard_data(m, b, msg, n, now);
    } else if (kind == MOY_MATCH_BEAM_NO
               && (b->state == MOY_BEAM_OFFERED || b->state == MOY_BEAM_MOVING)) {
        beam_fail(m, b, MOY_BEAM_WHY_STOPPED, false);
    }
}

static void beam_step(moy_match_t *m, moy_beam_t *b, uint32_t now);

static void beam_tick(moy_match_t *m, uint32_t now) {
    moy_beam_t *b = m->beam;
    if (b == NULL) {
        return;
    }
    if (m->s.live && beam_busy(b)) {
        beam_fail(m, b, MOY_BEAM_WHY_MATCH, true);
        return;
    }
    if (beam_busy(b)) {
        if (b->looked) {
            b->looked = false;
            b->tended = now;
        } else if ((int32_t)(now - b->tended) > MOY_MATCH_BEAM_TEND_MS) {
            beam_fail(m, b, MOY_BEAM_WHY_STOPPED, true);
            return;
        }
    }
    beam_step(m, b, now);
    if (beam_offers(m)) {
        beam_unheard(m, now, MOY_MATCH_BEAM_POWER_ACKS_MS);
    } else if (b->role == MOY_BEAM_RECEIVE && beam_busy(b)) {
        beam_unheard(m, now, MOY_MATCH_BEAM_POWER_MS);
    }
}

static void beam_step(moy_match_t *m, moy_beam_t *b, uint32_t now) {
    switch (b->state) {
        case MOY_BEAM_OFFERING:
            if ((int32_t)(now - b->began) >= MOY_MATCH_BEAM_WAIT_MS) {
                beam_fail(m, b, MOY_BEAM_WHY_NOBODY, false);
            } else if (!m->away && (!b->has_sent
                                    || (int32_t)(now - b->sent_at) >= MOY_MATCH_BEAM_OFFER_MS)) {
                beam_offer_frame(m, b, now);
            }
            return;
        case MOY_BEAM_LISTENING:
            if ((int32_t)(now - b->began) >= MOY_MATCH_BEAM_WAIT_MS) {
                beam_fail(m, b, MOY_BEAM_WHY_NOBODY, false);
            }
            return;
        case MOY_BEAM_OFFERED:
            if ((int32_t)(now - b->heard) > MOY_MATCH_BEAM_SILENT_MS) {
                beam_fail(m, b, MOY_BEAM_WHY_GONE, false);
            }
            return;
        case MOY_BEAM_MOVING:
            if ((int32_t)(now - b->heard) > MOY_MATCH_BEAM_SILENT_MS) {
                beam_fail(m, b, MOY_BEAM_WHY_GONE, false);
            } else if (b->role == MOY_BEAM_SEND) {
                beam_send_chunks(m, b, now);
            } else if (moy_radio_stream_ack_due(&b->s, now)) {
                beam_need(m, b, now);
            }
            return;
        default:
            return;
    }
}

// -- the console's calls ---------------------------------------------------------

// A beam with the console `mac` alone, where one is named.
static void beam_only(moy_beam_t *b, const uint8_t mac[6]) {
    if (mac != NULL) {
        memcpy(b->peer, mac, 6);
        b->only = true;
    }
}

static int beam_ready(const moy_match_t *m) {
    if (!m->active) {
        return MOY_BEAM_E_DOWN;
    }
    return m->s.live ? MOY_BEAM_E_LIVE : 0;
}

int moy_match_beam_send(moy_match_t *m, const char *title, uint8_t what, uint32_t size,
                        uint32_t now) {
    return moy_match_beam_send_to(m, NULL, title, what, size, now);
}

int moy_match_beam_send_to(moy_match_t *m, const uint8_t mac[6], const char *title,
                           uint8_t what, uint32_t size, uint32_t now) {
    int rc = beam_ready(m);
    if (rc != 0) {
        return rc;
    }
    if (size == 0 || size > MOY_MATCH_BEAM_MAX
            || (what != MOY_BEAM_CART && what != MOY_BEAM_FILE)) {
        return MOY_BEAM_E_SIZE;
    }
    moy_beam_t *b = beam_new(m, MOY_BEAM_SEND, true, now);
    if (b == NULL) {
        return MOY_BEAM_E_ROOM;
    }
    // The receiver's first NEED may take the chunk smaller.
    moy_radio_stream_init(&b->s, MOY_RADIO_SEND, b->ring, RING, size, own_chunk(m));
    b->what = what;
    b->hash = MOY_LOCKSTEP_HASH0;
    copy_str(b->title, sizeof(b->title), title, title != NULL ? strlen(title) : 0);
    b->id = draw_seed(m) | 1u;
    b->state = MOY_BEAM_OFFERING;
    beam_only(b, mac);
    beam_offer_frame(m, b, now);
    return 0;
}

int moy_match_beam_listen(moy_match_t *m, uint32_t now) {
    return moy_match_beam_listen_from(m, NULL, now);
}

int moy_match_beam_listen_from(moy_match_t *m, const uint8_t mac[6], uint32_t now) {
    int rc = beam_ready(m);
    if (rc != 0) {
        return rc;
    }
    moy_beam_t *b = beam_new(m, MOY_BEAM_RECEIVE, false, now);
    if (b == NULL) {
        return MOY_BEAM_E_ROOM;
    }
    b->state = MOY_BEAM_LISTENING;
    beam_only(b, mac);
    return 0;
}

int moy_match_beam_accept(moy_match_t *m, uint32_t now) {
    moy_beam_t *b = m->beam;
    if (b == NULL || b->role != MOY_BEAM_RECEIVE || b->state != MOY_BEAM_OFFERED) {
        return MOY_BEAM_E_STATE;
    }
    int rc = beam_ready(m);
    if (rc != 0) {
        return rc;
    }
    moy_beam_t *g = moy_krealloc(b, sizeof(moy_beam_t) + RING, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
    if (g == NULL) {
        beam_fail(m, b, MOY_BEAM_WHY_ROOM, true);
        return MOY_BEAM_E_ROOM;
    }
    m->beam = b = g;
    b->has_ring = true;
    uint32_t own = own_chunk(m);
    moy_radio_stream_init(&b->s, MOY_RADIO_TAKE, b->ring, RING, b->s.size,
                          b->s.chunk < own ? b->s.chunk : own);
    b->hash = MOY_LOCKSTEP_HASH0;
    b->has_sum = false;
    b->bound = true;
    b->heard = b->tended = now;
    b->state = MOY_BEAM_MOVING;
    beam_power_start(m, now);
    beam_need(m, b, now);
    return 0;
}

int moy_match_beam_refuse(moy_match_t *m, uint8_t why) {
    moy_beam_t *b = m->beam;
    if (b == NULL || b->role != MOY_BEAM_RECEIVE || b->state != MOY_BEAM_OFFERED) {
        return MOY_BEAM_E_STATE;
    }
    beam_fail(m, b, why, true);
    return 0;
}

void moy_match_beam_end(moy_match_t *m) {
    moy_beam_t *b = m->beam;
    if (b == NULL) {
        return;
    }
    if (b->state == MOY_BEAM_OFFERED) {
        beam_no(m, b, b->peer, MOY_BEAM_WHY_DECLINED);
        beam_keep_no(m, b, MOY_BEAM_WHY_DECLINED);
    } else if (b->state == MOY_BEAM_MOVING) {
        beam_no(m, b, b->peer, MOY_BEAM_WHY_STOPPED);
        beam_keep_no(m, b, MOY_BEAM_WHY_STOPPED);
    } else if (b->state == MOY_BEAM_OFFERING) {
        beam_no(m, b, MOY_MATCH_BROADCAST, MOY_BEAM_WHY_STOPPED);
    }
    m->beam = NULL;
    moy_kfree(b);
}

bool moy_match_beam_info(moy_match_t *m, moy_match_beam_info_t *out) {
    moy_beam_t *b = m->beam;
    if (b == NULL) {
        return false;
    }
    b->looked = true;
    out->role = b->role;
    out->state = b->state;
    out->why = b->why;
    out->what = b->what;
    out->size = b->s.size;
    out->done = b->bound ? moy_radio_stream_across(&b->s) : 0u;
    out->sent = b->s.sent;
    out->resent = b->s.resent;
    out->refused = b->s.refused;
    out->rate = b->role == MOY_BEAM_SEND ? b->s.rate : 0u;
    out->ram = beam_ram(b);
    copy_str(out->title, sizeof(out->title), b->title, strlen(b->title));
    copy_str(out->peer, sizeof(out->peer), b->name, strlen(b->name));
    return true;
}

#undef CHUNK
#undef RING
