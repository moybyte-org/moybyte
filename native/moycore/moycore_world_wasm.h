// A compiled cart's 2D event world: the imports of the module "moybyte.world"
// and the tick around its _update. The world is the one a Lua run has
// (moycore_world.h), opened before the module is and kept by the run's row;
// what a cart calls is docs/moy_cart_api.md, "A compiled cart's event world",
// and sdk/include/moybyte/cart.h declares it for C.
//
//   world_kind(name, name_n, props, props_n)      a kind made, its props a JSON
//                                                 object, Python's by name;
//                                                 a list is "groups" alone
//   world_on(id, who, who_n, event, event_n,      the cart's `world_event` hears
//            filter, filter_n)                    `event` of `who` (a kind or a
//                                                 group, empty: the stage) as `id`
//   world_spawn(kind, kind_n, x, y) -> i32        the actor made
//   world_remove(a), world_reset()
//   world_load_scene(name, name_n, out, cap)      the world emptied and the
//                                       -> i32    scene's rows made actors (name_n
//                                                 0: the scene the run stands at),
//                                                 written at `out` in row order,
//                                                 as many as fit; how many
//   world_get(a, field) -> f32                    a field by number (MOY_WF_*), a
//   world_set(a, field, v)                        truth value 0 or 1
//   world_get_text(a, field, dst, cap) -> i32     rot, say or tag: its length
//   world_set_text(a, field, text, text_n)        rot or say
//   world_slot(a) -> i32                          its place in the world, below
//                                                 the "actors" cap: the index of
//                                                 the cart's own fields of it
//   world_move(a, dx, dy), world_forward(a, n), world_turn(a, by),
//   world_face(a, to), world_on_floor(a) -> i32
//   world_count(kind, kind_n) -> i32
//   world_each(kind, kind_n, out, cap) -> i32     the actors of a kind, or those
//   world_within(a, r, kind, kind_n, out, cap)    within r pixels of a, in slot
//                                       -> i32    order at `out`, as many as fit;
//                                                 how many there are
//   world_touching(a, kind, kind_n) -> i32        the one a touches, or 0
//   world_overlap(a, b) -> i32                    whether they touch
//   world_nearest(a, kind, kind_n, r) -> i32
//   world_cast(x, y, dx, dy) -> i32               the actor met, MW_WALL or 0
//   world_solid(x, y, skip, but, but_n) -> i32    what is solid at a point, the
//                                                 same; the actor `skip` and the
//                                                 kind `but` do not count
//   world_top(x, y) -> f32                        the top edge of it, NaN for none
//   world_later(a, secs, name, name_n)            a timer of a, or of MW_STAGE
//   world_every(a, secs, name, name_n)
//   world_send(name, name_n), world_pause(on), world_step()
//   world_draw(), world_boxes(on), world_log(on)
//   world_digest() -> i32                         the world check's word, the
//                                                 cart's own fields not in it
//
// An actor is an i32, never 0 (none), MW_STAGE or MW_WALL; a number is in
// pixels, pixels a second, degrees or seconds. An i32 array crosses as its
// pointer and its bytes. What Python and Lua refuse with an error is a trap here,
// in the same words.
//
// The tick calls the module's export `world_event(id, self, with)` for each
// event it hears, in the order the scripts' handlers have: `self` the actor or
// MW_STAGE, `with` the other actor of a touch or an untouch, the player of a
// press, the side of a bump (MW_LEFT..MW_DOWN), else 0.
//
// Included by moycore_wasm_ext.h, whose mx_bound says which cart is calling.

#ifndef MOYCORE_WORLD_WASM_H
#define MOYCORE_WORLD_WASM_H

#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "moy_json.h"
#include "moycore_world.h"

enum { MW_STAGE = 1, MW_WALL = 3 };
enum { MW_LEFT = 1, MW_RIGHT, MW_UP, MW_DOWN };

// How a line is printed: on the VM's task, where the engine is on its own.
#ifndef MX_ON_VM
#define MX_ON_VM(fn, arg) (fn)(arg)
#endif

typedef struct {
    moycore_world_t *t;
    moy_wasm *b;
} mw_t;

static void mw_trap(moy_wasm *b, const char *why)
{
#ifdef MOY_WASM_JS
    if (!b->trap) b->trap = why;
#else
    wasm_runtime_set_exception(b->inst, why);
#endif
}

// The world a call is for, or false with the cart trapped.
static bool mw_of(void *e, mw_t *o)
{
    o->b = mx_bound(e);
    o->t = o->b != NULL ? moycore_RUN.world : NULL;
    if (o->b != NULL && o->t == NULL) mw_trap(o->b, "this run has no event world");
    return o->t != NULL;
}

static int32_t mw_refuse(const mw_t *o)
{
    mw_trap(o->b, moy_world_error(o->t->w));
    return 0;
}

static moy_actor_t mw_actor(int32_t a)
{
    return (uint32_t)a < 1u << MOY_WORLD_ID_BITS ? (moy_actor_t)a : 0u;
}

// A name as the core takes one: a longer one than it holds stays too long.
typedef struct { char s[64]; } mw_name_t;

static const char *mw_name(mw_name_t *b, const uint8_t *p, uint32_t n)
{
    if (n >= sizeof b->s) n = sizeof b->s - 1u;
    memcpy(b->s, p, n);
    b->s[n] = 0;
    return b->s;
}

static bool mw_units(const mw_t *o, float v, int32_t *u)
{
    const moy_wval_t n = { .t = MOY_WV_NUM, .f = v };
    if (moy_world_units(&n, u)) return true;
    mw_trap(o->b, "world: a number is not a number");
    return false;
}

// -- values in JSON text --------------------------------------------------------

static void mw_value(const char *v, const char *ve, mw_name_t *buf, moy_wval_t *o)
{
    int64_t i;
    memset(o, 0, sizeof *o);
    switch (moy_json_kind(v, ve)) {
    case MOY_JSON_TRUE: o->t = MOY_WV_BOOL; o->i = 1; return;
    case MOY_JSON_FALSE: o->t = MOY_WV_BOOL; return;
    case MOY_JSON_NULL: o->t = MOY_WV_NONE; return;
    case MOY_JSON_STR:
        buf->s[moy_json_strcut(v, ve, buf->s, sizeof buf->s - 1u)] = 0;
        o->t = MOY_WV_TEXT;
        o->s = buf->s;
        return;
    case MOY_JSON_INT:
        if (moy_json_int(v, ve, &i) == 1 && i > -(1 << 30) && i < 1 << 30) {
            o->t = MOY_WV_INT;
            o->i = (int32_t)i;
            return;
        }
        // fall through
    case MOY_JSON_FLOAT:
        o->t = MOY_WV_NUM;
        o->f = strtof(mw_name(buf, (const uint8_t *)v, (uint32_t)(ve - v)), NULL);
        return;
    default: o->t = MOY_WV_OTHER; return;
    }
}

typedef struct {
    moy_world_t *w;
    int kind;
} mw_props_t;

enum { MW_REFUSED = 2 };        // mw_prop's end of the walk, not MOY_JSON_BAD

static int mw_prop(void *ctx, const char *k, const char *ke, const char *v, const char *ve)
{
    mw_props_t *c = ctx;
    mw_name_t kb, vb;
    moy_wval_t val;
    kb.s[moy_json_strcut(k, ke, kb.s, sizeof kb.s - 1u)] = 0;
    if (strcmp(kb.s, "groups") == 0 && moy_json_kind(v, ve) == MOY_JSON_ARR) {
        moy_json_iter_t it;
        const char *ik, *ike, *e, *ee;
        moy_json_iter(&it, v, ve);
        while (moy_json_next(&it, &ik, &ike, &e, &ee)) {
            mw_value(e, ee, &vb, &val);
            if (moy_world_kind_set(c->w, c->kind, kb.s, &val) < 0) return MW_REFUSED;
        }
        return 0;
    }
    mw_value(v, ve, &vb, &val);
    int got = moy_world_kind_set(c->w, c->kind, kb.s, &val);
    if (got == 0) got = moy_world_kind_none(c->w, c->kind, kb.s);
    return got < 0 ? MW_REFUSED : 0;
}

static void mw_kind(void *e, const uint8_t *name, uint32_t nn, const uint8_t *props, uint32_t pn)
{
    mw_t o;
    mw_name_t nb;
    if (!mw_of(e, &o)) return;
    mw_props_t c = { o.t->w, moy_world_kind(o.t->w, mw_name(&nb, name, nn)) };
    int got = c.kind < 0 ? MW_REFUSED : pn != 0u ? moy_json_object((const char *)props, pn, mw_prop, &c) : 0;
    if (got == MOY_JSON_BAD) mw_trap(o.b, "world_kind: its props are not a JSON object");
    else if (got != 0 || moy_world_kind_done(o.t->w, c.kind) != 0) mw_refuse(&o);
}

// -- actors ---------------------------------------------------------------------

static int32_t mw_spawn(void *e, const uint8_t *kind, uint32_t kn, float x, float y)
{
    mw_t o;
    mw_name_t nb;
    int32_t ux, uy;
    if (!mw_of(e, &o) || !mw_units(&o, x, &ux) || !mw_units(&o, y, &uy)) return 0;
    moy_actor_t a = moy_world_spawn(o.t->w, mw_name(&nb, kind, kn), ux, uy);
    return a != 0u ? (int32_t)a : mw_refuse(&o);
}

static void mw_remove(void *e, int32_t a)
{
    mw_t o;
    if (mw_of(e, &o)) moy_world_remove(o.t->w, mw_actor(a));
}

static void mw_reset(void *e)
{
    mw_t o;
    if (mw_of(e, &o)) moy_world_reset(o.t->w);
}

typedef struct {
    moy_world_t *w;
    uint8_t *out;
    uint32_t room;              // the actors `out` has room for
    bool bad;
} mw_scene_t;

static int mw_row(void *ctx, int32_t k, const char *r, const char *re)
{
    mw_scene_t *c = ctx;
    uint8_t rec[MOYCORE_ACTOR];
    int32_t n[4];                       // tile, x, y, flip: little-endian, as this machine is
    const char *v, *ve, *key, *key_e;
    mw_name_t tag, buf;
    moy_wval_t val;
    moycore_scene_record(r, re, rec);
    memcpy(n, rec, sizeof n);
    memcpy(tag.s, rec + sizeof n, MOYCORE_ACTOR_TAG);
    if (moy_json_get(r, re, "tag", &v, &ve) && moy_json_kind(v, ve) == MOY_JSON_STR)
        tag.s[moy_json_strcut(v, ve, tag.s, sizeof tag.s - 1u)] = 0;
    for (int i = 0; i < 4; i++)
        if (n[i] <= -32768 || n[i] >= 32768) n[i] = 0;
    moy_actor_t a = moy_world_place(c->w, tag.s, n[1] * MOY_WORLD_ONE, n[2] * MOY_WORLD_ONE, n[0], n[3]);
    if (a == 0u) {
        c->bad = true;
        return 1;
    }
    if ((uint32_t)k < c->room) memcpy(c->out + 4 * k, &a, 4);
    if (!moy_json_get(r, re, "flags", &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_OBJ) return 0;
    moy_json_iter_t it;
    moy_json_iter(&it, v, ve);
    while (moy_json_next(&it, &key, &key_e, &v, &ve)) {
        buf.s[moy_json_strcut(key, key_e, buf.s, sizeof buf.s - 1u)] = 0;
        int f = moy_world_field(buf.s);
        mw_value(v, ve, &buf, &val);
        if (f == MOY_WF_HIDDEN) val = (moy_wval_t){ .t = MOY_WV_BOOL, .i = moy_json_truthy(v, ve) };
        else if ((f != MOY_WF_SIZE && f != MOY_WF_ROT && f != MOY_WF_SAY && f != MOY_WF_GRAVITY)
                 || val.t == MOY_WV_NONE || val.t == MOY_WV_OTHER) continue;
        if (moy_world_set(c->w, moy_world_slot(c->w, a), f, &val) != 0) {
            c->bad = true;
            return 1;
        }
    }
    return 0;
}

static int32_t mw_load_scene(void *e, const uint8_t *name, uint32_t n, uint8_t *out, uint32_t cap)
{
    mw_t o;
    if (!mw_of(e, &o)) return 0;
    if (n != 0u && moycore_scene_load((const char *)name, n) < 0) {
        mw_trap(o.b, "world_load_scene: no scene has that name");
        return 0;
    }
    mw_scene_t c = { o.t->w, out, cap / 4u, false };
    moy_world_reset(o.t->w);
    int32_t rows = moycore_scene_each(NULL, 0, mw_row, &c);
    return c.bad ? mw_refuse(&o) : rows > 0 ? rows : 0;
}

// -- fields ---------------------------------------------------------------------

// The slot of an actor for a read: a live one's, or one's removed in this tick.
static int mw_read(const mw_t *o, int32_t a)
{
    int s = moy_world_ghost(o->t->w, mw_actor(a));
    if (s < 0) mw_trap(o->b, "world_get: this actor was removed");
    return s;
}

static float mw_get(void *e, int32_t a, int32_t field)
{
    mw_t o;
    moy_wval_t v;
    if (!mw_of(e, &o)) return 0.0f;
    if (field == MOY_WF_LIVE) return moy_world_slot(o.t->w, mw_actor(a)) >= 0 ? 1.0f : 0.0f;
    int s = mw_read(&o, a);
    if (s < 0) return 0.0f;
    moy_world_get(o.t->w, s, field, &v);
    if (v.t == MOY_WV_NUM) return v.f;
    if (v.t == MOY_WV_INT || v.t == MOY_WV_BOOL) return (float)v.i;
    mw_trap(o.b, "world_get: that is no field with a number");
    return 0.0f;
}

static void mw_put(const mw_t *o, int32_t a, int32_t field, const moy_wval_t *v)
{
    int s = moy_world_slot(o->t->w, mw_actor(a));
    if (field < 0 || field >= MOY_WF_COUNT) mw_trap(o->b, "world_set: no field has that number");
    else if (s >= 0 && moy_world_set(o->t->w, s, field, v) != 0) mw_refuse(o);
}

static void mw_set(void *e, int32_t a, int32_t field, float to)
{
    mw_t o;
    const moy_wval_t n = { .t = MOY_WV_NUM, .f = to }, b = { .t = MOY_WV_BOOL, .i = to != 0.0f };
    if (mw_of(e, &o)) mw_put(&o, a, field, field == MOY_WF_HIDDEN ? &b : &n);
}

static int32_t mw_get_text(void *e, int32_t a, int32_t field, uint8_t *dst, uint32_t cap)
{
    mw_t o;
    moy_wval_t v;
    int s = mw_of(e, &o) ? mw_read(&o, a) : -1;
    if (s < 0) return 0;
    if (field != MOY_WF_ROT && field != MOY_WF_SAY && field != MOY_WF_TAG) {
        mw_trap(o.b, "world_get_text: that is no field with a text");
        return 0;
    }
    moy_world_get(o.t->w, s, field, &v);
    size_t n = v.t == MOY_WV_TEXT ? strlen(v.s) : 0u;
    if (n != 0u) memcpy(dst, v.s, n < cap ? n : cap);
    return (int32_t)n;
}

static void mw_set_text(void *e, int32_t a, int32_t field, const uint8_t *text, uint32_t n)
{
    mw_t o;
    mw_name_t b;
    if (!mw_of(e, &o)) return;
    const moy_wval_t v = { .t = MOY_WV_TEXT, .s = mw_name(&b, text, n) };
    mw_put(&o, a, field, &v);
}

static int32_t mw_slot(void *e, int32_t a)
{
    mw_t o;
    return mw_of(e, &o) ? moy_world_slot_of(o.t->w, mw_actor(a)) : 0;
}

// -- motion ---------------------------------------------------------------------

static void mw_move(void *e, int32_t a, float dx, float dy)
{
    mw_t o;
    int32_t x, y;
    if (mw_of(e, &o) && mw_units(&o, dx, &x) && mw_units(&o, dy, &y)) moy_world_move(o.t->w, mw_actor(a), x, y);
}

static void mw_forward(void *e, int32_t a, float n)
{
    mw_t o;
    int32_t u;
    if (mw_of(e, &o) && mw_units(&o, n, &u)) moy_world_forward(o.t->w, mw_actor(a), u);
}

static void mw_turn(void *e, int32_t a, float by)
{
    mw_t o;
    int32_t u;
    if (mw_of(e, &o) && mw_units(&o, by, &u)) moy_world_turn(o.t->w, mw_actor(a), u);
}

static void mw_face(void *e, int32_t a, int32_t to)
{
    mw_t o;
    if (mw_of(e, &o)) moy_world_face(o.t->w, mw_actor(a), mw_actor(to));
}

static int32_t mw_on_floor(void *e, int32_t a)
{
    mw_t o;
    return mw_of(e, &o) && moy_world_on_floor(o.t->w, mw_actor(a));
}

// -- queries --------------------------------------------------------------------

static int32_t mw_count(void *e, const uint8_t *kind, uint32_t kn)
{
    mw_t o;
    mw_name_t b;
    if (!mw_of(e, &o)) return 0;
    int n = moy_world_count(o.t->w, mw_name(&b, kind, kn));
    return n >= 0 ? n : mw_refuse(&o);
}

static int32_t mw_walk(const mw_t *o, moy_walk_t *k, uint8_t *out, uint32_t cap)
{
    int32_t n = 0;
    for (moy_actor_t a; (a = moy_world_walk_next(o->t->w, k)) != 0u; n++)
        if ((uint32_t)n < cap / 4u) memcpy(out + 4 * n, &a, 4);
    return n;
}

static int32_t mw_each(void *e, const uint8_t *kind, uint32_t kn, uint8_t *out, uint32_t cap)
{
    mw_t o;
    mw_name_t b;
    moy_walk_t k;
    if (!mw_of(e, &o)) return 0;
    return moy_world_walk(o.t->w, &k, mw_name(&b, kind, kn)) != 0 ? mw_refuse(&o) : mw_walk(&o, &k, out, cap);
}

static int32_t mw_within(void *e, int32_t a, float r, const uint8_t *kind, uint32_t kn, uint8_t *out, uint32_t cap)
{
    mw_t o;
    mw_name_t b;
    moy_walk_t k;
    int32_t u;
    if (!mw_of(e, &o) || !mw_units(&o, r, &u)) return 0;
    return moy_world_walk_within(o.t->w, &k, mw_actor(a), u, mw_name(&b, kind, kn)) != 0 ? mw_refuse(&o)
                                                                                      : mw_walk(&o, &k, out, cap);
}

static int32_t mw_touching(void *e, int32_t a, const uint8_t *kind, uint32_t kn)
{
    mw_t o;
    mw_name_t b;
    moy_actor_t got = 0u;
    if (!mw_of(e, &o)) return 0;
    return moy_world_touching(o.t->w, mw_actor(a), mw_name(&b, kind, kn), &got) != 0 ? mw_refuse(&o) : (int32_t)got;
}

static int32_t mw_overlap(void *e, int32_t a, int32_t b)
{
    mw_t o;
    return mw_of(e, &o) && moy_world_overlap(o.t->w, mw_actor(a), mw_actor(b));
}

static int32_t mw_nearest(void *e, int32_t a, const uint8_t *kind, uint32_t kn, float r)
{
    mw_t o;
    mw_name_t b;
    int32_t u;
    moy_actor_t got = 0u;
    if (!mw_of(e, &o) || !mw_units(&o, r, &u)) return 0;
    return moy_world_nearest(o.t->w, mw_actor(a), mw_name(&b, kind, kn), u, &got) != 0 ? mw_refuse(&o) : (int32_t)got;
}

static int32_t mw_cast(void *e, float x, float y, float dx, float dy)
{
    mw_t o;
    int32_t ux, uy, udx, udy;
    bool walled;
    if (!mw_of(e, &o) || !mw_units(&o, x, &ux) || !mw_units(&o, y, &uy) || !mw_units(&o, dx, &udx)
        || !mw_units(&o, dy, &udy)) return 0;
    moy_actor_t got = moy_world_cast(o.t->w, ux, uy, udx, udy, &walled);
    return walled ? MW_WALL : (int32_t)got;
}

static int32_t mw_solid(void *e, float x, float y, int32_t skip, const uint8_t *but, uint32_t bn)
{
    mw_t o;
    mw_name_t b;
    int32_t ux, uy;
    moy_actor_t who;
    if (!mw_of(e, &o) || !mw_units(&o, x, &ux) || !mw_units(&o, y, &uy)) return 0;
    int got = moy_world_solid(o.t->w, ux, uy, mw_actor(skip), bn != 0u ? mw_name(&b, but, bn) : NULL, &who);
    return got < 0 ? mw_refuse(&o) : got > 0 && who == 0u ? MW_WALL : (int32_t)who;
}

static float mw_top(void *e, float x, float y)
{
    mw_t o;
    int32_t ux, uy, top;
    if (!mw_of(e, &o) || !mw_units(&o, x, &ux) || !mw_units(&o, y, &uy) || !moy_world_roof(o.t->w, ux, uy, &top))
        return NAN;
    return (float)top / (float)MOY_WORLD_ONE;
}

// -- events ---------------------------------------------------------------------

static void mw_on(void *e, int32_t id, const uint8_t *who, uint32_t wn, const uint8_t *event, uint32_t en,
                  const uint8_t *filter, uint32_t fn)
{
    mw_t o;
    mw_name_t wb, eb, fb;
    if (!mw_of(e, &o)) return;
    const char *f = fn != 0u ? mw_name(&fb, filter, fn) : NULL;
    int h = moy_world_on(o.t->w, wn != 0u ? mw_name(&wb, who, wn) : NULL, mw_name(&eb, event, en), f);
    if (h < 0) {
        mw_refuse(&o);
        return;
    }
    if (strcmp(eb.s, "press") == 0) o.t->presses |= 1u << moy_world_button(f);
    o.t->ids[h] = id;
}

static void mw_timer(void *e, int32_t a, float secs, const uint8_t *name, uint32_t n, bool every)
{
    mw_t o;
    mw_name_t b;
    bool stage = a == MW_STAGE;
    if (mw_of(e, &o)
        && moy_world_timer(o.t->w, stage ? 0u : mw_actor(a), stage, secs, mw_name(&b, name, n), every) != 0)
        mw_refuse(&o);
}

static void mw_later(void *e, int32_t a, float secs, const uint8_t *name, uint32_t n)
{
    mw_timer(e, a, secs, name, n, false);
}

static void mw_every(void *e, int32_t a, float secs, const uint8_t *name, uint32_t n)
{
    mw_timer(e, a, secs, name, n, true);
}

static void mw_send(void *e, const uint8_t *name, uint32_t n)
{
    mw_t o;
    mw_name_t b;
    if (mw_of(e, &o) && moy_world_send(o.t->w, mw_name(&b, name, n)) != 0) mw_refuse(&o);
}

static void mw_pause(void *e, int32_t on)
{
    mw_t o;
    if (mw_of(e, &o)) moy_world_pause(o.t->w, on != 0);
}

static void mw_step(void *e)
{
    mw_t o;
    if (mw_of(e, &o)) moy_world_step_once(o.t->w);
}

// -- the picture, the tools, the check --------------------------------------------

static void mw_draw(void *e)
{
    mw_t o;
    if (!mw_of(e, &o)) return;
    mx_drawn(o.b);
    moycore_world_draw(o.t, o.b->target);
}

static void mw_boxes(void *e, int32_t on)
{
    mw_t o;
    if (mw_of(e, &o)) o.t->boxes = on != 0;
}

static void mw_log(void *e, int32_t on)
{
    mw_t o;
    if (mw_of(e, &o)) o.t->log = on != 0;
}

static int32_t mw_digest(void *e)
{
    mw_t o;
    return mw_of(e, &o) ? (int32_t)moy_world_digest(o.t->w) : 0;
}

// In strcmp order, as the others' tables are.
static const NativeSymbol MX_WORLD[] = {
    { "world_boxes", (void *)mw_boxes, "(i)", NULL },
    { "world_cast", (void *)mw_cast, "(ffff)i", NULL },
    { "world_count", (void *)mw_count, "(*~)i", NULL },
    { "world_digest", (void *)mw_digest, "()i", NULL },
    { "world_draw", (void *)mw_draw, "()", NULL },
    { "world_each", (void *)mw_each, "(*~*~)i", NULL },
    { "world_every", (void *)mw_every, "(if*~)", NULL },
    { "world_face", (void *)mw_face, "(ii)", NULL },
    { "world_forward", (void *)mw_forward, "(if)", NULL },
    { "world_get", (void *)mw_get, "(ii)f", NULL },
    { "world_get_text", (void *)mw_get_text, "(ii*~)i", NULL },
    { "world_kind", (void *)mw_kind, "(*~*~)", NULL },
    { "world_later", (void *)mw_later, "(if*~)", NULL },
    { "world_load_scene", (void *)mw_load_scene, "(*~*~)i", NULL },
    { "world_log", (void *)mw_log, "(i)", NULL },
    { "world_move", (void *)mw_move, "(iff)", NULL },
    { "world_nearest", (void *)mw_nearest, "(i*~f)i", NULL },
    { "world_on", (void *)mw_on, "(i*~*~*~)", NULL },
    { "world_on_floor", (void *)mw_on_floor, "(i)i", NULL },
    { "world_overlap", (void *)mw_overlap, "(ii)i", NULL },
    { "world_pause", (void *)mw_pause, "(i)", NULL },
    { "world_remove", (void *)mw_remove, "(i)", NULL },
    { "world_reset", (void *)mw_reset, "()", NULL },
    { "world_send", (void *)mw_send, "(*~)", NULL },
    { "world_set", (void *)mw_set, "(iif)", NULL },
    { "world_set_text", (void *)mw_set_text, "(ii*~)", NULL },
    { "world_slot", (void *)mw_slot, "(i)i", NULL },
    { "world_solid", (void *)mw_solid, "(ffi*~)i", NULL },
    { "world_spawn", (void *)mw_spawn, "(*~ff)i", NULL },
    { "world_step", (void *)mw_step, "()", NULL },
    { "world_top", (void *)mw_top, "(ff)f", NULL },
    { "world_touching", (void *)mw_touching, "(i*~)i", NULL },
    { "world_turn", (void *)mw_turn, "(if)", NULL },
    { "world_within", (void *)mw_within, "(if*~*~)i", NULL },
};

// -- the tick -------------------------------------------------------------------

#define MW_EVENT "world_event"

#ifdef MOY_WASM_JS
// The page's engine: `world_event` called, 0, or 1 with what it threw.
int moy_wasm_session_event(int32_t id, int32_t self, int32_t with, char *err, size_t errlen);
#endif

// The cart's `world_event` for one call: 0, or 1 with its trap in `err`.
#ifdef MOY_WASM_JS
static int mw_event(moy_wasm *b, int32_t id, int32_t self, int32_t with, char *err, size_t n)
{
    moy_wasm_begin(b, MOY_WASM_UPDATE);
    err[0] = 0;
    int threw = moy_wasm_session_event(id, self, with, err, n);
    if (!moy_wasm_end(b, threw)) return 0;
    const char *trap = moy_wasm_trapped(b);
    if (trap) snprintf(err, n, "%s", trap);
    return 1;
}
#else
static int mw_event(moy_wasm *b, int32_t id, int32_t self, int32_t with, char *err, size_t n)
{
    uint32_t argv[3] = { (uint32_t)id, (uint32_t)self, (uint32_t)with };
    wasm_function_inst_t fn = wasm_runtime_lookup_function(b->inst, MW_EVENT);
    if (fn == NULL || wasm_func_get_param_count(fn, b->inst) != 3 || wasm_func_get_result_count(fn, b->inst) != 0) {
        snprintf(err, n, "the module exports no " MW_EVENT "(i32, i32, i32)");
        return 1;
    }
    bool ok = wasm_runtime_call_wasm(b->env, fn, 3, argv);
    b->target = b->screen;
    if (ok) return 0;
    if (b->quitting) {                  // quit() is an ending, not a failure
        wasm_runtime_clear_exception(b->inst);
        return 0;
    }
    const char *why = wasm_runtime_get_exception(b->inst);
    snprintf(err, n, "%s", why != NULL ? why : "the cart trapped");
    return 1;
}
#endif

static void mw_say(void *line)
{
    printf("Moybyte world: %s\n", (const char *)line);
}

static void mw_told(void *t)
{
    moycore_world_told(t);
}

// What follows a compiled cart's _update: the step, then `world_event` for each
// handler it calls. 0, or 1 with the refusal or the trap in `err`.
static int mw_tick(moycore_world_t *t, moy_wasm *b, char *err, size_t n)
{
    static const char SIDES[4][6] = { "left", "right", "up", "down" };
    const moy_world_call_t *c = &t->call;
    if (moycore_world_go(t) < 0) {
        snprintf(err, n, "%s", moy_world_error(t->w));
        return 1;
    }
    while (!b->quitting && moy_world_next(t->w, &t->call)) {
        int32_t with = c->other != 0u ? (int32_t)c->other : c->event == MOY_WE_PRESS ? c->player : 0;
        for (int i = 0; c->side != NULL && i < 4; i++)
            if (strcmp(c->side, SIDES[i]) == 0) with = MW_LEFT + i;
        if (t->log) {
            char line[120];
            moy_world_line(t->w, c, line, sizeof line);
            MX_ON_VM(mw_say, line);
        }
        if (mw_event(b, t->ids[c->handler], c->self != 0u ? (int32_t)c->self : MW_STAGE, with, err, n) != 0) return 1;
    }
    moy_world_stats_t st;
    moy_world_stats(t->w, &st);
    if (st.dropped != 0u && t->dropped == 0u) MX_ON_VM(mw_told, t);
    return 0;
}

#endif // MOYCORE_WORLD_WASM_H
