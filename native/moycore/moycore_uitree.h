/* The UI tree engine's Lua face (native/moy_uitree/moy_uitree.h): the global
 * function `__moy_uitree()`, which makes a store, an engine of its own. The
 * UI tree layer's C back end (runtime/run/uitree_engine.lua) takes it and
 * clears the global before a cart's own scripts run; a cart never calls it.
 * A store's methods are the engine's calls, one each, by the names
 * modmoy_uitree.c gives them on MicroPython; a refusal answers below 0, and
 * `error()` and `error_code()` say why. A text crosses as a Lua string, a
 * NUL-separated list as one string with its NULs.
 *
 *   e:state(name, type, values) e:model(slot, names, types, key)
 *   e:row_of(slot, model)       e:labels(name, keys, words)
 *   e:action(name, label, hint, when, off, flags, letters, icon)
 *   e:action_row(a, slot) e:action_chars(a, chars)
 *   e:derive(slot, src, text)   uit_derive: a derive's condition (text false) or template
 *   e:derive_settle()           e:derive_reads(slot) -> the slots it reads, a list
 *   e:expr(src, cond)           uit_expr: a front's own template (cond false) or condition
 *   e:expr_holds(x) e:expr_text(x) e:action_holds(a) -> a condition's bool, a template's text
 *   e:set_int(slot, v) e:set_num(slot, v) e:set_text(slot, s)
 *   e:set_absent(slot) e:set_model(slot, n, cells)
 *   e:get_int(slot) e:get_text(slot) e:get_cell(slot, row, f) e:absent(slot)
 *   e:build_begin(page_id) e:node(kind, key, parent) e:prop(node, name, src, repr)
 *   e:node_action(node, a) e:build_end()
 *   e:open() e:close() e:want_focus(key) e:focus_missed()
 *   e:frame(flags)              -> uit_run_frame over the run's canvas
 *   e:backed()                  -> whether the host took the way back the frame
 *                               drawn last offered (uit_run_backed), once
 *   e:keys_taken()              the front's canvas took this tick's keys: the
 *                               next frame sees none (uit_run_keys_taken)
 *   e:on_draw(fn)               a canvas's draw, fn(node, x, y, w, h, row), called
 *                               inside the frame; what it raises the frame raises
 *   e:next()                    -> kind, a, b, c, text; nil where none waits
 *   e:trace_next()              -> "KIND\1NAME\1TEXT", nil where none waits
 *   e:live(nodes)               -> the units shown: bit i set where node nodes[i]
 *                               showed in the last frame (uit_live), below 0 a refusal
 *   e:can(a, row) e:letter(ch) e:dialog() e:unfocused() e:editing()
 *   e:back_dialog() e:back_popover() -> action (-1 none, -2 no popover), key
 *   e:focused() e:popover() e:hints() e:leave() e:dump()
 *   e:set_placed(on)            the page lowered next is placed (uit_set_placed): one
 *                               that holds panes, a pane or tools
 *   e:panes_set(du, pane_cur, mouse, clock) uit_panes_set: the pane the keys reach (its
 *                               key, nil none) and the app's clock in ms; a run's frame
 *                               sets the desk unit and the pointer itself
 *   e:pane_ask(node, what, arg) -> uit_pane_ask's answer
 *   e:panes()                   -> the last pass's panes (uit_panes) as a list of ints
 *   e:stop(i)                   -> the last frame's stop i's id (uit_stop), nil past the last
 *   e:pics(budget, fn)          the picture body as the store's pictures (uit_pics_on), fn(pic,
 *                               w, h, lend) its source (moycore_uit_src says what it answers)
 *   e:pics_step() e:pics_owed() e:pics_changed(pic) e:pics_held(pic, w, h) e:pics_stats()
 *   e:error() e:error_code() e:error_fix() e:error_node() e:free()
 *
 * Beside it the global `__moy_key()`, which the layer takes for ui.key and
 * ui.mods: the run's frame key event, the same where it is a press (else 0)
 * and the modifiers held now (moycore_run.h's SNAP_KEY_EVENT, SNAP_KEY_PRESS
 * and SNAP_MODS), three 0s with no run.
 *
 * Included by native/moycore/moycore_lua.c and opened when the build has
 * native/moy_uitree (MOYCORE_UITREE), with the prop check's global beside it
 * (moycore_uitree_check.h). The host checker's bare Lua
 * (tools/uitree_lua_check.py) includes it with MOYCORE_UITREE_STORE: a store
 * with no run, so no `frame` and no `__moy_key`, its pages lowered and never
 * drawn. */
#ifndef MOYCORE_UITREE_H
#define MOYCORE_UITREE_H

#include <stdio.h>
#include <string.h>

#include "lua.h"
#include "lauxlib.h"

#include "moy_uitree.h"
#ifndef MOYCORE_UITREE_STORE
#include "moycore_lua.h"
#include "moycore_run.h"
#else
#include "moy.h"
#endif
#include "moycore_uitree_check.h"

#define MOYCORE_UIT_MT "moy.uitree"

typedef struct {
    uit_t *e;
    lua_State *L;           // the state a frame runs in, while it runs
    int draw;               // on_draw's function (a registry ref), LUA_NOREF none
    int raised;             // what a draw raised inside the frame (a registry ref), raised after it
    int src;                // pics' function (a registry ref), LUA_NOREF none
} moycore_uit_t;

static moycore_uit_t *moycore_uit_of(lua_State *L)
{
    moycore_uit_t *u = (moycore_uit_t *)luaL_checkudata(L, 1, MOYCORE_UIT_MT);
    if (u->e == NULL) luaL_error(L, "the UI tree store is freed");
    return u;
}

static uit_t *moycore_uit(lua_State *L)
{
    return moycore_uit_of(L)->e;
}

static int moycore_uit_int(lua_State *L, int i)
{
    return (int)luaL_checkinteger(L, i);
}

static const char *moycore_uit_str(lua_State *L, int i, size_t *n)
{
    size_t k = 0;
    const char *s = luaL_checklstring(L, i, &k);
    if (n) *n = k;
    return s;
}

/* An optional text: NULL for nil. */
static const char *moycore_uit_opt(lua_State *L, int i)
{
    return lua_isnoneornil(L, i) ? NULL : luaL_checkstring(L, i);
}

static int l_uit_new(lua_State *L)
{
    moycore_uit_t *u = (moycore_uit_t *)lua_newuserdatauv(L, sizeof *u, 0);
    u->e = uit_new();
    u->L = NULL;
    u->draw = u->raised = u->src = LUA_NOREF;
    if (u->e == NULL) return luaL_error(L, "no memory for a UI tree store");
    uit_set_app(u->e, 1);
    luaL_setmetatable(L, MOYCORE_UIT_MT);
    return 1;
}

static int l_uit_free(lua_State *L)
{
    moycore_uit_t *u = (moycore_uit_t *)luaL_checkudata(L, 1, MOYCORE_UIT_MT);
    if (u->e != NULL) {
        uit_free(u->e);
        u->e = NULL;
    }
    luaL_unref(L, LUA_REGISTRYINDEX, u->draw);
    luaL_unref(L, LUA_REGISTRYINDEX, u->raised);
    luaL_unref(L, LUA_REGISTRYINDEX, u->src);
    u->draw = u->raised = u->src = LUA_NOREF;
    return 0;
}

static int l_uit_state(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t vn = 0;
    const char *v = lua_isnoneornil(L, 4) ? NULL : moycore_uit_str(L, 4, &vn);
    lua_pushinteger(L, uit_state(e, moycore_uit_str(L, 2, NULL), moycore_uit_int(L, 3), v, vn));
    return 1;
}

static int l_uit_model(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t nn = 0, tn = 0;
    const char *names = moycore_uit_str(L, 3, &nn);
    const char *types = moycore_uit_str(L, 4, &tn);
    lua_pushinteger(L, uit_model(e, moycore_uit_int(L, 2), names, nn, (const uint8_t *)types, (int)tn,
                                 moycore_uit_int(L, 5)));
    return 1;
}

static int l_uit_field_enum(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t vn = 0;
    const char *v = moycore_uit_str(L, 4, &vn);
    lua_pushinteger(L, uit_field_enum(e, moycore_uit_int(L, 2), moycore_uit_int(L, 3), v, vn));
    return 1;
}

static int l_uit_row_of(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_row_of(e, moycore_uit_int(L, 2), moycore_uit_int(L, 3)));
    return 1;
}

static int l_uit_labels(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t kn = 0, wn = 0;
    const char *keys = moycore_uit_str(L, 3, &kn);
    const char *words = moycore_uit_str(L, 4, &wn);
    lua_pushinteger(L, uit_labels(e, moycore_uit_str(L, 2, NULL), keys, kn, words, wn));
    return 1;
}

static int l_uit_action(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_action(e, moycore_uit_str(L, 2, NULL), moycore_uit_str(L, 3, NULL),
                                  moycore_uit_str(L, 4, NULL), moycore_uit_opt(L, 5), moycore_uit_int(L, 6),
                                  moycore_uit_int(L, 7), moycore_uit_str(L, 8, NULL),
                                  moycore_uit_str(L, 9, NULL)));
    return 1;
}

static int l_uit_derive(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_derive(e, moycore_uit_int(L, 2), moycore_uit_str(L, 3, NULL), lua_toboolean(L, 4)));
    return 1;
}

static int l_uit_derive_settle(lua_State *L)
{
    lua_pushinteger(L, uit_derive_settle(moycore_uit(L)));
    return 1;
}

static int l_uit_derive_reads(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    int16_t r[32];
    int n = uit_derive_reads(e, moycore_uit_int(L, 2), r, 32);
    n = n < 0 ? 0 : n > 32 ? 32 : n;
    lua_createtable(L, n, 0);
    for (int i = 0; i < n; i++) {
        lua_pushinteger(L, r[i]);
        lua_rawseti(L, -2, i + 1);
    }
    return 1;
}

static int l_uit_expr(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_expr(e, moycore_uit_str(L, 2, NULL), lua_toboolean(L, 3)));
    return 1;
}

static int l_uit_expr_holds(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushboolean(L, uit_expr_holds(e, moycore_uit_int(L, 2)) == 1);
    return 1;
}

static int l_uit_expr_text(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t n = 0;
    const char *s = uit_expr_text(e, moycore_uit_int(L, 2), &n);
    lua_pushlstring(L, s ? s : "", s ? n : 0);
    return 1;
}

static int l_uit_action_holds(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushboolean(L, uit_action_holds(e, moycore_uit_int(L, 2)) == 1);
    return 1;
}

static int l_uit_action_row(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_action_row(e, moycore_uit_int(L, 2), moycore_uit_int(L, 3)));
    return 1;
}

static int l_uit_action_chars(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_action_chars(e, moycore_uit_int(L, 2), moycore_uit_str(L, 3, NULL)));
    return 1;
}

static int l_uit_run(lua_State *L)
{
    lua_pushinteger(L, uit_run(moycore_uit(L), (int)luaL_checkinteger(L, 2), (int)luaL_optinteger(L, 3, -1)));
    return 1;
}

static int l_uit_write(lua_State *L)
{
    lua_pushinteger(L, uit_write(moycore_uit(L), moycore_uit_int(L, 2)));
    return 1;
}

static int l_uit_read(lua_State *L)
{
    lua_pushinteger(L, uit_read(moycore_uit(L), moycore_uit_int(L, 2)));
    return 1;
}

static int l_uit_command(lua_State *L)
{
    lua_pushinteger(L, uit_command(moycore_uit(L), moycore_uit_int(L, 2), luaL_checkstring(L, 3)));
    return 1;
}

static int l_uit_set_int(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_set_int(e, moycore_uit_int(L, 2), (int32_t)luaL_checkinteger(L, 3)));
    return 1;
}

static int l_uit_set_num(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_set_num(e, moycore_uit_int(L, 2), (double)luaL_checknumber(L, 3)));
    return 1;
}

static int l_uit_set_text(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t n = 0;
    const char *s = moycore_uit_str(L, 3, &n);
    lua_pushinteger(L, uit_set_text(e, moycore_uit_int(L, 2), s, n));
    return 1;
}

static int l_uit_set_absent(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_set_absent(e, moycore_uit_int(L, 2)));
    return 1;
}

static int l_uit_set_model(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t n = 0;
    const char *cells = moycore_uit_str(L, 4, &n);
    lua_pushinteger(L, uit_set_model(e, moycore_uit_int(L, 2), moycore_uit_int(L, 3), cells, n));
    return 1;
}

static int l_uit_get_int(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_get_int(e, moycore_uit_int(L, 2)));
    return 1;
}

static int l_uit_get_text(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    size_t n = 0;
    const char *s = uit_get_text(e, moycore_uit_int(L, 2), &n);
    if (s == NULL) lua_pushnil(L);
    else lua_pushlstring(L, s, n);
    return 1;
}

static int l_uit_get_cell(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    const char *s = uit_get_cell(e, moycore_uit_int(L, 2), moycore_uit_int(L, 3), moycore_uit_int(L, 4));
    if (s == NULL) lua_pushnil(L);
    else lua_pushstring(L, s);
    return 1;
}

static int l_uit_absent(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushboolean(L, uit_absent(e, moycore_uit_int(L, 2)));
    return 1;
}

static int l_uit_build_begin(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    uit_build_begin(e, moycore_uit_str(L, 2, NULL));
    return 0;
}

static int l_uit_node(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_node(e, moycore_uit_int(L, 2), moycore_uit_str(L, 3, NULL), moycore_uit_int(L, 4)));
    return 1;
}

static int l_uit_prop(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_prop(e, moycore_uit_int(L, 2), moycore_uit_str(L, 3, NULL),
                                moycore_uit_str(L, 4, NULL), moycore_uit_opt(L, 5)));
    return 1;
}

static int l_uit_node_action(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_node_action(e, moycore_uit_int(L, 2), moycore_uit_int(L, 3)));
    return 1;
}

static int l_uit_build_end(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_build_end(e));
    return 1;
}

static int l_uit_open(lua_State *L)
{
    uit_open(moycore_uit(L));
    return 0;
}

static int l_uit_close(lua_State *L)
{
    uit_close(moycore_uit(L));
    return 0;
}

static int l_uit_want_focus(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_want_focus(e, moycore_uit_opt(L, 2)));
    return 1;
}

static int l_uit_focus_missed(lua_State *L)
{
    lua_pushinteger(L, uit_focus_missed(moycore_uit(L)));
    return 1;
}

/* A canvas's draw, called by the walk inside the frame: on_draw's function
 * with the node and its rect. What it raises is kept, the frame's other draws
 * skipped, and raised once the frame is over (never through the walk). */
static void moycore_uit_draw(void *ud, int node, int model, int row, int x, int y, int w, int h)
{
    moycore_uit_t *u = (moycore_uit_t *)ud;
    lua_State *L = u->L;
    if (L == NULL || u->raised != LUA_NOREF || u->draw == LUA_NOREF) return;
    lua_rawgeti(L, LUA_REGISTRYINDEX, u->draw);
    lua_pushinteger(L, node);
    lua_pushinteger(L, x);
    lua_pushinteger(L, y);
    lua_pushinteger(L, w);
    lua_pushinteger(L, h);
    lua_pushinteger(L, model);
    lua_pushinteger(L, row);
    if (lua_pcall(L, 7, 0, 0) != LUA_OK) u->raised = luaL_ref(L, LUA_REGISTRYINDEX);
}

static int l_uit_on_draw(lua_State *L)
{
    moycore_uit_t *u = moycore_uit_of(L);
    luaL_unref(L, LUA_REGISTRYINDEX, u->draw);
    u->draw = LUA_NOREF;
    if (!lua_isnoneornil(L, 2)) {
        luaL_checktype(L, 2, LUA_TFUNCTION);
        lua_pushvalue(L, 2);
        u->draw = luaL_ref(L, LUA_REGISTRYINDEX);
    }
    uit_on_draw(u->e, u->draw == LUA_NOREF ? NULL : moycore_uit_draw, u);
    return 0;
}

/* The picture body's source (moy_uitree.h's uit_pic_src_fn): pics' function with the picture's
 * text, the size asked and whether it is a lent picture's draw. It answers "bytes", DATA (a cover
 * PNG or a .moyimg); "idx", W, H, PIXELS (MOY64 indices, one byte each); "rgb", LAYER, CLEAR (a
 * make_layer layer of the size asked); or nil, WHY. What it answers stays on the stack of the call
 * that asked until that call returns, so the body copies it from there; what it raises is raised
 * by that call. */
static void moycore_uit_src(void *ud, const char *pic, size_t n, int w, int h, int lend, uit_pic_src_t *out)
{
    moycore_uit_t *u = (moycore_uit_t *)ud;
    lua_State *L = u->L;
    if (L == NULL || u->raised != LUA_NOREF || u->src == LUA_NOREF) return;
    luaL_checkstack(L, 8, "pictures");
    lua_rawgeti(L, LUA_REGISTRYINDEX, u->src);
    lua_pushlstring(L, pic, n);
    lua_pushinteger(L, w);
    lua_pushinteger(L, h);
    lua_pushboolean(L, lend);
    if (lua_pcall(L, 4, 4, 0) != LUA_OK) {
        u->raised = luaL_ref(L, LUA_REGISTRYINDEX);
        return;
    }
    int at = lua_gettop(L) - 3;
    const char *kind = lua_tostring(L, at);
    size_t k = 0;
    if (kind && !strcmp(kind, "bytes") && lua_type(L, at + 1) == LUA_TSTRING) {
        out->p = lua_tolstring(L, at + 1, &out->n);
        out->form = UIT_PIC_BYTES;
    } else if (kind && !strcmp(kind, "idx") && lua_type(L, at + 3) == LUA_TSTRING) {
        out->w = (int32_t)lua_tointeger(L, at + 1);
        out->h = (int32_t)lua_tointeger(L, at + 2);
        out->p = lua_tolstring(L, at + 3, &k);
        out->form = (int64_t)out->w * out->h == (int64_t)k && out->w > 0 ? UIT_PIC_IDX : UIT_PIC_NONE;
        if (out->form == UIT_PIC_NONE) snprintf(out->why, sizeof out->why, "pixels are w * h palette indices");
    } else if (kind && !strcmp(kind, "rgb") && lua_type(L, at + 1) == LUA_TTABLE) {
        lua_getfield(L, at + 1, "__c");
        const moy_canvas *c = (const moy_canvas *)luaL_testudata(L, -1, "moybyte.layer");
        lua_pop(L, 1);
        if (c != NULL && c->pix != NULL) {
            out->p = c->pix;
            out->w = c->w;
            out->h = c->h;
            out->clear = (uint8_t)lua_toboolean(L, at + 2);
            out->form = UIT_PIC_RGB;
        } else {
            snprintf(out->why, sizeof out->why, "not drawn at %dx%d", w, h);
        }
    } else {
        const char *why = lua_tostring(L, at + 1);
        snprintf(out->why, sizeof out->why, "%s", why ? why : "none");
    }
}

static int moycore_uit_raise(lua_State *L, moycore_uit_t *u)
{
    if (u->raised == LUA_NOREF) return 0;
    lua_rawgeti(L, LUA_REGISTRYINDEX, u->raised);
    luaL_unref(L, LUA_REGISTRYINDEX, u->raised);
    u->raised = LUA_NOREF;
    return lua_error(L);
}

/* e:pics(budget, fn): the picture body as the store's pictures, fn its source. */
static int l_uit_pics(lua_State *L)
{
    moycore_uit_t *u = moycore_uit_of(L);
    lua_Integer budget = luaL_checkinteger(L, 2);
    luaL_checktype(L, 3, LUA_TFUNCTION);
    luaL_unref(L, LUA_REGISTRYINDEX, u->src);
    lua_pushvalue(L, 3);
    u->src = luaL_ref(L, LUA_REGISTRYINDEX);
    if (uit_pics_on(u->e, moycore_uit_src, u, (uint32_t)(budget > 0 ? budget : 0)) < 0)
        return luaL_error(L, "no memory for the pictures");
    return 0;
}

static int l_uit_pics_step(lua_State *L)
{
    moycore_uit_t *u = moycore_uit_of(L);
    u->L = L;
    int r = uit_pics_step(u->e);
    u->L = NULL;
    moycore_uit_raise(L, u);
    lua_pushboolean(L, r);
    return 1;
}

static int l_uit_pics_owed(lua_State *L)
{
    lua_pushboolean(L, uit_pics_owed(moycore_uit(L)));
    return 1;
}

static int l_uit_pics_changed(lua_State *L)
{
    size_t n = 0;
    uit_t *e = moycore_uit(L);
    const char *p = luaL_checklstring(L, 2, &n);
    lua_pushboolean(L, uit_pics_changed(e, p, n));
    return 1;
}

/* e:pics_held(pic, w, h) -> its pixels' w, h, the bytes it counts and its first pixel; nil none */
static int l_uit_pics_held(lua_State *L)
{
    size_t n = 0;
    uit_t *e = moycore_uit(L);
    const char *p = luaL_checklstring(L, 2, &n);
    int32_t out[4];
    if (!uit_pics_held(e, p, n, moycore_uit_int(L, 3), moycore_uit_int(L, 4), out)) {
        lua_pushnil(L);
        return 1;
    }
    for (int i = 0; i < 4; i++) lua_pushinteger(L, out[i]);
    return 4;
}

/* e:pics_stats() -> decoded, failed, refused, evicted, used, budget, held */
static int l_uit_pics_stats(lua_State *L)
{
    int32_t out[UIT_PICS_N];
    uit_pics_stats(moycore_uit(L), out);
    for (int i = 0; i < UIT_PICS_N; i++) lua_pushinteger(L, out[i]);
    return UIT_PICS_N;
}

#ifndef MOYCORE_UITREE_STORE
static int l_uit_frame(lua_State *L)
{
    moycore_uit_t *u = moycore_uit_of(L);
    int flags = moycore_uit_int(L, 2);
    u->L = L;
    int r = uit_run_frame(u->e, moycore_RUN.c.con.canvas, flags);
    u->L = NULL;
    if (u->raised != LUA_NOREF) {
        lua_rawgeti(L, LUA_REGISTRYINDEX, u->raised);
        luaL_unref(L, LUA_REGISTRYINDEX, u->raised);
        u->raised = LUA_NOREF;
        return lua_error(L);
    }
    lua_pushinteger(L, r);
    return 1;
}
#endif

static int l_uit_backed(lua_State *L)
{
    (void)moycore_uit(L);
    lua_pushboolean(L, uit_run_backed());
    return 1;
}

static int l_uit_keys_taken(lua_State *L)
{
    (void)moycore_uit(L);
    uit_run_keys_taken();
    return 0;
}

static int l_uit_next(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    int32_t ev[3] = {0, 0, 0};
    char buf[512];
    buf[0] = 0;
    int k = uit_next(e, ev, buf, sizeof buf);
    if (k == UIT_EV_NONE) {
        lua_pushnil(L);
        return 1;
    }
    lua_pushinteger(L, k);
    lua_pushinteger(L, ev[0]);
    lua_pushinteger(L, ev[1]);
    lua_pushinteger(L, ev[2]);
    lua_pushstring(L, buf);
    return 5;
}

static int l_uit_trace_next(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    char buf[512];
    int n = uit_trace_next(e, buf, sizeof buf);
    if (n < 0) lua_pushnil(L);
    else lua_pushlstring(L, buf, (size_t)n < sizeof buf ? (size_t)n : sizeof buf - 1);
    return 1;
}

static int l_uit_can(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushboolean(L, uit_can(e, moycore_uit_int(L, 2), (int)luaL_optinteger(L, 3, -1)));
    return 1;
}

static int l_uit_live(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    luaL_checktype(L, 2, LUA_TTABLE);
    int16_t units[31];
    int n = (int)luaL_len(L, 2), node = -1;
    if (n > 31)
        n = -1;                 /* uit_live refuses it: UIT_E_ARG */
    for (int i = 0; i < n; i++) {
        lua_rawgeti(L, 2, i + 1);
        units[i] = (int16_t)luaL_checkinteger(L, -1);
        lua_pop(L, 1);
    }
    lua_pushinteger(L, uit_live(e, units, n, &node));
    return 1;
}

static int l_uit_set_placed(lua_State *L)
{
    uit_set_placed(moycore_uit(L), lua_toboolean(L, 2));
    return 0;
}

static int l_uit_panes_set(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    uit_panes_set(e, moycore_uit_int(L, 2), moycore_uit_opt(L, 3), lua_toboolean(L, 4),
                  (uint32_t)luaL_checkinteger(L, 5));
    return 0;
}

static int l_uit_pane_ask(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_pane_ask(e, moycore_uit_int(L, 2), moycore_uit_int(L, 3), moycore_uit_int(L, 4)));
    return 1;
}

/* Room for the panes of a workspace: 8 head words, ten a pane (three lists) and eleven a
 * divider, thirteen a split and four its child. */
#define MOYCORE_UIT_PANE_WORDS 320

static int l_uit_panes(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    int32_t w[MOYCORE_UIT_PANE_WORDS];
    int n = uit_panes(e, w, MOYCORE_UIT_PANE_WORDS);
    lua_createtable(L, n, 0);
    for (int i = 0; i < n; i++) {
        lua_pushinteger(L, w[i]);
        lua_rawseti(L, -2, i + 1);
    }
    return 1;
}

static int l_uit_letter(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    lua_pushinteger(L, uit_letter(e, moycore_uit_int(L, 2)));
    return 1;
}

static int l_uit_dialog(lua_State *L)
{
    lua_pushinteger(L, uit_dialog(moycore_uit(L)));
    return 1;
}

static int l_uit_unfocused(lua_State *L)
{
    lua_pushboolean(L, uit_unfocused(moycore_uit(L)));
    return 1;
}

static int l_uit_editing(lua_State *L)
{
    lua_pushboolean(L, uit_editing(moycore_uit(L)));
    return 1;
}

static int l_uit_back_dialog(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    char buf[64];
    buf[0] = 0;
    lua_pushinteger(L, uit_back_dialog(e, buf, sizeof buf));
    lua_pushstring(L, buf);
    return 2;
}

static int l_uit_back_popover(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    char buf[64];
    buf[0] = 0;
    lua_pushinteger(L, uit_back_popover(e, buf, sizeof buf));
    lua_pushstring(L, buf);
    return 2;
}

static int l_uit_focused(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    char buf[64];
    buf[0] = 0;
    int n = uit_focused(e, buf, sizeof buf);
    lua_pushlstring(L, buf, n > 0 ? ((size_t)n < sizeof buf ? (size_t)n : sizeof buf - 1) : 0);
    return 1;
}

static int l_uit_stop(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    char buf[64];
    if (uit_stop(e, moycore_uit_int(L, 2), buf, sizeof buf) < 0)
        return 0;
    lua_pushstring(L, buf);
    return 1;
}

#ifndef MOYCORE_UITREE_STORE
static int l_moy_key(lua_State *L)
{
    const int32_t *s = moycore_run_cur != NULL ? moycore_run_cur->snap : NULL;
    lua_pushinteger(L, s ? s[SNAP_KEY_EVENT] : 0);
    lua_pushinteger(L, s ? s[SNAP_KEY_PRESS] : 0);
    lua_pushinteger(L, s ? s[SNAP_MODS] : 0);
    return 3;
}
#endif

/* Where node KEY (ROWKEY/KEY: a list row's cell of it) was drawn by the last
 * frame: x, y, w, h, else nothing. */
static int l_uit_rect(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    int32_t r[4];
    if (!uit_rect(e, luaL_checkstring(L, 2), r)) return 0;
    for (int i = 0; i < 4; i++) lua_pushinteger(L, r[i]);
    return 4;
}

static int l_uit_popover(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    char buf[64];
    buf[0] = 0;
    if (uit_popover(e, buf, sizeof buf)) lua_pushstring(L, buf);
    else lua_pushnil(L);
    return 1;
}

static int l_uit_hints(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    char buf[512];
    int n = uit_hints(e, buf, sizeof buf);
    lua_pushlstring(L, buf, n > 0 && (size_t)n <= sizeof buf ? (size_t)n : 0);
    return 1;
}

static int l_uit_leave(lua_State *L)
{
    lua_pushinteger(L, uit_leave(moycore_uit(L)));
    return 1;
}

static int l_uit_dump(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    int n = uit_dump(e, NULL, 0);
    if (n < 0) n = 0;
    luaL_Buffer b;
    char *p = luaL_buffinitsize(L, &b, (size_t)n + 1);
    uit_dump(e, p, (size_t)n + 1);
    luaL_pushresultsize(&b, (size_t)n);
    return 1;
}

static int l_uit_error(lua_State *L)
{
    lua_pushstring(L, uit_error(moycore_uit(L)));
    return 1;
}

static int l_uit_error_code(lua_State *L)
{
    lua_pushstring(L, uit_error_code(moycore_uit(L)));
    return 1;
}

static int l_uit_error_fix(lua_State *L)
{
    lua_pushstring(L, uit_error_fix(moycore_uit(L)));
    return 1;
}

static int l_uit_error_node(lua_State *L)
{
    lua_pushinteger(L, uit_error_node(moycore_uit(L)));
    return 1;
}

static void moycore_uitree_open(lua_State *L)
{
    static const luaL_Reg methods[] = {
        {"state", l_uit_state}, {"model", l_uit_model}, {"field_enum", l_uit_field_enum},
        {"row_of", l_uit_row_of},
        {"labels", l_uit_labels}, {"action", l_uit_action}, {"action_row", l_uit_action_row},
        {"derive", l_uit_derive}, {"derive_settle", l_uit_derive_settle}, {"derive_reads", l_uit_derive_reads},
        {"expr", l_uit_expr}, {"expr_holds", l_uit_expr_holds}, {"expr_text", l_uit_expr_text},
        {"action_holds", l_uit_action_holds},
        {"action_chars", l_uit_action_chars},
        {"run", l_uit_run}, {"write", l_uit_write}, {"read", l_uit_read}, {"command", l_uit_command},
        {"set_int", l_uit_set_int}, {"set_num", l_uit_set_num}, {"set_text", l_uit_set_text},
        {"set_absent", l_uit_set_absent}, {"set_model", l_uit_set_model},
        {"get_int", l_uit_get_int}, {"get_text", l_uit_get_text}, {"get_cell", l_uit_get_cell},
        {"absent", l_uit_absent},
        {"build_begin", l_uit_build_begin}, {"node", l_uit_node}, {"prop", l_uit_prop},
        {"node_action", l_uit_node_action}, {"build_end", l_uit_build_end},
        {"open", l_uit_open}, {"close", l_uit_close}, {"want_focus", l_uit_want_focus}, {"focus_missed", l_uit_focus_missed},
        {"pics", l_uit_pics}, {"pics_step", l_uit_pics_step}, {"pics_owed", l_uit_pics_owed},
        {"pics_changed", l_uit_pics_changed}, {"pics_held", l_uit_pics_held}, {"pics_stats", l_uit_pics_stats},
#ifndef MOYCORE_UITREE_STORE
        {"frame", l_uit_frame},
#endif
        {"backed", l_uit_backed}, {"keys_taken", l_uit_keys_taken}, {"on_draw", l_uit_on_draw}, {"next", l_uit_next}, {"trace_next", l_uit_trace_next},
        {"can", l_uit_can}, {"live", l_uit_live}, {"set_placed", l_uit_set_placed},
        {"panes_set", l_uit_panes_set}, {"pane_ask", l_uit_pane_ask}, {"panes", l_uit_panes}, {"letter", l_uit_letter}, {"dialog", l_uit_dialog},
        {"unfocused", l_uit_unfocused}, {"editing", l_uit_editing}, {"back_dialog", l_uit_back_dialog},
        {"back_popover", l_uit_back_popover}, {"focused", l_uit_focused}, {"stop", l_uit_stop},
        {"popover", l_uit_popover}, {"rect", l_uit_rect}, {"hints", l_uit_hints}, {"leave", l_uit_leave},
        {"dump", l_uit_dump}, {"error", l_uit_error}, {"error_code", l_uit_error_code}, {"error_fix", l_uit_error_fix}, {"error_node", l_uit_error_node},
        {"free", l_uit_free},
        {NULL, NULL},
    };
    if (luaL_newmetatable(L, MOYCORE_UIT_MT)) {
        luaL_newlib(L, methods);
        lua_setfield(L, -2, "__index");
        lua_pushcfunction(L, l_uit_free);
        lua_setfield(L, -2, "__gc");
    }
    lua_pop(L, 1);
    lua_pushcfunction(L, l_uit_new);
    lua_setglobal(L, "__moy_uitree");
#ifndef MOYCORE_UITREE_STORE
    lua_pushcfunction(L, l_moy_key);
    lua_setglobal(L, "__moy_key");
#endif
    moycore_uitree_check_open(L);
}

#endif /* MOYCORE_UITREE_H */
