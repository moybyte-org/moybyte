// The two moyimg-v1 readers over one text, under the sanitizers: moy_img.h's
// whole one (moy_img_decode) and its streamed one, whose source answers reads
// of random sizes, fails, ends early, cannot go back to its start or is
// another file once it has.
//
// tools/native_check.py --component img builds it (`sanitize`), and so does
// tests/test_moy_img.py. `fuzz_img SEED RUNS` (MOY_IMG_FUZZ_MAIN) runs seeded
// texts; under libFuzzer the input is the program: a few bytes of what the
// source does, then the text itself, a deflate body (its size and checksum
// made to fit, so every block kind is reached), or the seed of a picture made
// here.
//
// Held: no reader reads or writes outside what it was given (the text, the
// state, a row of w bytes, the picture and one more, dst: each a heap block of
// its exact size). Where both readers take a text they read one size and the
// same pixels. The streamed reader answers the same however its source cuts
// its bytes and its caller its rows; a source that fails before its end gives
// no picture; one that ends early is the shorter text.

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_img.h"
#include "uzlib.h"

#define WHOLE_MAX (1u << 20)    // the largest picture read whole here: over a desk's 1024 x 600
#define BODY_MAX (1u << 17)     // the most a deflate body of the input's makes

#define CHECK(c) do { \
        if (!(c)) { \
            fprintf(stderr, "fuzz_img: %s:%d: %s\n", __FILE__, __LINE__, #c); \
            abort(); \
        } \
} while (0)

static unsigned long both, late, streamed;

static uint32_t rnd(uint32_t *s) {
    *s ^= *s << 13;
    *s ^= *s >> 17;
    *s ^= *s << 5;
    return *s;
}

static void *block(size_t n) {
    void *p = malloc(n ? n : 1);
    CHECK(p != NULL);
    memset(p, 0xa5, n);
    return p;
}

// -- the text being made --------------------------------------------------------

typedef struct {
    uint8_t *p;
    size_t n, cap;
} buf_t;

static void put(buf_t *b, const void *p, size_t n) {
    if (n == 0) {
        return;
    }
    if (b->n + n > b->cap) {
        b->cap = (b->n + n) * 2u + 64u;
        b->p = realloc(b->p, b->cap);
        CHECK(b->p != NULL);
    }
    memcpy(b->p + b->n, p, n);
    b->n += n;
}

static void put_s(buf_t *b, const char *s) {
    put(b, s, strlen(s));
}

static void put_1(buf_t *b, int c) {
    uint8_t v = (uint8_t)c;
    put(b, &v, 1);
}

// Deflate's bits, low first; a Huffman code goes in high first.
typedef struct {
    buf_t *out;
    uint32_t acc;
    int n;
} bits_t;

static void bits(bits_t *b, uint32_t v, int n) {
    b->acc |= v << b->n;
    for (b->n += n; b->n >= 8; b->n -= 8, b->acc >>= 8) {
        put_1(b->out, (int)(b->acc & 0xffu));
    }
}

static void code(bits_t *b, uint32_t v, int n) {
    while (n-- > 0) {
        bits(b, v >> n & 1u, 1);
    }
}

static void sym(bits_t *b, int s) {     // the fixed literal and length code
    if (s < 144) {
        code(b, 0x30u + (uint32_t)s, 8);
    } else if (s < 256) {
        code(b, 0x190u + (uint32_t)(s - 144), 9);
    } else if (s < 280) {
        code(b, (uint32_t)(s - 256), 7);
    } else {
        code(b, 0xc0u + (uint32_t)(s - 280), 8);
    }
}

static void match(bits_t *b, int len, int dist) {
    static const uint16_t LB[] = {3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59,
                                  67, 83, 99, 115, 131, 163, 195, 227, 258};
    static const uint8_t LX[] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4,
                                 5, 5, 5, 5, 0};
    int l = 28;
    while (LB[l] > len) {
        l--;
    }
    sym(b, 257 + l);
    bits(b, (uint32_t)(len - LB[l]), LX[l]);
    int d = 29, base = 24577;
    while (base > dist) {
        d--;
        base = d < 4 ? d + 1 : (2 + (d & 1)) * (1 << (d / 2 - 1)) + 1;
    }
    code(b, (uint32_t)d, 5);
    bits(b, (uint32_t)(dist - base), d < 4 ? 0 : d / 2 - 1);
}

static void put_zhead(buf_t *z, uint32_t *s) {
    int cmf = 8 | (int)(rnd(s) % 8u) << 4, flg = 31 - cmf * 256 % 31;
    put_1(z, cmf);
    put_1(z, flg == 31 ? 0 : flg);
}

static void put_adler(buf_t *z, uint32_t a) {
    for (int i = 24; i >= 0; i -= 8) {
        put_1(z, (int)(a >> i & 0xffu));
    }
}

// A picture of n indices as a ZLIB stream: runs of literals and of matches at
// every reach the picture has, in stored and fixed blocks.
static void put_picture(buf_t *z, size_t n, uint32_t *s) {
    uint8_t *pix = block(n);
    size_t at = 0;
    put_zhead(z, s);
    bits_t b = {z, 0, 0};
    while (at < n) {
        size_t end = rnd(s) % 3u ? n : at + 1 + rnd(s) % (n - at);
        if (rnd(s) % 4u == 0) {
            end = end - at > 65535u ? at + 65535u : end;
            uint32_t k = (uint32_t)(end - at);
            bits(&b, end == n, 1);
            bits(&b, 0, 2);
            bits(&b, 0, (8 - b.n) & 7);
            bits(&b, k, 16);
            bits(&b, ~k & 0xffffu, 16);
            for (; at < end; at++) {
                pix[at] = (uint8_t)(rnd(s) % 64u);
                bits(&b, pix[at], 8);
            }
            continue;
        }
        bits(&b, end == n, 1);
        bits(&b, 1, 2);
        while (at < end) {
            size_t left = end - at;
            if (at && left >= 3 && rnd(s) % 3u) {
                int len = 3 + (int)(rnd(s) % 256u);
                len = (size_t)len > left ? (int)left : len;
                uint32_t far = at > 32768u ? 32768u : (uint32_t)at;
                uint32_t dist = rnd(s) % 4u == 0 ? 1u : rnd(s) % 8u == 0 ? far : 1u + rnd(s) % far;
                match(&b, len, (int)dist);
                for (; len > 0; len--, at++) {
                    pix[at] = pix[at - dist];
                }
            } else {
                pix[at] = (uint8_t)(rnd(s) % (rnd(s) % 16u ? 64u : 256u));
                sym(&b, pix[at++]);
            }
        }
        sym(&b, 256);
    }
    bits(&b, 0, (8 - b.n) & 7);
    put_adler(z, uzlib_adler32(pix, (unsigned)n, 1));
    free(pix);
}

// The deflate body in[0, n) as a ZLIB stream, its size a w x h and its checksum good; false where
// it is no body, or makes nothing or more than a picture here.
static bool put_body(buf_t *z, const uint8_t *in, size_t n, uint32_t *w, uint32_t *h, uint32_t *s) {
    uzlib_uncomp_t u;
    memset(&u, 0, sizeof u);
    uint8_t *out = block(BODY_MAX);
    uzlib_uncompress_init(&u, NULL, 0);
    u.source = in;
    u.source_limit = in + n;
    u.dest_start = u.dest = out;
    u.dest_limit = out + BODY_MAX;
    int rc = uzlib_uncompress(&u);
    uint32_t got = (uint32_t)(u.dest - out);
    bool ok = rc == UZLIB_DONE && got && !u.eof;
    if (ok) {
        *w = 1u + rnd(s) % (got < 65535u ? got : 65535u);
        while (got % *w || got / *w > 65535u) {
            *w = *w > 1 ? *w - 1 : got < 65535u ? got : 65535u;
        }
        *h = got / *w;
        put_zhead(z, s);
        put(z, in, (size_t)(u.source - in));
        put_adler(z, uzlib_adler32(out, got, 1));
    }
    free(out);
    return ok;
}

static void put_member(buf_t *t, bool *any, const char *key, uint32_t v) {
    char m[48];
    snprintf(m, sizeof m, "%s\"%s\": %lu", *any ? ", " : "", key, (unsigned long)v);
    put_s(t, m);
    *any = true;
}

static void put_side(buf_t *t, bool *any, uint32_t w, uint32_t h, int which, uint32_t *s) {
    if (rnd(s) % 3u == 0) {
        put_s(t, *any ? ", \"format\": \"moyimg-v1\"" : "\"format\": \"moyimg-v1\"");
        *any = true;
    }
    if (rnd(s) % 6u == 0) {             // about as long as a side may be, and past it
        put_s(t, *any ? ", \"pad\": \"" : "\"pad\": \"");
        for (uint32_t k = rnd(s) % 2u ? 190u + rnd(s) % 60u : rnd(s) % 280u; k > 0; k--) {
            put_1(t, 'y');
        }
        put_s(t, "\"");
        *any = true;
    }
    if (which & 1) {
        put_member(t, any, "w", w);
    }
    if (which & 2) {
        put_member(t, any, "h", h);
    }
}

// The JSON text over ZLIB stream z: its size ahead of the data, after it, or one number each side,
// a name twice now and then.
static void put_text(buf_t *t, const buf_t *z, uint32_t w, uint32_t h, uint32_t *s) {
    char *q = block(z->n / 3u * 4u + 8u);
    size_t qn = moy_b64_encode(z->p, z->n, q, 0);
    int ahead = rnd(s) % 3u ? 3 : (int)(rnd(s) % 4u), after = 3 & ~ahead;
    if (rnd(s) % 8u == 0) {
        after = 3;
    }
    uint32_t w2 = w, h2 = h;
    if (rnd(s) % 3u == 0) {
        w2 = h, h2 = w;
    }
    bool any = false;
    put_s(t, rnd(s) % 8u ? "{" : " {\n");
    put_side(t, &any, w, h, ahead, s);
    put_s(t, any ? ", \"data\": \"" : "\"data\": \"");
    put(t, q, qn);
    put_s(t, "\"");
    any = true;
    put_side(t, &any, w2, h2, after, s);
    if (rnd(s) % 16u == 0) {
        put_s(t, ", \"data\": \"");
        put(t, q, qn);
        put_s(t, "\"");
    }
    put_s(t, rnd(s) % 8u ? "}" : " }\n");
    free(q);
}

// -- the readers --------------------------------------------------------------------

enum { SRC_WHOLE, SRC_FAILS, SRC_ENDS, SRC_NO_WAY_BACK, SRC_ANOTHER };

typedef struct {
    const uint8_t *p, *p2;      // SRC_ANOTHER: what it is once begun again
    size_t n, n2, at, stop;
    int how;
    uint32_t seed;              // 0: every read filled
    int backs;
} src_t;

static int src_read(void *ctx, uint8_t *out, size_t n) {
    src_t *f = ctx;
    if (out == NULL) {
        f->backs++;
        if (f->how == SRC_NO_WAY_BACK) {
            return -1;
        }
        if (f->how == SRC_ANOTHER) {
            f->p = f->p2, f->n = f->n2;
        }
        f->at = 0;
        return 0;
    }
    size_t end = f->how == SRC_ENDS && f->stop < f->n ? f->stop : f->n;
    if (f->how == SRC_FAILS && f->at >= f->stop) {
        return -1;
    }
    size_t k = f->at < end ? end - f->at : 0;
    k = k < n ? k : n;
    if (f->seed && k > 1) {
        k = 1u + rnd(&f->seed) % (rnd(&f->seed) % 4u ? 7u : (uint32_t)k) % (uint32_t)k;
    }
    memcpy(out, f->p + f->at, k);
    f->at += k;
    return (int)k;
}

typedef struct {
    uint32_t w, h, dw, dh;
    int rc;
    uint8_t *dst;
} got_t;

// The picture streamed into dw x dh, `work` a call (0: in one).
static got_t stream(src_t *f, uint32_t dw, uint32_t dh, uint32_t work) {
    got_t g = {0, 0, dw, dh, 0, block((size_t)dw * dh)};
    void *st = block(moy_img_stream_size());
    g.rc = moy_img_stream_head(st, src_read, f, &g.w, &g.h);
    if (g.rc == MOY_IMG_OK) {
        CHECK(g.w >= 1 && g.w <= 0xffff && g.h >= 1 && g.h <= 0xffff);
        uint8_t *row = block(g.w);
        if (work == 0) {
            g.rc = moy_img_stream_cover(st, row, g.dst, dw, dh);
        } else {
            g.rc = moy_img_stream_cover_begin(st, dw, dh);
            for (uint32_t k = 0; g.rc == MOY_IMG_OK; k++) {
                CHECK(k <= g.h);                    // a call moves a row at least
                int rc = moy_img_stream_cover_rows(st, row, g.dst, work);
                if (rc != MOY_IMG_MORE) {
                    g.rc = rc;
                    break;
                }
            }
        }
        free(row);
    }
    CHECK(g.rc == MOY_IMG_OK || g.rc == MOY_IMG_NOT || g.rc == MOY_IMG_READ);
    CHECK(f->backs <= 1);
    free(st);
    return g;
}

static void same(const got_t *a, const got_t *b) {
    CHECK(a->rc == b->rc);
    if (a->rc == MOY_IMG_OK) {
        CHECK(a->w == b->w && a->h == b->h);
        CHECK(memcmp(a->dst, b->dst, (size_t)a->dw * a->dh) == 0);
    }
}

// The formula runtime/toolkit/file_widgets.py's cover_indices is.
static void covered(const got_t *g, const uint8_t *pix) {
    uint32_t w = g->w, h = g->h, cw = w, ch = h;
    uint32_t sx = (g->dw + w - 1u) / w, sy = (g->dh + h - 1u) / h, sc = sx > sy ? sx : sy;
    uint32_t ox = w * sc - g->dw, oy = h * sc - g->dh;
    if (g->dw > w && ox < sc && oy < sc) {      // whole squares
        for (uint32_t y = 0; y < g->dh; y++) {
            for (uint32_t x = 0; x < g->dw; x++) {
                CHECK(g->dst[(size_t)y * g->dw + x] == pix[(size_t)((y + oy / 2u) / sc) * w + (x + ox / 2u) / sc]);
            }
        }
        return;
    }
    if ((uint64_t)w * g->dh > (uint64_t)h * g->dw) {
        cw = (uint32_t)((uint64_t)h * g->dw / g->dh);
        cw = cw ? cw : 1u;
    } else {
        ch = (uint32_t)((uint64_t)w * g->dh / g->dw);
        ch = ch ? ch : 1u;
    }
    for (uint32_t y = 0; y < g->dh; y++) {
        const uint8_t *r = pix + (size_t)((h - ch) / 2u + (uint32_t)((uint64_t)y * ch / g->dh)) * w + (w - cw) / 2u;
        for (uint32_t x = 0; x < g->dw; x++) {
            CHECK(g->dst[(size_t)y * g->dw + x] == r[(uint64_t)x * cw / g->dw]);
        }
    }
}

// text[0, n) through every reader; `other` is the file SRC_ANOTHER turns into.
static void run(const uint8_t *text, size_t n, const uint8_t *other, size_t on, uint32_t s) {
    static const uint16_t DST[][2] = {{1, 1}, {4, 4}, {33, 25}, {150, 88}, {1, 64}, {64, 1}, {320, 240},
                                      {1280, 800}};
    uint32_t k = rnd(&s) % 40u;
    k = k < 7u ? k : k == 7u && n > 65536u ? 7u : k % 5u;
    uint32_t dw = DST[k][0], dh = DST[k][1], work = rnd(&s) % 3u ? 1u + rnd(&s) % 200000u : 0u;

    src_t f = {.p = text, .n = n};
    got_t a = stream(&f, dw, dh, 0);
    CHECK(a.rc != MOY_IMG_READ);
    src_t f2 = {.p = text, .n = n, .seed = s | 1u};
    got_t b = stream(&f2, dw, dh, work);
    same(&a, &b);
    CHECK(f.backs == f2.backs);
    streamed += a.rc == MOY_IMG_OK;
    late += a.rc == MOY_IMG_OK && f.backs;

    uint32_t w = 0, h = 0;
    if (moy_img_head((const char *)text, n, &w, &h) == MOY_IMG_OK && (uint64_t)w * h <= WHOLE_MAX) {
        size_t want = (size_t)w * h;
        void *work_b = block(moy_img_work_size());
        uint8_t *pix = block(want + 1u);
        int rc = moy_img_decode((const char *)text, n, pix, want + 1u, &w, &h, work_b);
        CHECK(rc == MOY_IMG_OK || rc == MOY_IMG_NOT);
        if (rc == MOY_IMG_OK && a.rc == MOY_IMG_OK) {
            CHECK(a.w == w && a.h == h);
            covered(&a, pix);
            both++;
        }
        free(pix);
        pix = block(want);
        rc = moy_img_decode((const char *)text, n, pix, want, &w, &h, work_b);
        CHECK(rc == MOY_IMG_ROOM || rc == MOY_IMG_NOT);
        free(pix);
        free(work_b);
    }
    free(b.dst);

    size_t stop = n ? rnd(&s) % (n + 1u) : 0;
    if (n > 300 && rnd(&s) % 2u) {              // in what follows the data, or just ahead of it
        stop = rnd(&s) % 2u ? n - rnd(&s) % 300u : rnd(&s) % 300u;
    }
    for (int how = SRC_FAILS; how <= SRC_ANOTHER; how++) {
        src_t g = {.p = text, .n = n, .p2 = other, .n2 = on, .stop = stop, .how = how, .seed = s | 1u};
        b = stream(&g, dw, dh, work);
        if (how == SRC_FAILS) {
            CHECK(b.rc == MOY_IMG_READ || b.rc == MOY_IMG_NOT);
            CHECK(a.rc != MOY_IMG_OK || b.rc == MOY_IMG_READ);
        } else if (how == SRC_ENDS) {
            src_t cut = {.p = text, .n = stop};
            got_t c = stream(&cut, dw, dh, 0);
            same(&c, &b);
            free(c.dst);
        } else if (how == SRC_NO_WAY_BACK) {
            CHECK(b.rc == (f.backs ? MOY_IMG_NOT : a.rc));
        }
        free(b.dst);
    }
    free(a.dst);
}

static void size_of(uint32_t *w, uint32_t *h, uint32_t *s) {
    static const uint16_t SIZES[][2] = {{1, 1}, {1, 2}, {65535, 1}, {1, 65535}, {1024, 600}, {1025, 600},
                                        {320, 240}, {511, 65}, {512, 64}, {513, 63}};
    uint32_t k = rnd(s) % 64u;
    if (k < sizeof SIZES / sizeof SIZES[0]) {
        *w = SIZES[k][0], *h = SIZES[k][1];
    } else {
        *w = 1u + rnd(s) % (k & 1u ? 12u : 300u), *h = 1u + rnd(s) % (k & 2u ? 12u : 200u);
    }
}

static void mutate(buf_t *t, uint32_t *s) {
    static const char ALPHABET[] = "{}[]\":,0123456789-.eE =\\wh data+/A";
    if (rnd(s) % 2u) {
        return;
    }
    for (uint32_t m = 1 + rnd(s) % 3u; m > 0 && t->n; m--) {
        size_t i = rnd(s) % t->n;
        if (t->n > 300 && rnd(s) % 4u) {        // mostly in its two ends
            i = rnd(s) % 2u ? t->n - 1 - rnd(s) % 280u : rnd(s) % 280u;
        }
        uint8_t c = (uint8_t)(rnd(s) % 4u ? ALPHABET[rnd(s) % (sizeof ALPHABET - 1u)] : (char)rnd(s));
        switch (rnd(s) % 4u) {
            case 0:
                memmove(t->p + i, t->p + i + 1, t->n - i - 1);
                t->n--;
                break;
            case 1:
                put_1(t, 0);
                memmove(t->p + i + 1, t->p + i, t->n - 1 - i);
                t->p[i] = c;
                break;
            case 2:
                t->p[i] = c;
                break;
            default:
                if (rnd(s) % 4u == 0) {
                    t->n = i;
                }
                break;
        }
    }
}

static void one(const uint8_t *in, size_t n) {
    if (n < 5) {
        return;
    }
    uint32_t s = (uint32_t)in[1] | (uint32_t)in[2] << 8 | (uint32_t)in[3] << 16 | (uint32_t)in[4] << 24;
    s = s ? s : 1u;
    buf_t t[2] = {{0}, {0}};
    if (in[0] % 4u == 0) {
        put(&t[0], in + 5, n - 5);
        put(&t[1], in + 5, (n - 5) / 2u);
    } else {
        for (int i = 0; i < 2; i++) {
            buf_t z = {0};
            uint32_t w, h;
            if (in[0] % 4u != 1 || !put_body(&z, in + 5, n - 5, &w, &h, &s)) {
                size_of(&w, &h, &s);
                put_picture(&z, (size_t)w * h, &s);
            }
            put_text(&t[i], &z, w, h, &s);
            mutate(&t[i], &s);
            free(z.p);
        }
    }
    // the exact bytes, so that a read past them is the sanitizer's
    uint8_t *a = block(t[0].n), *b = block(t[1].n);
    if (t[0].n) {
        memcpy(a, t[0].p, t[0].n);
    }
    if (t[1].n) {
        memcpy(b, t[1].p, t[1].n);
    }
    run(a, t[0].n, b, t[1].n, rnd(&s));
    free(a);
    free(b);
    free(t[0].p);
    free(t[1].p);
}

#ifdef MOY_IMG_FUZZ_MAIN
int main(int argc, char **argv) {
    uint32_t seed = argc > 1 ? (uint32_t)strtoul(argv[1], NULL, 0) : 1u;
    unsigned long runs = argc > 2 ? strtoul(argv[2], NULL, 0) : 1000ul;
    uint32_t s = seed ? seed : 1u;
    for (unsigned long r = 0; r < runs; r++) {
        uint8_t in[64];
        size_t n = 5u + rnd(&s) % (sizeof in - 4u);
        for (size_t i = 0; i < n; i++) {
            in[i] = (uint8_t)(rnd(&s) >> 8);
        }
        one(in, n);
    }
    printf("fuzz_img: %lu texts, %lu streamed, %lu read by both, %lu with the size after the data, seed %lu, ok\n",
           runs, streamed, both, late, (unsigned long)seed);
    return 0;
}
#else
int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {
    one(data, size);
    return 0;
}
#endif
