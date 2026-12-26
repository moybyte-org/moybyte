// A JPEG decoded into the size it is shown at (moy_uitree_jpeg.h): TJpgDec (UPSTREAM.md) under
// a reader and a writer that hold it to what the file's head was seen to say.
//
// The file is anybody's. Its kind and its size are read first, and nothing is allocated for one that
// is not wanted; the decoder works in one area of a fixed size, and what it hands over is checked
// against the size again. A file that ends early ends the decoding, and one that runs on without
// data gives at most the picture it promised, so its time is bounded by its size.

#include <stdio.h>
#include <string.h>

#include "moy_uitree_int.h"
#include "moy_gfx_base.h"
#include "moy_uitree_jpeg.h"

// The S3's and the C3's ROMs hold a decoder of these names, of another build.
#define jd_prepare uit_jd_prepare
#define jd_decomp uit_jd_decomp
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC push_options
#pragma GCC optimize("wrapv")       // a damaged block's sums run over
#endif
#include "tjpgd.c"
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC pop_options
#endif

#define POOL 12288u                 // its tables, its buffer and its block, a table given twice too

typedef struct {
    const uint8_t *raw;
    size_t n, at;
    int sw, sh, bh;                 // the scaled picture, the rows a line of blocks has
    int cx, cy, cw, ch;             // what of it is shown
    int w, h, row, rows;            // the shown size, its next row, the source rows summed for it
    uint8_t *band;                  // a line of blocks, three bytes a pixel
    uint32_t *sum;                  // the row under way, three a pixel
    uint16_t *px;
} job_t;

int uit_jpeg_is(const uint8_t *raw, size_t n)
{
    return n >= 4 && raw[0] == 0xff && raw[1] == 0xd8 && raw[2] == 0xff;
}

// The size in the file's frame header: 0, or 1 and why it is not read.
static int head(const uint8_t *raw, size_t n, int *w, int *h, char *why, size_t wn)
{
    size_t at = 2;
    while (at + 4 <= n && raw[at] == 0xff) {
        int m = raw[at + 1];
        size_t len = (size_t)(raw[at + 2] << 8 | raw[at + 3]);
        if (len < 2 || len > n - at - 2)
            break;
        if (m == 0xda || m == 0xd9)
            break;
        if (m >= 0xc0 && m <= 0xcf && m != 0xc4 && m != 0xc8 && m != 0xcc) {
            if (m != 0xc0) {
                snprintf(why, wn, m == 0xc2 ? "a progressive JPEG" : "not a baseline JPEG");
                return 1;
            }
            if (len < 11)
                break;
            *h = raw[at + 5] << 8 | raw[at + 6];
            *w = raw[at + 7] << 8 | raw[at + 8];
            if (*w < UIT_JPEG_LEAST || *h < UIT_JPEG_LEAST || *w > UIT_JPEG_SIDE || *h > UIT_JPEG_SIDE) {
                snprintf(why, wn, "a JPEG of %dx%d, not %d to %d a side", *w, *h, UIT_JPEG_LEAST, UIT_JPEG_SIDE);
                return 1;
            }
            return 0;
        }
        at += 2 + len;
    }
    snprintf(why, wn, "a damaged JPEG");
    return 1;
}

static size_t give(JDEC *d, uint8_t *to, size_t want)
{
    job_t *j = (job_t *)d->device;
    size_t left = j->n - j->at, k = want < left ? want : left;
    if (to)
        memcpy(to, j->raw + j->at, k);
    j->at += k;
    return k;
}

// The row under way into the picture: what was summed for it, its colours spread over the pixels of
// a 4 x 4 square where RGB565 has no word for them.
static void row_done(job_t *j)
{
    static const uint8_t bayer[16] = {0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5};
    uint16_t *to = j->px + (size_t)j->row * (size_t)j->w;
    for (int x = 0; x < j->w; x++) {
        int a = x * j->cw / j->w, b = (x + 1) * j->cw / j->w;
        uint32_t many = (uint32_t)((b > a ? b - a : 1) * j->rows), *s = j->sum + 3 * x;
        uint32_t t = bayer[(j->row & 3) * 4 + (x & 3)] * 255u + 127u, c[3];
        for (int k = 0; k < 3; k++)
            c[k] = ((s[k] / many) * (k == 1 ? 63u : 31u) * 16u + t) / (255u * 16u);
        to[x] = moy_gfx_order((uint16_t)(c[0] << 11 | c[1] << 5 | c[2]));
        s[0] = s[1] = s[2] = 0;
    }
    j->row++;
    j->rows = 0;
}

// The scaled picture's row `y`: into the sums of every shown row it is of.
static void row_in(job_t *j, int y, const uint8_t *rgb)
{
    y -= j->cy;
    rgb += 3 * j->cx;
    while (j->row < j->h) {
        int a = j->row * j->ch / j->h, b = (j->row + 1) * j->ch / j->h;
        if (b <= a)
            b = a + 1;
        if (y < a)
            return;
        for (int x = 0; x < j->w; x++) {
            int l = x * j->cw / j->w, r = (x + 1) * j->cw / j->w;
            uint32_t *s = j->sum + 3 * x;
            do {
                s[0] += rgb[3 * l], s[1] += rgb[3 * l + 1], s[2] += rgb[3 * l + 2];
            } while (++l < r);
        }
        j->rows++;
        if (y < b - 1)
            return;
        row_done(j);
    }
}

static int take(JDEC *d, void *rgb, JRECT *r)
{
    job_t *j = (job_t *)d->device;
    int w = r->right - r->left + 1, y0 = r->top % j->bh;
    if (r->right >= j->sw || r->bottom >= j->sh || y0 + r->bottom - r->top >= j->bh)
        return 0;
    for (int y = r->top; y <= r->bottom; y++)
        memcpy(j->band + 3 * ((size_t)(y0 + y - r->top) * (size_t)j->sw + r->left),
               (const uint8_t *)rgb + 3 * (size_t)(y - r->top) * (size_t)w, 3 * (size_t)w);
    if (r->right == j->sw - 1)
        for (int y = r->top; y <= r->bottom; y++)
            row_in(j, y, j->band + 3 * (size_t)(y0 + y - r->top) * (size_t)j->sw);
    return j->row < j->h;               // the rest is under what is shown
}

int uit_jpeg(const uint8_t *raw, size_t n, int w, int h, uint16_t **px, char *why, size_t wn)
{
    job_t j;
    int pw = 0, ph = 0, s = 0;
    if (w <= 0 || h <= 0 || !uit_jpeg_is(raw, n)) {
        snprintf(why, wn, "not a JPEG");
        return 1;
    }
    if (head(raw, n, &pw, &ph, why, wn))
        return 1;
    memset(&j, 0, sizeof j);
    j.raw = raw, j.n = n, j.w = w, j.h = h;
    // the middle that fills it, halved while that still has as many pixels as are shown
    while (s < 3 && (pw >> (s + 1)) >= w && (ph >> (s + 1)) >= h)
        s++;
    j.sw = pw >> s, j.sh = ph >> s;
    j.cw = j.sw, j.ch = j.sh;
    if ((int64_t)j.sw * h > (int64_t)j.sh * w)
        j.cw = (int)((int64_t)j.sh * w / h);
    else
        j.ch = (int)((int64_t)j.sw * h / w);
    j.cw = j.cw > 0 ? j.cw : 1;
    j.ch = j.ch > 0 ? j.ch : 1;
    j.cx = (j.sw - j.cw) / 2, j.cy = (j.sh - j.ch) / 2;
    j.bh = 16 >> s;
    size_t sums = (size_t)w * 3 * sizeof(uint32_t), band = (size_t)j.sw * (size_t)j.bh * 3;
    uint8_t *work = UIT_MALLOC(POOL + sums + band);
    j.px = UIT_MALLOC((size_t)w * (size_t)h * 2u);
    int rc = 2;
    if (work && j.px) {
        JDEC d;
        j.sum = (uint32_t *)(void *)(work + POOL);
        j.band = work + POOL + sums;
        memset(j.sum, 0, sums);
        JRESULT did = jd_prepare(&d, give, work, POOL, &j);
        if (did == JDR_OK && (d.width != pw || d.height != ph))
            did = JDR_FMT1;                 // a second frame header, another size
        if (did == JDR_OK) {
            j.bh = d.msy * 8 >> s;
            did = jd_decomp(&d, take, (uint8_t)s);
        }
        rc = j.row == h ? 0 : 1;
        if (rc)
            snprintf(why, wn, did == JDR_FMT3 ? "a JPEG of a kind it does not read" : "a damaged JPEG");
    }
    UIT_FREE(work);
    if (rc)
        UIT_FREE(j.px);
    else
        *px = j.px;
    return rc;
}
