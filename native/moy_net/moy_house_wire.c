// moy_house_wire: moy_house_wire.h.

#include "moy_house_wire.h"

#include <stdio.h>
#include <string.h>

#include "monocypher.h"
#include "moy_codec.h"
#include "moy_seal.h"
#include "moy_sha256.h"

// The messages, by the number the protocol gives each.
enum {
    T_HELLO = 1, T_HELLO_IS = 2, T_BYE = 5, T_BYE_IS = 6, T_PING = 7, T_PING_IS = 8, T_INFO = 9,
    T_INFO_IS = 10, T_LIST = 11, T_LIST_LIGHT = 15, T_LIST_DONE = 19, T_STATES = 20,
    T_LIGHT_IS = 24, T_LIGHT = 32, T_LIST_ACTION = 41, T_ACTION = 42, T_LIST_PLAYER = 63,
    T_PLAYER_IS = 64, T_PLAYER = 65,
};
#define KEY_SPEAKER 1u
#define KEY_SCREEN 2u
#define KEY_MESSAGE 3u
#define API_MAJOR 1u
#define API_MINOR 14u                   // what the messages below were written for
#define COLOR_BRIGHTNESS 3u
// Pause, volume, mute, play an address, stop, play, browse, announce.
#define PLAYER_CAN (1u | 4u | 8u | 512u | 4096u | 16384u | 131072u | 1048576u)

// -- the handshake -------------------------------------------------------------------

static const char NOISE[] = "Noise_NNpsk0_25519_ChaChaPoly_SHA256";
static const uint8_t PROLOGUE[14] = "NoiseAPIInit\0";

typedef struct {
    uint8_t ck[32], h[32], k[32];
} noise_t;

static void mix_hash(noise_t *s, const void *p, size_t n) {
    moy_sha256_t c;
    moy_sha256_init(&c);
    moy_sha256_update(&c, s->h, 32);
    moy_sha256_update(&c, p, n);
    moy_sha256_final(&c, s->h);
}

// HKDF of `ck` over `p`: the second output, and the third where `c` takes it,
// the first the new `ck`.
static void mix(uint8_t ck[32], const uint8_t *p, size_t n, uint8_t b[32], uint8_t *c) {
    uint8_t t[32], m[33];
    moy_seal_hmac(ck, 32, p, n, t);
    m[0] = 1;
    moy_seal_hmac(t, 32, m, 1, ck);
    memcpy(m, ck, 32);
    m[32] = 2;
    moy_seal_hmac(t, 32, m, 33, b);
    if (c != NULL) {
        memcpy(m, b, 32);
        m[32] = 3;
        moy_seal_hmac(t, 32, m, 33, c);
    }
    crypto_wipe(t, sizeof t);
    crypto_wipe(m, sizeof m);
}

static void nonce_of(uint64_t n, uint8_t out[12]) {
    memset(out, 0, 4);
    for (int i = 0; i < 8; i++) {
        out[4 + i] = (uint8_t)(n >> (8 * i));
    }
}

static void lock(const uint8_t k[32], uint64_t n, const uint8_t *ad, size_t an, uint8_t *p,
                 size_t pn, uint8_t tag[16]) {
    crypto_aead_ctx c;
    uint8_t nonce[12];
    nonce_of(n, nonce);
    crypto_aead_init_ietf(&c, k, nonce);
    crypto_aead_write(&c, p, tag, ad, an, p, pn);
    crypto_wipe(&c, sizeof c);
}

static int unlock(const uint8_t k[32], uint64_t n, const uint8_t *ad, size_t an, uint8_t *p,
                  size_t pn, const uint8_t tag[16]) {
    crypto_aead_ctx c;
    uint8_t nonce[12];
    nonce_of(n, nonce);
    crypto_aead_init_ietf(&c, k, nonce);
    int rc = crypto_aead_read(&c, p, tag, ad, an, p, pn);
    crypto_wipe(&c, sizeof c);
    return rc;
}

int moy_house_shake(const uint8_t psk[MOY_HOUSE_KEY], uint8_t eph[MOY_HOUSE_KEY],
                    const uint8_t *p, size_t n, uint8_t out[MOY_HOUSE_ANSWER],
                    moy_house_keys_t *k) {
    noise_t s;
    uint8_t t[32], none[1] = { 0 };
    int rc = -1;
    if (n < 48u) {                      // its key and a tag; what it says besides is nothing to us
        return -1;
    }
    moy_sha256_t c;
    moy_sha256_init(&c);
    moy_sha256_update(&c, NOISE, sizeof NOISE - 1u);
    moy_sha256_final(&c, s.h);
    memcpy(s.ck, s.h, 32);
    mix_hash(&s, PROLOGUE, sizeof PROLOGUE);
    // -> psk, e
    mix(s.ck, psk, MOY_HOUSE_KEY, t, s.k);
    mix_hash(&s, t, 32);
    mix_hash(&s, p, 32);
    mix(s.ck, p, 32, s.k, NULL);
    if (n == 48u && unlock(s.k, 0, s.h, 32, none, 0, p + 32) == 0) {
        mix_hash(&s, p + 32, 16);
        // <- e, ee
        crypto_x25519_public_key(out, eph);
        mix_hash(&s, out, 32);
        mix(s.ck, out, 32, s.k, NULL);
        crypto_x25519(t, eph, p);
        uint8_t any = 0;
        for (int i = 0; i < 32; i++) {
            any |= t[i];
        }
        if (any != 0) {                 // a point of low order shares nothing
            mix(s.ck, t, 32, s.k, NULL);
            lock(s.k, 0, s.h, 32, none, 0, out + 32);
            mix(s.ck, none, 0, k->wk, NULL);
            memcpy(k->rk, s.ck, 32);    // the initiator's first, ours the second
            k->rn = k->wn = 0;
            rc = 0;
        }
    }
    crypto_wipe(&s, sizeof s);
    crypto_wipe(t, sizeof t);
    crypto_wipe(eph, MOY_HOUSE_KEY);
    return rc;
}

int moy_house_unseal(moy_house_keys_t *k, uint8_t *body, size_t n, uint8_t **m, size_t *mn) {
    if (n < 4u + MOY_HOUSE_TAG) {
        return -1;
    }
    size_t pn = n - MOY_HOUSE_TAG;
    if (unlock(k->rk, k->rn, NULL, 0, body, pn, body + pn) != 0) {
        return -1;
    }
    k->rn++;
    size_t len = (size_t)body[2] << 8 | body[3];
    if (len > pn - 4u) {
        return -1;
    }
    *m = body + 4;
    *mn = len;
    return body[0] << 8 | body[1];
}

// -- protocol buffers out ------------------------------------------------------------

static void byte(moy_house_out_t *o, uint8_t b) {
    if (o->n < o->cap) {
        o->p[o->n++] = b;
    } else {
        o->over = true;
    }
}

static void bytes(moy_house_out_t *o, const void *p, size_t n) {
    if (n <= o->cap - o->n) {
        memcpy(o->p + o->n, p, n);
        o->n += n;
    } else {
        o->over = true;
    }
}

static void varint(moy_house_out_t *o, uint32_t v) {
    while (v > 0x7fu) {
        byte(o, (uint8_t)(v | 0x80u));
        v >>= 7;
    }
    byte(o, (uint8_t)v);
}

static void number(moy_house_out_t *o, uint32_t f, uint32_t v) {
    if (v != 0) {                       // a 0 goes unsaid
        varint(o, f << 3);
        varint(o, v);
    }
}

static void fixed(moy_house_out_t *o, uint32_t f, uint32_t v) {
    varint(o, f << 3 | 5u);
    for (int i = 0; i < 4; i++) {
        byte(o, (uint8_t)(v >> (8 * i)));
    }
}

static void share(moy_house_out_t *o, uint32_t f, unsigned hundredths) {
    float v = (float)hundredths / 100.0f;
    uint32_t u;
    memcpy(&u, &v, 4);
    fixed(o, f, u);
}

static void text(moy_house_out_t *o, uint32_t f, const char *s) {
    size_t n = strlen(s);
    if (n > 0) {
        varint(o, f << 3 | 2u);
        varint(o, (uint32_t)n);
        bytes(o, s, n);
    }
}

// A message inside another, under 128 bytes: its length written at end().
static size_t inner(moy_house_out_t *o, uint32_t f) {
    varint(o, f << 3 | 2u);
    byte(o, 0);
    return o->n;
}

static void inner_end(moy_house_out_t *o, size_t at) {
    if (!o->over && o->n - at < 128u) {
        o->p[at - 1] = (uint8_t)(o->n - at);
    } else {
        o->over = true;
    }
}

// A message's place in `o`, its head and seal round it at the end: one that
// does not fit is taken back whole.
static size_t begin(moy_house_out_t *o) {
    size_t at = o->n;
    if (o->over || o->cap - o->n < MOY_HOUSE_ROOM) {
        o->over = true;
        return at;
    }
    o->n += MOY_HOUSE_HEAD + 4u;
    return at;
}

static void end(moy_house_keys_t *k, moy_house_out_t *o, size_t at, int type) {
    size_t body = at + MOY_HOUSE_HEAD;
    if (o->over || o->cap - o->n < MOY_HOUSE_TAG || o->n - body > 0xffffu - MOY_HOUSE_TAG) {
        o->over = true;
        o->n = at;
        return;
    }
    size_t mn = o->n - body - 4u, bn = o->n - body + MOY_HOUSE_TAG;
    o->p[at] = 1;
    o->p[at + 1] = (uint8_t)(bn >> 8);
    o->p[at + 2] = (uint8_t)bn;
    o->p[body] = (uint8_t)(type >> 8);
    o->p[body + 1] = (uint8_t)type;
    o->p[body + 2] = (uint8_t)(mn >> 8);
    o->p[body + 3] = (uint8_t)mn;
    lock(k->wk, k->wn++, NULL, 0, o->p + body, mn + 4u, o->p + o->n);
    o->n += MOY_HOUSE_TAG;
}

static void empty(moy_house_keys_t *k, moy_house_out_t *o, int type) {
    end(k, o, begin(o), type);
}

size_t moy_house_hello(uint8_t *out, size_t cap, const moy_house_is_t *is) {
    size_t nn = strlen(is->name) + 1u, mn = strlen(is->mac) + 1u;
    if (cap < 1u + nn + mn) {
        return 0;
    }
    out[0] = 1;
    memcpy(out + 1, is->name, nn);
    memcpy(out + 1 + nn, is->mac, mn);
    return 1u + nn + mn;
}

static void info(moy_house_keys_t *k, moy_house_out_t *o, const moy_house_is_t *is) {
    char mac[18] = "";
    if (strlen(is->mac) == 12u) {
        const char *m = is->mac;
        snprintf(mac, sizeof mac, "%.2s:%.2s:%.2s:%.2s:%.2s:%.2s", m, m + 2, m + 4, m + 6, m + 8,
                 m + 10);
    }
    size_t at = begin(o);
    text(o, 2, is->name);
    text(o, 3, mac);
    text(o, 4, is->version);
    text(o, 6, is->board);
    text(o, 12, "Moybyte");
    text(o, 13, is->title);
    number(o, 19, 1);                   // it seals
    number(o, 27, 1);                   // it dials
    end(k, o, at, T_INFO_IS);
}

static void list(moy_house_keys_t *k, moy_house_out_t *o, const moy_house_is_t *is) {
    size_t at, in;
    if (is->things & MOY_HOUSE_SPEAKER) {
        at = begin(o);
        text(o, 1, "speaker");
        fixed(o, 2, KEY_SPEAKER);
        text(o, 3, "Speaker");
        number(o, 8, 1);
        for (uint32_t purpose = 0; purpose < 2u; purpose++) {   // music, an announcement
            in = inner(o, 9);
            text(o, 1, "mp3");
            number(o, 2, is->rate);
            number(o, 3, is->channels);
            number(o, 4, purpose);
            inner_end(o, in);
        }
        number(o, 11, PLAYER_CAN);
        end(k, o, at, T_LIST_PLAYER);
    }
    if (is->things & MOY_HOUSE_SCREEN) {
        at = begin(o);
        text(o, 1, "screen");
        fixed(o, 2, KEY_SCREEN);
        text(o, 3, "Screen");
        in = inner(o, 12);
        varint(o, COLOR_BRIGHTNESS);
        inner_end(o, in);
        end(k, o, at, T_LIST_LIGHT);
    }
    if (is->things & MOY_HOUSE_MESSAGE) {
        static const char *const ARGS[] = { "title", "message" };
        at = begin(o);
        text(o, 1, "show_message");
        fixed(o, 2, KEY_MESSAGE);
        for (int i = 0; i < 2; i++) {
            in = inner(o, 3);
            text(o, 1, ARGS[i]);
            number(o, 2, 3);            // a text
            inner_end(o, in);
        }
        end(k, o, at, T_LIST_ACTION);
    }
    empty(k, o, T_LIST_DONE);
}

void moy_house_states(moy_house_keys_t *k, moy_house_out_t *o, const moy_house_is_t *is) {
    if (is->things & MOY_HOUSE_SPEAKER) {
        size_t at = begin(o);
        fixed(o, 1, KEY_SPEAKER);
        number(o, 2, is->play);
        share(o, 3, is->volume);
        number(o, 4, is->muted);
        end(k, o, at, T_PLAYER_IS);
    }
    if (is->things & MOY_HOUSE_SCREEN) {
        size_t at = begin(o);
        fixed(o, 1, KEY_SCREEN);
        number(o, 2, is->lit);
        share(o, 3, is->light);
        number(o, 11, COLOR_BRIGHTNESS);
        end(k, o, at, T_LIGHT_IS);
    }
}

void moy_house_ping(moy_house_keys_t *k, moy_house_out_t *o) {
    empty(k, o, T_PING);
}

void moy_house_bye(moy_house_keys_t *k, moy_house_out_t *o) {
    empty(k, o, T_BYE);
}

// -- protocol buffers in ---------------------------------------------------------------

typedef struct {
    const uint8_t *p, *end;
} span_t;

typedef struct {
    uint32_t f, wire;
    uint64_t v;                         // a varint's, a fixed one's
    const uint8_t *s;                   // a text's or a message's bytes
    size_t n;
} field_t;

static bool take(span_t *s, uint64_t *v) {
    *v = 0;
    for (int i = 0; i < 64; i += 7) {
        if (s->p == s->end) {
            return false;
        }
        uint8_t b = *s->p++;
        *v |= (uint64_t)(b & 0x7fu) << i;
        if (!(b & 0x80u)) {
            return true;
        }
    }
    return false;
}

// 1 and the next field, 0 at the end, -1 for bytes that do not read.
static int next(span_t *s, field_t *f) {
    uint64_t v;
    if (s->p == s->end) {
        return 0;
    }
    if (!take(s, &v) || (v >> 3) == 0 || (v >> 3) > 0xffffu) {
        return -1;
    }
    memset(f, 0, sizeof *f);
    f->f = (uint32_t)(v >> 3);
    f->wire = (uint32_t)(v & 7u);
    size_t left, k;
    switch (f->wire) {
        case 0:
            return take(s, &f->v) ? 1 : -1;
        case 1: case 5:
            left = (size_t)(s->end - s->p);
            k = f->wire == 1u ? 8 : 4;
            if (left < k) {
                return -1;
            }
            for (size_t i = 0; i < k; i++) {
                f->v |= (uint64_t)s->p[i] << (8u * i);
            }
            s->p += k;
            return 1;
        case 2:
            if (!take(s, &v) || v > (uint64_t)(s->end - s->p)) {
                return -1;
            }
            f->s = s->p;
            f->n = (size_t)v;
            s->p += f->n;
            return 1;
        default:
            return -1;
    }
}

// A text field into `out`: false for another kind, one that does not fit, or
// one with a control byte in it; a line's end is a space.
static bool text_of(const field_t *f, char *out, size_t cap) {
    if (f->wire != 2u || f->n >= cap) {
        return false;
    }
    for (size_t i = 0; i < f->n; i++) {
        uint8_t c = f->s[i];
        if (c == '\n' || c == '\r' || c == '\t') {
            c = ' ';
        }
        if (c < ' ' || c == 127u) {
            return false;
        }
        out[i] = (char)c;
    }
    out[f->n] = 0;
    return moy_utf8_valid(out, f->n);
}

// A float field of 0..1 as hundredths, -1 for no such number.
static int hundredths(const field_t *f) {
    uint32_t u = (uint32_t)f->v;
    float v;
    memcpy(&v, &u, 4);
    if (f->wire != 5u || !(v >= 0.0f && v <= 1.0f)) {
        return -1;
    }
    return (int)(v * 100.0f + 0.5f);
}

int moy_house_answer(moy_house_keys_t *k, moy_house_out_t *o, const moy_house_is_t *is, int type,
                     const uint8_t *m, size_t n, uint32_t *seen, char version[MOY_HOUSE_NAME]) {
    span_t s = { m, m + n };
    field_t f;
    size_t at;
    switch (type) {
        case T_HELLO:
            while (next(&s, &f) > 0) {
                if (f.f == 1u && !text_of(&f, version, MOY_HOUSE_NAME)) {
                    version[0] = 0;
                } else if (f.f == 4u && f.wire == 0u && f.v != 0) {
                    *seen |= MOY_HOUSE_SDIALS;
                }
            }
            *seen |= MOY_HOUSE_SHELLO;
            at = begin(o);
            number(o, 1, API_MAJOR);
            number(o, 2, API_MINOR);
            text(o, 3, "Moybyte");
            text(o, 4, is->name);
            end(k, o, at, T_HELLO_IS);
            return 1;
        case T_PING:
            empty(k, o, T_PING_IS);
            return 1;
        case T_PING_IS:
            return 1;
        case T_BYE:
            *seen |= MOY_HOUSE_SBYE;
            empty(k, o, T_BYE_IS);
            return 1;
        case T_BYE_IS:
            *seen |= MOY_HOUSE_SBYE;
            return 1;
        case T_INFO:
            info(k, o, is);
            return 1;
        case T_LIST:
            list(k, o, is);
            return 1;
        case T_STATES:
            *seen |= MOY_HOUSE_SSTATES;
            moy_house_states(k, o, is);
            return 1;
        default:
            return 0;
    }
}

// -- a wish --------------------------------------------------------------------------

static int player(span_t s, moy_house_wish_t *w) {
    // The protocol's play, pause, stop, mute, unmute.
    static const uint8_t KIND[] = { MOY_HOUSE_WRESUME, MOY_HOUSE_WPAUSE, MOY_HOUSE_WSTOP,
                                    MOY_HOUSE_WMUTE, MOY_HOUSE_WMUTE };
    enum { MUTE = 3 };
    field_t f;
    int rc, volume = -1, n = 0;
    uint64_t command = 0, key = 0;
    bool does = false, url = false, says = false;
    while ((rc = next(&s, &f)) > 0) {
        switch (f.f) {
            case 1: key = f.v; break;
            case 2: does = f.v != 0; break;
            case 3: command = f.v; break;
            case 5: volume = hundredths(&f); break;
            case 7: url = text_of(&f, w[0].text, sizeof w[0].text) && f.n > 0; break;
            case 9: says = f.v != 0; break;
            default: break;
        }
    }
    if (rc < 0 || key != KEY_SPEAKER) {
        return 0;
    }
    if (url) {
        w[n].a = says;
        w[n++].kind = MOY_HOUSE_WPLAY;
    }
    if (volume >= 0) {
        w[n].a = (int16_t)volume;
        w[n++].kind = MOY_HOUSE_WVOLUME;
    }
    if (does && command < sizeof KIND) {
        w[n].a = command == MUTE;
        w[n++].kind = KIND[command];
    }
    return n;
}

static int light(span_t s, moy_house_wish_t *w) {
    field_t f;
    int rc, level = -1;
    uint64_t key = 0;
    bool on = false, has_on = false, has_level = false;
    while ((rc = next(&s, &f)) > 0) {
        switch (f.f) {
            case 1: key = f.v; break;
            case 2: has_on = f.v != 0; break;
            case 3: on = f.v != 0; break;
            case 4: has_level = f.v != 0; break;
            case 5: level = hundredths(&f); break;
            default: break;
        }
    }
    w->a = has_on ? on : -1;
    w->b = (int16_t)(has_level ? level : -1);
    if (rc < 0 || key != KEY_SCREEN || (w->a < 0 && w->b < 0)) {
        return 0;
    }
    w->kind = MOY_HOUSE_WLIGHT;
    return 1;
}

// One argument of an action, its text into `out`, as much of it as fits.
static bool argument(const field_t *a, char *out, size_t cap) {
    if (a->wire != 2u) {
        return false;
    }
    span_t s = { a->s, a->s + a->n };
    field_t f;
    int rc;
    out[0] = 0;
    while ((rc = next(&s, &f)) > 0) {
        if (f.f == 4u && f.wire == 2u && f.n >= cap) {
            f.n = moy_utf8_whole(f.s, cap - 1u);
        }
        if (f.f == 4u && !text_of(&f, out, cap)) {
            return false;
        }
    }
    return rc == 0;
}

static int say(span_t s, moy_house_wish_t *w) {
    field_t f;
    int rc, args = 0;
    uint64_t key = 0;
    while ((rc = next(&s, &f)) > 0) {
        if (f.f == 1u) {
            key = f.v;
        } else if (f.f == 2u) {
            bool ok = args == 0 ? argument(&f, w->title, sizeof w->title)
                                : args == 1 && argument(&f, w->text, MOY_HOUSE_TEXT);
            if (!ok) {
                return 0;
            }
            args++;
        }
    }
    if (rc < 0 || key != KEY_MESSAGE || (w->title[0] == 0 && w->text[0] == 0)) {
        return 0;
    }
    w->kind = MOY_HOUSE_WSAY;
    return 1;
}

int moy_house_wishes(const moy_house_is_t *is, int type, const uint8_t *m, size_t n,
                     moy_house_wish_t w[MOY_HOUSE_WISHES]) {
    span_t s = { m, m + n };
    memset(w, 0, MOY_HOUSE_WISHES * sizeof *w);
    if (type == T_PLAYER && (is->things & MOY_HOUSE_SPEAKER)) {
        return player(s, w);
    }
    if (type == T_LIGHT && (is->things & MOY_HOUSE_SCREEN)) {
        return light(s, w);
    }
    if (type == T_ACTION && (is->things & MOY_HOUSE_MESSAGE)) {
        return say(s, w);
    }
    return 0;
}
