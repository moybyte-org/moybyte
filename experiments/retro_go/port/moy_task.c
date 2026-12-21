// Retro-Go's task messages on a chip, blocking. Its SDL2 target passes a
// message by polling with SDL_Delay(1) (rg_system.c's rg_task_send, _peek,
// _receive), and a board's sleep is whole scheduler ticks
// (moy_os.c's moy_os_doze), so each frame the display task was handed cost
// the emulator and the display tens of milliseconds. These take the names
// (port/moy_rg_system.c renames Retro-Go's), so its callers reach them.
//
// A task's one-message slot is in g_slot, made at its first message; the SDK
// has no condition variables, and its mutex is a binary semaphore any thread
// may give (step_pthread.c), so `full`, held empty, is the receiver's wait
// for a message and `room`, held empty while the slot is full, the sender's.
#include <pthread.h>

#include "rg_system.h"

#define SLOTS 4

typedef struct {
    rg_task_t *task;
    rg_task_msg_t msg;
    int waiting;
    pthread_mutex_t full, room;
} slot_t;

static slot_t g_slot[SLOTS];
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;

static slot_t *slot_of(rg_task_t *task) {
    if (task == NULL) {
        return NULL;
    }
    pthread_mutex_lock(&g_lock);
    slot_t *s = NULL;
    for (int i = 0; i < SLOTS && s == NULL; i++) {
        if (g_slot[i].task == task) {
            s = &g_slot[i];
        } else if (g_slot[i].task == NULL) {
            s = &g_slot[i];
            s->task = task;
            pthread_mutex_init(&s->full, NULL);
            pthread_mutex_init(&s->room, NULL);
            pthread_mutex_lock(&s->full);
        }
    }
    pthread_mutex_unlock(&g_lock);
    return s;
}

bool rg_task_send(rg_task_t *task, const rg_task_msg_t *msg) {
    slot_t *s = slot_of(task);
    if (s == NULL || msg == NULL) {
        return false;
    }
    pthread_mutex_lock(&s->room);
    pthread_mutex_lock(&g_lock);
    s->msg = *msg;
    s->waiting = 1;
    pthread_mutex_unlock(&g_lock);
    pthread_mutex_unlock(&s->full);
    return true;
}

static bool take(rg_task_msg_t *out, int consume) {
    slot_t *s = slot_of(rg_task_current());
    if (s == NULL || out == NULL) {
        return false;
    }
    pthread_mutex_lock(&s->full);
    pthread_mutex_lock(&g_lock);
    *out = s->msg;
    if (consume) {
        s->waiting = 0;
    }
    pthread_mutex_unlock(&g_lock);
    pthread_mutex_unlock(consume ? &s->room : &s->full);
    return true;
}

bool rg_task_peek(rg_task_msg_t *out) {
    return take(out, 0);
}

bool rg_task_receive(rg_task_msg_t *out) {
    return take(out, 1);
}

size_t rg_task_messages_waiting(rg_task_t *task) {
    slot_t *s = slot_of(task ? task : rg_task_current());
    if (s == NULL) {
        return 0;
    }
    pthread_mutex_lock(&g_lock);
    int n = s->waiting;
    pthread_mutex_unlock(&g_lock);
    return (size_t)n;
}
