// The toolkit's primitives (moy_ui.h): each is the Python body it replaced
// (tests/ui_twin.py), op for op -- the same fills, edges, glyphs and texts in
// the same order, with every `//` a floor division and every truncation at a
// codepoint. They draw through a sink, never a canvas object.

#include <string.h>

#include "moy_ui.h"
#include "moy_canvas.h"
#include "moy_theme.h"
#include "moy_shape.h"

// -- the font text draws in ---------------------------------------------------------
//
// A primitive's text reads the metrics of the font that draws it
// (docs/theme_and_shell_2026-11.md §3.7): its role's (moy_ui_font_use), and
// petme128's on a compiled run's canvas and on the game canvas, which a theme
// does not reach. With petme128 every width is 8 px a byte and every line 8
// rows, at the scale.

typedef struct {
    uint32_t id;
    int w, line;                // the glyph box's width (a cell), the line advance
} tfont_t;

static tfont_t tfont_of(uint32_t id, const moy_font_info_t *fi) {
    tfont_t f = {id, fi->w, fi->line};
    return f;
}

static tfont_t role_font(int cart, int role) {
    moy_font_info_t fi;
    uint32_t id = moy_ui_font(cart, role, &fi);
    return tfont_of(id, &fi);
}

static tfont_t petme(void) {
    tfont_t f = {MOY_FONT_PETME128, MOY_TEXT_CELL, MOY_TEXT_CELL};
    return f;
}

// The pixels `n` bytes of `p` draw in, and the bytes of `t` that fit `maxw`.
static int t_w(const tfont_t *f, const uint8_t *p, size_t n, int scale) {
    return moy_text_width(f->id, p, n, scale);
}

// The text a primitive draws for `t` in `maxw`: all of it where it fits,
// else the longest prefix with an ellipsis after it, the two put together in
// `buf` (moy_ui_fit, moy_ui_dots). The cut a label
// longer than `buf` takes is bare.
#define T_CUT 160
static moy_ui_span_t t_cut(const tfont_t *f, moy_ui_span_t t, int maxw, int scale, uint8_t *buf) {
    int ell = 0;
    size_t k = moy_ui_fit(f->id, t, maxw, scale, &ell);
    moy_ui_span_t r = {t.p, (uint16_t)k};
    if (ell && k + 3 <= T_CUT) {
        memcpy(buf, t.p, k);
        memcpy(buf + k, moy_ui_dots(ell).p, 3);
        r.p = buf;
        r.n = (uint16_t)(k + 3);
    }
    return r;
}

// -- the sink --------------------------------------------------------------------
//
// Both sinks are a canvas row by the time a primitive draws: ROW's is the
// glass's (moy_ui_sink.c), RUN's a row a run's canvas lends
// (moy_ui_run.c).

typedef struct {
    moy_canvas_row_t *row;
    moy_text_target_t t;
    int tfs;                    // the scale print draws at: the row's font scale
    tfont_t f;                  // the font text draws in
    int run;                    // a compiled run's canvas: petme128 whatever the role
    int cart;                   // the sink's app-cart boundary
    int large;                  // the sink's large group
    int look;
    const moy_ui_shape_t *sh;   // the theme's shape
    // The part being drawn: its text effect and that effect's colour, and the
    // pressed-label offset (use_part). Zero until a primitive names its part.
    int fx, fx_c, pdx, pdy;
} draw_t;

static tfont_t sink_font(const draw_t *d, int role) {
    return role_font(d->cart, d->large ? moy_ui_large_role(role) : role);
}

static void open_quiet(const moy_ui_sink_t *s, draw_t *d) {
    moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
    const int32_t *st = row->st;
    d->row = row;
    d->t.px = row->px;
    d->t.cap = row->cap;
    d->t.dw = (int)st[MOY_ST_W];
    d->t.cam_x = (int)st[MOY_ST_CAM_X];
    d->t.cam_y = (int)st[MOY_ST_CAM_Y];
    d->t.cx0 = (int)st[MOY_ST_CX0];
    d->t.cy0 = (int)st[MOY_ST_CY0];
    d->t.cx1 = (int)st[MOY_ST_CX1];
    d->t.cy1 = (int)st[MOY_ST_CY1];
    d->t.smooth = s->large;
    d->t.light = s->large == MOY_UI_LARGE_LIGHT;
    d->tfs = s->fs;
    d->run = s->kind == MOY_UI_SINK_RUN;
    d->cart = s->cart;
    d->large = s->large;
    d->f = d->run ? petme() : sink_font(d, MOY_UI_FONT_UI);
    d->look = s->look;
    d->sh = moy_ui_shape();
    d->fx = d->fx_c = d->pdx = d->pdy = 0;
}

static void open_draw(const moy_ui_sink_t *s, draw_t *d) {
    moy_ui_count_call();
    open_quiet(s, d);
}

// Text that follows draws in `role`'s font.
static void use_font(draw_t *d, int role) {
    if (!d->run) {
        d->f = sink_font(d, role);
    }
}

// A primitive on the game canvas (game_btn, game_icon_btn, text_field): its
// text is petme128's whatever the theme names (§6).
static void open_game(const moy_ui_sink_t *s, draw_t *d) {
    open_draw(s, d);
    d->f = petme();
}

// Name the part (a kind) and its state for the text and glyphs that follow:
// its text effect, and in the pressed state the label's offset at scale fs.
static void use_part(draw_t *d, int kind, int state, int fs) {
    if (d->sh == NULL) {
        return;
    }
    int role = 0;
    d->fx = moy_ui_shape_effect(d->sh, kind, state, &role);
    d->fx_c = d->fx ? moy_ui_token(d->look, role) : -1;
    if (d->fx_c < 0) {
        d->fx = 0;
    }
    if (state == MOY_UI_PRESSED) {
        d->pdx = d->sh->metric[MOY_THEME_M_PRESS_DX] * fs;
        d->pdy = d->sh->metric[MOY_THEME_M_PRESS_DY] * fs;
    }
}

static void fill(draw_t *d, int x, int y, int w, int h, int ci) {
    moy_target_fill(&d->t, x, y, w, h, d->row->pal[moy_ui_pidx(d->cart, ci)]);
    d->row->st[MOY_ST_N_FILL]++;
}

// The canvas's rectb: four clipped fills, one op.
static void rectb(draw_t *d, int x, int y, int w, int h, int ci) {
    uint16_t c = d->row->pal[moy_ui_pidx(d->cart, ci)];
    moy_target_fill(&d->t, x, y, w, 1, c);
    moy_target_fill(&d->t, x, y + h - 1, w, 1, c);
    moy_target_fill(&d->t, x, y, 1, h, c);
    moy_target_fill(&d->t, x + w - 1, y, 1, h, c);
    d->row->st[MOY_ST_N_FILL]++;
}

static void rings(draw_t *d, int x, int y, int w, int h, int ci, int n) {
    rectb(d, x, y, w, h, ci);
    for (int i = 1; i < n; i++) {
        rectb(d, x + i, y + i, w - 2 * i, h - 2 * i, ci);
    }
}

// Text's source (moy_text.h): the string table's, or what a runtime passed in.
static uint8_t source_of(int table) {
    return table ? MOY_TEXT_TABLE : MOY_TEXT_PY;
}

// -- the fit tap (moy_ui.h) ------------------------------------------------------------
//
// moy_ui_fit notes the cut it made; the text drawn next from those bytes
// reports it, and any other text reports itself whole, fitted to no room.
// `mute` holds the copies a text effect draws under its text.

static struct {
    moy_ui_fit_fn fn;
    void *ud;
    const uint8_t *p;
    size_t n, kept;
    int w, room, how;
    int mute;
} fit;

void moy_ui_fit_tap(moy_ui_fit_fn fn, void *ud) {
    fit.fn = fn;
    fit.ud = ud;
    fit.p = NULL;
    fit.mute = 0;
}

size_t moy_ui_cut_text(uint32_t font, const uint8_t *p, size_t n, int maxw, int scale, int *ell) {
    size_t k = moy_text_cut_px(font, p, n, maxw, scale, ell);
    if (k == n || *ell) {
        return k;
    }
    int room = maxw - moy_text_width(font, (const uint8_t *)"...", 3, scale);
    if (room < 0) {
        return 0;               // not even the dots fit: none of it
    }
    size_t j = moy_text_fit_px(font, p, n, room, scale);
    while (j > 0 && p[j - 1] == ' ') {
        j--;
    }
    *ell = 2;
    return j;
}

moy_ui_span_t moy_ui_dots(int ell) {
    moy_ui_span_t r = {(const uint8_t *)(ell == 2 ? "..." : "\xe2\x80\xa6"), (uint16_t)(ell ? 3 : 0)};
    return r;
}

// The rows a line of `font` at `scale` may ink, down from its top.
static int fit_h(uint32_t font, int scale) {
    moy_font_info_t i;
    return moy_font_info(font, &i) ? i.h * scale : 0;
}

size_t moy_ui_fit(uint32_t font, moy_ui_span_t t, int maxw, int scale, int *ell) {
    size_t k = ell != NULL ? moy_ui_cut_text(font, t.p, t.n, maxw, scale, ell)
                           : moy_text_fit_px(font, t.p, t.n, maxw, scale);
    if (fit.fn != NULL && t.n) {
        int how = ell != NULL && *ell ? MOY_UI_FIT_ELLIPSIS : k < t.n ? MOY_UI_FIT_CUT : MOY_UI_FIT_WHOLE;
        int w = moy_text_width(font, t.p, t.n, scale);
        if (k == 0) {
            fit.p = NULL;   // nothing of it draws: told now
            fit.fn(fit.ud, t.p, t.n, 0, 0, w, 0, NULL, maxw, how);
        } else {
            fit.p = t.p, fit.n = t.n, fit.kept = k, fit.w = w, fit.room = maxw, fit.how = how;
        }
    }
    return k;
}

static void fit_told(const moy_text_target_t *t, const uint8_t *s, size_t n, uint32_t font, int scale,
                     int x, int y) {
    if (fit.mute || n == 0) {
        return;
    }
    int32_t clip[4] = {t->cx0 + t->cam_x, t->cy0 + t->cam_y, t->cx1 + t->cam_x, t->cy1 + t->cam_y};
    if (fit.p == s && fit.kept == n) {
        fit.p = NULL;
        fit.fn(fit.ud, s, fit.n, x, y, fit.w, fit_h(font, scale), clip, fit.room, fit.how);
    } else {
        fit.fn(fit.ud, s, n, x, y, moy_text_width(font, s, n, scale), fit_h(font, scale), clip, -1,
               MOY_UI_FIT_WHOLE);
    }
}

void moy_ui_fit_line(const moy_text_target_t *t, const uint8_t *s, size_t n, int x, int y, int w,
                     int h, int room, int how) {
    if (fit.fn != NULL) {
        int32_t clip[4] = {t->cx0 + t->cam_x, t->cy0 + t->cam_y, t->cx1 + t->cam_x, t->cy1 + t->cam_y};
        fit.fn(fit.ud, s, n, x, y, w, h, clip, room, how);
    }
}

static void text_col(draw_t *d, int table, const uint8_t *s, size_t n, int x, int y,
                     uint16_t col, const moy_text_paint_t *p) {
    moy_text_paint(&d->t, d->f.id, source_of(table), s, n, x, y, col, d->tfs, MOY_TEXT_LEFT, -1,
                   p);
    d->row->st[MOY_ST_N_TEXT]++;
    if (fit.fn != NULL && !table) {
        fit_told(&d->t, s, n, d->f.id, d->tfs, x, y);
    }
}

static void text_paint(draw_t *d, const uint8_t *s, size_t n, int x, int y, int ci,
                       const moy_text_paint_t *p) {
    text_col(d, 0, s, n, x, y, d->row->pal[moy_ui_pidx(d->cart, ci)], p);
}

int moy_ui_text_in(const moy_ui_sink_t *s, uint32_t font, int table, moy_ui_span_t t, int x,
                   int y, uint16_t col) {
    draw_t d;
    open_quiet(s, &d);
    if (!d.run) {
        d.f.id = font;
    }
    text_col(&d, table, t.p, t.n, x, y, col, NULL);
    return t_w(&d.f, t.p, t.n, d.tfs);
}

static void text_at(draw_t *d, const uint8_t *s, size_t n, int x, int y, int ci) {
    text_paint(d, s, n, x, y, ci, NULL);
}

// A label in the part's effect (docs/theme_and_shell_2026-11.md §3.3): `shadow` is
// the label once more in the effect's colour one pixel down and right,
// under it; `emboss` is that up and left in the effect's colour and down and
// right in the label's own.
static void text(draw_t *d, const uint8_t *s, size_t n, int x, int y, int ci) {
    x += d->pdx;
    y += d->pdy;
    fit.mute++;
    if (d->fx == MOY_THEME_FX_SHADOW) {
        text_at(d, s, n, x + 1, y + 1, d->fx_c);
    } else if (d->fx == MOY_THEME_FX_EMBOSS) {
        text_at(d, s, n, x - 1, y - 1, d->fx_c);
        text_at(d, s, n, x + 1, y + 1, ci);
    }
    fit.mute--;
    text_at(d, s, n, x, y, ci);
}

// Text over a field this primitive has just filled solid in colour index
// `field`, `box` the part of it the text may take (moy_text.h's paint: a
// glyph that lies in it stores from the ramp and reads nothing). A part with
// a text effect draws its text over itself, and a field of -1 is no fill:
// both are text().
static void text_over(draw_t *d, const uint8_t *s, size_t n, int x, int y, int ci, int field,
                      moy_ui_box_t box) {
    if (d->fx || field < 0) {
        text(d, s, n, x, y, ci);
        return;
    }
    moy_text_paint_t p = {d->row->pal[moy_ui_pidx(d->cart, field)], box.x, box.y, box.w, box.h,
                          MOY_TEXT_NO_SHADOW, 0, 0, 0};
    text_paint(d, s, n, x + d->pdx, y + d->pdy, ci, &p);
}

// The columns x0..x1 of the field `b` (inset by `edge` rings), for text_over.
static moy_ui_box_t span_box(int x0, int x1, moy_ui_box_t b, int edge) {
    int bx0 = b.x + edge, bx1 = b.x + b.w - edge;
    x0 = x0 > bx0 ? x0 : bx0;
    x1 = x1 < bx1 ? x1 : bx1;
    moy_ui_box_t r = {(int16_t)x0, (int16_t)(b.y + edge), (int16_t)(x1 > x0 ? x1 - x0 : 0),
                      (int16_t)(b.h > 2 * edge ? b.h - 2 * edge : 0)};
    return r;
}

static void glyph(draw_t *d, int g, int x, int y, int w, int h, int ci, int scale) {
    d->row->st[MOY_ST_N_FILL] += moy_ui_glyph_draw(&d->t, g, x + d->pdx, y + d->pdy, w, h,
                                                   d->row->pal[moy_ui_pidx(d->cart, ci)], scale);
}

// -- sprites (docs/theme_and_shell_2026-11.md §3.6) ---------------------------------------
//
// A cell of the theme's role sheet into a box at `scale`, each slot resolved
// through the look's table (moy_ui_sprite_slots): a glyph cell centred in the
// box as a glyph is, a 9-slice stretched over it, its 8-pixel corners whole
// and its edges and centre tiled (a box under two corners wide shows each
// corner's outer part). Never outside the box; slot 0 leaves the target as
// it is. A run of one colour across a row of the cell is one fill, a row
// repeated by the scale or a tiled edge stays one; the call counts one op.

// The cell row or column a 9-slice draws at `at` of a box `size` across,
// from a cell `src` pixels across.
static int nine_at(int at, int size, int src, int scale) {
    int c = 8 * scale;
    int lo = size < 2 * c ? (size + 1) / 2 : c;
    int hi = size - lo < c ? size - lo : c;
    if (at < lo) {
        return at / scale;
    }
    if (at >= size - hi) {
        return src - 1 - (size - 1 - at) / scale;
    }
    return 8 + ((at - lo) / scale) % (src - 16);
}

static int cell_at(int at, int off, int size, int src, int scale, int nine) {
    return nine ? nine_at(at, size, src, scale) : (at - off) / scale;
}

#define SPRITE_CHUNK 256

static int sprite(draw_t *d, moy_ui_box_t b, int cell, int scale) {
    if (cell < 0 || cell >= MOY_THEME_CELLS) {
        return 0;
    }
    const uint8_t *sheet = moy_theme_sheet();
    const int16_t *slot = moy_ui_sprite_slots(d->look);
    if (sheet == NULL || slot == NULL) {
        return 0;
    }
    const moy_theme_cell_t *c = &moy_theme_cells[cell];
    scale = scale < 1 ? 1 : scale;
    int ox = 0, oy = 0, x0 = 0, y0 = 0, x1 = b.w, y1 = b.h;
    if (!c->nine) {
        ox = moy_ui_fdiv(b.w - c->w * scale, 2);
        oy = moy_ui_fdiv(b.h - c->h * scale, 2);
        x0 = ox > 0 ? ox : 0;
        y0 = oy > 0 ? oy : 0;
        x1 = ox + c->w * scale < b.w ? ox + c->w * scale : b.w;
        y1 = oy + c->h * scale < b.h ? oy + c->h * scale : b.h;
    }
    // the target's clip, in the box's own coordinates
    int lx = d->t.cx0 + d->t.cam_x - b.x, rx = d->t.cx1 + d->t.cam_x - b.x;
    int ty = d->t.cy0 + d->t.cam_y - b.y, by = d->t.cy1 + d->t.cam_y - b.y;
    x0 = x0 > lx ? x0 : lx;
    x1 = x1 < rx ? x1 : rx;
    y0 = y0 > ty ? y0 : ty;
    y1 = y1 < by ? y1 : by;
    d->row->st[MOY_ST_N_FILL]++;
    // The box's columns map to the cell's through a table, a chunk of the
    // box at a time, and each row of the cell to its colours once.
    uint8_t xm[SPRITE_CHUNK];
    int16_t rc[MOY_THEME_SHEET_W];
    for (int cx = x0; cx < x1; cx += SPRITE_CHUNK) {
        int cx1 = cx + SPRITE_CHUNK < x1 ? cx + SPRITE_CHUNK : x1;
        for (int x = cx; x < cx1; x++) {
            xm[x - cx] = (uint8_t)cell_at(x, ox, b.w, c->w, scale, c->nine);
        }
        for (int y = y0; y < y1;) {
            int sy = cell_at(y, oy, b.h, c->h, scale, c->nine);
            int y2 = y + 1;
            while (y2 < y1 && cell_at(y2, oy, b.h, c->h, scale, c->nine) == sy) {
                y2++;
            }
            const uint8_t *row = sheet + (size_t)(c->y + sy) * MOY_THEME_SHEET_W + c->x;
            for (int k = 0; k < c->w; k++) {
                rc[k] = slot[row[k] & 15];
            }
            int ci = rc[xm[0]];
            for (int x = cx; x < cx1;) {
                int x2 = x + 1, next = ci;
                while (x2 < cx1 && (next = rc[xm[x2 - cx]]) == ci) {
                    x2++;
                }
                if (ci >= 0) {
                    moy_target_fill(&d->t, b.x + x, b.y + y, x2 - x, y2 - y,
                                    d->row->pal[moy_ui_pidx(d->cart, ci)]);
                }
                x = x2;
                ci = next;
            }
            y = y2;
        }
    }
    return 1;
}

// -- a game's skin (moy_ui.h) ---------------------------------------------------------

static struct {
    const uint8_t *pix;
    int w, h, key, on;          // `on`: a block is set (a skin, not a sheet alone)
    int16_t cell[2 * MOY_UI_SKINS];
} s_skin;

int moy_ui_skin_set(const uint8_t *pix, int w, int h, const int16_t cells[2 * MOY_UI_SKINS], int key) {
    s_skin.pix = NULL;
    s_skin.on = 0;
    if (pix == NULL) {
        return MOY_UI_OK;
    }
    for (int i = 0; i < MOY_UI_SKINS; i++) {
        int x = cells[2 * i], y = cells[2 * i + 1];
        if (x >= 0 && (x + 24 > w || y < 0 || y + 24 > h)) {
            return MOY_UI_BAD;
        }
        s_skin.cell[2 * i] = (int16_t)x;
        s_skin.cell[2 * i + 1] = (int16_t)y;
        s_skin.on |= x >= 0;
    }
    s_skin.w = w;
    s_skin.h = h;
    s_skin.key = key;
    s_skin.pix = pix;
    return MOY_UI_OK;
}

int moy_ui_skin_on(const moy_ui_sink_t *s) {
    return s_skin.pix != NULL && s_skin.on && s->cart;
}

int moy_ui_skin_of(int part, int state) {
    switch (part) {
        case MOY_UI_K_PANEL:
        case MOY_UI_K_DIALOG:
        case MOY_UI_K_GROUP:
            return MOY_UI_SKIN_PANEL;
        case MOY_UI_K_ROW:
        case MOY_UI_K_CELL:
        case MOY_UI_K_CHIP:
        case MOY_UI_K_TOGGLE:
        case MOY_UI_K_ROW_MENU:
        case MOY_UI_K_ROW_LIST:
        case MOY_UI_K_ROW_CTA:
        case MOY_UI_K_BUTTON:
        case MOY_UI_K_BUTTON_PRIMARY:
        case MOY_UI_K_BUTTON_TONAL:
        case MOY_UI_K_BUTTON_DANGER:
        case MOY_UI_K_TAB:
        case MOY_UI_K_TEXT_FIELD:
        case MOY_UI_K_GAME_BTN:
        case MOY_UI_K_GAME_ICON_BTN:
        case MOY_UI_K_MINI_BTN:
        case MOY_UI_K_VALUE_ROW:
            return state == MOY_UI_PRESSED || state == MOY_UI_ON ? MOY_UI_SKIN_FOCUS
                                                                 : MOY_UI_SKIN_BUTTON;
        default:
            return -1;
    }
}

// Skin block `which` stretched over `b` on an open draw: a 9-slice of 8-pixel
// tiles at scale `fs`, run-length fills, the key colour left as it is. Each
// column's source is found once per box, and the rows whose source rows hold
// the same pixels (a block's plain middle) are filled as one: a box costs its
// runs, never its pixels.
#define SKIN_MAX_W 1280

static void skin_box(draw_t *d, moy_ui_box_t b, int which, int fs) {
    int scale = fs < 1 ? 1 : fs;
    const uint8_t *src = s_skin.pix + (size_t)s_skin.cell[2 * which + 1] * s_skin.w
                         + s_skin.cell[2 * which];
    // the target's clip, in the box's own coordinates
    int x0 = d->t.cx0 + d->t.cam_x - b.x, x1 = d->t.cx1 + d->t.cam_x - b.x;
    int y0 = d->t.cy0 + d->t.cam_y - b.y, y1 = d->t.cy1 + d->t.cam_y - b.y;
    x0 = x0 > 0 ? x0 : 0;
    y0 = y0 > 0 ? y0 : 0;
    x1 = x1 < b.w ? x1 : b.w;
    y1 = y1 < b.h ? y1 : b.h;
    if (x1 - x0 > SKIN_MAX_W) {
        x1 = x0 + SKIN_MAX_W;
    }
    if (x1 <= x0 || y1 <= y0) {
        return;
    }
    uint8_t xm[SKIN_MAX_W];
    for (int x = x0; x < x1; x++) {
        xm[x - x0] = (uint8_t)nine_at(x, b.w, 24, scale);
    }
    // each source row's first twin: rows alike draw as one
    uint8_t same[24];
    for (int r = 0; r < 24; r++) {
        same[r] = (uint8_t)r;
        for (int q = 0; q < r; q++) {
            if (!memcmp(src + (size_t)q * s_skin.w, src + (size_t)r * s_skin.w, 24)) {
                same[r] = (uint8_t)q;
                break;
            }
        }
    }
    d->row->st[MOY_ST_N_FILL]++;
    for (int y = y0; y < y1;) {
        int sy = same[nine_at(y, b.h, 24, scale)];
        int y2 = y + 1;
        while (y2 < y1 && same[nine_at(y2, b.h, 24, scale)] == sy) {
            y2++;
        }
        const uint8_t *row = src + (size_t)sy * s_skin.w;
        for (int x = x0; x < x1;) {
            int ci = row[xm[x - x0]];
            int x2 = x + 1;
            while (x2 < x1 && row[xm[x2 - x0]] == ci) {
                x2++;
            }
            if (ci != s_skin.key) {
                moy_target_fill(&d->t, b.x + x, b.y + y, x2 - x, y2 - y,
                                d->row->pal[moy_ui_pidx(1, ci)]);
            }
            x = x2;
        }
        y = y2;
    }
}

int moy_ui_skin_paint(const moy_ui_sink_t *s, moy_ui_box_t b, int which, int fs) {
    if (s_skin.pix == NULL || !s->cart || which < 0 || which >= MOY_UI_SKINS
        || s_skin.cell[2 * which] < 0) {
        return 0;
    }
    draw_t d;
    open_draw(s, &d);
    skin_box(&d, b, which, fs);
    return 1;
}

// Sheet tile `t` at (x, y), each pixel a `px` square, the key colour left.
static void skin_tile(draw_t *d, int t, int x, int y, int px) {
    int per = s_skin.w / 8;
    if (t < 0 || per <= 0 || (t / per + 1) * 8 > s_skin.h) {
        return;
    }
    const uint8_t *src = s_skin.pix + (size_t)(t / per) * 8 * s_skin.w + (t % per) * 8;
    for (int j = 0; j < 8; j++, src += s_skin.w) {
        for (int i = 0; i < 8;) {
            int ci = src[i], i2 = i + 1;
            while (i2 < 8 && src[i2] == ci) {
                i2++;
            }
            if (ci != s_skin.key) {
                moy_target_fill(&d->t, x + i * px, y + j * px, (i2 - i) * px, px,
                                d->row->pal[moy_ui_pidx(1, ci)]);
            }
            i = i2;
        }
    }
}

int moy_ui_items_paint(const moy_ui_sink_t *s, int x, int y, int cols, int n,
                       const int16_t *tile, const int16_t *count, int focus, int lift,
                       int carry, int ink, int fs) {
    if (s_skin.pix == NULL || cols <= 0) {
        return MOY_UI_BAD;
    }
    draw_t d;
    open_draw(s, &d);
    int f = fs < 1 ? 1 : fs, side = 24 * f;
    uint16_t col = d.row->pal[moy_ui_pidx(1, ink)];
    for (int k = 0; k < n; k++) {
        int cx = x + (k % cols) * side, cy = y + (k / cols) * side;
        int which = k == focus ? MOY_UI_SKIN_FOCUS : MOY_UI_SKIN_ITEM;
        if (s_skin.cell[2 * which] >= 0) {
            moy_ui_box_t b = {(int16_t)cx, (int16_t)cy, (int16_t)side, (int16_t)side};
            skin_box(&d, b, which, f);
        }
        if (tile[k] < 0 || k == lift) {
            continue;
        }
        skin_tile(&d, tile[k], cx + 4 * f, cy + 4 * f, 2 * f);
        if (count[k] > 1) {
            char num[8];
            int m = 0, v = count[k] > 9999 ? 9999 : count[k];
            char rev[8];
            while (v > 0) {
                rev[m++] = (char)('0' + v % 10);
                v /= 10;
            }
            for (int i = 0; i < m; i++) {
                num[i] = rev[m - 1 - i];
            }
            moy_ui_span_t t = {(const uint8_t *)num, (size_t)m};
            moy_ui_text_in(s, 0, 0, t, cx + 15 * f, cy + 16 * f, col);
        }
    }
    if (carry >= 0 && focus >= 0 && focus < n) {
        // the item carried, raised over the cell the keys are on
        int cx = x + (focus % cols) * side, cy = y + (focus / cols) * side;
        skin_tile(&d, carry, cx + 4 * f, cy - 2 * f, 2 * f);
    }
    return MOY_UI_OK;
}

int moy_ui_item_paint(const moy_ui_sink_t *s, int tile, int x, int y, int fs) {
    if (s_skin.pix == NULL) {
        return MOY_UI_BAD;
    }
    draw_t d;
    open_draw(s, &d);
    skin_tile(&d, tile, x, y, 2 * fs);
    return MOY_UI_OK;
}

// The part's surface in `state`, painted in place of its field and edge when
// the theme gives it one: 1, or 0 for "draw the field and edge as ever". A
// part with a sprite in the sheet draws the sprite instead (the title
// buttons and the window's 9-slice are the frame's own).
static int surface(draw_t *d, moy_ui_box_t b, int part, int state, int field, int edge) {
    if (s_skin.pix != NULL && s_skin.on && d->cart && part < MOY_THEME_P_WINDOW) {
        // a game's skin: its block, or no surface at all (moy_ui.h)
        int which = moy_ui_skin_of(part, state);
        if (which >= 0 && s_skin.cell[2 * which] >= 0) {
            skin_box(d, b, which, d->tfs);
        }
        return 1;
    }
    if (part != MOY_THEME_P_WINDOW_BUTTON
        && sprite(d, b, moy_theme_sheet_cell(part, state, 0), d->tfs)) {
        return 1;
    }
    const moy_ui_surface_t *sf = moy_ui_shape_surface(d->sh, part, state);
    if (sf == NULL) {
        return 0;
    }
    d->row->st[MOY_ST_N_FILL] += moy_ui_paint_surface(&d->t, d->row->pal, d->cart, d->look, b,
                                                      sf, field, edge,
                                                      d->sh->metric[MOY_THEME_M_RADIUS]);
    return 1;
}

int moy_ui_sink_glyph(const moy_ui_sink_t *s, int g, int x, int y, int w, int h, int ci,
                      int scale) {
    draw_t d;
    open_draw(s, &d);
    glyph(&d, g, x, y, w, h, ci, scale);
    return MOY_UI_OK;
}

// A clear colour's cell at (x, y), `t` by `u`: the grey checker in squares of `q`, its first
// light, then the white stroke from its top right corner to its bottom left.
static void clear_cell(draw_t *d, int x, int y, int t, int u, int q) {
    int dark = moy_theme_fixed(MOY_THEME_FIXED_DARK), white = moy_theme_fixed(MOY_THEME_FIXED_WHITE);
    fill(d, x, y, t, u, moy_theme_fixed(MOY_THEME_FIXED_LIGHT));
    for (int j = 0; j * q < u; j++) {
        for (int i = (j & 1) ? 0 : 1; i * q < t; i += 2) {
            int w = t - i * q < q ? t - i * q : q, h = u - j * q < q ? u - j * q : q;
            fill(d, x + i * q, y + j * q, w, h, dark);
        }
    }
    for (int k = 0; k < u; k++) {
        int a = t - 1 - (k + 1) * t / u + 1, b = t - k * t / u;
        fill(d, x + a, y + k, b > a ? b - a : 1, 1, white);
    }
}

int moy_ui_cells_colour(const moy_ui_cells_t *q, int i) {
    return q->list != NULL ? q->list[i] : q->first + i;
}

int moy_ui_cells_index(const moy_ui_cells_t *q, int v) {
    for (int i = 0; q->list != NULL && i < q->count; i++) {
        if (q->list[i] == v) {
            return i;
        }
    }
    return q->list == NULL && v >= q->first && v < q->first + q->count ? v - q->first : -1;
}

int moy_ui_cells_draw(const moy_ui_sink_t *s, int x, int y, const moy_ui_cells_t *q, int cur, int ring) {
    draw_t d;
    open_draw(s, &d);
    int side = q->side, h = q->h > 0 ? q->h : side, cols = q->cols, gap = q->gap;
    int t = side - gap, u = h - gap;
    if (cols < 1 || t < 1 || u < 1) {
        return MOY_UI_OK;
    }
    int rows = (q->count + cols - 1) / cols, least = t < u ? t : u;
    int fs = s->fs > 0 ? s->fs : 1, sq = least / 4 > 3 * fs ? least / 4 : 3 * fs;
    for (int i = 0; i < q->count; i++) {
        int cx = x + (i % cols) * side, cy = y + (i / cols) * h, v = moy_ui_cells_colour(q, i);
        if (v == q->clear) {
            clear_cell(&d, cx, cy, t, u, sq);
        } else {
            fill(&d, cx, cy, t, u, v & 63);
        }
    }
    int sf = moy_ui_token(d.look, MOY_UI_T_SURFACE);
    if (q->edge) {
        rectb(&d, x - gap / 2, y - gap / 2, cols * side, rows * h,
              moy_ui_token(d.look, MOY_UI_T_BORDER));
    }
    int i = moy_ui_cells_index(q, cur);
    if (i < 0) {
        return MOY_UI_OK;
    }
    int cx = x + (i % cols) * side, cy = y + (i / cols) * h;
    // the current mark: a line of ink, one of surface within, never a palette colour
    rectb(&d, cx, cy, t, u, moy_ui_token(d.look, MOY_UI_T_INK));
    rectb(&d, cx + 1, cy + 1, t - 2, u - 2, sf);
    if (ring) {
        // the keys' cursor (ui_draw.cursor): a dark keyline, surface, the accent ring, surface
        rectb(&d, cx - 1, cy - 1, t + 2, u + 2, 0);
        rectb(&d, cx - 2, cy - 2, t + 4, u + 4, sf);
        rings(&d, cx - 4, cy - 4, t + 8, u + 8, moy_ui_token(d.look, MOY_UI_T_ACCENT), 2);
        rectb(&d, cx - 5, cy - 5, t + 10, u + 10, sf);
    }
    return MOY_UI_OK;
}

int moy_ui_fdiv(int a, int b) {
    int q = a / b, r = a % b;
    return (r != 0 && ((r < 0) != (b < 0))) ? q - 1 : q;
}

static int metric(int kind, int slot) {
    int n = 0;
    const int16_t *m = moy_ui_metrics(kind, &n);
    return m != NULL && slot < n ? m[slot] : 0;
}

int moy_ui_state_of(int flags, int interact) {
    if (flags & MOY_UI_F_DISABLED) {
        return MOY_UI_DISABLED;
    }
    if (interact == MOY_UI_PRESSED) {
        return MOY_UI_PRESSED;
    }
    if (flags & MOY_UI_F_HOT) {
        return MOY_UI_HOT;
    }
    if (flags & MOY_UI_F_ON) {
        return MOY_UI_ON;
    }
    if (interact == MOY_UI_HOVER) {
        return MOY_UI_HOVER;
    }
    return MOY_UI_REST;
}

// The (field, ink, edge) a widget paints: the caller's where it gave one,
// else the style's for its kind and state under the sink's look.
static void colours(const draw_t *d, int kind, int state, const int16_t over[3],
                    int16_t out[3]) {
    moy_ui_colors(d->look, kind, state, out);
    for (int i = 0; i < 3; i++) {
        if (over != NULL && over[i] != MOY_UI_FROM_STYLE) {
            out[i] = over[i];
        }
    }
}

static int dflt(int16_t v, int d) {
    return v == MOY_UI_DEFAULT ? d : v;
}

// -- the marks a part draws (moy_ui.h, the marks) ------------------------------------
//
// FOCUS is the theme's focus mark and ON the current mark, each over the
// part's rest field and under its content; in a window behind, the current
// mark is the back one and no focus is drawn. mark_flags answers the flags
// the part's state reads.
static int mark_flags(int flags) {
    return flags & ~MOY_UI_F_ON;
}

// Whether colour `a` clears colour `b` 3:1 (both colour values).
static int clears(int a, int b) {
    int32_t la = moy_theme_lum_of(a), lb = moy_theme_lum_of(b);
    int32_t hi = la > lb ? la : lb, lo = la > lb ? lb : la;
    return hi + 500 >= 3 * (lo + 500);
}

// The marks of a part of item kind `kind` with `flags` on box b: drawn where
// `draw` (MOY_UI_PHASE_FRAME; with MOY_UI_PHASE_AGAIN, a focus mark drawn once
// more, counted no more), and *ink and *on (the field under the text, none
// over a mark) follow them; `r` is the part's corner radius, which its marks
// follow, and `danger` says its ink is a danger ink, which a focus fill keeps (L5).
static void part_marks(const moy_ui_sink_t *s, moy_ui_box_t b, int flags, int fs, int draw,
                       int kind, int r, int danger, int *ink, int *on) {
    const moy_ui_marks_t *m = moy_ui_marks();
    int field = *on;
    int again = draw & MOY_UI_PHASE_AGAIN;
    int mi, how = (draw & MOY_UI_PHASE_FRAME ? 0 : MOY_UI_MARK_INK) | (again ? MOY_UI_MARK_AGAIN : 0);
    draw &= MOY_UI_PHASE_FRAME;
    if (flags & MOY_UI_F_ON) {
        moy_ui_current_in(s, b, kind, r, how | (s->shown ? 0 : MOY_UI_MARK_BACK), fs,
                          &mi, 0);
        *ink = mi >= 0 ? mi : *ink;
        *on = -1;
    }
    if ((flags & MOY_UI_F_FOCUS) && m->active) {
        const moy_ui_mark_t *k = moy_ui_mark_of(kind, MOY_UI_MS_FOCUS);
        // a mark inside the part in its own fill's colour (Moy's bar on its
        // accent primary) would not show: a ring round it then
        int fc = moy_ui_mark_colour(s, kind, MOY_UI_MS_FOCUS);
        if (field >= 0 && fc >= 0 && k->mark != MOY_UI_MK_RING && k->mark != MOY_UI_MK_FILL
            && !clears(fc, field)) {
            if (draw) {
                moy_ui_focus_in(s, b, kind, r, MOY_UI_MARK_RING | (again ? 0 : MOY_UI_MARK_COUNT), fs,
                                NULL, &mi, 0);
            }
            return;
        }
        mi = danger ? *ink : -1;
        moy_ui_focus_in(s, b, kind, r,
                        how | ((flags & MOY_UI_F_ON) ? MOY_UI_MARK_BOTH : 0)
                            | (danger ? MOY_UI_MARK_DANGER : 0),
                        fs, NULL, &mi, 0);
        *ink = mi >= 0 ? mi : *ink;
        *on = -1;
    }
}

// -- row ---------------------------------------------------------------------------

int moy_ui_row(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, int flags, int interact,
               const moy_ui_row_t *r, int phase) {
    draw_t d;
    open_draw(s, &d);
    int fs = r->fs, x = b.x, y = b.y, w = b.w, h = b.h;
    int16_t c[3];
    int state = moy_ui_state_of(mark_flags(flags), interact);
    colours(&d, kind, state, r->colors, c);
    int field = c[0], ink = c[1], edge = c[2];
    int on = -1, ring = 0;      // the field this call filled under the text, its rings
    if ((phase & MOY_UI_PHASE_FRAME) && !surface(&d, b, kind, state, field, edge)) {
        if (field >= 0) {
            fill(&d, x, y, w, h, field);
            on = field;
        }
        int n = metric(MOY_UI_K_ROW, MOY_UI_M_ROW_EDGE);
        if ((flags & MOY_UI_F_EDGE) && edge >= 0 && n > 0) {
            rings(&d, x, y, w, h, edge, n);
            ring = n;
        }
    }
    part_marks(s, b, flags, fs, phase & MOY_UI_PHASE_FRAME, MOY_UI_ITEM_ROW, 0, 0, &ink, &on);
    if (!(phase & MOY_UI_PHASE_CONTENT)) {
        return MOY_UI_OK;
    }
    use_part(&d, kind, state, fs);
    int pad = dflt(r->pad, metric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * fs);
    int ts = fs * r->scale;     // the label's measuring scale
    int tx = x + pad;
    int right = x + w - dflt(r->pad_right, pad);
    if (flags & MOY_UI_F_ICON) {
        tx += metric(MOY_UI_K_ROW, MOY_UI_M_ROW_ICON) * fs + pad;
    } else if (flags & MOY_UI_F_GLYPH) {
        int box = dflt(r->glyph_size, metric(MOY_UI_K_ROW, MOY_UI_M_ROW_GLYPH)) * fs;
        if (r->glyph >= 0) {
            glyph(&d, r->glyph, tx, y + moy_ui_fdiv(h - box, 2), box, box,
                  r->glyph_ink == MOY_UI_FROM_STYLE ? ink : r->glyph_ink, d.tfs);
        }
        tx += box + pad;
    }
    int ty = y + (r->text_dy == MOY_UI_DEFAULT ? moy_ui_fdiv(h - d.f.line * ts, 2)
                                               : r->text_dy);
    if (r->value.p != NULL) {
        uint8_t vb[T_CUT];
        moy_ui_span_t vt = t_cut(&d.f, r->value, right - tx, ts, vb);
        size_t vn = vt.n;
        if (vn) {
            int vw = t_w(&d.f, vt.p, vn, ts);
            text_over(&d, vt.p, vn, right - vw, ty,
                      r->value_ink == MOY_UI_FROM_STYLE ? ink : r->value_ink, on,
                      span_box(right - vw, right, b, ring));
            right -= vw + metric(MOY_UI_K_ROW, MOY_UI_M_ROW_GAP) * d.f.w * ts;
        }
    }
    if (r->label.n) {
        uint8_t lb[T_CUT];
        moy_ui_span_t lt = t_cut(&d.f, r->label, right - tx, ts, lb);
        size_t ln = lt.n;
        if (ln) {
            text_over(&d, lt.p, ln, tx, ty, ink, on, span_box(tx, right, b, ring));
        }
    }
    return MOY_UI_OK;
}

// -- cell --------------------------------------------------------------------------

int moy_ui_cell(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, int flags, int interact,
                const moy_ui_cell_t *k, int phase, moy_ui_box_t *art) {
    draw_t d;
    open_draw(s, &d);
    int fs = k->fs, x = b.x, y = b.y, w = b.w, h = b.h;
    int state = moy_ui_state_of(mark_flags(flags), interact);
    int16_t c[3];
    colours(&d, kind, state, k->colors, c);
    int field = c[0], ink = c[1], edge = c[2];
    int on = -1;
    part_marks(s, b, flags, fs, 0, MOY_UI_ITEM_CELL, 0, 0, &ink, &on);
    (void)on;
    int pad = dflt(k->pad, metric(MOY_UI_K_CELL, MOY_UI_M_CELL_PAD) * fs);
    int has_label = (flags & MOY_UI_F_LABEL) != 0;
    int cap = dflt(k->caption_h, has_label ? metric(MOY_UI_K_CELL, MOY_UI_M_CELL_CAPTION) * fs
                                           : 0);
    int n = metric(MOY_UI_K_CELL, MOY_UI_M_CELL_EDGE);
    if (phase & MOY_UI_PHASE_FRAME) {
        if (surface(&d, b, kind, state, field, edge)) {
            n = 0;                          // the surface drew the edge
        } else if (field >= 0) {
            fill(&d, x, y, w, h, field);
        }
        part_marks(s, b, flags, fs, 1, MOY_UI_ITEM_CELL, 0, 0, &ink, &on);
        use_part(&d, kind, state, fs);
        if (has_label && cap > 0) {
            int cap_y = y + h - cap;
            int cap_ink = ink;
            if (flags & MOY_UI_F_BAND) {
                int16_t bc[3];
                moy_ui_colors(d.look, MOY_UI_K_CELL_BAND, state, bc);
                int bf = k->band_fill == MOY_UI_FROM_STYLE ? bc[0] : k->band_fill;
                int bi = k->band_ink == MOY_UI_FROM_STYLE ? bc[1] : k->band_ink;
                if (bf >= 0) {
                    fill(&d, x, cap_y, w, cap, bf);
                }
                cap_ink = bi;
            }
            uint8_t lb[T_CUT];
            moy_ui_span_t lt = t_cut(&d.f, k->label, w - 2 * pad, fs, lb);
            size_t ln = lt.n;
            if (ln) {
                int lw = t_w(&d.f, lt.p, ln, fs);
                int lx;
                if (k->text_dx != MOY_UI_DEFAULT) {
                    lx = x + k->text_dx;
                } else if (flags & MOY_UI_F_BAND) {
                    lx = x + pad + metric(MOY_UI_K_CELL, MOY_UI_M_CELL_INDENT) * fs;
                } else {
                    lx = x + moy_ui_fdiv(w - lw, 2);
                }
                int ly = k->text_dy != MOY_UI_DEFAULT ? y + k->text_dy
                                                      : cap_y + moy_ui_fdiv(cap - d.f.line * fs, 2);
                text(&d, lt.p, ln, lx, ly, cap_ink);
            }
        }
        if (edge >= 0 && n > 0 && !(flags & MOY_UI_F_EDGE_LAST)) {
            rings(&d, x, y, w, h, edge, n);
        }
    }
    int ax = x + pad, ay = y + pad;
    int aw = w - 2 * pad > 0 ? w - 2 * pad : 0;
    int ah = h - pad - cap > 0 ? h - pad - cap : 0;
    if (art != NULL) {
        art->x = (int16_t)ax;
        art->y = (int16_t)ay;
        art->w = (int16_t)aw;
        art->h = (int16_t)ah;
    }
    if (phase & MOY_UI_PHASE_CONTENT) {
        if (!(phase & MOY_UI_PHASE_FRAME)) {
            n = moy_ui_shape_surface(d.sh, kind, state) != NULL ? 0 : n;
            use_part(&d, kind, state, fs);
        }
        if (!(flags & MOY_UI_F_ICON) && (flags & MOY_UI_F_GLYPH) && k->glyph >= 0) {
            int box = metric(MOY_UI_K_CELL, MOY_UI_M_CELL_GLYPH) * fs;
            glyph(&d, k->glyph, ax + moy_ui_fdiv(aw - box, 2), ay + moy_ui_fdiv(ah - box, 2),
                  box, box, ink, d.tfs);
        }
        if (edge >= 0 && n > 0 && (flags & MOY_UI_F_EDGE_LAST)) {
            rings(&d, x, y, w, h, edge, n);
        }
    }
    return MOY_UI_OK;
}

// -- label ---------------------------------------------------------------------------

int moy_ui_label(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t, int ink,
                 int align) {
    return moy_ui_label_paint(s, b, t, ink, align, NULL);
}

int moy_ui_label_paint(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t, int ink,
                       int align, const moy_ui_label_paint_t *lp) {
    draw_t d;
    open_draw(s, &d);
    uint8_t tb[T_CUT];
    t = t_cut(&d.f, t, b.w, d.tfs, tb);
    size_t n = t.n;
    int w = t_w(&d.f, t.p, n, d.tfs);
    int x = b.x;
    if (align == MOY_TEXT_CENTER) {
        x += moy_ui_fdiv(b.w - w, 2);
    } else if (align == MOY_TEXT_RIGHT) {
        x += b.w - w;
    }
    if (n) {
        int y = b.y + moy_ui_fdiv(b.h - d.f.line * d.tfs, 2);
        moy_text_paint_t p = {MOY_TEXT_BG_READ, b.x, b.y, b.w, b.h, MOY_TEXT_NO_SHADOW, 0, 0, 0};
        if (lp != NULL && lp->bg >= 0) {
            p.bg = d.row->pal[moy_ui_pidx(d.cart, lp->bg)];
        }
        if (lp != NULL && lp->shadow >= 0 && lp->shadow_a > 0) {
            p.shadow = d.row->pal[moy_ui_pidx(d.cart, lp->shadow)];
            p.shadow_a = lp->shadow_a;
            p.shadow_dx = lp->dx;
            p.shadow_dy = lp->dy;
        }
        text_paint(&d, t.p, n, x, y, ink, &p);
    }
    return w;
}

// -- scrolling ------------------------------------------------------------------------

int moy_ui_bar_rect(moy_ui_box_t view, int content, int offset, int horizontal, int fs,
                    int bar_w, moy_ui_box_t *out) {
    int vis = horizontal ? view.w : view.h;
    int m = content - vis > 0 ? content - vis : 0;
    if (m <= 0 || vis <= 0) {
        return 0;
    }
    int bw = bar_w * fs;
    int min = metric(MOY_UI_K_SCROLLBAR, MOY_UI_M_SCROLLBAR_MIN) * fs;
    int th = moy_ui_fdiv(vis * vis, content);
    if (th < min) {
        th = min;
    }
    int tp = moy_ui_fdiv((vis - th) * offset, m);
    if (horizontal) {
        *out = (moy_ui_box_t){(int16_t)(view.x + tp), (int16_t)(view.y + view.h - bw),
                              (int16_t)th, (int16_t)bw};
    } else {
        *out = (moy_ui_box_t){(int16_t)(view.x + view.w - bw), (int16_t)(view.y + tp),
                              (int16_t)bw, (int16_t)th};
    }
    return 1;
}

int moy_ui_scrollbar(const moy_ui_sink_t *s, moy_ui_box_t view, int content, int offset,
                     int horizontal, int fs, int bar_w) {
    moy_ui_box_t r;
    if (!moy_ui_bar_rect(view, content, offset, horizontal, fs, bar_w, &r)) {
        return MOY_UI_OK;
    }
    draw_t d;
    open_draw(s, &d);
    int16_t c[3];
    moy_ui_colors(d.look, MOY_UI_K_SCROLLBAR, MOY_UI_REST, c);
    int bw = bar_w * fs;
    if (c[0] >= 0) {
        if (horizontal) {
            fill(&d, view.x, view.y + view.h - bw, view.w, bw, c[0]);
        } else {
            fill(&d, view.x + view.w - bw, view.y, bw, view.h, c[0]);
        }
    }
    if (c[1] >= 0) {
        fill(&d, r.x, r.y, r.w, r.h, c[1]);
    }
    return MOY_UI_OK;
}

int moy_ui_divider(const moy_ui_sink_t *s, moy_ui_box_t b, int across, int hw, int hl, int held,
                   int at, int line) {
    draw_t d;
    open_draw(s, &d);
    if (hw > 0 && hl > 0) {
        int x, y, w, h;
        if (across) {
            x = b.x + (b.w - hw) / 2;
            y = b.y + (b.h - hl) / 2;
            w = hw;
            h = hl;
        } else {
            x = b.x + (b.w - hl) / 2;
            y = b.y + (b.h - hw) / 2;
            w = hl;
            h = hw;
        }
        moy_shape_paint_t fillp;
        memset(&fillp, 0, sizeof(fillp));
        fillp.n = 1;
        int32_t rc = moy_ui_depth()->rule_c;            // the rules' own colour, else the border's
        fillp.c[0] = rc >= 128 ? moy_shape_wire(moy_theme_rgb565(rc))
                     : d.row->pal[moy_ui_pidx(d.cart, rc >= 0 ? rc : moy_ui_token(d.look, MOY_UI_T_BORDER))];
        moy_shape_rrect_t sr;
        memset(&sr, 0, sizeof(sr));
        int r = moy_ui_corner(hw / 2);
        for (int i = 0; i < 4; i++) {
            sr.r[i] = (uint8_t)(r > 255 ? 255 : r);
        }
        sr.line_lo = -1;
        sr.fill = &fillp;
        moy_shape_rrect(&d.t, x, y, w, h, &sr);
        d.row->st[MOY_ST_N_FILL]++;
    }
    if (held && line > 0) {
        int ci = moy_ui_token(d.look, MOY_UI_T_VALUE);
        if (across) {
            fill(&d, at + (b.w - line) / 2, b.y, line, b.h, ci);
        } else {
            fill(&d, b.x, at + (b.h - line) / 2, b.w, line, ci);
        }
    }
    return 1;
}

void moy_ui_paper(const moy_ui_sink_t *s, moy_ui_box_t b, int r, int ci) {
    draw_t d;
    open_quiet(s, &d);
    moy_shape_paint_t fillp;
    memset(&fillp, 0, sizeof(fillp));
    fillp.n = 1;
    fillp.c[0] = d.row->pal[moy_ui_pidx(d.cart, ci)];
    moy_shape_rrect_t sr;
    memset(&sr, 0, sizeof(sr));
    r = moy_ui_corner(r);
    for (int i = 0; i < 4; i++) {
        sr.r[i] = (uint8_t)(r > 255 ? 255 : r < 0 ? 0 : r);
    }
    sr.line_lo = -1;
    sr.fill = &fillp;
    moy_shape_rrect(&d.t, b.x, b.y, b.w, b.h, &sr);
    d.row->st[MOY_ST_N_FILL]++;
}

int moy_ui_fill_uncovered(const moy_ui_sink_t *s, moy_ui_box_t in, moy_ui_box_t out,
                          int ci) {
    if (in.w <= 0 || in.h <= 0) {
        return MOY_UI_OK;
    }
    draw_t d;
    open_draw(s, &d);
    int ix = in.x, iy = in.y, ix1 = in.x + in.w, iy1 = in.y + in.h;
    int ox = out.x, oy = out.y, ox1 = out.x + out.w, oy1 = out.y + out.h;
    if (ox >= ix1 || ox1 <= ix || oy >= iy1 || oy1 <= iy) {
        fill(&d, ix, iy, in.w, in.h, ci);
        return MOY_UI_OK;
    }
    if (iy < oy) {
        fill(&d, ix, iy, in.w, oy - iy, ci);
    }
    if (iy1 > oy1) {
        fill(&d, ix, oy1, in.w, iy1 - oy1, ci);
    }
    int my0 = iy > oy ? iy : oy;
    int my1 = iy1 < oy1 ? iy1 : oy1;
    if (my1 > my0) {
        if (ix < ox) {
            fill(&d, ix, my0, ox - ix, my1 - my0, ci);
        }
        if (ix1 > ox1) {
            fill(&d, ox1, my0, ix1 - ox1, my1 - my0, ci);
        }
    }
    return MOY_UI_OK;
}

// -- list ----------------------------------------------------------------------------

int moy_ui_list(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, const uint8_t *items,
                size_t len, int count, int row_h, int offset, int sel, int fs, int bar_w) {
    if (row_h <= 0) {
        return MOY_UI_BAD;
    }
    moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
    int32_t *st = row->st;
    // The rows clip to the list's box, inside whatever clip the canvas has.
    int32_t saved[4] = {st[MOY_ST_CX0], st[MOY_ST_CY0], st[MOY_ST_CX1], st[MOY_ST_CY1]};
    int bx0 = b.x - st[MOY_ST_CAM_X], by0 = b.y - st[MOY_ST_CAM_Y];
    int bx1 = bx0 + b.w, by1 = by0 + b.h;
    st[MOY_ST_CX0] = bx0 > saved[0] ? bx0 : saved[0];
    st[MOY_ST_CY0] = by0 > saved[1] ? by0 : saved[1];
    st[MOY_ST_CX1] = bx1 < saved[2] ? bx1 : saved[2];
    st[MOY_ST_CY1] = by1 < saved[3] ? by1 : saved[3];
    size_t at = 0;
    for (int i = 0; i < count && at <= len; i++) {
        size_t e = at;
        while (e < len && items[e] != 0) {
            e++;
        }
        int ry = b.y + i * row_h - offset;
        if (ry + row_h > b.y && ry < b.y + b.h) {
            moy_ui_row_t r;
            memset(&r, 0, sizeof(r));
            r.label.p = items + at;
            r.label.n = (uint16_t)(e - at);
            r.glyph = -1;
            r.glyph_size = r.pad = r.pad_right = r.text_dy = MOY_UI_DEFAULT;
            r.glyph_ink = r.value_ink = MOY_UI_FROM_STYLE;
            r.colors[0] = r.colors[1] = r.colors[2] = MOY_UI_FROM_STYLE;
            r.scale = 1;
            r.fs = (int16_t)fs;
            moy_ui_box_t rb = {b.x, (int16_t)ry, (int16_t)(b.w - bar_w * fs), (int16_t)row_h};
            moy_ui_row(s, rb, kind, (i == sel ? MOY_UI_F_ON : 0) | MOY_UI_F_EDGE, -1, &r,
                       MOY_UI_PHASE_ALL);
        }
        at = e + 1;
    }
    st[MOY_ST_CX0] = saved[0];
    st[MOY_ST_CY0] = saved[1];
    st[MOY_ST_CX1] = saved[2];
    st[MOY_ST_CY1] = saved[3];
    return moy_ui_scrollbar(s, b, count * row_h, offset, 0, fs, bar_w);
}

// -- buttons -------------------------------------------------------------------------

// The button's label run: where its icon or glyph and its label start, the
// label `lw` pixels wide.
static int button_off(moy_ui_box_t b, int iw, int lw, int fs) {
    int pad = metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_PAD) * fs;
    int tw = iw + lw;
    int align = metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_ALIGN);
    int off;
    if (align == MOY_TEXT_CENTER) {
        off = moy_ui_fdiv(b.w - tw, 2);
    } else if (align == MOY_TEXT_RIGHT) {
        off = b.w - pad - tw;
    } else {
        off = pad;
    }
    return off < pad ? pad : off;
}

// The width an icon or a glyph takes before the label: the icon and the one
// gap every button keeps between its icon and its word.
static int button_iw(int flags, int fs) {
    int gap = metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_ICON_GAP) * fs;
    if (flags & MOY_UI_F_ICON) {
        return metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_ICON) * fs + gap;
    }
    if (flags & MOY_UI_F_GLYPH) {
        return metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_GLYPH) * fs + gap;
    }
    return 0;
}

int moy_ui_button_x(moy_ui_box_t b, int flags, moy_ui_span_t label, int fs) {
    int iw = button_iw(flags, fs);
    int pad = metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_PAD) * fs;
    tfont_t f = role_font(moy_ui_cart_ui(), MOY_UI_FONT_UI);
    int ell = 0;
    size_t ln = moy_ui_cut_text(f.id, label.p, label.n, b.w - 2 * pad - iw, fs, &ell);
    int lw = !ln && (flags & MOY_UI_F_ICON) ? 0 : t_w(&f, label.p, ln, fs) + (ell ? t_w(&f, moy_ui_dots(ell).p, 3, fs) : 0);
    return b.x + button_off(b, iw, lw, fs);
}

// A button's body: the field and its rings in the kind's shape (moy_ui_button_style): square with no radius
// and no bevel as fills, else a rounded rect (native/moy_gfx/moy_shape.h),
// a circle the shorter side across, a bevel the shade_hi/shade_lo ring.
// `across` its icon and words, which a circle holds or the key is a pill.
// *on gets the field under the text, *ring the rings.
enum { BTN_ROUND = 0, BTN_CIRCLE = 1, BTN_SQUARE = 2 };

static void button_body(draw_t *d, moy_ui_box_t b, const moy_ui_btn_style_t *bs, int across, int *on,
                        int *ring) {
    int bg = bs->c[0], edge = bs->c[2];
    int n = bs->edge_w >= 0 ? bs->edge_w : metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_EDGE);
    int r = bs->shape == BTN_SQUARE || bs->r < 0 ? 0 : bs->r;
    int bevel = bs->bevel > 0;
    if (r == 0 && !bevel && bs->shape != BTN_CIRCLE) {
        if (bg >= 0) {
            fill(d, b.x, b.y, b.w, b.h, bg);
            *on = bg;
        }
        if (n > 0 && edge >= 0) {
            rings(d, b.x, b.y, b.w, b.h, edge, n);
            *ring = n;
        }
        return;
    }
    int x = b.x, y = b.y, w = b.w, h = b.h;
    if (bs->shape == BTN_CIRCLE) {
        int dm = w < h ? w : h;
        int wide = 2 * w >= 3 * h || (w > h && across > dm);    // a wide key is a pill
        int bw = wide ? w - (h - dm) : dm;
        x += (w - bw) / 2;
        y += (h - dm) / 2;
        w = bw;
        h = dm;
        r = dm / 2;
    }
    moy_shape_paint_t fillp;
    memset(&fillp, 0, sizeof(fillp));
    moy_shape_rrect_t sr;
    memset(&sr, 0, sizeof(sr));
    for (int i = 0; i < 4; i++) {
        sr.r[i] = (uint8_t)(r > 255 ? 255 : r);
    }
    sr.stepped = (uint8_t)moy_ui_depth()->stepped;
    if (bg >= 0) {
        fillp.n = 1;
        fillp.c[0] = d->row->pal[moy_ui_pidx(d->cart, bg)];
        sr.fill = &fillp;
        *on = bg;
    }
    if (bevel) {
        sr.line = (uint8_t)(n > 0 ? n : 1);
        sr.line_hi = d->row->pal[moy_ui_pidx(d->cart, moy_ui_token(d->look, MOY_UI_T_SHADE_HI))];
        sr.line_lo = d->row->pal[moy_ui_pidx(d->cart, moy_ui_token(d->look, MOY_UI_T_SHADE_LO))];
    } else if (n > 0 && edge >= 0) {
        sr.line = (uint8_t)n;
        sr.line_hi = d->row->pal[moy_ui_pidx(d->cart, edge)];
        sr.line_lo = -1;
    }
    *ring = sr.line;
    moy_shape_rrect(&d->t, x, y, w, h, &sr);
    d->row->st[MOY_ST_N_FILL]++;
}

// The face a button's label draws in: the `key` or `op` role's where the
// kind's font leaf names one (moy_ui_button_style), a font is installed for
// it and it draws every character of the label, and the label fits the `w`
// it has or the ui role's face does not draw it all; else the ui role's.
static void label_font(draw_t *d, const moy_ui_btn_style_t *bs, moy_ui_span_t label, int w, int fs) {
    if (d->run || bs->font < 0) {
        return;
    }
    tfont_t f = role_font(d->cart, bs->font == 0 ? MOY_UI_FONT_KEY : MOY_UI_FONT_OP);
    if (f.id != MOY_FONT_PETME128 && moy_text_covers(f.id, label.p, label.n)
        && (t_w(&f, label.p, label.n, fs) <= w || !moy_text_covers(d->f.id, label.p, label.n))) {
        d->f = f;
    }
}

int moy_ui_button_ring(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, int flags, int interact,
                       const moy_ui_button_t *k) {
    const moy_ui_marks_t *m = moy_ui_marks();
    if (!(flags & MOY_UI_F_FOCUS) || !m->active
        || moy_ui_mark_of(MOY_UI_ITEM_CELL, MOY_UI_MS_FOCUS)->mark != MOY_UI_MK_RING) {
        return 0;
    }
    draw_t d;
    open_draw(s, &d);
    int w = b.w, h = b.h;
    int state = moy_ui_state_of(mark_flags(flags & ~MOY_UI_F_HOT), interact);
    moy_ui_btn_style_t bs;
    moy_ui_button_style(d.look, kind, state, k->app, &bs);
    if (moy_ui_depth()->quiet && 18 * bs.r > 5 * b.h) {
        bs.r = (int8_t)(5 * b.h / 18);
    }
    int shaped = (bs.shape != BTN_SQUARE && bs.r > 0) || bs.shape == BTN_CIRCLE || bs.bevel > 0;
    int br = !shaped ? 0 : bs.shape == BTN_CIRCLE ? (w < h ? w : h) / 2 : bs.r;
    int danger = kind == MOY_UI_K_BUTTON_DANGER;
    int mi = !danger ? -1 : k->colors[1] != MOY_UI_FROM_STYLE ? k->colors[1] : bs.c[1];
    moy_ui_focus_in(s, b, MOY_UI_ITEM_CELL, br,
                    MOY_UI_MARK_AGAIN | ((flags & MOY_UI_F_ON) ? MOY_UI_MARK_BOTH : 0)
                        | (danger ? MOY_UI_MARK_DANGER : 0),
                    k->fs, NULL, &mi, 0);
    return 1;
}

int moy_ui_button(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, int flags, int interact,
                  const moy_ui_button_t *k, int phase) {
    draw_t d;
    open_draw(s, &d);
    int fs = k->fs, x = b.x, y = b.y, w = b.w, h = b.h;
    int state = moy_ui_state_of(mark_flags(flags & ~MOY_UI_F_HOT), interact);
    if ((flags & (MOY_UI_F_ON | MOY_UI_F_DISABLED)) == MOY_UI_F_ON && moy_ui_skin_on(s)) {
        state = MOY_UI_ON;      // a skin has no mark for the current one: its focus block is
    }
    moy_ui_btn_style_t bs;
    moy_ui_button_style(d.look, kind, state, k->app, &bs);
    int light = 0;              // its own field, a finger's shade over it (moy_ui_felt)
    if (state == MOY_UI_PRESSED && !moy_ui_depth()->quiet && bs.bevel <= 0 && k->colors[0] == MOY_UI_FROM_STYLE
        && moy_ui_felt(d.look)) {
        moy_ui_btn_style_t rest;
        moy_ui_button_style(d.look, kind, MOY_UI_REST, k->app, &rest);
        light = rest.c[0] >= 0 && rest.c[1] >= 0 && moy_theme_lum_of(rest.c[0]) > moy_theme_lum_of(rest.c[1]);
        if (light) {
            bs.c[0] = rest.c[0];
            bs.c[1] = rest.c[1];
        }
    }
    if (moy_ui_depth()->quiet && 18 * bs.r > 5 * b.h) {
        bs.r = (int8_t)(5 * b.h / 18);
    }
    for (int i = 0; i < 3; i++) {
        if (k->colors[i] != MOY_UI_FROM_STYLE) {
            bs.c[i] = k->colors[i];
        } else if (d.run && bs.c[i] >= MOY_THEME_SLOT0) {
            // A run's canvas has MOY64 only: a theme leaf placed in the
            // shell's block is its nearest, as a Python cart's inside the
            // boundary (moy_ui_pidx).
            bs.c[i] = (int16_t)moy_theme_nearest(bs.c[i]);
        }
    }
    if (state == MOY_UI_DISABLED && k->colors[0] == MOY_UI_FROM_STYLE && bs.bevel <= 0) {
        // a disabled button of any kind is the surface, its border and its
        // label in the dim ink (owner, 2026-11-05): it reads as there, and
        // off, never as a washed-out primary
        bs.c[0] = (int16_t)moy_ui_token(d.look, MOY_UI_T_SURFACE);
        bs.c[1] = (int16_t)moy_ui_token(d.look, MOY_UI_T_INK_DIM);
        bs.c[2] = (int16_t)moy_ui_token(d.look, MOY_UI_T_BORDER);
        bs.edge_w = (int8_t)(bs.edge_w > 0 ? bs.edge_w : fs);
    }
    int bg = bs.c[0], ink = bs.c[1], edge = bs.c[2];
    int on = -1, ring = 0;      // the field this call filled under the text, its rings
    // A shaped kind (a radius, a circle, a bevel: a theme with a look) is its
    // shape; a square one is the part's sprite or surface where the theme has one.
    int shaped = (bs.shape != BTN_SQUARE && bs.r > 0) || bs.shape == BTN_CIRCLE || bs.bevel > 0;
    if (moy_ui_skin_on(s)) {
        // a game's skin: its block is the face, its inks the label's
        shaped = 0;
        ink = moy_ui_token(d.look, state == MOY_UI_PRESSED || state == MOY_UI_ON
                                       ? MOY_UI_T_SELECTION_INK : MOY_UI_T_INK);
    }
    if ((phase & MOY_UI_PHASE_FRAME) && (shaped || !surface(&d, b, kind, state, bg, edge))) {
        button_body(&d, b, &bs, button_iw(flags, fs) + t_w(&d.f, k->label.p, k->label.n, fs), &on, &ring);
        int sunk = state == MOY_UI_PRESSED && moy_ui_depth()->quiet
                   && (kind == MOY_UI_K_BUTTON_PRIMARY || kind == MOY_UI_K_BUTTON_TONAL);
        int over = state == MOY_UI_HOVER && moy_ui_depth()->quiet;
        // under a finger, which covers most of it, a key shows more than under a pointer
        int felt = state == MOY_UI_PRESSED && !sunk && (light || (moy_ui_depth()->quiet && moy_ui_input() == MOY_UI_INPUT_TOUCH));
        if (on >= 0 && (sunk || over || felt || (state == MOY_UI_DISABLED && k->colors[0] != MOY_UI_FROM_STYLE))) {
            // a disabled key's plate is faded too, half way to the surface
            // under it, as its ink is the disabled ink; a sunk one an eighth to black,
            // one under a resting pointer or a finger a shade to its ink
            int r = bs.shape == BTN_SQUARE || bs.r < 0 ? 0 : bs.r;
            moy_shape_shadow_t sh;
            memset(&sh, 0, sizeof(sh));
            sh.r = bs.shape == BTN_CIRCLE ? (w < h ? w : h) / 2 : r;
            sh.col = sunk ? 0 : d.row->pal[moy_ui_pidx(d.cart, over || felt ? ink : moy_ui_token(d.look, MOY_UI_T_SURFACE))];
            sh.alpha = sunk ? 32 : over ? 18 : felt ? MOY_UI_FELT : 128;
            sh.stepped = moy_ui_depth()->stepped;
            moy_shape_hole_t none = {0, 0, 0, 0, 0};
            moy_shape_shadow(&d.t, x, y, w, h, &sh, &none);
            on = -1;
        }
    }
    int br = !shaped ? 0 : bs.shape == BTN_CIRCLE ? (w < h ? w : h) / 2 : bs.r;
    part_marks(s, b, flags, fs, phase & (MOY_UI_PHASE_FRAME | MOY_UI_PHASE_AGAIN), MOY_UI_ITEM_CELL, br,
               kind == MOY_UI_K_BUTTON_DANGER, &ink, &on);
    if (!(phase & MOY_UI_PHASE_CONTENT)) {
        return MOY_UI_OK;
    }
    use_part(&d, kind, state, fs);
    label_font(&d, &bs, k->label, w - 2 * metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_PAD) * fs, fs);
    int icon = k->icon, gl = k->glyph;
    if (bs.check > 0 && (flags & MOY_UI_F_ON) && !(flags & (MOY_UI_F_ICON | MOY_UI_F_GLYPH))
        && k->label.n) {
        // an ON button the theme checks: a check before its label
        static const uint8_t s_check[] = "check";
        icon = moy_ui_icon_slot(s_check, sizeof(s_check) - 1);
        gl = -1;
        flags |= icon >= 0 ? MOY_UI_F_ICON : 0;
    }
    int iw = button_iw(flags, fs);
    int pad = metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_PAD) * fs;
    uint8_t lb[T_CUT];
    // beside an icon, a label that keeps no character is dropped: the icon stands alone
    int ell = 0;
    moy_ui_span_t lt = {k->label.p, 0};
    if (!(flags & MOY_UI_F_ICON) || (icon < 0 && gl < 0 && k->pic == NULL)
        || moy_ui_cut_text(d.f.id, k->label.p, k->label.n, w - 2 * pad - iw, fs, &ell) > 0) {
        lt = t_cut(&d.f, k->label, w - 2 * pad - iw, fs, lb);
    }
    int ln = lt.n;
    int tx = x + button_off(b, iw, t_w(&d.f, lt.p, (size_t)ln, fs), fs);
    if (!(flags & MOY_UI_F_ICON) && (flags & MOY_UI_F_GLYPH) && gl >= 0) {
        glyph(&d, gl, tx, y, metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_GLYPH) * fs, h, ink, d.tfs);
    }
    if ((flags & MOY_UI_F_ICON) && k->pic != NULL && !ln) {
        int in = 3 * fs;
        *k->pic = (moy_ui_box_t){(int16_t)(x + in), (int16_t)(y + in), (int16_t)(w - 2 * in), (int16_t)(h - 2 * in)};
    } else if ((flags & MOY_UI_F_ICON) && (icon >= 0 || gl >= 0 || k->pic != NULL)) {
        int side = metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_ICON) * fs;
        if (!ln && !d.run && bs.font >= 0) {
            // an icon alone on a key whose kind names a face (a calculator's
            // ⌫ among its digits) stands as tall as that face's line
            tfont_t kf = role_font(d.cart, bs.font == 0 ? MOY_UI_FONT_KEY : MOY_UI_FONT_OP);
            int fl = kf.id != MOY_FONT_PETME128 ? kf.line * d.tfs : 0;
            side = fl > side && fl <= h ? fl : side;
        } else if (!ln && d.large) {    // alone on a large group's: the larger mask
            side = 24 * fs * 3 / 2 <= h ? 24 * fs : side;
        }
        // before its label, or after it where the button trails it (a menu button's chevron)
        int ix = !ln ? x + moy_ui_fdiv(w - side, 2)
                 : k->trail ? tx + t_w(&d.f, lt.p, (size_t)ln, fs) + iw - side : tx;
        moy_ui_box_t ib = {(int16_t)ix, (int16_t)(y + moy_ui_fdiv(h - side, 2)), (int16_t)side,
                           (int16_t)side};
        if (k->pic != NULL) {
            *k->pic = ib;
        } else {
            moy_ui_icon_in(s, icon, gl, ib, ink, fs);
        }
    }
    if (ln) {
        int lw = t_w(&d.f, lt.p, (size_t)ln, fs);
        int i0, i1;
        if (!iw && metric(MOY_UI_K_BUTTON, MOY_UI_M_BUTTON_ALIGN) == MOY_TEXT_CENTER
            && moy_text_ink(d.f.id, lt.p, (size_t)ln, fs, &i0, &i1)) {
            // a centred label centres by its ink, not its advance: a symbol
            // key's `(` or `;` sits on the key's middle
            tx += moy_ui_fdiv(lw - i0 - i1, 2);
        }
        int lx = k->trail ? tx : tx + iw;
        text_over(&d, lt.p, (size_t)ln, lx, y + moy_ui_fdiv(h - d.f.line * fs, 2), ink,
                  on, span_box(lx, lx + lw, b, ring));
    }
    return MOY_UI_OK;
}

// A bar item's icon side in a box `h` high: with a label, the label's 16 units
// at its scale; alone, the largest multiple of 16 the box's height holds.
static int bar_side(int labelled, int h, int fs) {
    return labelled ? 16 * fs : h >= 16 ? h / 16 * 16 : 16;
}

int moy_ui_bar_item_w(int slot, int glyph, moy_ui_span_t label, int h, int fs) {
    int icon = slot >= 0 || glyph >= 0;
    tfont_t f = role_font(0, MOY_UI_FONT_UI);
    int lw = label.n ? t_w(&f, label.p, label.n, fs) : 0;
    if (!icon) {
        return lw;
    }
    int side = bar_side(label.n > 0, h, fs), x0 = 0, x1 = side;
    moy_ui_icon_ink(slot, side, &x0, &x1);
    return x1 - x0 + (label.n ? 6 * (side / 16) + lw : 0);
}

// A stepper's gap between a chevron's ink and its value, at the scale.
#define STEP_GAP 12

static void step_icons(int *slot, int *glyph) {
    slot[0] = moy_ui_icon_slot((const uint8_t *)"back", 4);
    glyph[0] = moy_ui_icon_glyph((const uint8_t *)"back", 4);
    slot[1] = moy_ui_icon_slot((const uint8_t *)"forward", 7);
    glyph[1] = moy_ui_icon_glyph((const uint8_t *)"forward", 7);
}

int moy_ui_stepper_w(moy_ui_span_t value, int h, int fs) {
    int slot[2], glyph[2];
    step_icons(slot, glyph);
    tfont_t f = role_font(0, MOY_UI_FONT_UI);
    moy_ui_span_t none = {NULL, 0};
    return moy_ui_bar_item_w(slot[0], glyph[0], none, h, fs) +
           moy_ui_bar_item_w(slot[1], glyph[1], none, h, fs) +
           (value.n ? t_w(&f, value.p, value.n, fs) : 0) + 2 * STEP_GAP * fs;
}

int moy_ui_stepper(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t value, int flags, int can,
                   int ink, int fs) {
    int slot[2], glyph[2];
    step_icons(slot, glyph);
    moy_ui_span_t none = {NULL, 0};
    int aw[2] = {moy_ui_bar_item_w(slot[0], glyph[0], none, b.h, fs),
                 moy_ui_bar_item_w(slot[1], glyph[1], none, b.h, fs)};
    int side = bar_side(0, b.h, fs), u = side / 16, mi = -1;
    moy_ui_box_t pill = {(int16_t)(b.x - 5 * u), b.y, (int16_t)(b.w + 10 * u), b.h};
    if (flags & MOY_UI_F_FOCUS) {
        moy_ui_focus(s, pill, MOY_UI_ITEM_CELL, 5 * fs, MOY_UI_MARK_PILL, u, NULL, &mi);
    }
    for (int i = 0; i < 2; i++) {
        moy_ui_button_t bt = {none, (int16_t)glyph[i], (int16_t)fs,
                              {MOY_UI_FROM_STYLE, (int16_t)(mi >= 0 ? mi : MOY_UI_FROM_STYLE),
                               MOY_UI_FROM_STYLE}, -1, (int16_t)slot[i], 0, NULL};
        moy_ui_box_t ab = {(int16_t)(i ? b.x + b.w - aw[1] : b.x), b.y, (int16_t)aw[i], b.h};
        moy_ui_bar_item(s, ab, MOY_UI_F_ICON | ((can >> i) & 1 ? 0 : MOY_UI_F_DISABLED), &bt);
    }
    moy_ui_box_t vb = {(int16_t)(b.x + aw[0]), b.y, (int16_t)(b.w - aw[0] - aw[1]), b.h};
    if (vb.w > 0 && value.n) {
        moy_ui_label(s, vb, value, mi >= 0 ? mi : ink, MOY_TEXT_CENTER);
    }
    if (flags & MOY_UI_F_FOCUS) {
        moy_ui_focus(s, pill, MOY_UI_ITEM_CELL, 5 * fs, MOY_UI_MARK_PILL | MOY_UI_MARK_AFTER, u,
                     NULL, &mi);
    }
    return MOY_UI_OK;
}

// A bar item's ON mark: its plate BAR_MARK_X units out from the content along x and
// BAR_MARK_Y half units across, BAR_MARK_H pixels high at most.
#define BAR_MARK_X 3
#define BAR_MARK_Y 3
#define BAR_MARK_H 26

int moy_ui_bar_item(const moy_ui_sink_t *s, moy_ui_box_t b, int flags, const moy_ui_button_t *k) {
    draw_t d;
    open_draw(s, &d);
    int fs = k->fs;
    int ink = k->colors[1] != MOY_UI_FROM_STYLE ? k->colors[1]
                                                : moy_ui_token(d.look, MOY_UI_T_CHROME_INK);
    if (flags & MOY_UI_F_DISABLED) {
        ink = moy_ui_token(d.look, MOY_UI_T_CHROME_INK_DIM);
    }
    int icon = (flags & MOY_UI_F_ICON) && (k->icon >= 0 || k->glyph >= 0);
    int labelled = icon && k->label.n;
    int side = bar_side(labelled || s->large, b.h, fs), u = icon ? side / 16 : fs;
    int x0 = 0, x1 = side;
    if (icon) {
        moy_ui_icon_ink(k->icon, side, &x0, &x1);
    }
    int iw = icon ? x1 - x0 : 0, gap = labelled ? 6 * u : 0;
    // the label cut at the box's end with an ellipsis; beside an icon, none where not a
    // character of it fits
    int ell = 0, room = b.w - iw - gap;
    size_t ln = k->label.n && (!icon || labelled) && room > 0
                    && (!icon || moy_ui_cut_text(d.f.id, k->label.p, k->label.n, room, fs, &ell) > 0)
                    ? moy_ui_fit(d.f.id, k->label, room, fs, &ell)
                    : 0;
    if (icon && !ln) {
        ell = 0;
    }
    int lw = ln || ell ? t_w(&d.f, k->label.p, ln, fs) + (ell ? t_w(&d.f, moy_ui_dots(ell).p, 3, fs) : 0) : 0;
    if (icon && lw > room) {
        ln = 0, ell = 0, lw = 0;
    }
    int cw = icon ? iw + (lw ? gap + lw : 0) : lw;
    // a large group's in the middle of its box, a finger's wide
    int cx = (icon && !lw) || s->large ? b.x + moy_ui_fdiv(b.w - cw, 2) : b.x;
    int iy = b.y + moy_ui_fdiv(b.h - side, 2);
    int mi = -1;
    if (flags & MOY_UI_F_ON) {
        moy_ui_box_t m = {(int16_t)(cx - BAR_MARK_X * u), (int16_t)(iy - BAR_MARK_Y * u / 2),
                          (int16_t)(cw + 2 * BAR_MARK_X * u), (int16_t)(side + BAR_MARK_Y * u)};
        if (m.h > BAR_MARK_H * fs) {    // in a tall row a plate round the icon, not a column
            m.y = (int16_t)(m.y + (m.h - BAR_MARK_H * fs) / 2);
            m.h = (int16_t)(BAR_MARK_H * fs);
        }
        moy_ui_current(s, m, MOY_UI_ITEM_CELL, 5 * fs, 0, fs, &mi);
        ink = mi >= 0 ? mi : ink;
    }
    moy_ui_box_t pill = {(int16_t)(cx - 5 * u), b.y, (int16_t)(cw + 10 * u), b.h};
    if (flags & MOY_UI_F_FOCUS) {
        moy_ui_focus(s, pill, MOY_UI_ITEM_CELL, 5 * fs, MOY_UI_MARK_PILL, u, NULL, &mi);
    }
    if (icon) {
        int ix = k->trail && lw ? cx + lw + gap : cx;
        moy_ui_box_t ib = {(int16_t)(ix - x0), (int16_t)iy, (int16_t)side, (int16_t)side};
        moy_ui_icon_in(s, k->icon, k->glyph, ib, ink, fs);
    }
    if (lw) {
        int tx = icon && !k->trail ? cx + iw + gap : cx, ty = b.y + moy_ui_fdiv(b.h - d.f.line * fs, 2);
        text(&d, k->label.p, ln, tx, ty, ink);
        if (ell) {
            text(&d, moy_ui_dots(ell).p, 3, tx + t_w(&d.f, k->label.p, ln, fs), ty, ink);
        }
    }
    if (flags & MOY_UI_F_FOCUS) {
        moy_ui_focus(s, pill, MOY_UI_ITEM_CELL, 5 * fs, MOY_UI_MARK_PILL | MOY_UI_MARK_AFTER, u,
                     NULL, &mi);
    }
    return MOY_UI_OK;
}

int moy_ui_chip(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, int flags, int interact,
                const moy_ui_button_t *k, int phase) {
    draw_t d;
    open_draw(s, &d);
    int fs = k->fs, x = b.x, y = b.y, w = b.w, h = b.h;
    int16_t c[3];
    int state = moy_ui_state_of(mark_flags(flags), interact);
    colours(&d, kind, state, k->colors, c);
    int bg = c[0], ink = c[1], edge = c[2], on = -1;
    if ((phase & MOY_UI_PHASE_FRAME) && !surface(&d, b, kind, state, bg, edge)) {
        if (bg >= 0) {
            fill(&d, x, y, w, h, bg);
        }
        int n = metric(MOY_UI_K_CHIP, MOY_UI_M_CHIP_EDGE);
        if (n > 0 && edge >= 0) {
            rings(&d, x, y, w, h, edge, n);
        }
    }
    part_marks(s, b, flags, fs, phase & MOY_UI_PHASE_FRAME, MOY_UI_ITEM_CELL, 0, 0, &ink, &on);
    if (!(phase & MOY_UI_PHASE_CONTENT)) {
        return MOY_UI_OK;
    }
    use_part(&d, kind, state, fs);
    if (flags & MOY_UI_F_GLYPH) {
        // The glyph REPLACES the label.
        if (k->glyph >= 0) {
            glyph(&d, k->glyph, x, y, w, h, ink, d.tfs);
        }
        return MOY_UI_OK;
    }
    uint8_t lb[T_CUT];
    moy_ui_span_t lt = t_cut(&d.f, k->label, w - metric(MOY_UI_K_CHIP, MOY_UI_M_CHIP_CLIP), fs, lb);
    int ln = lt.n;
    int lw = t_w(&d.f, lt.p, (size_t)ln, fs);
    int minx = metric(MOY_UI_K_CHIP, MOY_UI_M_CHIP_MIN_X);
    int align = metric(MOY_UI_K_CHIP, MOY_UI_M_CHIP_ALIGN);
    int ox;
    if (align == MOY_TEXT_CENTER) {
        ox = moy_ui_fdiv(w - lw, 2);
    } else if (align == MOY_TEXT_RIGHT) {
        ox = w - minx - lw;
    } else {
        ox = minx;
    }
    if (ox < minx) {
        ox = minx;
    }
    int oy = moy_ui_fdiv(h - d.f.line * fs, 2);
    int miny = metric(MOY_UI_K_CHIP, MOY_UI_M_CHIP_MIN_Y);
    if (oy < miny) {
        oy = miny;
    }
    text(&d, lt.p, (size_t)ln, x + ox, y + oy, ink);
    return MOY_UI_OK;
}

// -- tabs and status ------------------------------------------------------------------

// The tab chips laid left to right (draw-what-fits; every tab collapses to
// its icon when the labelled row would not fit). `labels` are NUL-separated.
// A labelled chip is its pad, icon, pad, label and pad: the label ends a pad
// inside the chip, as the icon starts one.
int moy_ui_tab_rects(moy_ui_box_t r, const uint8_t *labels, size_t len, int count, int fs,
                     int gap, moy_ui_box_t *out, int *labels_on) {
    int pad = metric(MOY_UI_K_TAB, MOY_UI_M_TAB_PAD) * fs;
    int icon_w = metric(MOY_UI_K_TAB, MOY_UI_M_TAB_ICON) * fs;
    tfont_t f = role_font(moy_ui_cart_ui(), MOY_UI_FONT_UI);
    if (gap == MOY_UI_DEFAULT) {
        gap = metric(MOY_UI_K_TAB, MOY_UI_M_TAB_GAP) * fs;
    }
    int total = 0;
    size_t at = 0;
    for (int i = 0; i < count && at <= len; i++) {
        size_t e = at;
        while (e < len && labels[e] != 0) {
            e++;
        }
        int n = (int)(e - at);
        total += (n ? pad + icon_w + pad + t_w(&f, labels + at, (size_t)n, fs) + pad
                    : icon_w + 2 * pad) + gap;
        at = e + 1;
    }
    int on = !(total - gap > r.w);
    *labels_on = on;
    int x = r.x, placed = 0;
    at = 0;
    for (int i = 0; i < count && at <= len; i++) {
        size_t e = at;
        while (e < len && labels[e] != 0) {
            e++;
        }
        int n = (int)(e - at);
        int cw = (on && n) ? pad + icon_w + pad + t_w(&f, labels + at, (size_t)n, fs) + pad
                           : icon_w + 2 * pad;
        if (x + cw > r.x + r.w) {
            break;
        }
        out[placed++] = (moy_ui_box_t){(int16_t)x, r.y, (int16_t)cw, r.h};
        x += cw + gap;
        at = e + 1;
    }
    return placed;
}

// One tab chip: its field (the ON look when `active`), the icon slot the
// caller fills between the phases, its label when `labels_on`.
int moy_ui_tab(const moy_ui_sink_t *s, moy_ui_box_t r, int active, int labels_on,
               moy_ui_span_t label, int ink, int fs, int phase) {
    draw_t d;
    open_draw(s, &d);
    int16_t c[3];
    int state = MOY_UI_REST;                     // the current mark, not the ON look
    moy_ui_colors(d.look, MOY_UI_K_TAB, state, c);
    int quiet = moy_ui_depth()->quiet;
    int ink_i = ink != MOY_UI_FROM_STYLE ? ink : !quiet ? c[1]
                : moy_ui_token(d.look, active ? MOY_UI_T_CHROME_INK : MOY_UI_T_CHROME_INK_DIM);
    if ((phase & MOY_UI_PHASE_FRAME) && !surface(&d, r, MOY_UI_K_TAB, state, c[0], c[2])
        && c[0] >= 0) {
        fill(&d, r.x, r.y, r.w, r.h, c[0]);
    }
    if (active) {
        // the current tab's mark is a pill, as the home's and the bar's tabs
        // wear it (their plate's radius, 5 at the scale)
        int mi = -1, how = (phase & MOY_UI_PHASE_FRAME) ? 0 : MOY_UI_MARK_INK;
        moy_ui_box_t m = r;
        int rad = 5 * fs;
        if (quiet && moy_ui_depth()->key_r > 1) {   // clear of the bar's two edges
            m.y = (int16_t)(m.y + 2 * fs);
            m.h = (int16_t)(m.h - 4 * fs);
            rad = m.h / 3 < 8 * fs ? m.h / 3 : 8 * fs;
        }
        moy_ui_current_in(s, m, MOY_UI_ITEM_CELL, rad,
                          how | (s->shown ? 0 : MOY_UI_MARK_BACK),
                          fs, &mi, 0);
        ink_i = mi >= 0 ? mi : ink_i;
    }
    if ((phase & MOY_UI_PHASE_CONTENT) && labels_on) {
        use_part(&d, MOY_UI_K_TAB, state, fs);
        int pad = metric(MOY_UI_K_TAB, MOY_UI_M_TAB_PAD) * fs;
        int box = metric(MOY_UI_K_TAB, MOY_UI_M_TAB_ICON) * fs;
        text(&d, label.p, label.n, r.x + pad + box + pad,
             r.y + moy_ui_fdiv(r.h - d.f.line * fs, 2), ink_i);
    }
    return MOY_UI_OK;
}

int moy_ui_status(const moy_ui_sink_t *s, moy_ui_box_t b, const uint8_t *items, size_t len,
                  int count, int fs) {
    draw_t d;
    open_draw(s, &d);
    int16_t c[3];
    moy_ui_colors(d.look, MOY_UI_K_STATUS, MOY_UI_REST, c);
    fill(&d, b.x, b.y, b.w, b.h, c[0]);
    int rule = metric(MOY_UI_K_STATUS, MOY_UI_M_STATUS_RULE);
    if (c[2] >= 0 && rule > 0) {
        fill(&d, b.x, b.y, b.w, rule * fs, c[2]);
    }
    int tx = b.x + metric(MOY_UI_K_STATUS, MOY_UI_M_STATUS_PAD) * fs;
    int ty = b.y + moy_ui_fdiv(b.h - d.f.line * fs
                                   + metric(MOY_UI_K_STATUS, MOY_UI_M_STATUS_DY) * fs,
                               2);
    int gap = metric(MOY_UI_K_STATUS, MOY_UI_M_STATUS_GAP);
    size_t at = 0;
    for (int i = 0; i < count && at <= len; i++) {
        size_t e = at;
        while (e < len && items[e] != 0) {
            e++;
        }
        int n = (int)(e - at);
        int iw = t_w(&d.f, items + at, (size_t)n, fs);
        if (tx + iw > b.x + b.w) {
            break;
        }
        text(&d, items + at, (size_t)n, tx, ty, c[1]);
        tx += iw + gap * d.f.w * fs;
        at = e + 1;
    }
    return MOY_UI_OK;
}

// -- the game-canvas family -------------------------------------------------------------

int moy_ui_game_btn(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t label, int fill_c,
                    int fs) {
    draw_t d;
    open_game(s, &d);
    fill(&d, b.x, b.y, b.w, b.h, fill_c);
    rectb(&d, b.x, b.y, b.w, b.h, metric(MOY_UI_K_GAME_BTN, MOY_UI_M_GAME_BTN_RING));
    int pad = metric(MOY_UI_K_GAME_BTN, MOY_UI_M_GAME_BTN_PAD);
    int ink = metric(MOY_UI_K_GAME_BTN, MOY_UI_M_GAME_BTN_INK);
    // The frozen quirk (style.json's quirks): at scale 1 the label centres
    // with one line unscaled; above it, at the scale.
    if (fs <= 1) {
        text(&d, label.p, label.n, b.x + pad, b.y + moy_ui_fdiv(b.h - d.f.line, 2), ink);
    } else {
        text(&d, label.p, label.n, b.x + pad * fs, b.y + moy_ui_fdiv(b.h - d.f.line * fs, 2),
             ink);
    }
    return MOY_UI_OK;
}

int moy_ui_game_icon_btn(const moy_ui_sink_t *s, moy_ui_box_t b, int g, moy_ui_span_t label,
                         int fill_c, int fs, int phase) {
    draw_t d;
    open_game(s, &d);
    int ink = metric(MOY_UI_K_GAME_ICON_BTN, MOY_UI_M_GAME_ICON_BTN_INK);
    if (phase & MOY_UI_PHASE_FRAME) {
        fill(&d, b.x, b.y, b.w, b.h, fill_c);
        rectb(&d, b.x, b.y, b.w, b.h,
              metric(MOY_UI_K_GAME_ICON_BTN, MOY_UI_M_GAME_ICON_BTN_RING));
    }
    if (!(phase & MOY_UI_PHASE_CONTENT)) {
        return MOY_UI_OK;
    }
    if (g >= 0) {
        glyph(&d, g, b.x + metric(MOY_UI_K_GAME_ICON_BTN, MOY_UI_M_GAME_ICON_BTN_PAD) * fs,
              b.y, metric(MOY_UI_K_GAME_ICON_BTN, MOY_UI_M_GAME_ICON_BTN_GLYPH) * fs, b.h, ink,
              d.tfs);
    }
    if (label.n) {
        text(&d, label.p, label.n,
             b.x + metric(MOY_UI_K_GAME_ICON_BTN, MOY_UI_M_GAME_ICON_BTN_LABEL) * fs,
             b.y + moy_ui_fdiv(b.h - d.f.line * fs, 2), ink);
    }
    return MOY_UI_OK;
}

int moy_ui_mini_btn(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t label, int fill_c,
                    int lx, int ly) {
    draw_t d;
    open_draw(s, &d);
    fill(&d, b.x, b.y, b.w, b.h, fill_c);
    text(&d, label.p, label.n, lx + metric(MOY_UI_K_MINI_BTN, MOY_UI_M_MINI_BTN_PAD_X),
         ly + metric(MOY_UI_K_MINI_BTN, MOY_UI_M_MINI_BTN_PAD_Y),
         metric(MOY_UI_K_MINI_BTN, MOY_UI_M_MINI_BTN_INK));
    return MOY_UI_OK;
}

// -- frames -----------------------------------------------------------------------------

// The ink that reads on what a surface of `part` in `state` fills with: the
// part's own `ink`, unless the surface fills solid with a role other than
// `field_role`, whose ink is then that role's in theme.pairs.
static int surface_ink(int look, const moy_ui_shape_t *sh, int part, int state, int field_role,
                       int ink) {
    const moy_ui_surface_t *sf = moy_ui_shape_surface(sh, part, state);
    if (sf == NULL || sf->fill != MOY_UI_FILL_SOLID || sf->a >= 0
        || sf->a == MOY_UI_TERM_STYLE) {
        return ink;
    }
    int role = -1 - sf->a;
    if (role == field_role) {
        return ink;
    }
    for (int i = 0; i < MOY_THEME_PAIRS; i++) {
        if (moy_theme_pairs[i][0] == role) {
            return moy_ui_token(look, moy_theme_pairs[i][1]);
        }
    }
    return ink;
}

int moy_ui_toolbar(const moy_ui_sink_t *s, moy_ui_box_t b, int *ink) {
    draw_t d;
    open_draw(s, &d);
    int16_t c[3];
    moy_ui_colors(d.look, MOY_UI_K_TOOLBAR, MOY_UI_REST, c);
    *ink = c[1];
    if (!surface(&d, b, MOY_UI_K_TOOLBAR, MOY_UI_REST, c[0], c[2])) {
        fill(&d, b.x, b.y, b.w, b.h, c[0]);
    } else if (moy_theme_sheet_cell(MOY_UI_K_TOOLBAR, MOY_UI_REST, 0) < 0) {
        *ink = surface_ink(d.look, d.sh, MOY_UI_K_TOOLBAR, MOY_UI_REST, MOY_UI_T_TITLE, c[1]);
    }
    return MOY_UI_OK;
}

int moy_ui_dialog(const moy_ui_sink_t *s, moy_ui_box_t b, int ring, int fill_c) {
    draw_t d;
    open_draw(s, &d);
    fill(&d, b.x, b.y, b.w, b.h,
         fill_c == MOY_UI_FROM_STYLE ? metric(MOY_UI_K_DIALOG, MOY_UI_M_DIALOG_FILL) : fill_c);
    int c = ring == MOY_UI_FROM_STYLE ? metric(MOY_UI_K_DIALOG, MOY_UI_M_DIALOG_RING) : ring;
    int n = metric(MOY_UI_K_DIALOG, MOY_UI_M_DIALOG_EDGE);
    if (n > 0) {
        rings(&d, b.x, b.y, b.w, b.h, c, n);
    }
    return MOY_UI_OK;
}

int moy_ui_text_field(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t,
                      moy_ui_span_t hint, const int16_t colors[5], int fs) {
    draw_t d;
    open_game(s, &d);
    int16_t c[5];
    static const int slot[5] = {MOY_UI_M_TEXT_FIELD_FIELD, MOY_UI_M_TEXT_FIELD_RING,
                                MOY_UI_M_TEXT_FIELD_INK, MOY_UI_M_TEXT_FIELD_HINT,
                                MOY_UI_M_TEXT_FIELD_CARET};
    for (int i = 0; i < 5; i++) {
        c[i] = colors != NULL ? colors[i] : (int16_t)metric(MOY_UI_K_TEXT_FIELD, slot[i]);
    }
    int px = metric(MOY_UI_K_TEXT_FIELD, MOY_UI_M_TEXT_FIELD_PAD_X) * fs;
    int py = metric(MOY_UI_K_TEXT_FIELD, MOY_UI_M_TEXT_FIELD_PAD_Y) * fs;
    if (c[0] >= 0) {
        fill(&d, b.x, b.y, b.w, b.h, c[0]);
    }
    if (c[1] >= 0) {
        rectb(&d, b.x, b.y, b.w, b.h, c[1]);
    }
    if (t.n) {
        text(&d, t.p, t.n, b.x + px, b.y + py, c[2]);
    } else if (hint.n) {
        text(&d, hint.p, hint.n, b.x + px, b.y + py, c[3]);
    }
    if (c[4] >= 0) {
        fill(&d, b.x + px + t_w(&d.f, t.p, t.n, fs), b.y + py,
             metric(MOY_UI_K_TEXT_FIELD, MOY_UI_M_TEXT_FIELD_CARET_W) * fs,
             metric(MOY_UI_K_TEXT_FIELD, MOY_UI_M_TEXT_FIELD_CARET_H) * fs, c[4]);
    }
    return MOY_UI_OK;
}

moy_ui_box_t moy_ui_inset(moy_ui_box_t r, int dx, int dy) {
    int w = r.w - 2 * dx, h = r.h - 2 * dy;
    return (moy_ui_box_t){(int16_t)(r.x + dx), (int16_t)(r.y + dy), (int16_t)(w > 0 ? w : 0),
                          (int16_t)(h > 0 ? h : 0)};
}

int moy_ui_panel(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t title, int fs,
                 moy_ui_box_t *content) {
    draw_t d;
    open_draw(s, &d);
    int16_t c[3];
    moy_ui_colors(d.look, MOY_UI_K_PANEL, MOY_UI_REST, c);
    if (!surface(&d, b, MOY_UI_K_PANEL, MOY_UI_REST, c[0], c[2])) {
        fill(&d, b.x, b.y, b.w, b.h, c[0]);
        int n = metric(MOY_UI_K_PANEL, MOY_UI_M_PANEL_EDGE) * fs;
        for (int i = 0; i < n; i++) {       // the border grows OUTWARD with fs
            rectb(&d, b.x - i, b.y - i, b.w + 2 * i, b.h + 2 * i, c[2]);
        }
    }
    int in = metric(MOY_UI_K_PANEL, MOY_UI_M_PANEL_INSET);
    moy_ui_box_t ct = moy_ui_inset(b, in, in);
    if (title.n) {
        int sh = metric(MOY_UI_K_PANEL, MOY_UI_M_PANEL_STRIP) * fs;
        if (sh > ct.h) {
            sh = ct.h;
        }
        if (sh < 0) {
            sh = 0;
        }
        moy_ui_box_t strip = {ct.x, ct.y, ct.w, (int16_t)sh};
        ct = (moy_ui_box_t){ct.x, (int16_t)(ct.y + sh), ct.w, (int16_t)(ct.h - sh)};
        int16_t tc[3];
        moy_ui_colors(d.look, MOY_UI_K_PANEL_TITLE, MOY_UI_REST, tc);
        if (!surface(&d, strip, MOY_UI_K_PANEL_TITLE, MOY_UI_REST, tc[0], tc[2])) {
            fill(&d, strip.x, strip.y, strip.w, strip.h, tc[0]);
        }
        use_part(&d, MOY_UI_K_PANEL_TITLE, MOY_UI_REST, fs);
        use_font(&d, MOY_UI_FONT_TITLE);
        text(&d, title.p, title.n, strip.x + metric(MOY_UI_K_PANEL, MOY_UI_M_PANEL_PAD) * fs,
             strip.y + moy_ui_fdiv(strip.h - d.f.line * fs, 2), tc[1]);
    }
    if (content != NULL) {
        *content = ct;
    }
    return MOY_UI_OK;
}

// A chrome part's own field and edge, what a surface that leaves out its
// fill or names a bare border paints: the colours its caller draws without
// a surface (the bar's window chip, the desk's icon tile and label pill).
// The frame's parts pass their own (moy_ui_frame); here they paint nothing.
static void part_colors(int look, int part, int state, int16_t c[3]) {
    int field = -1, edge = -1;
    if (part == MOY_THEME_P_BAR_ITEM) {
        field = state == MOY_UI_ON ? MOY_UI_T_ACCENT : MOY_UI_T_PANEL;
        edge = state == MOY_UI_DISABLED ? MOY_UI_T_DIM : MOY_UI_T_CHROME_INK;
    } else if (part == MOY_THEME_P_DESK_ICON) {
        field = MOY_UI_T_PANEL;
        edge = MOY_UI_T_EDGE;
    } else if (part == MOY_THEME_P_DESK) {
        field = MOY_UI_T_BAR;
        edge = MOY_UI_T_BAR_EDGE;
    }
    c[0] = (int16_t)(field < 0 ? -1 : moy_ui_token(look, field));
    c[2] = (int16_t)(edge < 0 ? -1 : moy_ui_token(look, edge));
}

int moy_ui_paint(const moy_ui_sink_t *s, moy_ui_box_t b, int part, int state, int *painted) {
    if (part < 0 || part >= MOY_THEME_PARTS || state < 0 || state >= MOY_THEME_STATES) {
        return MOY_UI_BAD;
    }
    draw_t d;
    open_draw(s, &d);
    int16_t c[3] = {-1, -1, -1};
    if (part < MOY_UI_KINDS) {
        moy_ui_colors(d.look, part, state < MOY_UI_STATES ? state : MOY_UI_REST, c);
    } else {
        part_colors(d.look, part, state, c);
    }
    *painted = surface(&d, b, part, state, c[0], c[2]);
    return MOY_UI_OK;
}

// -- window frames ------------------------------------------------------------------------
//
// Classic is D1's frame (docs/theme_and_shell_2026-11.md §1.1): a one-pixel ring and
// the strip's bottom line in shade_dark, a hard black shadow, the strip with
// the app's identity stripe at its left. The other styles draw in the same
// footprint (moy_ui.h). What lies on the strip -- the back chevron, the icon,
// the title and the buttons -- is the window manager's strip page
// (runtime/wm/wm_strip_ui.py), the same on every style.

#define FRAME_BLACK 0               // MOY64 black: classic's shadow

// The identity stripe's colours, the PICO-8 accents: a title picks one by a
// hash of its bytes, so a window keeps its colour across frames and boots.
static const uint8_t k_stripe[6] = {12, 11, 9, 14, 10, 8};

static int stripe_of(moy_ui_span_t t) {
    uint32_t h = 2166136261u;
    for (uint16_t i = 0; i < t.n; i++) {
        h = (h ^ t.p[i]) * 16777619u;
    }
    return k_stripe[h % 6u];
}

// A style's own surface for a part, painted unless the theme names one.
static void own_surface(draw_t *d, moy_ui_box_t b, int part, int state,
                        const moy_ui_surface_t *own) {
    if (!surface(d, b, part, state, -1, -1)) {
        d->row->st[MOY_ST_N_FILL] += moy_ui_paint_surface(&d->t, d->row->pal, d->cart,
                                                          d->look, b, own, -1, -1, 0);
    }
}

static moy_ui_surface_t surf_of(int edge, int fill, int a, int b, int border) {
    moy_ui_surface_t sf = {(uint8_t)edge, (uint8_t)fill, (uint8_t)(border >= 0),
                           (int8_t)MOY_UI_TERM_TOKEN(a), (int8_t)MOY_UI_TERM_TOKEN(b),
                           (int8_t)(border >= 0 ? MOY_UI_TERM_TOKEN(border) : 0)};
    return sf;
}

int moy_ui_frame(const moy_ui_sink_t *s, moy_ui_box_t w, int th, moy_ui_span_t title, int active,
                 int btns, int fs) {
    draw_t d;
    open_draw(s, &d);
    int style = moy_ui_depth()->frames ? MOY_THEME_FRAME_FLAT
                : d.sh != NULL && d.sh->frame[0] ? d.sh->frame[0] - 1
                                                 : MOY_THEME_FRAME_CLASSIC;
    int st = active ? MOY_THEME_S_ACTIVE : MOY_THEME_S_INACTIVE;
    int look = d.look;
    int edge = style == MOY_THEME_FRAME_CLASSIC
                   ? moy_ui_token(look, MOY_UI_T_SHADE_DARK)
                   : moy_ui_token(look, active ? MOY_UI_T_CHROME_INK : MOY_UI_T_DIM);
    int t_bg = active ? MOY_UI_T_TITLE_ACTIVE : MOY_UI_T_TITLE_INACTIVE;
    int bg = moy_ui_token(look, t_bg);
    int dark = style == MOY_THEME_FRAME_CLASSIC ? FRAME_BLACK
                                                  : moy_ui_token(look, MOY_UI_T_SHADE_DARK);
    moy_ui_box_t strip = {(int16_t)(w.x + 1), (int16_t)(w.y + 1), (int16_t)(w.w - 2), (int16_t)th};
    int depth = moy_ui_depth()->frames;
    if (!depth) {
        fill(&d, w.x + 3, w.y + w.h, w.w, 3, dark);
        fill(&d, w.x + w.w, w.y + 3, 3, w.h, dark);
    }
    // The window's 9-slice is the frame above the content: the ring's top
    // row and the strip, in place of the style's, its slot 0 leaving what is
    // under the window; the ring's sides and foot and the shadow stay the
    // style's.
    int top = moy_theme_sheet_cell(MOY_THEME_P_WINDOW, st, 0);
    if (depth) {
        // the theme's depth: a rounded frame, its shadow and fringe the desk's
        moy_ui_depth_frame(s, w, th, active, (btns & MOY_UI_FRAME_MATTE) != 0,
                           (btns & MOY_UI_FRAME_WASH) != 0);
    } else if (top >= 0) {
        int y0 = w.y + th + 1, sides = w.h - th - 2;
        int lc = style == MOY_THEME_FRAME_WIN9X ? moy_ui_token(look, MOY_UI_T_SHADE_HI) : edge;
        int rc = style == MOY_THEME_FRAME_WIN9X ? dark : edge;
        if (sides > 0) {
            fill(&d, w.x, y0, 1, sides, lc);
            fill(&d, w.x + w.w - 1, y0, 1, sides, rc);
        }
        fill(&d, w.x, w.y + w.h - 1, w.w, 1, rc);
        moy_ui_box_t head = {w.x, w.y, w.w, (int16_t)(th + 1)};
        sprite(&d, head, top, fs);
    } else if (style == MOY_THEME_FRAME_WIN9X) {
        int hi = moy_ui_token(look, MOY_UI_T_SHADE_HI);
        int panel = moy_ui_token(look, MOY_UI_T_PANEL);
        fill(&d, w.x, w.y, w.w - 1, 1, hi);
        fill(&d, w.x, w.y, 1, w.h - 1, hi);
        fill(&d, w.x, w.y + w.h - 1, w.w, 1, dark);
        fill(&d, w.x + w.w - 1, w.y, 1, w.h, dark);
        fill(&d, strip.x, strip.y, strip.w, strip.h, panel);
        moy_ui_box_t bar = {(int16_t)(w.x + 2), (int16_t)(w.y + 2), (int16_t)(w.w - 4),
                            (int16_t)(th - 2)};
        if (!surface(&d, bar, MOY_THEME_P_WINDOW_TITLE, st, bg, -1)) {
            fill(&d, bar.x, bar.y, bar.w, bar.h, bg);
        }
    } else {
        rectb(&d, w.x, w.y, w.w, w.h, edge);
        if (style == MOY_THEME_FRAME_TAB) {
            // the tab: the whole strip, raised
            moy_ui_surface_t own = surf_of(MOY_UI_EDGE_RAISED, MOY_UI_FILL_SOLID, t_bg, t_bg, -1);
            own_surface(&d, strip, MOY_THEME_P_WINDOW_TITLE, st, &own);
        } else if (!surface(&d, strip, MOY_THEME_P_WINDOW_TITLE, st, bg, edge)) {
            fill(&d, strip.x, strip.y, strip.w, strip.h, bg);
        }
        if (style != MOY_THEME_FRAME_FLAT) {
            fill(&d, strip.x, w.y + th, strip.w, 1, edge);
        }
        if (style == MOY_THEME_FRAME_CLASSIC) {
            fill(&d, strip.x, strip.y, 3 * fs, th - 1, stripe_of(title));
        }
    }
    return MOY_UI_OK;
}

// A one-pixel row, left out where the clip leaves it out: a clock cell's
// repaint is the band under a clip that stops above its bottom line.
static void line_row(draw_t *d, int x, int y, int w, int ci) {
    int row = y - d->t.cam_y;
    if (row >= d->t.cy0 && row < d->t.cy1) {
        fill(d, x, y, w, 1, ci);
    }
}

int moy_ui_frame_band(const moy_ui_sink_t *s, moy_ui_box_t b, int light, int side) {
    draw_t d;
    open_draw(s, &d);
    int look = d.look;
    int bg = moy_ui_token(look, light ? MOY_UI_T_SURFACE : MOY_UI_T_BAR);
    int line = moy_ui_token(look, light ? MOY_UI_T_BORDER : MOY_UI_T_BAR_EDGE);
    if (surface(&d, b, MOY_THEME_P_BAR, MOY_UI_REST, bg, line)) {
        return MOY_UI_OK;
    }
    const moy_ui_shape_t *sh = d.sh;
    int style = sh != NULL && sh->frame[0] ? sh->frame[0] - 1 : MOY_THEME_FRAME_CLASSIC;
    fill(&d, b.x, b.y, b.w, b.h, bg);
    int across = side == MOY_UI_BAND_LEFT || side == MOY_UI_BAND_RIGHT;
    if (style == MOY_THEME_FRAME_WIN9X) {
        int hi = moy_ui_token(look, MOY_UI_T_SHADE_HI);
        int dark = moy_ui_token(look, MOY_UI_T_SHADE_DARK);
        if (across) {
            fill(&d, b.x, b.y, 1, b.h, hi);
            fill(&d, b.x + b.w - 1, b.y, 1, b.h, dark);
        } else {
            line_row(&d, b.x, b.y, b.w, hi);
            line_row(&d, b.x, b.y + b.h - 1, b.w, dark);
        }
    } else if (side == MOY_UI_BAND_TOP) {
        line_row(&d, b.x, b.y, b.w, line);
    } else if (side == MOY_UI_BAND_LEFT) {
        fill(&d, b.x, b.y, 1, b.h, line);
    } else if (side == MOY_UI_BAND_RIGHT) {
        fill(&d, b.x + b.w - 1, b.y, 1, b.h, line);
    } else {
        line_row(&d, b.x, b.y + b.h - 1, b.w, line);
    }
    return MOY_UI_OK;
}

// -- rect algebra (pure: every rect is x, y, w, h) -------------------------------------

void moy_ui_inset32(const int32_t r[4], int32_t dx, int32_t dy, int32_t out[4]) {
    int32_t w = r[2] - 2 * dx, h = r[3] - 2 * dy;
    out[0] = r[0] + dx;
    out[1] = r[1] + dy;
    out[2] = w > 0 ? w : 0;
    out[3] = h > 0 ? h : 0;
}

void moy_ui_cut(const int32_t r[4], int side, int32_t n, int32_t band[4], int32_t rest[4]) {
    int32_t x = r[0], y = r[1], w = r[2], h = r[3];
    int32_t lim = side < 2 ? h : w;
    if (n > lim) {
        n = lim;
    }
    if (n < 0) {
        n = 0;
    }
    int32_t b[4], o[4];
    switch (side) {
        case MOY_UI_CUT_TOP:
            b[0] = x; b[1] = y; b[2] = w; b[3] = n;
            o[0] = x; o[1] = y + n; o[2] = w; o[3] = h - n;
            break;
        case MOY_UI_CUT_BOTTOM:
            b[0] = x; b[1] = y + h - n; b[2] = w; b[3] = n;
            o[0] = x; o[1] = y; o[2] = w; o[3] = h - n;
            break;
        case MOY_UI_CUT_LEFT:
            b[0] = x; b[1] = y; b[2] = n; b[3] = h;
            o[0] = x + n; o[1] = y; o[2] = w - n; o[3] = h;
            break;
        default:
            b[0] = x + w - n; b[1] = y; b[2] = n; b[3] = h;
            o[0] = x; o[1] = y; o[2] = w - n; o[3] = h;
            break;
    }
    memcpy(band, b, sizeof(b));
    memcpy(rest, o, sizeof(o));
}

int moy_ui_split(const int32_t r[4], int n, int32_t gap, int horizontal, int32_t (*out)[4],
                 int cap) {
    if (n <= 1) {
        if (cap > 0) {
            memcpy(out[0], r, 4 * sizeof(int32_t));
        }
        return 1;
    }
    int32_t x = r[0], y = r[1], w = r[2], h = r[3];
    int32_t span = horizontal ? w : h;
    int32_t c = moy_ui_fdiv((int)(span - (n - 1) * gap), n);
    int32_t at = horizontal ? x : y;
    for (int i = 0; i < n && i < cap; i++) {
        int32_t len = i < n - 1 ? c : (horizontal ? x + w : y + h) - at;
        if (horizontal) {
            out[i][0] = at; out[i][1] = y; out[i][2] = len; out[i][3] = h;
        } else {
            out[i][0] = x; out[i][1] = at; out[i][2] = w; out[i][3] = len;
        }
        at += c + gap;
    }
    return n;
}

void moy_ui_row_content(const int32_t r[4], int fs, int32_t pad, int32_t pad_right, int icon,
                        int glyph_, int32_t glyph_size, int32_t out[4]) {
    if (pad == MOY_UI_DEFAULT) {
        pad = metric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * fs;
    }
    if (pad_right == MOY_UI_DEFAULT) {
        pad_right = pad;
    }
    int32_t tx = r[0] + pad;
    if (icon) {
        tx += metric(MOY_UI_K_ROW, MOY_UI_M_ROW_ICON) * fs + pad;
    } else if (glyph_) {
        tx += (glyph_size == MOY_UI_DEFAULT ? metric(MOY_UI_K_ROW, MOY_UI_M_ROW_GLYPH)
                                            : glyph_size) * fs + pad;
    }
    int32_t w = r[0] + r[2] - pad_right - tx;
    out[0] = tx;
    out[1] = r[1];
    out[2] = w > 0 ? w : 0;
    out[3] = r[3];
}

void moy_ui_cell_art(const int32_t r[4], int fs, int32_t pad, int32_t caption_h,
                     int32_t out[4]) {
    if (pad == MOY_UI_DEFAULT) {
        pad = metric(MOY_UI_K_CELL, MOY_UI_M_CELL_PAD) * fs;
    }
    int32_t w = r[2] - 2 * pad, h = r[3] - pad - caption_h;
    out[0] = r[0] + pad;
    out[1] = r[1] + pad;
    out[2] = w > 0 ? w : 0;
    out[3] = h > 0 ? h : 0;
}
