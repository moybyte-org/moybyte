// The radio service's two lanes (moy_radio.h); the reliable lane's stream is
// moy_radio_stream.c.

#include "moy_radio.h"

#include <string.h>

// Compiled where the board has the link, as moy_link.c's radio half is.
#if defined(MOY_NET_LINK) && MOY_NET_LINK

// b - a on the wire's 16-bit frame counter.
static int32_t d16(uint16_t b, uint16_t a) {
    return (int32_t)(int16_t)(uint16_t)(b - a);
}

void moy_radio_init(moy_radio_t *r, uint8_t *qbuf, uint32_t qcap) {
    memset(r, 0, sizeof(*r));
    moy_link_ring_init(&r->q, qbuf, qcap);
}

int moy_radio_put_rt(moy_radio_t *r, const uint8_t mac[6], const uint8_t *p, size_t n,
                     const moy_radio_rt_t *meta) {
    if (n == 0 || n > MOY_RADIO_RT_MAX) {
        return 0;
    }
    if (r->rt_due && r->rt_len != 0) {
        r->rt_replaced++;
    }
    memcpy(r->rt, p, n);
    memcpy(r->rt_mac, mac, 6);
    r->rt_len = (uint16_t)n;
    r->rt_meta = *meta;
    r->rt_due = true;
    r->rt_wanting = meta->want;
    r->rt_resends = 0;
    r->rt_puts++;
    return 1;
}

int moy_radio_put(moy_radio_t *r, const uint8_t mac[6], const uint8_t *p, size_t n) {
    if (!moy_link_ring_put(&r->q, mac, p, (uint32_t)n)) {
        r->rel_full++;
        return 0;
    }
    return 1;
}

int moy_radio_heard(moy_radio_t *r, const moy_radio_rt_t *heard, uint32_t now) {
    if (r->rt_len == 0 || heard->session != r->rt_meta.session) {
        return 0;
    }
    if (r->rt_wanting && d16(heard->newest, r->rt_meta.wait) >= 0) {
        r->rt_wanting = false;
    }
    // The peer waits for a frame this lane's frame carries.
    if (!heard->want || d16(heard->wait, r->rt_meta.newest) > 0 || r->rt_due) {
        return 0;
    }
    // A poll heard within REPLY_MS of this lane's last frame crossed it on
    // the air: that frame answers it, and the peer polls again if it was lost.
    if (r->rt_has_at && now - r->rt_at < MOY_RADIO_REPLY_MS) {
        return 0;
    }
    r->rt_due = true;
    r->rt_replies++;
    return 1;
}

static bool resend_due(const moy_radio_t *r, uint32_t now) {
    return r->rt_len != 0 && r->rt_wanting && r->rt_has_at
           && r->rt_resends < MOY_RADIO_RESEND_MAX && now - r->rt_at >= MOY_RADIO_RESEND_MS;
}

int moy_radio_next(moy_radio_t *r, uint32_t now, uint8_t mac[6], uint8_t *out, uint32_t cap,
                   uint32_t *n) {
    bool resend = !r->rt_due && resend_due(r, now);
    if (r->rt_len != 0 && (r->rt_due || resend) && cap >= r->rt_len) {
        if (resend) {
            r->rt_resends++;
            r->rt_resent++;
        }
        memcpy(mac, r->rt_mac, 6);
        memcpy(out, r->rt, r->rt_len);
        *n = r->rt_len;
        r->rt_due = false;
        return MOY_RADIO_RT;
    }
    int got = moy_link_ring_get(&r->q, mac, out, cap);
    if (got < 0) {
        return MOY_RADIO_NONE;
    }
    *n = (uint32_t)got;
    return MOY_RADIO_REL;
}

void moy_radio_sent(moy_radio_t *r, int lane, bool ok, uint32_t now) {
    if (lane == MOY_RADIO_RT) {
        if (ok) {
            r->rt_sent++;
            r->rt_at = now;
            r->rt_has_at = true;
        } else {
            r->rt_failed++;
            r->rt_due = true;
        }
    } else if (lane == MOY_RADIO_REL) {
        if (ok) {
            r->rel_sent++;
        } else {
            r->rel_failed++;
        }
    }
}

uint32_t moy_radio_wait_ms(const moy_radio_t *r, uint32_t now) {
    if ((r->rt_len != 0 && r->rt_due) || r->q.used != 0) {
        return 0;
    }
    if (r->rt_len == 0 || !r->rt_wanting || !r->rt_has_at
            || r->rt_resends >= MOY_RADIO_RESEND_MAX) {
        return UINT32_MAX;
    }
    uint32_t since = now - r->rt_at;
    return since >= MOY_RADIO_RESEND_MS ? 0u : MOY_RADIO_RESEND_MS - since;
}

bool moy_radio_idle(const moy_radio_t *r) {
    return !(r->rt_len != 0 && r->rt_due) && r->q.used == 0;
}

#endif
