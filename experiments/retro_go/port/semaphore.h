// The core's sound thread counts its work with POSIX semaphores
// (dfsound/spu.c), which a module has none of: a count, and a mutex as a
// binary semaphore any thread may give, held but while a waiter is owed its
// wake. One waiter a semaphore; a call that need not wait or wake makes no
// system call.
#pragma once
#include <pthread.h>

typedef struct {
    int count;                          // below 0: the waiter's
    pthread_mutex_t owed;
} sem_t;

static inline int sem_init(sem_t *s, int shared, unsigned value) {
    (void)shared;
    s->count = (int)value;
    return pthread_mutex_init(&s->owed, NULL) || pthread_mutex_lock(&s->owed);
}

static inline int sem_destroy(sem_t *s) {
    pthread_mutex_unlock(&s->owed);
    return pthread_mutex_destroy(&s->owed);
}

static inline int sem_post(sem_t *s) {
    return __atomic_fetch_add(&s->count, 1, __ATOMIC_ACQ_REL) < 0 ? pthread_mutex_unlock(&s->owed) : 0;
}

static inline int sem_wait(sem_t *s) {
    return __atomic_fetch_sub(&s->count, 1, __ATOMIC_ACQ_REL) <= 0 ? pthread_mutex_lock(&s->owed) : 0;
}
