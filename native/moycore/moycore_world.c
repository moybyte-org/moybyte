// moycore_world.c: a Lua cart's 2D event world, and what a compiled cart's
// shares with it. The contract is moycore_world.h.

#include "moy_platform.h"

#if MOYCORE_WORLD

#include "moycore_world.h"

#include <stdio.h>
#include <string.h>

#include "lauxlib.h"
#include "moy.h"
#include "moy_kmem.h"
#include "moycore_lua.h"

#define OWN 16                  // the fields of one kind's own
#define LOOPS MOYCORE_WORLD_LOOPS
#define ROWS MOYCORE_WORLD_ROWS
#define ID_END ((uintptr_t)1 << MOY_WORLD_ID_BITS)

typedef moycore_loop_t loop_t;

// The run's tables. R_OWN by kind + 1: {field -> its column}; R_FIRST by kind
// + 1: {column -> what it starts as}; R_COL by column: {slot + 1 -> value}.
enum { R_FNS = 1, R_STAGE, R_OWN, R_FIRST, R_COL, R_SCENE, R_ROWS };

static moycore_world_t *self_of(lua_State *L) {
    return lua_touserdata(L, lua_upvalueindex(1));
}

static int refuse(lua_State *L, moycore_world_t *t) {
    return luaL_error(L, "%s", moy_world_error(t->w));
}

static void table(lua_State *L, moycore_world_t *t, int which) {
    lua_rawgeti(L, LUA_REGISTRYINDEX, t->refs);
    lua_rawgeti(L, -1, which);
    lua_remove(L, -2);
}

// -- values -------------------------------------------------------------------

static bool is_actor(lua_State *L, int i) {
    return lua_type(L, i) == LUA_TLIGHTUSERDATA && (uintptr_t)lua_touserdata(L, i) < ID_END;
}

static moy_actor_t arg_actor(lua_State *L, int i) {
    if (!is_actor(L, i)) {
        luaL_typeerror(L, i, "actor");
    }
    return (moy_actor_t)(uintptr_t)lua_touserdata(L, i);
}

static int push_actor(lua_State *L, moy_actor_t a) {
    if (a == 0u) {
        lua_pushnil(L);
    } else {
        lua_pushlightuserdata(L, (void *)(uintptr_t)a);
    }
    return 1;
}

static void value(lua_State *L, int i, moy_wval_t *v) {
    memset(v, 0, sizeof *v);
    switch (lua_type(L, i)) {
        case LUA_TNIL:
        case LUA_TNONE: v->t = MOY_WV_NONE; break;
        case LUA_TBOOLEAN: v->t = MOY_WV_BOOL, v->i = lua_toboolean(L, i); break;
        case LUA_TNUMBER: {
            lua_Integer n = lua_isinteger(L, i) ? lua_tointeger(L, i) : 0;
            v->t = lua_isinteger(L, i) && n >= -(1 << 30) && n < 1 << 30 ? MOY_WV_INT : MOY_WV_NUM;
            v->i = v->t == MOY_WV_INT ? (int32_t)n : 0;
            v->f = v->t == MOY_WV_INT ? 0.0f : (float)lua_tonumber(L, i);
            break;
        }
        case LUA_TSTRING: v->t = MOY_WV_TEXT, v->s = lua_tostring(L, i); break;
        default: v->t = MOY_WV_OTHER; break;
    }
}

static void push_value(lua_State *L, const moy_wval_t *v) {
    switch (v->t) {
        case MOY_WV_BOOL: lua_pushboolean(L, v->i); break;
        case MOY_WV_INT: lua_pushinteger(L, v->i); break;
        case MOY_WV_NUM: lua_pushnumber(L, (lua_Number)v->f); break;
        case MOY_WV_TEXT: lua_pushstring(L, v->s); break;
        default: lua_pushnil(L); break;
    }
}

static int32_t units(lua_State *L, int i) {
    moy_wval_t v;
    int32_t u = 0;
    luaL_checktype(L, i, LUA_TNUMBER);
    value(L, i, &v);
    if (!moy_world_units(&v, &u)) {
        luaL_argerror(L, i, "not a number");
    }
    return u;
}

static const char *text(lua_State *L, int i) {
    luaL_checktype(L, i, LUA_TSTRING);
    return lua_tostring(L, i);
}

// -- an actor's fields ----------------------------------------------------------

// The column of field `key` (a string at `key`) of slot `s`'s kind pushed;
// the cart's error where its kind declares none.
static void push_column(lua_State *L, moycore_world_t *t, int s, int key) {
    int k = moy_world_slot_kind(t->w, s);
    table(L, t, R_OWN);
    lua_rawgeti(L, -1, k + 1);
    lua_pushvalue(L, key);
    if (lua_rawget(L, -2) != LUA_TNUMBER) {
        luaL_error(L, "the kind \"%s\" declares no field '%s'", moy_world_kind_name(t->w, k), lua_tostring(L, key));
    }
    int c = (int)lua_tointeger(L, -1);
    lua_pop(L, 3);
    table(L, t, R_COL);
    lua_rawgeti(L, -1, c);
    lua_remove(L, -2);
}

static int l_index(lua_State *L) {
    moycore_world_t *t = self_of(L);
    moy_actor_t a = arg_actor(L, 1);
    const char *key = text(L, 2);
    int s = moy_world_slot(t->w, a), f = moy_world_field(key);
    moy_wval_t v;
    if (s < 0 && f == MOY_WF_LIVE) {
        lua_pushboolean(L, 0);
        return 1;
    }
    if (s < 0 && (s = moy_world_ghost(t->w, a)) < 0) {
        return luaL_error(L, "reading .%s: this actor was removed", key);
    }
    if (f >= 0) {
        moy_world_get(t->w, s, f, &v);
        push_value(L, &v);
    } else {
        push_column(L, t, s, 2);
        lua_rawgeti(L, -1, s + 1);
    }
    return 1;
}

// Field `key` of slot `s` set to the value at `val` (both absolute).
static void set(lua_State *L, moycore_world_t *t, int s, int key, int val) {
    int f = moy_world_field(lua_tostring(L, key));
    if (f >= 0) {
        moy_wval_t v;
        value(L, val, &v);
        if (moy_world_set(t->w, s, f, &v) != 0) {
            refuse(L, t);
        }
        return;
    }
    push_column(L, t, s, key);
    lua_pushvalue(L, val);
    lua_rawseti(L, -2, s + 1);
    lua_pop(L, 1);
}

static int l_newindex(lua_State *L) {
    moycore_world_t *t = self_of(L);
    int s = moy_world_slot(t->w, arg_actor(L, 1));
    text(L, 2);
    if (s >= 0) {
        set(L, t, s, 2, 3);
    }
    return 0;
}

static int l_tostring(lua_State *L) {
    moycore_world_t *t = self_of(L);
    int s = is_actor(L, 1) ? moy_world_slot(t->w, arg_actor(L, 1)) : -1;
    if (s < 0) {
        lua_pushliteral(L, "<removed actor>");
    } else {
        lua_pushfstring(L, "<%s %d>", moy_world_kind_name(t->w, moy_world_slot_kind(t->w, s)), s);
    }
    return 1;
}

// -- kinds ------------------------------------------------------------------------

static void prop(lua_State *L, moycore_world_t *t, int k, const char *kind, int val) {
    moy_wval_t v;
    const char *p = lua_tostring(L, val - 1);
    value(L, val, &v);
    int got = moy_world_kind_set(t->w, k, p, &v);
    if (got < 0) {
        refuse(L, t);
    }
    if (got > 0) {
        return;
    }
    if (v.t == MOY_WV_OTHER) {
        luaL_error(L, "world.kind(\"%s\"): %s starts as a number, a text, true or false", kind, p);
    }
    table(L, t, R_FIRST);
    lua_rawgeti(L, -1, k + 1);
    int c = (int)lua_rawlen(L, -1) + 1;
    if (c > OWN) {
        luaL_error(L, "world.kind(\"%s\"): a kind declares at most %d fields", kind, OWN);
    }
    lua_pushvalue(L, val);
    lua_rawseti(L, -2, c);
    lua_pop(L, 2);
    table(L, t, R_OWN);
    lua_rawgeti(L, -1, k + 1);
    lua_pushvalue(L, val - 1);
    lua_pushinteger(L, c);
    lua_rawset(L, -3);
    lua_pop(L, 2);
    table(L, t, R_COL);
    if (lua_rawgeti(L, -1, c) == LUA_TNIL) {
        lua_createtable(L, moy_world_cap(t->w), 0);
        lua_rawseti(L, -3, c);
    }
    lua_pop(L, 2);
}

// world.kind(name, {prop = value, ...})
static int l_kind(lua_State *L) {
    moycore_world_t *t = self_of(L);
    const char *name = text(L, 1);
    if (!lua_isnoneornil(L, 2)) {
        luaL_checktype(L, 2, LUA_TTABLE);
    }
    lua_settop(L, 2);
    int k = moy_world_kind(t->w, name);
    if (k < 0) {
        return refuse(L, t);
    }
    for (int which = R_OWN; which <= R_FIRST; which++) {
        table(L, t, which);
        lua_newtable(L);
        lua_rawseti(L, -2, k + 1);
        lua_pop(L, 1);
    }
    lua_pushnil(L);
    while (lua_istable(L, 2) && lua_next(L, 2) != 0) {
        luaL_argcheck(L, lua_type(L, -2) == LUA_TSTRING, 2, "every prop has a name");
        if (strcmp(lua_tostring(L, -2), "groups") == 0) {
            luaL_argcheck(L, lua_istable(L, -1), 2, "groups is a list of names");
            for (int i = 1; lua_rawgeti(L, 4, i) != LUA_TNIL; i++) {
                lua_pushliteral(L, "groups");
                lua_insert(L, -2);
                prop(L, t, k, name, lua_gettop(L));
                lua_pop(L, 2);
            }
            lua_pop(L, 1);
        } else {
            prop(L, t, k, name, 4);
        }
        lua_pop(L, 1);
    }
    return moy_world_kind_done(t->w, k) != 0 ? refuse(L, t) : 0;
}

// -- actors -----------------------------------------------------------------------

// The own fields of the actor just made, as its kind starts them: its slot.
static int born(lua_State *L, moycore_world_t *t, moy_actor_t a) {
    if (a == 0u) {
        refuse(L, t);
    }
    int s = moy_world_slot_of(t->w, a), k = moy_world_slot_kind(t->w, s);
    table(L, t, R_FIRST);
    if (lua_rawgeti(L, -1, k + 1) == LUA_TTABLE) {
        table(L, t, R_COL);
        for (int c = (int)lua_rawlen(L, -2); c > 0; c--) {
            lua_rawgeti(L, -1, c);
            lua_rawgeti(L, -3, c);
            lua_rawseti(L, -2, s + 1);
            lua_pop(L, 1);
        }
        lua_pop(L, 1);
    }
    lua_pop(L, 2);
    return s;
}

// spawn(kind, x, y[, {field = value, ...}])
static int l_spawn(lua_State *L) {
    moycore_world_t *t = self_of(L);
    if (!lua_isnoneornil(L, 4)) {
        luaL_checktype(L, 4, LUA_TTABLE);
    }
    lua_settop(L, 4);
    moy_actor_t a = moy_world_spawn(t->w, text(L, 1), units(L, 2), units(L, 3));
    int s = born(L, t, a);
    lua_pushnil(L);
    while (lua_istable(L, 4) && lua_next(L, 4) != 0) {
        luaL_argcheck(L, lua_type(L, -2) == LUA_TSTRING, 4, "every field has a name");
        set(L, t, s, 5, 6);
        lua_pop(L, 1);
    }
    return push_actor(L, a);
}

static int l_remove(lua_State *L) {
    moy_world_remove(self_of(L)->w, arg_actor(L, 1));
    return 0;
}

static int l_reset(lua_State *L) {
    moy_world_reset(self_of(L)->w);
    return 0;
}

static int l_move(lua_State *L) {
    moy_world_move(self_of(L)->w, arg_actor(L, 1), units(L, 2), units(L, 3));
    return 0;
}

static int l_forward(lua_State *L) {
    moy_world_forward(self_of(L)->w, arg_actor(L, 1), units(L, 2));
    return 0;
}

static int l_turn(lua_State *L) {
    moy_world_turn(self_of(L)->w, arg_actor(L, 1), units(L, 2));
    return 0;
}

static int l_face(lua_State *L) {
    moy_world_face(self_of(L)->w, arg_actor(L, 1), arg_actor(L, 2));
    return 0;
}

// -- queries ------------------------------------------------------------------------

static int l_count(lua_State *L) {
    moycore_world_t *t = self_of(L);
    int n = moy_world_count(t->w, text(L, 1));
    if (n < 0) {
        return refuse(L, t);
    }
    lua_pushinteger(L, n);
    return 1;
}

static int l_touching(lua_State *L) {
    moycore_world_t *t = self_of(L);
    moy_actor_t a = arg_actor(L, 1), got = 0u;
    if (is_actor(L, 2)) {
        moy_actor_t b = arg_actor(L, 2);
        return push_actor(L, moy_world_overlap(t->w, a, b) ? b : 0u);
    }
    return moy_world_touching(t->w, a, text(L, 2), &got) != 0 ? refuse(L, t) : push_actor(L, got);
}

static int l_nearest(lua_State *L) {
    moycore_world_t *t = self_of(L);
    moy_actor_t got = 0u;
    return moy_world_nearest(t->w, arg_actor(L, 1), text(L, 2), units(L, 3), &got) != 0 ? refuse(L, t)
                                                                                       : push_actor(L, got);
}

static int l_cast(lua_State *L) {
    bool walled;
    moy_actor_t got = moy_world_cast(self_of(L)->w, units(L, 1), units(L, 2), units(L, 3), units(L, 4), &walled);
    return walled ? (lua_pushliteral(L, "wall"), 1) : push_actor(L, got);
}

// solid(x, y [, skip]): the solid actor at a point, "wall", or nil; `skip` an
// actor or a kind that does not count.
static int l_solid(lua_State *L) {
    moycore_world_t *t = self_of(L);
    bool one = is_actor(L, 3);
    moy_actor_t who;
    int got = moy_world_solid(t->w, units(L, 1), units(L, 2), one ? arg_actor(L, 3) : 0u,
                              one || lua_isnoneornil(L, 3) ? NULL : text(L, 3), &who);
    if (got < 0) {
        return refuse(L, t);
    }
    return got > 0 && who == 0u ? (lua_pushliteral(L, "wall"), 1) : push_actor(L, who);
}

// top(x, y): the y of the top edge of what is solid there, or nil.
static int l_top(lua_State *L) {
    int32_t top;
    if (!moy_world_roof(self_of(L)->w, units(L, 1), units(L, 2), &top)) {
        lua_pushnil(L);
    } else {
        lua_pushnumber(L, (lua_Number)top / MOY_WORLD_ONE);
    }
    return 1;
}

static int l_on_floor(lua_State *L) {
    lua_pushboolean(L, moy_world_on_floor(self_of(L)->w, arg_actor(L, 1)));
    return 1;
}

// A loop's state: one of `loops`, given back when the `for` ends however it
// ends (the actors' __close), or garbage past those.
static loop_t *kept(moycore_world_t *t, const void *p) {
    for (int i = 0; i < LOOPS; i++) {
        if (p == &t->loops[i]) {
            return &t->loops[i];
        }
    }
    return NULL;
}

static int l_next(lua_State *L) {
    moycore_world_t *t = self_of(L);
    loop_t *o = lua_islightuserdata(L, 1) ? kept(t, lua_touserdata(L, 1)) : luaL_testudata(L, 1, "moy.loop");
    return push_actor(L, o != NULL && o->used ? moy_world_walk_next(t->w, &o->k) : 0u);
}

static int l_close(lua_State *L) {
    loop_t *o = kept(self_of(L), lua_touserdata(L, 1));
    if (o != NULL) {
        o->used = false;
    }
    return 0;
}

static int loop(lua_State *L, moycore_world_t *t, const moy_walk_t *k) {
    lua_pushvalue(L, lua_upvalueindex(2));      // l_next
    for (int i = 0; i < LOOPS; i++) {
        loop_t *o = &t->loops[i];
        if (!o->used) {
            *o = (loop_t){ *k, true };
            lua_pushlightuserdata(L, o);
            lua_pushnil(L);
            lua_pushlightuserdata(L, o);
            return 4;
        }
    }
    *(loop_t *)lua_newuserdatauv(L, sizeof(loop_t), 0) = (loop_t){ *k, true };
    luaL_setmetatable(L, "moy.loop");
    return 2;
}

static int l_each(lua_State *L) {
    moycore_world_t *t = self_of(L);
    moy_walk_t k;
    return moy_world_walk(t->w, &k, text(L, 1)) != 0 ? refuse(L, t) : loop(L, t, &k);
}

static int l_within(lua_State *L) {
    moycore_world_t *t = self_of(L);
    moy_walk_t k;
    return moy_world_walk_within(t->w, &k, arg_actor(L, 1), units(L, 2), text(L, 3)) != 0 ? refuse(L, t)
                                                                                         : loop(L, t, &k);
}

// -- events ---------------------------------------------------------------------------

static bool is_stage(lua_State *L, moycore_world_t *t, int i) {
    table(L, t, R_STAGE);
    bool same = lua_rawequal(L, -1, i);
    lua_pop(L, 1);
    return same;
}

// on(who, event[, filter], function)
static int l_on(lua_State *L) {
    moycore_world_t *t = self_of(L);
    int fn = lua_isfunction(L, 3) ? 3 : 4;
    const char *event = text(L, 2), *filter = fn == 3 || lua_isnoneornil(L, 3) ? NULL : text(L, 3);
    luaL_checktype(L, fn, LUA_TFUNCTION);
    int h = moy_world_on(t->w, is_stage(L, t, 1) ? NULL : text(L, 1), event, filter);
    if (h < 0) {
        return refuse(L, t);
    }
    if (strcmp(event, "press") == 0) {
        t->presses |= 1u << moy_world_button(filter);
    }
    table(L, t, R_FNS);
    lua_pushvalue(L, fn);
    lua_rawseti(L, -2, h + 1);
    return 0;
}

static int timer(lua_State *L, bool every) {
    moycore_world_t *t = self_of(L);
    bool stage = is_stage(L, t, 1);
    luaL_checktype(L, 2, LUA_TNUMBER);
    if (moy_world_timer(t->w, stage ? 0u : arg_actor(L, 1), stage, (float)lua_tonumber(L, 2), text(L, 3), every) != 0) {
        return refuse(L, t);
    }
    return 0;
}

static int l_send(lua_State *L) {
    moycore_world_t *t = self_of(L);
    return moy_world_send(t->w, text(L, 1)) != 0 ? refuse(L, t) : 0;
}

static int l_later(lua_State *L) { return timer(L, false); }
static int l_every(lua_State *L) { return timer(L, true); }

static int l_pause(lua_State *L) {
    moy_world_pause(self_of(L)->w, lua_isnone(L, 1) || lua_toboolean(L, 1));
    return 0;
}

static int l_step(lua_State *L) {
    moy_world_step_once(self_of(L)->w);
    return 0;
}

// -- scenes and the draw -----------------------------------------------------------------

static int32_t whole(lua_State *L, int row, const char *key) {
    lua_getfield(L, row, key);
    lua_Number v = lua_type(L, -1) == LUA_TNUMBER ? lua_tonumber(L, -1) : 0;
    lua_pop(L, 1);
    return v > -32768 && v < 32768 ? (int32_t)v : 0;
}

// load_scene([name]): the world reset and the scene's rows spawned by kind;
// with no name the scene the run stands at, its first until it loads another.
static int l_load_scene(lua_State *L) {
    moycore_world_t *t = self_of(L);
    lua_settop(L, 1);
    if (lua_isnil(L, 1)) {
        table(L, t, R_ROWS);
        lua_call(L, 0, 1);
    } else {
        const char *name = text(L, 1);
        if (moycore_scene_rows(name, strlen(name), NULL, 0) < 0) {
            return luaL_error(L, "load_scene: no scene is named \"%s\"", name);
        }
        table(L, t, R_SCENE);
        lua_pushvalue(L, 1);
        lua_call(L, 1, 1);
    }
    int rows = lua_gettop(L), row = rows + 1;
    moy_world_reset(t->w);
    for (int i = 1; lua_rawgeti(L, rows, i) == LUA_TTABLE; i++) {
        lua_getfield(L, row, "tag");
        moy_actor_t a = moy_world_place(t->w, text(L, -1), whole(L, row, "x") * MOY_WORLD_ONE,
                                        whole(L, row, "y") * MOY_WORLD_ONE, whole(L, row, "tile"), whole(L, row, "flip"));
        int s = born(L, t, a), k = moy_world_slot_kind(t->w, s);
        lua_settop(L, row);
        lua_getfield(L, row, "flags");
        lua_pushnil(L);
        while (lua_istable(L, row + 1) && lua_next(L, row + 1) != 0) {
            int key = row + 2;
            if (lua_type(L, key) == LUA_TSTRING) {
                int f = moy_world_field(lua_tostring(L, key));
                if (f == MOY_WF_HIDDEN) {
                    moy_wval_t v = { .t = MOY_WV_BOOL, .i = lua_toboolean(L, key + 1) };
                    moy_world_set(t->w, s, f, &v);
                } else if (f == MOY_WF_SIZE || f == MOY_WF_ROT || f == MOY_WF_SAY || f == MOY_WF_GRAVITY) {
                    set(L, t, s, key, key + 1);
                } else if (f < 0) {
                    table(L, t, R_OWN);
                    bool own = lua_rawgeti(L, -1, k + 1) == LUA_TTABLE;
                    if (own) {
                        lua_pushvalue(L, key);
                        own = lua_rawget(L, -2) == LUA_TNUMBER;
                    }
                    lua_settop(L, key + 1);
                    if (own) {
                        set(L, t, s, key, key + 1);
                    }
                }
            }
            lua_settop(L, key);
        }
        lua_settop(L, rows);
    }
    return 0;
}

// What the core gives as no run of tiles: a turned picture or a speech.
static void look(moycore_world_t *t, moy_canvas *to, const moy_sheet *sheet, moy_world_draw_t *at) {
    moy_world_look_t k;
    int w, h, more;
    moy_world_look(t->w, at, &k);
    if (k.say != NULL) {
        size_t n = strlen(k.say);
        int wide = 4;
        for (const char *s = k.say; *s != 0; s++) {
            wide += ((uint8_t)*s & 0xc0u) == 0x80u ? 0 : 8;
        }
        moy_rect(to, k.x, k.y, wide, 10, 7);
        moy_rectb(to, k.x, k.y, wide, 10, 0);
        moy_print(to, (const uint8_t *)k.say, n, k.x + 2, k.y + 1, 0);
        return;
    }
    while ((more = moy_world_turned(&k, sheet->pix, t->turned, t->room, &w, &h)) > 0) {
        moy_kfree(t->turned);
        t->turned = moy_kalloc((size_t)more, MOY_LIFE_RUN, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE);
        t->room = t->turned != NULL ? more : 0;
        if (t->turned == NULL) {
            return;
        }
    }
    const moy_bitmap b = { t->turned, w, h };
    moy_bitmap_sspr(to, &b, 0, 0, w, h, k.x - w * k.scale / 2, k.y - h * k.scale / 2,
                    w * k.scale, h * k.scale, -1, 0);
}

void moycore_world_draw(moycore_world_t *t, moy_canvas *to) {
    const moy_sheet *sheet = moycore_run_cur->con.sheet;
    moy_world_draw_t at = { 0 };
    int n, scale;
    if (to == NULL) {
        return;
    }
    while (sheet != NULL && (n = moy_world_draw(t->w, &at, t->rows, ROWS, &scale)) != 0) {
        if (n < 0) {
            look(t, to, sheet, &at);
        }
        for (const int16_t *r = t->rows; n > 0; n--, r += 4) {
            moy_spr(to, sheet, r[0], r[1], r[2], -1, scale, r[3]);
        }
    }
    for (int s = 0; t->boxes && s < moy_world_top(t->w); s++) {
        int b[4];
        char label[40];
        if (moy_world_box(t->w, s, b, label, sizeof label)) {
            moy_rectb(to, b[0], b[1], b[2], b[3], 8);
            moy_print(to, (const uint8_t *)label, strlen(label), b[0], b[1] - 8, 8);
        }
    }
}

static int l_draw_scene(lua_State *L) {
    moycore_world_draw(self_of(L), moycore_run_cur->con.canvas);
    return 0;
}

static int l_log(lua_State *L) {
    self_of(L)->log = lua_isnone(L, 1) || lua_toboolean(L, 1);
    return 0;
}

static int l_boxes(lua_State *L) {
    self_of(L)->boxes = lua_isnone(L, 1) || lua_toboolean(L, 1);
    return 0;
}

// -- the tick ----------------------------------------------------------------------------

static void level(moycore_world_t *t) {
    const moy_console *con = &moycore_run_cur->con;
    if (con->map != NULL && con->flags != NULL) {
        moy_world_level(t->w, con->map->cells, con->map->w, con->map->h, con->flags);
    } else {
        moy_world_level(t->w, NULL, 0, 0, NULL);
    }
}

void moycore_world_begin(moycore_world_t *t, float dt) {
    moy_world_begin(t->w, dt < 0.025f ? 60 : 30);
    level(t);
}

int moycore_world_go(moycore_world_t *t) {
    const int32_t *snap = moycore_run_cur->snap;
    if (snap != NULL) {
        moy_world_press(t->w, 0, (uint32_t)snap[SNAP_BTNP_P0] & t->presses);
        moy_world_press(t->w, 1, (uint32_t)snap[SNAP_BTNP_P1] & t->presses);
    }
    return moy_world_step(t->w) < 0 ? -1 : 0;
}

// A line for the maker: out through the kernel's serial path where there is a
// kernel, since a run's task has no VM's stream.
#pragma weak moy_kernel_say
void moy_kernel_say(const char *line);

void moycore_world_say(const char *what) {
    char line[180];
    snprintf(line, sizeof line, "Moybyte world: %s", what);
    if (moy_kernel_say != NULL) {
        moy_kernel_say(line);
    } else {
        printf("%s\n", line);
    }
}

void moycore_world_told(moycore_world_t *t) {
    moy_world_stats_t st;
    moy_world_stats(t->w, &st);
    if (st.dropped != 0u && t->dropped == 0u) {
        t->dropped = st.dropped;
        char line[80];
        snprintf(line, sizeof line, "a tick had more events than \"events\" allows: %u dropped", (unsigned)st.dropped);
        moycore_world_say(line);
    }
}

static int l_tick(lua_State *L) {
    moycore_world_t *t = lua_touserdata(L, 1);
    moy_world_call_t *c = &t->call;
    if (moycore_world_go(t) < 0) {
        return refuse(L, t);
    }
    table(L, t, R_FNS);
    table(L, t, R_STAGE);
    while (moy_world_next(t->w, c)) {
        int takes = 1;
        lua_rawgeti(L, 2, c->handler + 1);
        if (t->log) {
            char line[150];
            lua_Debug ar;
            moy_world_line(t->w, c, line, 120);
            lua_pushvalue(L, -1);
            lua_getinfo(L, ">S", &ar);
            size_t n = strlen(line);
            snprintf(line + n, sizeof line - n, " -> line %d", ar.linedefined);
            moycore_world_say(line);
        }
        if (c->self == 0u) {
            lua_pushvalue(L, 3);
        } else {
            push_actor(L, c->self);
        }
        if (c->other != 0u) {
            takes += push_actor(L, c->other);
        } else if (c->event == MOY_WE_PRESS) {
            lua_pushinteger(L, c->player);
            takes++;
        } else if (c->side != NULL) {
            lua_pushstring(L, c->side);
            takes++;
        }
        lua_call(L, takes, 0);
    }
    moycore_world_told(t);
    return 0;
}

int moycore_world_step(moycore_world_t *t, char *err, size_t n) {
    lua_State *L = t->L;
    lua_pushcfunction(L, l_tick);
    lua_pushlightuserdata(L, t);
    if (lua_pcall(L, 1, 0, 0) == LUA_OK) {
        return 0;
    }
    if (err != NULL && n != 0) {
        snprintf(err, n, "%s", lua_tostring(L, -1) != NULL ? lua_tostring(L, -1) : "world: an error");
    }
    lua_pop(L, 1);
    return -1;
}

uint32_t moycore_world_digest(moycore_world_t *t) {
    lua_State *L = t->L;
    uint32_t h = moy_world_digest(t->w);
    if (L == NULL || !lua_checkstack(L, 8)) {
        return h;
    }
    int top = lua_gettop(L);
    table(L, t, R_OWN);
    table(L, t, R_COL);
    for (int s = 0; s < moy_world_top(t->w); s++) {
        if (moy_world_at(t->w, s) == 0u
            || lua_rawgeti(L, top + 1, moy_world_slot_kind(t->w, s) + 1) != LUA_TTABLE) {
            lua_settop(L, top + 2);
            continue;
        }
        lua_pushnil(L);
        while (lua_next(L, top + 3) != 0) {
            moy_wval_t v;
            lua_rawgeti(L, top + 2, (int)lua_tointeger(L, -1));
            lua_rawgeti(L, -1, s + 1);
            value(L, -1, &v);
            h += moy_world_mix(s, lua_tostring(L, top + 4), &v);
            lua_settop(L, top + 4);
        }
        lua_settop(L, top + 2);
    }
    lua_settop(L, top);
    return h;
}

// -- open and close ------------------------------------------------------------------------

static const luaL_Reg WORLD[] = {
    { "kind", l_kind }, { "count", l_count }, { "nearest", l_nearest }, { "cast", l_cast },
    { "solid", l_solid }, { "top", l_top },
    { "on_floor", l_on_floor }, { "turn", l_turn }, { "forward", l_forward }, { "face", l_face },
    { "later", l_later }, { "every", l_every }, { "pause", l_pause }, { "step", l_step },
    { "reset", l_reset }, { "log", l_log }, { "boxes", l_boxes }, { NULL, NULL },
};
static const luaL_Reg BARE[] = {
    { "on", l_on }, { "spawn", l_spawn }, { "send", l_send }, { "touching", l_touching }, { "move_actor", l_move },
    { "remove_actor", l_remove }, { "load_scene", l_load_scene }, { "draw_scene", l_draw_scene }, { NULL, NULL },
};
static const luaL_Reg ACTOR[] = {
    { "__index", l_index }, { "__newindex", l_newindex }, { "__tostring", l_tostring },
    { "__close", l_close }, { NULL, NULL },
};
static const char *const DROPS[] = { "actors", "move_actor_to", "add_actor" };

static int l_open(lua_State *L) {
    moycore_world_t *t = lua_touserdata(L, 1);
    lua_settop(L, 0);
    lua_createtable(L, R_ROWS, 0);
    for (int i = R_FNS; i <= R_COL; i++) {
        lua_newtable(L);
        if (i == R_STAGE) {
            lua_pushvalue(L, -1);
            lua_setglobal(L, "stage");
        }
        lua_rawseti(L, 1, i);
    }
    lua_getglobal(L, "load_scene");             // the classic one: the run's rows, parsed
    lua_rawseti(L, 1, R_SCENE);
    lua_getglobal(L, "scene");
    lua_rawseti(L, 1, R_ROWS);
    t->refs = luaL_ref(L, LUA_REGISTRYINDEX);
    luaL_newmetatable(L, "moy.loop");
    lua_pushboolean(L, 0);
    lua_setfield(L, -2, "__metatable");
    lua_settop(L, 0);

    lua_pushlightuserdata(L, t);                // the actors' metatable, the type's
    lua_newtable(L);
    lua_pushvalue(L, 1);
    luaL_setfuncs(L, ACTOR, 1);
    lua_pushboolean(L, 0);
    lua_setfield(L, -2, "__metatable");
    lua_setmetatable(L, 1);

    lua_newtable(L);
    lua_pushvalue(L, 1);
    luaL_setfuncs(L, WORLD, 1);
    static const luaL_Reg LOOP[] = { { "each", l_each }, { "within", l_within } };
    for (int i = 0; i < 2; i++) {
        lua_pushvalue(L, 1);
        lua_pushvalue(L, 1);
        lua_pushcclosure(L, l_next, 1);
        lua_pushcclosure(L, LOOP[i].func, 2);
        lua_setfield(L, 2, LOOP[i].name);
    }
    lua_setglobal(L, "world");
    lua_pushglobaltable(L);
    lua_pushvalue(L, 1);
    luaL_setfuncs(L, BARE, 1);
    for (size_t i = 0; i < sizeof DROPS / sizeof *DROPS; i++) {
        lua_pushnil(L);
        lua_setfield(L, 2, DROPS[i]);
    }
    return 0;
}

moycore_world_t *moycore_world_open(lua_State *L, const moy_world_cfg_t *cfg, char *err, size_t n) {
    size_t ids = L == NULL ? MOY_WORLD_HANDLERS * sizeof(int32_t) : 0;
    moycore_world_t *t = moy_kalloc(sizeof *t + ids, MOY_LIFE_RUN, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
    if (t != NULL) {
        t->w = moy_world_new(cfg);
        t->L = L;
    }
    if (t == NULL || t->w == NULL) {
        snprintf(err, n, "no memory for the world");
        moycore_world_close(t);
        return NULL;
    }
    if (L == NULL) {
        level(t);
        return t;
    }
    lua_pushcfunction(L, l_open);
    lua_pushlightuserdata(L, t);
    if (lua_pcall(L, 1, 0, 0) != LUA_OK) {
        snprintf(err, n, "%s", lua_tostring(L, -1) != NULL ? lua_tostring(L, -1) : "no world");
        lua_pop(L, 1);
        moycore_world_close(t);
        return NULL;
    }
    level(t);                                   // for the cart's body and _init
    return t;
}

void moycore_world_close(moycore_world_t *t) {
    if (t != NULL) {
        moy_world_free(t->w);
        moy_kfree(t->turned);
        moy_kfree(t);
    }
}

#endif // MOYCORE_WORLD
