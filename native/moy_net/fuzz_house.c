// moy_house_wire under the sanitizers, with the client's end of the protocol
// here: the handshake with the right key, another and a changed byte; every
// question answered in frames the client can open; wishes built, mutated, cut
// and random, each span copied to a buffer of its exact size, so a read past
// one is caught.
//
//   cc -std=c99 -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=all \
//      -I native/moy_net -I native/moy_spine \
//      native/moy_net/fuzz_house.c native/moy_net/moy_house_wire.c native/moy_net/monocypher/monocypher.c \
//      native/moy_spine/moy_sha256.c -o fuzz_house
//   ./fuzz_house SEED ROUNDS

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_house_wire.h"
#include "moy_seal.h"
#include "moy_sha256.h"
#include "monocypher.h"

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #x); \
                                  abort(); } } while (0)

static uint32_t s_rnd;

static uint32_t rnd(uint32_t n) {
    s_rnd = s_rnd * 1664525u + 1013904223u;
    return (s_rnd >> 8) % n;
}

static void noise(uint8_t *p, size_t n) {
    for (size_t i = 0; i < n; i++) {
        p[i] = (uint8_t)rnd(256);
    }
}

void moy_seal_hmac(const uint8_t *key, size_t kn, const void *p, size_t n, uint8_t out[32]) {
    uint8_t pad[64] = { 0 };
    moy_sha256_t c;
    CHECK(kn <= sizeof pad);
    memcpy(pad, key, kn);
    for (int i = 0; i < 64; i++) {
        pad[i] ^= 0x36;
    }
    moy_sha256_init(&c);
    moy_sha256_update(&c, pad, 64);
    moy_sha256_update(&c, p, n);
    moy_sha256_final(&c, out);
    for (int i = 0; i < 64; i++) {
        pad[i] ^= 0x36 ^ 0x5c;
    }
    moy_sha256_init(&c);
    moy_sha256_update(&c, pad, 64);
    moy_sha256_update(&c, out, 32);
    moy_sha256_final(&c, out);
}

// -- the client's end ------------------------------------------------------------------

typedef struct {
    uint8_t ck[32], h[32], k[32], e[32];
} client_t;

static void hash(client_t *c, const void *p, size_t n) {
    moy_sha256_t s;
    moy_sha256_init(&s);
    moy_sha256_update(&s, c->h, 32);
    moy_sha256_update(&s, p, n);
    moy_sha256_final(&s, c->h);
}

static void hkdf(uint8_t ck[32], const uint8_t *p, size_t n, uint8_t out[3][32]) {
    uint8_t t[32], m[33];
    moy_seal_hmac(ck, 32, p, n, t);
    for (int i = 0; i < 3; i++) {
        size_t mn = i ? 32 : 0;
        if (i) {
            memcpy(m, out[i - 1], 32);
        }
        m[mn] = (uint8_t)(i + 1);
        moy_seal_hmac(t, 32, m, mn + 1, out[i]);
    }
    memcpy(ck, out[0], 32);
}

static void aead(crypto_aead_ctx *a, const uint8_t k[32], uint64_t n) {
    uint8_t nonce[12] = { 0 };
    memcpy(nonce + 4, &n, 8);           // a little-endian host
    crypto_aead_init_ietf(a, k, nonce);
}

static void hello(client_t *c, const uint8_t psk[32], uint8_t out[48]) {
    uint8_t o[3][32];
    crypto_aead_ctx a;
    moy_sha256_t s;
    moy_sha256_init(&s);
    moy_sha256_update(&s, "Noise_NNpsk0_25519_ChaChaPoly_SHA256", 36);
    moy_sha256_final(&s, c->h);
    memcpy(c->ck, c->h, 32);
    hash(c, "NoiseAPIInit\0\0", 14);
    hkdf(c->ck, psk, 32, o);
    hash(c, o[1], 32);
    noise(c->e, 32);
    crypto_x25519_public_key(out, c->e);
    hash(c, out, 32);
    hkdf(c->ck, out, 32, o);
    aead(&a, o[1], 0);
    crypto_aead_write(&a, out, out + 32, c->h, 32, out, 0);
    hash(c, out + 32, 16);
}

static int shaken(client_t *c, const uint8_t in[48], moy_house_keys_t *k) {
    uint8_t o[3][32], dh[32];
    crypto_aead_ctx a;
    hash(c, in, 32);
    hkdf(c->ck, in, 32, o);
    crypto_x25519(dh, c->e, in);
    hkdf(c->ck, dh, 32, o);
    aead(&a, o[1], 0);
    if (crypto_aead_read(&a, dh, in + 32, c->h, 32, in, 0) != 0) {
        return -1;
    }
    hkdf(c->ck, dh, 0, o);
    memcpy(k->wk, o[0], 32);
    memcpy(k->rk, o[1], 32);
    k->rn = k->wn = 0;
    return 0;
}

// The frames in `o` opened by the client: how many of `type`, or of any for 0.
static int count(moy_house_keys_t *k, const moy_house_out_t *o, int type) {
    int n = 0;
    CHECK(!o->over);
    for (size_t at = 0; at < o->n;) {
        CHECK(o->n - at >= MOY_HOUSE_HEAD && o->p[at] == 1);
        size_t bn = (size_t)o->p[at + 1] << 8 | o->p[at + 2], mn;
        CHECK(bn <= o->n - at - MOY_HOUSE_HEAD);
        uint8_t *m;
        int t = moy_house_unseal(k, o->p + at + MOY_HOUSE_HEAD, bn, &m, &mn);
        CHECK(t > 0 && mn == bn - 4 - MOY_HOUSE_TAG);
        n += type == 0 || t == type;
        at += MOY_HOUSE_HEAD + bn;
    }
    return n;
}

// -- messages the client builds --------------------------------------------------------

typedef struct {
    uint8_t p[2048];
    size_t n;
} buf_t;

static void var(buf_t *b, uint64_t v) {
    do {
        b->p[b->n++] = (uint8_t)((v & 0x7f) | (v > 0x7f ? 0x80 : 0));
        v >>= 7;
    } while (v);
}

static void num(buf_t *b, uint32_t f, uint64_t v) {
    var(b, f << 3);
    var(b, v);
}

static void fix(buf_t *b, uint32_t f, const void *v) {
    var(b, f << 3 | 5);
    memcpy(b->p + b->n, v, 4);
    b->n += 4;
}

static void str(buf_t *b, uint32_t f, const void *s, size_t n) {
    var(b, f << 3 | 2);
    var(b, n);
    memcpy(b->p + b->n, s, n);
    b->n += n;
}

static int wishes(const moy_house_is_t *is, int type, const buf_t *b, moy_house_wish_t *w) {
    uint8_t *p = malloc(b->n ? b->n : 1);
    memcpy(p, b->p, b->n);
    int n = moy_house_wishes(is, type, p, b->n, w);
    CHECK(n >= 0 && n <= MOY_HOUSE_WISHES);
    for (int i = 0; i < n; i++) {
        CHECK(w[i].kind >= MOY_HOUSE_WPLAY && w[i].kind <= MOY_HOUSE_WSAY);
        CHECK(w[i].a >= -1 && w[i].a <= 100 && w[i].b >= -1 && w[i].b <= 100);
        CHECK(memchr(w[i].title, 0, sizeof w[i].title) && memchr(w[i].text, 0, sizeof w[i].text));
    }
    free(p);
    return n;
}

static void known(const moy_house_is_t *is) {
    static const uint32_t ONE = 1, TWO = 2, THREE = 3;
    static const float HALF = 0.5f, FAR = 7.0f;
    const char *url = "http://10.0.0.2:8123/api/tts_proxy/a.mp3";
    moy_house_wish_t w[MOY_HOUSE_WISHES];
    buf_t b = { .n = 0 };
    fix(&b, 1, &ONE);
    num(&b, 4, 1);
    fix(&b, 5, &HALF);
    num(&b, 6, 1);
    str(&b, 7, url, strlen(url));
    num(&b, 8, 1);
    num(&b, 9, 1);
    CHECK(wishes(is, 65, &b, w) == 2);
    CHECK(w[0].kind == MOY_HOUSE_WPLAY && w[0].a == 1 && strcmp(w[0].text, url) == 0);
    CHECK(w[1].kind == MOY_HOUSE_WVOLUME && w[1].a == 50);
    static const uint8_t KIND[] = { MOY_HOUSE_WRESUME, MOY_HOUSE_WPAUSE, MOY_HOUSE_WSTOP,
                                    MOY_HOUSE_WMUTE, MOY_HOUSE_WMUTE };
    for (uint32_t c = 0; c < 7; c++) {
        b.n = 0;
        fix(&b, 1, &ONE);
        num(&b, 2, 1);
        num(&b, 3, c);
        int n = wishes(is, 65, &b, w);
        CHECK(n == (c < 5) && (n == 0 || (w[0].kind == KIND[c] && w[0].a == (c == 3))));
    }
    b.n = 0;
    fix(&b, 1, &TWO);
    num(&b, 2, 1);
    num(&b, 3, 0);
    CHECK(wishes(is, 32, &b, w) == 1);
    CHECK(w[0].kind == MOY_HOUSE_WLIGHT && w[0].a == 0 && w[0].b == -1);
    num(&b, 4, 1);
    fix(&b, 5, &HALF);
    CHECK(wishes(is, 32, &b, w) == 1 && w[0].b == 50);
    fix(&b, 5, &FAR);
    CHECK(wishes(is, 32, &b, w) == 1 && w[0].b == -1);
    b.n = 0;
    fix(&b, 1, &THREE);
    buf_t a = { .n = 0 };
    str(&a, 4, "Door", 4);
    str(&b, 2, a.p, a.n);
    a.n = 0;
    str(&a, 4, "Someone\nrang", 12);
    str(&b, 2, a.p, a.n);
    CHECK(wishes(is, 42, &b, w) == 1 && w[0].kind == MOY_HOUSE_WSAY);
    CHECK(strcmp(w[0].title, "Door") == 0 && strcmp(w[0].text, "Someone rang") == 0);
    moy_house_is_t none = *is;
    none.things = 0;
    CHECK(wishes(&none, 42, &b, w) == 0);
}

static void any(const moy_house_is_t *is) {
    static const int TYPES[] = { 32, 42, 65, 1 };
    moy_house_wish_t w[MOY_HOUSE_WISHES];
    int type = TYPES[rnd(4)];
    buf_t b = { .n = 0 };
    if (rnd(4) == 0) {
        b.n = rnd(200);
        noise(b.p, b.n);
    } else {
        uint32_t key = 1 + rnd(3), bits;
        fix(&b, 1, &key);
        for (int i = (int)rnd(10); i > 0; i--) {
            uint32_t f = 1 + rnd(12);
            uint8_t t[700];
            size_t n = rnd(8) ? rnd(80) : rnd(sizeof t - 8);
            float v = (float)rnd(200) / 100.0f;
            switch (rnd(4)) {
                case 0: num(&b, f, rnd(3) ? rnd(6) : (uint64_t)rnd(1u << 24) << 40); break;
                case 1: memcpy(&bits, &v, 4); bits ^= rnd(9) ? 0 : 0xff800000u; fix(&b, f, &bits);
                    break;
                default:
                    for (size_t k = 0; k < n; k++) {
                        t[k] = (uint8_t)(32 + rnd(90));
                    }
                    if (n > 4 && rnd(2)) {      // an argument: field 4, a text that fits
                        t[0] = 4 << 3 | 2;
                        t[1] = (uint8_t)((n - 2) & 0x7f);
                    }
                    if (b.n + n + 16 < sizeof b.p) {
                        str(&b, f, t, n);
                    }
            }
            if (b.n > sizeof b.p - 32) {
                break;
            }
        }
        if (rnd(2)) {
            b.p[rnd((uint32_t)b.n)] ^= (uint8_t)(1u << rnd(8));
        }
        if (rnd(3) == 0) {
            b.n = rnd((uint32_t)b.n + 1);
        }
    }
    wishes(is, type, &b, w);
    // The same bytes as a question.
    moy_house_keys_t k = { .wn = 0 };
    uint8_t room[1400];
    moy_house_out_t o = { room, 0, rnd(sizeof room + 1), false };
    char version[MOY_HOUSE_NAME] = "";
    uint32_t seen = 0;
    uint8_t *p = malloc(b.n ? b.n : 1);
    memcpy(p, b.p, b.n);
    moy_house_answer(&k, &o, is, (int)rnd(70), p, b.n, &seen, version);
    CHECK(o.n <= o.cap && memchr(version, 0, sizeof version) != NULL);
    free(p);
}

static void session(const moy_house_is_t *is) {
    uint8_t psk[32], other[32], eph[32], m1[48], m2[48];
    moy_house_keys_t dev, cli;
    client_t c;
    noise(psk, 32);
    noise(other, 32);
    noise(eph, 32);
    hello(&c, psk, m1);
    int how = (int)rnd(4);
    if (how == 1) {
        m1[rnd(31)] ^= 1;               // not the point's top bit, which x25519 passes over
    } else if (how == 2) {
        memcpy(psk, other, 32);
    }
    size_t n = how == 3 ? rnd(48) : 48;
    uint8_t *p = malloc(n ? n : 1);
    memcpy(p, m1, n);
    int rc = moy_house_shake(psk, eph, p, n, m2, &dev);
    free(p);
    CHECK((rc == 0) == (how == 0));
    if (rc != 0) {
        return;
    }
    CHECK(shaken(&c, m2, &cli) == 0);
    static const struct { int ask, answer, frames; } ASKS[] = {
        { 1, 2, 1 }, { 9, 10, 1 }, { 11, 19, 4 }, { 20, 64, 2 }, { 7, 8, 1 }, { 5, 6, 1 },
    };
    uint8_t room[1400];
    char version[MOY_HOUSE_NAME] = "";
    uint32_t seen = 0;
    for (size_t i = 0; i < sizeof ASKS / sizeof ASKS[0]; i++) {
        buf_t b = { .n = 0 };
        if (ASKS[i].ask == 1) {
            str(&b, 1, "Home Assistant 2026.12.4", 24);
            num(&b, 4, 1);
        }
        moy_house_out_t o = { room, 0, sizeof room, false };
        CHECK(moy_house_answer(&dev, &o, is, ASKS[i].ask, b.p, b.n, &seen, version) == 1);
        moy_house_keys_t at = cli;
        uint8_t copy[sizeof room];
        memcpy(copy, room, o.n);
        CHECK(count(&cli, &o, ASKS[i].answer) == 1);
        memcpy(room, copy, o.n);
        CHECK(count(&at, &o, 0) == ASKS[i].frames);
    }
    CHECK(seen == (MOY_HOUSE_SHELLO | MOY_HOUSE_SDIALS | MOY_HOUSE_SSTATES | MOY_HOUSE_SBYE));
    CHECK(strcmp(version, "Home Assistant 2026.12.4") == 0);
    // A sealed body changed, cut or played again does not open.
    moy_house_out_t o = { room, 0, sizeof room, false };
    moy_house_ping(&cli, &o);
    uint8_t *m, *body = malloc(o.n);
    size_t mn, bn = o.n - MOY_HOUSE_HEAD;
    memcpy(body, room + MOY_HOUSE_HEAD, bn);
    if (rnd(2)) {
        body[rnd((uint32_t)bn)] ^= 4;
        CHECK(moy_house_unseal(&dev, body, bn, &m, &mn) < 0);
    } else if (rnd(2)) {
        CHECK(moy_house_unseal(&dev, body, rnd((uint32_t)bn), &m, &mn) < 0);
    } else {
        CHECK(moy_house_unseal(&dev, body, bn, &m, &mn) == 7 && mn == 0);
        memcpy(body, room + MOY_HOUSE_HEAD, bn);
        CHECK(moy_house_unseal(&dev, body, bn, &m, &mn) < 0);
    }
    free(body);
}

int main(int argc, char **argv) {
    s_rnd = argc > 1 ? (uint32_t)atoi(argv[1]) : 1;
    int rounds = argc > 2 ? atoi(argv[2]) : 20000;
    moy_house_is_t is = {
        .things = MOY_HOUSE_SPEAKER | MOY_HOUSE_SCREEN | MOY_HOUSE_MESSAGE,
        .play = MOY_HOUSE_PLAYING, .volume = 40, .lit = 1, .light = 70, .rate = 22050,
        .channels = 1, .name = "moybyte-a1b2c3", .title = "Kitchen Moybyte",
        .mac = "aabbcca1b2c3", .board = "guition_s3", .version = "0.21.0",
    };
    uint8_t h[80];
    CHECK(moy_house_hello(h, sizeof h, &is) == 29 && h[0] == 1 && h[15] == 0 && h[28] == 0);
    CHECK(moy_house_hello(h, 28, &is) == 0);
    known(&is);
    for (int i = 0; i < rounds; i++) {
        any(&is);
        if (i % 16 == 0) {
            session(&is);
        }
    }
    return 0;
}
