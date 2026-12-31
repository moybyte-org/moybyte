// The parts the public UI API's verbs draw (moy_ui.h, the parts;
// docs/media/look_2026-10/DESIGN.md, Components): the value rows, a group's
// caption and card, and the keycap hints, through moy_shape and the text lane.

#include <string.h>

#include "moy_canvas.h"
#include "moy_gfx_base.h"
#include "moy_path.h"
#include "moy_ui_faces.h"
#include "moy_shape.h"
#include "moy_str.h"
#include "moy_theme.h"
#include "moy_ui.h"
#include "moy_ui_icon_paths.h"

typedef struct {
    const moy_ui_sink_t *s;
    moy_canvas_row_t *row;
    moy_text_target_t t;
    int look, run, fs, desk, win, tap, card;
} pd_t;

static void fill_pd(const moy_ui_sink_t *s, pd_t *d, int fs, int desk) {
    moy_canvas_row_t *row = (moy_canvas_row_t *)s->dst;
    const int32_t *st = row->st;
    d->s = s;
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
    d->look = s->look;
    d->run = s->kind == MOY_UI_SINK_RUN;
    d->fs = fs < 1 ? 1 : fs;
    d->desk = (desk & MOY_UI_DESK) != 0;
    d->tap = !d->desk && (desk & MOY_UI_TAP) != 0;
    d->win = (desk & MOY_UI_WINDOW) ? 1 : (desk & MOY_UI_PANEL) ? 2 : 0;
    d->card = !d->desk && (desk & MOY_UI_ON_CARD) != 0;
}

static void open_pd(const moy_ui_sink_t *s, pd_t *d, int fs, int desk) {
    moy_ui_count_call();
    fill_pd(s, d, fs, desk);
}

static int metric(int kind, int slot) {
    int n = 0;
    const int16_t *m = moy_ui_metrics(kind, &n);
    return m != NULL && slot < n ? m[slot] : 0;
}

// A parts metric at the scale: its `_desk` slot (the next) on the desk.
static int pm(const pd_t *d, int slot, int has_desk) {
    return metric(MOY_UI_K_VALUE_ROW, slot + (has_desk && d->desk ? 1 : 0)) * d->fs;
}

static int gm(int slot, int fs) {
    return metric(MOY_UI_K_GROUP, slot) * (fs < 1 ? 1 : fs);
}

// A token's colour index, `alt`'s where the theme is silent.
static int tok(const pd_t *d, int token, int alt) {
    int t = moy_ui_token(d->look, token);
    if (t < 0) {
        t = moy_ui_token(d->look, alt);
    }
    return t < 0 ? 0 : t;
}

// A finger held on a row: a shade to its ink (moy_ui_felt), or the theme's sunk step under it.
static void held_plate(const moy_ui_sink_t *s, const pd_t *d, moy_ui_box_t b, int r, int flags) {
    const int felt = moy_ui_felt(d->look);
    moy_ui_plate(s, b, r, flags, felt ? tok(d, MOY_UI_T_INK, MOY_UI_T_INK) : tok(d, MOY_UI_T_SUNK, MOY_UI_T_SURFACE_ALT),
                 felt ? MOY_UI_FELT : 255);
}

static uint16_t pal(const pd_t *d, int ci) {
    return d->row->pal[moy_ui_pidx(d->s->cart, ci)];
}

// A look colour (an index, or RGB) in the buffer's order.
static uint16_t val(const pd_t *d, int32_t v) {
    if (v >= 0 && v < 128) {
        return pal(d, v);
    }
    return moy_shape_wire(moy_theme_rgb565(v));
}

static int set(int32_t v) {
    return v != MOY_THEME_NONE && v != MOY_THEME_OFF;
}

static uint16_t mix(uint16_t a, uint16_t b, int k) {         // k/255 of b over a, wire order
    uint16_t ca = moy_shape_wire(a), cb = moy_shape_wire(b);
    int ar = ca >> 11, ag = (ca >> 5) & 63, ab = ca & 31;
    int br = cb >> 11, bg = (cb >> 5) & 63, bb = cb & 31;
    return moy_shape_wire((uint16_t)(((ar + (br - ar) * k / 255) << 11)
                                     | ((ag + (bg - ag) * k / 255) << 5)
                                     | (ab + (bb - ab) * k / 255)));
}

// The plate a focus mark lays in colour `c` at `alpha` (0..255) over `g`, all
// wire order, as the depth paints it (moy_ui_depth.c's tint: moy_shape's
// blend of a pixel the shape covers whole, rounded), so a part held apart
// from the plate is held from the pixels it lies on.
static uint16_t plate_of(uint16_t g, uint16_t c, int alpha) {
    uint16_t a = moy_shape_wire(g), b = moy_shape_wire(c);
    int wt = (15 * alpha * 256 + 15 * 255 / 2) / (15 * 255), iw = 256 - wt;
    int r = (((b >> 11) & 31) * wt + ((a >> 11) & 31) * iw + 128) >> 8;
    int gg = (((b >> 5) & 63) * wt + ((a >> 5) & 63) * iw + 128) >> 8;
    int bl = ((b & 31) * wt + (a & 31) * iw + 128) >> 8;
    return moy_shape_wire((uint16_t)((r << 11) | (gg << 5) | bl));
}

// Whether two colours (wire order) have a luminance ratio of num/den or more,
// on squares for the sRGB curve.
static int ratio_ge(uint16_t a, uint16_t b, int num, int den) {
    int64_t l[2];
    uint16_t c[2] = {moy_shape_wire(a), moy_shape_wire(b)};
    for (int i = 0; i < 2; i++) {
        int r = (c[i] >> 11) * 255 / 31, g = ((c[i] >> 5) & 63) * 255 / 63;
        int bl = (c[i] & 31) * 255 / 31;
        l[i] = 2126LL * r * r + 7152LL * g * g + 722LL * bl * bl + 32512500LL;
    }
    int64_t hi = l[0] > l[1] ? l[0] : l[1], lo = l[0] > l[1] ? l[1] : l[0];
    return den * hi >= num * lo;
}

// Whether two colours tell apart (1.5:1). A part whose two states would paint
// in one colour draws one of them as an outline instead (Contrast's toggles
// and tracks, where `value` and `border` are both the ink).
static int apart(uint16_t a, uint16_t b) {
    return ratio_ge(a, b, 3, 2);
}

// Colour `c` kept apart (1.6:1, WCAG) from the ground `g` it lies on: moved toward
// `to` as far as it takes, aimed at 13:8 so the ratio survives the RGB565
// rounding of either colour. A part of the structure ramp (an Off track, a
// rest track or step) holds its ratio on a focused row's plate as on its card.
static int32_t lum_w(uint16_t w) {           // a wire-order colour's WCAG luminance
    uint16_t c = moy_shape_wire(w);
    int32_t r = (c >> 11) * 255 / 31, g = ((c >> 5) & 63) * 255 / 63, b = (c & 31) * 255 / 31;
    return moy_theme_lum_of(MOY_THEME_RGB | (r << 16) | (g << 8) | b);
}

// The line between a page's rows.
static uint16_t rule_ink(const pd_t *d) {
    int32_t c = moy_ui_depth()->rule_c;
    return set(c) ? val(d, c) : pal(d, tok(d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
}

static uint16_t hold(uint16_t c, uint16_t g, uint16_t to) {
    int32_t lg = lum_w(g);
    for (int k = 0; k <= 255; k += 8) {
        uint16_t m = mix(c, to, k);
        int32_t lm = lum_w(m);
        int32_t hi = lm > lg ? lm : lg, lo = lm > lg ? lg : lm;
        if (8 * (hi + 500) >= 13 * (lo + 500)) {
            return m;
        }
    }
    return to;
}

// Whether the look is a dark one: the marks say.
static int dark(const pd_t *d) {
    (void)d;
    return moy_ui_marks()->dark;
}

// Whether a cell's ON mark is an opaque fill (Contrast's): its parts take
// the inverted treatment, a tile its colour and the ink on it.
static int solid_marks(void) {
    return moy_ui_mark_solid(MOY_UI_ITEM_CELL);
}

// The colour a page's ground is (moy_ui_page_ground) in the buffer's order,
// in *c. In a window: the window's body as moy_ui_depth_frame paints it; on
// a popover's panel, the panel part's field.
static uint16_t ground(const pd_t *d) {
    const moy_ui_depth_t *dp = moy_ui_depth();
    if (d->win == 2) {
        int16_t c[3];
        moy_ui_colors(d->look, MOY_UI_K_PANEL, MOY_UI_REST, c);
        if (c[0] >= 0) {
            return pal(d, c[0]);
        }
    }
    if (d->win == 1) {
        return set(dp->body) ? val(d, dp->body)
                             : pal(d, tok(d, MOY_UI_T_SURFACE, MOY_UI_T_SURFACE));
    }
    return pal(d, tok(d, MOY_UI_T_PANEL, MOY_UI_T_SURFACE));
}

static void fill(pd_t *d, int x, int y, int w, int h, uint16_t c) {
    moy_target_fill(&d->t, x, y, w, h, c);
    d->row->st[MOY_ST_N_FILL]++;
}

// A rounded rect `r` filled in `c` (no fill: c_fill 0), ringed `line` wide in `ring`.
static void rrect(pd_t *d, int x, int y, int w, int h, int r, int has_fill, uint16_t c,
                  int line, uint16_t ring) {
    if (w <= 0 || h <= 0) {
        return;
    }
    moy_shape_paint_t p;
    memset(&p, 0, sizeof(p));
    p.n = 1;
    p.c[0] = c;
    moy_shape_rrect_t sp;
    memset(&sp, 0, sizeof(sp));
    r = moy_ui_corner(r);
    for (int k = 0; k < 4; k++) {
        sp.r[k] = (uint8_t)(r < 0 ? 0 : r);
    }
    sp.stepped = moy_ui_depth()->stepped;
    sp.line = (uint8_t)line;
    sp.line_hi = ring;
    sp.line_lo = -1;
    sp.fill = has_fill ? &p : NULL;
    moy_shape_rrect(&d->t, x, y, w, h, &sp);
    d->row->st[MOY_ST_N_FILL]++;
}

// -- text ------------------------------------------------------------------------------

typedef struct {
    uint32_t id;
    int line, ascent;
    int deep;                       // the rows from the line's top to its deepest ink
} pf_t;

// The font a role's text draws in; the caption role takes the ui role's
// where a theme installs a font for that and none for it.
static pf_t font_of(const pd_t *d, int role) {
    pf_t f = {MOY_FONT_PETME128, MOY_TEXT_CELL, MOY_TEXT_CELL - 1, MOY_TEXT_CELL};
    if (!d->run) {
        moy_font_info_t fi;
        role = d->s->large ? moy_ui_large_role(role) : role;
        f.id = moy_ui_font(d->s->cart, role, &fi);
        f.line = fi.line;
        f.ascent = fi.ascent;
        f.deep = fi.h;
        if ((role == MOY_UI_FONT_CAPTION || role == MOY_UI_FONT_TAP_CAPTION)
            && f.id == MOY_FONT_PETME128) {
            f.id = moy_ui_font(d->s->cart, role == MOY_UI_FONT_CAPTION ? MOY_UI_FONT_UI
                                                                       : MOY_UI_FONT_TAP_UI, &fi);
            f.line = fi.line;
            f.ascent = fi.ascent;
            f.deep = fi.h;
        }
    }
    return f;
}

// The row of a font's line its letters' ink starts at (a capital's top, an
// ascender's), probed once a font by drawing them a row at a time: the
// room a line keeps above its letters (an accent's) is not the letters'.
// Kept a font slot (moy_text's id: the slot in its low byte, its generation
// above) in one word, the id's generation, the top and a set bit, so any
// task reads a whole entry or none: two that probe at once write the same.
static uint32_t s_ink_top[MOY_FONT_SLOTS + 1];

static int ink_top(const pf_t *f) {
    uint32_t k = f->id & 0xffu;
    uint32_t *e = k <= MOY_FONT_SLOTS ? &s_ink_top[k] : NULL;
    uint32_t w = e != NULL ? __atomic_load_n(e, __ATOMIC_RELAXED) : 0;
    if ((w & 0x80u) && (w >> 8) == (f->id >> 8)) {
        return (int)(w & 0x7fu);
    }
    static const uint8_t probe[] = "MHdlkbij";
    uint16_t px[96];
    int top = 0;
    for (int r = 0; r < f->line; r++) {
        memset(px, 0, sizeof(px));
        moy_text_target_t t = {px, 96, 96, 0, r, 0, 0, 96, 1, 0};
        moy_text(&t, f->id, MOY_TEXT_DATA, probe, sizeof(probe) - 1, 0, 0, 0xFFFF, 1,
                 MOY_TEXT_LEFT, -1);
        int ink = 0;
        for (int i = 0; i < 96 && !ink; i++) {
            ink = px[i] != 0;
        }
        if (ink) {
            top = r;
            break;
        }
    }
    if (e != NULL && top < 0x80) {
        __atomic_store_n(e, (f->id & ~0xffu) | 0x80u | (uint32_t)top, __ATOMIC_RELAXED);
    }
    return top;
}

static int tw(const pf_t *f, const uint8_t *p, size_t n, int scale) {
    return moy_text_width(f->id, p, n, scale);
}

// Text whose line is centred in the rows y..y+h, from x, the table's where
// `table`; its width.
static int text_t(pd_t *d, const pf_t *f, int table, const uint8_t *p, size_t n, int x, int y,
                  int h, uint16_t c, int scale) {
    if (n == 0) {
        return 0;
    }
    moy_ui_span_t t = {p, (uint16_t)n};
    return moy_ui_text_in(d->s, f->id, table, t, x, y + moy_ui_fdiv(h - f->line * scale, 2), c);
}

static int text(pd_t *d, const pf_t *f, const uint8_t *p, size_t n, int x, int y, int h,
                uint16_t c, int scale) {
    return text_t(d, f, 0, p, n, x, y, h, c, scale);
}

// The scale text draws at on the sink.
static int tscale(const moy_ui_sink_t *s) {
    return s->fs < 1 ? 1 : s->fs;
}

// -- signs -----------------------------------------------------------------------------

// A chevron `w` wide pointing right (dir 1) or left (-1), one pixel at the
// scale thick and 2w - 1 rows tall.
static int chevron_h(const pd_t *d, int w) {
    int half = w / d->fs - 1;
    return (2 * (half > 0 ? half : 0) + 1) * d->fs;
}

static void chevron(pd_t *d, int x, int y, int w, int dir, uint16_t c) {
    int k = d->fs, half = w / k - 1, rows = chevron_h(d, w) / k;
    for (int i = 0; i < rows; i++) {
        int o = i <= half ? i : rows - 1 - i;
        int cx = dir > 0 ? o : half - o;
        moy_target_fill(&d->t, x + cx * k, y + i * k, k, k, c);
    }
    d->row->st[MOY_ST_N_FILL]++;
}

// A sign's strokes in a cap box `h` tall: the stroke is the scale's pixel, the
// arrow `len` strokes long (odd, so it has a middle) with a head of `head`
// strokes a side, both growing with the box from 7 and 2 in the handheld's 15.
static void sign_size(const pd_t *d, int h, int *len, int *head) {
    int n = h / d->fs;
    *len = (n * 7 / 15) | 1;
    *head = *len / 3;
}

// The enter sign in the cap box: a hook, its arrow at the left.
static void enter_sign(pd_t *d, int x, int y, int w, int h, uint16_t c) {
    int k = d->fs, len, head;
    sign_size(d, h, &len, &head);
    int e = (h / k) * 6 / 15, t = (h / k) * 4 / 15;
    int mx = x + w - e * k, my = y + h / 2 + k;
    moy_target_fill(&d->t, mx, y + t * k, k, my - y - t * k + k, c);
    moy_target_fill(&d->t, x + e * k, my, mx - x - e * k, k, c);
    for (int i = 1; i <= head; i++) {
        moy_target_fill(&d->t, x + (e - 1) * k + i * k, my - i * k, k, 2 * i * k + k, c);
    }
    d->row->st[MOY_ST_N_FILL]++;
}

// The backspace sign in the cap box: a key pointing left, an x in its body.
static void bksp_sign(pd_t *d, int x, int y, int w, int h, uint16_t c) {
    int k = d->fs, len, head;
    sign_size(d, h, &len, &head);
    if (head < 2) {
        head = 2;
    }
    int bh = (2 * head + 1) * k, bw = (len + 1 - head) * k;
    int x0 = x + (w - (head * k + bw)) / 2, top = y + (h - bh) / 2;
    int bx = x0 + head * k;
    for (int i = 0; i < head; i++) {
        moy_target_fill(&d->t, x0 + i * k, top + (head - i) * k, k, k, c);
        moy_target_fill(&d->t, x0 + i * k, top + (head + i) * k, k, k, c);
    }
    moy_target_fill(&d->t, bx, top, bw, k, c);
    moy_target_fill(&d->t, bx, top + bh - k, bw, k, c);
    moy_target_fill(&d->t, bx + bw - k, top, k, bh, c);
    int m = 2 * head - 1, ox = bx + (bw - k - m * k) / 2, oy = top + k;
    for (int i = 0; i < m; i++) {
        moy_target_fill(&d->t, ox + i * k, oy + i * k, k, k, c);
        moy_target_fill(&d->t, ox + (m - 1 - i) * k, oy + i * k, k, k, c);
    }
    d->row->st[MOY_ST_N_FILL]++;
}

// A tall arrow's strokes in a box `rows` strokes tall (a letter's
// capitals, where no keycap holds it): its length and its head's strokes a
// side. The head spans the box's odd rows; up or down the shaft does too,
// and across it runs a third longer than the head is tall.
static void tall_size(int rows, int dir, int *len, int *head) {
    int n = rows > 2 ? (rows - 1) | 1 : 1;
    *len = dir < 2 ? n + n / 3 : n;
    *head = n / 2;
}

// An arrow in the cap box: `dir` 0 left, 1 right, 2 up, 3 down; `tall`,
// as tall as the box (`tall_size`).
static void arrow_sign(pd_t *d, int x, int y, int w, int h, int dir, int tall, uint16_t c) {
    int k = d->fs, n, head, cx = x + w / 2, cy = y + h / 2;
    if (tall) {
        tall_size(h / k, dir, &n, &head);
        cy = y + (h - k) / 2;
    } else {
        sign_size(d, h, &n, &head);
    }
    int len = n * k;
    if (dir < 2) {
        int x0 = cx - len / 2;
        moy_target_fill(&d->t, x0, cy, len, k, c);
        for (int i = 1; i <= head; i++) {
            int ax = dir == 0 ? x0 + i * k : x0 + len - k - i * k;
            moy_target_fill(&d->t, ax, cy - i * k, k, 2 * i * k + k, c);
        }
    } else {
        int y0 = cy - len / 2;
        moy_target_fill(&d->t, cx, y0, k, len, c);
        for (int i = 1; i <= head; i++) {
            int ay = dir == 2 ? y0 + i * k : y0 + len - k - i * k;
            moy_target_fill(&d->t, cx - i * k, ay, 2 * i * k + k, k, c);
        }
    }
    d->row->st[MOY_ST_N_FILL]++;
}

// The T-Deck's trackball rolled left and right in the cap box: a ball
// between a head pointing left and one pointing right.
static void ball_sign(pd_t *d, int x, int y, int w, int h, uint16_t c) {
    int k = d->fs, n = h / k;
    int dia = (n * 5 / 15) | 1, hd = n >= 15 ? 3 : n >= 11 ? 2 : 1, total = 2 * hd + 2 + dia;
    int x0 = x + (w - total * k) / 2, mid = y + (h - k) / 2;
    for (int i = 0; i < hd; i++) {
        int rl = hd - 1 - i;          // the left head's tip is its first column
        moy_target_fill(&d->t, x0 + i * k, mid - i * k, k, (2 * i + 1) * k, c);
        moy_target_fill(&d->t, x0 + (hd + 2 + dia + i) * k, mid - rl * k, k, (2 * rl + 1) * k, c);
    }
    int bx = x0 + (hd + 1) * k, by = mid + k / 2 - dia * k / 2;
    rrect(d, bx, by, dia * k, dia * k, dia * k / 2, 1, c, 0, 0);
    d->row->st[MOY_ST_N_FILL]++;
}

// The T-Deck's trackball itself in the cap box (what it picks, rolled and
// clicked): the ball alone.
static void ball_only_sign(pd_t *d, int x, int y, int w, int h, uint16_t c) {
    int k = d->fs, n = h / k;
    int dia = (n * 7 / 15) | 1;
    int bx = x + (w - dia * k) / 2, by = y + (h - dia * k) / 2;
    rrect(d, bx, by, dia * k, dia * k, dia * k / 2, 1, c, 0, 0);
    d->row->st[MOY_ST_N_FILL]++;
}

// A gamepad's d-pad pressed left or right in the cap box: its cross, the
// left and right arms solid, the up and down ones outlined.
static void dpad_sign(pd_t *d, int x, int y, int w, int h, uint16_t c) {
    int k = d->fs, n = h / k;
    int arm = (n * 3 / 15) | 1, reach = n * 4 / 15, size = 2 * reach + arm;
    int x0 = x + (w - size * k) / 2, y0 = y + (h - size * k) / 2;
    moy_target_fill(&d->t, x0, y0 + reach * k, size * k, arm * k, c);
    int ax = x0 + reach * k, aw = arm * k, ah = reach * k + k;
    for (int s = 0; s < 2; s++) {
        int ay = s ? y0 + (reach + arm - 1) * k : y0;
        moy_target_fill(&d->t, ax, ay, k, ah, c);
        moy_target_fill(&d->t, ax + aw - k, ay, k, ah, c);
        moy_target_fill(&d->t, ax, s ? ay + ah - k : ay, aw, k, c);
    }
    d->row->st[MOY_ST_N_FILL]++;
}

// -- the current mark on an option -------------------------------------------------------

// A verb that destroys is in the theme's menu danger ink where it names one,
// else in the danger buttons' ink, which every theme holds to text's
// contrast (a theme may make it its ink); -1: neither.
static int ink_danger(const pd_t *d) {
    moy_ui_btn_style_t bs;
    if (moy_ui_danger_ink() >= 0) {
        return moy_ui_danger_ink();
    }
    if (moy_ui_button_style(d->look, MOY_UI_K_BUTTON_DANGER, MOY_UI_REST, -1, &bs) == MOY_UI_OK
        && bs.c[1] >= 0) {
        return bs.c[1];
    }
    return -1;
}

// The ON mark of `kind` on box b (radius r, `flags` its corners), a window
// behind's where focus is elsewhere. The ink the option takes.
static int current(const moy_ui_sink_t *s, pd_t *d, moy_ui_box_t b, int r, int ink, int kind,
                   int flags) {
    int mi = -1;
    moy_ui_current_in(s, b, kind, r, (s->shown ? 0 : MOY_UI_MARK_BACK) | flags, d->fs,
                      &mi, 0);
    return mi >= 0 ? mi : ink;
}

// -- icons -------------------------------------------------------------------------------

#pragma weak mg_path_fill

// Slot `slot`'s outlines (moy_ui_icon_paths.h) as large as `b` holds, centred;
// 0 where it has none.
static __attribute__((noinline)) int icon_outline(const pd_t *d, int slot, moy_ui_box_t b, int box,
                                                  int ci) {
    const int8_t *p = NULL;
    for (size_t i = 0; i < sizeof(ICON_PATHS) / sizeof(ICON_PATHS[0]); i++) {
        if (ICON_PATHS[i].slot == slot) {
            p = ICON_PATH_DATA + ICON_PATHS[i].at;
        }
    }
    if (p == NULL || mg_path_fill == NULL || d->run) {
        return 0;
    }
    int bx = b.x + moy_ui_fdiv(b.w - box, 2), by = b.y + moy_ui_fdiv(b.h - box, 2);
    if (bx - d->t.cam_x + box < d->t.cx0 || bx - d->t.cam_x > d->t.cx1 ||
        by - d->t.cam_y + box < d->t.cy0 || by - d->t.cam_y > d->t.cy1) {
        return 1;                      // (no point of a path lies past its box)
    }
    int32_t x0 = bx * 64, y0 = by * 64;
    int32_t x = 0, y = 0, pts[2 * ICON_PATH_POINTS], ends[2];
    for (int shapes = *p++; shapes > 0; shapes--) {
        int nends = *p++, n = 0;
        for (int e = 0; e < nends; e++) {
            int k = *p++;
            x = p[0] * 64 + p[1];
            y = p[2] * 64 + p[3];
            p += 4;
            for (int i = 0; i < k; i++, n++) {
                if (i) {
                    x += *p++;
                    y += *p++;
                }
                pts[2 * n] = x0 + x * box * 64 / ICON_PATH_UNIT;
                pts[2 * n + 1] = y0 + y * box * 64 / ICON_PATH_UNIT;
            }
            ends[e] = n;
        }
        mg_path_fill(d->t.px, d->t.cap, d->t.dw, pts, n, ends, nends, pal(d, ci), d->t.cam_x,
                     d->t.cam_y, d->t.cx0, d->t.cy0, d->t.cx1, d->t.cy1);
    }
    return 1;
}

static int icon_d(pd_t *d, int slot, int glyph, moy_ui_box_t b, int ci) {
    int box = b.w < b.h ? b.w : b.h;
    int clear;
    const uint8_t *moy = slot == MOY_UI_ICON_MOY ? moy_ui_moy(&clear) : NULL;
    if (moy != NULL) {
        // Moy is pixel art: its tile at the largest whole scale the box holds
        int sc = box >= 16 ? box / 16 : 1, x0 = b.x + moy_ui_fdiv(b.w - 16 * sc, 2);
        int y0 = b.y + moy_ui_fdiv(b.h - 16 * sc, 2);
        for (int i = 0; i < 256; i++) {
            if (moy[i] != clear) {
                moy_target_fill(&d->t, x0 + (i & 15) * sc, y0 + (i >> 4) * sc, sc, sc,
                                pal(d, moy[i]));
            }
        }
        d->row->st[MOY_ST_N_FILL]++;
        return 1;
    }
    uint32_t f24 = moy_ui_icon_font(1), f16 = moy_ui_icon_font(0);
    uint32_t font = box >= 24 && f24 ? f24 : f16 ? f16 : 0;
    if (slot >= 0 && d->t.smooth && box >= 32 && !d->s->cart && icon_outline(d, slot, b, box, ci)) {
        return 1;                       // a large group's: its line art at that size, where it has it
    }
    if (slot >= 0 && font && !d->run && !d->s->cart) {   // a cart's: the glyph
        int size = font == f24 ? 24 : 16, sc = 1;
        if (d->t.smooth && box >= 32) {     // a large group's: the mask that fills the box
            int n24 = f24 ? box / 24 * 24 : 0, n16 = f16 ? box / 16 * 16 : 0;
            font = n24 >= n16 ? f24 : f16;
            size = n24 >= n16 ? 24 : 16;
            sc = box / size;
            size *= sc;
        }
        int w = moy_text_glyph(&d->t, font, MOY_UI_ICON_FIRST + slot,
                               b.x + moy_ui_fdiv(b.w - size, 2),
                               b.y + moy_ui_fdiv(b.h - size, 2), pal(d, ci), sc);
        d->row->st[MOY_ST_N_TEXT]++;
        if (w > 0) {
            return 1;
        }
    }
    if (glyph >= 0) {
        d->row->st[MOY_ST_N_FILL] += moy_ui_glyph_draw(&d->t, glyph, b.x, b.y, b.w, b.h,
                                                       pal(d, ci), d->fs);
        return 1;
    }
    return icon_outline(d, slot, b, box, ci);
}

int moy_ui_icon_ink(int slot, int box, int *x0, int *x1) {
    uint32_t f24 = moy_ui_icon_font(1), f16 = moy_ui_icon_font(0);
    uint32_t font = box >= 24 && f24 ? f24 : f16 ? f16 : 0;
    int a, e;
    if (slot < 0 || slot == MOY_UI_ICON_MOY || !font ||
        !moy_text_glyph_ink(font, MOY_UI_ICON_FIRST + slot, &a, &e)) {
        return 0;
    }
    int ox = moy_ui_fdiv(box - (font == f24 ? 24 : 16), 2);
    *x0 = ox + a;
    *x1 = ox + e;
    return 1;
}

int moy_ui_icon_in(const moy_ui_sink_t *s, int slot, int glyph, moy_ui_box_t b, int ci, int fs) {
    pd_t d;
    open_pd(s, &d, fs, 0);
    return icon_d(&d, slot, glyph, b, ci);
}

// -- the menu button -------------------------------------------------------------------

void moy_ui_twin_box(moy_ui_box_t b, int fs, int corner, moy_ui_box_t *out) {
    int k = fs < 1 ? 1 : fs, side = 22 * k, pad = 4 * k;
    if (!corner && side > b.h - 2 * k) {
        side = b.h - 2 * k;
    }
    if (side > b.w / 2) {
        side = b.w / 2;
    }
    side = side < 0 ? 0 : side;
    out->x = (int16_t)(b.x + b.w - side - pad);
    out->y = (int16_t)(corner ? b.y + b.h - side - pad : b.y + (b.h - side) / 2);
    out->w = out->h = (int16_t)side;
}

static void twin_d(pd_t *d, moy_ui_box_t tb) {
    int16_t c[3];
    moy_ui_colors(d->look, MOY_UI_K_BUTTON_PRIMARY, MOY_UI_REST, c);
    int fc = c[0] >= 0 ? c[0] : tok(d, MOY_UI_T_ACCENT, MOY_UI_T_FOCUS);
    int ink = c[1] >= 0 ? c[1] : tok(d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK);
    rrect(d, tb.x, tb.y, tb.w, tb.h, tb.w / 2, 1, pal(d, fc), 0, 0);
    int in = 2 * d->fs;
    moy_ui_box_t ib = {(int16_t)(tb.x + in), (int16_t)(tb.y + in), (int16_t)(tb.w - 2 * in),
                       (int16_t)(tb.h - 2 * in)};
    icon_d(d, moy_ui_icon_slot((const uint8_t *)"more", 4), moy_ui_icon_glyph((const uint8_t *)"more", 4),
           ib, ink);
}

int moy_ui_twin(const moy_ui_sink_t *s, moy_ui_box_t tb, int fs, int desk) {
    if (tb.w <= 0) {
        return MOY_UI_OK;
    }
    pd_t d;
    open_pd(s, &d, fs, desk);
    twin_d(&d, tb);
    return MOY_UI_OK;
}

// -- value rows -------------------------------------------------------------------------

static int signal_d(pd_t *d, int x, int foot, int n, uint16_t under);
static int pill(pd_t *d, const pf_t *f, moy_ui_span_t t, int right, int y, int h, int has_fill,
                uint16_t fc, uint16_t ring, uint16_t ink, int minw);

static int pad_of(const pd_t *d, const moy_ui_vrow_t *r) {
    return r->card || (r->desk & MOY_UI_DESK) ? gm(MOY_UI_M_GROUP_PAD, d->fs)
                              : metric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * d->fs;
}

// The span of option i of `opts` (NUL-separated in n bytes).
static moy_ui_span_t option(moy_ui_span_t opts, int i) {
    moy_ui_span_t o = {opts.p, 0};
    int at = 0;
    size_t j = 0, from = 0;
    for (; j <= opts.n; j++) {
        if (j == opts.n || opts.p[j] == 0) {
            if (at == i) {
                o.p = opts.p + from;
                o.n = (uint16_t)(j - from);
                return o;
            }
            at++;
            from = j + 1;
        }
    }
    o.n = 0;
    return o;
}

static uint32_t colour_at(const uint8_t *p, int i) {
    const uint8_t *q = p + 4 * i;
    return (uint32_t)q[0] | ((uint32_t)q[1] << 8) | ((uint32_t)q[2] << 16);
}

// A swatch's colour on the sink: exact on the shell's glass, MOY64's nearest
// on a cart's canvas (a run, or inside the app-cart boundary).
static uint16_t swatch(const pd_t *d, uint32_t rgb) {
    if (d->run || d->s->cart) {
        return pal(d, moy_theme_nearest(MOY_THEME_RGB | (int32_t)(rgb & 0xffffff)));
    }
    return moy_shape_wire(moy_theme_rgb565(MOY_THEME_RGB | (int32_t)(rgb & 0xffffff)));
}

// The geometry the draw and the hit test share: the options' boxes (seg,
// swatch) from the right, or the slider's track.
typedef struct {
    int right;                      // the value column's right edge
    int gap;                        // the seg's space between options
    int dot, step;                  // the swatches'
    int ring, apart;                // the current swatch's ring (its reach past the dot)
                                    // and the room its neighbours stand off by
    moy_ui_box_t track;
} vgeo_t;

// The width of integer v's digits (and its sign) in font f.
static int num_w(const pf_t *f, int32_t v, int sc) {
    char t[12];
    int n = 0;
    uint32_t u = v < 0 ? (uint32_t)(-(int64_t)v) : (uint32_t)v;
    do {
        t[n++] = (char)('0' + u % 10u);
        u /= 10u;
    } while (u);
    if (v < 0) {
        t[n++] = '-';
    }
    return tw(f, (const uint8_t *)t, (size_t)n, sc);
}

// A seek bar's two texts (a slider's steps 3): its label's up to a tab at the
// track's start, the rest at its end.
static void seek_ends(moy_ui_span_t label, moy_ui_span_t *a, moy_ui_span_t *z) {
    size_t i = 0;
    while (i < label.n && label.p[i] != '\t') {
        i++;
    }
    *a = (moy_ui_span_t){label.p, i};
    *z = (moy_ui_span_t){label.p + i, 0};
    if (i < label.n) {
        *z = (moy_ui_span_t){label.p + i + 1, label.n - i - 1};
    }
}

static int iconed(const moy_ui_vrow_t *r) {
    return r->pic != NULL || r->icon_slot >= 0 || r->icon_glyph >= 0;
}

// The side of a row's icon: 16 units; a picture's 24, less in a row `h` (0 any) that
// does not hold it 2 clear of its edges.
static int icon_side(const pd_t *d, const moy_ui_vrow_t *r, int h) {
    int side = (r->pic != NULL ? 24 : 16) * d->fs, room = h - 4 * d->fs;
    return r->pic != NULL && h > 0 && room < side ? room : side;
}

// The room a row's icon takes before its label, 0 with none.
static int icon_run(const pd_t *d, const moy_ui_vrow_t *r, int h, int gap) {
    return iconed(r) ? icon_side(d, r, h) + gap : 0;
}

static void geo(const pd_t *d, moy_ui_box_t b, const moy_ui_vrow_t *r, int kind, vgeo_t *g) {
    g->right = b.x + b.w - pad_of(d, r);
    g->gap = pm(d, MOY_UI_M_VALUE_ROW_SEG, 1);
    g->dot = pm(d, MOY_UI_M_VALUE_ROW_DOT, 1);
    g->step = pm(d, MOY_UI_M_VALUE_ROW_DOT_STEP, 1);
    // the ring's outer pixel stands 3 px clear of a neighbouring dot
    g->ring = 3 * d->fs;
    g->apart = g->ring + 4 * d->fs - (g->step - g->dot);
    g->apart = g->apart > 0 ? g->apart : 0;
    if (kind == MOY_UI_V_SWATCH && r->label.n && r->n > 0) {
        // a label the dots would cut takes the row's right pad, where that makes it whole
        pf_t fl = font_of(d, MOY_UI_FONT_UI);
        int gap = pm(d, MOY_UI_M_VALUE_ROW_GAP, 1);
        int lx = b.x + pad_of(d, r) + icon_run(d, r, b.h, gap);
        int ap = r->cur >= 0 && r->cur < r->n ? 2 * g->apart : 0;
        int dots = g->dot + (r->n - 1) * g->step + ap;
        int need = lx + tw(&fl, r->label.p, r->label.n, tscale(d->s)) + gap + g->ring + dots;
        if (need > g->right && need <= b.x + b.w) {
            g->right = need;
        } else if (need > b.x + b.w) {
            // nor whole there: the dots shrink, as far apart, until it is (2 px of the scale at least)
            int sp = g->step - g->dot, room = b.x + b.w - (need - dots);
            int step = (room + sp - ap) / r->n;
            if (step - sp >= 2 * d->fs) {
                g->right = b.x + b.w;
                g->step = step;
                g->dot = step - sp;
            }
        }
    }
    int tw_ = pm(d, MOY_UI_M_VALUE_ROW_TRACK, 1);
    if ((kind == MOY_UI_V_SLIDER && r->steps < 2) || kind == MOY_UI_V_PROGRESS) {
        // a row too narrow for its label, its value and the whole track:
        // the track gives way, to 24 units of the scale at least
        pf_t fl = font_of(d, MOY_UI_FONT_UI), fv = font_of(d, MOY_UI_FONT_CAPTION);
        int gap = pm(d, MOY_UI_M_VALUE_ROW_GAP, 1), sc = tscale(d->s), vw = 0, kw = 0;
        int lx = b.x + pad_of(d, r) + icon_run(d, r, b.h, gap);
        if (kind == MOY_UI_V_PROGRESS) {
            vw = tw(&fv, (const uint8_t *)"100%", 4, sc) + gap;
        } else if (!r->steps) {
            int a = num_w(&fv, r->lo, sc), z = num_w(&fv, r->hi, sc);
            kw = 7 * d->fs;
            vw = (a > z ? a : z) + gap + kw / 2;
        }
        int room = g->right - lx - (r->label.n ? tw(&fl, r->label.p, r->label.n, sc) + gap : 0) - vw;
        if (room < tw_) {
            tw_ = room > 24 * d->fs ? room : 24 * d->fs;
        }
    }
    g->track = (moy_ui_box_t){(int16_t)(g->right - tw_), (int16_t)(b.y + b.h / 2 - d->fs),
                              (int16_t)tw_, (int16_t)(3 * d->fs)};
    if (kind == MOY_UI_V_SLIDER && r->steps == 2) {
        // a meter's blocks: with no label or icon, 2 units in from the row's start to 6 from its
        // end; else from past the label to the value column's edge
        int x0 = b.x + 2 * d->fs, x1 = b.x + b.w - 6 * d->fs;
        if (r->label.n || iconed(r)) {
            pf_t fl = font_of(d, MOY_UI_FONT_UI);
            int gap = pm(d, MOY_UI_M_VALUE_ROW_GAP, 1);
            x0 = b.x + pad_of(d, r) + icon_run(d, r, b.h, gap) +
                 tw(&fl, r->label.p, r->label.n, tscale(d->s)) + gap;
            x1 = g->right;
        }
        g->track.x = (int16_t)x0;
        g->track.w = (int16_t)(x1 > x0 ? x1 - x0 : 0);
    }
    if (kind == MOY_UI_V_SLIDER && r->steps == 3) {
        // a seek bar: the track across the row between its two texts, each
        // end keeping the wider one's room, so the track stands centred and
        // still while the texts count
        pf_t fv = font_of(d, MOY_UI_FONT_CAPTION);
        int gap = pm(d, MOY_UI_M_VALUE_ROW_GAP, 1), sc = tscale(d->s), pad = pad_of(d, r);
        moy_ui_span_t a, z;
        seek_ends(r->label, &a, &z);
        int wa = tw(&fv, a.p, a.n, sc), wz = tw(&fv, z.p, z.n, sc);
        int end = wa > wz ? wa : wz;
        end = end ? end + gap : 4 * d->fs;      // none: room for the knob's half
        int x0 = b.x + pad + end, x1 = b.x + b.w - pad - end;
        g->track.x = (int16_t)x0;
        g->track.w = (int16_t)(x1 > x0 ? x1 - x0 : 0);
    }
}

// A theme's own seek bar (`seek`) along track `t` of row `b`, `fw` of it filled: "solid", a
// round bar 8 pixels at the scale; "ruler", 25 ticks, a mark the row's half tall where it stands.
static void seek_bar(pd_t *d, moy_ui_box_t b, moy_ui_box_t t, int fw, uint16_t on, uint16_t off,
                     uint16_t ink) {
    int fs = d->fs, mid = b.y + b.h / 2;
    if (moy_ui_depth()->seek == MOY_UI_SEEK_SOLID) {
        int h = 8 * fs;
        rrect(d, t.x, mid - h / 2, t.w, h, h / 2, 1, off, 0, 0);
        rrect(d, t.x, mid - h / 2, fw < h ? h : fw, h, h / 2, 1, on, 0, 0);
        return;
    }
    for (int i = 0; i <= 24; i++) {
        int x = (t.w - fs) * i / 24, h = (i % 6 ? 9 : 14) * fs;
        fill(d, t.x + x, mid - h / 2, fs, h, x <= fw ? ink : off);
    }
    fill(d, t.x + (t.w - 3 * fs) * fw / (t.w > 0 ? t.w : 1), mid - 11 * fs, 3 * fs, 22 * fs, ink);
}

// Option i's box of a seg: x from the right, `ph` tall.
// A seg's option i's icon (r->icons, by name): its slot, else its glyph into *glyph; -1 both
// where it has none.
static int opt_icon(const moy_ui_vrow_t *r, int i, int *glyph) {
    *glyph = -1;
    if (r->icons.n == 0) {
        return -1;
    }
    moy_ui_span_t n = option(r->icons, i);
    if (n.n == 0) {
        return -1;
    }
    *glyph = moy_ui_icon_glyph(n.p, n.n);
    return moy_ui_icon_slot(n.p, n.n);
}

// Whether option i's icon is a picture its caller draws in the icon's box (a name with a
// colon: an image's text, `own:KEY`).
static int opt_pic(const moy_ui_vrow_t *r, int i) {
    if (r->icons.n == 0) {
        return 0;
    }
    moy_ui_span_t n = option(r->icons, i);
    return n.n > 0 && memchr(n.p, ':', n.n) != NULL;
}

// The room option i's icon takes before its word: the icon and a gap, 0 with none.
static int opt_icon_w(const pd_t *d, const moy_ui_vrow_t *r, int i) {
    int g;
    return opt_icon(r, i, &g) >= 0 || g >= 0 || opt_pic(r, i) ? 18 * d->fs : 0;
}

static moy_ui_box_t seg_box(const pd_t *d, const pf_t *f, moy_ui_box_t b, const moy_ui_vrow_t *r,
                            const vgeo_t *g, int i, int scale) {
    int x = g->right - g->gap / 2;
    int ph = b.h - (d->desk ? 8 : 4) * d->fs;
    for (int j = r->n - 1; j >= 0; j--) {
        moy_ui_span_t o = option(r->value, j);
        int ow = tw(f, o.p, o.n, scale) + opt_icon_w(d, r, j);
        x -= ow;
        if (j == i) {
            return (moy_ui_box_t){(int16_t)(x - g->gap / 2), (int16_t)(b.y + (b.h - ph) / 2),
                                  (int16_t)(ow + g->gap), (int16_t)ph};
        }
        x -= g->gap + (d->desk ? 4 : 2) * d->fs;
    }
    return (moy_ui_box_t){0, 0, 0, 0};
}

// Option i's box of a tab row: x from the left, `ph` tall.
static moy_ui_box_t tab_box(const pd_t *d, const pf_t *f, moy_ui_box_t b, const moy_ui_vrow_t *r,
                            const vgeo_t *g, int i, int scale) {
    int x = b.x + pad_of(d, r);
    // the row's height less the tab's inset, and never shorter than its words' line
    int ph = b.h - pm(d, MOY_UI_M_VALUE_ROW_TAB, 1), line = f->line * scale;
    if (ph < line) {
        ph = line < b.h ? line : b.h;
    }
    for (int j = 0; j < r->n; j++) {
        moy_ui_span_t o = option(r->value, j);
        int ow = tw(f, o.p, o.n, scale) + g->gap + opt_icon_w(d, r, j);
        if (j == i) {
            return (moy_ui_box_t){(int16_t)x, (int16_t)(b.y + (b.h - ph) / 2), (int16_t)ow,
                                  (int16_t)ph};
        }
        // apart by the focus ring's reach, so a ring keeps clear of the next
        // label
        int apart = (d->desk ? 4 : 2) * d->fs, reach = moy_ui_mark_reach(MOY_UI_ITEM_CELL) * d->fs;
        x += ow + (reach > apart ? reach : apart);
    }
    return (moy_ui_box_t){0, 0, 0, 0};
}

// A stepped slider's segments (o.steps): one per step from lo to hi, the
// power popover's gauge (6 wide on an 8 pitch, 8 tall, at the scale) where
// they fit the track, narrower where they do not, right-aligned in it.
static int step_geo(const pd_t *d, const vgeo_t *g, const moy_ui_vrow_t *r, int *pitch) {
    int n = r->hi > r->lo ? r->hi - r->lo : 1;
    int p = 8 * d->fs, room = (g->track.w + 2 * d->fs) / n;
    if (r->steps == 2) {
        *pitch = room < 2 ? 2 : room;       // blocks: the track's whole width, from its start
        return g->track.x;
    }
    *pitch = p < room ? p : room < 2 ? 2 : room;
    return g->track.x + g->track.w - (n * *pitch - 2 * d->fs);
}

static moy_ui_box_t dot_box(moy_ui_box_t b, const moy_ui_vrow_t *r, const vgeo_t *g, int i) {
    int x = g->right - g->dot - (r->n - 1 - i) * g->step;
    if (r->cur >= 0 && r->cur < r->n && i <= r->cur) {
        x -= (i < r->cur ? 2 : 1) * g->apart;   // the current dot's pitch opens for its ring
    }
    return (moy_ui_box_t){(int16_t)x, (int16_t)(b.y + (b.h - g->dot) / 2), (int16_t)g->dot,
                          (int16_t)g->dot};
}

int moy_ui_pics_h(int desk, int fs) {
    return ((desk & MOY_UI_DESK) ? 64 : 44) * fs;
}

moy_ui_box_t moy_ui_pics_tile(moy_ui_box_t b, int desk, int fs, int n, int i) {
    int dk = (desk & MOY_UI_DESK) != 0;
    int side = (dk ? 48 : 32) * fs, gap = (dk ? 12 : 8) * fs, pad = (dk ? 16 : 10) * fs;
    int x = b.x + b.w - pad - n * side - (n - 1) * gap + i * (side + gap);
    return (moy_ui_box_t){(int16_t)x, (int16_t)(b.y + b.h - (moy_ui_pics_h(desk, fs) + side) / 2),
                          (int16_t)side, (int16_t)side};
}

int moy_ui_pics_two(const moy_ui_sink_t *s, moy_ui_box_t b, const moy_ui_vrow_t *r) {
    if (!r->label.n || r->n <= 0) {
        return 0;
    }
    pd_t d;
    open_pd(s, &d, r->fs, r->desk);
    pf_t fl = font_of(&d, MOY_UI_FONT_UI);
    int gap = pm(&d, MOY_UI_M_VALUE_ROW_GAP, 1);
    int tx = b.x + pad_of(&d, r) + icon_run(&d, r, b.h, gap);
    return tx + tw(&fl, r->label.p, r->label.n, tscale(s)) + gap
           > moy_ui_pics_tile(b, r->desk, r->fs, r->n, 0).x;
}

moy_ui_box_t moy_ui_vrow_icon(const moy_ui_sink_t *s, moy_ui_box_t b, const moy_ui_vrow_t *r, int i) {
    pd_t d;
    open_pd(s, &d, r->fs, r->desk);
    vgeo_t g;
    geo(&d, b, r, MOY_UI_V_TABS, &g);
    pf_t f = font_of(&d, MOY_UI_FONT_UI);
    moy_ui_box_t o = tab_box(&d, &f, b, r, &g, i, tscale(s));
    if (o.w == 0 || !opt_icon_w(&d, r, i)) {
        return (moy_ui_box_t){0, 0, 0, 0};
    }
    int side = 16 * d.fs;
    return (moy_ui_box_t){(int16_t)(o.x + g.gap / 2), (int16_t)(b.y + (b.h - side) / 2), (int16_t)side,
                          (int16_t)side};
}

// A cycle row's two chevrons and the value between them: `back` and `on` the
// chevrons' left edges, the value at `x`, `w` wide, cut in `room` where it is
// longer. The label keeps up to half the row.
typedef struct {
    int back, on, x, w, room;
    int label;                      // where the label ends, a gap past it
} cycle_t;

static void cycle_geo(const pd_t *d, moy_ui_box_t b, const moy_ui_vrow_t *r, const vgeo_t *g, cycle_t *y) {
    pf_t f = font_of(d, MOY_UI_FONT_UI);
    int sc = tscale(d->s), chev = pm(d, MOY_UI_M_VALUE_ROW_CHEV, 1), gap = pm(d, MOY_UI_M_VALUE_ROW_GAP, 1);
    int lx = r->label.n || iconed(r) ? b.x + pad_of(d, r) + icon_run(d, r, b.h, gap) : b.x;
    int lw = r->label.n ? tw(&f, r->label.p, r->label.n, sc) + gap : 0;
    y->on = g->right - chev;
    int end = y->on - gap - d->fs, all = end - lx;
    y->label = lx + (lw < all / 2 ? lw : all / 2);
    y->room = end - y->label;
    y->w = tw(&f, r->value.p, r->value.n, sc);
    if (y->w > y->room) {
        int ell = 0;
        size_t k = moy_ui_cut_text(f.id, r->value.p, r->value.n, y->room, sc, &ell);
        y->w = k > 0 ? tw(&f, r->value.p, k, sc) + (ell ? tw(&f, moy_ui_dots(ell).p, 3, sc) : 0) : 0;
    }
    y->x = end - y->w;
    y->back = y->x - gap - d->fs - chev;
}

int32_t moy_ui_vrow_at(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, const moy_ui_vrow_t *r,
                       int x) {
    if (kind == MOY_UI_V_PICS) {
        for (int i = 0; i < r->n; i++) {
            moy_ui_box_t o = moy_ui_pics_tile(b, r->desk, r->fs, r->n, i);
            if (x >= o.x && x < o.x + o.w) {
                return i;
            }
        }
        return -1;
    }
    pd_t d;
    open_pd(s, &d, r->fs, r->desk);
    vgeo_t g;
    geo(&d, b, r, kind, &g);
    if (kind == MOY_UI_V_CYCLE) {
        // its back half reaches out past the chevron, a finger's width at
        // least, to the label; all the rest is on
        cycle_t y;
        cycle_geo(&d, b, r, &g, &y);
        int mid = (y.back + g.right) / 2, x0 = y.back - b.h / 2;
        x0 = x0 > mid - b.h ? mid - b.h : x0;
        x0 = x0 < y.label ? y.label : x0;
        x0 = x0 > y.back ? y.back : x0;     // (a long value's chevron stands by the label)
        return x >= x0 && x < mid ? 0 : 1;
    }
    if (kind == MOY_UI_V_SLIDER && (r->steps == 1 || r->steps == 2)) {
        int pitch, x0 = step_geo(&d, &g, r, &pitch);
        int32_t v = x < x0 ? r->lo : r->lo + 1 + (x - x0) / pitch;
        return v > r->hi ? r->hi : v;
    }
    if (kind == MOY_UI_V_SLIDER) {
        int dx = x - g.track.x;
        dx = dx < 0 ? 0 : dx > g.track.w ? g.track.w : dx;
        if (g.track.w <= 0 || r->hi <= r->lo) {
            return r->lo;
        }
        return r->lo + (int32_t)(((int64_t)dx * (r->hi - r->lo) + g.track.w / 2) / g.track.w);
    }
    for (int i = 0; i < r->n; i++) {
        moy_ui_box_t o;
        if (kind == MOY_UI_V_SEG) {
            pf_t f = font_of(&d, MOY_UI_FONT_CAPTION);
            o = seg_box(&d, &f, b, r, &g, i, tscale(s));
        } else if (kind == MOY_UI_V_TABS) {
            pf_t f = font_of(&d, MOY_UI_FONT_UI);
            o = tab_box(&d, &f, b, r, &g, i, tscale(s));
        } else if (kind == MOY_UI_V_SWATCH) {
            o = dot_box(b, r, &g, i);
            int h = (g.step - g.dot) / 2;
            o.x = (int16_t)(o.x - h);
            o.w = (int16_t)(o.w + 2 * h);
        } else {
            return -1;
        }
        if (x >= o.x && x < o.x + o.w) {
            return i;
        }
    }
    return -1;
}

static moy_ui_box_t on_card_mark(const pd_t *d, moy_ui_box_t b, int first, int last, int *flags,
                                 int *r);
// The keys a cap draws as a sign: the arrows, enter, the trackball rolled,
// the d-pad pressed left or right, and the trackball itself.
enum { SIGN_ENTER = 4, SIGN_BALL_LR = 5, SIGN_DPAD_LR = 6, SIGN_BALL = 7, SIGN_BKSP = 8,
       SIGNS = 9 };
static int key_sign(moy_ui_span_t k);

static void text_cut(pd_t *d, const pf_t *f, moy_ui_span_t t, int x, int y, int h, int room,
                     uint16_t c, int sc);

int moy_ui_vrow_tall_h(int desk, int fs) {
    return ((desk ? 28 : 20) + (desk ? 8 : 6) + 1) * fs;
}

int moy_ui_vrow(const moy_ui_sink_t *s, moy_ui_box_t b, int kind, int flags,
                const moy_ui_vrow_t *r) {
    pd_t d;
    open_pd(s, &d, r->fs, r->desk);
    const moy_ui_marks_t *m = moy_ui_marks();
    const moy_ui_mark_t *om = moy_ui_mark_of(MOY_UI_ITEM_ROW, MOY_UI_MS_ON);
    const moy_ui_mark_t *fm = moy_ui_mark_of(MOY_UI_ITEM_ROW, MOY_UI_MS_FOCUS);
    int sc = tscale(s);
    int on_card = r->card && !d.desk;
    int ink = on_card ? tok(&d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK)
                      : tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK);
    int dim = on_card ? tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_CHROME_INK_DIM)
                      : tok(&d, MOY_UI_T_CHROME_INK_DIM, MOY_UI_T_INK_DIM);
    int lab = ink, rowfill = -1, danger = -1;
    if (r->kind == MOY_UI_VROW_DANGER) {
        int di = ink_danger(&d);
        lab = ink = di >= 0 ? di : ink;
        danger = lab;
    }
    int mf = 0, mr = 0;
    moy_ui_box_t mb = on_card || d.desk ? on_card_mark(&d, b, r->first, 0, &mf, &mr) : b;
    int on = (flags & MOY_UI_F_ON) != 0;
    if (on && on_card && !r->first
        && (om->mark == MOY_UI_MK_INSET || om->mark == MOY_UI_MK_OUTLINE)) {
        // a selected frame takes the rule above the row as its top edge,
        // so its three pixels leave the row's text a pixel more room
        mb.y = (int16_t)(mb.y - d.fs);
        mb.h = (int16_t)(mb.h + d.fs);
    }
    if ((flags & MOY_UI_F_PRESSED) && !(flags & MOY_UI_F_DISABLED)) {
        // a finger held on the row: the part's own sunk step under it
        held_plate(s, &d, mb, mr, mf);
    }
    if (on) {
        // the selected row's mark, under its focus mark: on a fill the
        // whole row takes the fill's ink, its controls too
        int oi = current(s, &d, mb, mr, -1, MOY_UI_ITEM_ROW, mf);
        if (oi >= 0) {
            lab = ink = dim = oi;
        }
        if (om->mark == MOY_UI_MK_FILL && s->shown) {
            rowfill = moy_ui_mark_colour(s, MOY_UI_ITEM_ROW, MOY_UI_MS_ON);
        }
    }
    if (!(flags & MOY_UI_F_DISABLED) && kind != MOY_UI_V_TABS
        && moy_ui_skin_paint(s, mb, (flags & MOY_UI_F_FOCUS) ? MOY_UI_SKIN_FOCUS : MOY_UI_SKIN_BUTTON,
                             d.fs)) {
        // a game's skin: its button, or its focused one, the focus's ink
        if (flags & MOY_UI_F_FOCUS) {
            lab = ink = dim = tok(&d, MOY_UI_T_SELECTION_INK, MOY_UI_T_INK);
        }
    } else if (flags & MOY_UI_F_DISABLED) {
        lab = ink = dim = moy_ui_disabled() >= 0 ? moy_ui_disabled() : dim;
    } else if ((flags & MOY_UI_F_FOCUS) && kind == MOY_UI_V_TABS) {
        // a tab strip is a row of cells: its focus is the cell's mark on its
        // current tab, drawn with it
    } else if (flags & MOY_UI_F_FOCUS) {
        int mi = danger;
        moy_ui_focus_in(s, mb, MOY_UI_ITEM_ROW, mr,
                        mf | (danger >= 0 ? MOY_UI_MARK_DANGER : 0) | (on ? MOY_UI_MARK_BOTH : 0),
                        d.fs, NULL, &mi, 0);
        if (mi >= 0) {
            // the mark's ink: on a fill the whole row takes it, its
            // controls too, the fill's colour showing through them
            lab = ink = dim = mi;
            if (fm->mark == MOY_UI_MK_FILL) {
                rowfill = moy_ui_mark_colour(s, MOY_UI_ITEM_ROW, MOY_UI_MS_FOCUS);
            }
        }
    }
    int pad = pad_of(&d, r);
    moy_ui_vrow_t low;
    if (kind == MOY_UI_V_PICS && r->two) {
        // its label on a line of its own over the tiles, cut to the row
        pf_t f1 = font_of(&d, MOY_UI_FONT_UI);
        text_cut(&d, &f1, r->label, b.x + pad, b.y, b.h - moy_ui_pics_h(r->desk, d.fs), b.w - 2 * pad,
                 pal(&d, lab), sc);
        low = *r;
        low.label.n = 0;
        r = &low;
    }
    vgeo_t g;
    geo(&d, b, r, kind, &g);
    pf_t fl = font_of(&d, MOY_UI_FONT_UI), fv = font_of(&d, MOY_UI_FONT_CAPTION);
    int rh = (d.desk ? 28 : 20) * d.fs, bh = (d.desk ? 8 : 6) * d.fs;
    if (kind == MOY_UI_V_PROGRESS && b.h >= moy_ui_vrow_tall_h(d.desk, d.fs)) {
        // a progress row given room for it: its label and percent on a
        // line, the bar the width of the row under them
        int span = r->hi > r->lo ? r->hi - r->lo : 1;
        int pct = (int)((int64_t)100 * (r->v - r->lo) / span);
        char num[8];
        int n = 0;
        if (pct >= 100) {
            num[n++] = '1';
        }
        if (pct >= 10) {
            num[n++] = (char)('0' + (pct / 10) % 10);
        }
        num[n++] = (char)('0' + pct % 10);
        num[n++] = '%';
        int vw = 0;
        if (!r->steps) {
            vw = tw(&fv, (const uint8_t *)num, (size_t)n, sc);
            text(&d, &fv, (const uint8_t *)num, (size_t)n, b.x + b.w - vw, b.y, rh, pal(&d, dim),
                 sc);
        }
        if (r->label.n) {
            text_cut(&d, &fl, r->label, b.x, b.y, rh, b.w - vw - 8 * d.fs, pal(&d, lab), sc);
        }
        int ty = b.y + rh + (d.desk ? 2 : 1) * d.fs;
        uint16_t line = pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
        uint16_t dimc = pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK));
        uint16_t val_c = pal(&d, tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT));
        uint16_t rest = mix(line, dimc, 64);
        if (ratio_ge(val_c, rest, 3, 1)) {
            rrect(&d, b.x, ty, b.w, bh, bh / 2, 1, rest, 0, 0);
        } else {
            // a track the fill would not keep 3:1 against: an outline in
            // the dim ink on the ground (Contrast's)
            rrect(&d, b.x, ty, b.w, bh, bh / 2, 1, ground(&d), d.fs, dimc);
        }
        int fw = (int)((int64_t)b.w * (r->v - r->lo) / span);
        if (fw > 0) {
            rrect(&d, b.x, ty, fw > bh ? fw : bh, bh, bh / 2, 1,
                  pal(&d, tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT)), 0, 0);
        }
        return MOY_UI_OK;
    }
    // the ground the row's parts lie on: its card or its page, under a tint
    // its marks lay
    uint16_t rg = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    if (!on_card) {
        rg = ground(&d);
    }
    if (on && om->mark == MOY_UI_MK_TINT) {
        rg = plate_of(rg, pal(&d, moy_ui_mark_colour(s, MOY_UI_ITEM_ROW, MOY_UI_MS_ON)),
                      s->shown ? om->alpha : om->alpha * 6 / 10);
    }
    if ((flags & MOY_UI_F_FOCUS) && m->active && fm->mark == MOY_UI_MK_TINT) {
        rg = plate_of(rg, pal(&d, moy_ui_mark_colour(s, MOY_UI_ITEM_ROW, MOY_UI_MS_FOCUS)),
                      fm->alpha);
    }
    int right = g.right;
    int chev = pm(&d, MOY_UI_M_VALUE_ROW_CHEV, 1), gap = pm(&d, MOY_UI_M_VALUE_ROW_GAP, 1);
    int cy = b.y + (b.h - chevron_h(&d, chev)) / 2;
    uint16_t cink = pal(&d, ink), cdim = pal(&d, dim);
    switch (kind) {
        case MOY_UI_V_CYCLE: {
            cycle_t y;
            cycle_geo(&d, b, r, &g, &y);
            chevron(&d, y.on, cy, chev, 1, cdim);
            chevron(&d, y.back, cy, chev, -1, cdim);
            if (y.w > 0) {
                text_cut(&d, &fl, r->value, y.x, b.y, b.h, y.room, cink, sc);
            }
            right = y.back;
            break;
        }
        case MOY_UI_V_INFO:
        case MOY_UI_V_LINK: {
            int x = right;
            if (r->check && kind == MOY_UI_V_LINK) {
                int cs = (d.desk ? 14 : 12) * d.fs;
                x -= cs;
                if (r->check == 2) {
                    moy_ui_box_t cb = {(int16_t)x, (int16_t)(b.y + (b.h - cs) / 2), (int16_t)cs, (int16_t)cs};
                    moy_ui_icon_in(s, moy_ui_icon_slot((const uint8_t *)"check", 5),
                                   moy_ui_icon_glyph((const uint8_t *)"check", 5), cb,
                                   tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT), d.fs);
                }
                x -= gap;
            } else if (kind == MOY_UI_V_LINK && r->twin) {
                moy_ui_box_t tb;
                moy_ui_twin_box(b, d.fs, 0, &tb);
                twin_d(&d, tb);
                x = tb.x - gap;
            } else if (kind != MOY_UI_V_INFO && !moy_ui_skin_on(s)) {
                x -= chev;
                chevron(&d, x, cy, chev, 1, cdim);
                x -= gap;
            }
            if (r->tag.n > 0) {
                pf_t fc = font_of(&d, MOY_UI_FONT_CAPTION);
                x -= pill(&d, &fc, r->tag, x, b.y, b.h, 0, 0,
                          pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_INK_DIM)), cdim, 0)
                     + (r->value.n > 0 ? gap : 0);
            }
            // the value in the label's face and weight, set apart by its ink;
            // a key the hints draw as a sign, as the sign (no face's arrows)
            int sign = kind == MOY_UI_V_INFO && r->keys ? key_sign(r->value) : -1;
            if (sign >= 0 && sign <= SIGN_ENTER) {
                int kh = pm(&d, MOY_UI_M_VALUE_ROW_KEY, 1);
                int sw = sign == SIGN_ENTER ? kh + 3 * d.fs : kh;
                int ky = b.y + (b.h - kh) / 2;
                if (sign != SIGN_ENTER) {
                    // an arrow stands as tall as the value face's capitals,
                    // on their line: the letters beside it in the column
                    // ("F", "Ctrl C") are what it is read against
                    int top = ink_top(&fl), len, head;
                    kh = sw = (fl.ascent - top) * sc;
                    ky = b.y + moy_ui_fdiv(b.h - fl.line * sc, 2) + top * sc;
                    tall_size(kh / d.fs, sign, &len, &head);
                    if (len * d.fs > sw) {
                        sw = len * d.fs;
                    }
                }
                x -= sw;
                if (sign == SIGN_ENTER) {
                    enter_sign(&d, x, ky, sw, kh, cdim);
                } else {
                    arrow_sign(&d, x, ky, sw, kh, sign, 1, cdim);
                }
            } else {
                // a value wider than the room its label leaves (the label
                // keeps up to half the row) is cut with an ellipsis, and one
                // that shows none of itself so is left out; a link's, a
                // glimpse of what it opens or its column in a list, shows
                // whole or not at all: beside its whole label, or, within
                // a third of the row, with the label cut for it
                int lx = r->label.n || iconed(r) ? b.x + pad + icon_run(&d, r, b.h, gap) : b.x;
                int sig = 0;
                if (r->signal > 0) {
                    int sh;
                    moy_ui_signal_size(d.fs, d.desk ? MOY_UI_DESK : 0, &sig, &sh);
                    sig += 4 * d.fs;
                }
                int all = x - sig - lx;
                int lw = r->label.n ? tw(&fl, r->label.p, r->label.n, sc) + gap : 0;
                int vroom = all - (lw < all / 2 ? lw : all / 2);
                int vw = tw(&fl, r->value.p, r->value.n, sc);
                if (vw <= vroom && (kind != MOY_UI_V_LINK || lw + vw <= all || vw <= all / 3)) {
                    x -= vw;
                    text(&d, &fl, r->value.p, r->value.n, x, b.y, b.h, cdim, sc);
                } else if (kind != MOY_UI_V_LINK) {
                    int ell = 0;
                    size_t k = moy_ui_cut_text(fl.id, r->value.p, r->value.n, vroom, sc, &ell);
                    if (k > 0) {
                        vw = tw(&fl, r->value.p, k, sc) + (ell ? tw(&fl, moy_ui_dots(ell).p, 3, sc) : 0);
                        x -= vw;
                        text_cut(&d, &fl, r->value, x, b.y, b.h, vroom, cdim, sc);
                    }
                }
            }
            if (kind == MOY_UI_V_LINK && r->colours != NULL && r->n == 1) {
                // a link's colour (its fill): a chip a gap before its value
                int cs = (d.desk ? 14 : 8) * d.fs;
                x -= gap + cs;
                rrect(&d, x, b.y + (b.h - cs) / 2, cs, cs, 2 * d.fs, 1,
                      swatch(&d, colour_at(r->colours, 0)), d.fs,
                      pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_INK_DIM)));
            }
            if (r->signal > 0) {
                // the glyph a gap before the value, its foot a unit over the
                // value's baseline
                int sw, sh;
                moy_ui_signal_size(d.fs, d.desk ? MOY_UI_DESK : 0, &sw, &sh);
                x -= 4 * d.fs + sw;
                int base = b.y + moy_ui_fdiv(b.h - fl.line * sc, 2) + fl.ascent * sc;
                signal_d(&d, x, base - d.fs, r->signal - 1, rg);
            }
            right = x;
            break;
        }
        case MOY_UI_V_SEG:
            for (int i = r->n - 1; i >= 0; i--) {
                moy_ui_box_t o = seg_box(&d, &fv, b, r, &g, i, sc);
                moy_ui_span_t t = option(r->value, i);
                int c = dim;
                if (i == r->cur && rowfill >= 0) {
                    // on a row its focus mark fills, the current mark would
                    // be the plate's own colour: a pill in the mark's ink,
                    // its label in the plate's colour
                    rrect(&d, o.x, o.y, o.w, o.h, (d.desk ? 6 : 4) * d.fs, 1, cink, 0, 0);
                    c = rowfill;
                } else if (i == r->cur) {
                    c = current(s, &d, o, (d.desk ? 6 : 4) * d.fs, ink, MOY_UI_ITEM_CELL, 0);
                }
                int glyph, slot = opt_icon(r, i, &glyph), tx = o.x + g.gap / 2;
                if (slot >= 0 || glyph >= 0) {
                    // its icon before its word, a 16 px box at the scale, centred on the row
                    int side = 16 * d.fs;
                    icon_d(&d, slot, glyph, (moy_ui_box_t){(int16_t)tx, (int16_t)(b.y + (b.h - side) / 2),
                                                           (int16_t)side, (int16_t)side}, c);
                    tx += 18 * d.fs;
                }
                text(&d, &fv, t.p, t.n, tx, b.y, b.h, pal(&d, c), sc);
                right = o.x;
            }
            break;
        case MOY_UI_V_TABS:
            // from the left, in the label's face; the label is the row's id
            for (int i = 0; i < r->n; i++) {
                moy_ui_box_t o = tab_box(&d, &fl, b, r, &g, i, sc);
                moy_ui_span_t t = option(r->value, i);
                int c = dim;
                if (i == r->cur) {
                    int tr = (d.desk ? 6 : 4) * d.fs;
                    int air = b.y + moy_ui_mark_reach(MOY_UI_ITEM_CELL) * d.fs - o.y;
                    if (moy_ui_depth()->quiet && air > 0) {     // its focus ring inside the strip
                        o.y = (int16_t)(o.y + air);
                        o.h = (int16_t)(o.h - 2 * air);
                    }
                    c = current(s, &d, o, tr, lab, MOY_UI_ITEM_CELL, 0);
                    if ((flags & MOY_UI_F_FOCUS) && !(flags & MOY_UI_F_DISABLED)) {
                        int mi = -1;
                        moy_ui_focus_in(s, o, MOY_UI_ITEM_CELL, tr, MOY_UI_MARK_BOTH, d.fs, NULL,
                                        &mi, 0);
                        c = mi >= 0 ? mi : c;
                    }
                }
                int glyph, slot = opt_icon(r, i, &glyph), tx = o.x + g.gap / 2;
                if (slot >= 0 || glyph >= 0) {
                    // its icon before its word, as a seg's (a picture's box its caller fills)
                    int side = 16 * d.fs;
                    icon_d(&d, slot, glyph, (moy_ui_box_t){(int16_t)tx, (int16_t)(b.y + (b.h - side) / 2),
                                                           (int16_t)side, (int16_t)side}, c);
                }
                text(&d, &fl, t.p, t.n, tx + opt_icon_w(&d, r, i), b.y, b.h, pal(&d, c), sc);
            }
            return MOY_UI_OK;
        case MOY_UI_V_SWATCH: {
            // the row's ground: its focus plate, else its card or the page's
            uint16_t gnd = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
            if (rowfill >= 0) {
                gnd = pal(&d, rowfill);
            } else if (!on_card) {
                gnd = ground(&d);
            }
            // a dot in its ground's colour would be lost: then every dot of
            // the row wears a keyline in the row's ink
            int key = 0;
            for (int i = 0; i < r->n && !key; i++) {
                key = !apart(swatch(&d, colour_at(r->colours, i)), gnd);
            }
            for (int i = r->n - 1; i >= 0; i--) {
                moy_ui_box_t o = dot_box(b, r, &g, i);
                if (i == r->cur) {
                    // the current colour: a ring in the row's ink, the
                    // row's ground showing between it and the dot
                    int h = g.ring;
                    moy_ui_box_t c = {(int16_t)(o.x - h), (int16_t)(o.y - h),
                                      (int16_t)(o.w + 2 * h), (int16_t)(o.h + 2 * h)};
                    rrect(&d, c.x, c.y, c.w, c.h, c.w / 2, 0, 0, d.fs, cink);
                }
                rrect(&d, o.x, o.y, o.w, o.h, o.w / 2, 1, swatch(&d, colour_at(r->colours, i)),
                      key ? d.fs : 0, cink);
                right = o.x;
            }
            break;
        }
        case MOY_UI_V_PICS: {
            // the tiles' plates, the current one the selection's colour; their pictures are the
            // caller's, drawn over them
            uint16_t sel = pal(&d, tok(&d, MOY_UI_T_SELECTION, MOY_UI_T_ACCENT));
            uint16_t alt = pal(&d, tok(&d, MOY_UI_T_SURFACE_ALT, MOY_UI_T_SURFACE));
            for (int i = 0; i < r->n; i++) {
                moy_ui_box_t o = moy_ui_pics_tile(b, r->desk, d.fs, r->n, i);
                rrect(&d, o.x, o.y, o.w, o.h, 4 * d.fs, 1, i == r->cur ? sel : alt, 0, 0);
                if (i == 0) {
                    right = o.x;
                }
            }
            break;
        }
        case MOY_UI_V_TOGGLE: {
            int sw = pm(&d, MOY_UI_M_VALUE_ROW_SWITCH_W, 0), sh = pm(&d, MOY_UI_M_VALUE_ROW_SWITCH_H, 0);
            int x = right - sw, y = b.y + (b.h - sh) / 2, kn = sh - 2 * d.fs;
            int dk = dark(&d);
            uint16_t on_c = pal(&d, tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT));
            uint16_t off_c = pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
            off_c = rowfill >= 0 ? off_c : hold(off_c, rg, cdim);
            uint16_t track = r->cur ? on_c : off_c;
            // one knob in both states, the mode's white (the ink in a dark
            // one): the state is the track's; an On track it would not show
            // on takes the value's ink
            uint16_t knob = dk ? cink : moy_shape_wire(0xffff);
            if (r->cur && !apart(knob, track)) {
                knob = pal(&d, tok(&d, MOY_UI_T_VALUE_INK, MOY_UI_T_SURFACE));
            }
            // Off in the On track's colour reads as On: then Off is the
            // track's outline and an ink knob
            int hollow = !r->cur && (moy_ui_depth()->quiet || !apart(on_c, off_c));
            if (hollow) {
                knob = cink;
                track = moy_ui_depth()->quiet ? cdim : track;
            }
            if (rowfill >= 0) {     // on a filled row: On is a track in its ink, Off its outline
                hollow = !r->cur;
                track = cink;
                knob = r->cur ? pal(&d, rowfill) : cink;
            }
            if (flags & MOY_UI_F_DISABLED) {
                track = mix(track, pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL)), 128);
            }
            if (moy_ui_skin_on(s)) {
                x = right + gap;    // a game's skin: the word alone says the state
            } else if (hollow) {
                rrect(&d, x, y, sw, sh, sh / 2, 0, 0, d.fs, track);
            } else {
                rrect(&d, x, y, sw, sh, sh / 2, 1, track, 0, 0);
            }
            if (!moy_ui_skin_on(s)) {
                rrect(&d, r->cur ? x + sw - d.fs - kn : x + d.fs, y + d.fs, kn, kn, kn / 2, 1, knob,
                      0, 0);
            }
            const uint8_t *word = (const uint8_t *)moy_str(r->cur ? MOY_S_UI_ON : MOY_S_UI_OFF);
            size_t wn = strlen((const char *)word);
            int ww = tw(&fv, word, wn, sc);
            right = x - gap - ww;
            text_t(&d, &fv, 1, word, wn, right, b.y, b.h, cdim, sc);
            break;
        }
        case MOY_UI_V_PROGRESS:
        case MOY_UI_V_SLIDER: {
            moy_ui_box_t t = g.track;
            int dk = dark(&d);
            uint16_t line = pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
            uint16_t base = dk ? line : mix(line, pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK)),
                                            90);
            int still = moy_ui_depth()->quiet && !(flags & (MOY_UI_F_FOCUS | MOY_UI_F_PRESSED));
            uint16_t val_c = rowfill >= 0 || still ? cink : pal(&d, tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT));
            if (rowfill >= 0) {
                base = cink;        // on a filled row the rest is the track's outline
            } else {
                base = hold(moy_ui_depth()->quiet ? rule_ink(&d) : base, rg, cdim);
            }
            // the rest of the track in the value's colour reads as filled:
            // then it is the track's outline
            int hollow = !apart(base, val_c);
            int span = r->hi > r->lo ? r->hi - r->lo : 1;
            if (kind == MOY_UI_V_SLIDER && (r->steps == 1 || r->steps == 2)) {
                int pitch, x0 = step_geo(&d, &g, r, &pitch);
                int sw = pitch - 2 * d.fs, sh = 8 * d.fs, sy = b.y + (b.h - sh) / 2;
                uint16_t on = (flags & MOY_UI_F_DISABLED) ? cdim : val_c;
                sw = sw > 1 ? sw : 1;
                for (int i = 0; i < span; i++) {
                    if (i < r->v - r->lo) {
                        fill(&d, x0 + i * pitch, sy, sw, sh, on);
                    } else if (r->steps == 2 && rowfill < 0) {
                        fill(&d, x0 + i * pitch, sy, sw, sh,           // a meter's rest: the rules' line
                             moy_ui_depth()->quiet ? base : line);
                    } else if (hollow) {
                        rrect(&d, x0 + i * pitch, sy, sw, sh, 0, 0, 0, d.fs, base);
                    } else {
                        fill(&d, x0 + i * pitch, sy, sw, sh, base);
                    }
                }
                right = x0;
                break;
            }
            int fw = (int)((int64_t)t.w * (r->v - r->lo) / span);
            if (kind == MOY_UI_V_SLIDER && r->steps == 3 && moy_ui_depth()->seek) {
                seek_bar(&d, b, t, fw, (flags & MOY_UI_F_DISABLED) ? cdim : val_c, base,
                         (flags & MOY_UI_F_DISABLED) ? cdim : cink);
            } else {
            if (hollow) {
                rrect(&d, t.x, t.y, t.w, t.h, d.fs, 0, 0, d.fs, base);
            } else {
                rrect(&d, t.x, t.y, t.w, t.h, d.fs, 1, base, 0, 0);
            }
            rrect(&d, t.x, t.y, fw, t.h, d.fs, 1, (flags & MOY_UI_F_DISABLED) ? cdim : val_c, 0,
                  0);
            }
            int kw = 7 * d.fs, kh = 9 * d.fs;
            if (kind == MOY_UI_V_SLIDER && r->steps == 3 && moy_ui_depth()->seek) {
                kw = 0;                 // seek_bar() drew it
            } else if (kind == MOY_UI_V_SLIDER) {
                rrect(&d, t.x + fw - kw / 2, t.y + t.h / 2 - kh / 2, kw, kh, 2 * d.fs, 1,
                      dk ? cink : val_c, 0, 0);
            } else {
                kw = 0;
            }
            if (kind == MOY_UI_V_SLIDER && r->steps == 3) {
                // a seek bar: no number; its texts at the track's two ends
                // in the value's face, the row's own label not drawn
                moy_ui_span_t a, z;
                seek_ends(r->label, &a, &z);
                text(&d, &fv, a.p, a.n, b.x + pad, b.y, b.h, cdim, sc);
                text(&d, &fv, z.p, z.n, b.x + b.w - pad - tw(&fv, z.p, z.n, sc), b.y, b.h, cdim,
                     sc);
                return MOY_UI_OK;
            }
            char num[12];
            int n = 0;
            {
                int32_t v = kind == MOY_UI_V_SLIDER ? r->v
                            : (int32_t)((int64_t)100 * (r->v - r->lo) / span);
                char tmp[12];
                int k = 0, neg = v < 0;
                uint32_t u = neg ? (uint32_t)(-(int64_t)v) : (uint32_t)v;
                do {
                    tmp[k++] = (char)('0' + u % 10u);
                    u /= 10u;
                } while (u);
                if (neg) {
                    num[n++] = '-';
                }
                while (k) {
                    num[n++] = tmp[--k];
                }
            }
            if (kind == MOY_UI_V_PROGRESS) {
                num[n++] = '%';
            }
            int vw = tw(&fv, (const uint8_t *)num, (size_t)n, sc);
            right = t.x - gap - kw / 2 - vw;
            text(&d, &fv, (const uint8_t *)num, (size_t)n, right, b.y, b.h, cdim, sc);
            break;
        }
        default:
            break;
    }
    int tx = b.x + pad;
    if (r->pic != NULL) {
        int side = icon_side(&d, r, b.h);
        *r->pic = (moy_ui_box_t){(int16_t)tx, (int16_t)(b.y + moy_ui_fdiv(b.h - side, 2)), (int16_t)side, (int16_t)side};
        tx += icon_run(&d, r, b.h, gap);
    } else if (iconed(r)) {
        int side = 16 * d.fs;
        moy_ui_box_t ib = {(int16_t)tx, (int16_t)(b.y + moy_ui_fdiv(b.h - side, 2)),
                           (int16_t)side, (int16_t)side};
        // a focus that took a danger row's label off its red (red on the
        // mark would not read as text) leaves the icon in it where the red
        // holds 3:1 on the mark: the row still says that it destroys
        int ic = lab;
        if (danger >= 0 && lab != danger && (flags & MOY_UI_F_FOCUS)
            && !(flags & MOY_UI_F_DISABLED)
            && ratio_ge(pal(&d, danger), rowfill >= 0 ? pal(&d, rowfill) : rg, 3, 1)) {
            ic = danger;
        }
        if (icon_d(&d, r->icon_slot, r->icon_glyph, ib, ic)) {
            tx += side + pm(&d, MOY_UI_M_VALUE_ROW_GAP, 1);
        }
    }
    int room = right - gap - tx;
    if (r->label.n && room > 0) {
        text_cut(&d, &fl, r->label, tx, b.y, b.h, room, pal(&d, lab), sc);
    }
    return MOY_UI_OK;
}

int moy_ui_vrow_label_w(const moy_ui_sink_t *s, moy_ui_box_t b, const moy_ui_vrow_t *r) {
    pd_t d;
    open_pd(s, &d, r->fs, r->desk);
    int gap = pm(&d, MOY_UI_M_VALUE_ROW_GAP, 1);
    int icon = icon_run(&d, r, b.h, gap);
    return b.w - 2 * pad_of(&d, r) - gap - icon;
}

int moy_ui_vrow_w(const moy_ui_sink_t *s, int kind, const moy_ui_vrow_t *r) {
    pd_t d;
    open_pd(s, &d, r->fs, r->desk);
    int sc = tscale(s);
    pf_t fl = font_of(&d, MOY_UI_FONT_UI);
    int gap = pm(&d, MOY_UI_M_VALUE_ROW_GAP, 1);
    int w = 2 * pad_of(&d, r) + gap;
    w += icon_run(&d, r, 0, gap);
    if (kind == MOY_UI_V_SEG) {
        // its options as seg_box sets them from the right, its label's room
        vgeo_t g;
        pf_t fv = font_of(&d, MOY_UI_FONT_CAPTION);
        geo(&d, (moy_ui_box_t){0, 0, 0, 0}, r, kind, &g);
        w += r->label.n ? tw(&fl, r->label.p, r->label.n, sc) : -gap;
        for (int j = 0; j < r->n; j++) {
            moy_ui_span_t o = option(r->value, j);
            w += tw(&fv, o.p, o.n, sc) + opt_icon_w(&d, r, j) + g.gap + (j ? (d.desk ? 4 : 2) * d.fs : 0);
        }
        return w;
    }
    w += tw(&fl, r->label.p, r->label.n, sc) + tw(&fl, r->value.p, r->value.n, sc);
    if (kind == MOY_UI_V_LINK) {
        w += pm(&d, MOY_UI_M_VALUE_ROW_CHEV, 1) + gap;
    }
    return w;
}


// Text across x..x+w in the rows y..y+h, cut to `room` with an ellipsis
// (moy_ui_cut_text): centred where `align` is 1, at the end where 2.
static void aligned_cut(pd_t *d, const pf_t *f, moy_ui_span_t t, int x, int w, int y, int h,
                        int room, uint16_t c, int sc, int align) {
    int ell = 0;
    size_t k = moy_ui_fit(f->id, t, room, sc, &ell);
    int tw_ = tw(f, t.p, k, sc) + (ell ? tw(f, moy_ui_dots(ell).p, 3, sc) : 0);
    int tx = x + (align == 2 ? w - tw_ : (w - tw_) / 2);
    int at = text(d, f, t.p, k, tx, y, h, c, sc);
    if (ell) {
        text(d, f, moy_ui_dots(ell).p, 3, tx + at, y, h, c, sc);
    }
}

// Text centred across x..x+w.
static void centred_cut(pd_t *d, const pf_t *f, moy_ui_span_t t, int x, int w, int y, int h,
                        int room, uint16_t c, int sc) {
    aligned_cut(d, f, t, x, w, y, h, room, c, sc, 1);
}

// -- cards (ui.card) -------------------------------------------------------------------

// The card's picture radius at the scale, under the depth's card radius.
static int card_r(const pd_t *d) {
    const moy_ui_depth_t *dp = moy_ui_depth();
    int r = pm(d, MOY_UI_M_VALUE_ROW_CARD_R, 1), cr = dp->card_r * d->fs;
    return cr < r ? cr : r;
}

// The colour index a tone's text takes on the page's ground (MOY_UI_TONE_*).
static int tone_ink(const pd_t *d, int tone) {
    if (d->s->pale) {
        return MOY_UI_PALE_INK;
    }
    if (tone == MOY_UI_TONE_DIM) {
        return d->card ? tok(d, MOY_UI_T_INK_DIM, MOY_UI_T_CHROME_INK_DIM)
                       : tok(d, MOY_UI_T_CHROME_INK_DIM, MOY_UI_T_INK_DIM);
    }
    if (tone == MOY_UI_TONE_VALUE) {
        return tok(d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);
    }
    if (tone == MOY_UI_TONE_DANGER) {
        moy_ui_btn_style_t bs;
        if (moy_ui_danger_ink() >= 0) {
            return moy_ui_danger_ink();
        }
        if (moy_ui_button_style(d->look, MOY_UI_K_BUTTON_DANGER, MOY_UI_REST, -1, &bs)
                == MOY_UI_OK
            && bs.c[1] >= 0) {
            return bs.c[1];
        }
        return tok(d, MOY_UI_T_DANGER, MOY_UI_T_INK);
    }
    return d->card ? tok(d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK)
                   : tok(d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK);
}

// A card's title line centred across x..x+w, icon `lead` (-1 none) in ink `li` before it.
static void card_title(pd_t *d, const pf_t *f, moy_ui_span_t t, int x, int w, int y, int h,
                       int room, uint16_t c, int sc, int lead, int lead_glyph, int li) {
    int side = 16 * d->fs, gap = 4 * d->fs;
    if ((lead < 0 && lead_glyph < 0) || room <= side + gap) {
        centred_cut(d, f, t, x, w, y, h, room, c, sc);
        return;
    }
    int ell = 0;
    size_t k = moy_ui_fit(f->id, t, room - side - gap, sc, &ell);
    int tw_ = tw(f, t.p, k, sc) + (ell ? tw(f, moy_ui_dots(ell).p, 3, sc) : 0);
    int ix = x + (w - side - gap - tw_) / 2;
    moy_ui_box_t ib = {(int16_t)ix, (int16_t)(y + moy_ui_fdiv(h - side, 2)), (int16_t)side,
                       (int16_t)side};
    icon_d(d, lead, lead_glyph, ib, li);
    int at = text(d, f, t.p, k, ix + side + gap, y, h, c, sc);
    if (ell) {
        text(d, f, moy_ui_dots(ell).p, 3, ix + side + gap + at, y, h, c, sc);
    }
}

// Where a card's line `t`, wider than `room`, breaks: at its last word that fits (the space's
// index), 0 where it fits whole or no word does.
static size_t card_break(const pf_t *f, moy_ui_span_t t, int room, int sc) {
    size_t at = 0;
    if (t.n && tw(f, t.p, t.n, sc) > room) {
        for (size_t i = 1; i < t.n; i++) {
            if (t.p[i] == ' ' && tw(f, t.p, i, sc) <= room) {
                at = i;
            }
        }
    }
    return at;
}

// A card's sub line holds this many lines at most, broken at its words.
#define CARD_SUB_LINES 4

// Line `t` broken at its words into the lines `room` holds, at most `most`: each line's end
// into `ends` (a space's index, the last line's `t.n`); how many lines.
static int card_lines(const pf_t *f, moy_ui_span_t t, int room, int sc, uint16_t *ends, int most) {
    int n = 0;
    size_t from = 0, at;
    while (n < most - 1
           && (at = card_break(f, (moy_ui_span_t){t.p + from, (uint16_t)(t.n - from)}, room, sc))) {
        ends[n++] = (uint16_t)(from + at);
        from += at + 1;
    }
    ends[n++] = t.n;
    return n;
}

int moy_ui_card(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_box_t pic, int lw,
                moy_ui_span_t title, moy_ui_span_t sub, int flags, int fs, int desk, int tone,
                int lead, int lead_glyph, moy_ui_box_t *content, uint16_t *gnd) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    const moy_ui_marks_t *m = moy_ui_marks();
    const moy_ui_mark_t *om = moy_ui_mark_of(MOY_UI_ITEM_CARD, MOY_UI_MS_ON);
    int r = card_r(&d);
    uint16_t gc = ground(&d);
    // a solid ON fill (Contrast's) inverts the labels on it; behind, it is
    // its outline and the ground stays
    int solid = moy_ui_mark_solid(MOY_UI_ITEM_CARD);
    int cur_ink = -1;
    if (flags & MOY_UI_F_ON) {
        int pr = pm(&d, MOY_UI_M_VALUE_ROW_PLATE_R, 1);
        cur_ink = current(s, &d, b, pr, -1, MOY_UI_ITEM_CARD, 0);
        int oc = moy_ui_mark_colour(s, MOY_UI_ITEM_CARD, MOY_UI_MS_ON);
        if (om->mark == MOY_UI_MK_TINT && oc >= 0) {
            gc = mix(gc, pal(&d, oc), s->shown ? om->alpha : om->alpha * 6 / 10);
        } else if (solid && s->shown && oc >= 0) {
            gc = pal(&d, oc);
        }
    }
    *content = pic;
    if ((flags & MOY_UI_F_FOCUS) && m->active) {
        // on a solid ON plate its focus colour does not clear (Contrast Dark's yellow on
        // white), the ring goes round the plate, on the ground
        int mi = -1, fc = moy_ui_mark_colour(s, MOY_UI_ITEM_CARD, MOY_UI_MS_FOCUS);
        int oc = moy_ui_mark_colour(s, MOY_UI_ITEM_CARD, MOY_UI_MS_ON);
        int round = (flags & MOY_UI_F_ON) && solid && s->shown && oc >= 0 && fc >= 0;
        if (round) {
            int32_t la = moy_theme_lum_of(fc), lb = moy_theme_lum_of(oc);
            round = (la > lb ? la : lb) + 500 < 3 * ((la > lb ? lb : la) + 500);
        }
        if (round) {
            moy_ui_focus_in(s, b, MOY_UI_ITEM_CARD, pm(&d, MOY_UI_M_VALUE_ROW_PLATE_R, 1), 0, d.fs, NULL, &mi, 0);
        } else {
            moy_ui_focus_in(s, pic, MOY_UI_ITEM_CARD, r, 0, d.fs, content, &mi, 0);
        }
    }
    *gnd = gc;
    // the title and the sub line, centred in the band under the picture
    int sc = tscale(s);
    int th = pm(&d, MOY_UI_M_VALUE_ROW_CARD_TITLE, 1);
    int y = pic.y + pic.h + pm(&d, MOY_UI_M_VALUE_ROW_CARD_TOP, 1) / 2;
    int room = lw - 2 * d.fs;
    int ink = tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK);
    int dim = tok(&d, MOY_UI_T_CHROME_INK_DIM, MOY_UI_T_INK_DIM);
    if ((flags & MOY_UI_F_ON) && solid && s->shown && cur_ink >= 0) {
        ink = dim = cur_ink;
        room = b.w - 2 * d.fs;          // labels inked for the fill stay on it
    }
    if (tone != MOY_UI_TONE_INK && tone != MOY_UI_TONE_DIM && tone != MOY_UI_TONE_LOCKED
        && dim != ink) {
        dim = tone_ink(&d, tone);
        if (!sub.n && tone == MOY_UI_TONE_VALUE) {
            ink = dim;                  // a card with no sub line: its title takes the tone
        }
    }
    pf_t ft = font_of(&d, MOY_UI_FONT_UI), fsub = font_of(&d, MOY_UI_FONT_CAPTION);
    int sh = fsub.line * sc + 4 * d.fs;
    // on the handheld the sub line sits under the title's line, a desk's a
    // band below it, as does a large group's, whose letters fill the line
    int sy = y + th - d.fs - (d.desk || s->large ? 0 : 4 * d.fs);
    // a title wider than its band breaks at its last word that fits, onto a
    // second line, where the card's foot holds the line and the sub under it
    size_t head = title.n;
    int tl = th - (d.desk ? 4 : 2) * d.fs;   // the second line's step
    if ((flags & MOY_UI_F_WRAP) && title.n && room > 0 && tw(&ft, title.p, title.n, sc) > room
        && sy + tl + (sub.n ? 2 * d.fs + fsub.ascent * sc : 0) <= b.y + b.h) {
        head = card_break(&ft, title, room, sc);
    }
    if (head > 0 && head < title.n) {
        moy_ui_span_t a = {title.p, (uint16_t)head};
        moy_ui_span_t z = {title.p + head + 1, (uint16_t)(title.n - head - 1)};
        card_title(&d, &ft, a, b.x, b.w, y, th, room, pal(&d, ink), sc, lead, lead_glyph, dim);
        centred_cut(&d, &ft, z, b.x, b.w, y + tl, th, room, pal(&d, ink), sc);
        sy += tl;
    } else if (title.n && room > 0) {
        card_title(&d, &ft, title, b.x, b.w, y, th, room, pal(&d, ink), sc, lead, lead_glyph, dim);
    }
    if (sub.n && room > 0 && sy + 2 * d.fs + fsub.ascent * sc <= b.y + b.h) {  // where the foot holds it
        // a sub line wider than the band breaks at its words, line under line, where the foot
        // holds them all
        uint16_t ends[CARD_SUB_LINES];
        int n = flags & MOY_UI_F_WRAP ? card_lines(&fsub, sub, room, sc, ends, CARD_SUB_LINES) : 1;
        int sl = fsub.line * sc;
        if (n == 1 || sy + (n - 1) * sl + 2 * d.fs + fsub.ascent * sc > b.y + b.h) {
            centred_cut(&d, &fsub, sub, b.x, b.w, sy, sh, room, pal(&d, dim), sc);
        } else {
            for (int i = 0, from = 0; i < n; from = ends[i++] + 1) {
                moy_ui_span_t l = {sub.p + from, (uint16_t)(ends[i] - from)};
                centred_cut(&d, &fsub, l, b.x, b.w, sy + i * sl, sh, room, pal(&d, dim), sc);
            }
        }
    }
    return MOY_UI_OK;
}

int moy_ui_card_wrap(const moy_ui_sink_t *s, int bw, moy_ui_span_t title, moy_ui_span_t sub,
                     int fs, int desk) {
    pd_t d;
    fill_pd(s, &d, fs, desk);
    int sc = tscale(s);
    pf_t ft = font_of(&d, MOY_UI_FONT_UI), fsub = font_of(&d, MOY_UI_FONT_CAPTION);
    int room = bw - 2 * d.fs;
    if (room <= 0) {
        return 0;
    }
    int tall = card_break(&ft, title, room, sc)
                   ? pm(&d, MOY_UI_M_VALUE_ROW_CARD_TITLE, 1) - (d.desk ? 4 : 2) * d.fs : 0;
    uint16_t ends[CARD_SUB_LINES];
    int lines = sub.n ? card_lines(&fsub, sub, room, sc, ends, CARD_SUB_LINES) : 1;
    return tall + (lines - 1) * fsub.line * sc;
}

// The integer square root of v.
static int isqrt(int32_t v) {
    int32_t x = 0, bit = 1 << 30;
    while (bit > v) {
        bit >>= 2;
    }
    while (bit) {
        if (v >= x + bit) {
            v -= x + bit;
            x = (x >> 1) + bit;
        } else {
            x >>= 1;
        }
        bit >>= 2;
    }
    return (int)x;
}

// The pixels of box c's corners outside radius r, blended toward `g` by how
// much of each lies outside the arc.
static void corners(pd_t *d, moy_ui_box_t c, int r, uint16_t g) {
    r = moy_ui_corner(r);
    if (r <= 0) {
        return;
    }
    moy_text_target_t *t = &d->t;
    for (int k = 0; k < 4; k++) {
        int right = k == 1 || k == 2, bottom = k >= 2;
        int left = (right ? c.x + c.w - r : c.x) - t->cam_x;
        for (int j = 0; j < r; j++) {
            int y = (bottom ? c.y + c.h - 1 - j : c.y + j) - t->cam_y;
            if (y < t->cy0 || y >= t->cy1 || left >= t->cx1 || left + r <= t->cx0) {
                continue;
            }
            for (int i = 0; i < r; i++) {
                // the pixel's centre from the arc's centre, in sixteenths
                int dx = (r - i) * 16 - 8, dy = (r - j) * 16 - 8;
                int dist = isqrt(dx * dx + dy * dy);
                int out = dist - (r * 16 - 8);  // past the arc, in sixteenths
                if (out <= 0) {
                    continue;
                }
                int k255 = out >= 16 ? 255 : out * 255 / 16;
                int x = (right ? c.x + c.w - 1 - i : c.x + i) - t->cam_x;
                if (x < t->cx0 || x >= t->cx1) {
                    continue;
                }
                uint16_t *p = &t->px[(size_t)y * (size_t)t->dw + (size_t)x];
                *p = mix(*p, g, k255);
            }
        }
    }
    d->row->st[MOY_ST_N_FILL]++;
}

int moy_ui_card_end(const moy_ui_sink_t *s, moy_ui_box_t pic, moy_ui_box_t content, int flags,
                    uint16_t gnd, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int r = card_r(&d);
    corners(&d, content, r, gnd);
    rrect(&d, content.x, content.y, content.w, content.h, r, 0, 0, d.fs,
          pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE)));
    if ((flags & MOY_UI_F_FOCUS) && moy_ui_sink_marks(s)) {
        int mi = -1;
        moy_ui_focus_in(s, pic, MOY_UI_ITEM_CARD, r, MOY_UI_MARK_AFTER, d.fs, NULL, &mi, 0);
    }
    return MOY_UI_OK;
}

int moy_ui_card_badge(const moy_ui_sink_t *s, moy_ui_box_t content, int slot, int glyph,
                      int tone, uint16_t gnd, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    moy_text_target_t *t = &d.t;
    if (tone == MOY_UI_TONE_DANGER || tone == MOY_UI_TONE_DIM) {
        // the cover veiled: what the console cannot take stands back
        for (int y = content.y; y < content.y + content.h; y++) {
            int ty = y - t->cam_y;
            if (ty < t->cy0 || ty >= t->cy1) {
                continue;
            }
            for (int x = content.x; x < content.x + content.w; x++) {
                int tx = x - t->cam_x;
                if (tx >= t->cx0 && tx < t->cx1) {
                    uint16_t *p = &t->px[(size_t)ty * (size_t)t->dw + (size_t)tx];
                    *p = mix(*p, gnd, 140);
                }
            }
        }
        d.row->st[MOY_ST_N_FILL]++;
    }
    if (tone == MOY_UI_TONE_LOCKED && slot < 0 && glyph < 0) {
        static const uint8_t lock[] = "lock";
        slot = moy_ui_icon_slot(lock, 4);
        glyph = moy_ui_icon_glyph(lock, 4);
    }
    if (slot < 0 && glyph < 0) {
        return MOY_UI_OK;
    }
    int dd = (d.desk ? 26 : 18) * d.fs, o = (d.desk ? 16 : 11) * d.fs;
    moy_ui_box_t disc = {(int16_t)(content.x + content.w - o - dd / 2),
                         (int16_t)(content.y + o - dd / 2), (int16_t)dd, (int16_t)dd};
    moy_ui_soft(s, disc, dd / 2, 102);
    uint16_t df = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    int ring = 0;
    uint16_t rc = 0;
    if (tone == MOY_UI_TONE_LOCKED && dark(&d)) {
        // the veiled tile is dark too: a raised disc, ringed
        ring = d.fs;
        if (solid_marks()) {
            df = ground(&d);
            rc = pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK));
        } else {
            df = pal(&d, tok(&d, MOY_UI_T_SURFACE_ALT, MOY_UI_T_SURFACE));
            rc = mix(pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE)),
                     pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK)), 140);
        }
    }
    rrect(&d, disc.x, disc.y, disc.w, disc.h, dd / 2, 1, df, ring, rc);
    icon_d(&d, slot, glyph, disc,
           tone == MOY_UI_TONE_DANGER ? tone_ink(&d, tone) : tone_ink(&d, MOY_UI_TONE_VALUE));
    return MOY_UI_OK;
}

int moy_ui_card_blank(const moy_ui_sink_t *s, moy_ui_box_t content, int slot, int glyph,
                      int tone, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int v = tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);
    uint16_t surf = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    int solid = solid_marks();
    // a look of rules has no plate: its glyph stands on the paper
    uint16_t tile = moy_ui_depth()->card_rules ? surf : mix(surf, pal(&d, v), dark(&d) ? 77 : 46);
    if (tone == MOY_UI_TONE_LOCKED) {
        int dis = moy_ui_disabled();
        v = dis >= 0 ? dis : tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK);
        if (solid) {
            tile = ground(&d);
            v = tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK);
        } else if (dark(&d)) {
            tile = mix(pal(&d, tok(&d, MOY_UI_T_SURFACE_ALT, MOY_UI_T_SURFACE)), ground(&d), 128);
        } else {
            tile = pal(&d, tok(&d, MOY_UI_T_SUNK, MOY_UI_T_SURFACE));
        }
    } else if (solid) {
        tile = pal(&d, v);
        v = tok(&d, MOY_UI_T_VALUE_INK, MOY_UI_T_PANEL);
    }
    fill(&d, content.x, content.y, content.w, content.h, tile);
    if (tone == MOY_UI_TONE_LOCKED && solid) {
        rrect(&d, content.x, content.y, content.w, content.h, card_r(&d), 0, 0, 2 * d.fs,
              pal(&d, v));
    }
    uint32_t f24 = moy_ui_icon_font(1), f16 = moy_ui_icon_font(0);
    uint32_t font = f24 ? f24 : f16;
    int half = (content.w < content.h ? content.w : content.h) / 2;
    if (slot >= 0 && font && !d.run && !d.s->cart) {
        if (font == f24 && half < 24 && f16) {
            font = f16;
        }
        int size = font == f24 ? 24 : 16;
        int sc = half / size > 1 ? half / size : 1;
        int side = size * sc;
        moy_text_glyph(&d.t, font, MOY_UI_ICON_FIRST + slot, content.x + (content.w - side) / 2,
                       content.y + (content.h - side) / 2, pal(&d, v), sc);
        d.row->st[MOY_ST_N_TEXT]++;
        return MOY_UI_OK;
    }
    icon_d(&d, slot, glyph, content, v);
    return MOY_UI_OK;
}

int moy_ui_tile(const moy_ui_sink_t *s, moy_ui_box_t b, int slot, int glyph, int tone, int r,
                int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    uint16_t surf = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    moy_ui_card_blank(s, b, slot, glyph, tone, fs, desk);
    corners(&d, b, r * d.fs, surf);
    if (tone == MOY_UI_TONE_LOCKED) {
        moy_ui_card_badge(s, b, -1, -1, tone, surf, fs, desk);
    }
    return MOY_UI_OK;
}

// The confetti's MOY64 colours: red, yellow, green, blue, pink, orange.
static const uint8_t s_confetti[6] = {8, 10, 11, 12, 14, 9};

// A banner's card (the unlock's, a badge's): its tile, `head` over `name`,
// centred on `cx` with its top at `y`, else (y < 0) its foot at `foot`. A
// badge's (`badge`) is ringed in the accent, a slanted shine crossing it
// `shine` (1..254) of the way over (0 or 255 none); `burst` the confetti.
static int banner_card(const moy_ui_sink_t *s, int cx, int y, int foot, moy_ui_span_t head,
                       moy_ui_span_t name, int slot, int glyph, int burst, int shine, int badge,
                       int fs, int desk, moy_ui_box_t *out) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s);
    pf_t fh = font_of(&d, MOY_UI_FONT_CAPTION), fn = font_of(&d, MOY_UI_FONT_TITLE);
    int n = (d.desk ? 44 : 32) * d.fs, pad = (d.desk ? 10 : 6) * d.fs;
    int hw = tw(&fh, head.p, head.n, sc), nw = tw(&fn, name.p, name.n, sc);
    int w = (hw > nw ? hw : nw) + n + 3 * pad + (d.desk ? 14 : 10) * d.fs;
    if (w > d.t.dw - 16 * d.fs) {
        w = d.t.dw - 16 * d.fs;         // kept on the glass, its lines cut to it
    }
    int h = n + 2 * pad;
    if (y < 0) {
        y = foot - h;
    }
    moy_ui_box_t b = {(int16_t)(cx - w / 2), (int16_t)y, (int16_t)w, (int16_t)h};
    if (out != NULL) {
        *out = b;
    }
    if (burst > 0) {
        // a secret's: square bits in the MOY64 colours bursting from the
        // banner's edges, `burst` (0..255) of the way out
        int bx = b.x + b.w / 2, by = b.y + b.h / 2;
        for (int k = 0; k < 34; k++) {
            int ang = (k * 2458) % 6283;        // k times the golden angle, in milliradians
            int reach = (6 + (k * 7) % 12) * d.fs * burst / 255;
            // cos and sin by the parabola (within 6%), on [-pi, pi]
            int a = ang > 3141 ? ang - 6283 : ang;
            int sn = (4 * a * (3141 - (a < 0 ? -a : a))) / 9870;   // sin * 1000
            int ac = a + 1571 > 3141 ? a + 1571 - 6283 : a + 1571;
            int cs = (4 * ac * (3141 - (ac < 0 ? -ac : ac))) / 9870;
            int ex = bx + cs * (b.w / 2 + reach) / 1000;
            int ey = by + sn * (b.h / 2 + reach * 4 / 5) / 1000;
            int dd = (k % 3 ? 3 : 2) * d.fs;
            fill(&d, ex - dd / 2, ey - dd / 2, dd, dd, pal(&d, s_confetti[k % 6]));
        }
    }
    moy_ui_modal(s, b, (moy_ui_span_t){NULL, 0}, fs, desk, 0);
    uint16_t accent = pal(&d, tok(&d, MOY_UI_T_ACCENT, MOY_UI_T_VALUE));
    if (badge && shine > 0 && shine < 255) {
        // the shine: a band leaning right, the accent's tint over the card
        // with a brighter core, swept from left to right, kept off the
        // card's rounded corners and its ring
        int r = moy_ui_modal_round(fs, desk), band = 14 * d.fs, core = 3 * d.fs;
        uint16_t surf = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
        uint16_t soft = mix(surf, accent, dark(&d) ? 64 : 40), hot = mix(surf, accent, dark(&d) ? 128 : 84);
        int lo = b.x + 2 * d.fs, hi = b.x + b.w - 2 * d.fs;
        int x0 = b.x - band - b.h / 2 + (b.w + band + b.h) * shine / 255;
        for (int yy = b.y + r; yy < b.y + b.h - r; yy++) {
            int x = x0 + (b.y + b.h - yy) / 2;
            int a = x < lo ? lo : x, e = x + band > hi ? hi : x + band;
            if (e > a) {
                fill(&d, a, yy, e - a, 1, soft);
            }
            int ca = x + (band - core) / 2, ce = ca + core;
            ca = ca < lo ? lo : ca;
            ce = ce > hi ? hi : ce;
            if (ce > ca) {
                fill(&d, ca, yy, ce - ca, 1, hot);
            }
        }
    }
    if (badge) {
        rrect(&d, b.x, b.y, b.w, b.h, moy_ui_modal_round(fs, desk), 0, 0, 2 * d.fs, accent);
    }
    moy_ui_box_t t = {(int16_t)(b.x + pad), (int16_t)(b.y + pad), (int16_t)n, (int16_t)n};
    moy_ui_tile(s, t, slot, glyph, MOY_UI_TONE_INK, d.desk ? 8 : 6, fs, desk);
    int tx = b.x + pad + n + pad + 2 * d.fs;
    int room = b.x + b.w - pad - tx;
    uint16_t hc = pal(&d, solid_marks() ? tok(&d, MOY_UI_T_INK, MOY_UI_T_INK)
                                        : tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT));
    int mid = b.y + h / 2;
    text_cut(&d, &fh, head, tx, mid - (d.desk ? 3 : 2) * d.fs - fh.ascent * sc, fh.line * sc,
             room, hc, sc);
    text_cut(&d, &fn, name, tx, mid + (d.desk ? 19 : 14) * d.fs - fn.ascent * sc, fn.line * sc,
             room, pal(&d, tok(&d, MOY_UI_T_INK, MOY_UI_T_INK)), sc);
    return MOY_UI_OK;
}

int moy_ui_unlock(const moy_ui_sink_t *s, int cx, int y, moy_ui_span_t head, moy_ui_span_t name,
                  int slot, int glyph, int burst, int fs, int desk, moy_ui_box_t *out) {
    return banner_card(s, cx, y < 0 ? 0 : y, 0, head, name, slot, glyph, burst, 0, 0, fs, desk, out);
}

int moy_ui_badge(const moy_ui_sink_t *s, int cx, int foot, moy_ui_span_t head, moy_ui_span_t name,
                 int slot, int glyph, int shine, int burst, int fs, int desk, moy_ui_box_t *out) {
    return banner_card(s, cx, -1, foot, head, name, slot, glyph, burst, shine, 1, fs, desk, out);
}

int moy_ui_rec(const moy_ui_sink_t *s, int right, int top, int fs, int desk, moy_ui_box_t *out) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int dia = (d.desk ? 8 : 6) * d.fs, line = d.fs;
    moy_ui_box_t b = {(int16_t)(right - dia - 2 * line), (int16_t)top, (int16_t)(dia + 2 * line),
                      (int16_t)(dia + 2 * line)};
    if (out != NULL) {
        *out = b;
    }
    rrect(&d, b.x, b.y, b.w, b.h, b.w / 2, 1, pal(&d, tok(&d, MOY_UI_T_DANGER, MOY_UI_T_ACCENT)),
          line, pal(&d, tok(&d, MOY_UI_T_PANEL, MOY_UI_T_SURFACE)));
    return MOY_UI_OK;
}

// -- text blocks, empty pages, toasts ------------------------------------------------------

#define TEXT_LINES 16

#pragma weak mg_path_text
#pragma weak moy_path_width

#pragma weak moy_path_covers

// The outline face a display text draws in: the theme's figures where they draw it all, their
// family's letters where those do.
static int disp_face(const uint8_t *p, size_t n) {
    int f = moy_ui_depth()->figures;
    if (f != MOY_PATH_FIGURES || moy_path_covers == NULL) {
        return MOY_PATH_SANS_BOLD;
    }
    return moy_path_covers(f, p, n) ? f : moy_path_covers(MOY_PATH_INTER, p, n) ? MOY_PATH_INTER : MOY_PATH_SANS_BOLD;
}

static int disp_w(int face, int em, const uint8_t *p, size_t n) {
    return (moy_path_width(face, em * 64, p, n) + 63) / 64;
}

// Where the word at `at` ends, and where the next begins.
static size_t word_end(moy_ui_span_t t, size_t at, size_t *next) {
    size_t e = at;
    while (e < t.n && t.p[e] != ' ' && t.p[e] != '\n') {
        e++;
    }
    *next = e;
    while (*next < t.n && (t.p[*next] == ' ' || t.p[*next] == '\n')) {
        ++*next;
    }
    return e;
}

// The display face's em in pixels for `t` at text scale `sc` in a row `room`
// wide, smaller where its longest part that stays on one line (the text, or
// under `wrap` a word) is wider: its capitals stand 0.7 of the em.
static int disp_em(moy_ui_span_t t, int sc, int room, int wrap) {
    int em = (MOY_UI_DISPLAY_H * sc * 10 + 6) / 7, w = 0, face = disp_face(t.p, t.n);
    size_t next = t.n;
    for (size_t at = 0; at < t.n; at = next) {
        size_t e = t.n;
        if (wrap) {
            e = word_end(t, at, &next);
        }
        int ww = disp_w(face, em, t.p + at, e - at);
        w = ww > w ? ww : w;
    }
    if (w > room && room > 0) {
        em = em * room / w;
    }
    return em < 8 ? 8 : em;
}

// The bytes of `t` from `at` on that a line `room` wide holds, at least a
// word; `*next` where the line after it starts.
static size_t disp_line(moy_ui_span_t t, size_t at, int em, int room, size_t *next) {
    size_t e = word_end(t, at, next);
    int face = disp_face(t.p, t.n);
    while (*next < t.n && memchr(t.p + e, '\n', *next - e) == NULL) {
        size_t n2, e2 = word_end(t, *next, &n2);
        if (disp_w(face, em, t.p + at, e2 - at) > room) {
            break;
        }
        e = e2;
        *next = n2;
    }
    return e - at;
}

// MOY_UI_FONT_DISPLAY's text in `b`, at most `lines` lines broken at words
// (1: the one, shrunk to fit), a quarter of its capitals' height over the
// first and as much under the last: the height it takes. An icon stands
// before it, as tall as its line.
static int display(const pd_t *d, moy_ui_box_t b, moy_ui_span_t t, int tone, int align, int lines,
                   int slot, int glyph, int sc, int draw) {
    int side = 0, face = disp_face(t.p, t.n);
    if (slot >= 0 || glyph >= 0) {
        side = MOY_UI_DISPLAY_H * sc * 3 / 2;
        side = side > b.w ? b.w : side;
        int gap = t.n > 0 ? side / 4 : 0;
        if (align && lines <= 1) {
            // one line aligned: the two together
            int room = b.w - side - gap > 1 ? b.w - side - gap : 1;
            int w = disp_w(face, disp_em(t, sc, room, 0), t.p, t.n);
            int lead = align == 1 ? (room - w) / 2 : room - w;
            b.x = (int16_t)(b.x + lead);
            b.w = (int16_t)(b.w - lead);
            align = 0;
        }
        moy_ui_box_t ib = {b.x, b.y, (int16_t)side, (int16_t)side};
        // its line art at that size, past the masks'
        if (draw && !icon_outline(d, slot, ib, side, tone_ink(d, tone))) {
            icon_d((pd_t *)d, slot, glyph, ib, tone_ink(d, tone));
        }
        b.x = (int16_t)(b.x + side + gap);
        b.w = (int16_t)(b.w - side - gap > 1 ? b.w - side - gap : 1);
    }
    int em = disp_em(t, sc, b.w, lines > 1), cap = (em * 7 + 5) / 10, pitch = (em * 5 + 2) / 4;
    int n = 0;
    size_t at = 0;
    do {
        size_t next = t.n, len = lines > 1 ? disp_line(t, at, em, b.w, &next) : t.n;
        int more = next < t.n && n == lines - 1;
        int dots = more ? disp_w(face, em, (const uint8_t *)"...", 3) : 0;
        while (more && len > 0 && disp_w(face, em, t.p + at, len) + dots > b.w) {
            do {
                len--;
            } while (len > 0 && t.p[at + len] != ' ');
        }
        if (draw && len > 0) {
            int w = disp_w(face, em, t.p + at, len) + dots;
            int x = align == 1 ? b.x + (b.w - w) / 2 : align == 2 ? b.x + b.w - w : b.x;
            int y = b.y + cap / 4 + cap + n * pitch;
            for (int k = 0; k <= more; k++) {
                mg_path_text(d->t.px, d->t.cap, d->t.dw, face, em * 64,
                             (k ? x + w - dots : x) * 64, y * 64,
                             k ? (const uint8_t *)"..." : t.p + at, k ? 3 : len,
                             pal(d, tone_ink(d, tone)), d->t.cam_x, d->t.cam_y, d->t.cx0,
                             d->t.cy0, d->t.cx1, d->t.cy1);
            }
            moy_ui_fit_line(&d->t, t.p + at, len, x, y - cap, w, cap, b.w,
                            more ? MOY_UI_FIT_ELLIPSIS : w > b.w ? MOY_UI_FIT_CUT : MOY_UI_FIT_WHOLE);
        }
        at = next;
        n++;
    } while (at < t.n && n < lines);
    int h = cap + cap / 4 * 2 + (n - 1) * pitch;
    return h > side ? h : side;
}

static void clip_to(pd_t *d, int x, int y, int w, int h);

void moy_ui_held(const moy_ui_sink_t *s, moy_ui_box_t b) {
    pd_t d;
    open_pd(s, &d, s->fs, 0);
    int r = moy_ui_group_r(s->fs), n = s->fs;
    rrect(&d, b.x - 2 * n, b.y - 2 * n, b.w + 4 * n, b.h + 4 * n, r ? r + 2 * n : 0, 0, 0, 2 * n,
          pal(&d, tok(&d, MOY_UI_T_ACCENT, MOY_UI_T_FOCUS)));
}

int moy_ui_text_block(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t, int role,
                      int tone, int lines, int centre, int slot, int glyph, int fs, int desk,
                      int draw) {
    pd_t d;
    moy_ui_sink_t pale = *s;
    if (tone & MOY_UI_TONE_PALE) {
        pale.pale = 1;
        s = &pale;
    }
    open_pd(s, &d, fs, desk);
    int sc = tscale(s), chip = tone & MOY_UI_TONE_CHIP;
    tone &= ~MOY_UI_TONE_FLAGS;
    if (role == MOY_UI_FONT_DISPLAY) {
        if (mg_path_text != NULL) {
            return display(&d, b, t, tone, centre, lines < 1 ? 1 : lines, slot, glyph, sc, draw);
        }
        role = MOY_UI_FONT_RESULT;
    }
    pf_t f = font_of(&d, role);
    int lh = f.line * sc - (d.desk ? 0 : 2 * d.fs);
    moy_ui_box_t ib = {b.x, b.y, 0, 0};
    if (chip) {                         // its text on one line in a ring, a pixel at 1x round it
        int pw = tw(&f, t.p, t.n, sc) + 10 * d.fs, ph = lh + 4 * d.fs, r = moy_ui_depth()->card_r * d.fs;
        if (draw && t.n > 0) {
            uint16_t c = pal(&d, tone_ink(&d, tone));
            pw = pw < b.w ? pw : b.w;
            rrect(&d, b.x, b.y, pw, ph, r < ph / 2 ? r : ph / 2, 0, 0, d.fs, c);
            text_cut(&d, &f, t, b.x + 5 * d.fs, b.y + 2 * d.fs, lh, pw - 8 * d.fs, c, sc);
        }
        return ph;
    }
    if (slot >= 0 || glyph >= 0) {
        int side = 16 * d.fs, gap = (d.desk ? 6 : 4) * d.fs;
        ib.w = ib.h = (int16_t)side;
        ib.y = (int16_t)(b.y + moy_ui_fdiv(lh - side, 2));
        b.x = (int16_t)(b.x + side + gap);
        b.w = (int16_t)(b.w - side - gap);
    }
    moy_text_line_t ln[TEXT_LINES];
    int n = 1;
    lines = lines < 1 ? 1 : lines > TEXT_LINES ? TEXT_LINES : lines;
    if (lines > 1 && t.n > 0) {
        n = moy_text_wrap(f.id, t.p, t.n, b.w / sc, MOY_WRAP_WORDS_PX, ln, TEXT_LINES);
        n = n < 1 ? 1 : n;
    }
    int shown = n < lines ? n : lines;
    if (!draw) {
        return shown * lh;
    }
    if (ib.w > 0) {
        icon_d(&d, slot, glyph, ib, tone_ink(&d, tone));
    }
    if (t.n == 0) {
        return shown * lh;              // an icon alone
    }
    uint16_t c = pal(&d, tone_ink(&d, tone));
    uint8_t buf[256];
    for (int i = 0; i < shown; i++) {
        moy_ui_span_t part = t;
        if (lines > 1 && i < TEXT_LINES) {
            if (i == shown - 1 && n > shown) {
                // the last line shown: the rest of the text, cut with an ellipsis
                part.p = t.p + ln[i].off;
                part.n = (uint16_t)(t.n - ln[i].off);
            } else if (ln[i].collapse && ln[i].len <= sizeof(buf)) {
                part.p = buf;
                part.n = (uint16_t)moy_text_collapse(t.p, &ln[i], buf);
            } else {
                part.p = t.p + ln[i].off;
                part.n = ln[i].len;
            }
        }
        if (centre) {
            aligned_cut(&d, &f, part, b.x, b.w, b.y + i * lh, lh, b.w, c, sc, centre);
        } else {
            text_cut(&d, &f, part, b.x, b.y + i * lh, lh, b.w, c, sc);
        }
    }
    return shown * lh;
}

int moy_ui_prose(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t, int role, int tone,
                 int y0, int y1, int fs, int desk, int draw, int *pitch) {
    return moy_ui_prose_links(s, b, t, role, tone, y0, y1, fs, desk, draw, pitch, NULL);
}

// The span of `sp` (n of them, in order) byte `i` lies in, -1 none; else
// *next lowered to where the first after `i` starts.
static int span_of(const uint16_t *sp, int n, size_t i, size_t *next) {
    for (int k = 0; k < n; k++) {
        if (sp[2 * k + 1] <= i) {
            continue;
        }
        if (sp[2 * k] <= i) {
            return k;
        }
        if (sp[2 * k] < *next) {
            *next = sp[2 * k];
        }
        break;
    }
    return -1;
}

// A line of prose from x at row y (`lh` tall), bytes [lo, hi) of the
// paragraph `p`, its links' parts in the link's ink and underlined, a lit
// one on the selection's fill, its inline code's parts on the sunk token's
// fill.
static void prose_line(pd_t *d, const pf_t *f, const uint8_t *p, size_t lo, size_t hi, int x,
                       int y, int lh, uint16_t c, int sc, const moy_ui_plinks_t *L) {
    uint16_t lc = pal(d, tok(d, MOY_UI_T_INK_ACCENT, MOY_UI_T_ACCENT));
    uint16_t sel = pal(d, tok(d, MOY_UI_T_SELECTION, MOY_UI_T_ACCENT));
    uint16_t sel_ink = pal(d, tok(d, MOY_UI_T_SELECTION_INK, MOY_UI_T_SURFACE));
    uint16_t well = pal(d, tok(d, MOY_UI_T_SUNK, MOY_UI_T_SURFACE_ALT));
    int glyph_y = y + moy_ui_fdiv(lh - f->line * sc, 2);
    int under = glyph_y + f->ascent * sc + sc;
    size_t at = lo;
    while (at < hi) {
        size_t e = hi;
        int k = span_of(L->at, L->n, at, &e);
        int q = k < 0 ? span_of(L->code, L->nc, at, &e) : -1;
        if (k >= 0) {
            e = L->at[2 * k + 1];
        } else if (q >= 0) {
            e = L->code[2 * q + 1];
        }
        e = e > hi ? hi : e;
        int w = tw(f, p + at, e - at, sc);
        if (k >= 0) {
            int lit = k == L->lit[0] || k == L->lit[1];
            if (lit) {
                moy_target_fill(&d->t, x - sc, y, w + 2 * sc, lh, sel);
            }
            text(d, f, p + at, e - at, x, y, lh, lit ? sel_ink : lc, sc);
            moy_target_fill(&d->t, x, under, w, sc, lit ? sel_ink : lc);
        } else {
            if (q >= 0) {
                moy_target_fill(&d->t, x - 2 * sc, glyph_y, w + 4 * sc, f->line * sc, well);
            }
            text(d, f, p + at, e - at, x, y, lh, c, sc);
        }
        x += w;
        at = e;
    }
}

// The bytes of a list item's bullet ("\u2022 ") that `t` opens with, else 0.
static size_t bullet_of(moy_ui_span_t t) {
    static const uint8_t lead[] = {0xE2, 0x80, 0xA2, ' '};
    return t.n > sizeof(lead) && memcmp(t.p, lead, sizeof(lead)) == 0 ? sizeof(lead) : 0;
}

int moy_ui_prose_links(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t, int role, int tone,
                       int y0, int y1, int fs, int desk, int draw, int *pitch,
                       const moy_ui_plinks_t *links) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    pf_t f = font_of(&d, role);
    int sc = tscale(s);
    int lh = f.line * sc - (d.desk ? 0 : 2 * d.fs);
    if (pitch != NULL) {
        *pitch = lh;
    }
    uint16_t c = draw ? pal(&d, tone_ink(&d, tone)) : 0;
    moy_text_line_t ln[TEXT_LINES];
    uint8_t buf[256];
    int y = b.y;
    int nl = links != NULL ? links->n : 0, nc = links != NULL ? links->nc : 0;
    for (int k = 0; links != NULL && links->box != NULL && k < nl; k++) {
        links->box[k] = (moy_ui_box_t){0, 0, 0, 0};
    }
    // a list's item: its bullet in the margin, its words' lines beside it
    size_t at = bullet_of(t);
    if (at > 0) {
        int ind = tw(&f, t.p, at, sc);
        if (draw && y + lh > y0 && y < y1) {
            text(&d, &f, t.p, at, b.x, y, lh, c, sc);
        }
        b.x = (int16_t)(b.x + ind);
        b.w = (int16_t)(b.w - ind > sc ? b.w - ind : sc);
    }
    while (at < t.n) {
        // a window of the paragraph's lines; a full one starts the next at
        // its last line, which a greedy wrap breaks the same from there
        int n = moy_text_wrap(f.id, t.p + at, t.n - at, b.w / sc, MOY_WRAP_WORDS_PX, ln,
                              TEXT_LINES);
        if (n <= 0) {
            break;
        }
        int all = n <= TEXT_LINES, use = all ? n : TEXT_LINES - 1;
        for (int i = 0; i < use; i++, y += lh) {
            size_t lo = at + ln[i].off, hi = lo + ln[i].len;
            int marked = 0;
            for (int k = 0; k < nl; k++) {
                size_t a = links->at[2 * k], e = links->at[2 * k + 1];
                if (a < hi && e > lo) {
                    marked = 1;
                    if (links->box != NULL && links->box[k].h == 0) {
                        size_t from = a > lo ? a : lo, to = e < hi ? e : hi;
                        int x0 = b.x + tw(&f, t.p + lo, from - lo, sc);
                        links->box[k] = (moy_ui_box_t){(int16_t)x0, (int16_t)y,
                                                       (int16_t)tw(&f, t.p + from, to - from, sc),
                                                       (int16_t)lh};
                    }
                }
            }
            for (int k = 0; k < nc && !marked; k++) {
                marked = links->code[2 * k] < hi && links->code[2 * k + 1] > lo;
            }
            if (!draw || y + lh <= y0 || y >= y1) {
                continue;
            }
            if (marked && !ln[i].collapse) {
                prose_line(&d, &f, t.p, lo, hi, b.x, y, lh, c, sc, links);
                continue;
            }
            moy_ui_span_t part = {t.p + at + ln[i].off, ln[i].len};
            if (ln[i].collapse && ln[i].len <= sizeof(buf)) {
                part.p = buf;
                part.n = (uint16_t)moy_text_collapse(t.p + at, &ln[i], buf);
            }
            text_cut(&d, &f, part, b.x, y, lh, b.w, c, sc);
        }
        if (all) {
            break;
        }
        at += ln[use].off;
    }
    return y - b.y;
}

int moy_ui_empty(const moy_ui_sink_t *s, moy_ui_box_t b, int slot, int glyph, moy_ui_span_t title,
                 const uint8_t *lines, size_t n, int fs, int desk, int draw) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s);
    int k = d.fs;
    int disc = slot >= 0 || glyph >= 0;
    int dd = disc ? (d.desk ? 72 : 52) * k : 0;
    pf_t ft = font_of(&d, MOY_UI_FONT_TITLE), fl = font_of(&d, MOY_UI_FONT_CAPTION);
    // baselines: the title's under the disc, then a line's each pitch
    int tb = b.y + dd + (d.desk ? 32 : 22) * k;
    int lb = tb + (d.desk ? 22 : 17) * k, pitch = (d.desk ? 20 : 15) * k;
    int count = 0;
    for (size_t i = 0, from = 0; i <= n; i++) {
        if (i == n || lines[i] == 0) {
            count += i > from || i < n;
            from = i + 1;
        }
    }
    int end = (count ? lb + (count - 1) * pitch : tb) + pitch;
    if (!draw) {
        return end - b.y;
    }
    uint16_t g = ground(&d);
    int v = tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);
    uint16_t ink = dark(&d) ? pal(&d, tok(&d, MOY_UI_T_SURFACE_ALT, MOY_UI_T_SURFACE))
                            : mix(g, pal(&d, v), 26);
    if (disc) {
        moy_ui_box_t db = {(int16_t)(b.x + (b.w - dd) / 2), b.y, (int16_t)dd, (int16_t)dd};
        if (moy_ui_depth()->card_rules) {
            rrect(&d, db.x, db.y, db.w, db.h, dd / 2, 1, g, d.fs,
                  pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE)));
        } else {
            rrect(&d, db.x, db.y, db.w, db.h, dd / 2, 1, ink, 0, 0);
        }
        icon_d(&d, slot, glyph, db, v);
    }
    centred_cut(&d, &ft, title, b.x, b.w, tb - ft.ascent * sc, ft.line * sc, b.w,
                pal(&d, tone_ink(&d, MOY_UI_TONE_INK)), sc);
    uint16_t dim = pal(&d, tone_ink(&d, MOY_UI_TONE_DIM));
    int y = lb;
    for (size_t i = 0, from = 0; i <= n; i++) {
        if (i == n || lines[i] == 0) {
            if (i > from || i < n) {
                moy_ui_span_t l = {lines + from, (uint16_t)(i - from)};
                centred_cut(&d, &fl, l, b.x, b.w, y - fl.ascent * sc, fl.line * sc, b.w, dim, sc);
                y += pitch;
            }
            from = i + 1;
        }
    }
    return end - b.y;
}

int moy_ui_toast(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t text_, int slot, int glyph,
                 int fs, int desk, int flat, moy_ui_box_t *out) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s);
    pf_t f = font_of(&d, MOY_UI_FONT_UI);
    int h = (d.desk ? 30 : 20) * d.fs, pad = (d.desk ? 12 : 8) * d.fs;
    int side = 16 * d.fs, gap = 6 * d.fs;
    int room = b.w - 2 * pad - side - gap;
    int ell = 0;
    size_t k = moy_ui_cut_text(f.id, text_.p, text_.n, room, sc, &ell);
    int w = 2 * pad + side + gap + tw(&f, text_.p, k, sc)
            + (ell ? tw(&f, moy_ui_dots(ell).p, 3, sc) : 0);
    moy_ui_box_t p = {(int16_t)(b.x + (b.w - w) / 2), (int16_t)(b.y + b.h - h), (int16_t)w,
                      (int16_t)h};
    if (out != NULL) {
        *out = p;
    }
    uint16_t g = ground(&d);
    if (!flat) {
        moy_ui_soft(s, p, h / 2, 153);
    }
    rrect(&d, p.x, p.y, p.w, p.h, h / 2, 1,
          mix(g, pal(&d, tone_ink(&d, MOY_UI_TONE_INK)), 240), 0, 0);
    moy_ui_box_t ib = {(int16_t)(p.x + pad), (int16_t)(p.y + (h - side) / 2), (int16_t)side,
                       (int16_t)side};
    int gi = tok(&d, MOY_UI_T_PANEL, MOY_UI_T_SURFACE);
    icon_d(&d, slot, glyph, ib, gi);
    text_cut(&d, &f, text_, p.x + pad + side + gap, p.y, h, room, g, sc);
    return MOY_UI_OK;
}

// -- a chat's bubble (ui.bubble) and the signal glyph -------------------------------------

#define BUBBLE_LINES 32

// A rect with corner radius r but the corner `square` (0 TL, 1 TR, 2 BR, 3
// BL; -1 none), filled in `c` where has_fill, ringed `line` wide in `ring`.
static void rrect_sq(pd_t *d, int x, int y, int w, int h, int r, int square, int has_fill,
                     uint16_t c, int line, uint16_t ring) {
    if (w <= 0 || h <= 0) {
        return;
    }
    moy_shape_paint_t p;
    memset(&p, 0, sizeof(p));
    p.n = 1;
    p.c[0] = c;
    moy_shape_rrect_t sp;
    memset(&sp, 0, sizeof(sp));
    r = moy_ui_corner(r);
    for (int k = 0; k < 4; k++) {
        sp.r[k] = (uint8_t)(r < 0 || k == square ? 0 : r);
    }
    sp.stepped = moy_ui_depth()->stepped;
    sp.line = (uint8_t)line;
    sp.line_hi = ring;
    sp.line_lo = -1;
    sp.fill = has_fill ? &p : NULL;
    moy_shape_rrect(&d->t, x, y, w, h, &sp);
    d->row->st[MOY_ST_N_FILL]++;
}

void moy_ui_signal_size(int fs, int desk, int *w, int *h) {
    int k = fs < 1 ? 1 : fs, tap = !(desk & MOY_UI_DESK) && (desk & MOY_UI_TAP);
    *w = (tap ? 15 : 11) * k;
    *h = ((desk & MOY_UI_DESK) ? 10 : tap ? 12 : 9) * k;
}

static int pd_flags(const pd_t *d) {
    return (d->desk ? MOY_UI_DESK : 0) | (d->tap ? MOY_UI_TAP : 0);
}

static int signal_d(pd_t *d, int x, int foot, int n, uint16_t under) {
    int sw, sh;
    moy_ui_signal_size(d->fs, pd_flags(d), &sw, &sh);
    int bw = (sw - 3 * d->fs) / 4, step = bw + d->fs;
    int ci = tok(d, MOY_UI_T_INK_DIM, MOY_UI_T_INK);
    uint16_t lit = pal(d, ci), unlit = mix(under, lit, dark(d) ? 100 : 130);
    for (int k = 0; k < 4; k++) {
        int bh = sh * (k + 1) / 4;
        bh = bh < 2 * d->fs ? 2 * d->fs : bh;
        fill(d, x + k * step, foot - bh, bw, bh, k < n ? lit : unlit);
    }
    return sw;
}

int moy_ui_signal(const moy_ui_sink_t *s, int x, int foot, int n, uint16_t under, int fs,
                  int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    return signal_d(&d, x, foot, n, under);
}

int moy_ui_bubble(const moy_ui_sink_t *s, moy_ui_box_t b, const moy_ui_bubble_t *bb, int fs,
                  int desk, int draw, moy_ui_box_t *out, int *cut) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s), k = d.fs;
    int pad = (d.desk ? 10 : d.tap ? 8 : 6) * k, pady = (d.desk ? 5 : d.tap ? 6 : 3) * k;
    int r = (d.desk ? 10 : d.tap ? 9 : 7) * k, minh = d.tap ? 32 * k : 0;
    int notgap = (d.desk || d.tap ? 2 : 1) * k;
    pf_t fu = font_of(&d, d.tap ? MOY_UI_FONT_TAP_UI : MOY_UI_FONT_UI);
    pf_t fc = font_of(&d, d.tap ? MOY_UI_FONT_TAP_CAPTION : MOY_UI_FONT_CAPTION);
    int share = bb->max > 0 && bb->max <= 100 ? bb->max : 75;
    int room = b.w * share / 100 - 2 * pad;
    room = room < 8 * k ? 8 * k : room;
    moy_text_line_t ln[BUBBLE_LINES];
    int n = bb->text.n > 0 ? moy_text_wrap(fu.id, bb->text.p, bb->text.n, room / sc,
                                           MOY_WRAP_WORDS_PX, ln, BUBBLE_LINES)
                           : 0;
    if (n < 1) {
        n = 1;
        ln[0].off = ln[0].len = 0;
        ln[0].collapse = 0;
    }
    int lim = bb->lines > 0 && bb->lines < BUBBLE_LINES ? bb->lines : BUBBLE_LINES;
    int shown = n < lim ? n : lim, was_cut = n > shown;
    // each line's span, the last shown the rest of the text where it is cut
    int wmax = 0;
    for (int i = 0; i < shown; i++) {
        int w;
        if (i == shown - 1 && was_cut) {
            int ell = 0;
            size_t kk = moy_ui_cut_text(fu.id, bb->text.p + ln[i].off, bb->text.n - ln[i].off,
                                        room, sc, &ell);
            w = tw(&fu, bb->text.p + ln[i].off, kk, sc)
                + (ell ? tw(&fu, moy_ui_dots(ell).p, 3, sc) : 0);
        } else {
            w = tw(&fu, bb->text.p + ln[i].off, ln[i].len, sc);
        }
        wmax = w > wmax ? w : wmax;
    }
    int in = bb->side == 0, sw = 0, sh = 0, headh = 0, hroom = room;
    if (in && bb->head.n > 0) {
        if (bb->signal >= 0) {
            moy_ui_signal_size(d.fs, pd_flags(&d), &sw, &sh);
            hroom = room - 4 * k - sw;
        }
        int ell = 0;
        size_t kk = moy_ui_cut_text(fc.id, bb->head.p, bb->head.n, hroom, sc, &ell);
        int hw = tw(&fc, bb->head.p, kk, sc) + (ell ? tw(&fc, moy_ui_dots(ell).p, 3, sc) : 0)
                 + (sw ? 4 * k + sw : 0);
        wmax = hw > wmax ? hw : wmax;
        headh = fc.ascent * sc + 3 * k;
    }
    int w = wmax + 2 * pad;
    int h = 2 * pady + headh + (shown - 1) * fu.line * sc + fu.ascent * sc + 3 * k;
    h = h < minh ? minh : h;
    moy_ui_box_t box = {(int16_t)(in ? b.x : b.x + b.w - w), b.y, (int16_t)w, (int16_t)h};
    if (out != NULL) {
        *out = box;
    }
    if (cut != NULL) {
        *cut = was_cut;
    }
    int status_h = bb->status.n > 0 ? notgap + fc.line * sc : 0;
    if (!draw) {
        return h + status_h;
    }
    int failed = !in && bb->tone == MOY_UI_BUBBLE_FAILED;
    int square = in ? 3 : 2, light = !dark(&d);
    uint16_t g = ground(&d), fillc, ink;
    int vi = tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);
    if (in) {
        if (light) {
            fillc = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
            rrect_sq(&d, box.x, box.y, w, h, r, square, 1, fillc, k,
                     pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_INK_DIM)));
        } else {
            fillc = pal(&d, tok(&d, MOY_UI_T_SURFACE_ALT, MOY_UI_T_SURFACE));
            rrect_sq(&d, box.x, box.y, w, h, r, square, 1, fillc, 0, 0);
        }
        ink = pal(&d, tok(&d, MOY_UI_T_INK, MOY_UI_T_INK));
    } else if (failed) {
        // your colour as a tint of the ground, its edge a deeper one
        rrect_sq(&d, box.x, box.y, w, h, r, square, 1, mix(g, pal(&d, vi), light ? 120 : 110), 0,
                 0);
        fillc = mix(g, pal(&d, vi), light ? 40 : 46);
        rrect_sq(&d, box.x + k, box.y + k, w - 2 * k, h - 2 * k, r - k, square, 1, fillc, 0, 0);
        ink = pal(&d, vi);
    } else {
        fillc = pal(&d, vi);
        rrect_sq(&d, box.x, box.y, w, h, r, square, 1, fillc, 0, 0);
        ink = pal(&d, tok(&d, MOY_UI_T_VALUE_INK, MOY_UI_T_PANEL));
    }
    int ty = box.y + pady;
    if (headh) {
        moy_ui_span_t hd = bb->head;
        text_cut(&d, &fc, hd, box.x + pad, ty - k, fc.line * sc, hroom, pal(&d, vi), sc);
        if (sw) {
            int ell = 0;
            size_t kk = moy_ui_cut_text(fc.id, hd.p, hd.n, hroom, sc, &ell);
            int nx = box.x + pad + tw(&fc, hd.p, kk, sc)
                     + (ell ? tw(&fc, moy_ui_dots(ell).p, 3, sc) : 0) + 4 * k;
            signal_d(&d, nx, ty + fc.ascent * sc - k, bb->signal, fillc);
        }
        ty += headh;
    }
    uint8_t buf[256];
    for (int i = 0; i < shown; i++) {
        moy_ui_span_t part = {bb->text.p + ln[i].off, ln[i].len};
        if (i == shown - 1 && was_cut) {
            part.n = (uint16_t)(bb->text.n - ln[i].off);
            text_cut(&d, &fu, part, box.x + pad, ty - k, fu.line * sc, room, ink, sc);
        } else {
            if (ln[i].collapse && ln[i].len <= sizeof(buf)) {
                part.p = buf;
                part.n = (uint16_t)moy_text_collapse(bb->text.p, &ln[i], buf);
            }
            text(&d, &fu, part.p, part.n, box.x + pad, ty - k, fu.line * sc, ink, sc);
        }
        ty += fu.line * sc;
    }
    if (status_h) {
        int sy = box.y + h + notgap, right = box.x + w;
        int lw = tw(&fc, bb->status.p, bb->status.n, sc);
        int ci = tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK);
        if (failed) {
            int di = ink_danger(&d);
            ci = di >= 0 ? di : tok(&d, MOY_UI_T_DANGER, MOY_UI_T_INK);
            int isz = fc.ascent * sc;
            moy_ui_box_t ib = {(int16_t)(right - lw - 3 * k - isz), (int16_t)(sy + k), (int16_t)isz,
                               (int16_t)isz};
            icon_d(&d, moy_ui_icon_slot((const uint8_t *)"warn", 4), -1, ib, ci);
        }
        text(&d, &fc, bb->status.p, bb->status.n, right - lw, sy, fc.line * sc, pal(&d, ci), sc);
    }
    int o = 3 * k;
    if ((bb->flags & MOY_UI_F_FOCUS) && moy_ui_sink_marks(s)) {
        rrect_sq(&d, box.x - o, box.y - o, w + 2 * o, h + 2 * o, r + o, square, 0, 0, 2 * k,
                 pal(&d, tok(&d, MOY_UI_T_FOCUS, MOY_UI_T_ACCENT)));
        moy_ui_marks_count();
    } else if (bb->flags & MOY_UI_BUBBLE_ANCHOR) {
        rrect_sq(&d, box.x - o, box.y - o, w + 2 * o, h + 2 * o, r + o, square, 0, 0, k,
                 pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK)));
    }
    return h + status_h;
}

// -- a list's two-line row (ui.list's `subs`) ---------------------------------------------

int moy_ui_row2_h(int fs, int desk) {
    int k = fs < 1 ? 1 : fs;
    return ((desk & MOY_UI_DESK) ? 42 : (desk & MOY_UI_TAP) ? 44 : 34) * k;
}

// A person's initials, two at most, from the first letter of each word of
// `name` (an ASCII letter upper-cased) into out; their length.
static size_t initials(moy_ui_span_t name, uint8_t *out) {
    size_t n = 0;
    int words = 0;
    for (size_t i = 0; i < name.n && words < 2; i++) {
        uint8_t ch = name.p[i];
        if (ch == ' ' || ch == '\'' || (i > 0 && name.p[i - 1] != ' ')) {
            continue;
        }
        size_t len = ch < 0x80 ? 1 : ch >= 0xF0 ? 4 : ch >= 0xE0 ? 3 : 2;
        if (i + len > name.n) {
            break;
        }
        if (len == 1 && ch >= 'a' && ch <= 'z') {
            ch = (uint8_t)(ch - 32);
        }
        out[n] = ch;
        for (size_t j = 1; j < len; j++) {
            out[n + j] = name.p[i + j];
        }
        n += len;
        words++;
    }
    return n;
}

// A caption-face pill ending at `right`, centred in the rows y..y+h: filled in
// `fc` where has_fill (the text in `ink`, centred), else ringed in `ring`
// (the text 5 units in). Its width.
static int pill(pd_t *d, const pf_t *f, moy_ui_span_t t, int right, int y, int h, int has_fill,
                uint16_t fc, uint16_t ring, uint16_t ink, int minw) {
    int k = d->fs, sc = tscale(d->s);
    int lw = tw(f, t.p, t.n, sc);
    int ph = f->line * sc + 2 * k, pw = lw + 10 * k;
    pw = pw < minw ? minw : pw;
    int py = y + moy_ui_fdiv(h - ph, 2);
    rrect_sq(d, right - pw, py, pw, ph, ph / 2, -1, has_fill, fc, has_fill ? 0 : k, ring);
    text(d, f, t.p, t.n, right - pw + moy_ui_fdiv(pw - lw, 2), py + k, f->line * sc, ink, sc);
    return pw;
}

// A pill's width: the text's and its pads, at least `minw`.
static int pill_w(const pf_t *f, moy_ui_span_t t, int k, int sc, int minw) {
    int pw = tw(f, t.p, t.n, sc) + 10 * k;
    return pw < minw ? minw : pw;
}

int moy_ui_row2(const moy_ui_sink_t *s, moy_ui_box_t b, const moy_ui_row2_t *r, int fs,
                int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s), k = d.fs;
    pf_t fu = font_of(&d, d.tap ? MOY_UI_FONT_TAP_UI : MOY_UI_FONT_UI);
    pf_t fc = font_of(&d, d.tap ? MOY_UI_FONT_TAP_CAPTION : MOY_UI_FONT_CAPTION);
    int unread = r->count.n > 0 && !(r->count.n == 1 && r->count.p[0] == '0');
    int vi = tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);
    int ink = tok(&d, MOY_UI_T_INK, MOY_UI_T_INK), dim = tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK);
    int is = ((d.desk || d.tap) ? 16 : 14) * k;
    int ix = b.x + r->pad + 4 * k, tx = b.x + r->pad;
    if (r->lead.n > 0) {
        if (r->person) {
            int dd = is + 6 * k, cx = ix + is / 2, cy = b.y + b.h / 2;
            int disc = dark(&d) ? tok(&d, MOY_UI_T_SURFACE_ALT, MOY_UI_T_SURFACE)
                                : tok(&d, MOY_UI_T_PANEL, MOY_UI_T_SURFACE);
            rrect_sq(&d, cx - dd / 2, cy - dd / 2, dd, dd, dd / 2, -1, 1, pal(&d, disc), 0, 0);
            uint8_t ini[8];
            size_t n = initials(r->lead, ini);
            int iw = tw(&fc, ini, n, sc);
            text(&d, &fc, ini, n, cx - iw / 2, cy - fc.line * sc / 2, fc.line * sc, pal(&d, vi),
                 sc);
        } else {
            moy_ui_box_t ib = {(int16_t)ix, (int16_t)(b.y + moy_ui_fdiv(b.h - is, 2)),
                               (int16_t)is, (int16_t)is};
            icon_d(&d, moy_ui_icon_slot(r->lead.p, r->lead.n),
                   moy_ui_icon_glyph(r->lead.p, r->lead.n), ib, vi);
        }
        tx = ix + is + 6 * k;
    }
    int lh = fu.line * sc, ch = fc.line * sc;
    int l1 = b.y + moy_ui_fdiv(b.h - lh - ch, 2);
    int right = b.x + b.w - r->pad;
    int ww = r->value.n > 0 ? tw(&fc, r->value.p, r->value.n, sc) : 0;
    if (ww) {
        text(&d, &fc, r->value.p, r->value.n, right - ww, l1 + k, ch, pal(&d, dim), sc);
    }
    int ms = ((d.desk || d.tap) ? 12 : 10) * k;
    int mw = r->tag.n > 0 ? pill_w(&fc, r->tag, k, sc, 0) : r->mark.n > 0 ? ms : 0;
    int room = right - tx - (ww ? ww + 8 * k : 0) - (mw ? mw + 6 * k : 0);
    int ell = 0;
    size_t tn = moy_ui_cut_text(fu.id, r->title.p, r->title.n, room, sc, &ell);
    int tw_ = tw(&fu, r->title.p, tn, sc) + (ell ? tw(&fu, moy_ui_dots(ell).p, 3, sc) : 0);
    text_cut(&d, &fu, r->title, tx, l1 - k, lh, room, pal(&d, unread ? vi : ink), sc);
    int ax = tx + tw_ + 6 * k;
    if (r->tag.n > 0) {
        pill(&d, &fc, r->tag, ax + mw, l1 - k, lh, 0, 0,
             pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_INK_DIM)), pal(&d, dim), 0);
    } else if (r->mark.n > 0) {
        moy_ui_box_t mb = {(int16_t)ax, (int16_t)(l1 - k + moy_ui_fdiv(lh - ms, 2)), (int16_t)ms,
                           (int16_t)ms};
        icon_d(&d, moy_ui_icon_slot(r->mark.p, r->mark.n),
               moy_ui_icon_glyph(r->mark.p, r->mark.n), mb, dim);
    }
    int cw = 0;
    if (unread) {
        cw = pill(&d, &fc, r->count, right, l1 + lh, ch + 2 * k, 1, pal(&d, vi), 0,
                  pal(&d, tok(&d, MOY_UI_T_VALUE_INK, MOY_UI_T_PANEL)), ch + 2 * k)
             + 6 * k;
    }
    text_cut(&d, &fc, r->sub, tx, l1 + lh, ch, right - tx - cw, pal(&d, r->tone ? r->tone - 1 : unread ? ink : dim), sc);
    return MOY_UI_OK;
}

// -- a note on the page (ui.note) -----------------------------------------------------------

#define NOTE_LINES 24

// Each paragraph of `lines` wrapped to `room` (`fc`'s), drawn from x, y a line
// a pitch where `draw`, the first in `first`, the rest in `rest`: the lines.
static int note_lines(pd_t *d, const pf_t *fc, const uint8_t *lines, size_t n, int room, int x,
                      int y, uint16_t first, uint16_t rest, int draw) {
    int sc = tscale(d->s), shown = 0, para = 0;
    uint8_t buf[256];
    for (size_t i = 0, from = 0; i <= n; i++) {
        if (i < n && lines[i] != 0) {
            continue;
        }
        moy_ui_span_t p = {lines + from, (uint16_t)(i - from)};
        from = i + 1;
        moy_text_line_t ln[NOTE_LINES];
        int k = p.n ? moy_text_wrap(fc->id, p.p, p.n, room / sc, MOY_WRAP_WORDS_PX, ln, NOTE_LINES)
                    : 0;
        for (int j = 0; j < k; j++) {
            if (draw) {
                moy_ui_span_t part = {p.p + ln[j].off, ln[j].len};
                if (ln[j].collapse && ln[j].len <= sizeof(buf)) {
                    part.p = buf;
                    part.n = (uint16_t)moy_text_collapse(p.p, &ln[j], buf);
                }
                text(d, fc, part.p, part.n, x, y + shown * fc->line * sc, fc->line * sc,
                     para == 0 ? first : rest, sc);
            }
            shown++;
        }
        para++;
    }
    return shown;
}

int moy_ui_note(const moy_ui_sink_t *s, moy_ui_box_t b, int slot, int glyph, int warn,
                const uint8_t *lines, size_t n, int fs, int desk, int draw) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s), k = d.fs;
    pf_t fc = font_of(&d, d.tap ? MOY_UI_FONT_TAP_CAPTION : MOY_UI_FONT_CAPTION);
    int g = (d.desk ? 12 : 8) * k, pad = (d.desk ? 10 : d.tap ? 8 : 6) * k;
    int is = ((d.desk || d.tap) ? 14 : 12) * k, lh = fc.line * sc;
    int x = b.x + g, w = b.w - 2 * g;
    int tx = x + pad + 4 * k + is + 6 * k, room = x + w - pad - tx;
    uint16_t ink = pal(&d, tok(&d, MOY_UI_T_INK, MOY_UI_T_INK));
    uint16_t dim = pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK));
    int count = note_lines(&d, &fc, lines, n, room, tx, 0, ink, dim, 0);
    int h = 2 * pad + count * lh;
    if (!draw) {
        return h;
    }
    rrect_sq(&d, x, b.y, w, h, 8 * k, -1, 1, pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL)), k,
             pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_INK_DIM)));
    int ci = tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);
    if (warn) {
        int di = ink_danger(&d);
        ci = di >= 0 ? di : tok(&d, MOY_UI_T_DANGER, MOY_UI_T_INK);
    }
    moy_ui_box_t ib = {(int16_t)(tx - is - 6 * k), (int16_t)(b.y + pad + moy_ui_fdiv(lh - is, 2)),
                       (int16_t)is, (int16_t)is};
    icon_d(&d, slot, glyph, ib, ci);
    note_lines(&d, &fc, lines, n, room, tx, b.y + pad, ink, dim, 1);
    return h;
}

// -- the perf HUD --------------------------------------------------------------------------

// A number of tenths as digits ("33.0" with `point`, else whole), into out;
// its length.
static int tenths_of(char *out, int v, int point) {
    if (v < 0) {
        v = 0;
    }
    if (!point) {
        v = (v + 5) / 10;
    }
    char t[8];
    int n = 0;
    int w = point ? v / 10 : v;
    do {
        t[n++] = (char)('0' + w % 10);
        w /= 10;
    } while (w && n < 6);
    int k = 0;
    while (n) {
        out[k++] = t[--n];
    }
    if (point) {
        out[k++] = '.';
        out[k++] = (char)('0' + v % 10);
    }
    return k;
}

// The i-th of the NUL-separated `words`.
static moy_ui_span_t word_at(moy_ui_span_t words, int i) {
    size_t at = 0;
    for (size_t j = 0; j <= words.n; j++) {
        if (j == words.n || words.p[j] == 0) {
            if (i-- == 0) {
                return (moy_ui_span_t){words.p + at, (uint16_t)(j - at)};
            }
            at = j + 1;
        }
    }
    return (moy_ui_span_t){words.p, 0};
}

// A part's fill: its hue; Contrast's the ink solid, hatched and an outline.
static void perf_fill(pd_t *d, int i, int x, int y, int w, int h, uint16_t c, int solid) {
    if (w <= 0 || h <= 0) {
        return;
    }
    if (!solid) {
        fill(d, x, y, w, h, c);
    } else if (i == 0) {
        fill(d, x, y, w, h, c);
    } else if (i == 1) {
        for (int yy = 0; yy < h; yy++) {
            for (int xx = (3 - yy % 3) % 3; xx < w; xx += 3) {
                fill(d, x + xx, y + yy, d->fs, 1, c);
            }
        }
    } else {
        rrect(d, x, y, w, h, 0, 0, 0, d->fs, c);
    }
}

// The chip as it paints, all but its measure: everything its pixels are
// made from but the box, so two chips of equal keys paint alike.
typedef struct {
    uint32_t fm, fu;                // the code face's and the ui face's font ids
    uint16_t surf, ink, dim, edge;
    int16_t right, bottom;
    uint8_t look, cart, k, desk, sc, solid, stepped, nn, un;
    char num[8];
    uint8_t unit[16];
} chip_key_t;

typedef struct {
    pf_t fm, fu;
    uint16_t line;
    moy_ui_span_t unit;
    chip_key_t key;
} chip_t;

static void chip_of(pd_t *d, int right, int bottom, int fps, moy_ui_span_t words, chip_t *c) {
    memset(c, 0, sizeof(*c));
    chip_key_t *y = &c->key;
    int solid = solid_marks();
    c->fm = font_of(d, MOY_UI_FONT_MONO);
    c->fu = font_of(d, MOY_UI_FONT_UI);
    c->line = pal(d, tok(d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
    c->unit = word_at(words, 5);
    y->fm = c->fm.id;
    y->fu = c->fu.id;
    y->surf = pal(d, tok(d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    y->ink = pal(d, tok(d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK));
    y->dim = pal(d, tok(d, MOY_UI_T_INK_DIM, MOY_UI_T_CHROME_INK_DIM));
    y->edge = solid ? y->ink : mix(c->line, y->dim, 77);
    y->right = (int16_t)right;
    y->bottom = (int16_t)bottom;
    y->look = (uint8_t)d->s->look;
    y->cart = d->s->cart;
    y->k = (uint8_t)d->fs;
    y->desk = (uint8_t)d->desk;
    y->sc = (uint8_t)tscale(d->s);
    y->solid = (uint8_t)solid;
    y->stepped = moy_ui_depth()->stepped;
    y->nn = (uint8_t)tenths_of(y->num, fps * 10, 0);
    y->un = (uint8_t)(c->unit.n < sizeof(y->unit) ? c->unit.n : sizeof(y->unit));
    memcpy(y->unit, c->unit.p, y->un);
}

// The chip's box, its bottom right at the key's; the number's width in *nw.
static moy_ui_box_t chip_box(const chip_t *c, int *nw) {
    const chip_key_t *y = &c->key;
    int k = y->k, ch = (y->desk ? 26 : 16) * k, cpad = (y->desk ? 10 : 6) * k, gap = 3 * k;
    *nw = tw(&c->fm, (const uint8_t *)y->num, y->nn, y->sc);
    int cw = cpad + *nw + gap + tw(&c->fu, c->unit.p, c->unit.n, y->sc) + cpad;
    return (moy_ui_box_t){(int16_t)(y->right - cw), (int16_t)(y->bottom - ch), (int16_t)cw,
                          (int16_t)ch};
}

enum { CHIP_PILL = 1, CHIP_TEXT = 2 };

// The chip's parts: a flat pill, the number in the code face's digits, "fps" dim.
static void chip_paint(pd_t *d, const chip_t *c, moy_ui_box_t chip, int nw, int parts) {
    const chip_key_t *y = &c->key;
    int k = y->k, ch = chip.h, cpad = (y->desk ? 10 : 6) * k, gap = 3 * k;
    if (parts & CHIP_PILL) {
        rrect(d, chip.x, chip.y, chip.w, chip.h, ch / 2, 1, y->surf, k, y->edge);
    }
    if (parts & CHIP_TEXT) {
        text(d, &c->fm, (const uint8_t *)y->num, y->nn, chip.x + cpad, chip.y, ch, y->ink, y->sc);
        text(d, &c->fu, c->unit.p, c->unit.n, chip.x + cpad + nw + gap, chip.y, ch, y->dim, y->sc);
    }
}

// -- the chip kept (moy_ui_perf_kept) --------------------------------------------------
//
// The caller's buffer keeps the chip's last paint in parts, with the key it
// was painted from. The pixels that read nothing under them -- the pill's
// solid middle, its whole ring pixels and the text on them -- are kept as
// runs of pixels. Each pixel of the pill's antialiased rim is kept as the
// mix moy_shape gave it, a function of the pixel under it: per channel,
// (under * wu + k) / 15. A frame whose chip has the key mixes the rim over
// what lies there and lays the runs: the pixels the whole paint gives,
// whatever is under the chip, with no shape, no text and no measure.
//
// The number moves most frames (the fps is a moving average): its digits'
// band, the runs' pixels in its columns, is kept for the last few numbers
// apart from the rest, so a number of as many digits swaps its band in.
// The rest of the key moving keeps anew. Keeping paints the chip over rows
// of the buffer's own, never the canvas.
//
// What is kept is proved, never assumed. A pixel reads nothing under it when
// it comes out the same over black and over white, since every paint here
// mixes each channel on its own and monotonically in what lies under. The
// text lies on none of the rim, which its paints alone over black and white
// show, and a number's band holds all its ink. A rim pixel's mix is read off
// the pill painted over the flat greys 0 to 15 (a channel's value over u +
// 15 is its value over u plus wu) and checked over two more grounds. A chip
// any of that fails for, or too big for the buffer, is kept with no parts
// and paints whole.
//
// While the look's generation (the caller's `gen`, the console's look epoch),
// the place, the scale and the colours in the canvas's palette slots stay,
// the key is not worked out again: then the chip costs a frame its sink,
// that check and the pixels.

#define KEPT_MAGIC 0x6b706372u
#define KEPT_RUNS 160
#define KEPT_RIM 160
#define KEPT_PX 1024                // the chip's pixels at most
#define KEPT_NUMS 6                 // the numbers whose bands are kept
#define KEPT_BAND 448               // a band's pixels at most
#define KEPT_NONE 0xffffu

typedef struct {
    uint16_t pw;                    // the pixel (row * chip.w + column), wu above RIM_WU
    uint16_t k[3];                  // red, green, blue: (under * wu + k) / 15
} rim_t;

#define RIM_WU 12
#define RIM_P(e) ((e)->pw & ((1u << RIM_WU) - 1u))
#define RIM_W(e) ((e)->pw >> RIM_WU)

typedef struct {
    uint32_t magic;
    chip_key_t key;                 // its number blank: the chip's but for the digits
    int32_t gen;                    // the look epoch
    int16_t fps;                    // the number px holds
    uint8_t slot[4];                // the palette slots of surf, ink, dim and the border
    uint16_t line;                  // the border's colour the edge was mixed from
    moy_ui_box_t chip;
    int16_t nw, bx, bw;             // the number's width; its band, columns bx to bx + bw
    uint16_t runs, rims, tick;      // runs KEPT_NONE: not kept, the chip paints whole
    int16_t num[KEPT_NUMS];         // the number each band holds, -1 none
    uint16_t used[KEPT_NUMS];       // ...and the tick it was last laid
    uint16_t run[2 * KEPT_RUNS];    // each run's first pixel, its length
    rim_t rim[KEPT_RIM];
} kept_t;

typedef struct {
    kept_t *k;
    uint16_t *px;                   // the runs' pixels, the number's band the number's
    uint16_t *scratch;              // the rows a paint is kept from
    uint16_t *band;                 // KEPT_NUMS bands
} keep_t;

static int keep_at(void *buf, size_t len, keep_t *o) {
    uintptr_t a = ((uintptr_t)buf + 7u) & ~(uintptr_t)7u;
    size_t skip = a - (uintptr_t)buf;
    size_t need = sizeof(kept_t) + (2 * KEPT_PX + KEPT_NUMS * KEPT_BAND) * sizeof(uint16_t);
    if (buf == NULL || len < skip + need) {
        return 0;
    }
    o->k = (kept_t *)a;
    o->px = (uint16_t *)(o->k + 1);
    o->scratch = o->px + KEPT_PX;
    o->band = o->scratch + KEPT_PX;
    return 1;
}

static void scratch_fill(uint16_t *px, int n, uint16_t wire) {
    for (int i = 0; i < n; i++) {
        px[i] = wire;
    }
}

static uint16_t ground_of(int r, int g, int b) {      // canonical
    return (uint16_t)((r << 11) | (g << 5) | b);
}

static int ch_of(uint16_t canon, int c) {
    return c == 0 ? canon >> 11 : c == 1 ? (canon >> 5) & 63 : canon & 31;
}

static uint16_t rim_mix(const rim_t *e, uint16_t canon) {
    int wu = RIM_W(e);
    int r = ((canon >> 11) * wu + e->k[0]) / 15;
    int g = (((canon >> 5) & 63) * wu + e->k[1]) / 15;
    int b = ((canon & 31) * wu + e->k[2]) / 15;
    return (uint16_t)((r << 11) | (g << 5) | b);
}

// Whether pixel p is a run's (the runs in order, `r` the cursor).
static int in_run(const kept_t *k, int p, int *r) {
    while (*r < k->runs && p >= k->run[2 * *r] + k->run[2 * *r + 1]) {
        (*r)++;
    }
    return *r < k->runs && p >= k->run[2 * *r];
}

// The row of the scratch a chip of box `chip` is kept from: `row` the
// canvas's row with its pixels in `scratch`, `e` its parts' draw.
static void scratch_pd(const pd_t *d, int desk, moy_ui_box_t chip, uint16_t *scratch,
                       moy_canvas_row_t *row, moy_ui_sink_t *s, pd_t *e) {
    int w = chip.w, h = chip.h;
    *row = *d->row;
    row->px = scratch;
    row->cap = (uint32_t)(w * h);
    row->buf = 0;
    row->w = (uint16_t)w;
    row->h = (uint16_t)h;
    row->st[MOY_ST_W] = w;
    row->st[MOY_ST_H] = h;
    row->st[MOY_ST_CAM_X] = chip.x;
    row->st[MOY_ST_CAM_Y] = chip.y;
    row->st[MOY_ST_CX0] = 0;
    row->st[MOY_ST_CY0] = 0;
    row->st[MOY_ST_CX1] = w;
    row->st[MOY_ST_CY1] = h;
    row->st[MOY_ST_DMA_MIN] = 0;
    *s = *d->s;
    s->dst = row;
    fill_pd(s, e, d->fs, desk);
}

// The rim's mixes, read off the pill over the flat greys into `k`, with
// `mask` three words a rim pixel to work in; 0 where one is no such mix.
static int rim_read(pd_t *e, const chip_t *c, kept_t *k, uint16_t *scratch, int n,
                    uint16_t *mask) {
    static const uint8_t order[16] = {0, 15, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14};
    for (int s = 0; s < 16; s++) {
        int u = order[s];
        scratch_fill(scratch, n, moy_shape_wire(ground_of(u, u, u)));
        chip_paint(e, c, k->chip, k->nw, CHIP_PILL);
        for (int i = 0; i < k->rims; i++) {
            rim_t *m = &k->rim[i];
            uint16_t *ms = &mask[3 * i];
            uint16_t v = moy_shape_wire(scratch[RIM_P(m)]);
            for (int ch = 0; ch < 3; ch++) {
                int f = ch_of(v, ch);
                if (u == 0) {
                    m->k[ch] = (uint16_t)(15 * f);
                    ms[ch] = 0x7fff;
                } else if (u == 15) {
                    int wu = f - m->k[ch] / 15;
                    if (wu < 0 || wu > 15 || (ch > 0 && wu != (int)RIM_W(m))) {
                        return 0;
                    }
                    m->pw = (uint16_t)(RIM_P(m) | ((unsigned)wu << RIM_WU));
                } else {
                    // the offsets o for which (u * wu + k + o) / 15 is f
                    int lo = 15 * f - u * (int)RIM_W(m) - m->k[ch], hi = lo + 14;
                    lo = lo < 0 ? 0 : lo;
                    hi = hi > 14 ? 14 : hi;
                    ms[ch] &= lo > hi ? 0u
                                      : (uint16_t)(((1u << (hi + 1)) - 1u) & ~((1u << lo) - 1u));
                }
            }
        }
    }
    int kept = 0;
    for (int i = 0; i < k->rims; i++) {
        rim_t *m = &k->rim[i];
        const uint16_t *ms = &mask[3 * i];
        int same = RIM_W(m) == 15;
        for (int ch = 0; ch < 3; ch++) {
            if (ms[ch] == 0) {
                return 0;
            }
            int o = 0;
            while (!(ms[ch] & (1u << o))) {
                o++;
            }
            m->k[ch] = (uint16_t)(m->k[ch] + o);
            same = same && m->k[ch] == 0;
        }
        if (!same) {                // a pixel the pill leaves as it is needs no mix
            k->rim[kept++] = *m;
        }
    }
    k->rims = (uint16_t)kept;
    for (int g = 0; g < 2; g++) {   // the mixes over two grounds they were not read from
        uint16_t under = g ? ground_of(31, 63, 31) : ground_of(19, 44, 7);
        scratch_fill(scratch, n, moy_shape_wire(under));
        chip_paint(e, c, k->chip, k->nw, CHIP_PILL);
        for (int i = 0; i < k->rims; i++) {
            if (moy_shape_wire(scratch[RIM_P(&k->rim[i])]) != rim_mix(&k->rim[i], under)) {
                return 0;
            }
        }
    }
    return 1;
}

// The band of number `fps` (the chip `c` paints) into band slot `b`, from
// the chip painted whole over black and white: 0 unless the runs outside
// the band are the kept ones, the band's runs read nothing under them and
// the rim is the pill's alone.
static int band_keep(const pd_t *d, int desk, const chip_t *c, const keep_t *o, int b, int fps) {
    kept_t *k = o->k;
    int w = k->chip.w, n = w * k->chip.h, nw;
    moy_ui_box_t box = chip_box(c, &nw);
    if (nw != k->nw || memcmp(&box, &k->chip, sizeof(box)) != 0) {
        return 0;
    }
    moy_canvas_row_t row;
    moy_ui_sink_t s;
    pd_t e;
    scratch_pd(d, desk, k->chip, o->scratch, &row, &s, &e);
    uint16_t *band = o->band + b * KEPT_BAND;
    for (int pass = 0; pass < 2; pass++) {
        uint16_t under = pass ? 0xffff : 0x0000;
        scratch_fill(o->scratch, n, under);
        chip_paint(&e, c, k->chip, k->nw, CHIP_PILL | CHIP_TEXT);
        int r = 0, ri = 0;
        for (int p = 0; p < n; p++) {
            int j = p % w, in = j >= k->bx && j < k->bx + k->bw;
            uint16_t v = o->scratch[p];
            if (in_run(k, p, &r)) {
                uint16_t *keep = in ? &band[(p / w) * k->bw + j - k->bx] : &o->px[p];
                if (in && !pass) {
                    *keep = v;
                } else if (v != *keep) {
                    return 0;
                }
                continue;
            }
            while (ri < k->rims && (int)RIM_P(&k->rim[ri]) < p) {
                ri++;
            }
            uint16_t pill = ri < k->rims && (int)RIM_P(&k->rim[ri]) == p
                ? moy_shape_wire(rim_mix(&k->rim[ri], moy_shape_wire(under))) : under;
            if (v != pill) {
                return 0;
            }
        }
    }
    k->num[b] = (int16_t)fps;
    return 1;
}

// The band of number `fps` laid into the runs' pixels, kept first if no
// slot holds it; 0 if it cannot be kept.
static int band_lay(const pd_t *d, int desk, const chip_t *c, const keep_t *o, int fps) {
    kept_t *k = o->k;
    int b = -1, old = 0;
    for (int i = 0; i < KEPT_NUMS; i++) {
        if (k->num[i] == fps) {
            b = i;
            break;
        }
        if (k->num[i] < 0) {
            old = k->num[old] < 0 ? old : i;
        } else if (k->num[old] >= 0
                   && (uint16_t)(k->tick - k->used[i]) > (uint16_t)(k->tick - k->used[old])) {
            old = i;
        }
    }
    if (b < 0) {
        if (c == NULL) {
            return -1;
        }
        b = old;
        k->num[b] = -1;
        if (!band_keep(d, desk, c, o, b, fps)) {
            return 0;
        }
    }
    const uint16_t *band = o->band + b * KEPT_BAND;
    int w = k->chip.w;
    for (int i = 0; i < k->chip.h; i++) {
        memcpy(o->px + i * w + k->bx, band + i * k->bw, (size_t)k->bw * sizeof(uint16_t));
    }
    k->used[b] = ++k->tick;
    k->fps = (int16_t)fps;
    return 1;
}

// Keep the chip of `c` in `o`, from its paints over a row of the scratch.
static void kept_build(const pd_t *d, int desk, const chip_t *c, const keep_t *o, int fps) {
    kept_t *k = o->k;
    int nw;
    moy_ui_box_t chip = chip_box(c, &nw);
    k->magic = KEPT_MAGIC;
    k->key = c->key;
    memset(k->key.num, 0, sizeof(k->key.num));
    k->chip = chip;
    k->nw = (int16_t)nw;
    k->runs = KEPT_NONE;
    k->rims = 0;
    for (int i = 0; i < KEPT_NUMS; i++) {
        k->num[i] = -1;
    }
    int w = chip.w, h = chip.h, n = w * h;
    int gap = 3 * c->key.k, bx = (c->key.desk ? 10 : 6) * c->key.k - gap;
    k->bx = (int16_t)(bx < 0 ? 0 : bx);
    k->bw = (int16_t)(nw + 2 * gap);
    if (w <= 0 || h <= 0 || n > KEPT_PX || k->bx + k->bw > w || k->bw * h > KEPT_BAND) {
        return;
    }
    moy_canvas_row_t row;
    moy_ui_sink_t s;
    pd_t e;
    scratch_pd(d, desk, chip, o->scratch, &row, &s, &e);
    uint16_t *px = o->px, *scratch = o->scratch;
    // the pixels the same over black and white: the runs
    scratch_fill(scratch, n, 0x0000);
    chip_paint(&e, c, chip, nw, CHIP_PILL | CHIP_TEXT);
    memcpy(px, scratch, (size_t)n * sizeof(uint16_t));
    scratch_fill(scratch, n, 0xffff);
    chip_paint(&e, c, chip, nw, CHIP_PILL | CHIP_TEXT);
    int runs = 0, rims = 0;
    for (int i = 0; i < h; i++) {
        for (int j = 0; j < w;) {
            int p = i * w + j;
            if (scratch[p] != px[p]) {
                if (rims == KEPT_RIM) {
                    return;
                }
                k->rim[rims++].pw = (uint16_t)p;
                j++;
                continue;
            }
            int q = p;
            while (j < w && scratch[q] == px[q]) {
                j++;
                q++;
            }
            if (runs == KEPT_RUNS) {
                return;
            }
            k->run[2 * runs] = (uint16_t)p;
            k->run[2 * runs + 1] = (uint16_t)(q - p);
            runs++;
        }
    }
    k->runs = (uint16_t)runs;
    // the text alone, over black and over white: on none of the rim
    for (int pass = 0; pass < 2; pass++) {
        uint16_t under = pass ? 0xffff : 0x0000;
        scratch_fill(scratch, n, under);
        chip_paint(&e, c, chip, nw, CHIP_TEXT);
        int r = 0;
        for (int p = 0; p < n; p++) {
            if (!in_run(k, p, &r) && scratch[p] != under) {
                k->runs = KEPT_NONE;
                return;
            }
        }
    }
    k->rims = (uint16_t)rims;
    if (!rim_read(&e, c, k, scratch, n, o->band) || band_lay(d, desk, c, o, fps) != 1) {
        k->runs = KEPT_NONE;
        k->rims = 0;
    }
}

// The kept chip on `d`: the rim mixed over what lies there, the runs laid,
// clipped as every fill here is.
static void kept_paint(pd_t *d, const kept_t *k, const uint16_t *px) {
    const moy_text_target_t *t = &d->t;
    if (t->px == NULL || t->dw <= 0) {
        return;
    }
    int w = k->chip.w, ox = k->chip.x - t->cam_x, oy = k->chip.y - t->cam_y;
    int x0 = t->cx0 > 0 ? t->cx0 : 0, x1 = t->cx1 < t->dw ? t->cx1 : t->dw;
    int rows = (int)(t->cap / (size_t)t->dw);
    int y0 = t->cy0 > 0 ? t->cy0 : 0, y1 = t->cy1 < rows ? t->cy1 : rows;
    for (int i = 0; i < k->rims; i++) {
        const rim_t *e = &k->rim[i];
        int p = (int)RIM_P(e), Y = oy + p / w, X = ox + p % w;
        if (Y >= y0 && Y < y1 && X >= x0 && X < x1) {
            uint16_t *q = t->px + (size_t)Y * (size_t)t->dw + X;
            *q = moy_gfx_order(rim_mix(e, moy_gfx_order(*q)));
        }
    }
    for (int r = 0; r < k->runs; r++) {
        int p = k->run[2 * r], n = k->run[2 * r + 1];
        int Y = oy + p / w, X = ox + p % w;
        if (Y < y0 || Y >= y1) {
            continue;
        }
        int a = X > x0 ? X : x0, b = X + n < x1 ? X + n : x1;
        if (a < b) {
            memcpy(t->px + (size_t)Y * (size_t)t->dw + a, px + p + (a - X),
                   (size_t)(b - a) * sizeof(uint16_t));
        }
    }
    d->row->st[MOY_ST_N_FILL]++;
}

// The palette slot a token's colour is (pal()'s index).
static uint8_t slot_of(const pd_t *d, int token, int alt) {
    return (uint8_t)moy_ui_pidx(d->s->cart, tok(d, token, alt));
}

// Whether the kept chip's key is this frame's, all but the number, without
// the key worked out: the look's generation, the place, the scale and the
// colours its palette slots hold all as they were.
static int kept_holds(const pd_t *d, const kept_t *k, int right, int bottom,
                      moy_ui_span_t words, int gen) {
    const chip_key_t *y = &k->key;
    if (k->magic != KEPT_MAGIC || k->gen != gen || y->right != right || y->bottom != bottom
        || y->look != d->s->look || y->cart != d->s->cart || y->k != d->fs
        || y->desk != d->desk || y->sc != tscale(d->s)) {
        return 0;
    }
    const uint16_t *p = d->row->pal;
    if (p[k->slot[0]] != y->surf || p[k->slot[1]] != y->ink || p[k->slot[2]] != y->dim
        || p[k->slot[3]] != k->line) {
        return 0;
    }
    moy_ui_span_t unit = word_at(words, 5);
    return unit.n == y->un && memcmp(unit.p, y->unit, y->un) == 0;
}

int moy_ui_perf_kept(const moy_ui_sink_t *s, int right, int bottom, int fps,
                     moy_ui_span_t words, int fs, int desk, int draw, int gen, void *buf,
                     size_t len, moy_ui_box_t *out) {
    keep_t o;
    if (!keep_at(buf, len, &o)) {
        return MOY_UI_BAD;
    }
    kept_t *k = o.k;
    pd_t d;
    open_pd(s, &d, fs, desk);
    chip_t c;
    char num[8];
    int held = kept_holds(&d, k, right, bottom, words, gen)
               && tenths_of(num, fps * 10, 0) == k->key.nn && k->runs != KEPT_NONE;
    if (held && fps != k->fps) {
        held = band_lay(&d, desk, NULL, &o, fps) == 1;
    }
    if (!held) {
        chip_of(&d, right, bottom, fps, words, &c);
        chip_key_t y = c.key;
        memset(y.num, 0, sizeof(y.num));
        int nw;
        moy_ui_box_t box = chip_box(&c, &nw);
        if (k->magic != KEPT_MAGIC || memcmp(&k->key, &y, sizeof(y)) != 0 || nw != k->nw
            || memcmp(&box, &k->chip, sizeof(box)) != 0) {
            kept_build(&d, desk, &c, &o, fps);
        } else if (k->runs != KEPT_NONE && fps != k->fps && band_lay(&d, desk, &c, &o, fps) != 1) {
            k->runs = KEPT_NONE;
        }
        k->gen = gen;
        k->slot[0] = slot_of(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL);
        k->slot[1] = slot_of(&d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK);
        k->slot[2] = slot_of(&d, MOY_UI_T_INK_DIM, MOY_UI_T_CHROME_INK_DIM);
        k->slot[3] = slot_of(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE);
        k->line = c.line;
    }
    if (out != NULL) {
        *out = k->chip;
    }
    if (!draw) {
        return MOY_UI_OK;
    }
    if (k->runs == KEPT_NONE) {                 // never held: `c` is this frame's
        chip_paint(&d, &c, k->chip, k->nw, CHIP_PILL | CHIP_TEXT);
    } else {
        kept_paint(&d, k, o.px);
    }
    return MOY_UI_OK;
}

int moy_ui_perf(const moy_ui_sink_t *s, int right, int bottom, int fps, const int16_t *parts,
                int frame, int detail, moy_ui_span_t words, int fs, int desk, int draw,
                moy_ui_box_t *out) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int k = d.fs, dk = dark(&d);
    chip_t c;
    chip_of(&d, right, bottom, fps, words, &c);
    int sc = c.key.sc, solid = c.key.solid;
    pf_t fm = c.fm, fu = c.fu;
    uint16_t surf = c.key.surf, ink = c.key.ink, dim = c.key.dim, line = c.line;
    int nw;
    moy_ui_box_t chip = chip_box(&c, &nw);
    moy_ui_box_t all = chip;
    // the card over it: the frame against its budget, then each part's row
    int w = (d.desk ? 176 : 150) * k, rh = (d.desk ? 20 : 13) * k, pad = (d.desk ? 10 : 7) * k;
    int bh = (d.desk ? 6 : 4) * k, bgap = (d.desk ? 8 : 6) * k;
    int h = pad + rh + bh + bgap + 4 * rh + pad;
    moy_ui_box_t card = {(int16_t)(right - w), (int16_t)(chip.y - (d.desk ? 8 : 4) * k - h),
                         (int16_t)w, (int16_t)h};
    if (detail) {
        all.x = card.x < chip.x ? card.x : chip.x;
        all.w = (int16_t)(right - all.x);
        all.y = card.y;
        all.h = (int16_t)(bottom - card.y);
    }
    if (out != NULL) {
        *out = all;
    }
    if (!draw) {
        return MOY_UI_OK;
    }
    chip_paint(&d, &c, chip, nw, CHIP_PILL | CHIP_TEXT);
    if (!detail) {
        return MOY_UI_OK;
    }
    int r = (d.desk ? 8 : 6) * k;
    rrect(&d, card.x, card.y, card.w, card.h, r, 1, surf, solid ? 2 * k : k, solid ? ink : line);
    uint16_t hue[3] = {
        pal(&d, tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT)),
        moy_shape_wire(moy_theme_rgb565(MOY_THEME_RGB | (dk ? 0x5fd0c0 : 0x138a7e))),
        moy_shape_wire(moy_theme_rgb565(MOY_THEME_RGB | (dk ? 0xf0b85a : 0xb7791f))),
    };
    if (solid) {
        hue[0] = hue[1] = hue[2] = ink;
    }
    char v[8];
    int x0 = card.x + pad, x1 = card.x + w - pad, y = card.y + pad;
    moy_ui_span_t head = word_at(words, 0), ms = word_at(words, 6);
    text(&d, &fu, head.p, head.n, x0, y, rh, ink, sc);
    int msw = tw(&fm, ms.p, ms.n, sc);
    int vn = tenths_of(v, frame, 1);
    text(&d, &fm, ms.p, ms.n, x1 - msw, y, rh, ink, sc);
    int vw = tw(&fm, (const uint8_t *)v, (size_t)vn, sc) + tw(&fm, (const uint8_t *)" ", 1, sc);
    text(&d, &fm, (const uint8_t *)v, (size_t)vn, x1 - msw - vw, y, rh, ink, sc);
    y += rh;
    int bw = x1 - x0, bx = x0;
    fill(&d, x0, y, bw, bh, solid ? pal(&d, tok(&d, MOY_UI_T_PANEL, MOY_UI_T_SURFACE))
                                  : mix(line, surf, 51));
    int budget = 333;                       // 33.3 ms, a 30 fps frame
    for (int i = 0; i < 3; i++) {
        int seg = bw * (parts[i] < 0 ? 0 : parts[i]) / budget;
        seg = bx + seg > x1 ? x1 - bx : seg;
        perf_fill(&d, i, bx, y, seg - k, bh, hue[i], solid);
        bx += seg;
    }
    y += bh + bgap;
    int sw = (d.desk ? 8 : 6) * k;
    for (int i = 0; i < 4; i++) {
        if (i < 3) {
            perf_fill(&d, i, x0, y + (rh - sw) / 2, sw, sw, hue[i], solid);
        }
        moy_ui_span_t nm = word_at(words, i + 1);
        text(&d, &fu, nm.p, nm.n, x0 + sw + (d.desk ? 8 : 5) * k, y, rh, solid ? ink : dim, sc);
        vn = tenths_of(v, parts[i], 1);
        int w2 = tw(&fm, (const uint8_t *)v, (size_t)vn, sc);
        text(&d, &fm, (const uint8_t *)v, (size_t)vn, x1 - w2, y, rh, ink, sc);
        y += rh;
    }
    return MOY_UI_OK;
}

// -- a month --------------------------------------------------------------------------

int moy_ui_month_h(int weeks, int fs, int desk) {
    int k = fs < 1 ? 1 : fs;
    return ((desk ? 30 : 22) + (desk ? 22 : 26) + weeks * (desk ? 30 : 21)) * k;
}

int moy_ui_month(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t title,
                 moy_ui_span_t days, int first, int n, int today, int chevrons, int fs, int desk,
                 moy_ui_box_t chev[2]) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s), k = d.fs;
    pf_t ft = font_of(&d, MOY_UI_FONT_TITLE), fc = font_of(&d, MOY_UI_FONT_CAPTION);
    pf_t fu = font_of(&d, MOY_UI_FONT_UI);
    int head = (d.desk ? 30 : 22) * k, cap = (d.desk ? 22 : 26) * k;
    int pitch = (d.desk ? 30 : 21) * k;
    int weeks = (first + n + 6) / 7;
    if (weeks > 0 && head + cap + weeks * pitch > b.h) {
        // a box shorter than the month's height: its weeks' rows tighten into it
        int fit = (b.h - head - cap) / weeks;
        pitch = fit < k ? k : fit;
    }
    uint16_t ink = pal(&d, tok(&d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK));
    uint16_t dim = pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_CHROME_INK_DIM));
    int cw = b.w / 7, gx = b.x + (b.w - 7 * cw) / 2;
    int room = b.w;
    if (chevrons) {
        // the two chevrons at the head's right, each a tap's square
        int side = (d.desk ? 24 : 26) * k;
        for (int i = 0; i < 2; i++) {
            moy_ui_box_t cb = {(int16_t)(b.x + b.w - (2 - i) * side), b.y, (int16_t)side,
                               (int16_t)head};
            if (chev != NULL) {
                chev[i] = cb;
            }
            static const uint8_t back[] = "back", fwd[] = "forward";
            const uint8_t *nm = i ? fwd : back;
            size_t nn = i ? 7 : 4;
            moy_ui_box_t ib = {(int16_t)(cb.x + (cb.w - 16 * k) / 2),
                               (int16_t)(cb.y + (cb.h - 16 * k) / 2), (int16_t)(16 * k),
                               (int16_t)(16 * k)};
            icon_d(&d, moy_ui_icon_slot(nm, nn), moy_ui_icon_glyph(nm, nn), ib,
                   tok(&d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK));
        }
        room = b.w - 2 * side;
    }
    text_cut(&d, &ft, title, gx, b.y, head, room - (gx - b.x), ink, sc);
    // the weekdays' initials, one a column
    size_t at = 0;
    for (int i = 0; i < 7 && at < days.n; i++) {
        size_t e = at + 1;
        while (e < days.n && (days.p[e] & 0xC0) == 0x80) {
            e++;
        }
        int w = tw(&fc, days.p + at, e - at, sc);
        text(&d, &fc, days.p + at, e - at, gx + i * cw + (cw - w) / 2, b.y + head, cap, dim, sc);
        at = e;
    }
    int gy = b.y + head + cap;
    int disc = (d.desk ? 28 : 20) * k;
    disc = disc > cw ? cw : disc;
    disc = disc > pitch ? pitch : disc;
    int solid = solid_marks();
    for (int day = 1; day <= n; day++) {
        int i = first + day - 1;
        int col = i % 7, row = i / 7;
        int cx = gx + col * cw, cy = gy + row * pitch;
        char num[3];
        int nl = day < 10 ? 1 : 2;
        num[0] = (char)(day < 10 ? '0' + day : '0' + day / 10);
        num[1] = (char)('0' + day % 10);
        const pf_t *f = day == today ? &ft : &fu;
        uint16_t c = col >= 5 ? dim : ink;
        if (day == today) {
            // today on a disc of `value`, its number bold in `value_ink`
            int dx = cx + (cw - disc) / 2, dy = cy + (pitch - disc) / 2;
            rrect(&d, dx, dy, disc, disc, disc / 2, 1,
                  pal(&d, solid ? tok(&d, MOY_UI_T_INK, MOY_UI_T_INK)
                                : tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT)), 0, 0);
            c = pal(&d, solid ? tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL)
                              : tok(&d, MOY_UI_T_VALUE_INK, MOY_UI_T_PANEL));
        }
        int w = tw(f, (const uint8_t *)num, (size_t)nl, sc);
        text(&d, f, (const uint8_t *)num, (size_t)nl, cx + (cw - w) / 2, cy, pitch, c, sc);
    }
    return MOY_UI_OK;
}

// -- the page ---------------------------------------------------------------------------

int moy_ui_page_ground(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t title, int fs,
                       int desk, moy_ui_box_t *content) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    fill(&d, b.x, b.y, b.w, b.h, ground(&d));
    moy_ui_box_t ct = b;
    if (title.n) {
        int sh = metric(MOY_UI_K_PANEL, MOY_UI_M_PANEL_STRIP) * d.fs;
        sh = sh > b.h ? b.h : sh;
        pf_t f = font_of(&d, MOY_UI_FONT_TITLE);
        int sc = tscale(s);
        text_cut(&d, &f, title, b.x + gm(MOY_UI_M_GROUP_PAD, fs), b.y, sh,
                 b.w - 2 * gm(MOY_UI_M_GROUP_PAD, fs), pal(&d, tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK)), sc);
        ct.y = (int16_t)(ct.y + sh);
        ct.h = (int16_t)(ct.h - sh);
    }
    if (content != NULL) {
        *content = ct;
    }
    return MOY_UI_OK;
}

moy_ui_box_t moy_ui_thumb_track(moy_ui_box_t v, int fs) {
    return (moy_ui_box_t){(int16_t)(v.x + v.w - 3 * fs), v.y, (int16_t)(2 * fs), v.h};
}

int moy_ui_thumb(const moy_ui_sink_t *s, moy_ui_box_t v, int rows, int scroll, int fs,
                 int desk) {
    if (rows <= v.h || v.h <= 0) {
        return MOY_UI_OK;
    }
    pd_t d;
    open_pd(s, &d, fs, desk);
    moy_ui_box_t t = moy_ui_thumb_track(v, fs);
    int w = t.w, x = t.x;
    int th = (int)((int32_t)v.h * v.h / rows);
    if (th < 8 * fs) {
        th = 8 * fs;
    }
    int room = rows - v.h;
    scroll = scroll < 0 ? 0 : (scroll > room ? room : scroll);
    int ty = v.y + (int)((int32_t)(v.h - th) * scroll / room);
    fill(&d, x, v.y, w, v.h, rule_ink(&d));
    fill(&d, x, ty, w, th, pal(&d, tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_DIM)));
    return MOY_UI_OK;
}

int moy_ui_fade(const moy_ui_sink_t *s, moy_ui_box_t b, int ci, int up, int fs, int desk) {
    if (b.w <= 0 || b.h <= 0) {
        return MOY_UI_OK;
    }
    pd_t d;
    open_pd(s, &d, fs, desk);
    uint16_t g;
    if (ci == MOY_UI_FADE_WELL) {
        g = pal(&d, tok(&d, MOY_UI_T_LCD, MOY_UI_T_SUNK));
    } else if (ci == MOY_UI_FADE_CARD) {
        g = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    } else if (ci != MOY_UI_DEFAULT) {
        g = pal(&d, ci);
    } else {
        g = ground(&d);
    }
    moy_text_target_t *t = &d.t;
    int x0 = b.x - t->cam_x, x1 = x0 + b.w;
    x0 = x0 > t->cx0 ? x0 : t->cx0;
    x1 = x1 < t->cx1 ? x1 : t->cx1;
    for (int j = 0; j < b.h && x0 < x1; j++) {
        int k = (j + 1) * 255 / (b.h + 1);          // the edge's row nearly the colour
        int y = (up ? b.y + b.h - 1 - j : b.y + j) - t->cam_y;
        if (y < t->cy0 || y >= t->cy1) {
            continue;
        }
        // a row mostly lies over a few colours, and over text over two by
        // turns, its ground and its ink: the last two met are kept mixed
        uint16_t *row = &t->px[(size_t)y * (size_t)t->dw];
        uint16_t f0 = row[x0], t0 = mix(f0, g, k), f1 = f0, t1 = t0;
        for (int x = x0; x < x1; x++) {
            uint16_t p = row[x];
            if (p == f0) {
                row[x] = t0;
            } else if (p == f1) {
                row[x] = t1;
            } else {
                f1 = f0;
                t1 = t0;
                f0 = p;
                t0 = mix(p, g, k);
                row[x] = t0;
            }
        }
    }
    d.row->st[MOY_ST_N_FILL]++;
    return MOY_UI_OK;
}

// -- a part's ground --------------------------------------------------------------------

int moy_ui_well(const moy_ui_sink_t *s, moy_ui_box_t b, int flags, int fill, int fs,
                 int desk) {
    if (b.w <= 0 || b.h <= 0) {
        return MOY_UI_OK;
    }
    pd_t d;
    open_pd(s, &d, fs, desk);
    const moy_ui_depth_t *dp = moy_ui_depth();
    const moy_ui_display_t *ds = moy_ui_display();
    int cap = desk ? 10 : 8;
    int r = (dp->key_r < cap ? dp->key_r : cap) * d.fs;
    moy_shape_paint_t p;
    memset(&p, 0, sizeof(p));
    p.n = 1;
    p.c[0] = pal(&d, fill >= 0 ? fill : tok(&d, MOY_UI_T_LCD, MOY_UI_T_SUNK));
    moy_shape_rrect_t sp;
    memset(&sp, 0, sizeof(sp));
    for (int k = 0; k < 4; k++) {
        sp.r[k] = (uint8_t)(r > 255 ? 255 : r);
    }
    sp.stepped = dp->stepped;
    sp.fill = &p;
    sp.line_lo = -1;
    if (ds->bevel != MOY_UI_BEVEL_NONE) {
        uint16_t hi = pal(&d, tok(&d, MOY_UI_T_SHADE_HI, MOY_UI_T_SURFACE));
        uint16_t lo = pal(&d, tok(&d, MOY_UI_T_SHADE_LO, MOY_UI_T_EDGE));
        int in = ds->bevel == MOY_UI_BEVEL_IN;
        sp.line = (uint8_t)d.fs;
        sp.line_hi = in ? lo : hi;          // the top and left edges
        sp.line_lo = in ? hi : lo;
    } else if (ds->border_w > 0 && set(ds->border_c)) {
        sp.line = (uint8_t)(ds->border_w * d.fs);
        sp.line_hi = val(&d, ds->border_c);
    }
    moy_shape_rrect(&d.t, b.x, b.y, b.w, b.h, &sp);
    d.row->st[MOY_ST_N_FILL]++;
    const moy_ui_marks_t *m = moy_ui_marks();
    int mi = -1;
    if (flags & MOY_UI_F_ON) {
        moy_ui_current_in(s, b, MOY_UI_ITEM_CELL, r, s->shown ? 0 : MOY_UI_MARK_BACK,
                          d.fs, &mi, 0);
    }
    if ((flags & MOY_UI_F_FOCUS) && m->active) {
        moy_ui_focus_in(s, b, MOY_UI_ITEM_CELL, r, (flags & MOY_UI_F_ON) ? MOY_UI_MARK_BOTH : 0,
                        d.fs, NULL, &mi, 0);
    }
    return MOY_UI_OK;
}

// -- groups ---------------------------------------------------------------------------

int moy_ui_group_r(int fs) {
    const moy_ui_depth_t *dp = moy_ui_depth();
    int r = gm(MOY_UI_M_GROUP_R, fs);
    int cr = dp->card_r * (fs < 1 ? 1 : fs);
    return cr < r ? cr : r;
}

// The card's ring: the look's `card.frame`, else a dark theme rings its cards.
static int card_line(const pd_t *d) {
    const moy_ui_depth_t *dp = moy_ui_depth();
    if (dp->quiet && d->win == 2) {
        return 0;               // a popover's groups stand on its own card
    }
    if (dp->card_line > 0) {
        return dp->card_line * d->fs;
    }
    if (dark(d)) {
        return d->fs;
    }
    // a light card in its page's ground's colour (Contrast Light's white on
    // white) is its line alone
    uint16_t g = ground(d);
    return !ratio_ge(pal(d, tok(d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL)), g, 21, 20)
               ? d->fs
               : 0;
}

// The card's shape from its top to `bottom` (exclusive), drawn where the clip lets it.
static void card(pd_t *d, moy_ui_box_t c, int bottom) {
    const moy_ui_depth_t *dp = moy_ui_depth();
    uint16_t lc = dp->card_line > 0 && set(dp->card_line_c)
                      ? val(d, dp->card_line_c)
                      : pal(d, tok(d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
    rrect(d, c.x, c.y, c.w, bottom - c.y, moy_ui_group_r(d->fs), 1,
          pal(d, tok(d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL)), card_line(d), lc);
}

// Where a row on a card wears its marks: inside the card's frame, so the
// frame runs past them unbroken (its top too on the card's first row, its
// foot on the last), and under the rule over the row, so the rules beside a
// marked row stay. A mark that fills the row takes the card's corners on its
// first and last rows (*flags MOY_UI_MARK_TOP and MOY_UI_MARK_FOOT, *r their
// radius inside the frame).
static moy_ui_box_t on_card_mark(const pd_t *d, moy_ui_box_t b, int first, int last, int *flags,
                                 int *r) {
    *flags = 0;
    *r = 0;
    if (d->desk) {
        if (moy_ui_depth()->quiet && moy_ui_depth()->key_r > 1) {
            // a plate of its own, clear of the page's edges and of the row's rules
            *r = 6 * d->fs;
            b.x = (int16_t)(b.x + 4 * d->fs);
            b.w = (int16_t)(b.w - 8 * d->fs);
            b.y = (int16_t)(b.y + 2 * d->fs);
            b.h = (int16_t)(b.h - 3 * d->fs);
        }
        return b;
    }
    int f = card_line(d);
    f = f > 0 ? f : 0;
    *flags = (first ? MOY_UI_MARK_TOP : 0) | (last ? MOY_UI_MARK_FOOT : 0);
    int cr = moy_ui_group_r(d->fs) - f;
    *r = *flags && cr > 0 ? cr : 0;
    int top = first ? f : d->fs, foot = last ? f : 0;
    return (moy_ui_box_t){(int16_t)(b.x + f), (int16_t)(b.y + top), (int16_t)(b.w - 2 * f),
                          (int16_t)(b.h - top - foot)};
}

static void clip_to(pd_t *d, int x, int y, int w, int h) {
    int x0 = x - d->t.cam_x, y0 = y - d->t.cam_y;
    d->t.cx0 = x0 > d->t.cx0 ? x0 : d->t.cx0;
    d->t.cy0 = y0 > d->t.cy0 ? y0 : d->t.cy0;
    d->t.cx1 = x0 + w < d->t.cx1 ? x0 + w : d->t.cx1;
    d->t.cy1 = y0 + h < d->t.cy1 ? y0 + h : d->t.cy1;
}

int moy_ui_group_band(const moy_ui_sink_t *s, moy_ui_box_t c, moy_ui_box_t row, int first,
                      int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    uint16_t line = pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
    if (d.desk) {
        if (desk & MOY_UI_CARDED) {
            // the ring's sides beside the row, its top over the first
            int top = first == 1 ? c.y : row.y, r = moy_ui_group_r(fs);
            pd_t k = d;
            clip_to(&k, c.x, top, c.w, row.y + row.h - top);
            rrect(&k, c.x, c.y, c.w, row.y + row.h + r + 2 * d.fs - c.y, r, 0, 0, d.fs, line);
        }
        if (!first) {
            int in = (desk & MOY_UI_CARDED) ? d.fs : 0;     // between the ring's sides
            fill(&d, c.x + in, row.y, c.w - 2 * in, d.fs, rule_ink(&d));
        }
        return MOY_UI_OK;
    }
    pd_t k = d;
    clip_to(&k, c.x, row.y, c.w, row.h);
    card(&k, c, row.y + row.h + moy_ui_group_r(fs) + 2 * d.fs);
    if (!first) {
        int pad = gm(MOY_UI_M_GROUP_PAD, fs);
        fill(&d, c.x + pad, row.y, c.w - 2 * pad, d.fs, rule_ink(&d));
    }
    return MOY_UI_OK;
}

int moy_ui_group_end(const moy_ui_sink_t *s, moy_ui_box_t c, moy_ui_box_t last, int flags,
                     int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int r = moy_ui_group_r(fs), line = card_line(&d);
    int bottom = last.y + last.h;
    if (d.desk) {
        if (desk & MOY_UI_CARDED) {
            // the ring's foot a pixel under the last row, its corners round
            pd_t k = d;
            uint16_t lc = pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
            clip_to(&k, c.x, bottom - r, c.w, r + d.fs);
            rrect(&k, c.x, c.y, c.w, bottom + d.fs - c.y, r, 0, 0, d.fs, lc);
        }
        return MOY_UI_OK;
    }
    if (line > 0) {             // the ring's foot between the corners
        pd_t k = d;
        clip_to(&k, c.x + r, bottom - line, c.w - 2 * r, line);
        card(&k, c, bottom);
    }
    if (r <= 0) {
        return MOY_UI_OK;
    }
    uint16_t gc = ground(&d);
    moy_canvas_row_t *row = d.row;
    int32_t saved[4];
    memcpy(saved, &row->st[MOY_ST_CX0], sizeof(saved));
    for (int side = 0; side < 2; side++) {
        int x = side ? c.x + c.w - r : c.x;
        pd_t k = d;
        clip_to(&k, x, bottom - r, r, r);
        if (k.t.cx0 >= k.t.cx1 || k.t.cy0 >= k.t.cy1) {
            continue;
        }
        fill(&k, x, bottom - r, r, r, gc);
        card(&k, c, bottom);
        if (flags & (MOY_UI_F_FOCUS | MOY_UI_F_ON | MOY_UI_F_PRESSED)) {
            row->st[MOY_ST_CX0] = k.t.cx0;
            row->st[MOY_ST_CY0] = k.t.cy0;
            row->st[MOY_ST_CX1] = k.t.cx1;
            row->st[MOY_ST_CY1] = k.t.cy1;
            int ink, mf = 0, mr = 0;
            moy_ui_box_t mb = on_card_mark(&d, last, 0, 1, &mf, &mr);
            if (flags & MOY_UI_F_PRESSED) {
                held_plate(s, &d, mb, mr, mf);
            }
            if (flags & MOY_UI_F_ON) {
                moy_ui_current_in(s, mb, MOY_UI_ITEM_ROW, mr,
                                  mf | (s->shown ? 0 : MOY_UI_MARK_BACK), fs, &ink, 0);
            }
            if (flags & MOY_UI_F_FOCUS) {
                ink = (flags & MOY_UI_F_HOT) ? ink_danger(&d) : -1;
                moy_ui_focus_in(s, mb, MOY_UI_ITEM_ROW, mr,
                                MOY_UI_MARK_AGAIN | mf | ((flags & MOY_UI_F_ON) ? MOY_UI_MARK_BOTH : 0)
                                    | ((flags & MOY_UI_F_HOT) ? MOY_UI_MARK_DANGER : 0),
                                fs, NULL, &ink, 0);
            }
            memcpy(&row->st[MOY_ST_CX0], saved, sizeof(saved));
        }
    }
    return MOY_UI_OK;
}

int moy_ui_caption(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    pf_t f = font_of(&d, MOY_UI_FONT_CAPTION);
    int sc = tscale(s);
    int x = b.x + gm(MOY_UI_M_GROUP_PAD, fs);
    int h = f.line * sc;
    text_cut(&d, &f, t, x, b.y + b.h - h - d.fs, h, b.w - 2 * gm(MOY_UI_M_GROUP_PAD, fs),
             pal(&d, tok(&d, MOY_UI_T_CHROME_INK_DIM, MOY_UI_T_INK_DIM)), sc);
    return MOY_UI_OK;
}

int moy_ui_line(const moy_ui_sink_t *s, moy_ui_box_t b, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    fill(&d, b.x, b.y, b.w, b.h, pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE)));
    return MOY_UI_OK;
}

int moy_ui_rule(const moy_ui_sink_t *s, moy_ui_box_t b, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int in = gm(MOY_UI_M_GROUP_PAD, fs);
    fill(&d, b.x + in, b.y + (b.h - d.fs) / 2, b.w - 2 * in, d.fs, rule_ink(&d));
    return MOY_UI_OK;
}

// -- keycap hints -----------------------------------------------------------------------

static int s_input = MOY_UI_INPUT_KEYS;
static int s_keys = MOY_UI_INPUT_KEYS;

static void moy_ui_set_input_w(int input) {
    s_input = input >= 0 && input < MOY_UI_INPUTS ? input : MOY_UI_INPUT_KEYS;
    s_keys = s_input;
    moy_ui_marks_refresh();         // touch shows no focus
}

void moy_ui_set_input(int input) {
    int v = input >= 0 && input < MOY_UI_INPUTS ? input : MOY_UI_INPUT_KEYS;
    if (v == s_input && v == s_keys) {
        moy_ui_marks_refresh();
        return;                         // (no move: an instance pulls nothing)
    }
    moy_ui_set_input_w(input);
}

int moy_ui_input(void) {
    return s_input;
}

static void moy_ui_set_hint_input_w(int input) {
    s_keys = input >= 0 && input < MOY_UI_INPUTS ? input : MOY_UI_INPUT_KEYS;
}

void moy_ui_set_hint_input(int input) {
    if ((input >= 0 && input < MOY_UI_INPUTS ? input : MOY_UI_INPUT_KEYS) == s_keys) {
        return;
    }
    moy_ui_set_hint_input_w(input);
}

int moy_ui_hint_input(void) {
    return s_keys;
}

static int s_text = 0;

void moy_ui_set_hint_text(int on) {
    s_text = on ? 1 : 0;
}

int moy_ui_hint_text(void) {
    return s_text;
}

static int s_typing = 0;

void moy_ui_set_hint_typing(int on) {
    s_typing = on ? 1 : 0;
}

int moy_ui_hint_typing(void) {
    return s_typing;
}

int moy_ui_hint_word(void) {
    return s_keys | (s_keys == MOY_UI_INPUT_TDECK ? s_text << 4 | s_typing << 5 : 0);
}

// Each action's name.
static const char *const ACT_NAMES[MOY_UI_ACTS] = {"confirm", "back", "change", "tabs", "menu",
                                                   "cancel", "flip", "rotate", "shift", "clear",
                                                   "copy", "more", "search", "move", "scroll",
                                                   "options", "game_a", "game_b", "game_left",
                                                   "game_right", "game_up", "game_down"};

// The keys each input does each action with. The T-Deck's are its keyboard's
// (native/moy_input/moy_kbd.c): Enter is `run`, Backspace is back (as the
// bar's chevron is; owner calls, 2026-12-06 and 2026-12-07: the T-Deck's
// alone, the one keyboard without Esc), Mic+Backspace inside text, where
// Backspace types, and on a page that takes Backspace itself
// (`moy_ui_hint_text`): the sprite tab, whose clear it is, and Calc. W A S
// D are the directions but where they type (`moy_ui_hint_typing`: the
// trackball alone moves there, and its sign is the keys' place), and so
// is a roll of the trackball on every surface but a running cart, a canvas
// and a caret, its click Enter
// (`ball_lr`, its sign; owner calls 2026-10-23 and 2026-10-26,
// Workstation.ball_steps), Q and E are the
// home's tab keys and Mic is `start`. A gamepad's are its face buttons, its
// d-pad (`dpad_lr`), its shoulders and Start. Touch has none. Cancel is a
// field's: in one the T-Deck's K and Backspace type, so its cancel is
// Mic+Backspace, its back inside text; a Mic tap is always the console key
// (owner call, 2026-12-07, reversing 2026-10-18's Mic cancel). The sprite tab's operations are
// letters on a keyboard (PICO-8's), its shift the arrows where the keyboard
// has them -- the T-Deck's trackball moves the grid's cursor -- and a
// gamepad reaches them through its more menu, on Y (2026-10-19). Search is
// the slash a keyboard types: on the T-Deck the Sym+G chord (moy_kbd.c's
// symbol layer). The menu of what has focus (`options`, a row's or a card's
// verbs) is M on every keyboard, as More is where nothing focused has one
// (owner, 2026-12-07), and a pad's X. A game's buttons are the keys a running cart reads as them:
// A and B are Z and X on a keyboard and L and K on the T-Deck's, its
// directions a keyboard's arrows and the T-Deck's W A S D, and a gamepad's
// own A, B and d-pad.
//
// A board whose pad has no shoulders or no X and Y names its chords for those
// (the CoreS3's Gamepad3: Select is the shift, native/moy_input/moy_pad3.c),
// in its mpconfigboard.h.
#if defined(__has_include)
#if __has_include("sdkconfig.h") && __has_include("py/mpconfig.h")
#include "py/mpconfig.h"
#endif
#endif
#ifndef MOY_UI_PAD_TABS
#define MOY_UI_PAD_TABS "L R"
#endif
#ifndef MOY_UI_PAD_MORE
#define MOY_UI_PAD_MORE "Y"
#endif
#ifndef MOY_UI_PAD_OPTIONS
#define MOY_UI_PAD_OPTIONS "X"
#endif
// The keys of a console's own keyboard are the T-Deck's, and a board whose
// keyboard differs from it names what does: its console key, and the
// directions beside its letters, after them where they move and alone where
// they type (the CoreS3's Faces Keyboard3: ALT, no trackball, FN's arrows).
#ifndef MOY_UI_KBD_START
#define MOY_UI_KBD_START "Mic"
#endif
#ifndef MOY_UI_KBD_LR
#define MOY_UI_KBD_LR " ball_lr"
#define MOY_UI_KBD_TEXT_LR "ball_lr"
#define MOY_UI_KBD_TEXT_MOVE "ball"
#endif
// Such a board draws the menu chord's twin on screen, the menu button on the
// focused row or card (moy_ui_twin), where it defines MOY_UI_MENU_TWIN.
#ifndef MOY_UI_MENU_TWIN
#define MOY_UI_MENU_TWIN 0
#endif
static int s_menu_twin = MOY_UI_MENU_TWIN;

int moy_ui_menu_twin(void) {
    return s_menu_twin;
}

void moy_ui_set_menu_twin(int on) {
    s_menu_twin = on != 0;
}

// A keyboard's console key is its GUI key; a browser page's is a lone Alt
// tap, since the OS takes Super before a page sees it
// (firmware/web_runner/page_core.html, THE CONSOLE KEY'S FALLBACK).
#ifdef __EMSCRIPTEN__
#define KEYS_START "Alt"
#else
#define KEYS_START "Super"
#endif
static const char *const ACT_KEYS[MOY_UI_INPUTS][MOY_UI_ACTS] = {
    {"enter", "Esc", "left right", "Q E", KEYS_START, "Esc", "F V", "R", "left right up down",
     "Del", "Ctrl C", "M", "/", "up down left right", "up down", "M", "Z", "X", "left", "right", "up", "down"},
    {"enter", "backspace", "A D" MOY_UI_KBD_LR, "Q E", MOY_UI_KBD_START,
     MOY_UI_KBD_START " backspace", "F V", "R", "", "backspace", "", "M", "Sym G",
     "WASD", "W S", "M", "L", "K", "A", "D", "W", "S"},
    {"A", "B", "dpad_lr", MOY_UI_PAD_TABS, "Start", "B", "", "", "", "", "", MOY_UI_PAD_MORE, "",
     "up down left right", "up down", MOY_UI_PAD_OPTIONS, "A", "B", "left", "right", "up",
     "down"},
    {"", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""},
};

static int span_is(moy_ui_span_t k, const char *s) {
    return s != NULL && strlen(s) == k.n && memcmp(s, k.p, k.n) == 0;
}

int moy_ui_hint_action(moy_ui_span_t k) {
    for (int a = 0; a < MOY_UI_ACTS; a++) {
        if (span_is(k, ACT_NAMES[a])) {
            return a;
        }
    }
    return -1;
}

const char *moy_ui_hint_keys(int input, int act) {
    if (input < 0 || input >= MOY_UI_INPUTS || act < 0 || act >= MOY_UI_ACTS) {
        return "";
    }
    if (input == MOY_UI_INPUT_TDECK && act == MOY_UI_ACT_BACK && s_text) {
        return MOY_UI_KBD_START " backspace";
    }
    if (input == MOY_UI_INPUT_TDECK && s_typing) {
        if (act == MOY_UI_ACT_MOVE || act == MOY_UI_ACT_SCROLL) {
            return MOY_UI_KBD_TEXT_MOVE;
        }
        if (act == MOY_UI_ACT_CHANGE) {
            return MOY_UI_KBD_TEXT_LR;
        }
    }
    return ACT_KEYS[input][act];
}

int moy_ui_key_moves(int input, moy_ui_span_t k) {
    return input == MOY_UI_INPUT_TDECK && k.n == 1
           && (k.p[0] == 'W' || k.p[0] == 'A' || k.p[0] == 'S' || k.p[0] == 'D');
}

static int key_sign(moy_ui_span_t k) {
    static const char *const names[SIGNS] = {"left", "right", "up", "down", "enter",
                                             "ball_lr", "dpad_lr", "ball", "backspace"};
    for (int i = 0; i < SIGNS; i++) {
        if (span_is(k, names[i])) {
            return i;
        }
    }
    return -1;
}

// Whether `k` is one codepoint of UTF-8.
static int one_glyph(moy_ui_span_t k) {
    if (k.n == 0) {
        return 0;
    }
    uint8_t c = k.p[0];
    size_t n = c < 0x80 ? 1 : c < 0xE0 ? 2 : c < 0xF0 ? 3 : 4;
    return n == k.n;
}

int moy_ui_hints(const moy_ui_sink_t *s, moy_ui_box_t b, const uint8_t *items, size_t len,
                 int fs, int desk) {
    moy_ui_hints_at(s, b, items, len, fs, desk, 1, NULL, 0);
    return MOY_UI_OK;
}

static int hints_in(const moy_ui_sink_t *s, moy_ui_box_t b, const uint8_t *items, size_t len,
                    int fs, int desk, int draw, int16_t *spans, int cap, int *end);

int moy_ui_hints_status(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t t, int fs,
                        int desk, int draw) {
    if (s_keys == MOY_UI_INPUT_TOUCH || t.n == 0) {
        return 0;
    }
    pd_t d;
    open_pd(s, &d, fs, desk);
    pf_t f = font_of(&d, MOY_UI_FONT_CAPTION);
    int sc = tscale(s);
    int x = b.x + MOY_UI_HINT_LEAD(d.desk) * d.fs;
    int w = draw ? text(&d, &f, t.p, t.n, x, b.y, b.h,
                        pal(&d, tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK)), sc)
                 : tw(&f, t.p, t.n, sc);
    return w + pm(&d, MOY_UI_M_VALUE_ROW_HINT_GAP, 1);
}

// The pairs of a strip that fits `b`, its lead off both edges: `items` as
// they are where they fit, else with the pair before the last dropped, then
// the one before that, until they do (a copy on the stack, HINTS_MAX bytes).
#define HINTS_MAX 192

int moy_ui_hints_at(const moy_ui_sink_t *s, moy_ui_box_t b, const uint8_t *items, size_t len,
                    int fs, int desk, int draw, int16_t *spans, int cap) {
    if (s_keys == MOY_UI_INPUT_TOUCH) {
        return 0;
    }
    int end = 0;
    int f = fs < 1 ? 1 : fs;
    int right = b.x + b.w - MOY_UI_HINT_LEAD(desk) * f;
    hints_in(s, b, items, len, fs, desk, 0, NULL, 0, &end);
    if (end <= right || len > HINTS_MAX) {
        return hints_in(s, b, items, len, fs, desk, draw, spans, cap, &end);
    }
    // the fields' starts: a pair is two fields
    uint16_t at[33];
    int n = 0;
    for (size_t i = 0; i < len && n < 32; n++) {
        at[n] = (uint16_t)i;
        while (i < len && items[i] != 0) {
            i++;
        }
        i++;
    }
    at[n] = (uint16_t)(len + 1);
    int pairs = n / 2;
    uint8_t buf[HINTS_MAX];
    for (int drop = 1; drop < pairs; drop++) {
        // keep pairs [0, pairs - 1 - drop) and the last
        size_t o = 0;
        int keep = pairs - 1 - drop;
        for (int k = 0; k < pairs; k++) {
            if (k >= keep && k != pairs - 1) {
                continue;
            }
            size_t a = at[2 * k], e = at[2 * k + 2] - 1;
            e = e > len ? len : e;
            memcpy(buf + o, items + a, e - a);
            o += e - a;
            if (k != pairs - 1) {
                buf[o++] = 0;
            }
        }
        hints_in(s, b, buf, o, fs, desk, 0, NULL, 0, &end);
        if (end <= right || drop == pairs - 1) {
            return hints_in(s, b, buf, o, fs, desk, draw, spans, cap, &end);
        }
    }
    return hints_in(s, b, items, len, fs, desk, draw, spans, cap, &end);
}

int moy_ui_key_banner(const moy_ui_sink_t *s, int cx, int y, moy_ui_span_t key, int slot,
                      int glyph, int fs, int desk, moy_ui_box_t *out) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    uint8_t item[24];                   // a hint's pair: the key, and an empty word
    size_t kn = key.n < sizeof(item) - 2 ? key.n : sizeof(item) - 2;
    if (kn > 0) {
        memcpy(item, key.p, kn);
    }
    item[kn] = item[kn + 1] = 0;
    int n = (d.desk ? 44 : 32) * d.fs, pad = (d.desk ? 10 : 6) * d.fs;
    int lead = MOY_UI_HINT_LEAD(desk) * d.fs, end = 0;
    moy_ui_box_t b = {0, 0, (int16_t)d.t.dw, (int16_t)(n + 2 * pad)};
    hints_in(s, b, item, kn + 2, fs, desk, 0, NULL, 0, &end);
    b.w = (int16_t)(pad + n + end + pad);
    b.x = (int16_t)(cx - b.w / 2);
    b.y = (int16_t)(y < 0 ? 0 : y);
    if (out != NULL) {
        *out = b;
    }
    moy_ui_modal(s, b, (moy_ui_span_t){NULL, 0}, fs, desk, 0);
    moy_ui_box_t t = {(int16_t)(b.x + pad), (int16_t)(b.y + pad), (int16_t)n, (int16_t)n};
    moy_ui_tile(s, t, -1, -1, MOY_UI_TONE_INK, d.desk ? 8 : 6, fs, desk);
    icon_d(&d, slot, glyph, t, tok(&d, MOY_UI_T_INK, MOY_UI_T_INK));
    moy_ui_box_t k = {(int16_t)(t.x + n + pad - lead), b.y, (int16_t)(end + lead), b.h};
    hints_in(s, k, item, kn + 2, fs, desk, 1, NULL, 0, &end);
    return MOY_UI_OK;
}

static int hints_in(const moy_ui_sink_t *s, moy_ui_box_t b, const uint8_t *items, size_t len,
                    int fs, int desk, int draw, int16_t *spans, int cap, int *end) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    const moy_ui_keycap_t *kc = moy_ui_keycap();
    // what they do in the rows' face (B-23); the caps' legends in the caption
    // face a step under it, or in the word's own where the caption is more
    // than a pixel smaller (the desk's), so a cap never reads a size down
    pf_t fh = font_of(&d, MOY_UI_FONT_UI), fk = font_of(&d, MOY_UI_FONT_CAPTION);
    if (fk.ascent + 1 < fh.ascent) {
        fk = fh;
    }
    int sc = tscale(s);
    int kh = pm(&d, MOY_UI_M_VALUE_ROW_KEY, 1), hgap = pm(&d, MOY_UI_M_VALUE_ROW_HINT_GAP, 1);
    int dk = dark(&d);
    uint16_t bg = ground(&d);
    uint16_t ink = pal(&d, tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK));
    uint16_t dim = pal(&d, tok(&d, MOY_UI_T_CHROME_INK_DIM, MOY_UI_T_INK_DIM));
    uint16_t capc = set(kc->fill) ? val(&d, kc->fill) : mix(bg, ink, dk ? 41 : 26);
    uint16_t capi = set(kc->ink) ? val(&d, kc->ink) : ink;
    int r = kc->r * d.fs;
    int x = b.x + MOY_UI_HINT_LEAD(d.desk) * d.fs, y = b.y + (b.h - kh) / 2;
    size_t i = 0;
    int field = 0, pairs = 0, shown = 1;
    while (i < len) {
        size_t j = i;
        while (j < len && items[j] != 0) {
            j++;
        }
        moy_ui_span_t t = {items + i, (uint16_t)(j - i)};
        if ((field & 1) == 0) {
            if (spans != NULL && pairs < cap) {
                spans[2 * pairs] = (int16_t)x;
            }
            int act = moy_ui_hint_action(t);
            if (act >= 0) {
                const char *keys = moy_ui_hint_keys(s_keys, act);
                t.p = (const uint8_t *)keys;
                t.n = (uint16_t)strlen(keys);
            } else if (moy_ui_key_moves(s_keys, t)) {
                t.n = 0;
            }
            shown = t.n > 0;
            size_t a = 0;
            while (a < t.n) {
                size_t e = a;
                while (e < t.n && t.p[e] != ' ') {
                    e++;
                }
                moy_ui_span_t k = {t.p + a, (uint16_t)(e - a)};
                if (k.n) {
                    // a chord ("Shift+enter") is one cap: its modifiers' legend,
                    // then the last key's sign where it has one
                    moy_ui_span_t mods = {k.p, 0};
                    for (uint16_t m = k.n; m > 1; m--) {
                        if (k.p[m - 1] == '+') {
                            moy_ui_span_t last = {k.p + m, (uint16_t)(k.n - m)};
                            if (key_sign(last) >= 0) {
                                mods.n = m;
                                k = last;
                            }
                            break;
                        }
                    }
                    int sign = key_sign(k);
                    int lw = sign >= 0 ? 0 : tw(&fk, k.p, k.n, sc);
                    int mw = mods.n ? tw(&fk, mods.p, mods.n, sc) + 4 * d.fs : 0;
                    // a sign's cap and a one-glyph legend's are square, a
                    // word's grows with it; the enter sign's is a little wider
                    int w = sign == SIGN_ENTER ? kh + 3 * d.fs
                            : sign >= 0 || (one_glyph(k) && lw + 4 * d.fs <= kh)
                                ? kh
                                : lw + (d.desk ? 10 : 8) * d.fs;
                    w = (w < kh ? kh : w) + mw;
                    if (!draw) {
                        // measured only
                    } else if (kc->alpha >= 255) {
                        rrect(&d, x, y, w, kh, r, 1, capc, 0, 0);
                    } else {
                        rrect(&d, x, y, w, kh, r, 1, mix(bg, capc, kc->alpha), 0, 0);
                    }
                    if (draw && kc->border_w > 0 && set(kc->border_c)) {
                        rrect(&d, x, y, w, kh, r, 0, 0, kc->border_w * d.fs,
                              val(&d, kc->border_c));
                    }
                    if (draw && mods.n) {
                        text(&d, &fk, mods.p, mods.n, x + 4 * d.fs, y, kh, capi, sc);
                    }
                    int sx = x + mw, sw = w - mw;
                    if (!draw) {
                        // measured only
                    } else if (sign == SIGN_ENTER) {
                        enter_sign(&d, sx, y, sw, kh, capi);
                    } else if (sign == SIGN_BALL_LR) {
                        ball_sign(&d, sx, y, sw, kh, capi);
                    } else if (sign == SIGN_DPAD_LR) {
                        dpad_sign(&d, sx, y, sw, kh, capi);
                    } else if (sign == SIGN_BALL) {
                        ball_only_sign(&d, sx, y, sw, kh, capi);
                    } else if (sign == SIGN_BKSP) {
                        bksp_sign(&d, sx, y, sw, kh, capi);
                    } else if (sign >= 0) {
                        arrow_sign(&d, sx, y, sw, kh, sign, 0, capi);
                    } else {
                        text(&d, &fk, k.p, k.n, sx + (sw - lw) / 2, y, kh, capi, sc);
                    }
                    x += w + 3 * d.fs;
                }
                a = e + 1;
            }
            if (shown) {
                x += d.fs;
            }
        } else {
            if (shown) {
                x += draw ? text(&d, &fh, t.p, t.n, x, b.y, b.h, dim, sc)
                          : tw(&fh, t.p, t.n, sc);
            }
            if (spans != NULL && pairs < cap) {
                spans[2 * pairs + 1] = shown ? (int16_t)x : spans[2 * pairs];
            }
            pairs++;
            if (shown) {
                *end = x;
                x += hgap;
            }
        }
        field++;
        i = j + 1;
    }
    return pairs;
}

// -- tables ----------------------------------------------------------------------------

// The span of field i of `p` (NUL-separated in n bytes), empty past its end.
static moy_ui_span_t field_at(const uint8_t *p, size_t n, int i) {
    moy_ui_span_t s = {p, 0};
    moy_ui_span_t all = {p, (uint16_t)(n > 0xFFFFu ? 0xFFFFu : n)};
    if (p == NULL || i < 0) {
        return s;
    }
    return option(all, i);
}

// The first NUL in [p, e), else e. A table's cells are kilobytes a frame,
// and the C library's memchr is the S3's ROM one, a byte loop (it was the
// hottest code of the home's band frame on the T-Deck): this reads a word
// at a time and looks at its bytes only in the word that holds a NUL.
typedef uint32_t __attribute__((may_alias)) word_alias_t;

const uint8_t *moy_ui_nul(const uint8_t *p, const uint8_t *e) {
    while (p < e && ((uintptr_t)p & 3u) != 0) {
        if (*p == 0) {
            return p;
        }
        p++;
    }
    while (e - p >= 4) {
        uint32_t v = *(const word_alias_t *)p;   // (aligned: a load, never a memcpy call)
        if (((v - 0x01010101u) & ~v & 0x80808080u) != 0) {
            break;                      // (a NUL in this word)
        }
        p += 4;
    }
    while (p < e && *p != 0) {
        p++;
    }
    return p;
}

// The fields of `p` (NUL-separated in n bytes, a trailing NUL ending the last).
int moy_ui_fields(const uint8_t *p, size_t n) {
    int k = 0;
    const uint8_t *q = p, *e = p + n;
    while (q < e) {
        const uint8_t *z = moy_ui_nul(q, e);
        if (z == e) {
            return k + 1;               // (the last field has no NUL after it)
        }
        k++;
        q = z + 1;
    }
    return k;
}

int moy_ui_table_geo(const moy_ui_sink_t *s, moy_ui_box_t b, const uint8_t *cols, size_t cols_n,
                     const uint8_t *cells, size_t cells_n, int fs, int desk, moy_ui_tgeo_t *g) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    memset(g, 0, sizeof(*g));
    int n = moy_ui_fields(cols, cols_n);
    if (n > MOY_UI_TABLE_COLS) {
        n = MOY_UI_TABLE_COLS;
    }
    g->n = (int16_t)n;
    if (n == 0) {
        return MOY_UI_OK;
    }
    int sc = tscale(s);
    pf_t fl = font_of(&d, MOY_UI_FONT_UI), fv = font_of(&d, MOY_UI_FONT_CAPTION);
    moy_ui_span_t c0 = field_at(cols, cols_n, 0);
    g->pic = c0.n == 0 && n > 1;
    int first = g->pic ? 1 : 0;
    for (int j = first + 1; j < n; j++) {
        moy_ui_span_t h = field_at(cols, cols_n, j);
        if (h.n) {
            g->head = 1;
        }
        int w = tw(&fv, h.p, h.n, sc);
        g->w[j] = (int16_t)w;
    }
    if (field_at(cols, cols_n, first).n) {
        g->head = 1;
    }
    // the widest cell of each column after the first text column
    int cells_total = moy_ui_fields(cells, cells_n);
    size_t at = 0;
    for (int i = 0; i < cells_total && at <= cells_n; i++) {
        size_t e = at;
        while (e < cells_n && cells[e] != 0) {
            e++;
        }
        int j = i % n;
        if (j > first) {
            int w = tw(&fv, cells + at, e - at, sc);
            if (w > g->w[j]) {
                g->w[j] = (int16_t)w;
            }
        }
        at = e + 1;
    }
    int pad = pm(&d, MOY_UI_M_VALUE_ROW_INSET, 1);
    int gap = pm(&d, MOY_UI_M_VALUE_ROW_COL, 1);
    int pic = g->pic ? pm(&d, MOY_UI_M_VALUE_ROW_PIC, 1) + pm(&d, MOY_UI_M_VALUE_ROW_GAP, 1) + 2 * d.fs
                     : 0;
    // The first text column shows at least eleven characters: the columns
    // between it and the last drop, the nearest the last first, then the last.
    uint8_t n_ch = 'n';
    int need = 11 * tw(&fl, &n_ch, 1, sc);
    int dropped = 0;
    for (;;) {
        int used = 2 * pad + pic;
        for (int j = first + 1; j < n; j++) {
            if (g->w[j] > 0) {
                used += g->w[j] + gap;
            }
        }
        int room = b.w - used;
        int victim = -1;
        if (room < need) {
            for (int j = n - 2; j > first && victim < 0; j--) {
                if (g->w[j] > 0) {
                    victim = j;
                }
            }
            if (victim < 0 && n - 1 > first && g->w[n - 1] > 0) {
                victim = n - 1;
            }
        }
        if (victim < 0) {
            g->x[first] = (int16_t)(b.x + pad + pic);
            g->w[first] = (int16_t)(room > 0 ? room : 0);
            break;
        }
        g->w[victim] = 0;
        dropped++;
    }
    int x = b.x + b.w - pad;
    for (int j = n - 1; j > first; j--) {
        if (g->w[j] > 0) {
            x -= g->w[j];
            g->x[j] = (int16_t)x;
            x -= gap;
        }
    }
    if (g->pic) {
        g->x[0] = (int16_t)(b.x + pad);
        g->w[0] = (int16_t)pm(&d, MOY_UI_M_VALUE_ROW_PIC, 1);
    }
    return dropped;
}

// Text cut to `room` with an ellipsis (moy_ui_cut_text).
static void text_cut(pd_t *d, const pf_t *f, moy_ui_span_t t, int x, int y, int h, int room,
                     uint16_t c, int sc) {
    if (room <= 0 || t.n == 0) {
        return;
    }
    int ell = 0;
    size_t k = moy_ui_fit(f->id, t, room, sc, &ell);
    int w = text(d, f, t.p, k, x, y, h, c, sc);
    if (ell) {
        text(d, f, moy_ui_dots(ell).p, 3, x + w, y, h, c, sc);
    }
}

int moy_ui_table_head(const moy_ui_sink_t *s, moy_ui_box_t b, const moy_ui_tgeo_t *g,
                      const uint8_t *cols, size_t cols_n, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    pf_t fv = font_of(&d, MOY_UI_FONT_CAPTION);
    int sc = tscale(s);
    uint16_t dim = pal(&d, tok(&d, MOY_UI_T_CHROME_INK_DIM, MOY_UI_T_INK_DIM));
    int first = g->pic ? 1 : 0;
    for (int j = first; j < g->n; j++) {
        if (g->w[j] <= 0) {
            continue;
        }
        moy_ui_span_t h = field_at(cols, cols_n, j);
        int x = g->x[j];
        if (j > first) {
            x += g->w[j] - tw(&fv, h.p, h.n, sc);
        }
        text_cut(&d, &fv, h, x, b.y, b.h, g->w[j], dim, sc);
    }
    return MOY_UI_OK;
}

int moy_ui_table_row(const moy_ui_sink_t *s, moy_ui_box_t b, const moy_ui_tgeo_t *g,
                     const uint8_t *cells, size_t cells_n, int flags, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s);
    int ink = tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK);
    int dim = tok(&d, MOY_UI_T_CHROME_INK_DIM, MOY_UI_T_INK_DIM);
    int lab = ink, meta = dim;
    if ((flags & MOY_UI_F_LEAD) && !(flags & MOY_UI_F_DISABLED)) {
        lab = tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);   // the table's verb, in `value`
    }
    int r = (desk ? 7 : 4) * d.fs;
    moy_ui_box_t mb = b;
    if (d.desk) {
        int mf, mr;
        moy_ui_box_t own = on_card_mark(&d, b, 0, 0, &mf, &mr);
        mb.y = own.y, mb.h = own.h;
    }
    if (flags & MOY_UI_F_DISABLED) {
        lab = dim;
    } else {
        if (flags & MOY_UI_F_ON) {
            int c = current(s, &d, mb, r, ink, MOY_UI_ITEM_ROW, 0);
            if (c != ink) {
                lab = meta = c;
            }
        }
        if (flags & MOY_UI_F_FOCUS) {
            int mi = -1;
            moy_ui_focus_in(s, mb, MOY_UI_ITEM_ROW, r, (flags & MOY_UI_F_ON) ? MOY_UI_MARK_BOTH : 0,
                            d.fs, NULL, &mi, 0);
            if (mi >= 0) {
                lab = meta = mi;
            }
        }
    }
    if ((flags & MOY_UI_F_BAR) && !(flags & MOY_UI_F_DISABLED)) {
        moy_target_fill(&d.t, b.x, b.y, 2 * d.fs, b.h, pal(&d, tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT)));
    }
    pf_t fl = font_of(&d, MOY_UI_FONT_UI), fv = font_of(&d, MOY_UI_FONT_CAPTION);
    int first = g->pic ? 1 : 0;
    if (g->pic && !(flags & MOY_UI_F_PART)) {
        moy_ui_span_t name = field_at(cells, cells_n, 0);
        int side = g->w[0];
        moy_ui_box_t ib = {g->x[0], (int16_t)(b.y + moy_ui_fdiv(b.h - side, 2)), (int16_t)side,
                           (int16_t)side};
        int slot = moy_ui_icon_slot(name.p, name.n), glyph = moy_ui_icon_glyph(name.p, name.n);
        icon_d(&d, slot, glyph, ib, lab != ink ? lab : dim);
    }
    for (int j = first; j < g->n; j++) {
        if (g->w[j] <= 0) {
            continue;
        }
        moy_ui_span_t t = field_at(cells, cells_n, j);
        if (j == first) {
            text_cut(&d, &fl, t, g->x[j], b.y, b.h, g->w[j], pal(&d, lab), sc);
        } else {
            int w = tw(&fv, t.p, t.n, sc);
            text_cut(&d, &fv, t, g->x[j] + g->w[j] - w, b.y, b.h, g->w[j], pal(&d, meta), sc);
        }
    }
    return MOY_UI_OK;
}

// -- a text field ------------------------------------------------------------------------

// A field's box: its letters' ink with 3 pixels at the scale above and
// below it, inside its 1-pixel ring; its height, and where in it the text's
// line starts (*line_dy).
static int field_box_h(const pd_t *d, const pf_t *f, int sc, int *line_dy) {
    int top = ink_top(f) * sc, deep = f->deep * sc;
    int pad = 3 * d->fs + d->fs;
    if (line_dy != NULL) {
        *line_dy = pad - top;
    }
    return (deep > top ? deep - top : f->line * sc) + 2 * pad;
}

int moy_ui_field_h(const moy_ui_sink_t *s, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    pf_t fl = font_of(&d, MOY_UI_FONT_UI);
    // the box, and a pixel at the scale each side for its focus ring and
    // one between that and the row's edge
    return field_box_h(&d, &fl, tscale(s), NULL) + 4 * d.fs;
}

// Where a field row's parts stand (`field_lay`): its box, the line its
// letters stand on, the text's left edge and the room it has, and the part
// of the text it shows -- from byte `from`, led by an ellipsis `lead`
// pixels wide where it shows from past the start -- for the caret at byte
// `caret` (-1: its edit is not open).
typedef struct {
    moy_ui_box_t f;
    int ty, tx, room, lead, editing, mi;
    size_t from, cend;
    moy_ui_span_t tt;
} field_lay_t;

static int field_lay(const moy_ui_sink_t *s, const pd_t *d, const pf_t *fl, moy_ui_box_t b,
                     moy_ui_span_t label, moy_ui_span_t text_, moy_ui_span_t hint, int flags, int fs,
                     int desk, int card, int caret, field_lay_t *L) {
    int sc = tscale(s);
    int pad = (flags & MOY_UI_F_FILL) ? 0
              : (card || desk ? gm(MOY_UI_M_GROUP_PAD, fs)
                              : metric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * d->fs);
    int gap = pm(d, MOY_UI_M_VALUE_ROW_GAP, 1);
    int disabled = (flags & MOY_UI_F_DISABLED) != 0;
    int focused = !disabled && (flags & MOY_UI_F_FOCUS) != 0;
    // the box centred in the row, the label on the text's line
    int line_dy = 0;
    int fh = field_box_h(d, fl, sc, &line_dy);
    int fy = b.y + moy_ui_fdiv(b.h - fh, 2);
    if (card) {
        // in a group the field fits the row as a value does: between the
        // rule over the row and the next one's, a pixel at the scale clear
        // of each, its letters centred in what is left (a handheld's 20
        // pixel row holds the box with its letters 2 pixels inside its ring)
        int room = b.h - d->fs, most = room - 2 * d->fs;
        if (fh > most && most > 0) {
            line_dy -= moy_ui_fdiv(fh - most, 2);
            fh = most;
        }
        fy = b.y + d->fs + moy_ui_fdiv(room - fh, 2);
    } else if (b.h - 4 * d->fs > fh) {
        // elsewhere the box fills its rect, its focus ring's room kept
        int grow = b.h - 4 * d->fs - fh;
        line_dy += moy_ui_fdiv(grow, 2);
        fh += grow;
        fy = b.y + 2 * d->fs;
    }
    L->ty = fy + line_dy;
    int x = b.x + pad, right = b.x + b.w - pad;
    if (label.n) {
        x += tw(fl, label.p, label.n, sc) + gap;
    }
    if (card) {
        // in a group the field is the row's value at its right: as wide as
        // a slider's track, or as its text (else its hint) where that is
        // wider, the label keeping the room left of it
        moy_ui_span_t shown = text_.n ? text_ : hint;
        int need = shown.n ? tw(fl, shown.p, shown.n, sc) + 16 * d->fs + 2 * d->fs : 0;
        int track = pm(d, MOY_UI_M_VALUE_ROW_TRACK, 1);
        int col = right - (need > track ? need : track);
        x = col > x ? col : x;
    }
    L->f = (moy_ui_box_t){(int16_t)x, (int16_t)fy, (int16_t)(right - x), (int16_t)fh};
    if (L->f.w <= 0 || L->f.h <= 0) {
        return 0;
    }
    // the text 8 pixels at the scale inside the box each side, the caret's
    // room kept inside that on the right while its edit is open
    L->editing = focused && caret >= 0;
    L->cend = L->editing && (size_t)caret < text_.n ? (size_t)caret : text_.n;
    int inner = 8 * d->fs;
    L->tx = L->f.x + inner;
    L->room = L->f.x + L->f.w - inner - L->tx - (L->editing ? 2 * d->fs : 0);
    // where the text is wider than the field it shows from as far along as
    // keeps the caret in view (the tail, the caret at its end), led by an
    // ellipsis
    L->from = 0;
    L->lead = 0;
    if (text_.n && tw(fl, text_.p, text_.n, sc) > L->room) {
        moy_ui_span_t dots = moy_ui_dots(moy_text_covers(fl->id, (const uint8_t *)"\xe2\x80\xa6", 3) ? 1 : 2);
        L->lead = tw(fl, dots.p, dots.n, sc);
        while (L->from < L->cend && tw(fl, text_.p + L->from, L->cend - L->from, sc) > L->room - L->lead) {
            L->from++;
            while (L->from < L->cend && (text_.p[L->from] & 0xC0) == 0x80) {
                L->from++;
            }
        }
        if (!L->from) {
            L->lead = 0;
        }
    }
    L->tt = (moy_ui_span_t){text_.p + L->from, (uint16_t)(text_.n - L->from)};
    if (L->tt.n && tw(fl, L->tt.p, L->tt.n, sc) > L->room - L->lead) {
        L->tt.n = (uint16_t)moy_ui_fit(fl->id, L->tt, L->room - L->lead, sc, NULL);   // what lies past the caret
    }
    if ((flags & MOY_UI_F_END) && !L->lead) {
        // at the box's end: the room the text leaves goes before it
        int w = L->tt.n ? tw(fl, L->tt.p, L->tt.n, sc) : 0;
        L->tx += L->room - w > 0 ? L->room - w : 0;
    }
    return 1;
}

// The x where byte `i` of the text stands in the shown part, clamped to it.
static int field_x(const pf_t *fl, int sc, const field_lay_t *L, moy_ui_span_t text_, size_t i) {
    i = i < L->from ? L->from : i > L->from + L->tt.n ? L->from + L->tt.n : i;
    return L->tx + L->lead + tw(fl, text_.p + L->from, i - L->from, sc);
}

int moy_ui_field_at(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t label, moy_ui_span_t text_,
                    moy_ui_span_t hint, int flags, int fs, int desk, int card, int caret, int px) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    pf_t fl = font_of(&d, MOY_UI_FONT_UI);
    field_lay_t L;
    if (!field_lay(s, &d, &fl, b, label, text_, hint, flags, fs, desk, card, caret, &L)) {
        return (int)text_.n;
    }
    int sc = tscale(s);
    // the character boundary nearest px, among those the field shows
    size_t at = L.from, end = L.from + L.tt.n;
    int best = -1;
    for (size_t i = L.from; i <= end; i++) {
        if (i < end && (text_.p[i] & 0xC0) == 0x80) {
            continue;
        }
        int dx = field_x(&fl, sc, &L, text_, i) - px;
        dx = dx < 0 ? -dx : dx;
        if (best < 0 || dx < best) {
            best = dx;
            at = i;
        }
    }
    return (int)at;
}

int moy_ui_field(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t label, moy_ui_span_t text_,
                 moy_ui_span_t hint, int flags, int fs, int desk, int card, int first, int edge, int caret,
                 int mark) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int sc = tscale(s);
    pf_t fl = font_of(&d, MOY_UI_FONT_UI);
    int on_card = card && !desk;
    uint16_t ink = pal(&d, on_card ? tok(&d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK)
                                   : tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK));
    int disabled = (flags & MOY_UI_F_DISABLED) != 0;
    int focused = !disabled && (flags & MOY_UI_F_FOCUS) != 0;
    // in a group, the row's focus mark, as a value row wears it, under the
    // label and the field (on a fill mark the field's ring takes the
    // mark's ink); elsewhere -- a dialog's body, a page -- the field's own
    // ring is its focus, as a text field's is on every desk
    int mi = -1;
    if (focused && card) {
        int mf = 0, mr = 0;
        moy_ui_box_t mb = on_card || d.desk ? on_card_mark(&d, b, first, 0, &mf, &mr) : b;
        moy_ui_focus_in(s, mb, MOY_UI_ITEM_ROW, mr, mf, d.fs, NULL, &mi, 0);
    }
    field_lay_t L;
    int laid = field_lay(s, &d, &fl, b, label, text_, hint, flags, fs, desk, card, caret, &L);
    if (label.n) {
        int pad = (flags & MOY_UI_F_FILL) ? 0
                  : (card || desk ? gm(MOY_UI_M_GROUP_PAD, fs)
                                  : metric(MOY_UI_K_ROW, MOY_UI_M_ROW_PAD) * d.fs);
        moy_ui_text_in(s, fl.id, 0, label, b.x + pad, L.ty, mi >= 0 ? pal(&d, mi) : ink);
    }
    if (!laid) {
        return MOY_UI_OK;
    }
    moy_ui_box_t f = L.f;
    // a field in a group wears the row's mark and its box its rest border;
    // standing alone, its ring is its focus
    int ringed = focused && !card;
    const moy_ui_depth_t *dp = moy_ui_depth();
    int r = (dp->key_r < (desk ? 8 : 6) ? dp->key_r : (desk ? 8 : 6)) * d.fs;
    // focused standing alone, the field is being typed in: its ring is two
    // pixels at the scale, the second outside the box, in the cell's focus
    // colour where it reads on the ground, whether or not focus marks show
    uint16_t under = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    int fc = moy_ui_mark_colour(s, MOY_UI_ITEM_CELL, MOY_UI_MS_FOCUS);
    fc = fc >= 0 && ratio_ge(pal(&d, fc), under, 3, 1) ? fc : -1;  // Contrast's yellow on white
    int ring_c = !ringed ? tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE)
                 : fc >= 0 ? fc
                           : tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT);
    // at rest the look's field outline where it names one (`field.border`)
    int32_t fb = moy_ui_display()->field_c;
    uint16_t ring = !ringed && set(fb) ? val(&d, fb) : pal(&d, ring_c);
    if (ringed) {
        rrect(&d, f.x - d.fs, f.y - d.fs, f.w + 2 * d.fs, f.h + 2 * d.fs, r ? r + d.fs : 0, 0, 0,
              d.fs, ring);
    }
    // a border the caller names (a field in error: the danger ink) is the
    // box's own, focused or not
    // off, the box is the page's `panel` in a `border` ring, its words dim
    uint16_t box = pal(&d, disabled ? tok(&d, MOY_UI_T_PANEL, MOY_UI_T_SURFACE)
                                    : tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    if (disabled) {
        ring = pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
    }
    rrect(&d, f.x, f.y, f.w, f.h, r, 1, box, d.fs, edge >= 0 ? pal(&d, edge) : ring);
    int editing = L.editing, tx = L.tx, room = L.room, lead = L.lead, ty = L.ty;
    size_t from = L.from, cend = L.cend;
    moy_ui_span_t tt = L.tt;
    int inner = 8 * d.fs;
    uint16_t tink = pal(&d, disabled ? tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_CHROME_INK_DIM)
                                     : tok(&d, MOY_UI_T_INK, MOY_UI_T_CHROME_INK));
    if (lead) {
        moy_ui_span_t dots = moy_ui_dots(moy_text_covers(fl.id, (const uint8_t *)"\xe2\x80\xa6", 3) ? 1 : 2);
        moy_ui_text_in(s, fl.id, 0, dots, tx, ty, tink);
    }
    if ((flags & MOY_UI_F_PICKED) && !editing && tt.n) {
        // picked whole: the selection's ground under its letters in the selection's ink, so the
        // next key replaces it
        int tw0 = tw(&fl, tt.p, tt.n, sc);
        fill(&d, tx + lead - d.fs, f.y + 2 * d.fs, tw0 + 2 * d.fs, f.h - 4 * d.fs,
             pal(&d, tok(&d, MOY_UI_T_SELECTION, MOY_UI_T_HILITE)));
        tink = pal(&d, tok(&d, MOY_UI_T_SELECTION_INK, MOY_UI_T_INK));
    }
    int w = tt.n ? moy_ui_text_in(s, fl.id, 0, tt, tx + lead, ty, tink) + lead : 0;
    if (editing && mark >= 0 && (size_t)mark != cend) {
        // the selection, between the caret and its other end: the
        // selection's ground under its letters in the selection's ink
        size_t lo = (size_t)mark < cend ? (size_t)mark : cend, hi = (size_t)mark < cend ? cend : (size_t)mark;
        hi = hi > text_.n ? text_.n : hi;
        int x0 = field_x(&fl, sc, &L, text_, lo), x1 = field_x(&fl, sc, &L, text_, hi);
        if (x1 > x0) {
            fill(&d, x0, f.y + 2 * d.fs, x1 - x0, f.h - 4 * d.fs,
                 pal(&d, tok(&d, MOY_UI_T_SELECTION, MOY_UI_T_HILITE)));
            size_t a0 = lo < from ? from : lo, a1 = hi > from + tt.n ? from + tt.n : hi;
            if (a1 > a0) {
                moy_ui_span_t st = {text_.p + a0, (uint16_t)(a1 - a0)};
                moy_ui_text_in(s, fl.id, 0, st, x0, ty, pal(&d, tok(&d, MOY_UI_T_SELECTION_INK, MOY_UI_T_INK)));
            }
        }
    }
    if (!tt.n && hint.n && room > 0) {
        // the placeholder, in the disabled ink (an off field's: the dim
        // ink), as far as it fits
        int hc = moy_ui_disabled() >= 0 && !disabled
                     ? moy_ui_disabled()
                     : tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_CHROME_INK_DIM);
        int ell = 0, hx = tx + (editing ? 2 * d.fs : 0);
        size_t hn = moy_ui_fit(fl.id, hint, room, sc, &ell);
        moy_ui_span_t ht = {hint.p, (uint16_t)hn};
        if (flags & MOY_UI_F_END) {
            int hw = tw(&fl, ht.p, ht.n, sc);
            hx = f.x + f.w - inner - hw - (editing ? 2 * d.fs : 0);
        }
        hx += moy_ui_text_in(s, fl.id, 0, ht, hx, ty, pal(&d, hc));
        if (ell) {
            moy_ui_text_in(s, fl.id, 0, moy_ui_dots(ell), hx, ty, pal(&d, hc));
        }
    }
    if (editing) {
        // the caret: a pixel at the scale past the text before it, from a
        // pixel over the letters' ink to a pixel under it, never past the
        // box's inside
        if (cend < text_.n) {
            w = lead + tw(&fl, text_.p + from, cend - from, sc);
        }
        int cx = tx + w + d.fs, cmax = f.x + f.w - inner;
        cx = cx > cmax ? cmax : cx;
        fill(&d, cx, f.y + 3 * d.fs, d.fs, f.h - 6 * d.fs,
             pal(&d, tok(&d, MOY_UI_T_VALUE, MOY_UI_T_ACCENT)));
    }
    return MOY_UI_OK;
}

// -- a modal card --------------------------------------------------------------------------

int moy_ui_modal_band(int fs, int desk) {
    int n = 0;
    const int16_t *m = moy_ui_metrics(MOY_UI_K_VALUE_ROW, &n);
    int slot = MOY_UI_M_VALUE_ROW_INSET + (desk ? 1 : 0);
    return (m != NULL && slot < n ? m[slot] : 0) * (fs < 1 ? 1 : fs);
}

int moy_ui_modal_drop(int fs) {
    return MOY_UI_DROP * (fs < 1 ? 1 : fs);
}

int moy_ui_modal_round(int fs, int desk) {
    const moy_ui_depth_t *dp = moy_ui_depth();
    return (dp->card_r < (desk ? 12 : 8) ? dp->card_r : (desk ? 12 : 8)) * (fs < 1 ? 1 : fs);
}

int moy_ui_modal(const moy_ui_sink_t *s, moy_ui_box_t b, moy_ui_span_t title, int fs, int desk,
                 int title_h) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int r = moy_ui_modal_round(fs, desk);
    // flat: no soft shadow blended over what still reads under it, but a
    // hard drop MOY_UI_DROP pixels at the scale in an opaque shade of the
    // ground (a look's hard shadow: its colour), then the surface and its edge (Contrast's: no drop, the ink's
    // ring two pixels at the scale); a game's skin: its panel
    uint16_t edge = pal(&d, tok(&d, MOY_UI_T_BORDER, MOY_UI_T_EDGE));
    uint16_t surf = pal(&d, tok(&d, MOY_UI_T_SURFACE, MOY_UI_T_PANEL));
    if (moy_ui_skin_paint(s, b, MOY_UI_SKIN_PANEL, d.fs)) {
    } else if (solid_marks()) {
        rrect(&d, b.x, b.y, b.w, b.h, r, 1, surf, 2 * d.fs,
              pal(&d, tok(&d, MOY_UI_T_INK, MOY_UI_T_INK)));
    } else {
        int dk = dark(&d);
        const moy_ui_depth_t *dp = moy_ui_depth();
        rrect(&d, b.x, b.y + moy_ui_modal_drop(d.fs), b.w, b.h, r, 1,
              dp->shadow == 2 ? moy_shape_wire(dp->shadow_565) : mix(ground(&d), 0, dk ? 115 : 31), 0, 0);
        edge = mix(edge, pal(&d, dk ? tok(&d, MOY_UI_T_INK, MOY_UI_T_INK)
                                    : tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK)), dk ? 77 : 51);
        rrect(&d, b.x, b.y, b.w, b.h, r, 1, surf, d.fs, edge);
    }
    if (title.n) {
        int pad = moy_ui_modal_band(fs, desk);
        pf_t f = font_of(&d, MOY_UI_FONT_TITLE);
        int sc = tscale(s);
        moy_ui_span_t t = title;
        text_cut(&d, &f, t, b.x + pad, b.y + pad, title_h, b.w - 2 * pad,
                 pal(&d, tok(&d, MOY_UI_T_CHROME_INK, MOY_UI_T_INK)), sc);
    }
    return MOY_UI_OK;
}

int moy_ui_role_w(const moy_ui_sink_t *s, int role, moy_ui_span_t t) {
    pd_t d;
    open_pd(s, &d, s->fs, 0);
    if (role == MOY_UI_FONT_DISPLAY) {
        if (mg_path_text != NULL) {
            return disp_w(disp_face(t.p, t.n), disp_em(t, tscale(s), 0, 0), t.p, t.n);
        }
        role = MOY_UI_FONT_RESULT;
    }
    pf_t f = font_of(&d, role);
    return tw(&f, t.p, t.n, tscale(s));
}

void moy_ui_api_text_room(moy_ui_span_t t, int role, int scale, int w, int32_t out[2]) {
    static moy_canvas_row_t none;       // nothing is drawn: no sink stands behind it
    moy_ui_sink_t s = {.dst = &none, .fs = scale < 1 ? 1 : scale};
    moy_ui_box_t b = {0, 0, (int16_t)(w > 0 && w < INT16_MAX ? w : INT16_MAX), 0};
    int wide = moy_ui_role_w(&s, role, t);
    out[0] = w > 0 && wide > w ? w : wide;
    out[1] = moy_ui_text_block(&s, b, t, role, 0, w > 0 ? TEXT_LINES : 1, 0, -1, -1, 1, 0, 0);
}

size_t moy_ui_role_fit(const moy_ui_sink_t *s, int role, moy_ui_span_t t, int maxw) {
    pd_t d;
    open_pd(s, &d, s->fs, 0);
    pf_t f = font_of(&d, role);
    return moy_text_fit_px(f.id, t.p, t.n, maxw, tscale(s));
}

// -- an empty page, a tool, a tooltip ------------------------------------------------

// An icon (slot, else glyph) centred in box b in the wire colour `col`: the
// mask the box holds, else the glyph; 0 where neither draws.
static int icon_col(pd_t *d, int slot, int glyph, moy_ui_box_t b, uint16_t col) {
    int box = b.w < b.h ? b.w : b.h;
    uint32_t f24 = moy_ui_icon_font(1), f16 = moy_ui_icon_font(0);
    uint32_t font = box >= 24 && f24 ? f24 : f16 ? f16 : 0;
    if (slot >= 0 && font && !d->run && !d->s->cart) {
        int size = font == f24 ? 24 : 16;
        int w = moy_text_glyph(&d->t, font, MOY_UI_ICON_FIRST + slot,
                               b.x + moy_ui_fdiv(b.w - size, 2),
                               b.y + moy_ui_fdiv(b.h - size, 2), col, 1);
        d->row->st[MOY_ST_N_TEXT]++;
        if (w > 0) {
            return 1;
        }
    }
    if (glyph >= 0) {
        d->row->st[MOY_ST_N_FILL] += moy_ui_glyph_draw(&d->t, glyph, b.x, b.y, b.w, b.h, col,
                                                       d->fs);
        return 1;
    }
    return 0;
}

int moy_ui_tool_draw(const moy_ui_sink_t *s, moy_ui_box_t b, int slot, int glyph,
                     moy_ui_span_t word, int flags, int interact, int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int k = d.fs, r = (b.w < 30 * k ? 6 : 8) * k;
    uint16_t g = ground(&d);
    int ink_i = tok(&d, MOY_UI_T_INK, MOY_UI_T_INK);
    int word_i = tok(&d, MOY_UI_T_INK_DIM, MOY_UI_T_INK);
    int disabled = (flags & MOY_UI_F_DISABLED) != 0;
    int on = (flags & MOY_UI_F_ON) != 0;
    uint16_t under = g;
    if (on) {
        int mi = -1;
        moy_ui_current_in(s, b, MOY_UI_ITEM_CELL, r, s->shown ? 0 : MOY_UI_MARK_BACK,
                          d.fs, &mi, 0);
        if (mi >= 0) {
            ink_i = word_i = mi;
        }
    } else if (!disabled && interact >= 0) {
        // a resting pointer's plate, the ink a tenth over the ground; pressed, a fifth
        under = plate_of(g, pal(&d, ink_i), interact == MOY_UI_PRESSED ? 51 : 26);
        rrect(&d, b.x, b.y, b.w, b.h, r, 1, under, 0, 0);
    }
    if ((flags & MOY_UI_F_FOCUS) && moy_ui_sink_marks(s)) {
        int mi = -1;
        moy_ui_focus_in(s, b, MOY_UI_ITEM_CELL, r, on ? MOY_UI_MARK_BOTH : 0, d.fs, NULL, &mi, 0);
        if (mi >= 0) {
            ink_i = mi;
        }
    }
    uint16_t ink = pal(&d, ink_i), wink = pal(&d, word_i);
    if (disabled) {
        ink = plate_of(under, ink, 102);            // half strength: 0.4 of the ink
        wink = plate_of(under, wink, 102);
    }
    int sc = tscale(s);
    if (d.desk || word.n == 0) {
        // the icon by the tool's size: 16 under 30, 20 under 40, else 24
        int side = (d.desk ? (b.w < 40 * k ? 20 : 24) : 16) * k;
        moy_ui_box_t ib = {(int16_t)(b.x + moy_ui_fdiv(b.w - side, 2)),
                           (int16_t)(b.y + moy_ui_fdiv(b.h - side, 2)), (int16_t)side,
                           (int16_t)side};
        icon_col(&d, slot, glyph, ib, ink);
        return MOY_UI_OK;
    }
    // the handheld's: the icon, its word under it in the caption face
    pf_t f = font_of(&d, MOY_UI_FONT_CAPTION);
    int side = 16 * k, lh = f.line * sc;
    int top = b.y + moy_ui_fdiv(b.h - side - lh, 2);
    moy_ui_box_t ib = {(int16_t)(b.x + moy_ui_fdiv(b.w - side, 2)), (int16_t)top, (int16_t)side,
                       (int16_t)side};
    icon_col(&d, slot, glyph, ib, ink);
    int w = tw(&f, word.p, word.n, sc);
    text(&d, &f, word.p, word.n, b.x + moy_ui_fdiv(b.w - w, 2), top + side, lh, wink, sc);
    return MOY_UI_OK;
}

int moy_ui_tip_draw(const moy_ui_sink_t *s, moy_ui_box_t at, moy_ui_span_t t, moy_ui_box_t in,
                    int fs, int desk) {
    pd_t d;
    open_pd(s, &d, fs, desk);
    int k = d.fs, sc = tscale(s);
    pf_t f = font_of(&d, MOY_UI_FONT_UI);
    int pad = 10 * k, h = f.line * sc + 2 * 5 * k;
    int w = tw(&f, t.p, t.n, sc) + 2 * pad;
    int x = at.x + at.w / 2 - w / 2, y = at.y + at.h + 4 * k;
    if (x + w > in.x + in.w - 4 * k) {
        x = in.x + in.w - 4 * k - w;
    }
    if (x < in.x + 4 * k) {
        x = in.x + 4 * k;
    }
    if (y + h > in.y + in.h) {
        y = at.y - 4 * k - h;           // no room under it: over it
    }
    uint16_t g = ground(&d);
    rrect(&d, x, y, w, h, 6 * k, 1, pal(&d, tok(&d, MOY_UI_T_INK, MOY_UI_T_INK)), 0, 0);
    text(&d, &f, t.p, t.n, x + pad, y, h, g, sc);
    return MOY_UI_OK;
}

