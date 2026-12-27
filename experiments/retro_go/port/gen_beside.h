// What runs beside the emulator (gen_beside.c): the picture's lines and the
// FM chip's sound.
#ifndef GEN_BESIDE_H
#define GEN_BESIDE_H

#include "clownmdemu.h"
#include "gen_lines.h"

// The console is up, its FM chip as it starts: a thread, where there is one
// to be had, does the work from here; the emulator does it all where not.
// False with no memory.
int gen_beside_start(ClownMDEmu *emu);
// A piece of that work done by the emulator's thread, with nothing else to
// do: false where there is none, or the other is at it.
int gen_beside_help(void);

// -- the lines
// A record to fill for the next line, then the line is given to be drawn.
gen_line_t *gen_line_next(void);
// A place for a line's registers, where they are not the last line's.
gen_regs_t *gen_regs_next(void);
void gen_line_give(void);
// Waits until every line given is drawn, drawing them too: the drawer's chip.
VDP *gen_lines_settle(void);
// A picture's last line is given: it is done once every line before is drawn,
// which nobody waits for here. The pictures done, a count, and a wait for the
// one after the first `seen`, which must have been begun.
void gen_picture_end(void);
uint32_t gen_pictures(void);
void gen_picture_await(uint32_t seen);
// The lines given and not drawn.
extern uint32_t g_gen_lines_given, g_gen_lines_drawn;
static inline uint32_t gen_lines_behind(void) {
    return __atomic_load_n(&g_gen_lines_given, __ATOMIC_SEQ_CST) - __atomic_load_n(&g_gen_lines_drawn, __ATOMIC_SEQ_CST);
}

// -- the FM chip
// The emulator's own chip has moved on n samples: its timers and what they
// leave a game to read go here, and the sound is owed.
void gen_fm_run(FM *fm, uint32_t n);
// An update's end: what is owed is asked for, and made down to two frames'
// worth, which the thread may trail by, or with `all` to the last.
void gen_fm_flush(int all);
// The samples made, for gen.c to bring to the stream's rate: stereo, on
// whichever thread made them, one at a time and in order.
void gen_fm_made(const cc_s16l *samples, uint32_t n);

// Adds `frames` samples of the chip to `out`, as FM_OutputSamples (gen_fm.c),
// each with its own byte played (the chip's dac_sample) where `dac` has them.
// They are made up to GEN_FM_RUN at a time, and cost least so.
#define GEN_FM_RUN 64
void gen_fm_samples(FM *fm, cc_s16l *out, uint32_t frames, const uint16_t *dac);

// A --prof build's: the microseconds the second thread has not slept, the
// clock `now`.
int64_t gen_beside_awake(int64_t now);

#endif
