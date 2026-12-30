// A page's frame on a run (moy_uitree.h's uit_run_frame): the engine's walk
// over the RUN face's context and sink (native/moy_ui/moy_ui_run.h), so a Lua
// or compiled app's page draws into the run's canvas as a Python app's page
// draws into its layer.

#include <string.h>

#include "moy.h"
#include "moy_uitree.h"
#include "moy_uitree_int.h"
#include "moy_ui_run.h"

#ifdef ESP_PLATFORM
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#endif

typedef struct {
    uit_t *e;
    int flags, input;           // input: -1 the one in use
} run_frame_t;

// A game's page: the layer it is painted into, the frame it holds the game
// at, and its look.
struct uit_page {
    moy_canvas c;               // the layer; its pix NULL before the first pass
    int x, y;                   // where it stands on the game's canvas
    moy_pixel *held;
    int hw, hh;
    int16_t cells[8], ink[3];
    int key, ground;
};

static int run_hints(void *e, char *buf, size_t cap)
{
    return uit_hints((uit_t *)e, buf, cap);
}

// A tick's keys into the page's text editor's document, ahead of the page: the byte typed, the
// arrows pressed (the input's first four buttons, UIT_DK_LEFT...), the key pressed; the edit an
// event (UIT_EV_DOC) the front takes with the frame's.
static int run_keys(void *e, const int32_t *in, int32_t press)
{
    int typed = in[MOY_UI_IN_KEY] < 0x100 ? in[MOY_UI_IN_KEY] : 0;
    return uit_doc_keys((uit_t *)e, typed, in[MOY_UI_IN_MODS], in[MOY_UI_IN_BTNP] & 15, press, UIT_DK_EVENT) >= 0;
}

static int run_due(void *e)
{
    return uit_due((uit_t *)e);
}

void uit_run_forget(uit_t *e)
{
    moy_ui_run_forget(e);
    if (e->page) {
        UIT_FREE(e->page->c.pix);
        UIT_FREE(e->page->held);
        UIT_FREE(e->page);
        e->page = NULL;
    }
}

int uit_run_clip(const uit_t *e, void *target)
{
    int32_t r[4];
    if (!target || !uit_draw_clip(e, r))
        return 0;
    moy_clip((moy_canvas *)target, r[0], r[1], r[2], r[3]);
    return 1;
}

void uit_run_unclip(void *target)
{
    moy_clip_reset((moy_canvas *)target);
}

// What a frame's walk leaves of the stack of the task it runs on: a node's own drawing
// under the walk's last check, or a canvas node's draw in the app. A page nested past it
// is short of nodes and `uit_deep` answers 1, which the app's tier raises.
#define UIT_RUN_STACK 4096

static int frame_on_run(void *ud, moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t surf, int32_t face)
{
    const run_frame_t *a = (const run_frame_t *)ud;
#ifdef ESP_PLATFORM
    uit_stack_floor(a->e, (const char *)pxTaskGetStackStart(NULL) + UIT_RUN_STACK);
#endif
    int flags = (a->flags & ~UIT_F_DESK) | UIT_F_GEN;     // its regions carry gens, as a Python app's do
    if (face & MOYCORE_UI_FACE_DESK)
        flags |= UIT_F_DESK;
    int input = a->input >= 0 ? a->input : moy_ui_input();
    if (input < 0 || input >= MOY_UI_INPUTS)
        input = UIT_IN_KEYS;
    int fs = s->fs > 1 ? s->fs : 1;
    int32_t keys[2];
    moy_ui_run_role_keys(keys);
    uit_role_keys(a->e, keys[1], keys[0]);      // on the page the last frame drew, as a Python app's keys
    if (a->e->has_panes) {
        // its panes' desk unit is the engine's own unit (1 on a desk, else the font scale), and a
        // pointer that hovers is a desk's that no finger drives (a divider's grab takes no slop)
        uit_t *e = a->e;
        e->du = (int16_t)((flags & UIT_F_DESK) ? 1 : fs);
        if (e->arr)
            e->arr->mouse = (uint8_t)((flags & UIT_F_DESK) && input != UIT_IN_TOUCH);
    }
    moy_ui_run_hinter(run_hints, a->e);         // its band, for the console's system menu
    moy_ui_run_keyer(run_keys, a->e);           // its text editor's keys, at the next tick's begin
    moy_ui_run_duer(run_due, a->e);
    if (moy_ui_run_holds()) {
        if (uit_still(a->e, c, surf.x, surf.y, surf.w, surf.h, flags, fs, input)) {
            moy_ui_api_host_rest(c);
            return 0;
        }
        moy_ui_api_host_kept(c);
    }
    return uit_frame(a->e, c, s, surf.x, surf.y, surf.w, surf.h, flags, fs, input);
}

int uit_run_frame(uit_t *e, void *target, int flags)
{
    run_frame_t a = {e, flags, -1};
    return moy_ui_run_with(target, frame_on_run, &a);
}

static struct uit_page *page_of(uit_t *e)
{
    if (!e->page && (e->page = UIT_MALLOC(sizeof *e->page))) {
        memset(e->page, 0, sizeof *e->page);
        memset(e->page->cells, 0xFF, sizeof e->page->cells + sizeof e->page->ink);
    }
    return e->page;
}

// `*pix` as w by h pixels, what it held gone where it was another size.
static int sized(moy_pixel **pix, int *pw, int *ph, int w, int h)
{
    if (*pix && *pw == w && *ph == h)
        return 0;
    UIT_FREE(*pix);
    *pix = UIT_MALLOC((size_t)w * h * sizeof(moy_pixel));
    *pw = w;
    *ph = h;
    return *pix ? 0 : UIT_E_NOMEM;
}

void uit_run_skin(uit_t *e, const int16_t cells[8], int key, const int16_t ink[3], int ground)
{
    struct uit_page *p = page_of(e);
    if (!p)
        return;
    memcpy(p->cells, cells, sizeof p->cells);
    memcpy(p->ink, ink, sizeof p->ink);
    p->key = key;
    p->ground = ground;
    moy_ui_run_inks(p->ink);
}

int uit_run_keep(uit_t *e, const void *target)
{
    const moy_canvas *t = target;
    struct uit_page *p = page_of(e);
    if (!p || sized(&p->held, &p->hw, &p->hh, t->w, t->h) < 0)
        return UIT_E_NOMEM;
    memcpy(p->held, t->pix, (size_t)t->w * t->h * sizeof(moy_pixel));
    return 0;
}

int uit_run_page(uit_t *e, const void *target, const uint8_t *sheet, int w, int h, int32_t btnp, int from)
{
    enum { LEFT = 1 << MOY_BTN_LEFT, RIGHT = 1 << MOY_BTN_RIGHT, UP = 1 << MOY_BTN_UP, DOWN = 1 << MOY_BTN_DOWN,
           GO = 1 << MOY_BTN_A | 1 << MOY_BTN_RUN, BACK = 1 << MOY_BTN_B };
    const moy_canvas *t = target;
    struct uit_page *p = page_of(e);
    int32_t g[6], box[4];
    if (!p || !uit_page_game(e, g))
        return UIT_E_ARG;
    int lw = p->c.w, lh = p->c.h, left = 0, match = from == UIT_RUN_MATCH,
        what = match ? MOY_UI_RUN_MATCH : from == UIT_RUN_OWN ? MOY_UI_RUN_KEYS : 0;
    moy_pixel *pix = p->c.pix;
    int bad = sized(&pix, &lw, &lh, g[0] ? g[4] : t->w, g[0] ? g[5] : t->h);
    p->c = *t;
    p->c.pix = pix;
    p->c.w = lw;
    p->c.h = lh;
    if (bad < 0)
        return bad;
    p->x = g[0] ? g[2] : 0;
    p->y = g[0] ? g[3] : 0;
    if (g[0]) {
        moy_reset_state(&p->c);
        moy_cls(&p->c, p->ground);
        btnp = what = 0;
    } else {
        if (p->held && p->hw == lw && p->hh == lh)
            memcpy(pix, p->held, (size_t)lw * lh * sizeof *pix);
        uint32_t tick, serial;
        const int32_t *snap = from == UIT_RUN_OWN ? moycore_ui_snap(&tick, &serial) : NULL;
        int ptr = snap ? snap[MOYCORE_UI_SNAP_PTR] : 0;
        if (btnp & BACK) {
            left = !uit_items_back(e) && g[1] ? UIT_RUN_LEFT : 0;
            btnp = 0;
        } else if (uit_items_keys(e, !!(btnp & RIGHT) - !!(btnp & LEFT), !!(btnp & DOWN) - !!(btnp & UP),
                                  !!(btnp & GO), box)) {
            btnp = 0;
            what &= ~MOY_UI_RUN_KEYS;
        }
        if (snap && !uit_items_point(e, snap[MOYCORE_UI_SNAP_X], snap[MOYCORE_UI_SNAP_Y], ptr & 4, ptr & 2))
            what |= MOY_UI_RUN_POINTER;
    }
    moy_ui_run_own(btnp, what);
    run_frame_t a = {e, UIT_F_BARE | UIT_F_TRACE, match ? UIT_IN_KEYS : -1};
    int was = moy_ui_input();
    int cart = moy_ui_cart_text(MOY_UI_CART_ON);    // the cart's fonts and skin: a board ticks it with no VM in it
    if (match)
        moy_ui_set_input(MOY_UI_INPUT_KEYS);
    if (sheet)
        moy_ui_skin_set(sheet, w, h, p->cells, p->key);
    int r = moy_ui_run_with(&p->c, frame_on_run, &a);
    moy_ui_skin_set(NULL, 0, 0, NULL, 0);
    moy_ui_cart_text(cart);
    if (match)
        moy_ui_set_input(was);
    return r < 0 ? r : r | left | (moy_ui_run_owes() ? UIT_RUN_OWES : 0);
}

void uit_run_over(const uit_t *e, void *target)
{
    moy_canvas *t = target;
    const struct uit_page *p = e->page;
    if (!p || !p->c.pix)
        return;
    int x0 = p->x < 0 ? 0 : p->x, y0 = p->y < 0 ? 0 : p->y;
    int x1 = p->x + p->c.w < t->w ? p->x + p->c.w : t->w, y1 = p->y + p->c.h < t->h ? p->y + p->c.h : t->h;
    for (int y = y0; x1 > x0 && y < y1; y++)
        memcpy(t->pix + (size_t)y * t->w + x0, p->c.pix + (size_t)(y - p->y) * p->c.w + (x0 - p->x),
               (size_t)(x1 - x0) * sizeof *t->pix);
}

int uit_run_slides(uit_t *e, const char *next)
{
    moy_ui_ctx_t *c = moy_ui_run_now();
    int s = c != NULL ? uit_slides(e, c, next) : 0, peek = c != NULL && !s ? moy_ui_run_peek() : 0;
    return peek ? (peek < 0 ? UIT_SLIDES_LEFT : UIT_SLIDES_RIGHT) : s;
}

void uit_run_landed(void)
{
    moy_ui_ctx_t *c = moy_ui_run_now();
    if (c)
        moy_ui_api_pan_done(c);
}

void uit_run_moved(void)
{
    moy_ui_run_moved();
}

void uit_run_keys_taken(void)
{
    moy_ui_run_keys_taken();
}

int uit_run_place(int32_t size[2])
{
    return moy_ui_run_place(size);
}

int uit_run_backed(void)
{
    return moy_ui_run_way_taken();
}
