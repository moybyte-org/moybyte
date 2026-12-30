// moy_screen_slot: a program's screen handed to the console, per process
// (its pid): what a compiled app or game in the Player presents
// (`moy_screen` and `moy_present`: an ELF game's rows, native/moy_elf/moy_os.c,
// runtime/run/elf_run.py; a WASI app's moybyte.os imports,
// native/moy_wasm/moy_wasi.c, runtime/run/wasi_run.py).
//
// THE SLOT is w x h pixels of `depth` bytes (1 palette indices, 2 RGB565),
// or a MIXED slot (MOY_SCREEN_SLOT_MIXED, a game built from a compiled
// cart's source: sdk/src/moycart.c) of two bytes a pixel whose every frame
// is one of three, by its size: w x h indices in the console's palette, the
// same followed by their own 256 colours (a palette frame, blit's), or
// w x h RGB565 words (a direct frame, blit565's). A MIXED slot's colours are
// little-endian, as the cart's blit565 hands them over, whatever the board's
// wire order: the board resolves the order as it shows the frame
// (native/moy_flush/moy_fold.h's LE565 and IDX8, the PPA's scale, or
// moy_screen_slot_wire). The slot is in the kernel's memory, opened by the
// program's runner on the VM's task as the program starts and closed at its
// end. Its frame has one writer at a
// time: FREE, the program's present copies its screen in (WRITING) and makes
// it READY; the console's frame call takes a READY one (TAKEN) and keeps it
// until a present waits with a newer one: a frame call lets it go (FREE)
// then and waits for that one, past its `max_ms`, so between frame calls the
// slot holds the last frame taken, which the console may show again from
// its memory (runtime/run/elf_run.py's `kept`). A stepped build lets it go
// at the call's start, since its program presents after the call returns.
// A present while the frame is not FREE waits for it, in slices, and
// answers EINTR once the slot is closed.
//
// THE LEND. While the console lends (moy_screen_slot_lend: the kernel's
// front, which shows a frame from wherever it lies), a present does not
// copy: the slot holds the program's pointer (a palette frame's colours
// copied in, 512 bytes) and the present returns once the console no longer
// reads the program's pixels. To the program that is a copy that returned
// later: its pixels are its own again when present returns. Once the
// console's show of the frame it took is fenced it says what it keeps of it
// (moy_screen_slot_shown): its own copy, which lets the program go at once,
// the copy the frame taken from then; or none, and the slot copies the frame
// in. The lend's end writes the frame shown into the
// slot, as a copying present would have left it.
//
// THE HOLD. A program that draws in more than one picture leaves the one it
// presented alone for longer than its present takes, and says so
// (moy_present_hold): a frame it presents under a hold stays as it is until
// its next present has returned. A console with the lever for it then shows
// the frame from the program's own memory, copying nothing: it hands the
// frame's own address back as what it keeps, which lets the program go, and
// reads it until the next frame is taken. What of the board still reads it
// (moy_screen_slot_reads) is waited out before the program may draw there
// again and before its memory can go: at the show of a frame that is not
// held, at the lend's end, which copies the frame in, and at the slot's close.
// A console without the lever takes a held frame as any other.
//
// THE FRAME MESSAGE: each frame call says the system's "frame" message,
// [held, pressed, ms, words...], to the process: posted where its queue is
// empty, and where the last one still waits unread, that one renewed in its
// place (moy_evq_renew). So a slow program is never flooded and starts its
// next picture from the buttons of the last frame call, not of the one its
// last picture started at. The frame loop in sdk/include/moybyte/frame.h
// reads it. A message renewed says:
//   the milliseconds of every call since the last one read, added up;
//   each button's changes since then one a message, in their order: a button
//     tapped while the program drew is held in one message and let go in the
//     next, and one let go and pressed again is let go in between. A button
//     owes three changes at most, its last ones, and a press reads as pressed
//     in the message that holds it;
//   the pointer where it is now, but a press the program has not read stays
//     at the place it was made until it is read;
//   the key, the steps and the key's repeats it had, or the call's own. Where
//     both have one the call is refused (no SENT), and its caller keeps them
//     for the next, as it does while another message fills the queue;
//   every other word as it is now.
// A match's frame (its seed set) is a tick: posted each as it is, never
// renewed.
//
// THE PROGRAM'S CALLS. A row the program calls that runs on the VM's task is
// a hop on the VM's queue (moy_vmq_hop), and the VM's task may be the one
// waiting in the frame call: a hop queued kicks the slot of its pid, and the
// frame call serves the queue (moy_vmq_serve) before it waits on, so a
// program's calls cost a frame nothing past their own work.
#ifndef MOY_SCREEN_SLOT_H
#define MOY_SCREEN_SLOT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_SCREEN_SLOTS 4u             // programs with a screen at once
#define MOY_SCREEN_SLOT_MIXED 3         // a depth: indices or RGB565, frame by frame
#define MOY_SCREEN_SLOT_IN 24           // words a frame message carries at most (MOY_OS_FRAME_WORDS)
#define MOY_SCREEN_SLOT_IN_SEED 17      // the word set in a match's frame alone (MOY_OS_FRAME_IN_SEED)

// The VM's task. Open: 0, or an errno negated (ENOSPC every slot another's,
// EINVAL a size or depth refused, ENOMEM). Close: the slot freed, a present
// waiting on it answered EINTR.
int moy_screen_slot_open(uint32_t pid, int w, int h, int depth);
void moy_screen_slot_close(uint32_t pid);

// Any task: the slot's size and depth (a MIXED slot's MIXED): 0, or -ENODEV
// for none.
int moy_screen_slot_size(uint32_t pid, int *w, int *h, int *depth);

// The program's thread: its screen, `n` bytes (w * h * depth; a MIXED
// slot's w * h indices or 2 * w * h RGB565), copied into the slot, waiting
// while the last is not let go. 0, or an errno negated (ENODEV no slot,
// EINVAL a size not the slot's, EINTR the slot closed).
int moy_screen_slot_present(uint32_t pid, const void *px, size_t n);
// The same for a MIXED slot's palette frame whose colours lie apart: `n`
// (w * h) indices at `px` and their 256 little-endian RGB565 colours at
// `lut`.
int moy_screen_slot_present_lut(uint32_t pid, const void *px, size_t n, const uint16_t *lut);

// A SIZED FRAME. The program's thread: its frames from the next present on
// are `fw` x `fh` RGB565 words (a present's `n` then 2 * fw * fh), shown
// scaled into the rectangle (x, y, w, h) of its screen, the rest of the
// screen black; fw and fh 0: the screen's own size again. Every reader of the
// slot sees the screen's size: the slot scales a sized frame by nearest as it
// copies it in, and a sized frame lent or kept is read through
// moy_screen_slot_sized_frame alone. 0, -ENODEV, or -EINVAL (a rectangle
// outside the screen, a side over MOY_SCREEN_SLOT_SIZED_MAX, an indexed
// screen).
#define MOY_SCREEN_SLOT_SIZED_MAX 1024
int moy_screen_slot_sized(uint32_t pid, int fw, int fh, int x, int y, int w, int h);
// The program's thread. THE HOLD (above): from the next present on, `on`
// says that a frame presented stays as it is until the present after it has
// returned; off, until its own has. 0, or -ENODEV.
int moy_screen_slot_hold(uint32_t pid, int on);
// The console's task: the sized frame lent or kept, its words, and `g` its
// fw, fh, x, y, w, h; NULL where the frame held is the screen's size.
const uint8_t *moy_screen_slot_sized_frame(uint32_t pid, int g[6]);

// THE PICTURE'S PLACE, a P4's glass. Its PPA scales by sixteenths, so a sized
// frame the glass scales itself is, each way, the largest of them that fits
// the module's rectangle, centred in it: `g` as above, the screen lying at
// (ox, oy) of the glass, `s16` sixteenths of its size. The rectangle's shape is the module's
// word (a console's dots are not square). False: smaller than the engine's
// step.
typedef struct {
    int16_t x, y, w, h;                 // where the picture is on the glass
    int16_t sx, sy;                     // its scales, in sixteenths
} moy_sized_t;
bool moy_sized_place(const int *g, int ox, int oy, int s16, moy_sized_t *p);
// The console's task: the glass that shows this slot's sized frames scales
// them itself, its screen at `s16` sixteenths; 0, the slot's as long as none is
// said: no glass does. The slot's own copy then lies on the screen pixels
// nearest that place, so a picture the console draws from the slot (under the
// pause card, a notice) is where the glass had it.
void moy_screen_slot_glass(uint32_t pid, int s16);

// The console's task. THE LEND (above): `on` lends from the next present;
// off, a frame still lent or kept as the console's copy is written into the
// slot first (the console's show of it fenced).
void moy_screen_slot_lend(uint32_t pid, int on);
// The console's task, once a frame call took a frame and the console's show
// of it is fenced: `kept` the copy of the frame's pixels (its indices, or its
// words) the console keeps until its next show or the lend's end, which lets
// a lent frame go now, or NULL for none, which copies it into the slot. A
// held frame's own address: the console reads it from there.
void moy_screen_slot_shown(uint32_t pid, const uint8_t *kept);
// ...and a console that reads no frame twice (a game's own start): the lent
// frame goes with nothing kept or copied, the slot's pixels the ones before.
void moy_screen_slot_let_go(uint32_t pid);
// The console's task: whether the frame lent is a held one (THE HOLD).
bool moy_screen_slot_held(uint32_t pid);
// The console's task: `done`, which returns once the board reads no held
// frame of this slot any more, a bounded wait (NULL: it shows none). The slot
// calls it with `ctx`, on this task, where the program's memory is about to be
// its own again.
void moy_screen_slot_reads(uint32_t pid, void (*done)(void *ctx), void *ctx);

// The VM's task, once a frame: the frame message said (THE FRAME MESSAGE),
// or posted whatever waits where the frame is a match's, each a tick its
// console held until the last was read (runtime/run/elf_run.py's
// lockstep_ready) and what waits before it a message for that tick (its arguments followed by the `n_in` words at `in`; none at all
// where `n_in` is below 0: a match's tick the program has not taken yet,
// whose frames it still presents, moy_os.h's moy_os_game_serve), then up to
// `max_ms` waiting for a present (the frame taken let go to it), the
// program's hops served meanwhile (0 where no task can block: stepped). A
// mask: MOY_SCREEN_SLOT_SENT where the message has what the call said,
// MOY_SCREEN_SLOT_SHOWN where a newer frame was presented and taken, and
// with SHOWN the MIXED slot's kind of frame, DIRECT or PALETTE (none: indices);
// -ENODEV for no slot.
#define MOY_SCREEN_SLOT_SENT 1
#define MOY_SCREEN_SLOT_SHOWN 2
#define MOY_SCREEN_SLOT_DIRECT 4        // RGB565 words
#define MOY_SCREEN_SLOT_PALETTE 8       // indices, then their 256 colours
#define MOY_SCREEN_SLOT_PAL_BYTES 512u  // a palette frame's colours
int moy_screen_slot_frame(uint32_t pid, uint32_t held, uint32_t pressed, uint32_t ms,
                          const int32_t *in, int n_in, uint32_t max_ms);
// The VM's task: the wait of a frame call alone, no message posted: up to
// `max_ms` more for the present of a frame whose message a call with
// `max_ms` 0 posted. Its mask (never SENT), or -ENODEV.
int moy_screen_slot_await(uint32_t pid, uint32_t max_ms);
// Any task: a hop of process `pid` queued (moy_vmq_hop): the frame call
// waiting on its slot, if one has a slot, woken to serve it.
void moy_screen_slot_kick(uint32_t pid);
// The slot's pixels, for its life (between frame calls, the last frame a
// call took), `depth` the bytes a pixel it holds (a MIXED slot's 2); NULL
// for none.
const uint8_t *moy_screen_slot_pixels(uint32_t pid, int *w, int *h, int *depth);
// Any task: the 256 wire-order colours of the frame the slot holds into
// `out` -- a palette frame's own, or the console's 64 `wire64` (already in
// the wire order) for indices -- and its kind; -ENODEV for no slot.
int moy_screen_slot_lut(uint32_t pid, uint16_t *out, const uint16_t *wire64, int swapped);
// The console's task, between frame calls: the frame the slot holds written
// into `dst`, a canvas `stride` pixels a row, at its origin, in the wire
// order (`swapped`: byte-swapped words); indices in the console's palette
// through `wire64`, its 64 colours in that order. 0, or -ENODEV for no slot
// or nothing presented yet.
int moy_screen_slot_wire(uint32_t pid, uint16_t *dst, int stride, const uint16_t *wire64,
                         int swapped);

#endif // MOY_SCREEN_SLOT_H
