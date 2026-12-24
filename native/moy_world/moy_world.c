// The 2D event world: moy_world.h is the contract, README.md the rules.

#include "moy_platform.h"

#include "moy_world.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "moy_kmem.h"

#define ONE MOY_WORLD_ONE
#define CELL (8 * ONE)                      // a map cell, and a substep
#define FAR_AWAY (1 << 30)                  // where a position stops
#define FASTEST (2048 * ONE)                // px a second, and a move's most px
#define FALL (800 * ONE)                    // a side view's gravity, px/s/s
#define SECOND 60                           // a time's units a second
#define LIFE_MAX 1000                       // seconds
#define NONE 0xffffu
#define STAGE 0xfffeu
#define WALL 0xfffd
#define ALL_WAYS 360
#define DEGREE 128                          // a turn's units in a degree
#define GRID_W 32                           // the contact grid: 16 px buckets,
#define GRID_H 16                           // wrapped
#define BUCKET (16 * ONE)
#define PLACED (16 * ONE)                   // the furthest a write moves an actor
#define PUSHES 8                            // how deep a push or a ride goes

enum { LIVE = 1, GONE = 2, NEW = 4, DUE = 8, INSIDE = 16, FLOOR = 32, HIDDEN = 64,
       LOOKS = 128 };                       // a size, a rot or a speech that is not the plain one
enum { ROT_NONE = 0, ROT_ALL, ROT_SIDES };
enum { CHARACTER = 0, AREA };
enum { LEAVE_NOTHING = 0, LEAVE_EVENT, LEAVE_REMOVE };

typedef struct { uint32_t w[2]; } kinds_t;  // a set of kinds

typedef struct {
    char s[MOY_WORLD_NAME];
    kinds_t kinds;                          // the kinds it names; empty: a timer's
    int8_t kind;                            // the one kind it is, or -1 (a group)
    uint8_t first[MOY_WE_COUNT];            // its handlers, one more than the row
} name_t;

typedef struct {
    int32_t w, h, gravity;
    float life;
    int16_t tile, ox, oy, count;
    uint8_t name, body, solid, leave, tw, th, scale, layer, ngroups, rot;
    bool as_tile;                           // `solid` is what its first actor's tile says
    bool falls;                             // `gravity` is the cart's own
    uint8_t group[MOY_WORLD_GROUPS];
    uint16_t hears;                         // the events some handler is for
    kinds_t wants;                          // the kinds whose touch one is for
    bool wanted;                            // some kind wants this one's
} kind_t;

typedef struct {
    uint32_t serial;                        // the order of spawning
    int32_t gravity;                        // its kind's, until a script wrote one
    uint16_t next, prev;                    // the draw list of its layer
    uint16_t gen;
    int16_t tile;
    uint16_t turn;                          // in DEGREEs
    uint8_t flip : 2, player : 3, rot : 2, turned : 1;    // turned: its turn was ever written
    uint8_t stops;                          // the sides something stopped it on in its last
} cold_t;                                   // step, 1 << a bump's side; FIRST: it had none yet

#define FIRST 0x80u

// How an actor looks, which only a draw reads.
typedef struct {
    int32_t size;                           // a percent, in units
    char say[MOY_WORLD_SAY];
} look_t;

typedef struct {
    int32_t left, period;                   // 60ths; a period of 0 is once
    uint16_t slot;
    uint8_t name;
} timer_t_;

typedef struct { uint8_t event, filter, next; } handler_t;   // filter: NO_FILTER
typedef struct { uint16_t a, b; uint8_t event, arg, player; } event_t;
#define NO_FILTER 0xffu

struct moy_world {
    moy_world_cfg_t cfg;
    char err[160];
    uint32_t bytes;
    int cap, bits, gens;                    // slots, a handle's slot bits, its generations
    int rate, per;                          // ticks a second, 60ths a tick
    int top, live, nsolid;
    bool sealed, paused, once, mapped;      // mapped: the map had a tile at the first tick
    bool fresh, due, freed;                 // some actor is NEW, DUE, GONE
    uint32_t ticks, serial, delivered, unheard, dropped;

    // The level, for one step.
    const uint8_t *cells, *tflags;
    int cw, ch;

    // The fields the step walks, at the front of the world's block.
    int32_t *x, *y, *vx, *vy;
    uint16_t *life, *rides;                 // 60ths left; the solid it stands on
    int8_t *rx, *ry;
    uint8_t *kind, *flag;

    // The rest: this block.
    cold_t *cold;
    look_t *looks;
    uint16_t *solids;                       // the live solid actors, by slot
    uint32_t *pairs, *was;                  // the contacts, this tick's and the last's
    int npairs, nwas, pair_cap;
    uint16_t *gnext;                        // four entries an actor
    uint16_t ghead[GRID_W * GRID_H];
    timer_t_ *timers;                       // by slot, then as made
    int ntimers;
    event_t *queue;
    int nqueue, qi, side, step_who;
    int hi;                                 // the handler row to try next, plus one
    uint32_t pressed[MOY_WORLD_PLAYERS];
    uint8_t sent[MOY_WORLD_SENDS], mail[MOY_WORLD_SENDS];   // names: this tick's, the next step's
    uint8_t nsent, nmail;
    uint16_t first[MOY_WORLD_LAYERS], last[MOY_WORLD_LAYERS];
    name_t names[MOY_WORLD_NAMES];
    int nnames;
    kind_t kinds[MOY_WORLD_KINDS];
    int nkinds;
    handler_t handlers[MOY_WORLD_HANDLERS];
    int nhandlers;
    uint8_t stage[MOY_WE_COUNT];            // the stage's handlers
};

static const char *const EVENTS[MOY_WE_COUNT] = { "start", "timer", "land", "bump", "leave", "touch",
                                                  "untouch", "press", "receive" };
// A bump's sides, by the button of the same name.
enum { LEFT = 0, RIGHT, UP, DOWN };
static const char *const BUTTONS[] = { "left", "right", "up", "down", "a", "b", "run",
                                       "x", "y", "l", "r", "select", "start" };
static const char *const FIELDS[MOY_WF_COUNT] = { "x", "y", "vx", "vy", "tile", "flip", "hidden", "turn",
                                                  "player", "size", "rot", "say", "gravity", "tag", "cx", "cy",
                                                  "live", "solid" };
static const char *const ROTS[] = { "none", "all", "left-right" };

__attribute__((format(printf, 2, 3)))
static int fail(moy_world_t *w, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(w->err, sizeof w->err, fmt, ap);
    va_end(ap);
    return -1;
}

int moy_world_cap(const moy_world_t *w) {
    return w->cap;
}

const char *moy_world_error(const moy_world_t *w) {
    return w->err;
}

static int32_t clamp(int32_t v, int32_t most) {
    return v > most ? most : v < -most ? -most : v;
}

// x / d, down.
static int32_t down(int32_t x, int32_t d) {
    int32_t q = x / d;
    return x % d < 0 ? q - 1 : q;
}

static bool has(const kinds_t *s, int k) {
    return (s->w[k >> 5] >> (k & 31)) & 1u;
}

static void add(kinds_t *s, int k) {
    s->w[k >> 5] |= 1u << (k & 31);
}

static bool any(const kinds_t *s) {
    return (s->w[0] | s->w[1]) != 0u;
}

// -- the context -------------------------------------------------------------

moy_world_t *moy_world_new(const moy_world_cfg_t *c) {
    if (c == NULL || c->actors < 1 || c->actors > MOY_WORLD_ACTORS_MAX || c->events < 1
        || c->events > MOY_WORLD_EVENTS_MAX || c->solid < 0 || c->solid > 7) {
        return NULL;
    }
    size_t n = (size_t)c->actors, pairs = n * 2u, hot = sizeof(moy_world_t);
    size_t cold = hot + n * (4u * sizeof(int32_t) + 2u * sizeof(uint16_t) + 4u), timers = cold + n * sizeof(cold_t), queue, pair, small, looks, all;
    queue = timers + n * sizeof(timer_t_);
    pair = queue + (size_t)c->events * sizeof(event_t);
    pair = (pair + 3u) & ~(size_t)3u;
    small = pair + 2u * pairs * sizeof(uint32_t);
    looks = (small + n * 5u * sizeof(uint16_t) + 3u) & ~(size_t)3u;
    all = looks + n * sizeof(look_t);
    uint8_t *b = moy_kalloc(all, MOY_LIFE_RUN, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
    if (b == NULL) {
        return NULL;
    }
    moy_world_t *w = (moy_world_t *)b;
    w->bytes = (uint32_t)all;
    w->cfg = *c;
    w->cap = c->actors;
    w->bits = 2;                            // with it no handle is 0, 1 or 3
    while ((1 << w->bits) < w->cap) {
        w->bits++;
    }
    w->gens = 1 << (MOY_WORLD_ID_BITS - w->bits);
    w->rate = SECOND;
    w->per = 1;
    w->x = (int32_t *)(b + hot);
    w->y = w->x + n;
    w->vx = w->y + n;
    w->vy = w->vx + n;
    w->life = (uint16_t *)(w->vy + n);
    w->rides = w->life + n;
    w->rx = (int8_t *)(w->rides + n);
    w->ry = w->rx + n;
    w->kind = (uint8_t *)(w->ry + n);
    w->flag = w->kind + n;
    w->cold = (cold_t *)(b + cold);
    w->looks = (look_t *)(b + looks);
    w->timers = (timer_t_ *)(b + timers);
    w->queue = (event_t *)(b + queue);
    w->pairs = (uint32_t *)(b + pair);
    w->was = w->pairs + pairs;
    w->pair_cap = (int)pairs;
    w->solids = (uint16_t *)(b + small);
    w->gnext = w->solids + n;
    memset(w->ghead, 0xff, sizeof w->ghead);
    memset(w->first, 0xff, sizeof w->first);
    memset(w->last, 0xff, sizeof w->last);
    for (size_t i = 0; i < n; i++) {
        w->cold[i].gen = 1;
    }
    return w;
}

void moy_world_free(moy_world_t *w) {
    moy_kfree(w);
}

uint32_t moy_world_bytes(const moy_world_t *w) {
    return w->bytes;
}

// -- names -------------------------------------------------------------------

static int name_find(const moy_world_t *w, const char *s) {
    for (int i = 0; i < w->nnames; i++) {
        if (w->names[i].s[0] == s[0] && strcmp(w->names[i].s, s) == 0) {
            return i;
        }
    }
    return -1;
}

static int name_make(moy_world_t *w, const char *s) {
    int i = name_find(w, s);
    if (i >= 0) {
        return i;
    }
    size_t n = strlen(s);
    if (n >= MOY_WORLD_NAME) {
        return fail(w, "\"%.32s\" is longer than a name's %d letters", s, MOY_WORLD_NAME - 1);
    }
    if (w->nnames >= MOY_WORLD_NAMES) {
        return fail(w, "a world holds at most %d names", MOY_WORLD_NAMES);
    }
    name_t *m = &w->names[w->nnames];
    memcpy(m->s, s, n + 1u);
    m->kind = -1;
    return w->nnames++;
}

// The kinds `s` names, or NULL with the error said.
static const kinds_t *named(moy_world_t *w, const char *s) {
    int i = name_find(w, s);
    if (i < 0 || !any(&w->names[i].kinds)) {
        fail(w, "no kind or group is named \"%.32s\"", s);
        return NULL;
    }
    return &w->names[i].kinds;
}

// -- kinds -------------------------------------------------------------------

static void listen(moy_world_t *w);

static int kind_make(moy_world_t *w, const char *name) {
    int i = name_make(w, name);
    if (i < 0) {
        return -1;
    }
    if (any(&w->names[i].kinds)) {
        return fail(w, "the kind \"%s\" is already a %s", name, w->names[i].kind >= 0 ? "kind" : "group");
    }
    if (w->nkinds >= MOY_WORLD_KINDS) {
        return fail(w, "a world holds at most %d kinds", MOY_WORLD_KINDS);
    }
    int k = w->nkinds++;
    kind_t *d = &w->kinds[k];
    d->name = (uint8_t)i;
    d->w = d->h = CELL;
    d->tile = -1;
    d->tw = d->th = d->scale = 1;
    d->layer = MOY_WORLD_LAYERS / 2;
    w->names[i].kind = (int8_t)k;
    add(&w->names[i].kinds, k);
    return k;
}

int moy_world_kind(moy_world_t *w, const char *name) {
    if (w->sealed) {
        return fail(w, "world.kind(\"%.32s\"): kinds are made before the first tick", name);
    }
    return kind_make(w, name);
}

int moy_world_kinds(const moy_world_t *w) {
    return w->nkinds;
}

const char *moy_world_kind_name(const moy_world_t *w, int k) {
    return w->names[w->kinds[k].name].s;
}

// A whole number of `v` within lo..hi into `*out`.
static bool whole(const moy_wval_t *v, int lo, int hi, int *out) {
    if (v->t != MOY_WV_INT || v->i < lo || v->i > hi) {
        return false;
    }
    *out = v->i;
    return true;
}

// The rot a value names, or -1.
static int rot_of(const moy_wval_t *v) {
    for (int i = 0; v->t == MOY_WV_TEXT && i < (int)(sizeof ROTS / sizeof *ROTS); i++) {
        if (strcmp(v->s, ROTS[i]) == 0) {
            return i;
        }
    }
    return -1;
}

int moy_world_kind_set(moy_world_t *w, int kind, const char *p, const moy_wval_t *v) {
    kind_t *d = &w->kinds[kind];
    const char *want;
    int i = 0;
    int32_t u = 0;
    bool num = (v->t == MOY_WV_INT || v->t == MOY_WV_NUM) && moy_world_units(v, &u);
#define TAKE(name, ok, words, body) \
    if (strcmp(p, name) == 0) { want = words; if (ok) { body; return 1; } goto refused; }
    TAKE("body", v->t == MOY_WV_TEXT && (strcmp(v->s, "character") == 0 || strcmp(v->s, "area") == 0),
         "\"character\" or \"area\"", d->body = v->s[0] == 'a' ? AREA : CHARACTER)
    TAKE("w", num && u > 0 && u <= 512 * ONE, "a number of pixels up to 512", d->w = u)
    TAKE("h", num && u > 0 && u <= 512 * ONE, "a number of pixels up to 512", d->h = u)
    TAKE("solid", v->t == MOY_WV_BOOL || (v->t == MOY_WV_TEXT && strcmp(v->s, "tile") == 0),
         "true, false or \"tile\"", (d->as_tile = v->t == MOY_WV_TEXT, d->solid = !d->as_tile && v->i != 0))
    TAKE("rot", (i = rot_of(v)) >= 0, "\"none\", \"all\" or \"left-right\"", d->rot = (uint8_t)i)
    TAKE("gravity", num && u >= -8192 * ONE && u <= 8192 * ONE, "pixels a second a second, up to 8192",
         (d->gravity = u, d->falls = true))
    TAKE("tile", whole(v, -1, 511, &i), "a sheet tile, 0 to 511", d->tile = (int16_t)i)
    TAKE("tw", whole(v, 1, 16, &i), "1 to 16 tiles", d->tw = (uint8_t)i)
    TAKE("th", whole(v, 1, 16, &i), "1 to 16 tiles", d->th = (uint8_t)i)
    TAKE("scale", whole(v, 1, 16, &i), "a whole number, 1 to 16", d->scale = (uint8_t)i)
    TAKE("ox", whole(v, -512, 512, &i), "whole pixels up to 512", d->ox = (int16_t)i)
    TAKE("oy", whole(v, -512, 512, &i), "whole pixels up to 512", d->oy = (int16_t)i)
    TAKE("layer", whole(v, -MOY_WORLD_LAYERS / 2, MOY_WORLD_LAYERS / 2 - 1, &i), "-8 to 7",
         d->layer = (uint8_t)(i + MOY_WORLD_LAYERS / 2))
    TAKE("life", num && u > 0 && u <= LIFE_MAX * ONE, "seconds, up to 1000",
         d->life = v->t == MOY_WV_INT ? (float)v->i : v->f)
    TAKE("leave", v->t == MOY_WV_TEXT && (strcmp(v->s, "remove") == 0 || strcmp(v->s, "event") == 0),
         "\"remove\" or \"event\"", d->leave = v->s[0] == 'r' ? LEAVE_REMOVE : LEAVE_EVENT)
#undef TAKE
    if (strcmp(p, "groups") == 0) {         // one group a call
        want = "a list of names";
        if (v->t != MOY_WV_TEXT) {
            goto refused;
        }
        i = name_make(w, v->s);
        if (i < 0) {
            return -1;
        }
        if (w->names[i].kind >= 0 || strcmp(v->s, "stage") == 0) {
            return fail(w, "the group \"%s\" of \"%s\" is already a kind", v->s, moy_world_kind_name(w, kind));
        }
        if (d->ngroups >= MOY_WORLD_GROUPS) {
            return fail(w, "\"%s\" is in more than %d groups", moy_world_kind_name(w, kind), MOY_WORLD_GROUPS);
        }
        if (!has(&w->names[i].kinds, kind)) {
            d->group[d->ngroups++] = (uint8_t)i;
            add(&w->names[i].kinds, kind);
        }
        return 1;
    }
    if (moy_world_field(p) >= 0) {
        return fail(w, "world.kind(\"%s\"): %s is an actor's, given to spawn", moy_world_kind_name(w, kind), p);
    }
    return 0;
refused:
    return fail(w, "world.kind(\"%s\"): %s takes %s", moy_world_kind_name(w, kind), p, want);
}

int moy_world_kind_none(moy_world_t *w, int kind, const char *p) {
    return fail(w, "world.kind(\"%s\"): no prop is named \"%.24s\"", moy_world_kind_name(w, kind), p);
}

int moy_world_kind_done(moy_world_t *w, int kind) {
    kind_t *d = &w->kinds[kind];
    if ((d->solid || d->as_tile) && d->body == AREA) {
        return fail(w, "world.kind(\"%s\"): an area never blocks, so it is not solid", moy_world_kind_name(w, kind));
    }
    if (d->falls && d->gravity != 0 && !w->cfg.side) {
        return fail(w, "world.kind(\"%s\"): gravity needs the world's \"view\": \"side\"",
                    moy_world_kind_name(w, kind));
    }
    if (!d->falls && w->cfg.side && d->body == CHARACTER) {
        d->gravity = FALL;
    }
    return 0;
}

// -- values ------------------------------------------------------------------

bool moy_world_units(const moy_wval_t *v, int32_t *out) {
    if (v->t == MOY_WV_INT || v->t == MOY_WV_BOOL) {
        int32_t i = clamp(v->i, FAR_AWAY / ONE);
        *out = i * ONE;
        return true;
    }
    float f = v->f;
    if (v->t != MOY_WV_NUM || f != f) {
        return false;
    }
    if (f >= (float)(FAR_AWAY / ONE) || f <= -(float)(FAR_AWAY / ONE)) {
        *out = f > 0 ? FAR_AWAY : -FAR_AWAY;
        return true;
    }
    f *= (float)ONE;                        // exact: a power of two
    int32_t i = (int32_t)f;
    float r = f - (float)i;
    *out = r >= 0.5f ? i + 1 : r <= -0.5f ? i - 1 : i;
    return true;
}

int moy_world_field(const char *name) {
    for (int i = 0; i < MOY_WF_COUNT; i++) {
        if (FIELDS[i][0] == name[0] && strcmp(FIELDS[i], name) == 0) {
            return i;
        }
    }
    return -1;
}

int moy_world_button(const char *name) {
    for (int i = 0; i < (int)(sizeof BUTTONS / sizeof *BUTTONS); i++) {
        if (strcmp(BUTTONS[i], name) == 0) {
            return i;
        }
    }
    return -1;
}

// -- handles -----------------------------------------------------------------

static moy_actor_t handle(const moy_world_t *w, int slot) {
    return ((uint32_t)w->cold[slot].gen << w->bits) | (uint32_t)slot;
}

int moy_world_slot_of(const moy_world_t *w, moy_actor_t a) {
    return (int)(a & ((1u << w->bits) - 1u));
}

int moy_world_slot(const moy_world_t *w, moy_actor_t a) {
    int s = moy_world_slot_of(w, a);
    return s < w->top && (w->flag[s] & LIVE) && w->cold[s].gen == a >> w->bits ? s : -1;
}

int moy_world_ghost(const moy_world_t *w, moy_actor_t a) {
    int s = moy_world_slot_of(w, a);
    return a != 0u && s < w->cap && (w->flag[s] & (LIVE | GONE)) && handle(w, s) == a ? s : -1;
}

moy_actor_t moy_world_at(const moy_world_t *w, int s) {
    return s >= 0 && s < w->top && (w->flag[s] & LIVE) ? handle(w, s) : 0u;
}

int moy_world_slot_kind(const moy_world_t *w, int s) {
    return w->kind[s];
}

int moy_world_top(const moy_world_t *w) {
    return w->top;
}

static void number(moy_wval_t *o, int32_t units) {
    o->t = MOY_WV_NUM;
    o->f = (float)units / (float)ONE;
}

void moy_world_get(const moy_world_t *w, int s, int field, moy_wval_t *o) {
    const cold_t *c = &w->cold[s];
    o->t = MOY_WV_INT;
    switch (field) {
        case MOY_WF_X: number(o, w->x[s]); return;
        case MOY_WF_Y: number(o, w->y[s]); return;
        case MOY_WF_VX: number(o, w->vx[s]); return;
        case MOY_WF_VY: number(o, w->vy[s]); return;
        case MOY_WF_SIZE: number(o, w->looks[s].size); return;
        case MOY_WF_GRAVITY: number(o, c->gravity); return;
        case MOY_WF_ROT: o->t = MOY_WV_TEXT; o->s = ROTS[c->rot]; return;
        case MOY_WF_SAY: o->t = w->looks[s].say[0] ? MOY_WV_TEXT : MOY_WV_NONE; o->s = w->looks[s].say; return;
        case MOY_WF_SOLID: o->t = MOY_WV_BOOL; o->i = w->kinds[w->kind[s]].solid; return;
        case MOY_WF_TILE: o->i = c->tile; return;
        case MOY_WF_FLIP: o->i = c->flip; return;
        case MOY_WF_HIDDEN: o->t = MOY_WV_BOOL; o->i = (w->flag[s] & HIDDEN) != 0; return;
        case MOY_WF_TURN: number(o, (int32_t)c->turn * (ONE / DEGREE)); return;
        case MOY_WF_PLAYER: o->i = c->player; return;
        case MOY_WF_TAG: o->t = MOY_WV_TEXT; o->s = moy_world_kind_name(w, w->kind[s]); return;
        case MOY_WF_CX: o->i = down(w->x[s], CELL); return;
        case MOY_WF_CY: o->i = down(w->y[s], CELL); return;
        case MOY_WF_LIVE: o->t = MOY_WV_BOOL; o->i = 1; return;
        default: o->t = MOY_WV_NONE; return;
    }
}

// A place written further than PLACED away is where the script put the actor,
// not where it went: it has not left the bounds, and is outside them until it
// comes in.
static void put_at(moy_world_t *w, int s, int32_t *at, int32_t to) {
    int64_t d = (int64_t)to - *at;
    if (d > PLACED || d < -PLACED) {
        w->flag[s] = (uint8_t)(w->flag[s] & ~INSIDE);
    }
    *at = to;
}

static void point(cold_t *c, int32_t t) {
    c->turn = (uint16_t)(t - down(t, ALL_WAYS * DEGREE) * ALL_WAYS * DEGREE);
    c->turned = 1;
}

// Whether the draw has more to do for `s` than its tiles as they are.
static void looked(moy_world_t *w, int s) {
    const look_t *k = &w->looks[s];
    bool any = w->cold[s].rot != ROT_NONE || k->say[0] != 0 || k->size != 100 * ONE;
    w->flag[s] = (uint8_t)(any ? w->flag[s] | LOOKS : w->flag[s] & ~LOOKS);
}

// The ten letters a speech shows, as whole letters of UTF-8 that fit.
static void speech(char *to, const char *s) {
    int n = 0, letters = 0;
    while (s[n] != 0) {
        int more = n + 1;
        while (((uint8_t)s[more] & 0xc0u) == 0x80u) {
            more++;
        }
        if (++letters > 10 || more >= MOY_WORLD_SAY) {
            break;
        }
        n = more;
    }
    memcpy(to, s, (size_t)n);
    to[n] = 0;
}

static void solid_out(moy_world_t *w, int s) {
    int i = 0;
    while (w->solids[i] != s) {
        i++;
    }
    for (w->nsolid--; i < w->nsolid; i++) {
        w->solids[i] = w->solids[i + 1];
    }
}

static void solid_in(moy_world_t *w, int s) {
    int i = w->nsolid++;
    for (; i > 0 && w->solids[i - 1] > s; i--) {
        w->solids[i] = w->solids[i - 1];
    }
    w->solids[i] = (uint16_t)s;
}

// The tile of actor `s`. The first of a kind that is solid as its tile is
// says what the kind is, while it is there alone and new.
static void picture(moy_world_t *w, int s, int tile) {
    kind_t *d = &w->kinds[w->kind[s]];
    w->cold[s].tile = (int16_t)(tile >= 0 && tile < 512 ? tile : -1);
    if (d->as_tile && d->count == 1 && (w->flag[s] & NEW)) {
        uint8_t is = w->tflags != NULL && w->cold[s].tile >= 0 && ((w->tflags[tile] >> w->cfg.solid) & 1);
        if (is != d->solid) {
            d->solid = is;
            (is ? solid_in : solid_out)(w, s);
        }
    }
}

int moy_world_set(moy_world_t *w, int s, int field, const moy_wval_t *v) {
    cold_t *c = &w->cold[s];
    int32_t u;
    int i;
    if (field == MOY_WF_HIDDEN) {
        if (v->t != MOY_WV_BOOL) {
            return fail(w, "hidden takes true or false");
        }
        w->flag[s] = (uint8_t)(v->i ? w->flag[s] | HIDDEN : w->flag[s] & ~HIDDEN);
        return 0;
    }
    if (field == MOY_WF_ROT) {
        i = rot_of(v);
        if (i < 0) {
            return fail(w, "rot takes \"none\", \"all\" or \"left-right\"");
        }
        c->rot = (uint8_t)i;
        looked(w, s);
        return 0;
    }
    if (field == MOY_WF_SAY) {
        if (v->t != MOY_WV_TEXT && v->t != MOY_WV_NONE) {
            return fail(w, "say takes a text");
        }
        speech(w->looks[s].say, v->t == MOY_WV_TEXT ? v->s : "");
        looked(w, s);
        return 0;
    }
    if (field >= MOY_WF_TAG) {
        return fail(w, "an actor's %s is only read", FIELDS[field]);
    }
    if ((v->t != MOY_WV_INT && v->t != MOY_WV_NUM) || !moy_world_units(v, &u)) {
        return fail(w, "%s takes a number", FIELDS[field]);
    }
    i = down(u, ONE);
    switch (field) {
        case MOY_WF_X: put_at(w, s, &w->x[s], u); return 0;
        case MOY_WF_Y: put_at(w, s, &w->y[s], u); return 0;
        case MOY_WF_VX: w->vx[s] = clamp(u, FASTEST); return 0;
        case MOY_WF_VY: w->vy[s] = clamp(u, FASTEST); return 0;
        case MOY_WF_TILE: picture(w, s, i); return 0;
        case MOY_WF_FLIP: c->flip = (uint8_t)(i & 3); return 0;
        case MOY_WF_TURN: point(c, down(u, ONE / DEGREE)); return 0;
        case MOY_WF_SIZE: w->looks[s].size = u; looked(w, s); return 0;
        case MOY_WF_GRAVITY:
            if (u != 0 && !w->cfg.side) {
                return fail(w, "gravity needs the world's \"view\": \"side\"");
            }
            c->gravity = clamp(u, 8192 * ONE);
            return 0;
        default:
            if (i < 0 || i >= MOY_WORLD_PLAYERS) {
                return fail(w, "player takes 0 to %d", MOY_WORLD_PLAYERS - 1);
            }
            c->player = (uint8_t)i;
            return 0;
    }
}

// -- spawn and remove --------------------------------------------------------

static int32_t ticks_of(const moy_world_t *w, float secs) {
    int32_t n = (int32_t)(secs * (float)w->rate + 0.5f);
    return (n < 1 ? 1 : n) * w->per;
}

static int full(moy_world_t *w, const char *kind) {
    int most = 0;
    for (int k = 1; k < w->nkinds; k++) {
        if (w->kinds[k].count > w->kinds[most].count) {
            most = k;
        }
    }
    if (w->live < w->cap && !w->freed) {
        return fail(w, "spawn(\"%s\"): this run has spawned all the actors it can", kind);
    }
    return fail(w, "spawn(\"%s\"): the world holds at most %d actors, and %d are \"%s\"", kind, w->cap,
                w->kinds[most].count, moy_world_kind_name(w, most));
}

static void free_slots(moy_world_t *w);

static moy_actor_t make(moy_world_t *w, int k, int32_t x, int32_t y) {
    const kind_t *d = &w->kinds[k];
    int s = 0;
    while (s < w->top && (w->flag[s] & (LIVE | GONE) || w->cold[s].gen >= w->gens)) {
        s++;
    }
    if (s >= w->cap) {
        if (w->freed && w->qi >= w->nqueue) {   // no event waits for one that went
            free_slots(w);
            return make(w, k, x, y);
        }
        full(w, moy_world_kind_name(w, k));
        return 0u;
    }
    if (s >= w->top) {
        w->top = s + 1;
    }
    cold_t *c = &w->cold[s];
    w->x[s] = x;
    w->y[s] = y;
    w->vx[s] = w->vy[s] = 0;
    w->rx[s] = w->ry[s] = 0;
    w->life[s] = (uint16_t)(d->life > 0.0f ? ticks_of(w, d->life) : 0);
    w->rides[s] = NONE;
    w->kind[s] = (uint8_t)k;
    w->flag[s] = LIVE | NEW;
    w->fresh = true;
    c->serial = w->serial++;
    c->gravity = d->gravity;
    c->turn = 90 * DEGREE;
    c->flip = c->player = c->turned = 0;
    c->rot = d->rot;
    w->looks[s] = (look_t){ .size = 100 * ONE };
    looked(w, s);
    c->stops = FIRST;
    c->next = NONE;
    c->prev = w->last[d->layer];
    if (c->prev == NONE) {
        w->first[d->layer] = (uint16_t)s;
    } else {
        w->cold[c->prev].next = (uint16_t)s;
    }
    w->last[d->layer] = (uint16_t)s;
    w->kinds[k].count++;
    w->live++;
    if (d->solid) {
        solid_in(w, s);
    }
    picture(w, s, d->tile);
    return handle(w, s);
}

moy_actor_t moy_world_spawn(moy_world_t *w, const char *kind, int32_t x, int32_t y) {
    int i = name_find(w, kind);
    if (i < 0 || w->names[i].kind < 0) {
        fail(w, "spawn: no kind is named \"%.32s\"", kind);
        return 0u;
    }
    return make(w, w->names[i].kind, x, y);
}

moy_actor_t moy_world_place(moy_world_t *w, const char *tag, int32_t x, int32_t y, int tile, int flip) {
    int i = name_find(w, tag), k = i >= 0 ? w->names[i].kind : -1;
    if (k < 0) {
        k = kind_make(w, tag);
        if (k < 0) {
            return 0u;
        }
        w->kinds[k].as_tile = true;
        if (w->sealed) {
            listen(w);
        }
    }
    moy_actor_t a = make(w, k, x, y);
    if (a == 0u && w->live >= w->cap) {
        fail(w, w->cap >= MOY_WORLD_ACTORS_MAX ? "this level has more than %d things: take some out"
                : "this level has more than %d things: take some out, or let the game hold more "
                  "(\"world\": {\"actors\": 1024} in its manifest)", w->cap);
    }
    if (a != 0u) {
        cold_t *c = &w->cold[moy_world_slot_of(w, a)];
        if (tile != 0 || c->tile < 0) {
            picture(w, moy_world_slot_of(w, a), tile);
        }
        c->flip = (uint8_t)(flip & 3);
    }
    return a;
}

static void drop_timers(moy_world_t *w, int slot) {
    int n = 0;
    for (int i = 0; i < w->ntimers; i++) {
        if (w->timers[i].slot != slot) {
            w->timers[n++] = w->timers[i];
        }
    }
    w->ntimers = n;
}

static void drop(moy_world_t *w, int s) {
    kind_t *d = &w->kinds[w->kind[s]];
    cold_t *c = &w->cold[s];
    w->flag[s] = GONE;
    w->freed = true;
    if (c->prev == NONE) {
        w->first[d->layer] = c->next;
    } else {
        w->cold[c->prev].next = c->next;
    }
    if (c->next == NONE) {
        w->last[d->layer] = c->prev;
    } else {
        w->cold[c->next].prev = c->prev;
    }
    d->count--;
    w->live--;
    if (d->solid) {
        solid_out(w, s);
    }
    drop_timers(w, s);
}

void moy_world_remove(moy_world_t *w, moy_actor_t a) {
    int s = moy_world_slot(w, a);
    if (s >= 0) {
        drop(w, s);
    }
}

// The slots of the actors removed made free, and what names them forgotten.
static void free_slots(moy_world_t *w) {
    if (!w->freed) {
        return;
    }
    w->freed = false;
    for (int s = 0; s < w->top; s++) {
        if (w->flag[s] & GONE) {
            w->flag[s] = 0;
            w->cold[s].gen++;
        } else if (w->rides[s] != NONE && !(w->flag[w->rides[s]] & LIVE)) {
            w->rides[s] = NONE;
        }
    }
    int n = 0;
    for (int i = 0; i < w->nwas; i++) {
        uint32_t p = w->was[i];
        if ((w->flag[p >> 16] & LIVE) && (w->flag[p & 0xffffu] & LIVE)) {
            w->was[n++] = p;
        }
    }
    w->nwas = n;
    while (w->top > 0 && !(w->flag[w->top - 1] & LIVE) && w->cold[w->top - 1].gen < w->gens) {
        w->top--;
    }
}

void moy_world_reset(moy_world_t *w) {
    w->ntimers = 0;
    for (int s = 0; s < w->top; s++) {
        if (w->flag[s] & LIVE) {
            drop(w, s);
        }
    }
    w->nqueue = w->qi = 0;
    w->nwas = 0;
}

// -- motion ------------------------------------------------------------------

// Whether cells (c, r0..r1) along `axis` hold a wall: a column of the map for
// x (axis 0), a row for y.
static bool wall(const moy_world_t *w, int axis, int c, int r0, int r1) {
    if (c < 0 || c >= (axis ? w->ch : w->cw)) {
        return false;
    }
    int most = axis ? w->cw : w->ch;
    r0 = r0 < 0 ? 0 : r0;
    r1 = r1 >= most ? most - 1 : r1;
    const uint8_t *p = axis ? w->cells + c * w->cw + r0 : w->cells + r0 * w->cw + c;
    int by = axis ? 1 : w->cw;
    for (; r0 <= r1; r0++, p += by) {
        if (*p && ((w->tflags[*p - 1] >> w->cfg.solid) & 1)) {
            return true;
        }
    }
    return false;
}

// Whether `a` may push `b` along `axis` by `d`: anything that is not solid,
// what stands on it, and a solid one sideways (in a top view, any way).
static bool pushes(const moy_world_t *w, int a, int b, int axis) {
    return !w->kinds[w->kind[b]].solid || w->rides[b] == a || axis == 0 || !w->cfg.side;
}

// Whether `a` and `b` are pieces of one platform: solid ones of a kind that
// nothing pulls, in a side view, which take no notice of each other.
static bool pieces(const moy_world_t *w, int a, int b) {
    return w->kind[a] == w->kind[b] && w->cfg.side && w->cold[a].gravity == 0 && w->cold[b].gravity == 0;
}

// Actor `a` taken `d` units along `axis`, a cell at most, to the first thing
// that stops it: a wall, or a solid actor it cannot push. A solid one pushes
// the characters it walks into and carries what stands on it. What it
// overlaps already does not stop it. The units it went.
static int32_t go(moy_world_t *w, int a, int axis, int32_t d, int deep) {
    const kind_t *k = &w->kinds[w->kind[a]];
    int32_t *pos = axis ? w->y : w->x, *off = axis ? w->x : w->y;
    int32_t size = axis ? k->h : k->w, side = axis ? k->w : k->h;
    int32_t p = pos[a], q = off[a], to = clamp(p + d, FAR_AWAY);
    if (k->body == CHARACTER) {
        if (w->cells != NULL) {
            int32_t lead = d > 0 ? size - 1 : 0;
            int c = down(p + lead, CELL), end = down(to + lead, CELL), by = d > 0 ? 1 : -1;
            int r0 = down(q, CELL), r1 = down(q + side - 1, CELL);
            while (c != end) {
                c += by;
                if (wall(w, axis, c, r0, r1)) {
                    to = d > 0 ? c * CELL - size : (c + 1) * CELL;
                    break;
                }
            }
        }
        // A solid one meets every character, any other the solid ones alone;
        // first those it cannot push, which shorten the way for the rest.
        int n = k->solid ? w->top : w->nsolid;
        for (int push = 0; push <= k->solid; push++) {
            for (int i = 0; i < n; i++) {
                int b = k->solid ? i : w->solids[i];
                const kind_t *o = &w->kinds[w->kind[b]];
                if (b == a || !(w->flag[b] & LIVE) || o->body != CHARACTER || (k->solid && pieces(w, a, b))) {
                    continue;
                }
                bool may = k->solid && deep < PUSHES && pushes(w, a, b, axis);
                int32_t bs = axis ? o->h : o->w, bq = off[b];
                if (may != (push == 1) || q >= bq + (axis ? o->w : o->h) || bq >= q + side) {
                    continue;
                }
                if (d > 0 ? pos[b] < p + size || pos[b] >= to + size : pos[b] + bs > p || pos[b] + bs <= to) {
                    continue;
                }
                if (may) {
                    go(w, b, axis, d > 0 ? to + size - pos[b] : to - pos[b] - bs, deep + 1);
                }
                int32_t stop = d > 0 ? pos[b] - size : pos[b] + bs;
                if (d > 0 ? stop < to : stop > to) {
                    to = stop;
                }
            }
        }
    }
    pos[a] = to;
    d = to - p;
    if (k->solid && d != 0 && deep < PUSHES && !(axis && d < 0)) {   // up, it pushed them
        for (int b = 0; b < w->top; b++) {
            if (w->rides[b] == a && (w->flag[b] & LIVE)) {
                go(w, b, axis, d, deep + 1);
            }
        }
    }
    return d;
}

// `a` moved by dx, dy in steps of a cell at most, x then y: the axes that
// something stopped it on, 1 x and 2 y.
static int slide(moy_world_t *w, int a, int32_t dx, int32_t dy) {
    int32_t ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
    int n = (int)(((ax > ay ? ax : ay) + CELL - 1) / CELL), hit = 0;
    int32_t gx = 0, gy = 0;
    for (int i = 1; i <= n; i++) {
        int32_t sx = dx * i / n, sy = dy * i / n;
        if (sx != gx && !(hit & 1) && go(w, a, 0, sx - gx, 0) != sx - gx) {
            hit |= 1;
        }
        if (sy != gy && !(hit & 2) && go(w, a, 1, sy - gy, 0) != sy - gy) {
            hit |= 2;
        }
        gx = sx;
        gy = sy;
    }
    return hit;
}

// Whether something solid is right under `a`, and the actor it is.
static bool stands(const moy_world_t *w, int a, uint16_t *on) {
    const kind_t *k = &w->kinds[w->kind[a]];
    int32_t x = w->x[a], foot = w->y[a] + k->h;
    *on = NONE;
    for (int i = 0; i < w->nsolid; i++) {
        int b = w->solids[i];
        if (b != a && w->y[b] == foot && x < w->x[b] + w->kinds[w->kind[b]].w && w->x[b] < x + k->w) {
            *on = (uint16_t)b;
            return true;
        }
    }
    return w->cells != NULL && foot % CELL == 0
        && wall(w, 1, down(foot, CELL), down(x, CELL), down(x + k->w - 1, CELL));
}

// One axis' velocity over a tick, its remainder carried: the units to go.
static int32_t share(const moy_world_t *w, int32_t v, int8_t *rem) {
    int32_t t = v + *rem, d = t / w->rate;
    *rem = (int8_t)(t - d * w->rate);
    return d;
}

// One actor's move: the sides something stopped it on, 1 << each.
static uint8_t motion(moy_world_t *w, int s) {
    const kind_t *k = &w->kinds[w->kind[s]];
    int32_t v = w->vy[s], gravity = w->cold[s].gravity, fell = gravity / w->rate;
    if (fell != 0) {
        w->vy[s] = clamp(v + fell, FASTEST);
        v = w->vy[s] - fell / 2;            // the tick's middle: a jump is as high at 30 as at 60
    }
    int32_t dx = share(w, w->vx[s], &w->rx[s]), dy = share(w, v, &w->ry[s]);
    if (k->body == AREA) {
        w->x[s] = clamp(w->x[s] + dx, FAR_AWAY);
        w->y[s] = clamp(w->y[s] + dy, FAR_AWAY);
        return 0;
    }
    int hit = dx | dy ? slide(w, s, dx, dy) : 0;
    uint8_t stops = 0;
    if (hit & 1) {
        stops |= (uint8_t)(1u << (dx > 0 ? RIGHT : LEFT));
        w->vx[s] = 0;
        w->rx[s] = 0;
    }
    if (hit & 2) {
        stops |= (uint8_t)(dy < 0 ? 1u << UP : gravity > 0 ? 0u : 1u << DOWN);  // a floor is `land`'s
        w->vy[s] = 0;
        w->ry[s] = 0;
    }
    if (gravity > 0) {
        bool on = w->vy[s] >= 0 && stands(w, s, &w->rides[s]);
        if (on) {
            w->vy[s] = 0;
            w->ry[s] = 0;
        } else {
            w->rides[s] = NONE;
        }
        w->flag[s] = (uint8_t)(on ? w->flag[s] | FLOOR : w->flag[s] & ~FLOOR);
    } else if (w->flag[s] & FLOOR) {        // it stood when its gravity was taken off
        w->rides[s] = NONE;
        w->flag[s] = (uint8_t)(w->flag[s] & ~FLOOR);
    }
    return stops;
}

void moy_world_move(moy_world_t *w, moy_actor_t a, int32_t dx, int32_t dy) {
    int s = moy_world_slot(w, a);
    if (s >= 0) {
        slide(w, s, clamp(dx, FASTEST), clamp(dy, FASTEST));
    }
}

// sin of 0..90 degrees, times 16384.
static const int16_t SIN[91] = {
    0, 286, 572, 857, 1143, 1428, 1713, 1997, 2280, 2563, 2845, 3126, 3406, 3686, 3964, 4240, 4516, 4790,
    5063, 5334, 5604, 5872, 6138, 6402, 6664, 6924, 7182, 7438, 7692, 7943, 8192, 8438, 8682, 8923, 9162,
    9397, 9630, 9860, 10087, 10311, 10531, 10749, 10963, 11174, 11381, 11585, 11786, 11982, 12176, 12365,
    12551, 12733, 12911, 13085, 13255, 13421, 13583, 13741, 13894, 14044, 14189, 14330, 14466, 14598,
    14726, 14849, 14968, 15082, 15191, 15296, 15396, 15491, 15582, 15668, 15749, 15826, 15897, 15964,
    16026, 16083, 16135, 16182, 16225, 16262, 16294, 16322, 16344, 16362, 16374, 16382, 16384,
};

static int32_t sine(int deg) {              // 0..449
    deg %= ALL_WAYS;
    int32_t v = SIN[deg % 180 <= 90 ? deg % 180 : 180 - deg % 180];
    return deg < 180 ? v : -v;
}

static int32_t sine_at(int32_t t) {         // of a turn's units
    int32_t a = sine(t / DEGREE);
    return a + (sine(t / DEGREE + 1) - a) * (t % DEGREE) / DEGREE;
}

static int32_t scaled(int32_t n, int32_t s) {
    int64_t v = (int64_t)n * s;
    return (int32_t)(v < 0 ? -((-v + 8192) >> 14) : (v + 8192) >> 14);
}

// A turn is 360 degrees, clockwise: 0 is up and 90 right, as in Blocks.
void moy_world_forward(moy_world_t *w, moy_actor_t a, int32_t n) {
    int s = moy_world_slot(w, a);
    if (s >= 0) {
        int32_t t = w->cold[s].turn;
        n = clamp(n, FASTEST);
        slide(w, s, scaled(n, sine_at(t)), -scaled(n, sine_at(t + 90 * DEGREE)));
    }
}

void moy_world_turn(moy_world_t *w, moy_actor_t a, int32_t by) {
    int s = moy_world_slot(w, a);
    if (s >= 0) {
        point(&w->cold[s], w->cold[s].turn + down(by, ONE / DEGREE) % (ALL_WAYS * DEGREE));
    }
}

static int32_t mid_x(const moy_world_t *w, int s) {
    return w->x[s] + w->kinds[w->kind[s]].w / 2;
}

static int32_t mid_y(const moy_world_t *w, int s) {
    return w->y[s] + w->kinds[w->kind[s]].h / 2;
}

void moy_world_face(moy_world_t *w, moy_actor_t a, moy_actor_t to) {
    int s = moy_world_slot(w, a), o = moy_world_slot(w, to);
    if (s < 0 || o < 0) {
        return;
    }
    int64_t dx = (int64_t)mid_x(w, o) - mid_x(w, s), dy = (int64_t)mid_y(w, o) - mid_y(w, s);
    int64_t ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
    if (ax == 0 && ay == 0) {
        return;
    }
    // The angle from straight up or down whose tangent is ax / ay: the last
    // degree not past it, or the next where that is nearer.
    int lo = 0, hi = 90;
    while (lo < hi) {
        int m = (lo + hi + 1) / 2;
        if (SIN[m] * ay <= SIN[90 - m] * ax) {
            lo = m;
        } else {
            hi = m - 1;
        }
    }
    if (lo < 90 && SIN[lo + 1] * ay - SIN[89 - lo] * ax < SIN[90 - lo] * ax - SIN[lo] * ay) {
        lo++;
    }
    int t = dy <= 0 ? (dx >= 0 ? lo : 360 - lo) : (dx >= 0 ? 180 - lo : 180 + lo);
    point(&w->cold[s], t * DEGREE);
}

// -- queries -----------------------------------------------------------------

int moy_world_count(moy_world_t *w, const char *kind) {
    const kinds_t *in = named(w, kind);
    if (in == NULL) {
        return -1;
    }
    int n = 0;
    for (int k = 0; k < w->nkinds; k++) {
        n += has(in, k) ? w->kinds[k].count : 0;
    }
    return n;
}

// Two boxes touch where they overlap, or meet along an edge where either is
// solid: a character never gets into a solid one, it lands on it.
static bool meet(const moy_world_t *w, int a, int b) {
    const kind_t *k = &w->kinds[w->kind[a]], *o = &w->kinds[w->kind[b]];
    int32_t ax = w->x[a], ay = w->y[a], bx = w->x[b], by = w->y[b];
    int32_t r = ax + k->w < bx + o->w ? ax + k->w : bx + o->w;
    int32_t u = ay + k->h < by + o->h ? ay + k->h : by + o->h;
    r -= ax > bx ? ax : bx;
    u -= ay > by ? ay : by;
    if (k->solid || o->solid) {
        return r >= 0 && u >= 0 && (r > 0 || u > 0);
    }
    return r > 0 && u > 0;
}

bool moy_world_overlap(const moy_world_t *w, moy_actor_t a, moy_actor_t b) {
    int s = moy_world_slot(w, a), o = moy_world_slot(w, b);
    return s >= 0 && o >= 0 && s != o && meet(w, s, o);
}

int moy_world_touching(moy_world_t *w, moy_actor_t a, const char *kind, moy_actor_t *other) {
    const kinds_t *in = named(w, kind);
    int s = moy_world_slot(w, a);
    *other = 0u;
    if (in == NULL) {
        return -1;
    }
    for (int o = 0; s >= 0 && o < w->top; o++) {
        if ((w->flag[o] & LIVE) && o != s && has(in, w->kind[o]) && meet(w, s, o)) {
            *other = handle(w, o);
            break;
        }
    }
    return 0;
}

// The square of the distance between two actors' middles.
static uint64_t apart(const moy_world_t *w, int a, int b) {
    int64_t dx = (int64_t)mid_x(w, a) - mid_x(w, b), dy = (int64_t)mid_y(w, a) - mid_y(w, b);
    return (uint64_t)(dx * dx) + (uint64_t)(dy * dy);
}

int moy_world_nearest(moy_world_t *w, moy_actor_t a, const char *kind, int32_t r, moy_actor_t *other) {
    const kinds_t *in = named(w, kind);
    int s = moy_world_slot(w, a);
    *other = 0u;
    if (in == NULL) {
        return -1;
    }
    if (s < 0 || r < 0) {
        return 0;
    }
    uint64_t best = (uint64_t)r * (uint64_t)r + 1u;
    for (int o = 0; o < w->top; o++) {
        if ((w->flag[o] & LIVE) && o != s && has(in, w->kind[o])) {
            uint64_t d = apart(w, s, o);
            if (d < best) {
                best = d;
                *other = handle(w, o);
            }
        }
    }
    return 0;
}

bool moy_world_on_floor(const moy_world_t *w, moy_actor_t a) {
    int s = moy_world_slot(w, a);
    return s >= 0 && (w->flag[s] & FLOOR);
}

// Where the segment from p by d enters lo..hi on one axis and leaves it, as
// 1/65536ths of it, narrowing *in and *out; false where it never does.
static bool enters(int32_t p, int32_t d, int32_t lo, int32_t hi, int32_t *in, int32_t *out) {
    if (d == 0) {
        return p >= lo && p < hi;
    }
    int64_t a = ((int64_t)lo - p) * 65536 / d, b = ((int64_t)hi - p) * 65536 / d;
    if (a > b) {
        int64_t t = a;
        a = b;
        b = t;
    }
    *in = a > *in ? (a > 65537 ? 65537 : (int32_t)a) : *in;
    *out = b < *out ? (b < -1 ? -1 : (int32_t)b) : *out;
    return *in <= *out;
}

// What is solid at x, y: an actor (but `skip`, or one of kind `but`), else
// a wall.
static int solid_at(const moy_world_t *w, int32_t x, int32_t y, int skip, int but) {
    for (int i = 0; i < w->nsolid; i++) {
        int s = w->solids[i];
        const kind_t *k = &w->kinds[w->kind[s]];
        if (s != skip && w->kind[s] != but && x >= w->x[s] && x < w->x[s] + k->w && y >= w->y[s]
            && y < w->y[s] + k->h) {
            return s;
        }
    }
    int cy = down(y, CELL);
    return w->cells != NULL && wall(w, 0, down(x, CELL), cy, cy) && cy >= 0 && cy < w->ch ? WALL : -1;
}

int moy_world_solid(moy_world_t *w, int32_t x, int32_t y, moy_actor_t skip, const char *but, moy_actor_t *who) {
    int k = -1;
    *who = 0u;
    if (but != NULL) {
        int i = name_find(w, but);
        if (i < 0 || w->names[i].kind < 0) {
            return fail(w, "world.solid: no kind is named \"%.32s\"", but);
        }
        k = w->names[i].kind;
    }
    int s = solid_at(w, x, y, skip != 0u ? moy_world_slot(w, skip) : -1, k);
    if (s >= 0 && s != WALL) {
        *who = handle(w, s);
    }
    return s >= 0;
}

bool moy_world_roof(const moy_world_t *w, int32_t x, int32_t y, int32_t *top) {
    int32_t cy = down(y, CELL);
    int s = w->cells != NULL && cy >= 0 && cy < w->ch && wall(w, 0, down(x, CELL), cy, cy)
        ? WALL : solid_at(w, x, y, -1, -1);
    *top = s == WALL ? cy * CELL : s >= 0 ? w->y[s] : 0;
    return s >= 0;
}

moy_actor_t moy_world_cast(const moy_world_t *w, int32_t x, int32_t y, int32_t dx, int32_t dy, bool *walled) {
    dx = clamp(dx, FASTEST);
    dy = clamp(dy, FASTEST);
    // The way ends at the first wall: the segment a quarter cell at a time.
    int32_t ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
    int n = (int)((ax > ay ? ax : ay) / (CELL / 4)) + 1;
    int32_t end = 65536;
    *walled = false;
    for (int i = 0; w->cells != NULL && i <= n; i++) {
        int cx = down(x + dx * i / n, CELL), cy = down(y + dy * i / n, CELL);
        if (wall(w, 0, cx, cy, cy)) {
            end = 65536 * i / n;
            *walled = true;
            break;
        }
    }
    moy_actor_t got = 0u;
    for (int s = 0; s < w->top; s++) {
        if (!(w->flag[s] & LIVE)) {
            continue;
        }
        const kind_t *k = &w->kinds[w->kind[s]];
        int32_t in = 0, out = end, bx = w->x[s], by = w->y[s];
        if (x >= bx && x < bx + k->w && y >= by && y < by + k->h) {
            continue;                       // the one it is cast from
        }
        if (enters(x, dx, bx, bx + k->w, &in, &out) && enters(y, dy, by, by + k->h, &in, &out)
            && (got == 0u || in < end)) {
            got = handle(w, s);
            end = in;
            *walled = false;
        }
    }
    return got;
}

int moy_world_walk(moy_world_t *w, moy_walk_t *k, const char *kind) {
    if (named(w, kind) == NULL) {
        return -1;
    }
    memset(k, 0, sizeof *k);
    k->name = (unsigned)name_find(w, kind) & 0xffu;
    k->limit = w->serial & 0xfffffu;
    return 0;
}

int moy_world_walk_within(moy_world_t *w, moy_walk_t *k, moy_actor_t centre, int32_t r, const char *kind) {
    if (moy_world_walk(w, k, kind) != 0) {
        return -1;
    }
    k->centre = centre & ((1u << MOY_WORLD_ID_BITS) - 1u);
    k->r = r;
    return 0;
}

moy_actor_t moy_world_walk_next(const moy_world_t *w, moy_walk_t *k) {
    const kinds_t *in = &w->names[k->name].kinds;
    int c = -1;
    if (k->centre != 0u && ((c = moy_world_slot(w, k->centre)) < 0 || k->r < 0)) {
        return 0u;
    }
    for (int s = (int)k->cursor; s < w->top; s++) {
        if ((w->flag[s] & LIVE) && has(in, w->kind[s]) && w->cold[s].serial < k->limit && s != c
            && (c < 0 || apart(w, c, s) <= (uint64_t)k->r * (uint64_t)k->r)) {
            k->cursor = (unsigned)(s + 1) & 0x7ffu;
            return handle(w, s);
        }
    }
    k->cursor = (unsigned)w->top & 0x7ffu;
    return 0u;
}

// -- handlers ----------------------------------------------------------------

int moy_world_on(moy_world_t *w, const char *who, const char *event, const char *filter) {
    int e = 0, f = NO_FILTER;
    const char *whom = who != NULL ? who : "stage";
    while (e < MOY_WE_COUNT && strcmp(EVENTS[e], event) != 0) {
        e++;
    }
    if (e == MOY_WE_COUNT) {
        return fail(w, "on(\"%.24s\", \"%.24s\"): the events are start, timer, land, bump, leave, touch, "
                    "untouch, press and receive", whom, event);
    }
    if (w->sealed) {
        return fail(w, "on(\"%.24s\", \"%s\"): handlers are made before the first tick", whom, event);
    }
    if (w->nhandlers >= MOY_WORLD_HANDLERS) {
        return fail(w, "a world holds at most %d handlers", MOY_WORLD_HANDLERS);
    }
    if (e == MOY_WE_PRESS) {
        f = filter != NULL ? moy_world_button(filter) : -1;
        if (f < 0) {
            return fail(w, "on(\"%.24s\", \"press\", ...) names a button", whom);
        }
    } else if (e == MOY_WE_BUMP && filter != NULL) {
        f = moy_world_button(filter);
        if (f < LEFT || f > DOWN) {
            return fail(w, "on(\"%.24s\", \"bump\", ...) names a side: left, right, up or down", whom);
        }
    } else if (e == MOY_WE_TIMER || e == MOY_WE_RECEIVE
               || ((e == MOY_WE_TOUCH || e == MOY_WE_UNTOUCH) && filter != NULL)) {
        if (filter == NULL) {
            return fail(w, "on(\"%.24s\", \"%s\", ...) names the %s", whom, event,
                        e == MOY_WE_TIMER ? "timer" : "message");
        }
        f = name_make(w, filter);
        if (f < 0) {
            return -1;
        }
    } else if (filter != NULL) {
        return fail(w, "on(\"%.24s\", \"%s\") takes no \"%.24s\"", whom, event, filter);
    }
    uint8_t *at = w->stage;
    if (who != NULL) {
        int i = name_make(w, who);
        if (i < 0) {
            return -1;
        }
        at = w->names[i].first;
    }
    at += e;
    while (*at != 0u) {
        at = &w->handlers[*at - 1].next;
    }
    handler_t *h = &w->handlers[w->nhandlers++];
    h->event = (uint8_t)e;
    h->filter = (uint8_t)f;
    h->next = 0;
    *at = (uint8_t)w->nhandlers;
    return w->nhandlers - 1;
}

// The rows heard for an actor of kind `d`, in order: its kind's, each
// group's, the stage's. `i` counts them; NULL past the last.
static const uint8_t *heard(const moy_world_t *w, const kind_t *d, int i) {
    if (i == 0) {
        return w->names[d->name].first;
    }
    return i <= d->ngroups ? w->names[d->group[i - 1]].first : i == d->ngroups + 1 ? w->stage : NULL;
}

// What each kind hears, from the handlers.
static void listen(moy_world_t *w) {
    kinds_t wanted = { { 0, 0 } };
    for (int k = 0; k < w->nkinds; k++) {
        kind_t *d = &w->kinds[k];
        const uint8_t *row;
        d->hears = 0;
        d->wants.w[0] = d->wants.w[1] = 0;
        for (int i = 0; (row = heard(w, d, i)) != NULL; i++) {
            for (int e = 0; e < MOY_WE_COUNT; e++) {
                d->hears |= (uint16_t)(row[e] != 0u ? 1u << e : 0u);
            }
            for (int e = MOY_WE_TOUCH; e <= MOY_WE_UNTOUCH; e++) {
                for (int h = row[e]; h != 0; h = w->handlers[h - 1].next) {
                    int f = w->handlers[h - 1].filter;
                    d->wants.w[0] |= f == NO_FILTER ? 0xffffffffu : w->names[f].kinds.w[0];
                    d->wants.w[1] |= f == NO_FILTER ? 0xffffffffu : w->names[f].kinds.w[1];
                }
            }
        }
        wanted.w[0] |= d->wants.w[0];
        wanted.w[1] |= d->wants.w[1];
    }
    for (int k = 0; k < w->nkinds; k++) {
        w->kinds[k].wanted = has(&wanted, k);
    }
}

// The first tick: every name a handler gives is a kind's or a group's.
static int seal(moy_world_t *w) {
    for (int i = 0; i < w->nnames; i++) {
        const name_t *n = &w->names[i];
        for (int e = 0; e < MOY_WE_COUNT; e++) {
            if (n->first[e] != 0u && !any(&n->kinds)) {
                return fail(w, "on(\"%s\", \"%s\"): no kind or group is named \"%s\"", n->s, EVENTS[e], n->s);
            }
        }
        if (n->first[MOY_WE_LEAVE] != 0u && n->kind >= 0 && w->kinds[n->kind].leave != LEAVE_EVENT) {
            return fail(w, "on(\"%s\", \"leave\"): the kind needs leave=\"event\"", n->s);
        }
    }
    for (int i = 0; i < w->nhandlers; i++) {
        const handler_t *h = &w->handlers[i];
        if ((h->event == MOY_WE_TOUCH || h->event == MOY_WE_UNTOUCH) && h->filter != NO_FILTER
            && !any(&w->names[h->filter].kinds)) {
            return fail(w, "on(..., \"%s\", \"%s\"): no kind or group is named \"%s\"", EVENTS[h->event],
                        w->names[h->filter].s, w->names[h->filter].s);
        }
    }
    for (int i = 0; i < w->cw * w->ch && !w->mapped; i++) {
        w->mapped = w->cells[i] != 0u;
    }
    w->sealed = true;
    listen(w);
    return 0;
}

int moy_world_timer(moy_world_t *w, moy_actor_t a, bool stage, float secs, const char *name, bool every) {
    int s = stage ? (int)STAGE : moy_world_slot(w, a), n = name_make(w, name), i;
    if (n < 0) {
        return -1;
    }
    if (secs != secs || secs > 86400.0f) {
        return fail(w, "the timer \"%s\" takes seconds, up to a day", name);
    }
    if (s < 0) {
        return 0;
    }
    for (i = 0; i < w->ntimers; i++) {      // the one it had by that name
        if (w->timers[i].slot == s && w->timers[i].name == n) {
            memmove(&w->timers[i], &w->timers[i + 1], (size_t)(w->ntimers - i - 1) * sizeof(timer_t_));
            w->ntimers--;
            break;
        }
    }
    if (secs <= 0.0f) {
        return 0;
    }
    if (w->ntimers >= w->cap) {
        return fail(w, "the world holds at most %d timers", w->cap);
    }
    for (i = w->ntimers; i > 0 && w->timers[i - 1].slot > s; i--) {
        w->timers[i] = w->timers[i - 1];
    }
    w->ntimers++;
    timer_t_ *t = &w->timers[i];
    t->left = ticks_of(w, secs);
    t->period = every ? t->left : 0;
    t->slot = (uint16_t)s;
    t->name = (uint8_t)n;
    return 0;
}

// -- the step ----------------------------------------------------------------

void moy_world_pause(moy_world_t *w, bool on) {
    w->paused = on;
}

void moy_world_step_once(moy_world_t *w) {
    w->once = true;
}

void moy_world_level(moy_world_t *w, const uint8_t *cells, int cw, int ch, const uint8_t *flags) {
    w->cells = cells != NULL && flags != NULL && cw > 0 && ch > 0 ? cells : NULL;
    w->tflags = flags;
    w->cw = w->cells != NULL ? cw : 0;
    w->ch = w->cells != NULL ? ch : 0;
}

void moy_world_press(moy_world_t *w, int p, uint32_t mask) {
    if (p >= 0 && p < MOY_WORLD_PLAYERS) {
        w->pressed[p] = mask;
    }
}

static void post(moy_world_t *w, uint8_t *box, uint8_t *n, int name) {
    for (int i = 0; i < *n; i++) {
        if (box[i] == name) {
            return;                         // one message, however often it is sent
        }
    }
    if (*n < MOY_WORLD_SENDS) {
        box[(*n)++] = (uint8_t)name;
    } else {
        w->dropped++;
    }
}

int moy_world_send(moy_world_t *w, const char *name) {
    int n = w->sealed ? name_find(w, name) : name_make(w, name);
    if (n >= 0) {
        post(w, w->sent, &w->nsent, n);
    } else if (!w->sealed) {
        return -1;
    } else {
        w->unheard++;                       // no handler is for it
    }
    return 0;
}

void moy_world_begin(moy_world_t *w, int rate) {
    for (int i = 0; i < w->nsent; i++) {
        post(w, w->mail, &w->nmail, w->sent[i]);
    }
    w->nsent = 0;
    w->rate = rate > 45 ? 60 : 30;
    w->per = SECOND / w->rate;
    free_slots(w);
    if (w->fresh) {
        w->fresh = false;
        for (int s = 0; s < w->top; s++) {
            if (w->flag[s] & NEW) {
                w->flag[s] = (uint8_t)((w->flag[s] & ~NEW) | DUE);
                w->due = true;
            }
        }
    }
}

static void put(moy_world_t *w, int event, int a, int b, int arg, int player) {
    if (w->nqueue >= w->cfg.events) {
        w->dropped++;
        return;
    }
    event_t *q = &w->queue[w->nqueue++];
    q->event = (uint8_t)event;
    q->a = (uint16_t)a;
    q->b = (uint16_t)b;
    q->arg = (uint8_t)arg;
    q->player = (uint8_t)player;
}

static bool hears(const moy_world_t *w, int s, int event) {
    return (w->kinds[w->kind[s]].hears >> event) & 1;
}

// An event of one actor's, where some handler is for it.
static void tell(moy_world_t *w, int event, int s, int arg) {
    if (hears(w, s, event)) {
        put(w, event, s, NONE, arg, 0);
    } else {
        w->unheard++;
    }
}

static void starts(moy_world_t *w) {
    for (int s = 0; w->due && s < w->top; s++) {
        if (w->flag[s] & DUE) {
            w->flag[s] = (uint8_t)(w->flag[s] & ~DUE);
            tell(w, MOY_WE_START, s, 0);
        }
    }
    w->due = false;
}

static void timers(moy_world_t *w) {
    int n = 0;
    for (int i = 0; i < w->ntimers; i++) {
        timer_t_ t = w->timers[i];
        t.left -= w->per;
        if (t.left <= 0) {
            put(w, MOY_WE_TIMER, t.slot, NONE, t.name, 0);
            if (t.period == 0) {
                continue;
            }
            t.left += t.period;
        }
        w->timers[n++] = t;
    }
    w->ntimers = n;
}

// Whether `s` is out of the bounds by more than its own box, once it has
// been in them.
static bool left(moy_world_t *w, int s) {
    const kind_t *k = &w->kinds[w->kind[s]];
    int32_t x0 = 0, y0 = 0, x1 = w->cfg.w * ONE, y1 = w->cfg.h * ONE;
    if (w->cfg.bounded) {
        x0 = w->cfg.bounds[0] * ONE;
        y0 = w->cfg.bounds[1] * ONE;
        x1 = x0 + w->cfg.bounds[2] * ONE;
        y1 = y0 + w->cfg.bounds[3] * ONE;
    } else if (w->mapped && w->cells != NULL) {
        x1 = w->cw * CELL;
        y1 = w->ch * CELL;
    }
    if (w->x[s] + k->w > x0 - k->w && w->x[s] < x1 + k->w && w->y[s] + k->h > y0 - k->h && w->y[s] < y1 + k->h) {
        w->flag[s] |= INSIDE;
        return false;
    }
    bool was = w->flag[s] & INSIDE;
    w->flag[s] = (uint8_t)(w->flag[s] & ~INSIDE);
    return was;
}

static void motions(moy_world_t *w) {
    for (int s = 0; s < w->top; s++) {
        if (!(w->flag[s] & LIVE)) {
            continue;
        }
        if (w->life[s] != 0u) {
            if (w->life[s] <= w->per) {
                drop(w, s);
                continue;
            }
            w->life[s] = (uint16_t)(w->life[s] - w->per);
        }
        uint8_t floor = w->flag[s] & FLOOR, was = w->cold[s].stops, stops = motion(w, s);
        // An edge each: one that walks on against a wall has bumped it once,
        // and one spawned on the floor has not landed.
        if ((w->flag[s] & FLOOR) && !floor && !(was & FIRST)) {
            tell(w, MOY_WE_LAND, s, 0);
        }
        for (int side = LEFT; side <= DOWN; side++) {
            if (stops & ~was & (1u << side)) {
                tell(w, MOY_WE_BUMP, s, side);
            }
        }
        w->cold[s].stops = stops;
    }
    // After every push and ride, so a carried actor leaves in the same tick.
    for (int s = 0; s < w->top; s++) {
        int leave = w->kinds[w->kind[s]].leave;
        if (leave != LEAVE_NOTHING && (w->flag[s] & LIVE) && left(w, s)) {
            if (leave == LEAVE_REMOVE) {
                drop(w, s);
            } else {
                tell(w, MOY_WE_LEAVE, s, 0);
            }
        }
    }
}

// THE CONTACT GRID, the broad phase: 16 px buckets wrapped over GRID_W x
// GRID_H cells, an actor in the four its box can reach. An entry is
// slot * 4 + which of the four, so its real bucket is read back from the
// actor's place, and two actors a wrap apart are told apart there. A box past
// 16 px joins no bucket and is tested against every actor.
static int bucket(int bx, int by) {
    return (by & (GRID_H - 1)) * GRID_W + (bx & (GRID_W - 1));
}

static bool wide(const kind_t *k) {
    return k->w > BUCKET || k->h > BUCKET;
}

static void pair(moy_world_t *w, int a, int b, int from) {
    const kind_t *k = &w->kinds[w->kind[a]], *o = &w->kinds[w->kind[b]];
    if (!(has(&k->wants, w->kind[b]) || has(&o->wants, w->kind[a])) || !meet(w, a, b)) {
        return;
    }
    if (w->npairs >= w->pair_cap) {
        w->dropped++;
        return;
    }
    // By the higher slot, among this lower slot's.
    int i = w->npairs++;
    uint32_t p = ((uint32_t)a << 16) | (uint32_t)b;
    for (; i > from && w->pairs[i - 1] > p; i--) {
        w->pairs[i] = w->pairs[i - 1];
    }
    w->pairs[i] = p;
}

static void contacts(moy_world_t *w) {
    int big = 0;
    w->npairs = 0;
    // Into the buckets from the highest slot down, so each lists its actors
    // from the lowest up.
    for (int s = w->top - 1; s >= 0; s--) {
        const kind_t *k = &w->kinds[w->kind[s]];
        if (!(w->flag[s] & LIVE) || !(k->wanted || any(&k->wants))) {
            continue;
        }
        if (wide(k)) {
            big++;
            continue;
        }
        int x0 = down(w->x[s], BUCKET), y0 = down(w->y[s], BUCKET);
        int x1 = down(w->x[s] + k->w, BUCKET), y1 = down(w->y[s] + k->h, BUCKET);
        for (int q = 0; q < 4; q++) {
            int bx = x0 + (q & 1), by = y0 + (q >> 1);
            if (bx <= x1 && by <= y1) {
                uint16_t *head = &w->ghead[bucket(bx, by)];
                w->gnext[s * 4 + q] = *head;
                *head = (uint16_t)(s * 4 + q);
            }
        }
    }
    for (int s = 0; s < w->top; s++) {
        const kind_t *k = &w->kinds[w->kind[s]];
        if (!(w->flag[s] & LIVE) || !(k->wanted || any(&k->wants))) {
            continue;
        }
        int from = w->npairs, big_s = wide(k);
        if (big_s || big != 0) {
            for (int o = s + 1; o < w->top; o++) {
                if ((w->flag[o] & LIVE) && (big_s || wide(&w->kinds[w->kind[o]]))) {
                    pair(w, s, o, from);
                }
            }
        }
        if (big_s) {
            continue;
        }
        int x0 = down(w->x[s], BUCKET), y0 = down(w->y[s], BUCKET);
        int x1 = down(w->x[s] + k->w, BUCKET), y1 = down(w->y[s] + k->h, BUCKET);
        for (int q = 0; q < 4; q++) {
            int bx = x0 + (q & 1), by = y0 + (q >> 1);
            if (bx > x1 || by > y1) {
                continue;
            }
            for (int e = w->ghead[bucket(bx, by)]; e != (int)NONE; e = w->gnext[e]) {
                int o = e >> 2;
                if (o <= s) {
                    continue;
                }
                // Told once, from the bucket the overlap's top left is in.
                int ox = down(w->x[o], BUCKET), oy = down(w->y[o], BUCKET);
                if (ox + (e & 1) != bx || oy + ((e >> 1) & 1) != by || bx != (ox > x0 ? ox : x0)
                    || by != (oy > y0 ? oy : y0)) {
                    continue;
                }
                pair(w, s, o, from);
            }
        }
    }
    // The buckets used, emptied.
    for (int s = 0; s < w->top; s++) {
        const kind_t *k = &w->kinds[w->kind[s]];
        if ((w->flag[s] & LIVE) && !wide(k)) {
            int x0 = down(w->x[s], BUCKET), y0 = down(w->y[s], BUCKET);
            for (int q = 0; q < 4; q++) {
                w->ghead[bucket(x0 + (q & 1), y0 + (q >> 1))] = NONE;
            }
        }
    }
    // A contact in this tick's list alone began, one in the last's alone
    // ended: both of its actors live, or it went with the one removed.
    for (int i = 0, j = 0; i < w->npairs || j < w->nwas;) {
        uint32_t now = i < w->npairs ? w->pairs[i] : 0xffffffffu, old = j < w->nwas ? w->was[j] : 0xffffffffu;
        uint32_t p = now < old ? now : old;
        i += now == p;
        j += old == p;
        if (now != old && (now == p || ((w->flag[p >> 16] & LIVE) && (w->flag[p & 0xffffu] & LIVE)))) {
            put(w, now == p ? MOY_WE_TOUCH : MOY_WE_UNTOUCH, (int)(p >> 16), (int)(p & 0xffffu), 0, 0);
        }
    }
    uint32_t *t = w->was;
    w->was = w->pairs;
    w->nwas = w->npairs;
    w->pairs = t;
}

static bool any_for(const moy_world_t *w, int h, int filter) {
    for (; h != 0; h = w->handlers[h - 1].next) {
        if (w->handlers[h - 1].filter == filter) {
            return true;
        }
    }
    return false;
}

static void presses(moy_world_t *w) {
    uint32_t all = 0;
    for (int p = 0; p < MOY_WORLD_PLAYERS; p++) {
        all |= w->pressed[p];
    }
    for (int s = 0; all != 0u && s < w->top; s++) {
        const kind_t *k = &w->kinds[w->kind[s]];
        uint32_t m = w->pressed[w->cold[s].player];
        if (!(w->flag[s] & LIVE)) {
            continue;
        }
        for (int b = 0; m != 0u; b++, m >>= 1) {
            for (int i = 0; (m & 1u) && i <= k->ngroups; i++) {
                if (any_for(w, heard(w, k, i)[MOY_WE_PRESS], b)) {
                    put(w, MOY_WE_PRESS, s, NONE, b, w->cold[s].player);
                    break;
                }
            }
        }
    }
    for (int p = 0; p < MOY_WORLD_PLAYERS; p++) {
        uint32_t m = w->pressed[p];
        for (int b = 0; m != 0u; b++, m >>= 1) {
            if ((m & 1u) && any_for(w, w->stage[MOY_WE_PRESS], b)) {
                put(w, MOY_WE_PRESS, (int)STAGE, NONE, b, p);
            }
        }
        w->pressed[p] = 0u;
    }
}

// Last tick's messages, each in the order sent: to the actors by slot, then
// to the stage.
static void receives(moy_world_t *w) {
    for (int m = 0; m < w->nmail; m++) {
        int name = w->mail[m], n = w->nqueue;
        for (int s = 0; s < w->top; s++) {
            const kind_t *k = &w->kinds[w->kind[s]];
            for (int i = 0; (w->flag[s] & LIVE) && hears(w, s, MOY_WE_RECEIVE) && i <= k->ngroups; i++) {
                if (any_for(w, heard(w, k, i)[MOY_WE_RECEIVE], name)) {
                    put(w, MOY_WE_RECEIVE, s, NONE, name, 0);
                    break;
                }
            }
        }
        if (any_for(w, w->stage[MOY_WE_RECEIVE], name)) {
            put(w, MOY_WE_RECEIVE, (int)STAGE, NONE, name, 0);
        }
        w->unheard += n == w->nqueue;
    }
    w->nmail = 0;
}

int moy_world_step(moy_world_t *w) {
    w->ticks++;
    w->nqueue = w->qi = 0;
    w->side = w->step_who = w->hi = 0;
    if (!w->sealed && seal(w) != 0) {
        return -1;
    }
    if (w->paused && !w->once) {
        memset(w->pressed, 0, sizeof w->pressed);
        return 1;
    }
    w->once = false;
    starts(w);
    timers(w);
    motions(w);
    contacts(w);
    presses(w);
    receives(w);
    return 0;
}

// The next handler of the event at `qi`: each side of a touch in turn, the
// lower slot's first, and of each the kind's handlers, its groups', the
// stage's. Where the search stands is kept in the world, since a handler runs
// between two calls.
bool moy_world_next(moy_world_t *w, moy_world_call_t *c) {
    while (w->qi < w->nqueue) {
        const event_t *q = &w->queue[w->qi];
        bool touch = q->event == MOY_WE_TOUCH || q->event == MOY_WE_UNTOUCH, stage = q->a == STAGE;
        int self = w->side ? q->b : q->a, other = w->side ? q->a : q->b;
        if ((!stage && !(w->flag[self] & LIVE)) || (touch && !(w->flag[other] & LIVE))) {
            w->qi++;                        // an actor removed hears nothing more
            w->side = w->step_who = w->hi = 0;
            continue;
        }
        const kind_t *k = stage ? NULL : &w->kinds[w->kind[self]];
        const uint8_t *row = NULL;
        if (stage) {
            row = w->step_who == 0 ? w->stage : NULL;
        } else if (!((q->event == MOY_WE_PRESS || q->event == MOY_WE_RECEIVE) && w->step_who > k->ngroups)) {
            row = heard(w, k, w->step_who);
        }
        if (row == NULL) {
            w->step_who = w->hi = 0;
            if (touch && !w->side) {
                w->side = 1;
            } else {
                w->side = 0;
                w->qi++;
            }
            continue;
        }
        int h = w->hi != 0 ? w->handlers[w->hi - 1].next : row[q->event];
        for (; h != 0; h = w->handlers[h - 1].next) {
            int f = w->handlers[h - 1].filter;
            if (f == NO_FILTER || (touch ? has(&w->names[f].kinds, w->kind[other]) : f == q->arg)) {
                break;
            }
        }
        if (h == 0) {
            w->step_who++;
            w->hi = 0;
            continue;
        }
        w->hi = h;
        w->delivered++;
        c->handler = h - 1;
        c->event = q->event;
        c->self = stage ? 0u : handle(w, self);
        c->other = touch ? handle(w, other) : 0u;
        c->player = q->player;
        c->side = q->event == MOY_WE_BUMP ? BUTTONS[q->arg] : NULL;
        return true;
    }
    return false;
}

static int who_text(const moy_world_t *w, moy_actor_t a, char *b, size_t n) {
    int s = moy_world_slot_of(w, a);
    return a == 0u ? snprintf(b, n, "stage") : snprintf(b, n, "%s %d", moy_world_kind_name(w, w->kind[s]), s);
}

int moy_world_line(const moy_world_t *w, const moy_world_call_t *c, char *b, size_t n) {
    char self[40], more[48] = "";
    const event_t *q = &w->queue[w->qi < w->nqueue ? w->qi : 0];
    who_text(w, c->self, self, sizeof self);
    if (c->event == MOY_WE_TOUCH || c->event == MOY_WE_UNTOUCH) {
        more[0] = ' ';
        who_text(w, c->other, more + 1, sizeof more - 1u);
    } else if (c->event == MOY_WE_BUMP) {
        snprintf(more, sizeof more, " %s", c->side);
    } else if (c->event == MOY_WE_TIMER || c->event == MOY_WE_RECEIVE) {
        snprintf(more, sizeof more, " %s", w->names[q->arg].s);
    } else if (c->event == MOY_WE_PRESS) {
        snprintf(more, sizeof more, " %s (player %d)", BUTTONS[q->arg], c->player);
    }
    return snprintf(b, n, "tick %u: %s %s%s", (unsigned)w->ticks, self, EVENTS[c->event], more);
}

void moy_world_stats(const moy_world_t *w, moy_world_stats_t *s) {
    s->ticks = w->ticks;
    s->delivered = w->delivered;
    s->unheard = w->unheard;
    s->dropped = w->dropped;
    s->live = (uint32_t)w->live;
}

// -- the draw ----------------------------------------------------------------

static int16_t near(int32_t v) {            // off any screen stays off it
    return (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v);
}

static int32_t grown(const moy_world_t *w, int s) {    // the whole times its size enlarges it
    int32_t n = w->looks[s].size / (100 * ONE);
    return n < 1 ? 1 : n;
}

// The picture of `at`'s actor is drawn: its speech next, or the next actor.
static void done(const moy_world_t *w, moy_world_draw_t *at) {
    at->said = (w->flag[at->slot] & LOOKS) && w->looks[at->slot].say[0] != 0;
    if (!at->said) {
        at->slot = w->cold[at->slot].next;
    }
}

int moy_world_draw(const moy_world_t *w, moy_world_draw_t *at, int16_t *q, int room, int *scale) {
    int n = 0;
    while (n < room) {
        if (!at->in) {
            if (at->layer >= MOY_WORLD_LAYERS) {
                break;
            }
            at->slot = w->first[at->layer];
            at->in = true;
        }
        if (at->slot == (int)NONE) {
            at->layer++;
            at->in = false;
            continue;
        }
        const kind_t *k = &w->kinds[w->kind[at->slot]];
        const cold_t *c = &w->cold[at->slot];
        int cells = k->tw * k->th;
        if (!at->said && ((w->flag[at->slot] & HIDDEN) || c->tile < 0)) {
            at->slot = c->next;
            continue;
        }
        int grow = k->scale, flip = c->flip;
        if (w->flag[at->slot] & LOOKS) {
            grow *= grown(w, at->slot);
            if (at->said || (c->turned && c->rot == ROT_ALL)) {
                return n > 0 ? n : -1;
            }
            if (c->turned && c->rot == ROT_SIDES) {
                flip = c->turn > 180 * DEGREE;
            }
        }
        if (n == 0) {
            *scale = grow;
        } else if (*scale != grow) {
            break;
        }
        int32_t x = down(w->x[at->slot], ONE) + k->ox, y = down(w->y[at->slot], ONE) + k->oy;
        for (; at->cell < cells && n < room; at->cell++, n++, q += 4) {
            int cx = at->cell % k->tw, cy = at->cell / k->tw;
            q[0] = (int16_t)(c->tile + cy * 16 + cx);
            q[1] = near(x + (flip & 1 ? k->tw - 1 - cx : cx) * 8 * grow);
            q[2] = near(y + (flip & 2 ? k->th - 1 - cy : cy) * 8 * grow);
            q[3] = (int16_t)flip;
        }
        if (at->cell >= cells) {
            at->cell = 0;
            done(w, at);
        }
    }
    return n;
}

void moy_world_look(const moy_world_t *w, moy_world_draw_t *at, moy_world_look_t *o) {
    int s = at->slot;
    const kind_t *k = &w->kinds[w->kind[s]];
    const cold_t *c = &w->cold[s];
    int32_t x = down(w->x[s], ONE), y = down(w->y[s], ONE);
    memset(o, 0, sizeof *o);
    if (at->said) {
        o->say = w->looks[s].say;
        o->x = near(x);
        o->y = near(y >= 11 ? y - 11 : y + k->h / ONE + 1);
        at->said = false;
        at->slot = c->next;
        return;
    }
    int32_t deg = c->turn - 90 * DEGREE;
    o->scale = k->scale * grown(w, s);
    o->tile = c->tile;
    o->tw = k->tw;
    o->th = k->th;
    o->deg = (int)(deg / DEGREE + ALL_WAYS) % ALL_WAYS;
    o->x = near(x + k->ox + k->tw * 4 * o->scale);
    o->y = near(y + k->oy + k->th * 4 * o->scale);
    done(w, at);
}

int moy_world_turned(const moy_world_look_t *o, const uint8_t *sheet, uint8_t *out, int room, int *w, int *h) {
    int32_t sa = sine(o->deg), ca = sine(o->deg + 90);
    int pw = o->tw * 8, ph = o->th * 8;
    int32_t aa = sa < 0 ? -sa : sa, ac = ca < 0 ? -ca : ca;
    *w = (int)((pw * ac + ph * aa + 8192) >> 14);
    *h = (int)((pw * aa + ph * ac + 8192) >> 14);
    if (*w * *h > room) {
        return *w * *h;
    }
    // Each pixel's middle taken back into the picture, in half pixels.
    for (int y = 0; y < *h; y++) {
        int32_t ry = 2 * y - (*h - 1);
        for (int x = 0; x < *w; x++) {
            int32_t rx = 2 * x - (*w - 1);
            int32_t u = ca * rx + sa * ry + (pw << 14), v = ca * ry - sa * rx + (ph << 14);
            int px = u / 32768, py = v / 32768;
            *out++ = u > -32768 && v > -32768 && px < pw && py < ph
                ? sheet[(o->tile / 16 * 8 + py) * 128 + o->tile % 16 * 8 + px] : 0xffu;
        }
    }
    return 0;
}

bool moy_world_box(const moy_world_t *w, int s, int *b, char *label, size_t n) {
    if (s < 0 || s >= w->top || !(w->flag[s] & LIVE)) {
        return false;
    }
    const kind_t *k = &w->kinds[w->kind[s]];
    b[0] = down(w->x[s], ONE);
    b[1] = down(w->y[s], ONE);
    b[2] = (k->w + ONE - 1) / ONE;
    b[3] = (k->h + ONE - 1) / ONE;
    snprintf(label, n, "%d %s", s, moy_world_kind_name(w, w->kind[s]));
    return true;
}

// -- the world check ---------------------------------------------------------

static uint32_t mix(uint32_t h, uint32_t v) {
    h = (h ^ v) * 0x01000193u;
    h ^= h >> 15;
    return h * 0x846ca68bu ^ h >> 13;
}

static uint32_t mix_text(uint32_t h, const char *s) {
    while (*s) {
        h = mix(h, (uint8_t)*s++);
    }
    return mix(h, 0x100u);
}

uint32_t moy_world_mix(int slot, const char *field, const moy_wval_t *v) {
    uint32_t h = mix_text(mix(0x811c9dc5u, (uint32_t)slot), field);
    float f = v->f;
    switch (v->t) {
        case MOY_WV_BOOL: return mix(mix(h, 1u), (uint32_t)(v->i != 0));
        case MOY_WV_INT: return mix(mix(h, 2u), (uint32_t)v->i);
        case MOY_WV_NUM: {
            // A whole number is one value however a face spells it.
            uint32_t bits;
            if (f > -2147483648.0f && f < 2147483648.0f && (float)(int32_t)f == f) {
                return mix(mix(h, 2u), (uint32_t)(int32_t)f);
            }
            memcpy(&bits, &f, sizeof bits);
            return mix(mix(h, 3u), bits);
        }
        case MOY_WV_TEXT: return mix_text(mix(h, 4u), v->s);
        default: return 0u;                 // not a value the check compares
    }
}

uint32_t moy_world_digest(const moy_world_t *w) {
    uint32_t h = mix(mix(0x811c9dc5u, w->ticks), w->serial);
    h = mix(h, (uint32_t)(w->paused | w->once << 1 | w->due << 2 | w->sealed << 3));
    h = mix(mix(h, (uint32_t)w->top), (uint32_t)w->live);
    for (int s = 0; s < w->top; s++) {
        const cold_t *c = &w->cold[s];
        h = mix(h, (uint32_t)w->flag[s] | (uint32_t)c->gen << 8);
        if (!(w->flag[s] & LIVE)) {
            continue;
        }
        h = mix_text(h, moy_world_kind_name(w, w->kind[s]));
        h = mix(mix(h, (uint32_t)w->x[s]), (uint32_t)w->y[s]);
        h = mix(mix(h, (uint32_t)w->vx[s]), (uint32_t)w->vy[s]);
        h = mix(h, (uint32_t)(uint8_t)w->rx[s] | (uint32_t)(uint8_t)w->ry[s] << 8 | (uint32_t)w->life[s] << 16);
        h = mix(h, (uint32_t)w->rides[s] | (uint32_t)(uint16_t)c->tile << 16);
        h = mix(h, (uint32_t)c->turn | (uint32_t)c->flip << 16 | (uint32_t)c->player << 24 | (uint32_t)c->rot << 28);
        if (w->flag[s] & LOOKS) {
            h = mix_text(mix(h, (uint32_t)w->looks[s].size), w->looks[s].say);
        }
        h = mix(mix(h, c->serial), c->stops);
        if (c->gravity != w->kinds[w->kind[s]].gravity) {
            h = mix(h, (uint32_t)c->gravity);
        }
    }
    for (int s = w->top; s < w->cap; s++) {
        h = mix(h, w->cold[s].gen);
    }
    for (int i = 0; i < w->ntimers; i++) {
        const timer_t_ *t = &w->timers[i];
        h = mix_text(mix(mix(mix(h, t->slot), (uint32_t)t->left), (uint32_t)t->period), w->names[t->name].s);
    }
    for (int i = 0; i < w->nwas; i++) {
        h = mix(h, w->was[i]);
    }
    for (int i = 0; i < w->nsent + w->nmail; i++) {
        h = mix_text(mix(h, i < w->nsent), w->names[i < w->nsent ? w->sent[i] : w->mail[i - w->nsent]].s);
    }
    return mix(h, (uint32_t)(w->nqueue - w->qi));
}
