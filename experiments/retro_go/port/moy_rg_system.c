// Retro-Go's rg_system.c on a chip, its task messages renamed out of the
// way: port/moy_task.c's take their names, so every other file's calls reach
// those, whatever the link inlines.
#define rg_task_send rg_task_send_polled
#define rg_task_peek rg_task_peek_polled
#define rg_task_receive rg_task_receive_polled
#define rg_task_messages_waiting rg_task_messages_waiting_polled
#include "rg_system.c"
