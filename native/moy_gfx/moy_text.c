// The one UI text path (moy_text.h).

#include "moy_platform.h"

#include <string.h>

#include "moy_codec.h"
#include "moy_text.h"
#include "moy_path.h"

#pragma weak mg_path_glyph
#include "moy_gfx_base.h"
#include "moy_gfx_kernels.h"
#include "moy.h"

#include "moy_kmem.h"

// The shell's fonts, loaded at its start and again after a VM stop, which
// frees them: lasting, so in the region (moy_kmem.h), where the reload after
// a stop takes the room the stop gave back.
#define FONT_ALLOC(n) moy_kalloc((n), MOY_LIFE_BOARD, MOY_KMEM_PSRAM)
#define FONT_FREE(p) moy_kfree(p)

// Whether a font file is the image's own, which outlives the font: it is read
// there, with no copy. A host has no image but the bytes a test names.
#ifndef MOY_ON_BOARD
static const uint8_t *s_image;
static size_t s_image_n;
void moy_font_host_image(const uint8_t *at, size_t n) {
    s_image = at;
    s_image_n = n;
}
static bool moy_in_image(const void *p, size_t n) {
    uintptr_t at = (uintptr_t)p, start = (uintptr_t)s_image, end = start + s_image_n;
    return at >= start && at <= end && n <= end - at;
}
#endif

#define FONT_GLYPHS 96
#define FONT_FIRST 32

// --- the font rows -------------------------------------------------------------

// A version 2 font's tables, pointing into its file.
typedef struct {
    const uint8_t *index;       // MOY_FONT_INDEX bytes: a byte's record
    const uint8_t *rec;         // count records of MOY_FONT_RECORD bytes
    const uint8_t *kern;        // nkern pairs of MOY_FONT_PAIR bytes, ascending
    const uint8_t *cov;         // the glyphs' coverage
    int nkern, bpp, cell, h;
} font2_t;

// A row: petme128's (version 0: no advance table, every glyph one 8px cell,
// drawn by mg_text_raw's cell loop, which moy_gfx_kernels.c says why it keeps),
// a version 1 font's (mg_font_t, drawn by mg_text_font) or a version 2
// font's (font2_t, drawn a glyph at a time by mg_glyph_cov).
typedef struct {
    mg_font_t f;
    font2_t f2;
    uint8_t version, line, ascent;
    int8_t outline;             // moy_font_named: its family's MOY_PATH_* face, -1 none
    uint8_t em;                 // ...and the size its bitmaps are of
} row_t;

static const row_t PETME128 = {{moy_font_data, NULL, MOY_TEXT_CELL, MOY_TEXT_CELL, 1,
                                FONT_FIRST, FONT_GLYPHS},
                               {0}, 0, MOY_TEXT_CELL, MOY_TEXT_ASCENT, -1, 0};

// A loaded font: the file, and the row read out of it. An id is the
// slot's number (1 up) in its low byte and the slot's generation above, which
// moves on every free, so an id outlives its font only as a refusal.
typedef struct {
    row_t r;
    const uint8_t *buf;         // the file, `own`: a copy of it to free
    bool own;
    uint32_t gen;
    uint32_t n;                 // the file's length
} font_slot_t;

static font_slot_t s_fonts[MOY_FONT_SLOTS];
static uint32_t s_print = MOY_FONT_PETME128;
static uint32_t s_lanes[2];     // glyphs that read nothing, and that read

static font_slot_t *slot_of(uint32_t font) {
    uint32_t k = font & 0xffu;
    if (k < 1 || k > MOY_FONT_SLOTS) {
        return NULL;
    }
    font_slot_t *sl = &s_fonts[k - 1];
    return sl->buf != NULL && sl->gen == font >> 8 ? sl : NULL;
}

static const row_t *font_row(uint32_t font) {
    if (font == MOY_FONT_PETME128) {
        return &PETME128;
    }
    font_slot_t *sl = slot_of(font);
    return sl != NULL ? &sl->r : NULL;
}

static uint32_t u16_at(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8;
}

static uint32_t u24_at(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16;
}

// Check a version 1 file whose magic, version and size are checked.
static int font_check1(const uint8_t *src, size_t n) {
    int w = src[5], h = src[6], line = src[7], ascent = src[8];
    int first = src[9], count = src[10];
    if (w < 1 || w > MOY_FONT_CELL_MAX || h < 1 || h > MOY_FONT_CELL_MAX || line < h
        || line > MOY_FONT_LINE_MAX || ascent > h || count < 1 || first + count > 256
        || src[11] != 0) {
        return MOY_FONT_BAD;
    }
    size_t bpc = ((size_t)h + 7) / 8;
    size_t advs = ((size_t)count + 3) & ~(size_t)3;
    if (MOY_FONT_HEADER + advs + (size_t)count * (size_t)w * bpc != n) {
        return MOY_FONT_BAD;
    }
    const uint8_t *adv = src + MOY_FONT_HEADER;
    for (size_t i = 0; i < advs; i++) {
        if (i < (size_t)count ? adv[i] > MOY_FONT_LINE_MAX : adv[i] != 0) {
            return MOY_FONT_BAD;
        }
    }
    // A column's last byte holds the rows past 8 * (bpc - 1); a bit below h is refused.
    uint8_t below = (uint8_t)(0xffu << (h - 8 * (bpc - 1)) & 0xffu);
    const uint8_t *g = adv + advs;
    for (size_t c = 0; c < (size_t)count * (size_t)w; c++) {
        if (g[c * bpc + bpc - 1] & below) {
            return MOY_FONT_BAD;
        }
    }
    return MOY_FONT_OK;
}

// Check a version 2 file whose magic, version and size are checked: every
// table inside the file and filling it exactly, each record's coverage laid
// after the one before, a glyph's pad bits clear, the pairs ascending.
static int font_check2(const uint8_t *src, size_t n) {
    int bpp = src[5], line = src[6], ascent = src[7], cell = src[8], count = src[9];
    size_t nkern = u16_at(src + 10);
    if ((bpp != 1 && bpp != 2 && bpp != 4) || line < 1 || ascent > line || cell < 1
        || count < 1) {
        return MOY_FONT_BAD;
    }
    size_t recs = MOY_FONT_HEADER + MOY_FONT_INDEX;
    size_t pairs = recs + (size_t)count * MOY_FONT_RECORD;
    size_t cov = pairs + nkern * MOY_FONT_PAIR;
    if (cov > n) {
        return MOY_FONT_BAD;
    }
    for (int b = 0; b < MOY_FONT_INDEX; b++) {
        if (src[MOY_FONT_HEADER + b] >= count) {
            return MOY_FONT_BAD;
        }
    }
    size_t at = 0;
    for (int i = 0; i < count; i++) {
        const uint8_t *r = src + recs + (size_t)i * MOY_FONT_RECORD;
        int w = r[3], h = r[4];
        if ((w == 0) != (h == 0) || u24_at(r) != at) {
            return MOY_FONT_BAD;
        }
        size_t bits = (size_t)w * (size_t)h * (size_t)bpp;
        size_t bytes = (bits + 7) / 8;
        if (bytes > n - cov - at) {
            return MOY_FONT_BAD;
        }
        if (bits % 8 && src[cov + at + bytes - 1] & (0xffu >> (bits % 8))) {
            return MOY_FONT_BAD;
        }
        at += bytes;
    }
    if (cov + at != n) {
        return MOY_FONT_BAD;
    }
    uint32_t prev = 0;
    for (size_t k = 0; k < nkern; k++) {
        const uint8_t *p = src + pairs + k * MOY_FONT_PAIR;
        uint32_t key = (uint32_t)p[0] << 8 | p[1];
        if ((k > 0 && key <= prev) || p[2] == 0) {
            return MOY_FONT_BAD;
        }
        prev = key;
    }
    return MOY_FONT_OK;
}

// Check a font file (moy_text.h; docs/theme_and_shell_2026-11.md §3.7 has the format).
// Every field is read a byte at a time, so `src` may sit at any address.
static int font_check(const uint8_t *src, size_t n) {
    if (n > MOY_FONT_BYTES) {
        return MOY_FONT_BIG;
    }
    if (n < MOY_FONT_HEADER) {
        return MOY_FONT_SHORT;
    }
    if (memcmp(src, MOY_FONT_MAGIC, 4) != 0) {
        return MOY_FONT_MAGIC_BAD;
    }
    if (src[4] > MOY_FONT_VERSION) {
        return MOY_FONT_NEWER;
    }
    uint32_t size = (uint32_t)src[12] | (uint32_t)src[13] << 8 | (uint32_t)src[14] << 16
                    | (uint32_t)src[15] << 24;
    if (size != n) {
        return MOY_FONT_SHORT;
    }
    if (src[4] == 1) {
        return font_check1(src, n);
    }
    if (src[4] == 2) {
        return font_check2(src, n);
    }
    return MOY_FONT_BAD;
}

// A checked file's row, pointing into `buf`.
static void read_row(row_t *r, const uint8_t *buf) {
    memset(r, 0, sizeof(*r));
    r->version = buf[4];
    if (r->version == 1) {
        int count = buf[10];
        size_t advs = ((size_t)count + 3) & ~(size_t)3;
        r->f.adv = buf + MOY_FONT_HEADER;
        r->f.glyphs = buf + MOY_FONT_HEADER + advs;
        r->f.w = buf[5];
        r->f.h = buf[6];
        r->f.bpc = (uint8_t)((buf[6] + 7) / 8);
        r->f.first = buf[9];
        r->f.count = (uint8_t)count;
        r->line = buf[7];
        r->ascent = buf[8];
        return;
    }
    font2_t *f = &r->f2;
    int count = buf[9];
    f->index = buf + MOY_FONT_HEADER;
    f->rec = f->index + MOY_FONT_INDEX;
    f->kern = f->rec + (size_t)count * MOY_FONT_RECORD;
    f->nkern = (int)u16_at(buf + 10);
    f->cov = f->kern + (size_t)f->nkern * MOY_FONT_PAIR;
    f->bpp = buf[5];
    f->cell = buf[8];
    r->line = buf[6];
    r->ascent = buf[7];
    r->f.count = (uint8_t)count;
    int deep = 0;               // the most rows any glyph's ink reaches below the baseline
    for (int i = 0; i < count; i++) {
        const uint8_t *g = f->rec + (size_t)i * MOY_FONT_RECORD;
        int below = (int)g[4] - (int8_t)g[6];
        if (g[4] && below > deep) {
            deep = below;
        }
    }
    f->h = r->ascent + deep;
}

void moy_font_named(uint32_t font, const uint8_t *name, size_t n) {
    static const struct { const char *fam; uint8_t face, bold; } FAMS[] = {
        {"atkinson-", MOY_PATH_SANS, MOY_PATH_SANS_BOLD},
        {"inter-", MOY_PATH_INTER_BOOK, MOY_PATH_INTER},
        {"daysans-", MOY_PATH_DAY_BOOK, MOY_PATH_DAY}};
    if (font_row(font) == NULL || (font & 0xff) == 0) {
        return;
    }
    row_t *r = &s_fonts[(font & 0xff) - 1].r;
    for (size_t i = 0; i < sizeof FAMS / sizeof FAMS[0]; i++) {
        size_t k = strlen(FAMS[i].fam);
        if (n < k + 6 || memcmp(name, FAMS[i].fam, k) != 0) {
            continue;
        }
        int num[2] = {0, 0};
        for (int w = 0; w < 2; w++, k++) {
            for (; k < n && name[k] >= '0' && name[k] <= '9'; k++) {
                num[w] = num[w] * 10 + name[k] - '0';
            }
        }
        if (num[0] > 0 && num[0] < 256) {
            r->em = (uint8_t)num[0];
            r->outline = (int8_t)(num[1] >= 600 ? FAMS[i].bold : FAMS[i].face);
        }
    }
}

// The two moments a session loads a font at (moy_text.h): each block is a late
// site of its own (moy_kmem_late.h), where any other font loaded after the
// mark is a mistake THE LATE CHECK stops at.
static uint8_t *font_changed(size_t n) {
    return FONT_ALLOC(n);
}

static uint8_t *font_opened(size_t n) {
    return FONT_ALLOC(n);
}

int moy_font_load(const uint8_t *src, size_t n, moy_font_when_t when, uint32_t *id) {
    int rc = font_check(src, n);
    if (rc != MOY_FONT_OK) {
        return rc;
    }
    int k = 0;
    while (k < MOY_FONT_SLOTS && s_fonts[k].buf != NULL) {
        k++;
    }
    if (k == MOY_FONT_SLOTS) {
        return MOY_FONT_FULL;
    }
    font_slot_t *sl = &s_fonts[k];
    const uint8_t *buf = src;
    sl->own = !moy_in_image(src, n);
    if (sl->own) {
        uint8_t *copy = when == MOY_FONT_CHANGED ? font_changed(n)
                        : when == MOY_FONT_OPENED ? font_opened(n) : FONT_ALLOC(n);
        if (copy == NULL) {
            return MOY_FONT_NOMEM;
        }
        memcpy(copy, src, n);
        buf = copy;
    }
    sl->buf = buf;
    sl->n = (uint32_t)n;
    read_row(&sl->r, buf);
    sl->r.outline = -1;
    sl->gen = (sl->gen + 1) & 0xffffffu;
    if (sl->gen == 0) {
        sl->gen = 1;
    }
    *id = (sl->gen << 8) | (uint32_t)(k + 1);
    return MOY_FONT_OK;
}

const uint8_t *moy_font_bytes(uint32_t font, size_t *n) {
    const font_slot_t *sl = slot_of(font);
    if (n != NULL) {
        *n = sl != NULL ? sl->n : 0;
    }
    return sl != NULL ? sl->buf : NULL;
}

int moy_font_free(uint32_t font) {
    font_slot_t *sl = slot_of(font);
    if (sl == NULL) {
        return 0;
    }
    if (sl->own) {
        FONT_FREE((uint8_t *)sl->buf);
    }
    sl->buf = NULL;
    memset(&sl->r, 0, sizeof(sl->r));
    if (s_print == font) {
        s_print = MOY_FONT_PETME128;
    }
    return 1;
}

void moy_font_reset(void) {
    for (int k = 0; k < MOY_FONT_SLOTS; k++) {
        if (s_fonts[k].buf != NULL) {
            moy_font_free((s_fonts[k].gen << 8) | (uint32_t)(k + 1));
        }
    }
}

void moy_text_vm_stop(void) {
    moy_font_reset();
}

void moy_text_lanes(uint32_t out[2]) {
    out[0] = s_lanes[0];
    out[1] = s_lanes[1];
}

uint32_t moy_text_print_font(void) {
    return s_print;
}

int64_t moy_text_print_font_use(uint32_t font) {
    if (font_row(font) == NULL) {
        return -1;
    }
    uint32_t was = s_print;
    s_print = font;
    return was;
}

int moy_font_info(uint32_t font, moy_font_info_t *out) {
    const row_t *r = font_row(font);
    if (r == NULL) {
        return 0;
    }
    out->line = r->line;
    out->ascent = r->ascent;
    out->version = r->version;
    if (r->version == 2) {
        out->w = r->f2.cell;
        out->h = r->f2.h;
        out->first = 0;
        out->count = r->f.count;
        out->bpp = r->f2.bpp;
        return 1;
    }
    out->w = r->f.w;
    out->h = r->f.h;
    out->first = r->f.first;
    out->count = r->f.count;
    out->bpp = 1;
    return 1;
}

// One byte's advance in a version 1 font, unscaled.
static int advance(const mg_font_t *f, uint8_t b) {
    int gi = (int)b - f->first;
    if (gi < 0 || gi >= f->count) {
        gi = 0;
    }
    return f->adv[gi];
}

// --- a version 2 font's glyphs ---------------------------------------------------

static const uint16_t BYTE_MAP[] = MOY_FONT_BYTE_MAP;

// A byte that continues a UTF-8 sequence (10xxxxxx).
static int cont(uint8_t b) {
    return (b & 0xC0) == 0x80;
}

// The letter `base` and combining mark U+0300 + `mark` make (moy_text.h), 0
// where they make none a font draws: each row a mark, its bases and what
// they make, in the bases' order.
static int32_t composed(int32_t base, int32_t mark) {
    static const struct {
        uint8_t mark;
        const char *bases;
        uint16_t made[12];
    } MADE[] = {
        {0x00, "AEIOUaeiou", {0xC0, 0xC8, 0xCC, 0xD2, 0xD9, 0xE0, 0xE8, 0xEC, 0xF2, 0xF9}},
        {0x01, "AEIOUYaeiouy", {0xC1, 0xC9, 0xCD, 0xD3, 0xDA, 0xDD, 0xE1, 0xE9, 0xED, 0xF3, 0xFA,
                                0xFD}},
        {0x01, "Cc", {0x106, 0x107}},
        {0x02, "AEIOUaeiou", {0xC2, 0xCA, 0xCE, 0xD4, 0xDB, 0xE2, 0xEA, 0xEE, 0xF4, 0xFB}},
        {0x03, "ANOano", {0xC3, 0xD1, 0xD5, 0xE3, 0xF1, 0xF5}},
        {0x08, "AEIOUaeiouy", {0xC4, 0xCB, 0xCF, 0xD6, 0xDC, 0xE4, 0xEB, 0xEF, 0xF6, 0xFC, 0xFF}},
        {0x0A, "Aa", {0xC5, 0xE5}},
        {0x0C, "CcSsZz", {0x10C, 0x10D, 0x160, 0x161, 0x17D, 0x17E}},
        {0x27, "Cc", {0xC7, 0xE7}},
    };
    if (base < 'A' || base > 'z') {
        return 0;
    }
    for (size_t r = 0; r < sizeof(MADE) / sizeof(MADE[0]); r++) {
        if (MADE[r].mark != mark) {
            continue;
        }
        const char *at = strchr(MADE[r].bases, (int)base);
        if (at != NULL) {
            return MADE[r].made[at - MADE[r].bases];
        }
    }
    return 0;
}

// The byte the codepoint at s[*i] draws at (moy_text.h), *i moved past it and
// past the marks and zero-width codepoints that follow it: a malformed
// sequence is its first byte alone, at byte 0.
static int next_byte(const uint8_t *s, size_t n, size_t *i) {
    int32_t cp = moy_utf8_next(s, n, i);
    while (cp >= 0 && *i < n && s[*i] >= 0xCC) {
        size_t j = *i;
        int32_t m = moy_utf8_next(s, n, &j);
        if (m >= 0x300 && m <= 0x36F) {
            int32_t made = composed(cp, m - 0x300);
            cp = made ? made : cp;
        } else if (!(m >= 0x200B && m <= 0x200D) && m != 0xFE0F && m != 0xFEFF) {
            break;
        }
        *i = j;
    }
    if (cp < 0x80) {
        return cp < 0 ? 0 : cp;
    }
    if (cp >= 0xA0 && cp <= 0xFF) {
        return (int)cp;
    }
    for (size_t k = 0; k < sizeof(BYTE_MAP) / sizeof(BYTE_MAP[0]); k++) {
        if (BYTE_MAP[k] == cp) {
            return 0x80 + (int)k;
        }
    }
    return 0;
}

static const uint8_t *rec_of(const font2_t *f, int b) {
    return f->rec + (size_t)f->index[b] * MOY_FONT_RECORD;
}

// The kerning between bytes a and b, unscaled: a binary search of the pairs.
static int kern(const font2_t *f, int a, int b) {
    uint32_t key = (uint32_t)a << 8 | (uint32_t)b;
    int lo = 0, hi = f->nkern;
    while (lo < hi) {
        int mid = (lo + hi) >> 1;
        const uint8_t *p = f->kern + (size_t)mid * MOY_FONT_PAIR;
        uint32_t k = (uint32_t)p[0] << 8 | p[1];
        if (k == key) {
            return (int8_t)p[2];
        }
        if (k < key) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return 0;
}

// A walk over a version 2 font's glyphs: each step's byte and the pen's
// position before it, kerning applied, unscaled.
typedef struct {
    const font2_t *f;
    const uint8_t *s;
    size_t n, i;
    int prev, pen;
} walk_t;

static void walk_start(walk_t *w, const font2_t *f, const uint8_t *s, size_t n) {
    w->f = f;
    w->s = s;
    w->n = n;
    w->i = 0;
    w->prev = -1;
    w->pen = 0;
}

// The next glyph's byte, *at the pen's x for it; -1 at the end. The pen then
// stands past its advance.
static int walk_next(walk_t *w, int *at) {
    if (w->i >= w->n) {
        return -1;
    }
    int b = next_byte(w->s, w->n, &w->i);
    if (w->prev >= 0 && w->f->nkern) {
        w->pen += kern(w->f, w->prev, b);
    }
    *at = w->pen;
    w->pen += rec_of(w->f, b)[7];
    w->prev = b;
    return b;
}

static int width2(const font2_t *f, const uint8_t *s, size_t n) {
    walk_t w;
    int at;
    walk_start(&w, f, s, n);
    while (walk_next(&w, &at) >= 0) {
    }
    return w.pen;
}

// The bytes of the longest run of whole glyphs that draws in maxw pixels,
// unscaled; its width into *wout.
static size_t fit2(const font2_t *f, const uint8_t *s, size_t n, int maxw, int *wout) {
    walk_t w;
    int at;
    size_t keep = 0;
    int kept = 0;
    walk_start(&w, f, s, n);
    while (walk_next(&w, &at) >= 0) {
        if (w.pen > maxw) {
            break;
        }
        keep = w.i;
        kept = w.pen;
    }
    if (wout != NULL) {
        *wout = kept;
    }
    return keep;
}

// One pass of a version 2 font's string through the glyph lane: its ink, the
// known background's box in buffer space (kx0 > kx1 for none), and the right
// edge of the glyphs the pass has drawn, which a glyph left of it overlaps.
typedef struct {
    const moy_text_target_t *t;
    const row_t *r;
    mg_ink_t ink;
    int scale;
    int kx0, ky0, kx1, ky1;
    int xr;
    int whole;                  // every weight 0 or 256: 1 bpp opaque ink, never a read
} pass_t;

// Draw one glyph of byte b with its pen at (x, y + ascent), unscaled offsets
// at the pass's scale: from the ramp when the part of it the clip keeps lies
// in the known box and right of every glyph before it, else reading.
static void glyph2(pass_t *p, int b, int x, int y) {
    const moy_text_target_t *t = p->t;
    const font2_t *f = &p->r->f2;
    const uint8_t *g = rec_of(f, b);
    if (g[3] == 0) {
        return;
    }
    int scale = p->scale;
    int gx = x + (int8_t)g[5] * scale - t->cam_x;
    int gy = y + ((int)p->r->ascent - (int8_t)g[6]) * scale - t->cam_y;
    int gx1 = gx + g[3] * scale, gy1 = gy + g[4] * scale;
    int x0 = gx > t->cx0 ? gx : t->cx0, x1 = gx1 < t->cx1 ? gx1 : t->cx1;
    int y0 = gy > t->cy0 ? gy : t->cy0, y1 = gy1 < t->cy1 ? gy1 : t->cy1;
    int known = gx >= p->xr && x0 >= p->kx0 && x1 <= p->kx1 && y0 >= p->ky0 && y1 <= p->ky1;
    #ifdef MOY_GFX_NO_TOOLKIT
    mg_glyph_cov(t->px, t->cap, t->dw, f->cov + u24_at(g), g[3], g[4], f->bpp, gx, gy, &p->ink,
                 known, scale, t->cx0, t->cy0, t->cx1, t->cy1);
    #else
    int face = p->r->outline;
    if (t->light) {
        face = face == MOY_PATH_SANS_BOLD ? MOY_PATH_SANS : face == MOY_PATH_INTER ? MOY_PATH_INTER_BOOK
            : face == MOY_PATH_DAY ? MOY_PATH_DAY_BOOK : face;
    }
    if (t->smooth && scale > 1 && face >= 0 && mg_path_glyph != NULL
            && mg_path_glyph(t->px, t->cap, t->dw, face, p->r->em * scale * 64, x * 64,
                             (y + p->r->ascent * scale) * 64, b, p->ink.col, t->cam_x, t->cam_y,
                             t->cx0, t->cy0, t->cx1, t->cy1) == 1) {
        s_lanes[1]++;
        p->xr = gx1 > p->xr ? gx1 : p->xr;
        return;
    }
    (t->smooth && scale > 1 ? mg_glyph_smooth : mg_glyph_cov)(
        t->px, t->cap, t->dw, f->cov + u24_at(g), g[3], g[4], f->bpp, gx, gy, &p->ink,
        known, scale, t->cx0, t->cy0, t->cx1, t->cy1);
    #endif
    s_lanes[known || p->whole ? 0 : 1]++;
    if (gx1 > p->xr) {
        p->xr = gx1;
    }
}

// --- measuring -----------------------------------------------------------------

size_t moy_text_fit(const uint8_t *s, size_t n, size_t cells) {
    if (n <= cells) {
        return n;
    }
    size_t k = cells;
    while (k > 0 && cont(s[k])) {
        k--;        // s[k] continues the codepoint that s[k - 1] is part of
    }
    return k;
}

int moy_text_width(uint32_t font, const uint8_t *s, size_t n, int scale) {
    const row_t *r = font_row(font);
    if (r == NULL) {
        return 0;
    }
    if (scale < 1) {
        scale = 1;
    }
    if (r->version == 2) {
        return width2(&r->f2, s, n) * scale;
    }
    const mg_font_t *f = &r->f;
    if (f->adv == NULL) {
        return (int)n * f->w * scale;
    }
    int w = 0;
    for (size_t i = 0; i < n; i++) {
        w += advance(f, s[i]);
    }
    return w * scale;
}

int moy_text_ink(uint32_t font, const uint8_t *s, size_t n, int scale, int *x0, int *x1) {
    int w = moy_text_width(font, s, n, scale);
    *x0 = 0;
    *x1 = w;
    const row_t *r = font_row(font);
    if (r == NULL || r->version != 2) {
        return r != NULL && w > 0;
    }
    scale = scale < 1 ? 1 : scale;
    walk_t k;
    int at, b, lo = 0, hi = 0, any = 0;
    walk_start(&k, &r->f2, s, n);
    while ((b = walk_next(&k, &at)) >= 0) {
        const uint8_t *g = rec_of(&r->f2, b);
        if (g[3] == 0) {
            continue;
        }
        int a = at + (int8_t)g[5], e = a + g[3];
        lo = any && lo < a ? lo : a;
        hi = any && hi > e ? hi : e;
        any = 1;
    }
    if (any) {
        *x0 = lo * scale;
        *x1 = hi * scale;
    }
    return any;
}

int moy_text_covers(uint32_t font, const uint8_t *s, size_t n) {
    const row_t *r = font_row(font);
    if (r == NULL) {
        return 0;
    }
    size_t i = 0;
    while (i < n) {
        if (r->version == 2) {
            int b = next_byte(s, n, &i);
            if (b != ' ' && r->f2.index[b] == 0) {
                return 0;
            }
        } else {
            uint8_t b = s[i++];
            if (b < 0x20 || b > 0x7E) {
                return 0;
            }
        }
    }
    return 1;
}

size_t moy_text_fit_px(uint32_t font, const uint8_t *s, size_t n, int maxw, int scale) {
    const row_t *r = font_row(font);
    if (r == NULL || maxw < 0) {
        return 0;
    }
    if (scale < 1) {
        scale = 1;
    }
    if (r->version == 2) {
        return fit2(&r->f2, s, n, maxw / scale, NULL);
    }
    const mg_font_t *f = &r->f;
    if (f->adv == NULL) {
        return moy_text_fit(s, n, (size_t)(maxw / (f->w * scale)));
    }
    size_t k = 0;
    for (int at = 0; k < n; k++) {
        at += advance(f, s[k]) * scale;
        if (at > maxw) {
            break;
        }
    }
    return moy_text_fit(s, n, k);
}

// The ellipsis's advance in a version 2 font, unscaled, with the pair before
// it from byte `last`; 0 where the font does not cover it.
static int ellipsis_w(const font2_t *f, int last) {
    if (f->index[MOY_FONT_ELLIPSIS] == 0) {
        return 0;
    }
    int k = last >= 0 && f->nkern ? kern(f, last, MOY_FONT_ELLIPSIS) : 0;
    return k + rec_of(f, MOY_FONT_ELLIPSIS)[7];
}

// The last glyph byte of s[0..n) in a version 2 font, -1 for none.
static int last_byte(const uint8_t *s, size_t n) {
    size_t i = 0;
    int b = -1;
    while (i < n) {
        b = next_byte(s, n, &i);
    }
    return b;
}

size_t moy_text_cut_px(uint32_t font, const uint8_t *s, size_t n, int maxw, int scale,
                       int *ellipsis) {
    *ellipsis = 0;
    const row_t *r = font_row(font);
    if (r == NULL || maxw < 0) {
        return 0;
    }
    if (scale < 1) {
        scale = 1;
    }
    size_t all = moy_text_fit_px(font, s, n, maxw, scale);
    if (all == n || r->version != 2 || r->f2.index[MOY_FONT_ELLIPSIS] == 0) {
        return all;
    }
    const font2_t *f = &r->f2;
    int room = maxw / scale;
    size_t k = fit2(f, s, n, room, NULL);
    for (;;) {
        while (k > 0 && s[k - 1] == ' ') {
            k--;
        }
        if (k == 0 || width2(f, s, k) + ellipsis_w(f, last_byte(s, k)) <= room) {
            break;
        }
        k--;                    // one glyph back: to the codepoint before s[k]
        while (k > 0 && cont(s[k])) {
            k--;
        }
    }
    if (ellipsis_w(f, last_byte(s, k)) + (k ? width2(f, s, k) : 0) > room) {
        return all;             // not even the ellipsis fits
    }
    *ellipsis = 1;
    return k;
}

static moy_target_dma_fn s_dma;
static int s_dma_least;

void moy_target_dma(moy_target_dma_fn fn, int least) {
    s_dma = fn;
    s_dma_least = least > 0 ? least : 1;
}

void moy_target_fill(const moy_text_target_t *t, int x, int y, int w, int h, uint16_t col) {
    int stride = t->dw;
    if (stride <= 0 || t->px == NULL) {
        return;
    }
    x -= t->cam_x;
    y -= t->cam_y;
    int x0 = t->cx0 > x ? t->cx0 : x;
    int y0 = t->cy0 > y ? t->cy0 : y;
    int x1 = x + w < t->cx1 ? x + w : t->cx1;
    int y1 = y + h < t->cy1 ? y + h : t->cy1;
    if (x0 < 0) {
        x0 = 0;
    }
    if (y0 < 0) {
        y0 = 0;
    }
    if (x1 > stride) {
        x1 = stride;
    }
    int rows = (int)(t->cap / (size_t)stride);
    if (y1 > rows) {
        y1 = rows;
    }
    if (x1 <= x0 || y1 <= y0) {
        return;
    }
    if (s_dma != NULL && (x1 - x0) * (y1 - y0) >= s_dma_least
        && s_dma(t->px, (size_t)rows * (size_t)stride, stride, x0, y0, x1 - x0, y1 - y0, col)) {
        return;
    }
    for (int row = y0; row < y1; row++) {
        mg_fill_run(t->px + (size_t)row * (size_t)stride + (size_t)x0, (size_t)(x1 - x0), col);
    }
}

// A version 2 font's text at (x, y) in `col` at `alpha` (0..256), with the
// ellipsis after it when `ell`; the known background `bg` (below 0 for none)
// in box k (buffer space).
static void draw2(const moy_text_target_t *t, const row_t *r, const uint8_t *s, size_t n,
                  int x, int y, uint16_t col, int alpha, int scale, int ell, int32_t bg,
                  const int k[4]) {
    pass_t p = {t, r, {0}, scale, k[0], k[1], k[2], k[3], INT32_MIN,
                r->f2.bpp == 1 && alpha == 256};
    mg_ink(&p.ink, col, r->f2.bpp, alpha, bg, moy_gfx_swapped);
    if (bg < 0) {
        p.kx0 = 1;
        p.kx1 = 0;
    }
    walk_t w;
    int at, b;
    walk_start(&w, &r->f2, s, n);
    while ((b = walk_next(&w, &at)) >= 0) {
        glyph2(&p, b, x + at * scale, y);
    }
    if (ell) {
        int kp = w.prev >= 0 && r->f2.nkern ? kern(&r->f2, w.prev, MOY_FONT_ELLIPSIS) : 0;
        glyph2(&p, MOY_FONT_ELLIPSIS, x + (w.pen + kp) * scale, y);
    }
}

// One pass of the string in whichever lane its row draws.
static void draw_row(const moy_text_target_t *t, const row_t *r, const uint8_t *s, size_t n,
                     int x, int y, uint16_t col, int alpha, int scale, int ell, int32_t bg,
                     const int k[4]) {
    const mg_font_t *f = &r->f;
    if (r->version == 2) {
        draw2(t, r, s, n, x, y, col, alpha, scale, ell, bg, k);
    } else if (f->adv == NULL) {
        mg_text_raw(t->px, t->cap, t->dw, s, n, x, y, col, moy_font_data, FONT_GLYPHS,
                    FONT_FIRST, scale, t->cam_x, t->cam_y, t->cx0, t->cy0, t->cx1, t->cy1);
    } else {
        mg_text_font(t->px, t->cap, t->dw, s, n, x, y, col, f, scale, t->cam_x, t->cam_y,
                     t->cx0, t->cy0, t->cx1, t->cy1);
    }
}

int moy_text(const moy_text_target_t *t, uint32_t font, uint8_t source,
             const uint8_t *s, size_t n, int x, int y, uint16_t col, int scale,
             int align, int maxw) {
    return moy_text_paint(t, font, source, s, n, x, y, col, scale, align, maxw, NULL);
}

int moy_text_glyph(const moy_text_target_t *t, uint32_t font, int index, int x, int y,
                   uint16_t col, int scale) {
    return moy_text_glyph_a(t, font, index, x, y, col, scale, 256);
}

int moy_text_glyph_a(const moy_text_target_t *t, uint32_t font, int index, int x, int y,
                     uint16_t col, int scale, int alpha) {
    const row_t *r = font_row(font);
    if (r == NULL || r->version != 2 || index < 0 || index >= MOY_FONT_INDEX) {
        return -1;
    }
    if (scale < 1) {
        scale = 1;
    }
    const font2_t *f = &r->f2;
    if (t != NULL && t->px != NULL) {
        pass_t p = {t, r, {0}, scale, 1, 0, 0, 0, INT32_MIN, f->bpp == 1};
        mg_ink(&p.ink, col, f->bpp, alpha, MOY_TEXT_BG_READ, moy_gfx_swapped);
        glyph2(&p, index, x, y);
    }
    return rec_of(f, index)[7] * scale;
}

int moy_text_glyph_ink(uint32_t font, int index, int *x0, int *x1) {
    const row_t *r = font_row(font);
    if (r == NULL || r->version != 2 || index < 0 || index >= MOY_FONT_INDEX) {
        return 0;
    }
    const uint8_t *g = rec_of(&r->f2, index);
    if (g[3] == 0) {
        return 0;
    }
    *x0 = (int8_t)g[5];
    *x1 = *x0 + g[3];
    return 1;
}

int moy_text_paint(const moy_text_target_t *t, uint32_t font, uint8_t source,
                   const uint8_t *s, size_t n, int x, int y, uint16_t col, int scale,
                   int align, int maxw, const moy_text_paint_t *p) {
    const row_t *r = font_row(font);
    if (source > MOY_TEXT_DATA || r == NULL) {
        return -1;          // a literal never reaches the raster
    }
    if (scale < 1) {
        scale = 1;
    }
    int ell = 0;
    if (maxw >= 0) {
        n = moy_text_cut_px(font, s, n, maxw, scale, &ell);
    }
    const mg_font_t *f = &r->f;
    int w;
    if (r->version == 2) {
        w = (width2(&r->f2, s, n) + (ell ? ellipsis_w(&r->f2, last_byte(s, n)) : 0)) * scale;
    } else {
        w = f->adv == NULL ? (int)n * f->w * scale : moy_text_width(font, s, n, scale);
    }
    if (maxw >= 0) {
        if (align == MOY_TEXT_CENTER) {
            int d = maxw - w;
            x += d >= 0 ? d / 2 : -((1 - d) / 2);    // floor, as `//` is
        } else if (align == MOY_TEXT_RIGHT) {
            x += maxw - w;
        }
    }
    if ((n > 0 || ell) && t != NULL && t->px != NULL) {
        int32_t bg = MOY_TEXT_BG_READ;
        int k[4] = {0, 0, 0, 0};
        if (p != NULL && p->bg >= 0 && p->bw > 0 && p->bh > 0) {
            bg = p->bg & 0xFFFF;
            k[0] = p->bx - t->cam_x;
            k[1] = p->by - t->cam_y;
            k[2] = k[0] + p->bw;
            k[3] = k[1] + p->bh;
        }
        if (p != NULL && p->shadow >= 0 && p->shadow_a > 0) {
            int a = p->shadow_a > 255 ? 255 : p->shadow_a;
            draw_row(t, r, s, n, x + p->shadow_dx * scale, y + p->shadow_dy * scale,
                     (uint16_t)p->shadow, a + (a >> 7), scale, ell, bg, k);
            bg = MOY_TEXT_BG_READ;
        }
        draw_row(t, r, s, n, x, y, col, 256, scale, ell, bg, k);
    }
    return w;
}

// --- wrap ----------------------------------------------------------------------

// One byte's advance in pixels, for petme128's row (a cell, no table) too.
static size_t adv_px(const mg_font_t *f, uint8_t b) {
    return f->adv == NULL ? (size_t)f->w : (size_t)advance(f, b);
}

// How many leading bytes of s[0..n) fit in `maxw` pixels of r's advances.
static size_t fit_bytes(const row_t *r, const uint8_t *s, size_t n, size_t maxw) {
    if (r->version == 2) {
        return fit2(&r->f2, s, n, maxw > 0x7fffffff ? 0x7fffffff : (int)maxw, NULL);
    }
    const mg_font_t *f = &r->f;
    size_t k = 0, at = 0;
    for (; k < n; k++) {
        at += adv_px(f, s[k]);
        if (at > maxw) {
            break;
        }
    }
    return k;
}

// The whitespace str.split() splits on, in ASCII.
static int space(uint8_t b) {
    return b == ' ' || (b >= '\t' && b <= '\r') || (b >= 0x1c && b <= 0x1f);
}

typedef struct {
    moy_text_line_t *lines;
    int cap, count;
} sink_t;

static void emit(sink_t *k, size_t off, size_t len, int collapse) {
    if (k->count < k->cap) {
        moy_text_line_t *l = &k->lines[k->count];
        l->off = (uint16_t)off;
        l->len = (uint16_t)len;
        l->collapse = (uint8_t)collapse;
    }
    k->count++;
}

// The width of s[0..n): its bytes, or with `r` its advances in pixels.
static size_t span_w(const row_t *r, const uint8_t *s, size_t n) {
    if (r == NULL) {
        return n;
    }
    if (r->version == 2) {
        return (size_t)width2(&r->f2, s, n);
    }
    const mg_font_t *f = &r->f;
    size_t w = 0;
    for (size_t i = 0; i < n; i++) {
        w += adv_px(f, s[i]);
    }
    return w;
}

// `cols` is a line's width: in bytes, or with `f` in pixels of f's advances.
static void wrap_words(sink_t *k, const uint8_t *s, size_t n, size_t cols,
                       const row_t *f) {
    size_t i = 0;
    int have = 0;               // a line is open
    size_t ls = 0, le = 0;      // its span
    size_t lw = 0;              // its width, words joined by single spaces
    size_t sp = span_w(f, (const uint8_t *)" ", 1);
    int collapse = 0;
    for (;;) {
        while (i < n && space(s[i])) {
            i++;
        }
        if (i >= n) {
            break;
        }
        size_t ws = i;
        while (i < n && !space(s[i])) {
            i++;
        }
        size_t ww = span_w(f, s + ws, i - ws);
        if (have && lw + sp + ww <= cols) {
            if (ws - le != 1 || s[le] != ' ') {
                collapse = 1;
            }
            le = i;
            lw += sp + ww;
            continue;
        }
        if (!have && ww <= cols) {
            have = 1;
            ls = ws;
            le = i;
            lw = ww;
            collapse = 0;
            continue;
        }
        if (have) {
            emit(k, ls, le - ls, collapse);
            have = 0;
        }
        if (ww <= cols) {
            have = 1;
            ls = ws;
            le = i;
            lw = ww;
            collapse = 0;
        } else {
            // A word longer than a line: a line of its own, cut at a codepoint.
            size_t wn = i - ws;
            size_t fit = f == NULL ? moy_text_fit(s + ws, wn, cols)
                                   : moy_text_fit(s + ws, wn, fit_bytes(f, s + ws, wn, cols));
            if (fit > 0) {
                emit(k, ws, fit, 0);
            }
        }
    }
    if (have) {
        emit(k, ls, le - ls, collapse);
    }
}

// The bytes of the codepoint at s[0] (at least 1, at most what is left).
static size_t cp_len(const uint8_t *s, size_t n) {
    size_t k = 1;
    while (k < n && cont(s[k])) {
        k++;
    }
    return k;
}

static void wrap_panel(sink_t *k, const uint8_t *s, size_t n, size_t cols) {
    size_t t = 0;
    for (;;) {
        size_t pe = t;
        while (pe < n && s[pe] != '\n') {
            pe++;
        }
        size_t ls = t, ln = 0;
        size_t w = t;
        for (;;) {
            size_t we = w;
            while (we < pe && s[we] != ' ') {
                we++;
            }
            size_t wn = we - w;
            while (wn > cols) {
                if (ln) {
                    emit(k, ls, ln, 0);
                    ln = 0;
                }
                size_t c = moy_text_fit(s + w, wn, cols);
                if (c == 0) {
                    c = cp_len(s + w, wn);   // a codepoint wider than a line
                }
                emit(k, w, c, 0);
                w += c;
                wn -= c;
            }
            if (ln == 0) {
                ls = w;
                ln = wn;
            } else if (ln + 1 + wn <= cols) {
                ln += 1 + wn;
            } else {
                emit(k, ls, ln, 0);
                ls = w;
                ln = wn;
            }
            if (we >= pe) {
                break;
            }
            w = we + 1;
        }
        emit(k, ls, ln, 0);
        if (pe >= n) {
            return;
        }
        t = pe + 1;
    }
}

int moy_text_wrap(uint32_t font, const uint8_t *s, size_t n, int cols, int mode,
                  moy_text_line_t *lines, int cap) {
    sink_t k = {lines, cap, 0};
    if (font_row(font) == NULL || cols < 1 || n > 0xFFFF) {
        return 0;
    }
    if (mode == MOY_WRAP_PANEL) {
        wrap_panel(&k, s, n, (size_t)cols);
    } else {
        wrap_words(&k, s, n, (size_t)cols, mode == MOY_WRAP_WORDS_PX ? font_row(font) : NULL);
    }
    return k.count;
}

size_t moy_text_collapse(const uint8_t *s, const moy_text_line_t *line, uint8_t *out) {
    const uint8_t *p = s + line->off;
    size_t n = line->len, o = 0;
    int gap = 0;
    for (size_t i = 0; i < n; i++) {
        if (space(p[i])) {
            gap = 1;
            continue;
        }
        if (gap && o) {
            out[o++] = ' ';
        }
        gap = 0;
        out[o++] = p[i];
    }
    return o;
}
