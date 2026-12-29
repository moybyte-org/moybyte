// moy_super: the one supervisor of background callbacks (docs/os_2026-11/
// processes.md section 1, "The service model", and section 3's rungs), for
// every tier: the Python scheduler's wakes and asyncio steps, a Lua service's
// callbacks, a compiled service's events alike.
//
// A tier runs each callback under its own abort at MOY_SUPER_ABORT_US (the
// Python guard's timer, a Lua count hook) and charges what it cost here.
// A callback over MOY_SUPER_SLICE_US is an OVERRUN:
//
//   the first overrun          a warning in the OS log
//   every later one, and
//   every aborted callback     a strike, logged at err
//   MOY_SUPER_STRIKES strikes  the process is SUSPENDED: its tier serves none
//                              of its wakes until the pause is over
//
// Each MOY_SUPER_HEAL_US without an overrun takes one rung back, a strike
// before the warning, so a long-lived service's rare spikes never add up to
// its suspension.
//
// A PAUSE ENDS BY ITSELF: after a minute the process is served again with its
// rungs from the start, the next pause is five minutes, the third and every
// later one thirty (MOY_SUPER_PAUSES), and one that comes MOY_SUPER_CALM_S or
// more after the last ended is a first one again. So a service that was slow
// for a while (a network that hung) works on with nobody there, and one that
// always is costs a few callbacks each half hour. It is the clock alone that
// ends one, asked where a tier asks (moy_super_held): no timer, and it runs
// through a VM stop. moy_super_resume ends it now, and starts the pauses
// afresh, as a new start does. moy_super_tell is the person's side: once for
// each such series, whoever asks first, and at most once in MOY_SUPER_CALM_S
// for one app, whatever process it is by then: a Python service is a new one
// after each VM stop. Within that time the series stays untold, for whoever
// asks at a later pause of it. That memory is the kernel's until a reset.
//
// The system (pid 0 and 1) is never struck. A program whose screen the
// console shows (moy_screen_slot.h: a WASI or native app in the Player) is
// struck only by its tier's aborts: each of its wakes draws a frame the
// console asked for, a frame of the console's pace and not a background
// callback, and its time on the clock is the time its task was given, which
// a loaded console takes from it. So is a service on a task of its own that
// stands behind a game (moy_behind.h): it takes no time from a frame. A charge within the slice and not
// aborted is not a call a tier makes: it changes nothing. The rows are
// keyed by pid, the oldest forgotten when MOY_SUPER_ROWS are taken; a new
// start is a new pid, so its rungs start afresh. Any task may call.

#ifndef MOY_SUPER_H
#define MOY_SUPER_H

#include <stdbool.h>
#include <stdint.h>

#define MOY_SUPER_SLICE_US 20000u       // a callback over this is an overrun
#define MOY_SUPER_ABORT_US 300000u      // a tier's abort: past a collection's pause
#define MOY_SUPER_STRIKES 3u            // strikes to suspension
#define MOY_SUPER_ROWS 24u
#define MOY_SUPER_PAUSES { 60u, 300u, 1800u }   // seconds, the last repeated
#define MOY_SUPER_CALM_S 3600u
#define MOY_SUPER_TOLD 8u               // the apps last told of, the oldest forgotten
#ifndef MOY_SUPER_HEAL_US
#define MOY_SUPER_HEAL_US 60000000      // a clean stretch this long takes one rung back
#endif

// What a charge did.
enum { MOY_SUPER_FINE = 0, MOY_SUPER_WARNED = 1, MOY_SUPER_STRUCK = 2, MOY_SUPER_SUSPENDED = 3 };

// A callback of process `pid` cost `cost_us`, `aborted` where its tier's abort
// ended it: the rung it reached, logged under `pid`.
int moy_super_charge(uint32_t pid, uint32_t cost_us, bool aborted);
// Whether `pid` is suspended.
bool moy_super_held(uint32_t pid);
// How long `pid`'s pause still lasts, in ms; 0 where it is not suspended.
uint32_t moy_super_pause(uint32_t pid);
// Whether `pid` was suspended and nobody was told of this series of pauses,
// nor of its app within the hour: true once, over or not.
bool moy_super_tell(uint32_t pid);
// Whether the person may be told of app `app` now, `again_s` seconds past the
// last time: true counts as told. A name of its own ("down:ID") is told apart
// from the app's pauses: its service's crashes (scheduler.py's `_later`).
bool moy_super_tell_app(const char *app, uint32_t again_s);
// A suspended `pid` served again, its rungs from the start: whether it was.
bool moy_super_resume(uint32_t pid);
// `pid`'s overruns and strikes standing (0 and 0 for none); a pause that is
// over is logged here, where every tier reads its rungs.
void moy_super_info(uint32_t pid, uint32_t *overruns, uint32_t *strikes);
// `pid` ended: its row forgotten.
void moy_super_forget(uint32_t pid);
// Every row forgotten (a test's teardown).
void moy_super_reset(void);

#ifndef MOY_ON_BOARD
extern int64_t moy_super_ahead_us;      // added to the clock: a test's hour in no time
#endif

#endif // MOY_SUPER_H
