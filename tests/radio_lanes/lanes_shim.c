// tests/test_radio_lanes.py's face over native/moy_net/moy_radio.c and
// moy_radio_stream.c: the
// lanes in a heap block with their ring, and the reliable lane's stream
// ends, driven by plain values.

#include <stdlib.h>
#include <string.h>

#include "moy_radio.h"

void *lanes_new(uint32_t qcap) {
    moy_radio_t *r = malloc(sizeof(moy_radio_t) + qcap);
    moy_radio_init(r, (uint8_t *)(r + 1), qcap);
    return r;
}

void lanes_free(void *r) {
    free(r);
}

static const uint8_t MAC[6] = {1, 2, 3, 4, 5, 6};

// A real-time frame of `n` bytes, each `tag`.
int lanes_put_rt(void *r, uint8_t session, int want, uint16_t newest, uint16_t wait,
                 uint32_t n, uint8_t tag) {
    uint8_t p[MOY_RADIO_RT_MAX + 8];
    memset(p, tag, sizeof(p));
    moy_radio_rt_t m = {session, want != 0, newest, wait};
    return moy_radio_put_rt(r, MAC, p, n, &m);
}

int lanes_put(void *r, uint32_t n, uint8_t tag) {
    uint8_t p[MOY_LINK_MAX];
    memset(p, tag, sizeof(p));
    return moy_radio_put(r, MAC, p, n);
}

int lanes_heard(void *r, uint8_t session, int want, uint16_t newest, uint16_t wait,
                uint32_t now) {
    moy_radio_rt_t m = {session, want != 0, newest, wait};
    return moy_radio_heard(r, &m, now);
}

// The lane that leaves at `now`, the frame's first byte and length into out.
int lanes_next(void *r, uint32_t now, uint32_t *out) {
    uint8_t mac[6], p[MOY_LINK_MAX];
    uint32_t n = 0;
    int lane = moy_radio_next(r, now, mac, p, sizeof(p), &n);
    out[0] = lane != MOY_RADIO_NONE ? p[0] : 0u;
    out[1] = n;
    return lane;
}

void lanes_sent(void *r, int lane, int ok, uint32_t now) {
    moy_radio_sent(r, lane, ok != 0, now);
}

uint32_t lanes_wait_ms(void *r, uint32_t now) {
    return moy_radio_wait_ms(r, now);
}

void lanes_counts(void *r, uint32_t *out) {
    const moy_radio_t *l = r;
    uint32_t v[9] = {l->rt_puts, l->rt_sent, l->rt_replaced, l->rt_replies, l->rt_resent,
                     l->rt_failed, l->rel_sent, l->rel_full, l->rel_failed};
    memcpy(out, v, sizeof(v));
}

// The frame the lanes hand the radio at `now`, whole into `out`: its lane.
int lanes_next_frame(void *r, uint32_t now, uint8_t *out, uint32_t cap, uint32_t *n) {
    uint8_t mac[6];
    *n = 0;
    return moy_radio_next(r, now, mac, out, cap, n);
}

// A stream end over its own ring, framed on the lanes behind a one-byte head
// of the test's: 'D' a chunk, 'A' an ack (the beam's head is its kind, id
// and destination).
typedef struct {
    moy_radio_stream_t s;
    uint8_t frame[1 + 4 + MOY_LINK_MAX];
    uint8_t ring[];
} end_t;

void *stream_new(int role, uint32_t cap, uint32_t size, uint32_t chunk) {
    end_t *e = malloc(sizeof(end_t) + cap);
    moy_radio_stream_init(&e->s, (uint8_t)role, e->ring, cap, size, chunk);
    return e;
}

void stream_free(void *e) {
    free(e);
}

uint32_t stream_room(void *e) {
    return moy_radio_stream_room(&((end_t *)e)->s);
}

uint32_t stream_fill(void *e, const uint8_t *p, uint32_t n) {
    return moy_radio_stream_fill(&((end_t *)e)->s, p, n);
}

static bool put_rel(void *lanes, const uint8_t *frame, size_t n) {
    return moy_radio_put(lanes, MAC, frame, n) != 0;
}

void stream_pump(void *e, void *lanes, uint32_t now) {
    end_t *x = e;
    x->frame[0] = 'D';
    moy_radio_stream_pump(&x->s, now, x->frame, 1, put_rel, lanes);
}

int stream_ack_due(void *e, uint32_t now) {
    return moy_radio_stream_ack_due(&((end_t *)e)->s, now);
}

int stream_ack(void *e, void *lanes, uint32_t now) {
    uint8_t f[1 + MOY_RADIO_ACK_LEN];
    f[0] = 'A';
    size_t n = moy_radio_stream_ack(&((end_t *)e)->s, f + 1, now);
    return moy_radio_put(lanes, MAC, f, 1 + n);
}

// A frame heard: a chunk at the receiver, an ack at the sender.
int stream_heard(void *e, const uint8_t *f, uint32_t n) {
    end_t *x = e;
    if (n < 1) {
        return -1;
    }
    if (f[0] == 'D') {
        return moy_radio_stream_heard(&x->s, f + 1, n - 1);
    }
    return moy_radio_stream_acked(&x->s, f + 1, n - 1);
}

uint32_t stream_held(void *e) {
    return moy_radio_stream_held(&((end_t *)e)->s);
}

uint32_t stream_take(void *e, uint8_t *out, uint32_t n) {
    return moy_radio_stream_take(&((end_t *)e)->s, out, n);
}

void stream_info(void *e, uint32_t *out) {
    const moy_radio_stream_t *s = &((end_t *)e)->s;
    uint32_t v[13] = {s->base, s->next, s->top, s->limit, s->rate, s->sent, s->resent,
                      s->refused, s->bytes, s->chunks, s->w, s->cap,
                      moy_radio_stream_across(s)};
    memcpy(out, v, sizeof(v));
}
