/* A Lua cart's layers, drawn by libmoy's own verbs (#225).
 *
 * Included by modmoycore.c (the boards and the browser) and by
 * runtime/host/moyhost_lua.c (the host), so the two Lua hosts draw into a layer
 * through one body.
 *
 * A moybyte layer is the CONSOLE's object -- device_canvas's off-heap RGB565
 * buffer, lent to the run, composited by draw_layer's blit_window -- and the
 * prelude in runtime/run/lua_ext.py is what a Lua cart holds. Drawing into it is
 * libmoy's: a layer method points con->canvas at a moy_canvas over the
 * layer's buffer for the length of one call and runs the screen's own verb,
 * the trick libmoy's binding plays for its own layers (moy_lua.c's
 * l_layer_method) and the shape of the wasm binding's target(). So a layer
 * answers every verb SPEC.md 6 gives it with the screen's C, its draw state
 * (camera, clip, pal, palt, fillp) is its own and outlives the frame, and
 * nothing per call crosses into Python -- sspr's ten arguments included.
 *
 * draw_layer is native too (__layer_blit): the window copy into the screen,
 * through the host's blit when it has one (the boards' layer restore, whose
 * predicted copy rides the DMA engine) and libmoy's moy_blit_window when it
 * does not, so a frame that composites a layer makes no crossing.
 *
 * The buffer reaches the VM in two steps, because only Lua code may allocate
 * on the VM: __layer_new PARKS it here, and __layer_canvas() -- the next
 * thing the prelude's make_layer calls -- builds the canvas over it as a
 * userdata the layer's table holds. On the boards and in the browser
 * __layer_new is moycore_lua.c's C, which allocates the pixels as the run's
 * own; on the host it is a trampoline into the console's make_layer, which
 * parks the console's buffer through the host's bind (hl_layer_bind).
 *
 * The userdata never owns the pixels. Their owner -- the run, or the
 * console's layer object pinned by the prelude's handle registry -- keeps
 * them until the run's VM, with every canvas in it, is closed.
 */
#ifndef MOYCORE_LAYERS_H
#define MOYCORE_LAYERS_H

#include <stddef.h>

#include "lua.h"
#include "lauxlib.h"

#include "moy.h"

#define MOYCORE_LAYER_MT "moybyte.layer"

/* draw_layer's copy: the window of `src` at (cam_x, cam_y) into the screen.
 * NULL is libmoy's moy_blit_window; a board hands the kernel's layer restore
 * (moy_gfx's mg_lr_blit over the screen canvas's state), whose predicted copy
 * rides its DMA engine. */
typedef void (*moycore_layer_blit_fn)(void *state, moy_canvas *dst,
                                      const moy_canvas *src, int cam_x, int cam_y,
                                      int edited);
/* The restore's prediction forgotten: any copy in flight waited for, and no
 * layer named. A layer's pixels go back only after this (THE PREDICTION
 * GOES FIRST, moycore_layers_forget). */
typedef void (*moycore_layer_forget_fn)(void *state);

/* The screen is about to be painted over, whole: `pix` its pixels now, the
 * answer where to paint, or NULL for where they are (native/moy_glass's
 * moy_present.h, THE RUN'S GROUND). A layer's pixels answer NULL. */
typedef uint16_t *(*moycore_cover_fn)(const uint16_t *pix);

typedef struct {
    moy_console *con;            /* whose canvas a layer method swaps */
    moy_pixel   *pix;            /* parked by the bind, taken by the canvas */
    int          w, h;
    moycore_layer_blit_fn blit;  /* the host's, or NULL */
    moycore_layer_forget_fn forget;  /* the host's, set with blit */
    void        *blit_state;
    moycore_cover_fn cover;      /* the board's, or NULL */
} moycore_layers;

/* Whether moy_rect(c, x, y, w, h) paints all of `c`, solid. */
static inline bool moycore_rect_covers(const moy_canvas *c, int x, int y, int w, int h)
{
    if (w < c->w || h < c->h) return false;     /* nearly every rect ends here */
    x -= c->cam_x;
    y -= c->cam_y;
    return c->fillp == 0 && x <= 0 && y <= 0 && x + w >= c->w && y + h >= c->h
        && c->clip_x0 <= 0 && c->clip_y0 <= 0 && c->clip_x1 >= c->w && c->clip_y1 >= c->h;
}

static inline void moycore_layers_cover(moycore_layers *ls)
{
#ifdef MOY_PIXEL_RGB565
    if (ls->cover) {
        uint16_t *p = ls->cover((const uint16_t *)ls->con->canvas->pix);
        if (p) ls->con->canvas->pix = (moy_pixel *)p;
    }
#else
    (void)ls;
#endif
}

/* THE PREDICTION GOES FIRST: the host's restore state names a layer of this
 * run as its predicted copy's source, and the screen canvas kicks that copy
 * (a DMA read) at its next frame. Before a layer's pixels go back -- the
 * run's close, or its owner's end returning the loans the close has not
 * (moycore_lua_owner_ends) -- the prediction is forgotten and the hooks
 * unbound: a DMA read of a returned paged buffer is an MMU fault, a panic
 * (a T-Deck's run ended from the kernel's front, 2026-12-17). */
static inline void moycore_layers_forget(moycore_layers *ls)
{
    if (ls->forget && ls->blit_state)
        ls->forget(ls->blit_state);
    ls->blit = NULL;
    ls->forget = NULL;
    ls->blit_state = NULL;
}

/* Park a layer's buffer for the next __layer_canvas. 0 on success; nonzero
 * when the buffer cannot hold w x h pixels. Touches no Lua state. */
static inline int moycore_layers_park(moycore_layers *ls, void *pix, size_t nbytes,
                               int w, int h)
{
    if (!pix || w <= 0 || h <= 0
        || nbytes / sizeof(moy_pixel) < (size_t)w * (size_t)h)
        return 1;
    ls->pix = (moy_pixel *)pix;
    ls->w = w;
    ls->h = h;
    return 0;
}

/* __layer_canvas() -> the parked buffer as a canvas, wired as the screen is:
 * a layer is composited onto the screen verbatim, so it must encode colours
 * the way the screen does (and that includes a cart's SPEC.md 3.1 palette,
 * which the console's layer carries too). */
static inline int moycore_layers_canvas(lua_State *L)
{
    moycore_layers *ls = (moycore_layers *)lua_touserdata(L, lua_upvalueindex(1));
    moy_canvas *c;
    if (!ls->pix) return luaL_error(L, "make_layer: no layer buffer was bound");
    c = (moy_canvas *)lua_newuserdatauv(L, sizeof(moy_canvas), 0);
    moy_canvas_init(c, ls->pix, ls->w, ls->h);
#ifdef MOY_PIXEL_RGB565
    moy_canvas_wire(c, ls->con->canvas->wire);
#endif
    ls->pix = NULL;
    luaL_setmetatable(L, MOYCORE_LAYER_MT);
    return 1;
}

/* A layer method: upvalue 1 the context, upvalue 2 the screen verb it runs.
 * `self` is the prelude's layer table; its `__c` is the canvas, and `__e` is
 * set so draw_layer can tell the console the pixels moved behind its back.
 * The verb sees exactly the arguments it always does, the canvas in self's
 * slot below them: a cart's __tostring inside print may drop the layer.
 * Protected, so an error cannot leave the screen's verbs drawing into the
 * layer: the canvas is put back first and the error re-raised. */
static inline int moycore_layers_call(lua_State *L)
{
    moycore_layers *ls = (moycore_layers *)lua_touserdata(L, lua_upvalueindex(1));
    moy_canvas *c = NULL, *save;
    int st;
    if (lua_type(L, 1) == LUA_TTABLE) {
        lua_getfield(L, 1, "__c");
        c = (moy_canvas *)luaL_testudata(L, -1, MOYCORE_LAYER_MT);
    }
    if (!c)
        return luaL_error(L, "a layer method needs its layer: "
                             "call it with a colon, lay:rect(...)");
    lua_pushboolean(L, 1);
    lua_setfield(L, 1, "__e");
    lua_replace(L, 1);
    luaL_checkstack(L, 1, NULL);
    lua_pushvalue(L, lua_upvalueindex(2));
    lua_insert(L, 2);
    save = ls->con->canvas;
    ls->con->canvas = c;
    st = lua_pcall(L, lua_gettop(L) - 2, LUA_MULTRET, 0);
    ls->con->canvas = save;
    if (st != LUA_OK) return lua_error(L);
    return lua_gettop(L) - 1;
}

/* __layer_verb(fn) -> the layer method that runs `fn` against the layer. */
static inline int moycore_layers_verb(lua_State *L)
{
    luaL_checktype(L, 1, LUA_TFUNCTION);
    lua_pushvalue(L, lua_upvalueindex(1));
    lua_pushvalue(L, 1);
    lua_pushcclosure(L, moycore_layers_call, 2);
    return 1;
}

/* __layer_blit(canvas, cam_x, cam_y, edited): draw_layer, with no crossing.
 * The camera is truncated as the Python tier's int() does, so a scrolling
 * cart's fractional camera lands on the same row on every tier. */
static inline int moycore_layers_blit(lua_State *L)
{
    moycore_layers *ls = (moycore_layers *)lua_touserdata(L, lua_upvalueindex(1));
    const moy_canvas *src = (const moy_canvas *)luaL_checkudata(L, 1, MOYCORE_LAYER_MT);
    lua_Number cx = luaL_optnumber(L, 2, 0), cy = luaL_optnumber(L, 3, 0);
    int edited = lua_toboolean(L, 4);
    if (!(cx == cx) || !(cy == cy) || cx > (lua_Number)1e9f || cx < (lua_Number)-1e9f
        || cy > (lua_Number)1e9f || cy < (lua_Number)-1e9f)
        return luaL_error(L, "draw_layer: the camera is not a number");
    if (src->w >= ls->con->canvas->w && src->h >= ls->con->canvas->h)
        moycore_layers_cover(ls);
    if (ls->blit)
        ls->blit(ls->blit_state, ls->con->canvas, src, (int)cx, (int)cy, edited);
    else
        moy_blit_window(ls->con->canvas, src, (int)cx, (int)cy);
    return 0;
}

/* Install __layer_canvas, __layer_verb and __layer_blit, which the prelude
 * captures and clears before the cart runs. `ls` must outlive the VM, and a
 * host sets its blit after this. */
static inline void moycore_layers_open(lua_State *L, moycore_layers *ls,
                                moy_console *con)
{
    ls->con = con;
    ls->pix = NULL;
    ls->blit = NULL;
    ls->forget = NULL;
    ls->blit_state = NULL;
    luaL_newmetatable(L, MOYCORE_LAYER_MT);
    lua_pushboolean(L, 0);
    lua_setfield(L, -2, "__metatable");
    lua_pop(L, 1);
    lua_pushlightuserdata(L, ls);
    lua_pushcclosure(L, moycore_layers_canvas, 1);
    lua_setglobal(L, "__layer_canvas");
    lua_pushlightuserdata(L, ls);
    lua_pushcclosure(L, moycore_layers_verb, 1);
    lua_setglobal(L, "__layer_verb");
    lua_pushlightuserdata(L, ls);
    lua_pushcclosure(L, moycore_layers_blit, 1);
    lua_setglobal(L, "__layer_blit");
}

#endif
