// The reliable lane's stream (moy_radio.h, A STREAM): pure, and compiled
// wherever its user is (the match, on every tier). A file of its own: a
// board's port compiles a usermod into its elf and into main, and the lanes'
// object, which moy_link.c pulls from main's archive, must not carry a second
// copy of what the elf already defines.

#include "moy_radio.h"

#include <string.h>

#define W MOY_RADIO_WINDOW

static uint32_t get32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16)
           | ((uint32_t)p[3] << 24);
}

static void put32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static bool bit_of(const uint8_t *b, unsigned i) {
    return (b[i >> 3] >> (i & 7u)) & 1u;
}

static void bit_put(uint8_t *b, unsigned i, bool on) {
    if (on) {
        b[i >> 3] = (uint8_t)(b[i >> 3] | (1u << (i & 7u)));
    } else {
        b[i >> 3] = (uint8_t)(b[i >> 3] & ~(1u << (i & 7u)));
    }
}

static bool slot_of(const moy_radio_stream_t *s, uint32_t i) {
    return bit_of(s->bits, i % W);
}

static void slot_put(moy_radio_stream_t *s, uint32_t i, bool on) {
    bit_put(s->bits, i % W, on);
}

static uint32_t chunk_len(const moy_radio_stream_t *s, uint32_t i) {
    uint32_t left = s->size - i * s->chunk;
    return left < s->chunk ? left : s->chunk;
}

// `n` bytes between the ring at byte `at` of the stream and `p`, either way.
static void ring_copy(moy_radio_stream_t *s, uint32_t at, uint8_t *p, size_t n, bool in) {
    while (n) {
        uint32_t o = at % s->cap;
        size_t k = s->cap - o;
        if (k > n) {
            k = n;
        }
        if (in) {
            memcpy(s->ring + o, p, k);
        } else {
            memcpy(p, s->ring + o, k);
        }
        at += (uint32_t)k;
        p += k;
        n -= k;
    }
}

void moy_radio_stream_chunk(moy_radio_stream_t *s, uint32_t chunk) {
    s->chunk = chunk;
    s->w = s->cap / chunk < W ? s->cap / chunk : W;
    s->chunks = (uint32_t)(((uint64_t)s->size + chunk - 1) / chunk);
}

void moy_radio_stream_init(moy_radio_stream_t *s, uint8_t role, uint8_t *ring, uint32_t cap,
                           uint32_t size, uint32_t chunk) {
    memset(s, 0, sizeof(*s));
    s->role = role;
    s->ring = ring;
    s->cap = cap;
    s->size = size;
    s->rate = MOY_RADIO_PACE;
    s->credit = MOY_RADIO_BURST * 1000u;
    moy_radio_stream_chunk(s, chunk);
}

uint32_t moy_radio_stream_across(const moy_radio_stream_t *s) {
    if (s->role == MOY_RADIO_TAKE) {
        return s->bytes;
    }
    uint64_t d = (uint64_t)s->base * s->chunk;
    return d > s->size ? s->size : (uint32_t)d;
}

// -- the sender's

// Chunk `i` is whole in the ring.
static bool filled(const moy_radio_stream_t *s, uint32_t i) {
    return s->bytes == s->size || (uint64_t)(i + 1u) * s->chunk <= s->bytes;
}

uint32_t moy_radio_stream_room(const moy_radio_stream_t *s) {
    uint64_t end = (uint64_t)(s->base + s->w) * s->chunk;
    if (end > s->size) {
        end = s->size;
    }
    return end > s->bytes ? (uint32_t)(end - s->bytes) : 0u;
}

uint32_t moy_radio_stream_fill(moy_radio_stream_t *s, const uint8_t *p, uint32_t n) {
    uint32_t room = moy_radio_stream_room(s);
    if (n > room) {
        n = room;
    }
    ring_copy(s, s->bytes, (uint8_t *)p, n, true);
    s->bytes += n;
    return n;
}

uint32_t moy_radio_ack_chunk(const uint8_t *p, size_t n) {
    if (n < MOY_RADIO_ACK_LEN) {
        return 0;
    }
    return (uint32_t)p[12 + W / 8] | ((uint32_t)p[13 + W / 8] << 8);
}

// The pace, once an ack: down a quarter where a send was refused or the
// holes grew by more than a quarter of what went out since, up a quarter
// where the rate held the sender back.
static void pace(moy_radio_stream_t *s, uint32_t holes) {
    uint32_t r = s->rate;
    if (s->refused_since || holes > s->holes + s->since / 4u) {
        r -= r / 4u;
    } else if (s->limited) {
        r += r / 4u + 1u;
    }
    s->rate = r < MOY_RADIO_PACE_MIN ? MOY_RADIO_PACE_MIN
              : r > MOY_RADIO_PACE_MAX ? MOY_RADIO_PACE_MAX : r;
    s->holes = holes;
    s->since = s->refused_since = 0;
    s->limited = false;
}

int moy_radio_stream_acked(moy_radio_stream_t *s, const uint8_t *p, size_t n) {
    if (moy_radio_ack_chunk(p, n) != s->chunk) {
        return -1;
    }
    uint32_t base = get32(p), top = get32(p + 4), limit = get32(p + 8);
    const uint8_t *miss = p + 12;
    if (base > s->chunks) {
        base = s->chunks;
    }
    if (limit > s->chunks) {
        limit = s->chunks;
    }
    if (limit > s->limit) {
        s->limit = limit;
    }
    if (base > s->base) {
        if (base - s->base >= W) {
            memset(s->bits, 0, sizeof(s->bits));
        } else {
            for (uint32_t i = s->base; i < base; i++) {
                slot_put(s, i, false);
            }
        }
        s->base = base;
        if (s->next < base) {
            s->next = base;
        }
    }
    if (s->base >= s->chunks) {
        return 1;
    }
    // Idle: nothing pending and nothing new to send, so every chunk the
    // receiver lacks is pending again, above its top too.
    bool idle = true;
    for (uint32_t i = s->base; i < s->next && idle; i++) {
        idle = !slot_of(s, i);
    }
    if (idle && s->next < s->chunks && s->next < s->limit && filled(s, s->next)) {
        idle = false;
    }
    uint32_t holes = 0;
    for (unsigned k = 0; k < W && base + k < s->next; k++) {
        uint32_t i = base + k;
        if (i < s->base) {
            continue;
        }
        if (!bit_of(miss, k)) {
            slot_put(s, i, false);
        } else if (i < top || idle) {
            slot_put(s, i, true);
            holes += i < top;
        }
    }
    pace(s, holes);
    return 0;
}

// The bucket refilled to `now` at the rate, held to `burst` chunks: whether
// it holds a whole chunk.
static bool credit_has(moy_radio_stream_t *s, uint32_t now, uint32_t burst) {
    uint32_t cap = burst * 1000u;
    int32_t dt = (int32_t)(now - s->credit_at);
    if (s->has_credit_at && dt > 0) {
        uint64_t c = (uint64_t)s->credit + (uint64_t)dt * s->rate;
        s->credit = c > cap ? cap : (uint32_t)c;
    }
    if (!s->has_credit_at || dt > 0) {
        s->credit_at = now;
        s->has_credit_at = true;
    }
    if (s->credit > cap) {
        s->credit = cap;
    }
    return s->credit >= 1000u;
}

void moy_radio_stream_pump(moy_radio_stream_t *s, uint32_t now, uint8_t *frame, size_t head,
                           moy_radio_send_fn send, void *ctx) {
    uint32_t burst = s->rate * MOY_RADIO_BURST_MS / 1000u;
    if (burst < MOY_RADIO_BURST) {
        burst = MOY_RADIO_BURST;
    }
    uint8_t *t = frame + head;
    for (;;) {
        uint32_t i = s->base;
        while (i < s->next && !slot_of(s, i)) {
            i++;
        }
        bool again = i < s->next;
        if (!again) {
            i = s->next;
            if (i >= s->chunks || i >= s->limit || !filled(s, i)) {
                return;
            }
        }
        if (!credit_has(s, now, burst)) {
            s->limited = true;
            return;
        }
        uint32_t len = chunk_len(s, i);
        put32(t, i);
        ring_copy(s, i * s->chunk, t + 4, len, false);
        if (!send(ctx, frame, head + 4u + len)) {
            s->refused++;
            s->refused_since++;
            return;
        }
        s->credit -= 1000u;
        s->sent++;
        s->since++;
        if (again) {
            s->resent++;
            slot_put(s, i, false);
        } else {
            s->next++;
        }
    }
}

// -- the receiver's

// The first chunk its user has not taken whole: the window's foot.
static uint32_t taken_chunks(const moy_radio_stream_t *s) {
    return s->bytes == s->size ? s->chunks : s->bytes / s->chunk;
}

static uint32_t room_end(const moy_radio_stream_t *s) {
    uint32_t end = taken_chunks(s) + s->w;
    return end < s->chunks ? end : s->chunks;
}

int moy_radio_stream_heard(moy_radio_stream_t *s, const uint8_t *p, size_t n) {
    if (n < 4) {
        return -1;
    }
    uint32_t i = get32(p);
    if (i >= s->chunks || n - 4u != chunk_len(s, i)) {
        return -1;
    }
    if (i < taken_chunks(s) || i >= room_end(s) || slot_of(s, i)) {
        return 0;
    }
    ring_copy(s, i * s->chunk, (uint8_t *)p + 4, n - 4u, true);
    slot_put(s, i, true);
    if (i + 1u > s->top) {
        s->top = i + 1u;
    }
    uint32_t room = room_end(s);
    while (s->base < room && slot_of(s, s->base)) {
        s->base++;
    }
    return s->base == s->chunks ? 1 : 0;
}

uint32_t moy_radio_stream_held(const moy_radio_stream_t *s) {
    uint64_t end = (uint64_t)s->base * s->chunk;
    if (end > s->size) {
        end = s->size;
    }
    return end > s->bytes ? (uint32_t)(end - s->bytes) : 0u;
}

uint32_t moy_radio_stream_take(moy_radio_stream_t *s, uint8_t *out, uint32_t n) {
    uint32_t held = moy_radio_stream_held(s);
    if (n > held) {
        n = held;
    }
    uint32_t from = taken_chunks(s);
    ring_copy(s, s->bytes, out, n, false);
    s->bytes += n;
    for (uint32_t i = from; i < taken_chunks(s); i++) {
        slot_put(s, i, false);
    }
    return n;
}

bool moy_radio_stream_ack_due(const moy_radio_stream_t *s, uint32_t now) {
    return !s->has_acked || (int32_t)(now - s->acked_at) >= (int32_t)MOY_RADIO_ACK_MS
           || room_end(s) >= s->said + s->w / 4u;
}

size_t moy_radio_stream_ack(moy_radio_stream_t *s, uint8_t *out, uint32_t now) {
    uint32_t room = room_end(s);
    memset(out, 0, MOY_RADIO_ACK_LEN);
    put32(out, s->base);
    put32(out + 4, s->top);
    put32(out + 8, room);
    for (unsigned k = 0; k < W && s->base + k < s->chunks; k++) {
        uint32_t i = s->base + k;
        if (i >= room || !slot_of(s, i)) {
            bit_put(out + 12, k, true);
        }
    }
    out[12 + W / 8] = (uint8_t)s->chunk;
    out[13 + W / 8] = (uint8_t)(s->chunk >> 8);
    s->said = room;
    s->acked_at = now;
    s->has_acked = true;
    return MOY_RADIO_ACK_LEN;
}

bool moy_radio_stream_whole(const moy_radio_stream_t *s) {
    return s->base >= s->chunks;
}

#undef W
