// What native/moy_store/moy_save.c takes of a board, over pthreads: one saver
// task, the clock, and a mutex that gives up after HUNG_S with a word, since
// a wait that long is a deadlock.
#ifndef HARNESS_H
#define HARNESS_H

#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define MOY_HAS_PSRAM 1
#define HUNG_S 3

typedef pthread_t *TaskHandle_t;
typedef uint32_t TickType_t;
#define pdTRUE 1
#define MOY_TASK_SAVE 0

typedef struct {
    pthread_mutex_t mu;
} moy_mutex_t;
#define MOY_MUTEX_INIT { PTHREAD_MUTEX_INITIALIZER }

static inline int64_t moy_now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

static inline uint64_t moy_now_ms(void) {
    return (uint64_t)(moy_now_us() / 1000);
}

static inline TickType_t moy_ticks_by(uint32_t ms) {
    return ms;
}

static inline void hung_lock(pthread_mutex_t *m, const char *what) {
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    t.tv_sec += HUNG_S;
    if (pthread_mutex_timedlock(m, &t) != 0) {
        fprintf(stderr, "deadlock: %d s waiting for %s\n", HUNG_S, what);
        _Exit(3);
    }
}

static inline void moy_mutex_lock(moy_mutex_t *m) {
    hung_lock(&m->mu, "the saver's own lock");
}

static inline void moy_mutex_unlock(moy_mutex_t *m) {
    pthread_mutex_unlock(&m->mu);
}

bool moy_task_spawn(int id, void (*fn)(void *), void *arg, TaskHandle_t *out);
void moy_task_delete(int id, TaskHandle_t t);
uint32_t ulTaskNotifyTake(int clear, TickType_t ticks);
void xTaskNotifyGive(TaskHandle_t t);
void vTaskDelay(TickType_t ticks);

#endif
