/* A Lua cart's placed-actor scenes in C (native/moy_play/moy_play.h's
 * table: scene, load_scene).
 *
 * The cart's .moyscene texts are the run's, handed over before the load
 * (moycore_scenes_put, in the order runtime/toolkit/widgets.py's Scenes keeps, the
 * first the default active scene), so the Editor's unsaved placement reaches
 * the run as it reaches a Python cart. Two natives, which the handles
 * prelude (runtime/run/lua_ext.py's prelude_handles()) captures and clears:
 *
 *   __scene_names()     the scene names in order
 *   __scene_rows(name)  a scene's rows as fresh tables {tag, tile, x, y,
 *                       flip, flags}, parsed from its JSON as Scenes._parse
 *                       parses it; an unknown name or a text that is not a
 *                       JSON list is no rows
 *
 * Included by moycore_lua.c (the boards and the browser) and by
 * runtime/host/moyhost_lua.c (the host); each owns one moycore_scenes_t and its
 * allocator.
 */
#ifndef MOYCORE_SCENE_H
#define MOYCORE_SCENE_H

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "lua.h"
#include "lauxlib.h"

#include "moy_json.h"

#define MOYCORE_SCENES 32

typedef struct {
    int n;
    char *name[MOYCORE_SCENES];      /* NUL-terminated */
    char *text[MOYCORE_SCENES];      /* the .moyscene, len[i] bytes */
    size_t len[MOYCORE_SCENES];
    int active;                      /* a compiled cart's active scene (moycore_lua.h) */
} moycore_scenes_t;

typedef void *(*moycore_scene_alloc_fn)(size_t n);
typedef void (*moycore_scene_free_fn)(void *p);

/* Scene `name`'s text, replacing one already put by that name. 0, or -1 when
 * the table is full or the allocation fails. */
static inline int moycore_scenes_put(moycore_scenes_t *s, const char *name,
                                     const char *text, size_t n,
                                     moycore_scene_alloc_fn alloc,
                                     moycore_scene_free_fn fr)
{
    size_t nn = strlen(name);
    int i;
    char *t = (char *)alloc(n ? n : 1);
    if (!t) return -1;
    memcpy(t, text, n);
    for (i = 0; i < s->n; i++) {
        if (strcmp(s->name[i], name) == 0) {
            fr(s->text[i]);
            s->text[i] = t;
            s->len[i] = n;
            return 0;
        }
    }
    if (s->n >= MOYCORE_SCENES) {
        fr(t);
        return -1;
    }
    s->name[s->n] = (char *)alloc(nn + 1);
    if (!s->name[s->n]) {
        fr(t);
        return -1;
    }
    memcpy(s->name[s->n], name, nn + 1);
    s->text[s->n] = t;
    s->len[s->n] = n;
    s->n++;
    return 0;
}

static inline void moycore_scenes_release(moycore_scenes_t *s, moycore_scene_free_fn fr)
{
    for (int i = 0; i < s->n; i++) {
        fr(s->name[i]);
        fr(s->text[i]);
    }
    memset(s, 0, sizeof(*s));
}

/* -- the parse: Scenes._parse and Actor's constructor ----------------------- */

/* A decoded JSON string onto the Lua stack. */
static inline void mcs_push_jstr(lua_State *L, const char *v, const char *ve)
{
    luaL_Buffer b;
    size_t cap = moy_json_strlen(v, ve);
    char *out = luaL_buffinitsize(L, &b, cap ? cap : 1);
    luaL_pushresultsize(&b, moy_json_str(v, ve, out));
}

/* int() of a field, as Actor's constructor applies it; 0 where int() raises. */
static inline lua_Integer mcs_int(const char *v, const char *ve)
{
    int64_t i = 0;
    int got = moy_json_int(v, ve, &i);
    if (got == 2) return (lua_Integer)((*v == '-') ? INT32_MIN : INT32_MAX);
    if (got != 1) return 0;
    if (i > INT32_MAX) i = INT32_MAX;
    if (i < INT32_MIN) i = INT32_MIN;
    return (lua_Integer)i;
}

static inline lua_Integer mcs_int_field(const char *o, const char *oe, const char *key)
{
    const char *v, *ve;
    if (!moy_json_get(o, oe, key, &v, &ve)) return 0;
    return mcs_int(v, ve);
}

/* A JSON number as a Lua number: an int that fits stays an integer. */
static inline void mcs_push_num(lua_State *L, const char *v, const char *ve, int kind)
{
    char tmp[64];
    size_t n = (size_t)(ve - v);
    if (kind == MOY_JSON_INT) {
        int64_t i;
        if (moy_json_int(v, ve, &i) == 1 && i >= INT32_MIN && i <= INT32_MAX) {
            lua_pushinteger(L, (lua_Integer)i);
            return;
        }
    }
    if (n >= sizeof(tmp)) n = sizeof(tmp) - 1;
    memcpy(tmp, v, n);
    tmp[n] = 0;
    lua_pushnumber(L, (lua_Number)strtod(tmp, NULL));
}

/* str() of the tag: a string as it stands, true/false/null as Python spells
 * them, anything else as its JSON text. */
static inline void mcs_push_tag(lua_State *L, const char *o, const char *oe)
{
    const char *v, *ve;
    if (!moy_json_get(o, oe, "tag", &v, &ve)) {
        lua_pushliteral(L, "");
        return;
    }
    switch (moy_json_kind(v, ve)) {
    case MOY_JSON_STR: mcs_push_jstr(L, v, ve); return;
    case MOY_JSON_TRUE: lua_pushliteral(L, "True"); return;
    case MOY_JSON_FALSE: lua_pushliteral(L, "False"); return;
    case MOY_JSON_NULL: lua_pushliteral(L, "None"); return;
    default: lua_pushlstring(L, v, (size_t)(ve - v)); return;
    }
}

/* A row's flags: the scalar members of its "flags" object (a flag Lua has no
 * shape for -- null, a list, an object -- is left out). */
static inline void mcs_push_flags(lua_State *L, const char *o, const char *oe)
{
    const char *v, *ve, *k, *ke, *m, *me;
    moy_json_iter_t it;
    lua_newtable(L);
    if (!moy_json_get(o, oe, "flags", &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_OBJ)
        return;
    moy_json_iter(&it, v, ve);
    while (moy_json_next(&it, &k, &ke, &m, &me)) {
        int kind = moy_json_kind(m, me);
        switch (kind) {
        case MOY_JSON_TRUE: case MOY_JSON_FALSE:
            mcs_push_jstr(L, k, ke);
            lua_pushboolean(L, kind == MOY_JSON_TRUE);
            break;
        case MOY_JSON_INT: case MOY_JSON_FLOAT:
            mcs_push_jstr(L, k, ke);
            mcs_push_num(L, m, me, kind);
            break;
        case MOY_JSON_STR:
            mcs_push_jstr(L, k, ke);
            mcs_push_jstr(L, m, me);
            break;
        default:
            continue;
        }
        lua_rawset(L, -3);
    }
}

static inline moycore_scenes_t *mcs_self(lua_State *L)
{
    return (moycore_scenes_t *)lua_touserdata(L, lua_upvalueindex(1));
}

static int mcs_names(lua_State *L)
{
    moycore_scenes_t *s = mcs_self(L);
    int n = s ? s->n : 0;
    lua_createtable(L, n, 0);
    for (int i = 0; i < n; i++) {
        lua_pushstring(L, s->name[i]);
        lua_rawseti(L, -2, i + 1);
    }
    return 1;
}

static int mcs_rows(lua_State *L)
{
    moycore_scenes_t *s = mcs_self(L);
    const char *name = lua_type(L, 1) == LUA_TSTRING ? lua_tostring(L, 1) : NULL;
    const char *t = NULL, *end, *v, *ve, *k, *ke, *e, *ee;
    moy_json_iter_t it;
    lua_Integer n = 0;
    lua_newtable(L);
    for (int i = 0; s && name && i < s->n; i++) {
        if (strcmp(s->name[i], name) == 0) {
            t = s->text[i];
            end = t + s->len[i];
            break;
        }
    }
    if (!t) return 1;
    v = moy_json_ws(t, end);
    ve = moy_json_value(v, end, 0);
    if (!ve || moy_json_ws(ve, end) != end || moy_json_kind(v, ve) != MOY_JSON_ARR)
        return 1;
    moy_json_iter(&it, v, ve);
    while (moy_json_next(&it, &k, &ke, &e, &ee)) {
        if (moy_json_kind(e, ee) != MOY_JSON_OBJ) continue;
        lua_createtable(L, 0, 6);
        mcs_push_tag(L, e, ee);
        lua_setfield(L, -2, "tag");
        lua_pushinteger(L, mcs_int_field(e, ee, "tile"));
        lua_setfield(L, -2, "tile");
        lua_pushinteger(L, mcs_int_field(e, ee, "x"));
        lua_setfield(L, -2, "x");
        lua_pushinteger(L, mcs_int_field(e, ee, "y"));
        lua_setfield(L, -2, "y");
        lua_pushinteger(L, mcs_int_field(e, ee, "flip"));
        lua_setfield(L, -2, "flip");
        mcs_push_flags(L, e, ee);
        lua_setfield(L, -2, "flags");
        lua_rawseti(L, -2, ++n);
    }
    return 1;
}

/* The two natives, over `s` (which outlives the Lua state; NULL: no scenes). */
static inline void moycore_scene_open(lua_State *L, moycore_scenes_t *s)
{
    lua_pushlightuserdata(L, s);
    lua_pushcclosure(L, mcs_names, 1);
    lua_setglobal(L, "__scene_names");
    lua_pushlightuserdata(L, s);
    lua_pushcclosure(L, mcs_rows, 1);
    lua_setglobal(L, "__scene_rows");
}

#endif
