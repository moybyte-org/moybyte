// moy_rows565: a P4's 15-bit picture (a PlayStation's video memory: red low,
// five bits a colour) into RGB565 words by its BitScrambler between two GDMA
// channels, the calling thread asleep meanwhile (moy_os.c's moy_rows_convert).
#ifndef MOY_ROWS565_H
#define MOY_ROWS565_H

#include <stddef.h>
#include <stdint.h>

#define MOY_ROWS_555_565 0              // sdk/include/moybyte/os.h's

#define MOY_ROWS565_W 1024              // pixels a row
#define MOY_ROWS565_H_MAX 256           // rows

// The h rows of w pixels (even) that start `pitch` bytes apart at `src`, one
// after another at `dst`. `dst` and its `room` bytes are whole cache lines of
// a game's start (moy_l2.h's MOY_L2_GAME_LINE), all of which this may write
// over or drop. 0, or an errno negated and `dst` not to be read: EINVAL,
// EBUSY (another's picture is at it), EIO.
int moy_rows565(uint32_t pid, void *dst, size_t room, const void *src, size_t pitch, int w, int h);

// The process is gone: what the first picture took goes back, where the last
// one was its.
void moy_rows565_free(uint32_t pid);

#endif // MOY_ROWS565_H
