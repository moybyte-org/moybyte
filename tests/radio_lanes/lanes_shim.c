// tests/test_radio_lanes.py's face over native/moy_net/moy_radio.c: the
// lanes in a heap block with their ring, driven by plain values.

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
