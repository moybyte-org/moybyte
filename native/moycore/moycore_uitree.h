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
 *   e:aside(k)                  -> the page built exchanged with the one in place `k` (uit_aside)
 *   e:open() e:close() e:want_focus(key) e:focus_missed()
 *   e:frame(flags)              -> uit_run_frame over the run's canvas
 *   e:page(btnp, from)          -> uit_run_page over the run's canvas and sheet, a game's page
 *   e:pausing()                 -> whether the page lowered last pauses the game
 *   e:place()                   -> on a desk, and its room's width and height
 *   e:keep() e:over()           uit_run_keep, uit_run_over with the run's canvas
 *   e:skin(...) e:seats() e:tell(ticks, front) e:step(run)     a game's look, a match's presses and digest, its world's step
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
 *   e:set_app(app)              whose the pages are: 1 an app's, 2 a game's (uit_set_app)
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
 *   e:set_doc(slot, doc)        the document state `slot` holds `doc` (uit_set_doc): the engine
 *                               draws it, takes its keys and fills its fields; the store keeps
 *                               `doc` alive while it holds it
 *
 * Beside it the global `__moy_uitree_doc(text, lang)`, which the layer takes for ui.doc: a
 * document (moy_uitree_doc.h), its own undo and clipboard, whose methods are its verbs as
 * modmoy_uitree_doc.c names them on MicroPython: d:step(verb, text) d:go(row, col)
 * d:place_at(line, col, keep) d:select(l0, c0, l1, c1) d:seek(q, forward, here, case)
 * d:undo() d:redo() d:copy() d:select_all() d:completions(names, limit) d:defs()
 * d:count() d:field(name) d:text() d:summary(), lines and columns of the place_at, select
 * and defs from 1, of go from 0.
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
#include <stdlib.h>
#include <string.h>

#include "lua.h"
#include "lauxlib.h"

#include "moy_uitree.h"
#include "moy_uitree_doc.h"
#ifndef MOYCORE_UITREE_STORE
#include "moycore_lua.h"
#include "moycore_run.h"
#else
#include "moy.h"
#endif
#include "moycore_uitree_check.h"

#ifdef ESP_PLATFORM
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#endif

// What the walk leaves of the task's stack: a node's own drawing under the walk's last
// check, or a canvas node's Lua.
#define MOYCORE_UIT_STACK 4096

#define MOYCORE_UIT_MT "moy.uitree"
#define MOYCORE_UIT_DOC_MT "moy.uitree.doc"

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
    uit_use(u->e);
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
    moycore_uit_t *u = (moycore_uit_t *)lua_newuserdatauv(L, sizeof *u, 1);    // its documents
    u->e = uit_new(0);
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

// -- documents ------------------------------------------------------------------------------

static uit_doc_t *moycore_doc(lua_State *L, int i)
{
    uit_doc_t **d = (uit_doc_t **)luaL_checkudata(L, i, MOYCORE_UIT_DOC_MT);
    if (*d == NULL) luaL_error(L, "the document is freed");
    return *d;
}

static int moycore_doc_ok(lua_State *L, int r)
{
    if (r < 0) return luaL_error(L, "no memory for the document");
    return r;
}

static int l_doc_new(lua_State *L)
{
    static const char *const langs[] = {"plain", "python", "lua", "json", "sgr", "markdown", NULL};
    size_t n = 0;
    const char *text = luaL_optlstring(L, 1, "", &n);
    int lang = luaL_checkoption(L, 2, "plain", langs);
    uit_doc_t **d = (uit_doc_t **)lua_newuserdatauv(L, sizeof *d, 0);
    *d = uit_doc_new(text, n);
    if (*d == NULL) return luaL_error(L, "no memory for the document");
    (*d)->lang = (uint8_t)lang;
    (*d)->cols = 80, (*d)->rows = 40;
    luaL_setmetatable(L, MOYCORE_UIT_DOC_MT);
    return 1;
}

static int l_doc_free(lua_State *L)
{
    uit_doc_t **d = (uit_doc_t **)luaL_checkudata(L, 1, MOYCORE_UIT_DOC_MT);
    if (*d != NULL) {
        uit_doc_free(*d);
        *d = NULL;
    }
    return 0;
}

static int l_doc_step(lua_State *L)
{
    static const char *const verbs[] = {"insert", "complete", "indent", "outdent", "cut", "paste",
                                        "duplicate", "set_text", NULL};
    uit_doc_t *d = moycore_doc(L, 1);
    int verb = luaL_checkoption(L, 2, NULL, verbs) + 1;
    size_t n = 0;
    const char *t = verb == UIT_DOC_V_PASTE ? uit_doc_clip(d, &n) : luaL_optlstring(L, 3, NULL, &n);
    lua_pushboolean(L, moycore_doc_ok(L, uit_doc_step(d, verb, t, n)));
    return 1;
}

static int l_doc_go(lua_State *L)
{
    uit_doc_goto(moycore_doc(L, 1), (int32_t)luaL_checkinteger(L, 2), (int32_t)luaL_optinteger(L, 3, 0));
    return 0;
}

static int l_doc_place_at(lua_State *L)
{
    uit_doc_place_at(moycore_doc(L, 1), (int32_t)luaL_checkinteger(L, 2), (int32_t)luaL_checkinteger(L, 3),
                     lua_toboolean(L, 4));
    return 0;
}

static int l_doc_select(lua_State *L)
{
    uit_doc_select_span(moycore_doc(L, 1), (int32_t)luaL_checkinteger(L, 2), (int32_t)luaL_checkinteger(L, 3),
                        (int32_t)luaL_checkinteger(L, 4), (int32_t)luaL_checkinteger(L, 5));
    return 0;
}

static int l_doc_seek(lua_State *L)
{
    uit_doc_t *d = moycore_doc(L, 1);
    size_t n = 0;
    const char *q = luaL_checklstring(L, 2, &n);
    int cs = lua_isnoneornil(L, 5) ? -1 : lua_toboolean(L, 5);
    lua_pushboolean(L, moycore_doc_ok(L, uit_doc_seek(d, q, n, lua_isnoneornil(L, 3) || lua_toboolean(L, 3),
                                                      lua_toboolean(L, 4), cs)));
    return 1;
}

static int l_doc_undo(lua_State *L)
{
    uit_doc_t *d = moycore_doc(L, 1);
    d->run = 0;
    lua_pushboolean(L, moycore_doc_ok(L, uit_doc_undo(d)));
    return 1;
}

static int l_doc_redo(lua_State *L)
{
    uit_doc_t *d = moycore_doc(L, 1);
    d->run = 0;
    lua_pushboolean(L, moycore_doc_ok(L, uit_doc_redo(d)));
    return 1;
}

static int l_doc_copy(lua_State *L)
{
    lua_pushboolean(L, moycore_doc_ok(L, uit_doc_copy(moycore_doc(L, 1))));
    return 1;
}

static int l_doc_select_all(lua_State *L)
{
    uit_doc_select_all(moycore_doc(L, 1));
    return 0;
}

typedef struct {
    lua_State *L;
    int out, n, limit;
    const char *pre;
    size_t pn;
} moycore_doc_each_t;

// `s` appended to the list at out unless it is there already, or the list is full
static int moycore_doc_add(moycore_doc_each_t *a, const char *s, size_t n)
{
    if (a->limit > 0 && a->n >= a->limit) return 1;
    for (int i = 1; i <= a->n; i++) {
        size_t k;
        lua_rawgeti(a->L, a->out, i);
        const char *t = lua_tolstring(a->L, -1, &k);
        int same = k == n && !memcmp(t, s, n);
        lua_pop(a->L, 1);
        if (same) return 0;
    }
    lua_pushlstring(a->L, s, n);
    lua_rawseti(a->L, a->out, ++a->n);
    return 0;
}

static int moycore_doc_word(void *ud, const char *s, size_t n, int32_t line)
{
    (void)line;
    return moycore_doc_add((moycore_doc_each_t *)ud, s, n);
}

// Autocomplete's candidates for the word left of the caret: `names` that start with it, then
// the buffer's own words that do, once each, `limit` at most (12 where none is given).
static int l_doc_completions(lua_State *L)
{
    uit_doc_t *d = moycore_doc(L, 1);
    moycore_doc_each_t a = {L, 0, 0, (int)luaL_optinteger(L, 3, 12), NULL, 0};
    lua_newtable(L);
    a.out = lua_gettop(L);
    size_t pn;
    const char *p = uit_doc_word_prefix(d, &pn);
    if (!pn) return 1;
    lua_pushlstring(L, p, pn);      // the prefix kept: a word's text is the document's own
    a.pre = lua_tolstring(L, -1, &a.pn);
    if (lua_istable(L, 2)) {
        for (lua_Integer i = 1;; i++) {
            size_t k;
            lua_rawgeti(L, 2, i);
            const char *s = lua_tolstring(L, -1, &k);
            if (s == NULL) { lua_pop(L, 1); break; }
            if (k > a.pn && !memcmp(s, a.pre, a.pn)) moycore_doc_add(&a, s, k);
            lua_pop(L, 1);
        }
    }
    uit_doc_words(d, a.pre, a.pn, moycore_doc_word, &a);
    lua_settop(L, a.out);
    return 1;
}

static int moycore_doc_def(void *ud, const char *s, size_t n, int32_t line)
{
    moycore_doc_each_t *a = (moycore_doc_each_t *)ud;
    lua_createtable(a->L, 2, 0);
    lua_pushlstring(a->L, s, n);
    lua_rawseti(a->L, -2, 1);
    lua_pushinteger(a->L, line + 1);
    lua_rawseti(a->L, -2, 2);
    lua_rawseti(a->L, a->out, ++a->n);
    return 0;
}

// The definitions the document names, each {name, line} from 1
static int l_doc_defs(lua_State *L)
{
    uit_doc_t *d = moycore_doc(L, 1);
    moycore_doc_each_t a = {L, 0, 0, 0, NULL, 0};
    lua_newtable(L);
    a.out = lua_gettop(L);
    uit_doc_defs(d, moycore_doc_def, &a);
    return 1;
}

static int l_doc_count(lua_State *L)
{
    int32_t cur, n;
    uit_doc_count(moycore_doc(L, 1), &cur, &n);
    lua_pushinteger(L, cur);
    lua_pushinteger(L, n);
    return 2;
}

// A template's field as a handler reads it: an int, a bool (can_undo, can_redo) or a text (word)
static int l_doc_field(lua_State *L)
{
    uit_doc_t *d = moycore_doc(L, 1);
    const char *f = luaL_checkstring(L, 2);
    char buf[96];
    int n = uit_doc_field(d, f, buf, sizeof buf);
    if (n < 0) return luaL_error(L, "a document has no field '%s'", f);
    if (!strcmp(f, "word")) lua_pushlstring(L, buf, (size_t)n);
    else if (!strcmp(f, "can_undo") || !strcmp(f, "can_redo")) lua_pushboolean(L, buf[0] == '1');
    else lua_pushinteger(L, (lua_Integer)strtol(buf, NULL, 10));
    return 1;
}

static int l_doc_text(lua_State *L)
{
    uit_doc_t *d = moycore_doc(L, 1);
    luaL_Buffer b;
    size_t n = uit_doc_text_len(d);
    uit_doc_text_copy(d, luaL_buffinitsize(L, &b, n + 1));
    luaL_pushresultsize(&b, n);
    return 1;
}

static int l_doc_summary(lua_State *L)
{
    char buf[64];
    int n = uit_doc_summary(moycore_doc(L, 1), buf, sizeof buf);
    lua_pushlstring(L, buf, n > 0 ? (size_t)n : 0);
    return 1;
}

static int l_uit_set_doc(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    int slot = moycore_uit_int(L, 2);
    uit_doc_t *d = moycore_doc(L, 3);
    int r = uit_set_doc(e, slot, d);
    if (r >= 0) {               // the store's documents, by slot: what it draws stays alive
        if (lua_getiuservalue(L, 1, 1) != LUA_TTABLE) {
            lua_pop(L, 1);
            lua_newtable(L);
            lua_pushvalue(L, -1);
            lua_setiuservalue(L, 1, 1);
        }
        lua_pushvalue(L, 3);
        lua_rawseti(L, -2, slot);
        lua_pop(L, 1);
    }
    lua_pushinteger(L, r);
    return 1;
}

static void moycore_uitree_doc_open(lua_State *L)
{
    static const luaL_Reg methods[] = {
        {"step", l_doc_step}, {"go", l_doc_go}, {"place_at", l_doc_place_at}, {"select", l_doc_select},
        {"seek", l_doc_seek}, {"undo", l_doc_undo}, {"redo", l_doc_redo}, {"copy", l_doc_copy},
        {"select_all", l_doc_select_all}, {"completions", l_doc_completions}, {"defs", l_doc_defs},
        {"count", l_doc_count}, {"field", l_doc_field}, {"text", l_doc_text}, {"summary", l_doc_summary},
        {NULL, NULL},
    };
    if (luaL_newmetatable(L, MOYCORE_UIT_DOC_MT)) {
        luaL_newlib(L, methods);
        lua_setfield(L, -2, "__index");
        lua_pushcfunction(L, l_doc_free);
        lua_setfield(L, -2, "__gc");
        lua_pushboolean(L, 0);
        lua_setfield(L, -2, "__metatable");
    }
    lua_pop(L, 1);
    lua_pushcfunction(L, l_doc_new);
    lua_setglobal(L, "__moy_uitree_doc");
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

static int l_uit_aside(lua_State *L)
{
    lua_pushinteger(L, uit_aside(moycore_uit(L), moycore_uit_int(L, 2)));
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
#ifndef MOYCORE_UITREE_STORE
    int cut = uit_run_clip(u->e, moycore_RUN.c.con.canvas);
#endif
    if (lua_pcall(L, 7, 0, 0) != LUA_OK) u->raised = luaL_ref(L, LUA_REGISTRYINDEX);
#ifndef MOYCORE_UITREE_STORE
    if (cut) uit_run_unclip(moycore_RUN.c.con.canvas);
#endif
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

static int l_uit_pics_alive(lua_State *L)
{
    lua_pushboolean(L, uit_pics_alive(moycore_uit(L), (uint32_t)luaL_checkinteger(L, 2)));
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
// What a canvas's draw raised inside the frame, raised after it; else `r` pushed.
static int moycore_uit_framed(lua_State *L, moycore_uit_t *u, int r)
{
    u->L = NULL;
    if (u->raised != LUA_NOREF) {
        lua_rawgeti(L, LUA_REGISTRYINDEX, u->raised);
        luaL_unref(L, LUA_REGISTRYINDEX, u->raised);
        u->raised = LUA_NOREF;
        return lua_error(L);
    }
    if (uit_deep(u->e))
        return luaL_error(L, "the page is nested too deep to draw");
    lua_pushinteger(L, r);
    return 1;
}

// A frame's walk stops over the end of the stack of the task it runs on: a page nested
// past it is an error in Lua (`moycore_uit_framed`), never a stack run into the heap.
static void moycore_uit_floor(uit_t *e)
{
#ifdef ESP_PLATFORM
    uit_stack_floor(e, (const char *)pxTaskGetStackStart(NULL) + MOYCORE_UIT_STACK);
#else
    (void)e;
#endif
}

static int l_uit_frame(lua_State *L)
{
    moycore_uit_t *u = moycore_uit_of(L);
    int flags = moycore_uit_int(L, 2);
    u->L = L;
    moycore_uit_floor(u->e);
    return moycore_uit_framed(L, u, uit_run_frame(u->e, moycore_RUN.c.con.canvas, flags));
}

static int l_uit_page(lua_State *L)
{
    moycore_uit_t *u = moycore_uit_of(L);
    int32_t btnp = moycore_uit_int(L, 2);
    int from = moycore_uit_int(L, 3);
    const moy_sheet *sh = moycore_RUN.c.con.sheet;
    u->L = L;
    moycore_uit_floor(u->e);
    return moycore_uit_framed(L, u, uit_run_page(u->e, moycore_RUN.c.con.canvas, sh ? sh->pix : NULL,
                                                 MOY_SHEET_W, MOY_SHEET_H, btnp, from));
}

static int l_uit_pausing(lua_State *L)
{
    int32_t g[6];
    lua_pushboolean(L, uit_page_game(moycore_uit(L), g) && !g[0]);
    return 1;
}

static int l_uit_keep(lua_State *L)
{
    lua_pushinteger(L, uit_run_keep(moycore_uit(L), moycore_RUN.c.con.canvas));
    return 1;
}

static int l_uit_over(lua_State *L)
{
    uit_run_over(moycore_uit(L), moycore_RUN.c.con.canvas);
    return 0;
}

// skin(panel, button, focus, item, key, ink, dim, focus_ink, ground): the
// blocks by their top-left tile, -1 none
static int l_uit_skin(lua_State *L)
{
    int16_t cells[8], ink[3];
    for (int i = 0; i < 4; i++) {
        int t = moycore_uit_int(L, 2 + i);
        cells[2 * i] = (int16_t)(t < 0 ? -1 : t % 16 * 8);
        cells[2 * i + 1] = (int16_t)(t < 0 ? -1 : t / 16 * 8);
    }
    for (int i = 0; i < 3; i++) ink[i] = (int16_t)moycore_uit_int(L, 7 + i);
    uit_run_skin(moycore_uit(L), cells, moycore_uit_int(L, 6), ink, moycore_uit_int(L, 10));
    return 0;
}

// seats() -> the match's ticks simulated (0 outside a match), the presses of
// its two players, or outside one the console's as the first
static int l_uit_seats(lua_State *L)
{
    const int32_t *s = moycore_run_cur != NULL ? moycore_run_cur->snap : NULL;
    lua_pushinteger(L, s ? s[SNAP_MATCH] : 0);
    lua_pushinteger(L, s ? s[SNAP_BTNP] : 0);
    lua_pushinteger(L, s ? s[SNAP_BTNP_P1] : 0);
    return 3;
}

// step(run): the run's world steps now, in the page layer's tick, or with
// `run` false not at all this tick (moycore_lua_step)
static int l_uit_step(lua_State *L)
{
    char err[256];
    if (moycore_lua_step(lua_toboolean(L, 2), err, sizeof err) != 0) {
        lua_pushstring(L, err);
        return lua_error(L);
    }
    return 0;
}

// tell(ticks, front): the digest of the pages after the match's `ticks`, the
// front's own part (its page stack and timers, a text) mixed in first
static int l_uit_tell(lua_State *L)
{
    size_t n;
    int ticks = moycore_uit_int(L, 2);
    const char *front = luaL_checklstring(L, 3, &n);
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; i++) h = (h ^ (uint8_t)front[i]) * 16777619u;
    moycore_RUN.tree[0] = ticks;
    moycore_RUN.tree[1] = (int32_t)uit_digest(moycore_uit(L), h);
    return 0;
}
#endif

static int l_uit_set_app(lua_State *L)
{
    uit_set_app(moycore_uit(L), moycore_uit_int(L, 2));
    return 0;
}

static int l_uit_backed(lua_State *L)
{
    (void)moycore_uit(L);
    lua_pushboolean(L, uit_run_backed());
    return 1;
}

static int l_uit_place(lua_State *L)
{
    int32_t size[2];
    (void)moycore_uit(L);
    lua_pushboolean(L, uit_run_place(size));
    lua_pushinteger(L, size[0]);
    lua_pushinteger(L, size[1]);
    return 3;
}

static int l_uit_keys_taken(lua_State *L)
{
    (void)moycore_uit(L);
    uit_run_keys_taken();
    return 0;
}

// X:slides([name]): uit_run_slides
static int l_uit_slides(lua_State *L)
{
    lua_pushinteger(L, uit_run_slides(moycore_uit(L), luaL_optstring(L, 2, NULL)));
    return 1;
}

static int l_uit_moved(lua_State *L)
{
    (void)moycore_uit(L);
    uit_run_moved();
    return 0;
}

static int l_uit_landed(lua_State *L)
{
    (void)moycore_uit(L);
    uit_run_landed();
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

/* Where a press at (x, y) meets node KEY: its x, y, w, h where the last frame
 * showed it there, else nothing. */
static int l_uit_hit(lua_State *L)
{
    uit_t *e = moycore_uit(L);
    int32_t r[4];
    if (!uit_hit(e, luaL_checkstring(L, 2), (int32_t)luaL_checkinteger(L, 3), (int32_t)luaL_checkinteger(L, 4), r))
        return 0;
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
        {"node_action", l_uit_node_action}, {"build_end", l_uit_build_end}, {"aside", l_uit_aside},
        {"open", l_uit_open}, {"close", l_uit_close}, {"want_focus", l_uit_want_focus}, {"focus_missed", l_uit_focus_missed},
        {"pics", l_uit_pics}, {"pics_step", l_uit_pics_step}, {"pics_owed", l_uit_pics_owed},
        {"pics_alive", l_uit_pics_alive}, {"pics_changed", l_uit_pics_changed}, {"pics_held", l_uit_pics_held}, {"pics_stats", l_uit_pics_stats},
#ifndef MOYCORE_UITREE_STORE
        {"frame", l_uit_frame}, {"page", l_uit_page}, {"pausing", l_uit_pausing}, {"keep", l_uit_keep},
        {"over", l_uit_over}, {"skin", l_uit_skin}, {"seats", l_uit_seats}, {"tell", l_uit_tell}, {"step", l_uit_step},
#endif
        {"set_app", l_uit_set_app}, {"backed", l_uit_backed}, {"place", l_uit_place}, {"keys_taken", l_uit_keys_taken}, {"moved", l_uit_moved}, {"landed", l_uit_landed}, {"slides", l_uit_slides}, {"on_draw", l_uit_on_draw}, {"next", l_uit_next}, {"trace_next", l_uit_trace_next},
        {"can", l_uit_can}, {"live", l_uit_live}, {"set_placed", l_uit_set_placed},
        {"panes_set", l_uit_panes_set}, {"pane_ask", l_uit_pane_ask}, {"panes", l_uit_panes}, {"letter", l_uit_letter}, {"dialog", l_uit_dialog},
        {"unfocused", l_uit_unfocused}, {"editing", l_uit_editing}, {"back_dialog", l_uit_back_dialog},
        {"back_popover", l_uit_back_popover}, {"focused", l_uit_focused}, {"stop", l_uit_stop},
        {"popover", l_uit_popover}, {"rect", l_uit_rect}, {"hit", l_uit_hit}, {"hints", l_uit_hints}, {"leave", l_uit_leave},
        {"dump", l_uit_dump}, {"error", l_uit_error}, {"error_code", l_uit_error_code}, {"error_fix", l_uit_error_fix}, {"error_node", l_uit_error_node},
        {"set_doc", l_uit_set_doc},
        {"free", l_uit_free},
        {NULL, NULL},
    };
    if (luaL_newmetatable(L, MOYCORE_UIT_MT)) {
        luaL_newlib(L, methods);
        lua_setfield(L, -2, "__index");
        lua_pushcfunction(L, l_uit_free);
        lua_setfield(L, -2, "__gc");
        lua_pushboolean(L, 0);
        lua_setfield(L, -2, "__metatable");
    }
    lua_pop(L, 1);
    lua_pushcfunction(L, l_uit_new);
    lua_setglobal(L, "__moy_uitree");
#ifndef MOYCORE_UITREE_STORE
    lua_pushcfunction(L, l_moy_key);
    lua_setglobal(L, "__moy_key");
#endif
    moycore_uitree_check_open(L);
    moycore_uitree_doc_open(L);
}

#endif /* MOYCORE_UITREE_H */
