// moy_world: the 2D event world a cart opts into with the extension
// "moybyte.world" (docs/future/world2d_2026-12.md section A; README.md has
// the rules this file fixes and what each costs).
//
// ONE CONTEXT A RUN, no statics: moy_world_t holds the actors, the kinds, the
// handlers' rows, the timers and the tick's events. It calls no VM. A face
// (modmoy_world.c for Python, moy_world_lua.c for Lua,
// runtime/host/moy_world.py on CPython) keeps the script's functions and an
// actor's own fields, and drains the events:
//
//     moy_world_begin(w, rate);  moy_world_level(w, ...);
//     ... the cart's _update ...
//     moy_world_press(w, player, mask);
//     moy_world_step(w);                  // the engine's step, the events queued
//     while (moy_world_next(w, &call)) ... // each handler to call, in order
//
// AN ACTOR IS A VALUE, moy_actor_t: a slot and the slot's generation in 19
// bits (MOY_WORLD_ID_BITS), never 0, 1 or 3. The generation goes up at every
// reuse and a slot whose generations are spent is retired, so a kept handle
// never becomes another actor. A handle does not say which world it is of.
//
// WHOLE NUMBERS. Positions, sizes and velocities are int32 in units of 1/256
// pixel; a script's number is rounded half away from zero as it is written
// (moy_world_units). A time is counted in 60ths of a second, which a tick at
// 60 takes one of and a tick at 30 two.
//
// THE MEMORY is one block in PSRAM, made by moy_world_new and given back by
// moy_world_free, none between. moy_world_bytes says how much.

#ifndef MOY_WORLD_H
#define MOY_WORLD_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_WORLD_ACTORS 256        // the caps a cart gets unless it says others
#define MOY_WORLD_EVENTS 256
#define MOY_WORLD_ACTORS_MAX 1024
#define MOY_WORLD_EVENTS_MAX 1024
#define MOY_WORLD_KINDS 64
#define MOY_WORLD_GROUPS 8          // the groups one kind may be in
#define MOY_WORLD_NAMES 128         // kinds, groups and timers together
#define MOY_WORLD_NAME 24           // a name's bytes, its NUL counted
#define MOY_WORLD_HANDLERS 250
#define MOY_WORLD_PLAYERS 4
#define MOY_WORLD_ID_BITS 19
#define MOY_WORLD_ONE 256           // a pixel, in units
#define MOY_WORLD_LAYERS 16         // layers -8..7
#define MOY_WORLD_SAY 20            // a speech's bytes, its NUL counted

typedef struct moy_world moy_world_t;
typedef uint32_t moy_actor_t;       // 0: no actor

typedef struct {
    int actors, events;             // the caps
    int solid;                      // the tile flag that is a wall, 0..7
    bool side;                      // the view is "side": gravity pulls +y
    bool bounded;                   // `bounds` is the cart's own, in pixels
    int bounds[4];                  // x, y, w, h
    int w, h;                       // the canvas
} moy_world_cfg_t;

// A script's value as it crosses: a number, a truth value, a text or nothing.
typedef enum { MOY_WV_NONE = 0, MOY_WV_BOOL, MOY_WV_INT, MOY_WV_NUM, MOY_WV_TEXT, MOY_WV_OTHER } moy_wv_t;
typedef struct {
    moy_wv_t t;
    int32_t i;                      // BOOL, INT
    float f;                        // NUM
    const char *s;                  // TEXT
} moy_wval_t;

// The world, or NULL with no memory for it or a cfg out of range.
moy_world_t *moy_world_new(const moy_world_cfg_t *cfg);
void moy_world_free(moy_world_t *w);
int moy_world_cap(const moy_world_t *w);         // the actors it has room for
uint32_t moy_world_bytes(const moy_world_t *w);
// Why the last call that failed did, for the cart's error.
const char *moy_world_error(const moy_world_t *w);

// -- kinds -------------------------------------------------------------------
// A kind made, before the first tick: its index, or -1. Then its props one at
// a time: 1 a prop taken, 0 the name is no prop (one of the cart's own fields,
// which the face keeps), -1 refused.
int moy_world_kind(moy_world_t *w, const char *name);
int moy_world_kind_set(moy_world_t *w, int kind, const char *prop, const moy_wval_t *v);
// A name that is no prop refused, for a face that keeps no fields: -1.
int moy_world_kind_none(moy_world_t *w, int kind, const char *prop);
// Its props read together, once they are all set: 0, or -1.
int moy_world_kind_done(moy_world_t *w, int kind);
int moy_world_kinds(const moy_world_t *w);
const char *moy_world_kind_name(const moy_world_t *w, int kind);

// -- actors ------------------------------------------------------------------
// The engine's fields, by number; -1 for a name that is not one of them.
enum {
    MOY_WF_X = 0, MOY_WF_Y, MOY_WF_VX, MOY_WF_VY, MOY_WF_TILE, MOY_WF_FLIP, MOY_WF_HIDDEN,
    MOY_WF_TURN, MOY_WF_PLAYER, MOY_WF_SIZE, MOY_WF_ROT, MOY_WF_SAY, MOY_WF_GRAVITY,
    MOY_WF_TAG, MOY_WF_CX, MOY_WF_CY, MOY_WF_LIVE, MOY_WF_SOLID, MOY_WF_COUNT     // from TAG on, only read
};
int moy_world_field(const char *name);

moy_actor_t moy_world_spawn(moy_world_t *w, const char *kind, int32_t x, int32_t y);
void moy_world_remove(moy_world_t *w, moy_actor_t a);
// The slot of a live actor, or -1: gone, reused, or never one.
int moy_world_slot(const moy_world_t *w, moy_actor_t a);
// The same, also of an actor removed in this tick, which reads as it was.
int moy_world_ghost(const moy_world_t *w, moy_actor_t a);
// The slot a handle names, live or not; the live actor in a slot, or 0; the
// kind of a slot's actor; one more than the highest slot in use.
int moy_world_slot_of(const moy_world_t *w, moy_actor_t a);
moy_actor_t moy_world_at(const moy_world_t *w, int slot);
int moy_world_slot_kind(const moy_world_t *w, int slot);
int moy_world_top(const moy_world_t *w);
// A field of the live actor in `slot`; a write of one that is only read, or
// of a value that is not its kind of value, is -1.
void moy_world_get(const moy_world_t *w, int slot, int field, moy_wval_t *out);
int moy_world_set(moy_world_t *w, int slot, int field, const moy_wval_t *v);
// A script's number in units, rounded half away from zero; false for NaN.
bool moy_world_units(const moy_wval_t *v, int32_t *out);

// -- motion verbs (a removed actor: nothing) ----------------------------------
void moy_world_move(moy_world_t *w, moy_actor_t a, int32_t dx, int32_t dy);
void moy_world_forward(moy_world_t *w, moy_actor_t a, int32_t n);
void moy_world_turn(moy_world_t *w, moy_actor_t a, int32_t by);     // degrees, in units
void moy_world_face(moy_world_t *w, moy_actor_t a, moy_actor_t to);

// -- queries -----------------------------------------------------------------
// `kind` is a kind's or a group's name; -1 (or false) for a name that is
// neither, with the error said.
int moy_world_count(moy_world_t *w, const char *kind);
int moy_world_touching(moy_world_t *w, moy_actor_t a, const char *kind, moy_actor_t *other);
bool moy_world_overlap(const moy_world_t *w, moy_actor_t a, moy_actor_t b);
int moy_world_nearest(moy_world_t *w, moy_actor_t a, const char *kind, int32_t r, moy_actor_t *other);
// The first actor on the way, or 0: `*walled` where a wall ended it first.
moy_actor_t moy_world_cast(const moy_world_t *w, int32_t x, int32_t y, int32_t dx, int32_t dy, bool *walled);
// Whether something solid is at a point: 1 with the actor in `*who`, or 0
// there for a wall; -1 a kind that is none. `skip` (0: nobody) and the actors
// of kind `but` (NULL: none) do not count.
int moy_world_solid(moy_world_t *w, int32_t x, int32_t y, moy_actor_t skip, const char *but, moy_actor_t *who);
// The top edge of what is solid there, a wall's first; false for nothing.
bool moy_world_roof(const moy_world_t *w, int32_t x, int32_t y, int32_t *top);
bool moy_world_on_floor(const moy_world_t *w, moy_actor_t a);

// A loop over the live actors of a kind in slot order, those within `r` of
// `centre` where it names one. An actor spawned after the loop began is not
// in it, and one removed before it is reached is not either.
typedef struct {
    uint32_t centre : 19, cursor : 11;
    uint32_t limit : 20, name : 8;
    int32_t r;
} moy_walk_t;
int moy_world_walk(moy_world_t *w, moy_walk_t *k, const char *kind);
int moy_world_walk_within(moy_world_t *w, moy_walk_t *k, moy_actor_t centre, int32_t r, const char *kind);
moy_actor_t moy_world_walk_next(const moy_world_t *w, moy_walk_t *k);

// -- events ------------------------------------------------------------------
enum {
    MOY_WE_START = 0, MOY_WE_TIMER, MOY_WE_LAND, MOY_WE_BUMP, MOY_WE_LEAVE, MOY_WE_TOUCH,
    MOY_WE_UNTOUCH, MOY_WE_PRESS, MOY_WE_RECEIVE, MOY_WE_COUNT
};
#define MOY_WORLD_SENDS 32          // the different messages a tick carries

// Message `name`, for every handler of it in the next tick: 0, or -1.
int moy_world_send(moy_world_t *w, const char *name);

// A handler of `who` (a kind's or a group's name, NULL the stage) for
// `event`, its filter or NULL: its number, counted from 0 in the order they
// are made, or -1.
int moy_world_on(moy_world_t *w, const char *who, const char *event, const char *filter);

// A timer named `name` on an actor (0: the stage), in `secs` seconds, once or
// again and again; the one it had by that name goes. `secs` of 0 or less
// stops it. 0, or -1.
int moy_world_timer(moy_world_t *w, moy_actor_t a, bool stage, float secs, const char *name, bool every);

void moy_world_pause(moy_world_t *w, bool on);
void moy_world_step_once(moy_world_t *w);
// Every actor and timer goes and the rest of the tick's events, at once.
void moy_world_reset(moy_world_t *w);   // but a message already sent is still heard
// A scene's row: its actor, of the kind its tag names, or of one made here
// for it (an 8x8 area). It draws the row's tile, its kind's where the row's is
// 0, a scene's tile unset.
moy_actor_t moy_world_place(moy_world_t *w, const char *tag, int32_t x, int32_t y, int tile, int flip);

// -- the tick ----------------------------------------------------------------
// The tick's start, at `rate` ticks a second (30 or 60). One with no step after
// it (a page holds the game) moves no clock, timer or actor.
void moy_world_begin(moy_world_t *w, int rate);
// The level the step reads: `cells` w x h bytes of tile + 1 (0 empty; NULL:
// no map) and the tiles' flag bytes (512). Kept, not copied, so a cart's mset
// and fset are in the next move; the face keeps the bytes until it gives others.
void moy_world_level(moy_world_t *w, const uint8_t *cells, int cw, int ch, const uint8_t *flags);
// The buttons player `p` pressed this tick, bit i moy_world_button's i.
void moy_world_press(moy_world_t *w, int p, uint32_t mask);
int moy_world_button(const char *name);
// The step: 0 ran, 1 paused, -1 refused (a handler names no kind).
int moy_world_step(moy_world_t *w);

typedef struct {
    int handler, event;
    moy_actor_t self, other;        // self 0: the stage; other: a touch's, an untouch's
    int player;                     // a press's
    const char *side;               // a bump's: "left", "right", "up" or "down"
} moy_world_call_t;
bool moy_world_next(moy_world_t *w, moy_world_call_t *c);
// The call moy_world_next just gave, as world.log prints it.
int moy_world_line(const moy_world_t *w, const moy_world_call_t *c, char *buf, size_t n);

typedef struct {
    uint32_t ticks, delivered;      // handlers called
    uint32_t unheard;               // events no handler was for
    uint32_t dropped;               // events past the queue's cap
    uint32_t live;
} moy_world_stats_t;
void moy_world_stats(const moy_world_t *w, moy_world_stats_t *s);

// -- the draw ----------------------------------------------------------------
// The picture as sheet tiles in draw order (layer, then spawn order): up to
// `room` rows of (tile, x, y, flip), all at `*scale`, into `q`; how many, 0
// at the end, -1 where moy_world_look says what is next. `at` starts zeroed.
typedef struct { int layer, slot, cell; bool in, said; } moy_world_draw_t;
int moy_world_draw(const moy_world_t *w, moy_world_draw_t *at, int16_t *q, int room, int *scale);
// What is no run of tiles: a speech (`say`, its bubble's corner x, y), or a
// picture turned by `deg` about its middle x, y.
typedef struct {
    const char *say;
    int x, y, scale, deg, tile, tw, th;
} moy_world_look_t;
void moy_world_look(const moy_world_t *w, moy_world_draw_t *at, moy_world_look_t *o);
// The turned picture's pixels out of the 128-pixel-wide sheet, w x h of them, 255
// where none is: 0, or the bytes it takes where `room` is too small.
int moy_world_turned(const moy_world_look_t *o, const uint8_t *sheet, uint8_t *out, int room, int *w, int *h);
// The overlay: slot `slot`'s box in whole pixels and its label, false where
// no actor is.
bool moy_world_box(const moy_world_t *w, int slot, int *box, char *label, size_t n);

// -- the world check ---------------------------------------------------------
// A digest of everything above that a later tick can depend on. The face adds
// its actors' own fields to it with moy_world_mix, in any order.
uint32_t moy_world_digest(const moy_world_t *w);
uint32_t moy_world_mix(int slot, const char *field, const moy_wval_t *v);

#endif // MOY_WORLD_H
