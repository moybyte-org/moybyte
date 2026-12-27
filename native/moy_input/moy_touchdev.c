// The touch controllers' protocols, staging and frame side. moy_drivers.h has
// the contract; moy_touch.h the mapping and the no-news contract.
//
// GT911: status 0x814E (bit 7 a fresh buffer, bit 6 a palm on the glass, the
// low nibble the contact count), then 8 bytes a contact from 0x814F (track
// id, x, y, size, a reserved byte), the status cleared after a ready read so
// the next report is produced; config 0x804C's low nibble is how many
// contacts the part is set to track. The T-Deck's part lays x and y out
// y(lo,hi) x(lo,hi), the Waveshare P4's x then y. On the T-Deck its INT line is counted by an ISR and
// gates the reads (#74): a pass reads on INT activity, while a finger is down,
// on a MOY_TOUCH_SAFETY_MS heartbeat, and always until the line has proved
// itself with a first edge.
//
// GSL3680: RAM-loaded -- after every reset the host streams the board's
// firmware into it (MOY_GSL_PAGE-byte pages: the page's number to the page
// select 0xF0, then 32 words to offsets 0x00..0x7C, four bytes each), the sequence of the vendor's driver and
// Linux's silead.c: the shutdown line pulsed before the first write, as
// silead.c's power toggle and the Android driver's init_chip do, so a chip a
// warm restart left wedged is reset before it is spoken to, and a bring-up
// whose signature is wrong is run again once, as silead.c's resume does. Every read is the chip's current answer: byte 0 of 0x80 is
// the finger count, read alone first so an untouched frame costs one byte;
// then a 4-byte header and 4 bytes a contact: y and x 12-bit (bit 14 of y is
// a flag, masked), the track id in x's top nibble where the firmware fills
// it (0: none). No size.
//
// AXS15231: an 11-byte read command, AXS_REPORT bytes back; [0] != 0 is no
// report, [1] the contacts (0 a release, two at most), then 6 bytes a
// contact as the FT6x36's: x high (the event in bits 7..6), x low, y high, y
// low and two bytes no size; no id. Untouched, it answers a constant idle filler, which is
// the lift signal its short hold bound stands on.

#include <string.h>

#include "moy_drivers.h"

#define GT911_STATUS 0x814E
#define GT911_POINTS 0x814F
#define GT911_TOUCHES 0x804C
#define GSL_TOUCH 0x80
#define GSL_STATUS 0xB0
#define GSL_PAGE 0xF0
#define GSL_POWER 0xE0
#define GSL_CLOCK 0xE4

#define AXS_REPORT 14
static const uint8_t AXS_READ[11] = {0xb5, 0xab, 0xa5, 0x5a, 0x00, 0x00, 0x00, AXS_REPORT,
                                     0x00, 0x00, 0x00};

void moy_touchdev_init(moy_touchdev_t *d, uint8_t kind, uint8_t addr, const moy_touch_map_t *map,
                       bool extrapolate, float damp, int32_t hold_ms) {
    memset(d, 0, sizeof(*d));
    MOY_DRV_LOCK_INIT(&d->lock);
    d->kind = kind;
    d->addr = addr;
    d->map = *map;
    d->fb_status = -1;
    moy_touch_held_init(&d->held, extrapolate, map->w, map->h, damp, hold_ms);
    uint8_t max = kind == MOY_TOUCH_FT6X36 || kind == MOY_TOUCH_AXS ? 2 : MOY_TOUCH_CONTACTS;
    moy_touch_set_init(&d->set, max, (map->w + map->h) / 8);
}

static int reg16_read(const moy_i2c_t *bus, uint8_t addr, uint16_t reg, uint8_t *dst, size_t n) {
    uint8_t r[2] = {(uint8_t)(reg >> 8), (uint8_t)reg};
    return bus->write_read(bus->ctx, addr, r, 2, dst, n);
}

static int reg16_write(const moy_i2c_t *bus, uint8_t addr, uint16_t reg, uint8_t v) {
    uint8_t w[3] = {(uint8_t)(reg >> 8), (uint8_t)reg, v};
    return bus->write(bus->ctx, addr, w, 3);
}

static int reg8_write(const moy_i2c_t *bus, uint8_t reg, const uint8_t *src, size_t n) {
    uint8_t w[5];
    w[0] = reg;
    memcpy(&w[1], src, n);
    return bus->write(bus->ctx, 0x40, w, n + 1);
}

static int axs_read(const moy_touchdev_t *d, const moy_i2c_t *bus, uint8_t out[AXS_REPORT]) {
    if (bus->write(bus->ctx, d->addr, AXS_READ, sizeof(AXS_READ)) != 0) {
        return -1;
    }
    return bus->read(bus->ctx, d->addr, out, AXS_REPORT);
}

// The FT6x36's report: TD_STATUS (the touch count in its low nibble) then 6
// bytes a point: X high (the event in bits 7..6, x's bits 11..8), X low, Y
// high (the touch id above y's bits 11..8), Y low, WEIGHT, MISC (the area in
// bits 7..4). Its size is area << 8 | weight.
#define FT_TD_STATUS 0x02
#define FT_ADDR 0x38
#define FT_REPORT 13

static int ft_read(const moy_touchdev_t *d, const moy_i2c_t *bus, uint8_t out[5]) {
    uint8_t reg = FT_TD_STATUS;
    return bus->write_read(bus->ctx, d->addr, &reg, 1, out, 5);
}

void moy_touchdev_probe(moy_touchdev_t *d, const moy_i2c_t *bus) {
    uint8_t b[AXS_REPORT];
    switch (d->kind) {
        case MOY_TOUCH_FT6X36:
            if (d->addr == 0) {
                d->addr = FT_ADDR;
            }
            d->available = ft_read(d, bus, b) == 0;
            break;
        case MOY_TOUCH_GT911: {
            static const uint8_t ADDRS[2] = {0x5D, 0x14};
            for (int i = 0; i < 2 && !d->available; i++) {
                if (d->addr == 0 || d->addr == ADDRS[i]) {
                    if (reg16_read(bus, ADDRS[i], GT911_STATUS, b, 1) == 0) {
                        d->addr = ADDRS[i];
                        d->available = true;
                    }
                }
            }
            uint8_t n = 0;
            if (d->available && reg16_read(bus, d->addr, GT911_TOUCHES, &n, 1) == 0) {
                n &= 0x0F;
                if (n >= 1 && n <= MOY_TOUCH_CONTACTS) {
                    d->set.max = n;
                }
            }
            break;
        }
        case MOY_TOUCH_AXS:
            for (int i = 0; i < 3 && !d->available; i++) {
                if (axs_read(d, bus, b) == 0) {
                    d->available = true;
                } else if (i < 2) {
                    bus->sleep_ms(bus->ctx, 50);
                }
            }
            break;
        case MOY_TOUCH_GSL3680:
            d->init_state = d->fw != NULL ? 1 : -1;
            break;
    }
    d->last_read_ms = bus->ms(bus->ctx);
}

uint32_t moy_drv_sleep_ticks(uint32_t ms, uint32_t tick_ms) {
    return (ms + tick_ms - 1) / tick_ms + 1;
}

// -- the GSL3680's bring-up --------------------------------------------------------

// Every write of the bring-up counts its failures into d->gsl_werr.
static void gsl_w(moy_touchdev_t *d, const moy_i2c_t *bus, uint8_t reg, const uint8_t *src, size_t n) {
    if (reg8_write(bus, reg, src, n) != 0) {
        d->gsl_werr++;
    }
}

static void gsl_w8(moy_touchdev_t *d, const moy_i2c_t *bus, uint8_t reg, uint8_t v) {
    gsl_w(d, bus, reg, &v, 1);
}

static void gsl_w32(moy_touchdev_t *d, const moy_i2c_t *bus, uint8_t reg, uint32_t v) {
    uint8_t b[4] = {(uint8_t)v, (uint8_t)(v >> 8), (uint8_t)(v >> 16), (uint8_t)(v >> 24)};
    gsl_w(d, bus, reg, b, 4);
}

static void gsl_reset_chip(moy_touchdev_t *d, const moy_i2c_t *bus, void (*reset)(void *, bool),
                           void *ctx) {
    reset(ctx, true);
    gsl_w8(d, bus, GSL_POWER, 0x88);
    bus->sleep_ms(bus->ctx, 10);
    gsl_w8(d, bus, GSL_CLOCK, 0x04);
    bus->sleep_ms(bus->ctx, 10);
    gsl_w32(d, bus, 0xBC, 0);
    bus->sleep_ms(bus->ctx, 10);
}

static void gsl_startup(moy_touchdev_t *d, const moy_i2c_t *bus) {
    gsl_w8(d, bus, GSL_POWER, 0x00);
    bus->sleep_ms(bus->ctx, 10);
}

// One bring-up: the shutdown pulse before the first write (whatever state the
// chip was left in, a running firmware or a wedged one), clear, reset, load,
// start, reset, start, then the signature.
static bool gsl_bring_up(moy_touchdev_t *d, const moy_i2c_t *bus,
                         void (*reset)(void *ctx, bool before), void *reset_ctx) {
    d->gsl_werr = 0;
    uint32_t t0 = bus->ms(bus->ctx);
    reset(reset_ctx, true);
    // clear: halt, the touch count register, the clock, run
    gsl_w8(d, bus, GSL_POWER, 0x88);
    bus->sleep_ms(bus->ctx, 20);
    gsl_w8(d, bus, GSL_TOUCH, 0x01);
    bus->sleep_ms(bus->ctx, 5);
    gsl_w8(d, bus, GSL_CLOCK, 0x04);
    bus->sleep_ms(bus->ctx, 5);
    gsl_w8(d, bus, GSL_POWER, 0x00);
    bus->sleep_ms(bus->ctx, 20);
    gsl_reset_chip(d, bus, reset, reset_ctx);
    size_t n = d->fw_len / MOY_GSL_PAGE;
    for (size_t i = 0; i < n; i++) {
        const uint8_t *p = &d->fw[i * MOY_GSL_PAGE];
        gsl_w(d, bus, GSL_PAGE, p, 1);
        for (uint8_t k = 0; k < 32; k++) {
            gsl_w(d, bus, (uint8_t)(k * 4), &p[1 + 4 * k], 4);
        }
    }
    d->loaded = (uint32_t)(n * 33);
    gsl_startup(d, bus);
    gsl_reset_chip(d, bus, reset, reset_ctx);
    gsl_startup(d, bus);
    reset(reset_ctx, false);
    bus->sleep_ms(bus->ctx, 30);
    d->gsl_ms = (uint32_t)moy_input_ticks_diff(bus->ms(bus->ctx), t0);
    uint8_t reg = GSL_STATUS;
    uint8_t st[4];
    d->gsl_sig_read = bus->write_read(bus->ctx, 0x40, &reg, 1, st, 4) == 0;
    d->gsl_sig = d->gsl_sig_read
                 ? ((uint32_t)st[0] << 24 | (uint32_t)st[1] << 16 | (uint32_t)st[2] << 8 | st[3])
                 : 0;
    return d->gsl_sig_read && d->gsl_sig == 0x5A5A5A5Au;
}

bool moy_gsl_init(moy_touchdev_t *d, const moy_i2c_t *bus,
                  void (*reset)(void *ctx, bool before), void *reset_ctx) {
    bool alive = false;
    d->gsl_tries = 0;
    while (!alive && d->gsl_tries < MOY_GSL_TRIES) {
        d->gsl_tries++;
        alive = gsl_bring_up(d, bus, reset, reset_ctx);
    }
    d->init_state = alive ? 2 : -1;
    d->available = alive;
    return alive;
}

// -- a pass ------------------------------------------------------------------------

static void stat(moy_touchdev_t *d, const moy_i2c_t *bus, uint32_t t0, uint8_t phase, int status) {
    uint32_t el = bus->us(bus->ctx) - t0;
    d->stat_n++;
    if (el > d->stat_max_us) {
        d->stat_max_us = el;
    }
    if (el >= 5000) {
        d->stat_over5++;
        if (el >= 20000) {
            d->stat_over20++;
        }
    }
    if (el >= 200000 && !d->fb_set) {
        d->fb_set = true;
        d->fb_ms = bus->ms(bus->ctx);
        d->fb_phase = phase;
        d->fb_status = (int16_t)status;
        d->fb_n = d->stat_n;
    }
}

static bool should_read(moy_touchdev_t *d, const moy_i2c_t *bus) {
    if (!d->gate) {
        return true;
    }
    uint32_t n = d->int_count;
    if (n != d->int_last) {
        d->int_last = n;
        d->int_seen = true;
        return true;
    }
    if (!d->int_seen || d->touching) {
        return true;
    }
    if (moy_input_ticks_diff(bus->ms(bus->ctx), d->last_read_ms) >= MOY_TOUCH_SAFETY_MS) {
        return true;
    }
    d->stat_skipped++;
    return false;
}

static int gt911_read(moy_touchdev_t *d, const moy_i2c_t *bus, moy_touch_raw_t *raw, uint8_t *n,
                      bool *large) {
    uint32_t t0 = bus->us(bus->ctx);
    uint8_t st;
    if (reg16_read(bus, d->addr, GT911_STATUS, &st, 1) != 0) {
        stat(d, bus, t0, 0, -1);
        return MOY_RAW_NONE;
    }
    if (!(st & 0x80)) {
        stat(d, bus, t0, 0, st);
        return MOY_RAW_NONE;
    }
    uint32_t t1 = bus->us(bus->ctx);
    int rv = MOY_RAW_UP;
    uint8_t p[8 * MOY_TOUCH_CONTACTS];
    if (d->clear_first) {
        reg16_write(bus, d->addr, GT911_STATUS, 0);
    }
    uint32_t t2 = bus->us(bus->ctx);
    uint8_t cnt = st & 0x0F;
    if (cnt > MOY_TOUCH_CONTACTS) {
        cnt = MOY_TOUCH_CONTACTS;
    }
    *large = (st & 0x40) != 0;
    if (cnt >= 1) {
        if (reg16_read(bus, d->addr, GT911_POINTS, p, 8u * cnt) == 0) {
            rv = MOY_RAW_POINT;
            for (uint8_t i = 0; i < cnt; i++) {
                const uint8_t *q = &p[8 * i];
                int32_t a = q[1] | (q[2] << 8);
                int32_t b = q[3] | (q[4] << 8);
                raw[i].x = d->yx ? b : a;
                raw[i].y = d->yx ? a : b;
                raw[i].size = (uint16_t)(q[5] | (q[6] << 8));
                raw[i].chip_id = q[0] & 0x0F;
            }
            *n = cnt;
        } else {
            rv = MOY_RAW_NONE;
        }
    }
    uint32_t t3 = bus->us(bus->ctx);
    if (!d->clear_first) {
        reg16_write(bus, d->addr, GT911_STATUS, 0);
    }
    uint32_t t4 = bus->us(bus->ctx);
    uint32_t sp = t1 - t0, pp = t3 - t2, cp = (t4 - t3) + (t2 - t1);
    uint8_t phase = 0;
    if (pp > sp) {
        phase = 1;
        sp = pp;
    }
    if (cp > sp) {
        phase = 2;
    }
    stat(d, bus, t0, phase, st);
    return rv;
}

static int gsl_read(moy_touchdev_t *d, const moy_i2c_t *bus, moy_touch_raw_t *raw, uint8_t *n) {
    uint32_t t0 = bus->us(bus->ctx);
    uint8_t reg = GSL_TOUCH;
    uint8_t b[4 + 4 * MOY_TOUCH_CONTACTS];
    if (bus->write_read(bus->ctx, 0x40, &reg, 1, b, 1) != 0) {
        stat(d, bus, t0, 0, -1);
        return MOY_RAW_NONE;
    }
    if (b[0] == 0) {
        stat(d, bus, t0, 0, 0);
        return MOY_RAW_UP;
    }
    uint8_t cnt = b[0] > MOY_TOUCH_CONTACTS ? MOY_TOUCH_CONTACTS : b[0];
    if (bus->write_read(bus->ctx, 0x40, &reg, 1, b, 4u + 4u * cnt) != 0) {
        stat(d, bus, t0, 1, -1);
        return MOY_RAW_NONE;
    }
    stat(d, bus, t0, 1, b[0]);
    if (b[0] < 1) {
        return MOY_RAW_UP;
    }
    if (cnt > b[0]) {
        cnt = b[0];
    }
    for (uint8_t i = 0; i < cnt; i++) {
        const uint8_t *q = &b[4 + 4 * i];
        raw[i].y = ((q[1] & 0x0F) << 8) | q[0];
        raw[i].x = ((q[3] & 0x0F) << 8) | q[2];
        raw[i].size = MOY_TOUCH_SIZE_NONE;
        raw[i].chip_id = (q[3] >> 4) ? (q[3] >> 4) : MOY_TOUCH_ID_NONE;
    }
    *n = cnt;
    return MOY_RAW_POINT;
}

// Up to two contacts of 6 bytes from `q`, the FT6x36's layout (the AXS15231
// shares it): a lifted one, or one with no event, is none. `ids` reads the
// track id and the size the FT6x36 carries; the AXS has neither.
static int six_byte_points(const uint8_t *q, uint8_t touches, bool ids, moy_touch_raw_t *raw,
                           uint8_t *n) {
    if (touches == 0 || touches > 2) {      // none, or noise
        return MOY_RAW_UP;
    }
    uint8_t k = 0;
    for (uint8_t i = 0; i < touches; i++, q += 6) {
        uint8_t ev = q[0] >> 6;
        if (ev == 1 || ev == 3) {           // lifted, or no event
            continue;
        }
        raw[k].x = ((q[0] & 0x0F) << 8) | q[1];
        raw[k].y = ((q[2] & 0x0F) << 8) | q[3];
        raw[k].size = ids ? (uint16_t)(((q[5] >> 4) << 8) | q[4]) : MOY_TOUCH_SIZE_NONE;
        raw[k].chip_id = ids ? q[2] >> 4 : MOY_TOUCH_ID_NONE;
        k++;
    }
    if (k == 0) {
        return MOY_RAW_UP;
    }
    *n = k;
    return MOY_RAW_POINT;
}

static int axs_pass_read(moy_touchdev_t *d, const moy_i2c_t *bus, moy_touch_raw_t *raw,
                         uint8_t *n) {
    uint32_t t0 = bus->us(bus->ctx);
    uint8_t b[AXS_REPORT];
    int rc = axs_read(d, bus, b);
    stat(d, bus, t0, 0, rc == 0 ? b[0] : -1);
    if (rc != 0 || b[0] != 0) {
        return MOY_RAW_NONE;
    }
    return six_byte_points(&b[2], b[1], false, raw, n);
}

static int ft_pass_read(moy_touchdev_t *d, const moy_i2c_t *bus, moy_touch_raw_t *raw,
                        uint8_t *n) {
    uint32_t t0 = bus->us(bus->ctx);
    uint8_t b[FT_REPORT];
    uint8_t reg = FT_TD_STATUS;
    int rc = bus->write_read(bus->ctx, d->addr, &reg, 1, b, FT_REPORT);
    stat(d, bus, t0, 0, rc == 0 ? b[0] : -1);
    if (rc != 0) {
        return MOY_RAW_NONE;
    }
    return six_byte_points(&b[1], b[0] & 0x0F, true, raw, n);
}

// A report into THE STAGE (moy_drivers.h), under the lock.
static void stage(moy_touchdev_t *d, const moy_touch_raw_t *raw, uint8_t n, bool large) {
    uint8_t at = d->staged;
    if (at > 0 && n == d->staged_n[at - 1]) {
        if (n == 0) {
            return;                     // still up
        }
        if (n == (at > 1 ? d->staged_n[at - 2] : d->fingers)) {
            at--;                       // the last one only moved too
        }
    }
    if (at == MOY_TOUCH_STAGED) {
        if (n != 0) {
            return;                     // the fingers report again after a poll
        }
        at--;
    }
    d->staged = at + 1;
    d->staged_n[at] = n;
    d->staged_large[at] = large;
    memcpy(d->staged_raw[at], raw, n * sizeof(raw[0]));
}

void moy_touchdev_pass(moy_touchdev_t *d, const moy_i2c_t *bus) {
    if (!d->available) {
        if ((d->kind == MOY_TOUCH_AXS || d->kind == MOY_TOUCH_FT6X36)
            && ++d->reprobe >= MOY_TOUCH_REPROBE) {
            d->reprobe = 0;
            moy_touchdev_probe(d, bus);
        }
        return;
    }
    if (!should_read(d, bus)) {
        return;
    }
    d->last_read_ms = bus->ms(bus->ctx);
    moy_touch_raw_t raw[MOY_TOUCH_CONTACTS];
    uint8_t n = 1;
    bool large = false;
    int rv;
    switch (d->kind) {
        case MOY_TOUCH_GT911:
            rv = gt911_read(d, bus, raw, &n, &large);
            break;
        case MOY_TOUCH_GSL3680:
            rv = gsl_read(d, bus, raw, &n);
            break;
        case MOY_TOUCH_FT6X36:
            rv = ft_pass_read(d, bus, raw, &n);
            break;
        default:
            rv = axs_pass_read(d, bus, raw, &n);
            break;
    }
    if (rv == MOY_RAW_NONE) {
        return;
    }
    d->touching = rv == MOY_RAW_POINT;
    MOY_DRV_LOCK(&d->lock);
    stage(d, raw, d->touching ? n : 0, d->touching && large);
    MOY_DRV_UNLOCK(&d->lock);
}

// -- the frame ---------------------------------------------------------------------

// The pointer from the set: the held point follows the primary, and a new
// contact under the pointer is a new press, its edge delivered.
static void pointer_of(moy_touchdev_t *d, int p, uint32_t now, moy_touch_pt_t *out) {
    if (p < 0) {
        d->ptr_id = 0;
        moy_touch_release(&d->held, out);
        return;
    }
    const moy_touch_contact_t *c = &d->set.c[p];
    if (d->ptr_id != c->id && d->held.down) {
        moy_touch_release(&d->held, out);
    }
    d->ptr_id = c->id;
    moy_touch_sample(&d->held, c->x, c->y, now, out);
}

void moy_touchdev_poll(moy_touchdev_t *d, uint32_t now, moy_touch_pt_t *out) {
    if (!d->available) {
        d->held.fresh = true;
        memset(out, 0, sizeof(*out));
        return;
    }
    int rv = MOY_RAW_NONE;
    uint8_t n = 0;
    bool large = false;
    moy_touch_raw_t raw[MOY_TOUCH_CONTACTS];
    MOY_DRV_LOCK(&d->lock);
    if (d->staged != 0) {
        n = d->staged_n[0];
        rv = n != 0 ? MOY_RAW_POINT : MOY_RAW_UP;
        large = d->staged_large[0];
        memcpy(raw, d->staged_raw[0], n * sizeof(raw[0]));
        d->fingers = n;
        d->staged--;
        for (uint8_t i = 0; i < d->staged; i++) {
            d->staged_n[i] = d->staged_n[i + 1];
            d->staged_large[i] = d->staged_large[i + 1];
            memcpy(d->staged_raw[i], d->staged_raw[i + 1], d->staged_n[i] * sizeof(raw[0]));
        }
    }
    MOY_DRV_UNLOCK(&d->lock);
    if (rv == MOY_RAW_POINT) {
        d->raw_x = raw[0].x;
        d->raw_y = raw[0].y;
        d->has_raw = true;
        for (uint8_t i = 0; i < n; i++) {
            moy_touch_map(&d->map, raw[i].x, raw[i].y, &raw[i].x, &raw[i].y);
        }
        d->set_ms = now;
        pointer_of(d, moy_touch_track(&d->set, raw, n, large, now), now, out);
        out->cancel = d->set.cancel && !out->down;
    } else if (rv == MOY_RAW_UP) {
        moy_touch_track(&d->set, NULL, 0, false, now);
        pointer_of(d, -1, now, out);
    } else {
        moy_touch_set_hold(&d->set);
        if (d->set.n && moy_input_ticks_diff(now, d->set_ms) >= d->held.hold_ms) {
            moy_touch_track(&d->set, NULL, 0, false, now);
        }
        moy_touch_hold(&d->held, now, out);
        if (!out->down) {
            d->ptr_id = 0;
        }
    }
}

void moy_ball_take(moy_ball_t *b, uint32_t out[4]) {
    for (int i = 0; i < 4; i++) {
        out[i] = __atomic_exchange_n(&b->counts[i], 0u, __ATOMIC_RELAXED);
    }
}

size_t moy_touchdev_sizeof(void) {
    return sizeof(moy_touchdev_t);
}
