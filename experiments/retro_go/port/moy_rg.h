// The port's two halves (README.md): moy_sdl.c, SDL2's window, keyboard and
// audio over the cart and the cart's hooks, the same on every target; and the
// step, which runs Retro-Go's threads and lets the emulator run one frame an
// update: step_pthread.c on a chip (threads), step_coro.c in wasm
// (coroutines under Asyncify).
#ifndef MOY_RG_H
#define MOY_RG_H

#include <stddef.h>
#include <stdint.h>

void moy_rg_main(void);         // the core's entry (main_<core>.c), the emulator's thread

// THE SAME GAME ON TWO CONSOLES (README.md): what the emulator does is a
// function of the ROM and each update's buttons alone. The step takes the
// update's buttons where the emulator waits (moy_rg_sample, moy_sdl.c), and
// counts its frames (moy_rg_frame), which are its clock (rg_system_timer,
// moy_rg_system.c). A run that starts with two players is a match's, or a
// shared screen's: its emulator reads only the ROM (moy_rg_readable), and
// its wall clock stands at MOY_RG_MATCH_TIME.
#define MOY_RG_MATCH_TIME 0
// The pmem cell the library sets for a ROM it opens to host a match with,
// which its module takes at its first update by opening the console's
// Multiplayer screen (library.c, moy_sdl.c).
#define LOBBY_CELL 0
// There while a game's newest save is not in its file, for the library to say:
// the last write is made as the console closes the game, with no screen left.
// It is empty, which a full storage has room for.
#define UNKEPT "saves/unkept"
#define UNKEPT_N ((int32_t)sizeof UNKEPT - 1)
#define UNKEPT_IS_THERE() (moy_list(UNKEPT, UNKEPT_N, 0, (char[16]){0}, 16) >= 0)   // a read says 0 of none
int moy_rg_match(void);
// As each update starts (moy_rg_match.c): the game's own row on the pause
// card, and in a match the emulator's state, told the console.
void moy_rg_update(void);
int moy_rg_readable(const char *name);
void moy_rg_sample(void);
// WHAT THE CONSOLES COMPARE. The emulator's state as one number, each
// module's own (moy_rg_state.c, gba.c, gen.c, ps1.c): what the game stands on,
// and nothing that differs between a drawn frame and a skipped one. As an
// update has taken its buttons and the emulator waits, moy_rg_stand
// (moy_rg_match.c) takes the state the updates before left: in a match of every
// MOYBYTE_MATCH_CHECK the one the consoles look at (cart.h's
// moybyte_match_digest), and in a --state build (build.py) of each, into the
// cells below, with whether the module took the run for a match's, and every
// STATE_LINE updates as a line of the run's log ("RGS <match> <update>
// <state>"), which a board's `dmesg` shows.
void moy_rg_stand(void);
uint32_t moy_rg_state(void);
#define MOY_RG_HASH 2166136261u
uint32_t moy_rg_hash(uint32_t h, const void *p, size_t n);      // FNV-1a, a word at a time
// A large RAM's: MOY_RG_PART of it a call, the next part at the next check
// (all of it in a --state build), so a check costs no more than one.
#define MOY_RG_PART (128u * 1024u)
uint32_t moy_rg_ram(const void *ram, size_t n);
#define STATE_MATCH 253
#define STATE_TICK 254
#define STATE_HASH 255
#define STATE_LINE 32
void moy_rg_frame(void);
int moy_rg_draws(void);         // whether the frame the emulator runs next is its batch's last,
                                // the one shown: a core draws that one alone (the patch)
int moy_rg_take(void);          // the newest finished picture taken for draw(); whether there was one
void moy_rg_scale(uint16_t *out);       // it, scaled into a canvas (moy_rg_display.c)
void moy_rg_show(void);         // a batch ended: its picture is the one draw() shows (moy_sdl.c)
int64_t moy_rg_clock(void);     // microseconds: the frames emulated at 60 a second

// The emulator's thread made and booted to its first frame (on a chip as
// it runs beside the console); then `n` frames of it an update, the
// update's buttons taken first (a batch ahead on a chip, step_pthread.c),
// Retro-Go's other threads running meanwhile.
void step_start(void);
void step_frames(int n);
// The emulator's frame boundary, where each core's loop and Retro-Go's
// menus read the buttons (moy_rg_input.c): the frame it ran is done, and
// the next waits for an update. Retro-Go's other waits, a yield or a delay,
// end no frame, so the frames its boot takes, however its threads meet,
// are the same on two consoles. Another thread's call returns at once.
void step_boundary(void);

// Guards what the emulator's thread hands the cart's hooks (the frame, the
// sound): a mutex natively, nothing between coroutines.
void step_lock(void);
void step_unlock(void);

// THE ROOM A CORE STARTS IN (moy_rg_room.c, a chip's modules). moy_rg_start
// runs a core's `start`, and answers 0 where it ended at a block the console
// had no room for. A core that boots on a thread of its own has
// moy_rg_starting instead: from then on such a block calls `end` on that
// thread, which does not return, until moy_rg_starting(NULL) as the core
// plays, when each caller has its NULL again. moy_rg_room_short is a block of `n` bytes that did not come from
// malloc or calloc and failed; moy_rg_room_spare names a size a core asks for
// until there is no more, whose NULL is its own to answer; moy_rg_room_try is
// a block a core asks for to see whether it is there, not cleared, and its
// NULL ends no start; moy_rg_room_draw, in draw(), says on the
// screen what was wanted and what there was, and answers whether it did.
// moy_rg_opened_kib is how much of the game's file the console made room for
// (runtime/system/cart_modules.py's `heap`), in KB; -1 where it did not say.
#ifdef __wasm__
static inline int moy_rg_opened_kib(void) {
    return -1;
}
static inline int moy_rg_start(void (*start)(void)) {
    start();
    return 1;
}
static inline void moy_rg_room_short(size_t n) {
    (void)n;
}
static inline void moy_rg_room_spare(size_t n) {
    (void)n;
}
static inline int moy_rg_room_draw(void) {
    return 0;
}
static inline int moy_rg_play(void (*frame)(void)) {
    frame();
    return 1;
}
#else
int moy_rg_opened_kib(void);
int moy_rg_start(void (*start)(void));
void moy_rg_starting(void (*end)(void));
void moy_rg_room_short(size_t n);
void moy_rg_room_spare(size_t n);
void *moy_rg_room_try(size_t n);
int moy_rg_room_draw(void);
// ONE WINDOW. A P4's module reaches its mappings through the five slots a core
// has for them (native/moy_elf/moy_umode.h, THE PMP), and a block of 64 KB or
// more is a mapping of its own: a core that goes over more of them than that in
// a frame has a trap at each one a slot was taken from. This makes the large
// blocks asked for from here on pieces of one mapping of `n` bytes, where the
// console has that and `beside` more, each in one piece; else they are taken as
// they are without it. A build with MOY_RG_WINDOW has it (build.py).
void moy_rg_window(size_t n, size_t beside);
// A PART OF THE GAME THAT CANNOT BE READ: a card pulled out, or one that
// fails. A core that reads its game's file as it plays does so through
// moy_rg_fetch, `n` bytes from `at` on of a file that has them, and runs its
// frames in moy_rg_play, on the thread it plays on. Where the file fails
// twice, the fetch does not return: the frame ends there, moy_rg_play answers
// 0 then and ever after, and moy_rg_room_draw says why. Never a byte of
// anything else reaches the game. In a start, it ends the start.
int moy_rg_play(void (*frame)(void));
void moy_rg_fetch(const char *name, uint32_t at, void *to, uint32_t n);
#endif
// Ends a Retro-Go core's start from its front end, on a file it cannot play:
// draw() says why. It does not return.
_Noreturn void moy_rg_refuse(const char *why);

// THE SAVE (moy_rg_save.c; README.md, Saves): a game's battery memory, kept
// as one written file of the cart's, `saves/<name>.<id>.sav`. `mem` is that
// memory, `cap` its most bytes; `tail`, where a core has one, `tail_n` bytes
// the file keeps after it, made by `fill` before a write and never watched
// (a cartridge clock, which ticks). The open, after the core has the ROM and
// before it runs a frame, names the file by the ROM's content, reads it into
// `mem` and `tail`, and answers the bytes it read. A match's run opens none.
typedef struct {
    void *mem;
    uint32_t cap;
    void *tail;
    uint32_t tail_n;
    void (*fill)(void);
} moy_rg_save_t;
int32_t moy_rg_save_open(const char *rom, const moy_rg_save_t *s);
void moy_rg_save_size(uint32_t n);      // how much of `mem` is the save now (`cap` until told)
void moy_rg_save_frame(void);   // an emulated frame ended, the emulator between two
int moy_rg_save_said(void);     // whether a write that failed is being said
void moy_rg_save_end(void);     // the module quits: what is unwritten is written now
void moy_rg_save_draw(void);    // in draw(), over the frame blitted: the notice
void moy_rg_core_save(void);    // a Retro-Go core's open, from its front end (save_core.c)

#endif
