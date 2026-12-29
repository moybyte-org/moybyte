// The moyimg-v1 decoder (moy_img.h has the contract).

#include "moy_cold.h"
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_img.h"
#include "moy_json.h"

#if defined(__has_include)
#if __has_include("lib/uzlib/uzlib.h")
#include "lib/uzlib/uzlib.h"
#else
#include "uzlib.h"
#endif
#else
#include "lib/uzlib/uzlib.h"
#endif

// The inflater's state with the base64 reader its byte callback is.
typedef struct {
    uzlib_uncomp_t z;
    const char *p, *end;    // the base64 still to read
    uint32_t acc;           // bits read and not yet handed out
    int bits;
} img_work_t;

size_t moy_img_work_size(void) {
    return sizeof(img_work_t);
}

// The next character of the JSON string's DECODED text at *p, or -1 at its
// end: an escape decodes as json.loads decodes it; a character past ASCII,
// escaped or not, reads as 0x80.
static int next_char(const char **pp, const char *end) {
    const char *p = *pp;
    if (p >= end) {
        return -1;
    }
    int c = (unsigned char)*p++;
    if (c >= 0x80) {
        c = 0x80;
    } else if (c == '\\' && p < end) {
        int e = (unsigned char)*p++;
        switch (e) {
            case 'n': c = '\n'; break;
            case 'r': c = '\r'; break;
            case 't': c = '\t'; break;
            case 'b': c = '\b'; break;
            case 'f': c = '\f'; break;
            case 'u': {
                int v = 0;
                for (int i = 0; i < 4 && p < end; i++, p++) {
                    int d = *p;
                    v = v * 16 + (d <= '9' ? d - '0' : (d | 0x20) - 'a' + 10);
                }
                c = v < 0x80 ? v : 0x80;
                break;
            }
            default: c = e; break;      // \" \\ \/
        }
    }
    *pp = p;
    return c;
}

// binascii.a2b_base64's leniency, checked whole before anything decodes: a
// character outside the alphabet is skipped; the alphabet run ends at the
// first '='; a run of 4k+1 characters is refused, and one of 4k+2 or 4k+3 is
// refused unless the padding it needs follows.
static bool b64_ok(const char *p, const char *end) {
    size_t n = 0;
    int c;
    for (const char *q = p; (c = next_char(&q, end)) >= 0;) {
        if (c >= 0x80) {
            return false;           // a2b_base64 takes ASCII only
        }
    }
    const char *at = p;
    while ((c = next_char(&p, end)) >= 0 && c != '=') {
        if (moy_b64_value(c) >= 0) {
            n++;
        }
        at = p;
    }
    p = at;
    int need = (int)(n % 4u);
    if (need == 1) {
        return false;
    }
    if (need == 0) {
        return true;
    }
    int pads = 0, want = 4 - need;
    while (pads < want && (c = next_char(&p, end)) >= 0) {
        if (c == '=') {
            pads++;
        } else if (moy_b64_value(c) >= 0) {
            return false;
        }
    }
    return pads >= want;
}

// The next decoded byte for the inflater, or -1 at the end of the alphabet run.
static int b64_byte(void *data) {
    img_work_t *w = data;
    while (w->bits < 8) {
        int c = next_char(&w->p, w->end);
        if (c < 0 || c == '=') {
            return -1;
        }
        int v = moy_b64_value(c);
        if (v >= 0) {
            w->acc = (w->acc << 6) | (uint32_t)v;
            w->bits += 6;
        }
    }
    w->bits -= 8;
    return (int)((w->acc >> w->bits) & 0xffu);
}

// The object in text[0, n): its span, and its `w` and `h`.
static int object_wh(const char *text, size_t n, const char **os, const char **oe,
                     uint32_t *w, uint32_t *h) {
    const char *end = text + n;
    const char *s = moy_json_ws(text, end);
    if (s >= end || *s != '{') {
        return MOY_IMG_NOT;
    }
    const char *e = moy_json_value(s, end, 0);
    if (e == NULL || moy_json_ws(e, end) != end) {
        return MOY_IMG_NOT;
    }
    const char *v, *ve;
    int64_t wi, hi;
    if (!moy_json_get(s, e, "w", &v, &ve) || moy_json_int(v, ve, &wi) != 1
        || !moy_json_get(s, e, "h", &v, &ve) || moy_json_int(v, ve, &hi) != 1
        || wi <= 0 || hi <= 0 || wi > 0xffff || hi > 0xffff) {
        return MOY_IMG_NOT;
    }
    *os = s;
    *oe = e;
    *w = (uint32_t)wi;
    *h = (uint32_t)hi;
    return MOY_IMG_OK;
}

// The header: w, h and the base64 span of `data`.
static int head(const char *text, size_t n, uint32_t *w, uint32_t *h, const char **b,
                const char **be) {
    const char *s, *e, *v, *ve;
    if (object_wh(text, n, &s, &e, w, h) != MOY_IMG_OK) {
        return MOY_IMG_NOT;
    }
    if (!moy_json_get(s, e, "data", &v, &ve) || *v != '"') {
        return MOY_IMG_NOT;
    }
    *b = v + 1;             // the string's text, its escapes decoded as it is read
    *be = ve - 1;
    return MOY_IMG_OK;
}

int moy_img_head(const char *text, size_t n, uint32_t *w, uint32_t *h) {
    const char *b, *be;
    return head(text, n, w, h, &b, &be);
}

// The rest of a match, up to `end`: the inflater gives a match's bytes one a
// call, and they lie in its window, the ring's or the picture's own.
static void match_rest(uzlib_uncomp_t *z, uint8_t *end) {
    while (z->curlen && z->btype && z->dest < end) {
        uint32_t n = z->curlen, room = (uint32_t)(end - z->dest);
        n = n < room ? n : room;
        uint8_t *to = z->dest;
        const uint8_t *from = to + z->lzOff;        // the whole picture's: lzOff is back from dest
        if (z->dict_ring) {
            uint32_t f = (uint32_t)z->lzOff, t = z->dict_idx, size = z->dict_size;
            n = n < size - f ? n : size - f;
            n = n < size - t ? n : size - t;
            to = z->dict_ring + t, from = z->dict_ring + f;
            z->lzOff = (int)((f + n) % size), z->dict_idx = (t + n) % size;
        }
        if (to == from + 1) {
            memset(to, *from, n);
        } else if (to > from && to < from + n) {
            for (uint32_t i = 0; i < n; i++) {
                to[i] = from[i];                    // it reads what it wrote
            }
        } else {
            memmove(to, from, n);
        }
        if (z->dict_ring) {
            memcpy(z->dest, to, n);
        }
        z->dest += n;
        z->curlen -= n;
    }
}

// The stream's next bytes from z->dest up to `end`: the inflater's last
// status, UZLIB_DONE where the stream ended with its checksum good.
static int inflate(uzlib_uncomp_t *z, uint8_t *end) {
    const uint8_t *was = z->dest;
    int rc = UZLIB_OK;
    match_rest(z, end);
    while (rc == UZLIB_OK && z->dest < end) {
        z->dest_limit = z->dest + 1;
        rc = uzlib_uncompress(z);
        match_rest(z, end);
    }
    z->checksum = uzlib_adler32(was, (unsigned)(z->dest - was), z->checksum);
    if (rc == UZLIB_DONE) {
        uint32_t sum = 0;
        for (int i = 0; i < 4; i++) {
            sum = sum << 8 | uzlib_get_byte(z);
        }
        rc = sum == z->checksum ? UZLIB_DONE : UZLIB_CHKSUM_ERROR;
    }
    return rc;
}

int moy_img_decode(const char *text, size_t n, uint8_t *pix, size_t cap,
                   uint32_t *w_out, uint32_t *h_out, void *work) {
    uint32_t w, h;
    const char *b, *be;
    if (head(text, n, &w, &h, &b, &be) != MOY_IMG_OK) {
        return MOY_IMG_NOT;
    }
    if (!b64_ok(b, be)) {
        return MOY_IMG_NOT;
    }
    size_t want = (size_t)w * h;
    if (want >= cap) {
        return MOY_IMG_ROOM;
    }
    img_work_t *iw = work;
    memset(iw, 0, sizeof(*iw));
    iw->p = b;
    iw->end = be;
    uzlib_uncompress_init(&iw->z, NULL, 0);
    iw->z.source = NULL;
    iw->z.source_limit = NULL;
    iw->z.source_read_data = iw;
    iw->z.source_read_cb = b64_byte;
    int wbits;
    if (uzlib_parse_zlib_gzip_header(&iw->z, &wbits) != UZLIB_HEADER_ZLIB) {
        return MOY_IMG_NOT;
    }
    // The buffer is the window too. Its byte past the picture is where a
    // stream longer than the picture shows itself.
    iw->z.dest_start = iw->z.dest = pix;
    if (inflate(&iw->z, pix + want + 1) != UZLIB_DONE || iw->z.dest != pix + want) {
        return MOY_IMG_NOT;
    }
    *w_out = w;
    *h_out = h;
    return MOY_IMG_OK;
}

// -- the streamed reader ----------------------------------------------------------

#define WINDOW 32768u           // the largest window a ZLIB header can name
#define CHUNK 512u              // the source's bytes a read asks for

typedef struct {
    uzlib_uncomp_t z;
    moy_img_read_t rd;
    void *ctx;
    uint32_t w, h;
    uint32_t dw, dh, cw, ch;    // the picture made, and the crop it is made of
    uint32_t sc, ox, oy;        // ...or its pixels' squares and what of the first is lost
    uint32_t sy, next;          // the source's next row, and the made picture's
    int rc;                     // the inflater's last status
    size_t in_at, in_n;
    bool in_end;                // the source said 0
    bool failed;                // the source said < 0
    bool bad;                   // a character outside the form
    bool closed;                // the value's closing quote was read
    uint32_t n64;               // base64 characters read
    int pads;                   // `=` read
    uint32_t acc;
    int bits;
    uint8_t in[CHUNK];
    uint8_t out[CHUNK];         // decoded bytes the inflater has not taken
    uint8_t window[WINDOW];
} stream_t;

size_t moy_img_stream_size(void) {
    return sizeof(stream_t);
}

// The source's next byte, or -1 at its end or when it failed.
static int sbyte(stream_t *st) {
    if (st->in_at == st->in_n) {
        if (st->in_end || st->failed) {
            return -1;
        }
        int got = st->rd(st->ctx, st->in, CHUNK);
        if (got < 0) {
            st->failed = true;
            return -1;
        }
        if (got == 0) {
            st->in_end = true;
            return -1;
        }
        st->in_at = 0;
        st->in_n = (size_t)got;
    }
    return st->in[st->in_at++];
}

static bool is_ws(int c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r';
}

// The next byte that is not whitespace, or -1.
static int sbyte_ws(stream_t *st) {
    int c;
    do {
        c = sbyte(st);
    } while (is_ws(c));
    return c;
}

// The inflater's byte source: the value's next run of base64 decoded into
// `out`, the inflater pointed at its rest, its first byte; -1 at the closing
// quote or at a character outside the form.
static int b64_fill(void *data) {
    stream_t *st = data;
    size_t k = 0;
    while (k < sizeof(st->out) && !st->closed && !st->bad) {
        int c = sbyte(st);
        if (c == '"') {
            st->closed = true;
            break;
        }
        if (c == '=') {
            if (++st->pads > 2) {
                st->bad = true;
            }
            continue;
        }
        int v = c < 0 ? -1 : moy_b64_value(c);
        if (v < 0 || st->pads) {
            st->bad = true;
            break;
        }
        st->n64++;
        st->acc = (st->acc << 6) | (uint32_t)v;
        st->bits += 6;
        if (st->bits >= 8) {
            st->bits -= 8;
            st->out[k++] = (uint8_t)(st->acc >> st->bits);
        }
    }
    if (k == 0) {
        return -1;
    }
    st->z.source = st->out + 1;
    st->z.source_limit = st->out + k;
    return st->out[0];
}

static int verdict(const stream_t *st) {
    return st->failed ? MOY_IMG_READ : MOY_IMG_NOT;
}

// The JSON on either side of the value is read in the window, where nothing
// of the picture lies yet, or any more: the source under these reads may be a
// file system's, on the caller's stack.
#define HEAD_AT 0
#define TAIL_AT (2u * MOY_IMG_HEAD + 2u)

// The source's bytes up to and including the first `"data"` and the quote
// that opens its value, into hb: the object ahead of it, closed, its length
// in *len.
static int read_head(stream_t *st, moy_img_read_t rd, void *ctx, char *hb, size_t *len) {
    memset(st, 0, offsetof(stream_t, in));
    st->rd = rd;
    st->ctx = ctx;
    size_t n = 0;
    while (n < 6 || memcmp(hb + n - 6, "\"data\"", 6) != 0) {
        int c = n < MOY_IMG_HEAD ? sbyte(st) : -1;
        if (c < 0) {
            return verdict(st);
        }
        hb[n++] = (char)c;
    }
    n -= 6;
    while (n > 0 && is_ws((unsigned char)hb[n - 1])) {
        n--;
    }
    if (n == 0) {
        return MOY_IMG_NOT;
    }
    if (hb[n - 1] == ',') {
        n--;
    } else if (hb[n - 1] != '{') {
        return MOY_IMG_NOT;
    }
    hb[n++] = '}';
    *len = n;
    return sbyte_ws(st) == ':' && sbyte_ws(st) == '"' ? MOY_IMG_OK : verdict(st);
}

// What follows the value's closing quote, at most MOY_IMG_HEAD bytes: `}`, or
// the object's other members and `}`. Those are an object of their own in
// tb[0, *len), opened with `{` in their comma's place; *len 0 with none.
static int read_tail(stream_t *st, char *tb, size_t *len) {
    size_t n = 0;
    int c;
    *len = 0;
    while ((c = sbyte(st)) >= 0) {
        if (n == MOY_IMG_HEAD) {
            return MOY_IMG_NOT;
        }
        tb[n++] = (char)c;
    }
    if (st->failed) {
        return MOY_IMG_READ;
    }
    const char *t = moy_json_ws(tb, tb + n), *te = tb + n;
    if (t < te && *t == '}') {
        return moy_json_ws(t + 1, te) == te ? MOY_IMG_OK : MOY_IMG_NOT;
    }
    if (t >= te || *t != ',') {
        return MOY_IMG_NOT;
    }
    n = (size_t)(te - t);
    memmove(tb, t, n);
    tb[0] = '{';
    te = tb + n;
    const char *in = moy_json_ws(tb + 1, te);
    const char *e = moy_json_value(tb, te, 0);
    if (e == NULL || in >= te || *in == '}' || moy_json_ws(e, te) != te) {
        return MOY_IMG_NOT;
    }
    *len = n;
    return MOY_IMG_OK;
}

int moy_img_stream_head(void *state, moy_img_read_t rd, void *ctx, uint32_t *w, uint32_t *h) {
    stream_t *st = state;
    char *hb = (char *)st->window + HEAD_AT, *tb = (char *)st->window + TAIL_AT;
    const char *os, *oe;
    size_t n, tn;
    int rc = read_head(st, rd, ctx, hb, &n);
    if (rc != MOY_IMG_OK) {
        return rc;
    }
    if (object_wh(hb, n, &os, &oe, w, h) != MOY_IMG_OK) {
        // The size is not ahead of the value: the members of both sides are
        // one object, and the source is begun again.
        int c;
        do {
            c = sbyte(st);
        } while (c >= 0 && c != '"');
        rc = c < 0 ? verdict(st) : read_tail(st, tb, &tn);
        if (rc != MOY_IMG_OK) {
            return rc;
        }
        if (tn == 0) {
            return MOY_IMG_NOT;
        }
        const char *in = moy_json_ws(moy_json_ws(hb, hb + n) + 1, hb + n);
        n--;                                // the closing `}`
        if (in < hb + n) {
            hb[n++] = ',';
        }
        memcpy(hb + n, tb + 1, tn - 1);
        if (object_wh(hb, n + tn - 1, &os, &oe, w, h) != MOY_IMG_OK || rd(ctx, NULL, 0) < 0) {
            return MOY_IMG_NOT;
        }
        rc = read_head(st, rd, ctx, hb, &n);
        if (rc != MOY_IMG_OK) {
            return rc;
        }
    }
    st->w = *w;
    st->h = *h;
    return MOY_IMG_OK;
}

int moy_img_stream_cover_begin(void *state, uint32_t dw, uint32_t dh) {
    stream_t *st = state;
    uint32_t w = st->w, h = st->h;
    if (w == 0 || h == 0 || dw == 0 || dh == 0) {
        return MOY_IMG_NOT;
    }
    memset(st->window, 0, sizeof(st->window));
    uzlib_uncompress_init(&st->z, st->window, WINDOW);
    st->z.source = NULL;
    st->z.source_limit = NULL;
    st->z.source_read_data = st;
    st->z.source_read_cb = b64_fill;
    int wbits;
    if (uzlib_parse_zlib_gzip_header(&st->z, &wbits) != UZLIB_HEADER_ZLIB) {
        return verdict(st);
    }
    // The crop: the source's centre at dst's aspect (cover_indices).
    if ((uint64_t)w * dh > (uint64_t)h * dw) {
        st->ch = h;
        st->cw = (uint32_t)((uint64_t)h * dw / dh);
        st->cw = st->cw ? st->cw : 1u;
    } else {
        st->cw = w;
        st->ch = (uint32_t)((uint64_t)w * dh / dw);
        st->ch = st->ch ? st->ch : 1u;
    }
    // squares of whole pixels where the screen's edges cut less than one off
    uint32_t sx = (dw + w - 1u) / w, sy = (dh + h - 1u) / h;
    st->sc = sx > sy ? sx : sy;
    st->ox = w * st->sc - dw, st->oy = h * st->sc - dh;
    st->sc = dw > w && st->ox < st->sc && st->oy < st->sc ? st->sc : 0u;
    st->ox /= 2u, st->oy /= 2u;
    st->dw = dw, st->dh = dh;
    st->sy = st->next = 0;
    st->rc = UZLIB_OK;
    return MOY_IMG_OK;
}

static int stream_end(stream_t *st);

int moy_img_stream_cover_rows(void *state, uint8_t *row, uint8_t *dst, uint32_t work) {
    stream_t *st = state;
    uint32_t w = st->w, dw = st->dw, dh = st->dh;
    uint32_t sx0 = (w - st->cw) / 2u, sy0 = (st->h - st->ch) / 2u;
    uint32_t done = 0, n64 = st->n64;
    for (; st->sy < st->h; st->sy++) {
        if (done >= work) {
            return MOY_IMG_MORE;
        }
        if (st->rc == UZLIB_DONE) {
            return MOY_IMG_NOT;             // the stream ended before the picture
        }
        st->z.dest_start = st->z.dest = row;
        st->rc = inflate(&st->z, row + w);
        if (st->rc < 0 || st->z.dest != row + w) {
            return verdict(st);
        }
        bool first = true;
        while (st->next < dh && (st->sc ? (st->next + st->oy) / st->sc
                                        : sy0 + (uint32_t)((uint64_t)st->next * st->ch / dh)) == st->sy) {
            uint8_t *o = dst + (size_t)st->next * dw;
            if (first) {
                const uint8_t *r = row + sx0;
                for (uint32_t x = 0; x < dw; x++) {
                    o[x] = st->sc ? row[(x + st->ox) / st->sc] : r[(uint64_t)x * st->cw / dw];
                }
                first = false;
            } else {
                memcpy(o, o - dw, dw);
            }
            st->next++;
        }
        done += w + (st->n64 - n64) * MOY_IMG_CHAR_WORK;
        n64 = st->n64;
    }
    return stream_end(st);
}

int moy_img_stream_cover(void *state, uint8_t *row, uint8_t *dst, uint32_t dw, uint32_t dh) {
    int rc = moy_img_stream_cover_begin(state, dw, dh);
    return rc == MOY_IMG_OK ? moy_img_stream_cover_rows(state, row, dst, UINT32_MAX) : rc;
}

// Whether the object's `key`, where it has one, is `want`.
static bool tail_says(const char *o, const char *oe, const char *key, uint32_t want) {
    const char *v, *ve;
    int64_t got;
    return !moy_json_get(o, oe, key, &v, &ve) || (moy_json_int(v, ve, &got) == 1 && got == (int64_t)want);
}

// The picture is whole: what follows its last pixel, checked.
static int stream_end(stream_t *st) {
    if (st->rc != UZLIB_DONE) {
        uint8_t probe;                      // a stream longer than the picture
        st->z.dest_start = st->z.dest = &probe;
        st->rc = inflate(&st->z, &probe + 1);
        if (st->rc != UZLIB_DONE || st->z.dest != &probe) {
            return verdict(st);
        }
    }
    while (b64_fill(st) >= 0) {             // the rest of the value, checked
    }
    if (st->bad || !st->closed || st->n64 % 4u == 1u
        || st->pads != (int)((4u - st->n64 % 4u) % 4u)) {
        return verdict(st);
    }
    // The object's other members (a copy's provenance): of a name twice the
    // last counts, so one after the data may not say another size or picture.
    char *tb = (char *)st->window + TAIL_AT;
    size_t n;
    int rc = read_tail(st, tb, &n);
    const char *v, *ve;
    if (rc == MOY_IMG_OK && n && (moy_json_get(tb, tb + n, "data", &v, &ve)
                                  || !tail_says(tb, tb + n, "w", st->w) || !tail_says(tb, tb + n, "h", st->h))) {
        return MOY_IMG_NOT;
    }
    return rc;
}
