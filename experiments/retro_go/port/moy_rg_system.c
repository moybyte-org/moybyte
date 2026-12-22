// Retro-Go's rg_system.c, its timer the emulator's clock (moy_rg_clock, the
// frames it has run: moy_rg.h), so the cores' frameskip, which reads the
// time a frame took, decides the same on every console; and on a chip its
// task messages renamed out of the way: port/moy_task.c's take their names,
// so every other file's calls reach those, whatever the link inlines.
#include "moy_rg.h"
#define rg_system_timer rg_system_timer_wall
#ifndef __wasm__
#define rg_task_send rg_task_send_polled
#define rg_task_peek rg_task_peek_polled
#define rg_task_receive rg_task_receive_polled
#define rg_task_messages_waiting rg_task_messages_waiting_polled
#endif
#include "rg_system.c"
#undef rg_system_timer

int64_t rg_system_timer(void) {
    return moy_rg_clock();
}
