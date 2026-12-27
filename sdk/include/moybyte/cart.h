// A compiled cart in C: one source, built to a wasm module and to a native
// module per chip (sdk/README.md, "A compiled cart"; tools/wasm_cart.py and
// tools/elf_cart.py). A cart includes this one header on both targets and
// calls moy-spec's verbs by the names libmoy's moy_cart.h gives them
// (`moy_cls`, `moy_spr`, ...), with Moybyte's extension rows below:
//
//     #include "moybyte/cart.h"
//     void init(void) { }
//     void update(float dt) { }
//     void draw(void) { moy_cls(1); }
//
// Its hooks are `init`, `update(dt)` and `draw`, `par_item(i, arg)` where
// it calls moy_par, and `moy_menu(index)` where it puts rows of its own on
// the pause card. Built for wasm (`__wasm__`) the verbs are moy-spec's "moy"
// imports and the extension rows the imports of the module of their name,
// which the manifest declares ("extensions": ["moybyte.scenes"], ...; the
// rows are native/moycore/moycore_wasm_ext.h's). Built for a chip they are
// the SDK's adapter, sdk/src/moycart.c, linked into the module: libmoy's
// raster over the game's screen (native/moy_elf/moy_os.h, A GAME), its frame
// loop calling the hooks, and the sprites, map, flags, config, scenes,
// paint images and players the console hands the game at its start
// (moy_game_data). A
// name or a buffer is a pointer and its length, never NUL-terminated; an
// answer longer than its buffer is cut, and its whole length still answered.
//
// The native module does what the wasm module does, over the game's
// channels to the console (native/moy_elf/moy_os.h, A GAME'S CHANNELS): its
// audio verbs and its stream reach the run's session and the speaker, its
// pmem, prefs and written files last as the wasm module's do, its blits show
// through a palette and as RGB565, and moy_par's items run on two cores
// where the console gives a game a second one (the S3s and the P4s), as a
// wasm run's do.
// Where it differs: an import called from one of par's items traps in wasm
// and runs in the native module, which shares the cart's state with the
// other core, and a wasm module's traps (a blit outside _draw, a second blit
// in one) are no fault natively.

#ifndef MOYBYTE_CART_H
#define MOYBYTE_CART_H

#include <stddef.h>
#include <stdint.h>

#ifndef __wasm__
// The native module's names for the verbs: libmoy's raster, which the module
// links too, holds the moy_ names itself (its moy_cls takes a canvas).
#define moy_cls moy_cart_cls
#define moy_background moy_cart_background
#define moy_view moy_cart_view
#define moy_pix moy_cart_pix
#define moy_line moy_cart_line
#define moy_rect moy_cart_rect
#define moy_rectb moy_cart_rectb
#define moy_circ moy_cart_circ
#define moy_circb moy_cart_circb
#define moy_oval moy_cart_oval
#define moy_ovalb moy_cart_ovalb
#define moy_print moy_cart_print
#define moy_camera moy_cart_camera
#define moy_clip moy_cart_clip
#define moy_pal moy_cart_pal
#define moy_palt moy_cart_palt
#define moy_fillp moy_cart_fillp
#define moy_make_layer moy_cart_make_layer
#define moy_draw_layer moy_cart_draw_layer
#define moy_tri moy_cart_tri
#define moy_trib moy_cart_trib
#define moy_tline moy_cart_tline
#define moy_spr moy_cart_spr
#define moy_sspr moy_cart_sspr
#define moy_sget moy_cart_sget
#define moy_sset moy_cart_sset
#define moy_fget moy_cart_fget
#define moy_fset moy_cart_fset
#define moy_map moy_cart_map
#define moy_mget moy_cart_mget
#define moy_mset moy_cart_mset
#define moy_btn moy_cart_btn
#define moy_btnp moy_cart_btnp
#define moy_players moy_cart_players
#define moy_touch moy_cart_touch
#define moy_key moy_cart_key
#define moy_keyp moy_cart_keyp
#define moy_textmode moy_cart_textmode
#define moy_sfx moy_cart_sfx
#define moy_sfx_part moy_cart_sfx_part
#define moy_music moy_cart_music
#define moy_music_stop moy_cart_music_stop
#define moy_sound_stop moy_cart_sound_stop
#define moy_volume moy_cart_volume
#define moy_beep moy_cart_beep
#define moy_time moy_cart_time
#define moy_pmem moy_cart_pmem
#define moy_cfg moy_cart_cfg
#define moy_rnd moy_cart_rnd
#define moy_srand moy_cart_srand
#define moy_flr moy_cart_flr
#define moy_quit moy_cart_quit
#define moy_target moy_cart_target
#define moy_blit moy_cart_blit
#define moy_blit565 moy_cart_blit565
#define moy_read moy_cart_read
#define moy_snd moy_cart_snd
#define moy_par moy_cart_par
#define moy_write moy_cart_write
#define moy_erase moy_cart_erase
#define moy_list_files moy_cart_list_files
#define moy_list moy_cart_list
#endif

#if defined(__GNUC__) && !defined(__wasm__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wattributes"
#ifdef __clang__
#pragma GCC diagnostic ignored "-Wunknown-attributes"
#endif
#endif
#include "moy_cart.h"
#if defined(__GNUC__) && !defined(__wasm__)
#pragma GCC diagnostic pop
#endif

#ifdef __wasm__
#define MOYBYTE_SCENES(name) __attribute__((import_module("moybyte.scenes"), import_name(#name)))
#define MOYBYTE_IMAGES(name) __attribute__((import_module("moybyte.images"), import_name(#name)))
#define MOYBYTE_PREFS(name) __attribute__((import_module("moybyte.prefs"), import_name(#name)))
#define MOYBYTE_APP_ROW(name) __attribute__((import_module("moybyte.app"), import_name(#name)))
#define MOYBYTE_WORLD(name) __attribute__((import_module("moybyte.world"), import_name(#name)))
#else
#undef MOY_EXPORT
#define MOY_EXPORT(name)
#define MOYBYTE_SCENES(name)
#define MOYBYTE_IMAGES(name)
#define MOYBYTE_PREFS(name)
#define MOYBYTE_APP_ROW(name)
#endif

#ifdef __cplusplus
extern "C" {
#endif

// The hooks, each the export of moy-spec's name for it.
MOY_EXPORT("_init") void init(void);
MOY_EXPORT("_update") void update(float dt);
MOY_EXPORT("_draw") void draw(void);
MOY_EXPORT("_par") void par_item(int32_t i, int32_t arg);
// A row of the game's own on the console's pause card (moy_menuitem, below),
// chosen: the run is given back and hears the row's index before
// its next update. The native module's adapter calls it for the
// console's message `moy_menu`; a wasm module reads that message itself
// (moybyte_on, moybyte_recv).
MOY_EXPORT("moy_menu") void moy_menu(int32_t index);

#ifndef __wasm__
// A native module's frame of another size than its screen (the OS row
// moy_present_size, no cart verb): `frame`, w x h little-endian RGB565
// words, owed until the present as blit565's is, shown by the console scaled
// into the screen's rectangle (x, y, rw, rh) and the rest of the screen
// black. 1, or 0 where the console does not take it: the module then blits a
// frame of the screen's size.
int moy_cart_blit565_sized(const uint16_t *frame, int w, int h, int x, int y, int rw, int rh);
// A native module that draws in more than one picture (the OS row
// moy_present_hold, no cart verb): with `on`, a frame it blits stays as it is
// until the frame it blits after that has been presented, so the console may
// show it from there without copying it. The module draws into neither until
// then: into the frame shown last once the next draw has returned and the
// update after it runs.
void moy_cart_blit_hold(int on);
#endif

// One placed actor, as scene() writes it: Python's row fields, its tag cut at
// 15 bytes and NUL-padded.
typedef struct {
    int32_t tile, x, y, flip;
    char tag[16];
} moy_actor_t;

// docs/api_reference.md, "A compiled cart's own calls", has what each of the
// imports below does; here is what crosses.

// moybyte.scenes
// Scene `name`'s actors (name_n 0: the active scene) into `out`, as many as
// `cap` bytes hold: the scene's actor count, or -1 for no such scene.
int32_t scene(const char *name, uint32_t name_n, moy_actor_t *out,
              uint32_t cap) MOYBYTE_SCENES(scene);
// Make `name` the active scene: its actor count, or -1 for no such scene
// (the active one unchanged). The active scene is the first one at each run.
int32_t load_scene(const char *name, uint32_t name_n) MOYBYTE_SCENES(load_scene);
// The i-th scene's name (0 the first, the default active one): its length,
// or -1 past the last.
int32_t scene_name(int32_t i, char *dst, uint32_t cap) MOYBYTE_SCENES(scene_name);
// Actor i's "flags" object of scene `name` (name_n 0: the active one) as its
// JSON text: its length, 0 for none, -1 for no such actor.
int32_t scene_flags(const char *name, uint32_t name_n, int32_t i, char *dst,
                    uint32_t cap) MOYBYTE_SCENES(scene_flags);

// moybyte.images
// Paint image `name` (images/<name>.moyimg): its handle, 0 for none.
int32_t image(const char *name, uint32_t name_n) MOYBYTE_IMAGES(image);
// Its width << 16 | its height, 0 for no such handle.
int32_t image_size(int32_t h) MOYBYTE_IMAGES(image_size);
void image_spr(int32_t h, int32_t x, int32_t y) MOYBYTE_IMAGES(image_spr);
// As sspr stretches the sheet: a whole-number dw/sw and dh/sh is the fast
// case, a sample past the image draws nothing.
void image_sspr(int32_t h, int32_t sx, int32_t sy, int32_t sw, int32_t sh,
                int32_t dx, int32_t dy, int32_t dw, int32_t dh, int32_t colorkey,
                int32_t flip) MOYBYTE_IMAGES(image_sspr);
// The image on a clear screen under each draw() from here on: a script's
// background(img), in place of moy_background's colour, whichever is called
// last; 0 for neither.
void image_background(int32_t h) MOYBYTE_IMAGES(image_background);

// moybyte.prefs
// The game's prefs, each a JSON value under a key, kept across runs
// (docs/app_api_v1.md section 5). The value of `key` as JSON text into
// `json`: its length, or -8 for a key never set.
int32_t game_prefs_get(const char *key, uint32_t key_n, char *json,
                  uint32_t cap) MOYBYTE_PREFS(get);
// `key` set to the JSON value `json`: 0, or -7 for text that is no JSON value.
int32_t game_prefs_set(const char *key, uint32_t key_n, const char *json,
                  uint32_t json_n) MOYBYTE_PREFS(set);
// `key` gone: 0, or -8 for a key never set.
int32_t game_prefs_clear(const char *key, uint32_t key_n) MOYBYTE_PREFS(clear);

// The game's own rows on the pause card (docs/moy_cart_api.md, The pause
// card's rows), its label NUL-terminated, NULL for none, and the board's pins,
// under the `pins` permission: moy_pin_write answers 1, or 0 for a pin the
// console will not drive; moy_pin_read the pin's level, or -1 for none. A wasm
// module makes them of moybyte.app's imports.
#ifndef __wasm__
int32_t moy_menuitem(int32_t index, const char *label);
int32_t moy_pin_write(int32_t n, int32_t v);
int32_t moy_pin_read(int32_t n);
#endif
// moy_menuitem as the Retro cart's published source calls it (`GONE`'s rule:
// it works until that cart is published again).
int32_t moybyte_menuitem(int32_t index, const char *label,
                         uint32_t label_n) MOYBYTE_APP_ROW(moybyte_menuitem);
#ifdef __wasm__
int32_t moybyte_dev_open(const char *name, uint32_t name_n, const char *cfg,
                         uint32_t cfg_n) MOYBYTE_APP_ROW(moybyte_dev_open);
int32_t moybyte_dev_set(int32_t h, const char *cfg, uint32_t cfg_n) MOYBYTE_APP_ROW(moybyte_dev_set);
int32_t moybyte_dev_get(int32_t h, const char *what, uint32_t what_n, void *value,
                        uint32_t value_cap) MOYBYTE_APP_ROW(moybyte_dev_get);

__attribute__((weak)) int32_t moy_menuitem(int32_t index, const char *label) {
    return moybyte_menuitem(index, label, label ? (uint32_t)__builtin_strlen(label) : 0u);
}
#define MOYBYTE_PINS_OPEN() moybyte_dev_open("pins", 4, "", 0)
#define MOYBYTE_PINS_SET(h, s, n) moybyte_dev_set(h, s, n)
#define MOYBYTE_PINS_GET(h, s, n, v) moybyte_dev_get(h, s, n, v, 4)
#include "moybyte/pins.h"
#endif

// A match's world in a word (docs/moy_cart_api.md, A match's world, compared),
// looked at where `ticks % MOYBYTE_MATCH_CHECK == MOYBYTE_MATCH_AT`. The call
// waits for the console, so a game with threads makes it from the one that
// runs update().
#define MOYBYTE_MATCH_CHECK 32
#define MOYBYTE_MATCH_AT 28
int32_t moybyte_match_digest(int32_t ticks, int32_t digest) MOYBYTE_APP_ROW(moybyte_match_digest);

#ifdef __wasm__
// moybyte.world
// The 2D event world (docs/moy_cart_api.md, "A compiled cart's event world"),
// for a game whose manifest sets one up; a wasm module's alone. An actor is a
// number that stays its own: once it is removed the number names nobody. A
// number is in pixels, pixels a second, degrees or seconds. What a Python cart
// has raised as an error ends the run with the same words.
typedef int32_t world_actor_t;      // 0: none
enum { WORLD_STAGE = 1, WORLD_WALL = 3 };       // no actor's number
enum { WORLD_LEFT = 1, WORLD_RIGHT, WORLD_UP, WORLD_DOWN };
// An actor's fields for world_get and world_set, from WORLD_CX on only read.
enum {
    WORLD_X = 0, WORLD_Y, WORLD_VX, WORLD_VY, WORLD_TILE, WORLD_FLIP, WORLD_HIDDEN, WORLD_TURN,
    WORLD_PLAYER, WORLD_SIZE, WORLD_GRAVITY = 12, WORLD_CX = 14, WORLD_CY, WORLD_LIVE, WORLD_SOLID_BODY
};
// ...and those that are a text, WORLD_TAG (its kind) only read.
enum { WORLD_ROT = 10, WORLD_SAY, WORLD_TAG = 13 };

// The cart's handler, called after update() for every event world_on asked
// for, `id` the one it gave: `self` the actor (WORLD_STAGE for the stage), `with`
// the other actor of a touch or an untouch, the player of a press, the side a
// bump was on (WORLD_LEFT...), else 0.
MOY_EXPORT("world_event") void world_event(int32_t id, world_actor_t self, int32_t with);

// A kind of actor, its props a JSON object of world.kind's:
// {"w": 14, "h": 12, "body": "area", "groups": ["things"]}. A kind's own fields are
// the cart's to keep, by world_slot.
void world_kind(const char *name, uint32_t name_n, const char *props, uint32_t props_n) MOYBYTE_WORLD(world_kind);
// world_event hears `event` of `who` (a kind or a group, who_n 0: the stage) as `id`.
void world_on(int32_t id, const char *who, uint32_t who_n, const char *event, uint32_t event_n,
              const char *filter, uint32_t filter_n) MOYBYTE_WORLD(world_on);

world_actor_t world_spawn(const char *kind, uint32_t kind_n, float x, float y) MOYBYTE_WORLD(world_spawn);
void world_remove(world_actor_t a) MOYBYTE_WORLD(world_remove);
void world_reset(void) MOYBYTE_WORLD(world_reset);
// Scene `name` (name_n 0: the one the run stands at) in place of what is there: its
// actors at `out` in the order of its rows, as many as `cap` bytes hold; how many.
int32_t world_load_scene(const char *name, uint32_t name_n, world_actor_t *out,
                         uint32_t cap) MOYBYTE_WORLD(world_load_scene);
float world_get(world_actor_t a, int32_t field) MOYBYTE_WORLD(world_get);
void world_set(world_actor_t a, int32_t field, float to) MOYBYTE_WORLD(world_set);
int32_t world_get_text(world_actor_t a, int32_t field, char *dst, uint32_t cap) MOYBYTE_WORLD(world_get_text);
void world_set_text(world_actor_t a, int32_t field, const char *text,
                    uint32_t text_n) MOYBYTE_WORLD(world_set_text);
// The actor's place, below the manifest's "actors" (256 where it names none):
// what the cart keeps its own fields of an actor by. A later actor takes a
// removed one's.
int32_t world_slot(world_actor_t a) MOYBYTE_WORLD(world_slot);

void world_move(world_actor_t a, float dx, float dy) MOYBYTE_WORLD(world_move);
void world_forward(world_actor_t a, float n) MOYBYTE_WORLD(world_forward);
void world_turn(world_actor_t a, float by) MOYBYTE_WORLD(world_turn);
void world_face(world_actor_t a, world_actor_t to) MOYBYTE_WORLD(world_face);
int32_t world_on_floor(world_actor_t a) MOYBYTE_WORLD(world_on_floor);

// `kind` is a kind or a group. The actors of one at `out`, as many as `cap`
// bytes hold; how many there are.
int32_t world_count(const char *kind, uint32_t kind_n) MOYBYTE_WORLD(world_count);
int32_t world_each(const char *kind, uint32_t kind_n, world_actor_t *out, uint32_t cap) MOYBYTE_WORLD(world_each);
int32_t world_within(world_actor_t a, const char *kind, uint32_t kind_n, float r, world_actor_t *out,
                     uint32_t cap) MOYBYTE_WORLD(world_within);
world_actor_t world_touching(world_actor_t a, const char *kind, uint32_t kind_n) MOYBYTE_WORLD(world_touching);
int32_t world_overlap(world_actor_t a, world_actor_t b) MOYBYTE_WORLD(world_overlap);
world_actor_t world_nearest(world_actor_t a, const char *kind, uint32_t kind_n,
                            float r) MOYBYTE_WORLD(world_nearest);
// The actor in the way, WORLD_WALL, or 0.
world_actor_t world_cast(float x, float y, float dx, float dy) MOYBYTE_WORLD(world_cast);
// What is solid at a point, the same; `skip` and the kind `but` do not count.
world_actor_t world_solid(float x, float y, world_actor_t skip, const char *but,
                          uint32_t but_n) MOYBYTE_WORLD(world_solid);
// The top edge of it, not a number where nothing is.
float world_top(float x, float y) MOYBYTE_WORLD(world_top);

// A timer of `a` or of WORLD_STAGE, once or again and again.
void world_after(world_actor_t a, float secs, const char *name, uint32_t name_n) MOYBYTE_WORLD(world_after);
void world_every(world_actor_t a, float secs, const char *name, uint32_t name_n) MOYBYTE_WORLD(world_every);
void world_send(const char *message, uint32_t message_n) MOYBYTE_WORLD(world_send);
void world_pause(int32_t on) MOYBYTE_WORLD(world_pause);
void world_step(void) MOYBYTE_WORLD(world_step);

void world_draw(void) MOYBYTE_WORLD(world_draw);    // draw_scene
void world_boxes(int32_t on) MOYBYTE_WORLD(world_boxes);
void world_log(int32_t on) MOYBYTE_WORLD(world_log);
// A word of everything in the world, for moybyte_match_digest, where the cart
// adds what it keeps itself.
int32_t world_digest(void) MOYBYTE_WORLD(world_digest);
#endif

#ifdef __cplusplus
}
#endif

#endif // MOYBYTE_CART_H
