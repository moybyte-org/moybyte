// moy_behind: SERVICES BEHIND A GAME, on a chip whose services share the
// game's core (the S3s, MOY_TASK_SVC_CORE; nothing elsewhere).
//
// A service's task stands above the console's (moy_tasks.h), so a timer or a
// message is served when it comes. While a game is in front each stands below
// it: it runs in the wait for the next frame, and where a frame leaves none,
// for MOY_BEHIND_US at its end, the slice the scheduler gives Python's
// callbacks (runtime/system/scheduler.py). The loop says whether a game is in
// front once a frame, so the pause menu, the control center and the game's
// end put them back with the next.
//
// A service that holds a lock the game waits for runs at the game's priority
// until it lets go: every lock is a mutex with inheritance (moy_platform.h).
//
// THE SERVICES' CLOCK stands while a game's frame runs, so a callback is
// aborted for its own time and never the game's. What else runs between two
// frames is on that clock, so one over its slice is no overrun behind a game
// (moy_super.h): the frames are safe from it by its place.
#ifndef MOY_BEHIND_H
#define MOY_BEHIND_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_platform.h"

#define MOY_BEHIND_US 1000u

#ifdef MOY_ON_BOARD
// Its timer, made at the boot (moy_kernel_reserve), where the block splits no
// free run; without it a service stays as it was made.
bool moy_behind_ready(void);

// The calling task is a service's from here until `task` (NULL: the caller)
// leaves; moy_task_delete leaves for the one it deletes.
void moy_behind_join(void);
void moy_behind_leave(void *task);

// The loop's: its frame begins; and ends, whether it was a game's and whether
// it waits for the next.
void moy_behind_begin(void);
void moy_behind_frame(bool game, bool waits);

// Whether the calling task is a service's that stands behind a game now.
bool moy_behind_stands(void);

// The services' clock, in microseconds.
int64_t moy_behind_now_us(void);
#else
static inline bool moy_behind_stands(void) {
    return false;
}
static inline void moy_behind_join(void) {
}
static inline void moy_behind_leave(void *task) {
    (void)task;
}
static inline void moy_behind_begin(void) {
}
static inline void moy_behind_frame(bool game, bool waits) {
    (void)game;
    (void)waits;
}
static inline int64_t moy_behind_now_us(void) {
    return moy_now_us();
}
#endif

#endif // MOY_BEHIND_H
