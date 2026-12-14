// moy_term: the terminal's cell grid. moy_term.h has the contract.

#include <stdio.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_term.h"

// The console's palette, its first sixteen the base colours: native/moy_ui's
// generated tables, or moy_sh_palette.c on an image without the toolkit (the
// Zeros). Weak: NULL in a build that links neither.
#if __has_include("moy_ui_tables.h")
#include "moy_ui_tables.h"
#else
extern const uint32_t moy_theme_moy64[64];
#endif
#pragma weak moy_theme_moy64

#define BLANK ((uint32_t)' ' | (MOY_TERM_INK << MOY_TERM_FG_AT))
#define PARAMS 16
#define TAB 8
#define NONE 0xFFFFFFFFu

enum { GROUND, ESC, CSI, SKIP, G0 };

// DEC special graphics (ESC ( 0), 0x5F-0x7E: the line drawing a full-screen
// program borders its panes with
static const uint16_t DEC_GRAPHICS[32] = {
    0x00A0, 0x25C6, 0x2592, 0x2409, 0x240C, 0x240D, 0x240A, 0x00B0,
    0x00B1, 0x2424, 0x240B, 0x2518, 0x2510, 0x250C, 0x2514, 0x253C,
    0x23BA, 0x23BB, 0x2500, 0x23BC, 0x23BD, 0x251C, 0x2524, 0x2534,
    0x252C, 0x2502, 0x2264, 0x2265, 0x03C0, 0x2260, 0x00A3, 0x00B7,
};

struct moy_term {
    moy_term_alloc_fn alloc;
    moy_term_free_fn free;
    void *ctx;
    int cols, rows, cap;
    uint32_t *cell;                     // cap lines of cols cells
    int head;                           // the ring's index of held line 0
    int n;                              // lines held, at least rows
    uint32_t base;                      // held line 0's number
    int cx, cy;                         // the cursor; cy a screen row
    int used;                           // the screen rows the view shows
    int wrap;                           // the last column written: wrap at the next
    int shown;
    uint32_t attr;
    int sx, sy;
    uint32_t sattr;
    int top, bot;                       // the scroll region's rows (DECSTBM)
    uint32_t *alt;                      // the main screen's rows while the alternate is up
    int alt_on, alt_cols, alt_rows, alt_used;
    int lnm;                            // LF is a new line at column 0 (the default)
    int irm;                            // insert mode: a character pushes the line right
    int awm;                            // autowrap (the default)
    int dec;                            // G0 is the line drawing
    uint32_t last;                      // the last character put, which REP repeats
    uint8_t st, priv;
    int np;
    int par[PARAMS];
    uint32_t u8;                        // a UTF-8 sequence being read
    int u8n;
    uint32_t low;                       // the lowest line changed since the take
    uint32_t gen;
};

static uint32_t *held(const moy_term_t *t, int i) {
    return t->cell + (size_t)((t->head + i) % t->cap) * (size_t)t->cols;
}

static uint32_t *line(const moy_term_t *t, int y) {
    return held(t, t->n - t->rows + y);
}

static void fill(uint32_t *p, int n) {
    for (int i = 0; i < n; i++) {
        p[i] = BLANK;
    }
}

static void changed(moy_term_t *t, int y) {
    uint32_t at = t->base + (uint32_t)(t->n - t->rows + y);
    if (t->low == NONE || at < t->low) {
        t->low = at;
    }
    t->gen++;
}

static void see_cursor(moy_term_t *t) {
    if (t->cy + 1 > t->used) {
        t->used = t->cy + 1;
    }
    t->gen++;
}

static int clamp(int v, int lo, int hi) {
    return v < lo ? lo : v > hi ? hi : v;
}

static void blank_all(moy_term_t *t) {
    for (int i = 0; i < t->n; i++) {
        fill(held(t, i), t->cols);
    }
}

moy_term_t *moy_term_new(int cols, int rows, int lines, moy_term_alloc_fn alloc,
                         moy_term_free_fn free, void *ctx) {
    if (cols < 1 || rows < 1) {
        return NULL;
    }
    if (lines < rows) {
        lines = rows;
    }
    moy_term_t *t = alloc(ctx, sizeof *t);
    if (t == NULL) {
        return NULL;
    }
    memset(t, 0, sizeof *t);
    t->cell = alloc(ctx, (size_t)lines * (size_t)cols * sizeof(uint32_t));
    if (t->cell == NULL) {
        free(ctx, t);
        return NULL;
    }
    t->alloc = alloc;
    t->free = free;
    t->ctx = ctx;
    t->cols = cols;
    t->rows = rows;
    t->cap = lines;
    t->n = rows;
    t->used = 1;
    t->shown = 1;
    t->attr = MOY_TERM_INK << MOY_TERM_FG_AT;
    t->sattr = t->attr;
    t->bot = rows - 1;
    t->lnm = 1;
    t->awm = 1;
    t->low = 0;
    blank_all(t);
    return t;
}

void moy_term_free(moy_term_t *t) {
    if (t != NULL) {
        if (t->alt != NULL) {
            t->free(t->ctx, t->alt);
        }
        t->free(t->ctx, t->cell);
        t->free(t->ctx, t);
    }
}

void moy_term_size(const moy_term_t *t, int *cols, int *rows) {
    *cols = t->cols;
    *rows = t->rows;
}

uint32_t moy_term_gen(const moy_term_t *t) {
    return t->gen;
}

// -- the cursor's moves -------------------------------------------------------

static int clamp_k(int k, int n) {
    return k < 1 ? 1 : k > n ? n : k;
}

static void scroll_up(moy_term_t *t) {
    if (t->n < t->cap) {
        t->n++;
    } else {
        t->head = (t->head + 1) % t->cap;
        t->base++;
    }
    fill(line(t, t->rows - 1), t->cols);
    changed(t, t->rows - 1);
}

// Rows top..bot moved up `k` in place, the bottom ones blank: a region's
// scroll, a line deleted, any scroll on the alternate screen.
static void rows_up(moy_term_t *t, int top, int bot, int k) {
    k = clamp_k(k, bot - top + 1);
    for (int y = top; y + k <= bot; y++) {
        memcpy(line(t, y), line(t, y + k), (size_t)t->cols * sizeof(uint32_t));
    }
    for (int y = bot - k + 1; y <= bot; y++) {
        fill(line(t, y), t->cols);
    }
    changed(t, top);
}

static void rows_down(moy_term_t *t, int top, int bot, int k) {
    k = clamp_k(k, bot - top + 1);
    for (int y = bot; y - k >= top; y--) {
        memcpy(line(t, y), line(t, y - k), (size_t)t->cols * sizeof(uint32_t));
    }
    for (int y = top; y < top + k; y++) {
        fill(line(t, y), t->cols);
    }
    changed(t, top);
}

// A line feed at the region's bottom: the screen's top line joins the
// scrollback when the region is the whole main screen, else the region turns.
static void feed(moy_term_t *t) {
    if (t->top == 0 && t->bot == t->rows - 1 && !t->alt_on) {
        scroll_up(t);
    } else {
        rows_up(t, t->top, t->bot, 1);
    }
}

static void index_down(moy_term_t *t) {
    if (t->cy == t->bot) {
        feed(t);
    } else if (t->cy < t->rows - 1) {
        t->cy++;
    }
    see_cursor(t);
}

static void index_up(moy_term_t *t) {
    if (t->cy == t->top) {
        rows_down(t, t->top, t->bot, 1);
    } else if (t->cy > 0) {
        t->cy--;
    }
    see_cursor(t);
}

static void put(moy_term_t *t, uint32_t cp) {
    if (t->dec && cp >= 0x5F && cp <= 0x7E) {
        cp = DEC_GRAPHICS[cp - 0x5F];
    }
    t->last = cp;
    if (t->wrap) {
        t->wrap = 0;
        t->cx = 0;
        index_down(t);
    }
    uint32_t *l = line(t, t->cy);
    if (t->irm) {
        memmove(l + t->cx + 1, l + t->cx, (size_t)(t->cols - t->cx - 1) * sizeof(uint32_t));
    }
    l[t->cx] = cp | t->attr;
    changed(t, t->cy);
    see_cursor(t);
    if (t->cx < t->cols - 1) {
        t->cx++;
    } else if (t->awm) {
        t->wrap = 1;
    }
}

// ICH and DCH: `k` blanks in at the cursor, the line pushed right, or `k`
// cells out, the line pulled left; ECH: `k` cells blank in place.
static void chars(moy_term_t *t, uint8_t final, int k) {
    uint32_t *l = line(t, t->cy);
    int x = t->cx, room = t->cols - x;
    k = clamp_k(k, room);
    if (final == '@') {
        memmove(l + x + k, l + x, (size_t)(room - k) * sizeof(uint32_t));
        fill(l + x, k);
    } else if (final == 'P') {
        memmove(l + x, l + x + k, (size_t)(room - k) * sizeof(uint32_t));
        fill(l + t->cols - k, k);
    } else {
        fill(l + x, k);
    }
    t->wrap = 0;
    changed(t, t->cy);
}

// ?1049 (and ?1047, ?47): the alternate screen, the main one's rows and
// cursor kept until it goes. A grid that cannot keep them clears on the way
// back instead.
static void alternate(moy_term_t *t, int on) {
    if (on == t->alt_on) {
        return;
    }
    size_t n = (size_t)t->rows * (size_t)t->cols;
    if (on) {
        t->sx = t->cx;
        t->sy = t->cy;
        t->sattr = t->attr;
        if (t->alt == NULL) {
            t->alt = t->alloc(t->ctx, n * sizeof(uint32_t));
        }
        for (int y = 0; t->alt != NULL && y < t->rows; y++) {
            memcpy(t->alt + (size_t)y * (size_t)t->cols, line(t, y),
                   (size_t)t->cols * sizeof(uint32_t));
        }
        t->alt_cols = t->cols;
        t->alt_rows = t->rows;
        t->alt_used = t->used;
        t->alt_on = 1;
    }
    for (int y = 0; y < t->rows; y++) {
        fill(line(t, y), t->cols);
        if (!on && t->alt != NULL && y < t->alt_rows) {
            int m = t->cols < t->alt_cols ? t->cols : t->alt_cols;
            memcpy(line(t, y), t->alt + (size_t)y * (size_t)t->alt_cols, (size_t)m * sizeof(uint32_t));
        }
        changed(t, y);
    }
    if (!on) {
        t->alt_on = 0;
        t->used = clamp(t->alt_used, 1, t->rows);
        t->cx = clamp(t->sx, 0, t->cols - 1);
        t->cy = clamp(t->sy, 0, t->rows - 1);
        t->attr = t->sattr;
        if (t->alt != NULL) {
            t->free(t->ctx, t->alt);
            t->alt = NULL;
        }
    } else {
        t->used = t->rows;
    }
    t->top = 0;
    t->bot = t->rows - 1;
    t->wrap = 0;
}

static void erase(moy_term_t *t, int y, int x0, int x1) {
    if (x1 > x0) {
        fill(line(t, y) + x0, x1 - x0);
        changed(t, y);
    }
}

static void reset(moy_term_t *t) {
    alternate(t, 0);
    t->top = 0;
    t->bot = t->rows - 1;
    t->irm = t->dec = 0;
    t->awm = 1;
    for (int y = 0; y < t->rows; y++) {
        erase(t, y, 0, t->cols);
    }
    t->cx = t->cy = 0;
    t->wrap = 0;
    t->used = 1;
    t->shown = 1;
    t->attr = MOY_TERM_INK << MOY_TERM_FG_AT;
    t->sx = t->sy = 0;
    t->sattr = t->attr;
    t->gen++;
}

// ED 3: the scrollback goes; the screen's lines keep their numbers.
static void drop_scrollback(moy_term_t *t) {
    int k = t->n - t->rows;
    if (k > 0) {
        t->head = (t->head + k) % t->cap;
        t->base += (uint32_t)k;
        t->n = t->rows;
        t->gen++;
    }
}

int moy_term_nearest(uint32_t rgb) {
    if (moy_theme_moy64 == NULL) {
        return -1;
    }
    int best = 0;
    uint32_t bd = UINT32_MAX;
    for (int i = 0; i < 16; i++) {
        uint32_t c = moy_theme_moy64[i];
        int dr = (int)((rgb >> 16) & 0xFF) - (int)((c >> 16) & 0xFF);
        int dg = (int)((rgb >> 8) & 0xFF) - (int)((c >> 8) & 0xFF);
        int db = (int)(rgb & 0xFF) - (int)(c & 0xFF);
        uint32_t d = (uint32_t)(dr * dr + dg * dg + db * db);
        if (d < bd) {
            bd = d;
            best = i;
        }
    }
    return best;
}

// xterm's 256 colours past the sixteen: the 6x6x6 cube, then 24 greys.
static uint32_t xterm_rgb(int n) {
    if (n >= 232) {
        uint32_t g = (uint32_t)(8 + 10 * (n - 232));
        return g << 16 | g << 8 | g;
    }
    n -= 16;
    int r = n / 36, g = n / 6 % 6, b = n % 6;
    return (uint32_t)(r ? 55 + 40 * r : 0) << 16 | (uint32_t)(g ? 55 + 40 * g : 0) << 8
           | (uint32_t)(b ? 55 + 40 * b : 0);
}

// SGR 38/48's colour at par[i] (`2;R;G;B` or `5;N`): a base colour's index,
// or -1 for one it names none of; *used the parameters it took, *ansi 1 for
// `5;N` under sixteen, an ANSI colour an ink keeps as the theme's.
static int sgr_colour(const moy_term_t *t, int i, int np, int *used, int *ansi) {
    int mode = i < np ? t->par[i] : -1;
    *ansi = 0;
    if (mode == 5) {
        *used = 2;
        int n = i + 1 < np ? t->par[i + 1] : -1;
        *ansi = n >= 0 && n < 16;
        return *ansi ? n : n >= 16 && n < 256 ? moy_term_nearest(xterm_rgb(n)) : -1;
    }
    if (mode == 2) {
        *used = 4;
        if (i + 3 >= np) {
            return -1;
        }
        uint32_t rgb = ((uint32_t)(t->par[i + 1] & 0xFF) << 16)
                       | ((uint32_t)(t->par[i + 2] & 0xFF) << 8) | (uint32_t)(t->par[i + 3] & 0xFF);
        return moy_term_nearest(rgb);
    }
    *used = 1;
    return -1;
}

static void sgr(moy_term_t *t) {
    uint32_t fg = MOY_TERM_FG(t->attr);
    uint32_t bg = MOY_TERM_BG(t->attr);
    uint32_t dim = t->attr & MOY_TERM_DIM;
    uint32_t rev = t->attr & MOY_TERM_REV;
    int np = t->np ? t->np : 1;
    for (int i = 0; i < np; i++) {
        int v = t->par[i];
        if (v == 0) {
            fg = MOY_TERM_INK;
            bg = 0;
            dim = rev = 0;
        } else if (v == 2) {
            dim = MOY_TERM_DIM;
        } else if (v == 22) {
            dim = 0;
        } else if (v == 7 || v == 27) {
            rev = v == 7 ? MOY_TERM_REV : 0;
        } else if (v >= 30 && v <= 37) {
            fg = (uint32_t)(v - 30);
        } else if (v >= 90 && v <= 97) {
            fg = (uint32_t)(v - 90 + 8);
        } else if (v == 39) {
            fg = MOY_TERM_INK;
        } else if (v == 49) {
            bg = 0;
        } else if (v == 38 || v == 48) {
            int used, ansi, c = sgr_colour(t, i + 1, np, &used, &ansi);
            if (c >= 0 && v == 48) {
                bg = (uint32_t)c + 1u;
            } else if (c >= 0) {
                // 38;5;N under sixteen keeps N an ANSI ink (the theme's); the
                // rest are the nearest base colour exactly
                fg = ansi ? (uint32_t)c : MOY_TERM_PAL + (uint32_t)c;
            }
            i += used;
        }
    }
    t->attr = (fg << MOY_TERM_FG_AT) | dim | rev | (bg << MOY_TERM_BG_AT);
}

static int arg(const moy_term_t *t, int i, int dflt) {
    return i < t->np && t->par[i] > 0 ? t->par[i] : dflt;
}

static void csi(moy_term_t *t, uint8_t final) {
    int last = t->rows - 1;
    if (final == 'h' || final == 'l') {
        int on = final == 'h';
        for (int i = 0; i < (t->np ? t->np : 1); i++) {
            int m = t->par[i];
            if (t->priv && m == 25) {
                t->shown = on;
            } else if (t->priv && m == 7) {
                t->awm = on;
                t->wrap = 0;
            } else if (t->priv && (m == 1049 || m == 1047 || m == 47)) {
                alternate(t, on);
            } else if (!t->priv && m == 4) {
                t->irm = on;
            } else if (!t->priv && m == 20) {
                t->lnm = on;
            }
        }
        see_cursor(t);
        return;
    }
    if (t->priv) {
        return;
    }
    switch (final) {
        case 'A':
            t->cy = clamp(t->cy - arg(t, 0, 1), 0, last);
            break;
        case 'B':
        case 'e':
            t->cy = clamp(t->cy + arg(t, 0, 1), 0, last);
            break;
        case 'C':
        case 'a':
            t->cx = clamp(t->cx + arg(t, 0, 1), 0, t->cols - 1);
            break;
        case 'D':
            t->cx = clamp(t->cx - arg(t, 0, 1), 0, t->cols - 1);
            break;
        case 'E':
            t->cy = clamp(t->cy + arg(t, 0, 1), 0, last);
            t->cx = 0;
            break;
        case 'F':
            t->cy = clamp(t->cy - arg(t, 0, 1), 0, last);
            t->cx = 0;
            break;
        case 'G':
        case '`':
            t->cx = clamp(arg(t, 0, 1) - 1, 0, t->cols - 1);
            break;
        case 'I':
            t->cx = clamp((t->cx / TAB + arg(t, 0, 1)) * TAB, 0, t->cols - 1);
            break;
        case 'Z':
            t->cx = clamp(((t->cx + TAB - 1) / TAB - arg(t, 0, 1)) * TAB, 0, t->cols - 1);
            break;
        case 'r': {
            int top = arg(t, 0, 1) - 1, bot = arg(t, 1, t->rows) - 1;
            if (top < bot && bot <= last) {
                t->top = top;
                t->bot = bot;
                t->cx = t->cy = 0;
            }
            break;
        }
        case 'L':
        case 'M':
            if (t->cy >= t->top && t->cy <= t->bot) {
                if (final == 'L') {
                    rows_down(t, t->cy, t->bot, arg(t, 0, 1));
                } else {
                    rows_up(t, t->cy, t->bot, arg(t, 0, 1));
                }
                t->cx = 0;
            }
            break;
        case 'S':
            rows_up(t, t->top, t->bot, arg(t, 0, 1));
            return;
        case 'T':
            rows_down(t, t->top, t->bot, arg(t, 0, 1));
            return;
        case '@':
        case 'P':
        case 'X':
            chars(t, final, arg(t, 0, 1));
            return;
        case 'b':
            // REP: the last character again, at most a screen's worth
            for (int k = clamp_k(arg(t, 0, 1), t->rows * t->cols); t->last != 0 && k > 0; k--) {
                put(t, t->last);
            }
            return;
        case 'd':
            t->cy = clamp(arg(t, 0, 1) - 1, 0, last);
            break;
        case 'H':
        case 'f':
            t->cy = clamp(arg(t, 0, 1) - 1, 0, last);
            t->cx = clamp(arg(t, 1, 1) - 1, 0, t->cols - 1);
            break;
        case 'J': {
            int m = t->np ? t->par[0] : 0;
            if (m == 3) {
                drop_scrollback(t);
                return;
            }
            int y0 = m == 0 ? t->cy + 1 : 0;
            int y1 = m == 1 ? t->cy : t->rows;
            for (int y = y0; y < y1; y++) {
                erase(t, y, 0, t->cols);
            }
            if (m == 0) {
                erase(t, t->cy, t->cx, t->cols);
            } else if (m == 1) {
                erase(t, t->cy, 0, t->cx + 1);
            } else if (!t->alt_on) {        // the alternate screen is all shown
                t->used = 0;
            }
            break;
        }
        case 'K': {
            int m = t->np ? t->par[0] : 0;
            erase(t, t->cy, m == 0 ? t->cx : 0, m == 1 ? t->cx + 1 : t->cols);
            return;
        }
        case 'm':
            sgr(t);
            return;
        case 's':
            t->sx = t->cx;
            t->sy = t->cy;
            t->sattr = t->attr;
            return;
        case 'u':
            t->cx = t->sx;
            t->cy = t->sy;
            t->attr = t->sattr;
            break;
        default:
            return;
    }
    t->wrap = 0;
    see_cursor(t);
}

static void esc(moy_term_t *t, uint8_t c) {
    t->st = GROUND;
    switch (c) {
        case '[':
            t->st = CSI;
            t->np = 0;
            t->priv = 0;
            memset(t->par, 0, sizeof t->par);
            return;
        case '7':
            t->sx = t->cx;
            t->sy = t->cy;
            t->sattr = t->attr;
            return;
        case '8':
            t->cx = t->sx;
            t->cy = t->sy;
            t->attr = t->sattr;
            break;
        case 'D':
            index_down(t);
            break;
        case 'E':
            t->cx = 0;
            index_down(t);
            break;
        case 'M':
            index_up(t);
            break;
        case '(':
            t->st = G0;
            return;
        case 'c':
            reset(t);
            drop_scrollback(t);
            return;
        default:
            if (c >= 0x20 && c <= 0x2F) {
                t->st = SKIP;         // an intermediate: the next byte ends it
            }
            return;
    }
    t->wrap = 0;
    see_cursor(t);
}

static void control(moy_term_t *t, uint8_t c) {
    switch (c) {
        case '\n':
        case 0x0B:
        case 0x0C:
            if (t->lnm) {
                t->cx = 0;
            }
            t->wrap = 0;
            index_down(t);
            break;
        case '\r':
            t->cx = 0;
            t->wrap = 0;
            t->gen++;
            break;
        case '\b':
            if (t->cx > 0) {
                t->cx--;
            }
            t->wrap = 0;
            t->gen++;
            break;
        case '\t':
            if (t->wrap) {
                break;
            }
            t->cx = clamp((t->cx / TAB + 1) * TAB, 0, t->cols - 1);
            t->gen++;
            break;
        case 0x1B:
            t->st = ESC;
            break;
        default:
            break;
    }
}

static void byte(moy_term_t *t, uint8_t c) {
    if (t->st == CSI) {
        if (c >= '0' && c <= '9') {
            if (t->np == 0) {
                t->np = 1;
            }
            if (t->np <= PARAMS && t->par[t->np - 1] < 10000) {
                t->par[t->np - 1] = t->par[t->np - 1] * 10 + (c - '0');
            }
        } else if (c == ';') {
            if (t->np == 0) {
                t->np = 1;
            }
            t->np++;
        } else if (c == '?' || c == '>' || c == '=') {
            t->priv = 1;
        } else if (c >= 0x40 && c <= 0x7E) {
            t->st = GROUND;
            if (t->np > PARAMS) {
                t->np = PARAMS;
            }
            csi(t, c);
        } else if (c == 0x18 || c == 0x1A) {
            t->st = GROUND;
        }
        return;
    }
    if (t->st == ESC) {
        esc(t, c);
        return;
    }
    if (t->st == SKIP) {
        t->st = GROUND;
        return;
    }
    if (t->st == G0) {
        t->dec = c == '0';
        t->st = GROUND;
        return;
    }
    if (t->u8n) {
        if ((c & 0xC0) == 0x80) {
            t->u8 = (t->u8 << 6) | (c & 0x3Fu);
            if (--t->u8n == 0) {
                put(t, t->u8 <= MOY_TERM_CP_MAX && t->u8 >= 0x80 ? t->u8 : 0xFFFDu);
            }
            return;
        }
        t->u8n = 0;
        put(t, 0xFFFDu);
    }
    if (c < 0x20) {
        control(t, c);
    } else if (c < 0x7F) {
        put(t, c);
    } else if (c >= 0xC2 && c <= 0xF4) {
        t->u8n = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : 1;
        t->u8 = c & (c >= 0xF0 ? 0x07u : c >= 0xE0 ? 0x0Fu : 0x1Fu);
    } else if (c != 0x7F) {
        put(t, 0xFFFDu);
    }
}

void moy_term_write(moy_term_t *t, const char *p, size_t n) {
    for (size_t i = 0; i < n; i++) {
        byte(t, (uint8_t)p[i]);
    }
}

// -- the size -------------------------------------------------------------------

int moy_term_resize(moy_term_t *t, int cols, int rows) {
    if (cols < 1 || rows < 1) {
        return -1;
    }
    if (cols == t->cols && rows == t->rows) {
        return 0;
    }
    int cap = t->cap < rows ? rows : t->cap;
    uint32_t *cell = t->alloc(t->ctx, (size_t)cap * (size_t)cols * sizeof(uint32_t));
    if (cell == NULL) {
        return -1;
    }
    int ci = t->n - t->rows + t->cy;               // the cursor's held line
    int end = t->n - t->rows + t->used;            // past the last line shown
    int n = t->n;
    if (n - rows > ci) {
        n = ci + rows;                             // the lines below the cursor go
    }
    int keep = n < cap ? n : cap;
    int from = n - keep;
    for (int i = 0; i < keep; i++) {
        uint32_t *d = cell + (size_t)i * (size_t)cols;
        int m = cols < t->cols ? cols : t->cols;
        memcpy(d, held(t, from + i), (size_t)m * sizeof(uint32_t));
        fill(d + m, cols - m);
    }
    for (int i = keep; i < rows; i++) {
        fill(cell + (size_t)i * (size_t)cols, cols);
    }
    t->free(t->ctx, t->cell);
    t->cell = cell;
    t->cap = cap;
    t->head = 0;
    t->base += (uint32_t)from;
    t->n = keep < rows ? rows : keep;
    t->cols = cols;
    t->rows = rows;
    int top = t->n - rows;
    t->cy = clamp(ci - from - top, 0, rows - 1);
    t->cx = clamp(t->cx, 0, cols - 1);
    t->used = clamp(end - from - top, t->cy + 1, rows);
    t->wrap = 0;
    t->sx = clamp(t->sx, 0, cols - 1);
    t->sy = clamp(t->sy, 0, rows - 1);
    t->top = 0;
    t->bot = rows - 1;
    if (t->alt_on) {
        t->used = rows;             // the alternate screen is all shown
    }
    t->low = t->base;
    t->gen++;
    return 0;
}

// -- the view -------------------------------------------------------------------

void moy_term_take(moy_term_t *t, uint32_t out[3]) {
    uint32_t count = (uint32_t)(t->n - t->rows + t->used);
    out[0] = t->base;
    out[1] = count;
    out[2] = t->low == NONE ? t->base + count : (t->low < t->base ? t->base : t->low);
    t->low = NONE;
}

void moy_term_cursor(const moy_term_t *t, int out[3]) {
    out[0] = t->n - t->rows + t->cy;
    out[1] = t->cx;
    out[2] = t->shown;
}

size_t moy_term_base_sgr(char *o, int ground, int base) {
    if (moy_theme_moy64 == NULL) {
        return (size_t)snprintf(o, MOY_TERM_SGR_BYTES, "\x1b[%d;5;%dm", ground ? 48 : 38, base);
    }
    uint32_t c = moy_theme_moy64[base];
    return (size_t)snprintf(o, MOY_TERM_SGR_BYTES, "\x1b[%d;2;%u;%u;%um", ground ? 48 : 38,
                            (unsigned)(c >> 16), (unsigned)((c >> 8) & 0xFF), (unsigned)(c & 0xFF));
}

const char *moy_term_accent(char *o) {
    memcpy(o, "\x1b[0m", 4);
    moy_term_base_sgr(o + 4, 0, MOY_TERM_ACCENT);
    return o;
}

// The SGR that sets a cell's ink: its colour wins over dim, as a text view
// draws one tone a run.
static size_t ink(uint32_t c, char *o) {
    uint32_t fg = MOY_TERM_FG(c);
    if (fg >= MOY_TERM_PAL) {
        return moy_term_base_sgr(o, 0, (int)(fg - MOY_TERM_PAL));
    }
    if (fg < 8) {
        memcpy(o, "\x1b[30m", 5);
        o[3] = (char)('0' + fg);
        return 5;
    }
    if (fg < 16) {
        memcpy(o, "\x1b[90m", 5);
        o[3] = (char)('0' + fg - 8);
        return 5;
    }
    memcpy(o, (c & MOY_TERM_DIM) ? "\x1b[2m" : "\x1b[0m", 4);
    return 4;
}

size_t moy_term_line(const moy_term_t *t, int i, char *out, size_t cap) {
    if (cap == 0) {
        return 0;
    }
    size_t k = 0;
    int count = t->n - t->rows + t->used;
    if (i >= 0 && i < count && i < t->n) {
        const uint32_t *p = held(t, i);
        int end = t->cols;
        // what a blank shows: its ground, and reversed its ink as a fill
        const uint32_t ground = 0x1Fu << MOY_TERM_BG_AT, shows = ground | MOY_TERM_REV;
        while (end > 0 && MOY_TERM_CP(p[end - 1]) == ' ' && (p[end - 1] & shows) == 0) {
            end--;
        }
        uint32_t was = MOY_TERM_INK << MOY_TERM_FG_AT;
        const uint32_t look = (0x3Fu << MOY_TERM_FG_AT) | MOY_TERM_DIM;
        char b[64];
        for (int x = 0; x < end; x++) {
            size_t m = 0;
            uint32_t c = p[x];
            if ((MOY_TERM_CP(c) != ' ' || (c & MOY_TERM_REV)) && (c & look) != (was & look)) {
                m = ink(c, b);
                was = (was & shows) | (c & look);
                if (memcmp(b, "\x1b[0m", 4) == 0) {
                    was &= ~shows;              // a reset takes the ground and reverse with it
                }
            }
            if ((c & ground) != (was & ground)) {
                m += MOY_TERM_BG(c) ? moy_term_base_sgr(b + m, 1, (int)MOY_TERM_BG(c) - 1)
                                    : (size_t)snprintf(b + m, 8, "\x1b[49m");
                was = (was & ~ground) | (c & ground);
            }
            if ((c & MOY_TERM_REV) != (was & MOY_TERM_REV)) {
                size_t r = c & MOY_TERM_REV ? 4 : 5;
                memcpy(b + m, c & MOY_TERM_REV ? "\x1b[7m" : "\x1b[27m", r);
                m += r;
                was ^= MOY_TERM_REV;
            }
            m += moy_utf8_put(MOY_TERM_CP(c), b + m);
            if (k + m + 5 > cap) {
                break;
            }
            memcpy(out + k, b, m);
            k += m;
        }
        if ((was & (look | shows)) != (MOY_TERM_INK << MOY_TERM_FG_AT) && k + 5 <= cap) {
            memcpy(out + k, "\x1b[0m", 4);
            k += 4;
        }
    }
    out[k < cap ? k : cap - 1] = 0;
    return k < cap ? k : cap - 1;
}
