// The module `moy_world`: the 2D event world's Python face over moy_world.h,
// name for name runtime/host/moy_world.py's. runtime/run/world.py opens a
// world for a cart's run and hands the cart its names.
//
// The calls act on the CURRENT world, `use`'s, since an actor is a value that
// names no world. An actor is an immediate object (tools/patch_actor_value.py)
// whose number is the core's handle, so nothing here allocates once a kind is
// made: a loop's cursor lives in the VM's own iterator buffer, and the object
// `each` answers is one static, taken again as soon as a loop starts over it.
// A kind's own fields are columns of one object a slot, on the gc heap.

#include "moy_platform.h"

#include <stdio.h>
#include <string.h>

#include "py/obj.h"
#include "py/objlist.h"
#include "py/runtime.h"

#include "moy_world.h"

#define OWN 16                              // a kind's own fields at most

typedef struct {
    uint8_t n;
    qstr name[OWN];
    mp_obj_t first[OWN];                    // what each starts as
} own_t;

typedef struct _world_obj_t {
    mp_obj_base_t base;
    moy_world_t *w;                         // NULL once closed
    mp_obj_t stage;
    mp_obj_t *col[OWN];                     // a field's value by slot
    own_t *own[MOY_WORLD_KINDS];
    int cap;
    moy_world_draw_t at;                    // `rows`' place
    moy_world_call_t call;                  // `drain`'s
    mp_obj_t level[2];                  // the bytes the core reads, kept alive
} world_obj_t;

MP_REGISTER_ROOT_POINTER(struct _world_obj_t *moy_world_now);

const mp_obj_type_t moy_type_actor;
static const mp_obj_type_t type_world, type_walk, type_walker;
static bool s_walk_kept;

static MP_NORETURN void refuse(const moy_world_t *w) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%s"), moy_world_error(w));
}

static world_obj_t *now(void) {
    world_obj_t *o = MP_STATE_VM(moy_world_now);
    if (o == NULL || o->w == NULL) {
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("no world runs"));
    }
    return o;
}

static bool is_actor(mp_obj_t o) {
    return mp_obj_is_immediate_obj(o) && (uintptr_t)o > (uintptr_t)mp_const_true;
}

static mp_obj_t actor(moy_actor_t a) {
    return a == 0u ? mp_const_none : MP_OBJ_NEW_IMMEDIATE_OBJ((mp_uint_t)a);
}

static moy_actor_t arg_actor(mp_obj_t o) {
    if (!is_actor(o)) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("an actor is needed, not %s"), mp_obj_get_type_str(o));
    }
    return (moy_actor_t)MP_OBJ_IMMEDIATE_OBJ_VALUE(o);
}

static void value(mp_obj_t o, moy_wval_t *v) {
    memset(v, 0, sizeof *v);
    if (o == mp_const_none) {
        v->t = MOY_WV_NONE;
    } else if (mp_obj_is_bool(o)) {
        v->t = MOY_WV_BOOL;
        v->i = o == mp_const_true;
    } else if (mp_obj_is_small_int(o)) {
        v->t = MOY_WV_INT;
        mp_int_t i = MP_OBJ_SMALL_INT_VALUE(o);
        v->i = i > INT32_MAX ? INT32_MAX : i < INT32_MIN ? INT32_MIN : (int32_t)i;
    } else if (mp_obj_is_float(o) || mp_obj_is_int(o)) {
        v->t = MOY_WV_NUM;
        v->f = (float)mp_obj_get_float(o);
    } else if (mp_obj_is_str(o)) {
        v->t = MOY_WV_TEXT;
        v->s = mp_obj_str_get_str(o);
    } else {
        v->t = MOY_WV_OTHER;
    }
}

static int32_t units(mp_obj_t o) {
    moy_wval_t v;
    int32_t u;
    value(o, &v);
    if ((v.t != MOY_WV_INT && v.t != MOY_WV_NUM) || !moy_world_units(&v, &u)) {
        mp_raise_TypeError(MP_ERROR_TEXT("a number is needed"));
    }
    return u;
}

// -- an actor ----------------------------------------------------------------

static int field(qstr q) {
    switch (q) {
        case MP_QSTR_x: return MOY_WF_X;
        case MP_QSTR_y: return MOY_WF_Y;
        case MP_QSTR_vx: return MOY_WF_VX;
        case MP_QSTR_vy: return MOY_WF_VY;
        case MP_QSTR_tile: return MOY_WF_TILE;
        case MP_QSTR_flip: return MOY_WF_FLIP;
        case MP_QSTR_hidden: return MOY_WF_HIDDEN;
        case MP_QSTR_turn: return MOY_WF_TURN;
        case MP_QSTR_player: return MOY_WF_PLAYER;
        case MP_QSTR_size: return MOY_WF_SIZE;
        case MP_QSTR_rot: return MOY_WF_ROT;
        case MP_QSTR_say: return MOY_WF_SAY;
        case MP_QSTR_gravity: return MOY_WF_GRAVITY;
        case MP_QSTR_solid: return MOY_WF_SOLID;
        case MP_QSTR_tag: return MOY_WF_TAG;
        case MP_QSTR_cx: return MOY_WF_CX;
        case MP_QSTR_cy: return MOY_WF_CY;
        case MP_QSTR_live: return MOY_WF_LIVE;
        default: return -1;
    }
}

// Where the field `q` of slot `s` is kept, one of the kind's own.
static mp_obj_t *own_at(world_obj_t *o, int s, qstr q) {
    int k = moy_world_slot_kind(o->w, s);
    const own_t *f = o->own[k];
    for (int i = 0; f != NULL && i < f->n; i++) {
        if (f->name[i] == q) {
            return &o->col[i][s];
        }
    }
    mp_raise_msg_varg(&mp_type_AttributeError, MP_ERROR_TEXT("the kind \"%s\" declares no field '%q'"),
                      moy_world_kind_name(o->w, k), q);
}

static void set_field(world_obj_t *o, int s, qstr q, mp_obj_t to) {
    int f = field(q);
    if (f < 0) {
        *own_at(o, s, q) = to;
        return;
    }
    moy_wval_t v;
    value(to, &v);
    if (moy_world_set(o->w, s, f, &v) != 0) {
        refuse(o->w);
    }
}

// A whole number as an int, so a cart prints it as one.
static mp_obj_t number(float f) {
    int32_t i = (int32_t)f;
    return (float)i == f && i > -(1 << 29) && i < 1 << 29 ? MP_OBJ_NEW_SMALL_INT(i) : mp_obj_new_float((mp_float_t)f);
}

static void actor_attr(mp_obj_t self, qstr q, mp_obj_t *dest) {
    world_obj_t *o = now();
    int s = moy_world_slot(o->w, (moy_actor_t)MP_OBJ_IMMEDIATE_OBJ_VALUE(self)), f;
    if (dest[0] == MP_OBJ_NULL) {
        moy_wval_t v;
        f = field(q);
        if (s < 0) {
            if (f == MOY_WF_LIVE) {
                dest[0] = mp_const_false;
                return;
            }
            s = moy_world_ghost(o->w, (moy_actor_t)MP_OBJ_IMMEDIATE_OBJ_VALUE(self));
        }
        if (s < 0) {
            mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("reading .%q: this actor was removed"), q);
        }
        if (f < 0) {
            dest[0] = *own_at(o, s, q);
            return;
        }
        moy_world_get(o->w, s, f, &v);
        dest[0] = v.t == MOY_WV_NUM ? number(v.f)
            : v.t == MOY_WV_NONE ? mp_const_none
            : v.t == MOY_WV_BOOL ? mp_obj_new_bool(v.i)
            : v.t == MOY_WV_TEXT ? MP_OBJ_NEW_QSTR(qstr_from_str(v.s)) : MP_OBJ_NEW_SMALL_INT(v.i);
    } else if (dest[1] != MP_OBJ_NULL) {
        if (s >= 0) {                       // a removed actor's: nothing
            set_field(o, s, q, dest[1]);
        }
        dest[0] = MP_OBJ_NULL;
    }
}

static void actor_print(const mp_print_t *p, mp_obj_t self, mp_print_kind_t kind) {
    (void)kind;
    const world_obj_t *o = MP_STATE_VM(moy_world_now);
    int s = o != NULL && o->w != NULL ? moy_world_slot(o->w, (moy_actor_t)MP_OBJ_IMMEDIATE_OBJ_VALUE(self)) : -1;
    if (s < 0) {
        mp_print_str(p, "<removed actor>");
    } else {
        mp_printf(p, "<%s %d>", moy_world_kind_name(o->w, moy_world_slot_kind(o->w, s)), s);
    }
}

static mp_obj_t actor_unary(mp_unary_op_t op, mp_obj_t self) {   // a key of a dict
    return op == MP_UNARY_OP_HASH ? MP_OBJ_NEW_SMALL_INT(MP_OBJ_IMMEDIATE_OBJ_VALUE(self)) : MP_OBJ_NULL;
}

MP_DEFINE_CONST_OBJ_TYPE(
    moy_type_actor, MP_QSTR_Actor, MP_TYPE_FLAG_NONE,
    print, actor_print, unary_op, actor_unary, attr, actor_attr);

// -- the world ---------------------------------------------------------------

// open(actors, events, solid, side, bounds, w, h, stage): `bounds` (x, y, w,
// h) or None. The world made is the current one.
static mp_obj_t mw_open(size_t n, const mp_obj_t *a) {
    (void)n;
    moy_world_cfg_t c = { .actors = mp_obj_get_int(a[0]), .events = mp_obj_get_int(a[1]),
                          .solid = mp_obj_get_int(a[2]), .side = mp_obj_is_true(a[3]),
                          .w = mp_obj_get_int(a[5]), .h = mp_obj_get_int(a[6]) };
    if (a[4] != mp_const_none) {
        mp_obj_t *b;
        mp_obj_get_array_fixed_n(a[4], 4, &b);
        c.bounded = true;
        for (int i = 0; i < 4; i++) {
            c.bounds[i] = mp_obj_get_int(b[i]);
        }
    }
    world_obj_t *o = mp_obj_malloc_with_finaliser(world_obj_t, &type_world);
    memset((char *)o + sizeof(mp_obj_base_t), 0, sizeof *o - sizeof(mp_obj_base_t));
    o->stage = a[7];
    o->cap = c.actors;
    s_walk_kept = false;
    o->w = moy_world_new(&c);
    if (o->w == NULL) {
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("no memory for the world"));
    }
    MP_STATE_VM(moy_world_now) = o;
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mw_open_obj, 8, 8, mw_open);

static mp_obj_t mw_close(mp_obj_t self) {
    world_obj_t *o = MP_OBJ_TO_PTR(self);
    moy_world_free(o->w);
    o->w = NULL;
    if (MP_STATE_VM(moy_world_now) == o) {
        MP_STATE_VM(moy_world_now) = NULL;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_close_obj, mw_close);

static mp_obj_t mw_use(mp_obj_t self) {
    MP_STATE_VM(moy_world_now) = MP_OBJ_TO_PTR(self);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_use_obj, mw_use);

static const mp_rom_map_elem_t world_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&mw_close_obj) },
};
static MP_DEFINE_CONST_DICT(world_locals, world_locals_table);
static MP_DEFINE_CONST_OBJ_TYPE(
    type_world, MP_QSTR_World, MP_TYPE_FLAG_NONE, locals_dict, &world_locals);

// kind(name, **props)
static mp_obj_t mw_kind(size_t n, const mp_obj_t *a, mp_map_t *kw) {
    (void)n;
    world_obj_t *o = now();
    int k = moy_world_kind(o->w, mp_obj_str_get_str(a[0]));
    if (k < 0) {
        refuse(o->w);
    }
    own_t *own = NULL;
    for (size_t i = 0; i < kw->alloc; i++) {
        if (!mp_map_slot_is_filled(kw, i)) {
            continue;
        }
        qstr q = MP_OBJ_QSTR_VALUE(kw->table[i].key);
        mp_obj_t to = kw->table[i].value, one = to, *all = &one;
        size_t many = 1;
        if (q == MP_QSTR_groups) {
            mp_obj_get_array(to, &many, &all);
        }
        for (size_t j = 0; j < many; j++) {
            moy_wval_t v;
            value(all[j], &v);
            int got = moy_world_kind_set(o->w, k, qstr_str(q), &v);
            if (got < 0) {
                refuse(o->w);
            }
            if (got > 0) {
                continue;
            }
            if (v.t == MOY_WV_OTHER) {
                mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT(
                    "world.kind(\"%s\"): %q starts as a number, a text, True, False or None"),
                    moy_world_kind_name(o->w, k), q);
            }
            if (own == NULL) {
                own = o->own[k] = m_new0(own_t, 1);
            }
            if (own->n >= OWN) {
                mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT(
                    "world.kind(\"%s\"): a kind declares at most %d fields"), moy_world_kind_name(o->w, k), OWN);
            }
            if (o->col[own->n] == NULL) {
                o->col[own->n] = m_new0(mp_obj_t, o->cap);
            }
            own->name[own->n] = q;
            own->first[own->n++] = to;
        }
    }
    if (moy_world_kind_done(o->w, k) != 0) {
        refuse(o->w);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(mw_kind_obj, 1, mw_kind);

// The kind's own fields as they start, in the slot just taken.
static mp_obj_t born(world_obj_t *o, moy_actor_t a) {
    if (a == 0u) {
        refuse(o->w);
    }
    int s = moy_world_slot_of(o->w, a);
    const own_t *f = o->own[moy_world_slot_kind(o->w, s)];
    for (int i = 0; f != NULL && i < f->n; i++) {
        o->col[i][s] = f->first[i];
    }
    return actor(a);
}

// spawn(kind, x, y, **fields)
static mp_obj_t mw_spawn(size_t n, const mp_obj_t *a, mp_map_t *kw) {
    (void)n;
    world_obj_t *o = now();
    mp_obj_t self = born(o, moy_world_spawn(o->w, mp_obj_str_get_str(a[0]), units(a[1]), units(a[2])));
    int s = moy_world_slot_of(o->w, (moy_actor_t)MP_OBJ_IMMEDIATE_OBJ_VALUE(self));
    for (size_t i = 0; i < kw->alloc; i++) {
        if (mp_map_slot_is_filled(kw, i)) {
            set_field(o, s, MP_OBJ_QSTR_VALUE(kw->table[i].key), kw->table[i].value);
        }
    }
    return self;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(mw_spawn_obj, 3, mw_spawn);

// place(tag, x, y, tile, flip): a scene's row.
static mp_obj_t mw_place(size_t n, const mp_obj_t *a) {
    (void)n;
    world_obj_t *o = now();
    return born(o, moy_world_place(o->w, mp_obj_str_get_str(a[0]), units(a[1]), units(a[2]),
                                   mp_obj_get_int(a[3]), mp_obj_get_int(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mw_place_obj, 5, 5, mw_place);

static mp_obj_t mw_remove(mp_obj_t a) {
    moy_world_remove(now()->w, arg_actor(a));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_remove_obj, mw_remove);

static mp_obj_t mw_reset(void) {
    moy_world_reset(now()->w);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mw_reset_obj, mw_reset);

// -- motion and queries ------------------------------------------------------

static mp_obj_t mw_move(mp_obj_t a, mp_obj_t dx, mp_obj_t dy) {
    moy_world_move(now()->w, arg_actor(a), units(dx), units(dy));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mw_move_obj, mw_move);

static mp_obj_t mw_forward(mp_obj_t a, mp_obj_t n) {
    moy_world_forward(now()->w, arg_actor(a), units(n));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_forward_obj, mw_forward);

static mp_obj_t mw_turn(mp_obj_t a, mp_obj_t n) {
    moy_world_turn(now()->w, arg_actor(a), units(n));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_turn_obj, mw_turn);

static mp_obj_t mw_face(mp_obj_t a, mp_obj_t to) {
    moy_world_face(now()->w, arg_actor(a), arg_actor(to));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_face_obj, mw_face);

static mp_obj_t mw_count(mp_obj_t kind) {
    moy_world_t *w = now()->w;
    int n = moy_world_count(w, mp_obj_str_get_str(kind));
    if (n < 0) {
        refuse(w);
    }
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_count_obj, mw_count);

// touching(a, kind or actor): the actor it touches, or None.
static mp_obj_t mw_touching(mp_obj_t a, mp_obj_t b) {
    moy_world_t *w = now()->w;
    moy_actor_t got = 0u;
    if (is_actor(b)) {
        return moy_world_overlap(w, arg_actor(a), arg_actor(b)) ? b : mp_const_none;
    }
    if (moy_world_touching(w, arg_actor(a), mp_obj_str_get_str(b), &got) != 0) {
        refuse(w);
    }
    return actor(got);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_touching_obj, mw_touching);

static mp_obj_t mw_nearest(mp_obj_t a, mp_obj_t kind, mp_obj_t r) {
    moy_world_t *w = now()->w;
    moy_actor_t got = 0u;
    if (moy_world_nearest(w, arg_actor(a), mp_obj_str_get_str(kind), units(r), &got) != 0) {
        refuse(w);
    }
    return actor(got);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mw_nearest_obj, mw_nearest);

static mp_obj_t mw_cast(size_t n, const mp_obj_t *a) {
    (void)n;
    bool walled;
    moy_actor_t got = moy_world_cast(now()->w, units(a[0]), units(a[1]), units(a[2]), units(a[3]), &walled);
    return walled ? MP_OBJ_NEW_QSTR(MP_QSTR_wall) : actor(got);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mw_cast_obj, 4, 4, mw_cast);

// solid(x, y, skip=None): the solid actor at a point, "wall", or None; `skip`
// an actor or a kind that does not count.
static mp_obj_t mw_solid(size_t n, const mp_obj_t *a) {
    world_obj_t *o = now();
    moy_actor_t who, skip = 0u;
    const char *but = NULL;
    if (n > 2 && is_actor(a[2])) {
        skip = arg_actor(a[2]);
    } else if (n > 2 && a[2] != mp_const_none) {
        but = mp_obj_str_get_str(a[2]);
    }
    int got = moy_world_solid(o->w, units(a[0]), units(a[1]), skip, but, &who);
    if (got < 0) {
        refuse(o->w);
    }
    return got == 0 ? mp_const_none : who == 0u ? MP_OBJ_NEW_QSTR(MP_QSTR_wall) : actor(who);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mw_solid_obj, 2, 3, mw_solid);

// top(x, y): the y of the top edge of what is solid there, or None.
static mp_obj_t mw_top(mp_obj_t x, mp_obj_t y) {
    int32_t top;
    return moy_world_roof(now()->w, units(x), units(y), &top) ? number((float)top / MOY_WORLD_ONE) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_top_obj, mw_top);

static mp_obj_t mw_on_floor(mp_obj_t a) {
    return mp_obj_new_bool(moy_world_on_floor(now()->w, arg_actor(a)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_on_floor_obj, mw_on_floor);

// A loop: `each` and `within` answer a walk, and a `for` over it copies its
// cursor into the VM's iterator buffer. The static one serves every walk a
// loop starts over at once; one kept for later keeps it, and the next is made
// on the heap.
typedef struct {
    mp_obj_base_t base;
    moy_walk_t k;
} walk_t;
_Static_assert(sizeof(walk_t) <= sizeof(mp_obj_iter_buf_t), "a loop fits the iterator buffer");

static walk_t s_walk;

static mp_obj_t walk(const moy_walk_t *k) {
    walk_t *o = &s_walk;
    if (s_walk_kept) {
        o = mp_obj_malloc(walk_t, &type_walk);
    }
    s_walk_kept = true;
    o->base.type = &type_walk;
    o->k = *k;
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t walk_iter(mp_obj_t self, mp_obj_iter_buf_t *buf) {
    walk_t *o = MP_OBJ_TO_PTR(self), *it = (walk_t *)buf;
    it->base.type = &type_walker;
    it->k = o->k;
    if (o == &s_walk) {
        s_walk_kept = false;
    }
    return MP_OBJ_FROM_PTR(it);
}

static mp_obj_t walker_next(mp_obj_t self) {
    walk_t *it = MP_OBJ_TO_PTR(self);
    moy_actor_t a = moy_world_walk_next(now()->w, &it->k);
    return a == 0u ? MP_OBJ_STOP_ITERATION : actor(a);
}

static MP_DEFINE_CONST_OBJ_TYPE(
    type_walk, MP_QSTR_Walk, MP_TYPE_FLAG_ITER_IS_GETITER, iter, walk_iter);
static MP_DEFINE_CONST_OBJ_TYPE(
    type_walker, MP_QSTR_iterator, MP_TYPE_FLAG_ITER_IS_ITERNEXT, iter, walker_next);

static mp_obj_t mw_each(mp_obj_t kind) {
    moy_world_t *w = now()->w;
    moy_walk_t k;
    if (moy_world_walk(w, &k, mp_obj_str_get_str(kind)) != 0) {
        refuse(w);
    }
    return walk(&k);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_each_obj, mw_each);

static mp_obj_t mw_within(mp_obj_t a, mp_obj_t r, mp_obj_t kind) {
    moy_world_t *w = now()->w;
    moy_walk_t k;
    if (moy_world_walk_within(w, &k, arg_actor(a), units(r), mp_obj_str_get_str(kind)) != 0) {
        refuse(w);
    }
    return walk(&k);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mw_within_obj, mw_within);

// -- handlers and timers -----------------------------------------------------

// on(who, event, filter): the handler's number. `who` or the stage.
static mp_obj_t mw_on(mp_obj_t who, mp_obj_t event, mp_obj_t filter) {
    world_obj_t *o = now();
    int h = moy_world_on(o->w, who == o->stage ? NULL : mp_obj_str_get_str(who), mp_obj_str_get_str(event),
                         filter == mp_const_none ? NULL : mp_obj_str_get_str(filter));
    if (h < 0) {
        refuse(o->w);
    }
    return MP_OBJ_NEW_SMALL_INT(h);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mw_on_obj, mw_on);

static mp_obj_t timer(mp_obj_t a, mp_obj_t secs, mp_obj_t name, bool every) {
    world_obj_t *o = now();
    bool stage = a == o->stage;
    if (moy_world_timer(o->w, stage ? 0u : arg_actor(a), stage, (float)mp_obj_get_float(secs),
                        mp_obj_str_get_str(name), every) != 0) {
        refuse(o->w);
    }
    return mp_const_none;
}

static mp_obj_t mw_later(mp_obj_t a, mp_obj_t secs, mp_obj_t name) {
    return timer(a, secs, name, false);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mw_later_obj, mw_later);

static mp_obj_t mw_every(mp_obj_t a, mp_obj_t secs, mp_obj_t name) {
    return timer(a, secs, name, true);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mw_every_obj, mw_every);

static mp_obj_t mw_pause(size_t n, const mp_obj_t *a) {
    moy_world_pause(now()->w, n == 0 || mp_obj_is_true(a[0]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mw_pause_obj, 0, 1, mw_pause);

static mp_obj_t mw_step(void) {
    moy_world_step_once(now()->w);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mw_step_obj, mw_step);

// -- the tick, for runtime/run/world.py ----------------------------------------

static mp_obj_t mw_begin(mp_obj_t self, mp_obj_t rate) {
    mw_use(self);
    moy_world_begin(now()->w, mp_obj_get_int(rate));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_begin_obj, mw_begin);

static mp_obj_t mw_press(mp_obj_t p, mp_obj_t mask) {
    moy_world_press(now()->w, mp_obj_get_int(p), (uint32_t)mp_obj_get_int_truncated(mask));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_press_obj, mw_press);

static mp_obj_t mw_button(mp_obj_t name) {
    return MP_OBJ_NEW_SMALL_INT(moy_world_button(mp_obj_str_get_str(name)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_button_obj, mw_button);

// level(cells, w, h, flags): the map and the tiles' flags, read as they are
// from here on (`cells` None: no map).
// send(name): a message for the next tick's `receive` handlers.
static mp_obj_t mw_send(mp_obj_t name) {
    world_obj_t *o = now();
    if (moy_world_send(o->w, mp_obj_str_get_str(name)) != 0) {
        refuse(o->w);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_send_obj, mw_send);

static mp_obj_t mw_level(size_t n, const mp_obj_t *a) {
    (void)n;
    world_obj_t *o = now();
    mp_buffer_info_t cells = { 0 }, flags = { 0 };
    int cw = mp_obj_get_int(a[1]), ch = mp_obj_get_int(a[2]);
    if (a[3] != mp_const_none) {
        mp_get_buffer_raise(a[3], &flags, MP_BUFFER_READ);
        if (a[0] != mp_const_none) {
            mp_get_buffer_raise(a[0], &cells, MP_BUFFER_READ);
        }
        if (cw < 0 || ch < 0 || flags.len < 512 || (cells.buf != NULL && cells.len < (size_t)cw * (size_t)ch)) {
            mp_raise_ValueError(MP_ERROR_TEXT("the level is short"));
        }
    }
    o->level[0] = a[0];
    o->level[1] = a[3];
    moy_world_level(o->w, cells.buf, cw, ch, flags.buf);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mw_level_obj, 4, 4, mw_level);

// run(fns, say): the step, then each event's handlers, out of the list `fns`;
// `say` is None or called with each call's text and its handler's number before it. The events
// the world has dropped so far (its queue was full).
static mp_obj_t mw_run(mp_obj_t handlers, mp_obj_t say) {
    world_obj_t *o = now();
    if (moy_world_step(o->w) < 0) {
        refuse(o->w);
    }
    size_t many;
    mp_obj_t *fns;
    mp_obj_list_get(handlers, &many, &fns);
    while (o->w != NULL && moy_world_next(o->w, &o->call)) {
        const moy_world_call_t *c = &o->call;
        mp_obj_t fn = fns[c->handler], args[2] = { c->self == 0u ? o->stage : actor(c->self), mp_const_none };
        size_t takes = 1;
        if (c->other != 0u) {
            args[takes++] = actor(c->other);
        } else if (c->event == MOY_WE_PRESS) {
            args[takes++] = MP_OBJ_NEW_SMALL_INT(c->player);
        } else if (c->side != NULL) {
            args[takes++] = MP_OBJ_NEW_QSTR(qstr_from_str(c->side));
        }
        if (say != mp_const_none) {
            char line[120];
            int len = moy_world_line(o->w, c, line, sizeof line);
            mp_call_function_2(say, mp_obj_new_str(line, (size_t)len < sizeof line ? (size_t)len : sizeof line - 1u),
                               MP_OBJ_NEW_SMALL_INT(c->handler));
        }
        mp_call_function_n_kw(fn, takes, 0, args);
    }
    if (o->w == NULL) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    moy_world_stats_t st;
    moy_world_stats(o->w, &st);
    return MP_OBJ_NEW_SMALL_INT(st.dropped);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_run_obj, mw_run);

// -- the draw and the check --------------------------------------------------

// rows(q, first): the picture's next run of tiles, all at one scale, into the
// canvas's batch rows (an array('h'): its header's four words, then (tile, x,
// y, flip) a tile, native/moy_gfx's ARRAY MODE): the scale, 0 at the end, or -1
// where `look` has the next.
static mp_obj_t mw_rows(mp_obj_t q, mp_obj_t first) {
    world_obj_t *o = now();
    mp_buffer_info_t b;
    int scale = 0;
    mp_get_buffer_raise(q, &b, MP_BUFFER_WRITE);
    int16_t *p = b.buf;
    if (mp_obj_is_true(first)) {
        memset(&o->at, 0, sizeof o->at);
    }
    int n = moy_world_draw(o->w, &o->at, p + 4, (int)(b.len / 8u) - 1, &scale);
    p[0] = (int16_t)(4 + 4 * (n > 0 ? n : 0));
    return MP_OBJ_NEW_SMALL_INT(n > 0 ? scale : n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_rows_obj, mw_rows);

// look(out, sheet, pix): what `rows` could not give. A speech is its text, its
// bubble's corner in out[0..1]. A turned picture is None: its pixels in `pix`,
// its corner, size and scale in out[0..4]; or the bytes `pix` lacks for it,
// asked again then.
static mp_obj_t mw_look(mp_obj_t out, mp_obj_t sheet, mp_obj_t pix) {
    world_obj_t *o = now();
    mp_buffer_info_t b, s, p;
    moy_world_draw_t was = o->at;
    moy_world_look_t k;
    int w, h;
    mp_get_buffer_raise(out, &b, MP_BUFFER_WRITE);
    int *to = b.buf;
    moy_world_look(o->w, &o->at, &k);
    if (k.say != NULL) {
        to[0] = k.x;
        to[1] = k.y;
        return mp_obj_new_str_from_cstr(k.say);
    }
    mp_get_buffer_raise(sheet, &s, MP_BUFFER_READ);
    mp_get_buffer_raise(pix, &p, MP_BUFFER_WRITE);
    int more = b.len < 5 * sizeof(int) || s.len < 128 * 256 ? -1
        : moy_world_turned(&k, s.buf, p.buf, (int)p.len, &w, &h);
    if (more < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("the sheet is short"));
    }
    if (more > 0) {
        o->at = was;
        return MP_OBJ_NEW_SMALL_INT(more);
    }
    to[0] = k.x - w * k.scale / 2;
    to[1] = k.y - h * k.scale / 2;
    to[2] = w;
    to[3] = h;
    to[4] = k.scale;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mw_look_obj, mw_look);

// box(slot, out): the overlay's box of a live actor into out[0..3] (an
// array('i')) and its label, or None.
static mp_obj_t mw_box(mp_obj_t slot, mp_obj_t out) {
    mp_buffer_info_t b;
    char label[40];
    mp_get_buffer_raise(out, &b, MP_BUFFER_WRITE);
    if (b.len < 4 * sizeof(int) || !moy_world_box(now()->w, mp_obj_get_int(slot), b.buf, label, sizeof label)) {
        return mp_const_none;
    }
    return mp_obj_new_str_from_cstr(label);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mw_box_obj, mw_box);

static mp_obj_t mw_digest(mp_obj_t self) {
    world_obj_t *o = MP_OBJ_TO_PTR(self);
    uint32_t h = moy_world_digest(o->w);
    for (int s = 0; s < moy_world_top(o->w); s++) {
        const own_t *f = moy_world_at(o->w, s) != 0u ? o->own[moy_world_slot_kind(o->w, s)] : NULL;
        for (int i = 0; f != NULL && i < f->n; i++) {
            moy_wval_t v;
            value(o->col[i][s], &v);
            h += moy_world_mix(s, qstr_str(f->name[i]), &v);
        }
    }
    return mp_obj_new_int_from_uint(h);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_digest_obj, mw_digest);

// stats(world): (ticks, handlers called, unheard, dropped, live, top, bytes).
static mp_obj_t mw_stats(mp_obj_t self) {
    const world_obj_t *o = MP_OBJ_TO_PTR(self);
    moy_world_stats_t s;
    moy_world_stats(o->w, &s);
    mp_obj_t t[7] = {
        mp_obj_new_int_from_uint(s.ticks), mp_obj_new_int_from_uint(s.delivered),
        mp_obj_new_int_from_uint(s.unheard), mp_obj_new_int_from_uint(s.dropped),
        MP_OBJ_NEW_SMALL_INT(s.live), MP_OBJ_NEW_SMALL_INT(moy_world_top(o->w)),
        mp_obj_new_int_from_uint(moy_world_bytes(o->w)),
    };
    return mp_obj_new_tuple(7, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mw_stats_obj, mw_stats);

static const mp_rom_map_elem_t globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_world) },
    { MP_ROM_QSTR(MP_QSTR_Actor), MP_ROM_PTR(&moy_type_actor) },
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&mw_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&mw_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_use), MP_ROM_PTR(&mw_use_obj) },
    { MP_ROM_QSTR(MP_QSTR_kind), MP_ROM_PTR(&mw_kind_obj) },
    { MP_ROM_QSTR(MP_QSTR_spawn), MP_ROM_PTR(&mw_spawn_obj) },
    { MP_ROM_QSTR(MP_QSTR_place), MP_ROM_PTR(&mw_place_obj) },
    { MP_ROM_QSTR(MP_QSTR_remove), MP_ROM_PTR(&mw_remove_obj) },
    { MP_ROM_QSTR(MP_QSTR_reset), MP_ROM_PTR(&mw_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_move), MP_ROM_PTR(&mw_move_obj) },
    { MP_ROM_QSTR(MP_QSTR_forward), MP_ROM_PTR(&mw_forward_obj) },
    { MP_ROM_QSTR(MP_QSTR_turn), MP_ROM_PTR(&mw_turn_obj) },
    { MP_ROM_QSTR(MP_QSTR_face), MP_ROM_PTR(&mw_face_obj) },
    { MP_ROM_QSTR(MP_QSTR_count), MP_ROM_PTR(&mw_count_obj) },
    { MP_ROM_QSTR(MP_QSTR_touching), MP_ROM_PTR(&mw_touching_obj) },
    { MP_ROM_QSTR(MP_QSTR_nearest), MP_ROM_PTR(&mw_nearest_obj) },
    { MP_ROM_QSTR(MP_QSTR_cast), MP_ROM_PTR(&mw_cast_obj) },
    { MP_ROM_QSTR(MP_QSTR_on_floor), MP_ROM_PTR(&mw_on_floor_obj) },
    { MP_ROM_QSTR(MP_QSTR_each), MP_ROM_PTR(&mw_each_obj) },
    { MP_ROM_QSTR(MP_QSTR_within), MP_ROM_PTR(&mw_within_obj) },
    { MP_ROM_QSTR(MP_QSTR_on), MP_ROM_PTR(&mw_on_obj) },
    { MP_ROM_QSTR(MP_QSTR_later), MP_ROM_PTR(&mw_later_obj) },
    { MP_ROM_QSTR(MP_QSTR_every), MP_ROM_PTR(&mw_every_obj) },
    { MP_ROM_QSTR(MP_QSTR_pause), MP_ROM_PTR(&mw_pause_obj) },
    { MP_ROM_QSTR(MP_QSTR_step), MP_ROM_PTR(&mw_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_begin), MP_ROM_PTR(&mw_begin_obj) },
    { MP_ROM_QSTR(MP_QSTR_press), MP_ROM_PTR(&mw_press_obj) },
    { MP_ROM_QSTR(MP_QSTR_button), MP_ROM_PTR(&mw_button_obj) },
    { MP_ROM_QSTR(MP_QSTR_send), MP_ROM_PTR(&mw_send_obj) },
    { MP_ROM_QSTR(MP_QSTR_solid), MP_ROM_PTR(&mw_solid_obj) },
    { MP_ROM_QSTR(MP_QSTR_top), MP_ROM_PTR(&mw_top_obj) },
    { MP_ROM_QSTR(MP_QSTR_look), MP_ROM_PTR(&mw_look_obj) },
    { MP_ROM_QSTR(MP_QSTR_level), MP_ROM_PTR(&mw_level_obj) },
    { MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&mw_run_obj) },
    { MP_ROM_QSTR(MP_QSTR_rows), MP_ROM_PTR(&mw_rows_obj) },
    { MP_ROM_QSTR(MP_QSTR_box), MP_ROM_PTR(&mw_box_obj) },
    { MP_ROM_QSTR(MP_QSTR_digest), MP_ROM_PTR(&mw_digest_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&mw_stats_obj) },
};
static MP_DEFINE_CONST_DICT(globals, globals_table);
const mp_obj_module_t moy_world_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&globals };
MP_REGISTER_MODULE(MP_QSTR_moy_world, moy_world_module);
