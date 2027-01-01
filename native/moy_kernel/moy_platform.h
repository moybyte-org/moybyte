// moy_platform: what a native module is built for, decided once, and the
// clock and the mutex every module shares. Every image reaches it through the
// kernel's include directory, and a host or cart build through its own -I;
// only a board's mutex is out of line (moy_platform.c).
//
// WHAT IT IS BUILT FOR, one of three:
//   MOY_ON_BOARD   an ESP-IDF image. ESP_PLATFORM is not defined for a
//                  usermod's sources on the esp32 port (the executable
//                  compiles them too, and its copy is linked), so a board is
//                  known by a header only ESP-IDF has.
//   MOY_THREADS    a host with POSIX threads (the host library, the desktop
//                  MicroPython).
//   MOY_BROWSER    the browser's WebAssembly build: no threads, so a mutex
//                  is no lock at all and a caller is stepped, never blocked.
// Each is defined (to 1) only where it holds: test it with #ifdef or #if.
//
// WHAT IT HAS: MOY_HAS_PSRAM, a board whose image is built with PSRAM
// (CONFIG_SPIRAM), defined (to 1) only there. Without it (the ESP32-C3 has no
// PSRAM to fit) a block or a task stack placed in PSRAM is the one internal
// heap's (moy_kmem.h, moy_tasks.h), and the kernel keeps no small-block pool
// (moy_kernel.h).
//
// INCLUDE IT FIRST, before any system header. A host built -std=c99 sees no
// POSIX unless asked, and the clock below is POSIX's; this header asks, and
// the ask only takes before the C library's first header.
//
// THE CLOCK. moy_now_us() and moy_now_ms() read one monotonic clock from an
// arbitrary origin: esp_timer on a board (safe from an ISR: always inlined),
// CLOCK_MONOTONIC elsewhere.
//
// THE WALL CLOCK. moy_unix_time() is the wall clock in seconds since 1970 on
// every tier, which moybyte.clock() answers, an alarm is set by and every
// stamp is on. A board's system clock counts from 2000, MicroPython's epoch
// on the esp32 port (machine.RTC sets it so, and the WiFi driver sets NTP's
// answer MOY_CLOCK_EPOCH back, moy_wifi.c); the unix port, the browser and
// the host count from 1970. So time(), gettimeofday and CLOCK_REALTIME are
// nobody's answer as they stand (tests/test_wall_clock.py). Who reads it
// includes <time.h>: on a board that brings newlib's BSD names with it
// (`quad` is a macro there), too many for every module.
//
// THE MUTEX. moy_mutex_t is a lock a task may hold across a wait or an
// allocation, plain (MOY_MUTEX_INIT) or recursive (MOY_RMUTEX_INIT), made at
// its first use so a static one costs nothing until then. On a board it is
// a FreeRTOS mutex: its control block made in PSRAM at that use where the
// board has PSRAM (a static one is a handle's worth of internal .bss, and it
// is never taken with the cache off or from an ISR), in the struct's own
// buffer where it has none (a block made mid-session would split that one
// heap for good); with threads a pthread mutex;
// in the browser nothing. One inside a block made at run time takes
// moy_mutex_init and, before the block is freed, moy_mutex_destroy. It is not
// moy_sync.h's critical section, which is
// held around a few loads and stores and never across a wait.
//
// THE TURN. moy_turn_t is a lock held for a long piece of work that takes
// other locks on the way (a server's whole pass). FreeRTOS lends a mutex's
// holder its waiter's priority and takes it back only when the holder has no
// mutex left, so under an outer mutex one short wait of the Wi-Fi task for
// lwIP's lock keeps the holder above the screen's feeder until that outer one
// is let go. A turn is a binary semaphore: it lends nothing and counts as no
// mutex. Its holder may take it again. The feeder's band-gap gate
// (moy_flush.h) is a binary semaphore for the same reason.

#ifndef MOY_PLATFORM_H
#define MOY_PLATFORM_H

#if defined(__has_include)
#if __has_include("esp_heap_caps.h")
#define MOY_ON_BOARD 1
#endif
#endif

#ifdef MOY_ON_BOARD
#include "sdkconfig.h"
#if CONFIG_SPIRAM
#define MOY_HAS_PSRAM 1
#endif
#endif

#ifndef MOY_ON_BOARD
#if defined(__EMSCRIPTEN__) && !defined(__EMSCRIPTEN_PTHREADS__)
#define MOY_BROWSER 1
#elif defined(__has_include)
#if __has_include(<pthread.h>)
#define MOY_THREADS 1
#endif
#endif
#if defined(__STRICT_ANSI__) && !defined(_POSIX_C_SOURCE) && !defined(_XOPEN_SOURCE) \
    && !defined(_GNU_SOURCE) && !defined(_DEFAULT_SOURCE)
#define _POSIX_C_SOURCE 200809L
#define _DEFAULT_SOURCE 1
#endif
#endif

#include <stdbool.h>
#include <stdint.h>

#ifdef MOY_ON_BOARD
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

__attribute__((always_inline)) static inline int64_t moy_now_us(void) {
    return esp_timer_get_time();
}
#else
#include <time.h>
#ifdef CLOCK_MONOTONIC
static inline int64_t moy_now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000 + (int64_t)ts.tv_nsec / 1000;
}
#endif
#endif

#ifdef MOY_ON_BOARD
// Whether the `n` bytes at `p` are the running image's own read-only data,
// there until the reset. The address window it is in is no answer: a mapped
// partition (a cart's pages, a program) is in it for as long as its map, and
// on an S3 all of PSRAM is.
extern const char _rodata_start[], _rodata_end[];
static inline bool moy_in_image(const void *p, size_t n) {
    uintptr_t at = (uintptr_t)p, end = (uintptr_t)_rodata_end;
    return at >= (uintptr_t)_rodata_start && at <= end && n <= end - at;
}
#endif

#ifndef MOY_CLOCK_EPOCH                     // (a test builds with a board's)
#ifdef MOY_ON_BOARD
#define MOY_CLOCK_EPOCH 946684800       // 1970-01-01 to 2000-01-01
#else
#define MOY_CLOCK_EPOCH 0
#endif
#endif
#define moy_unix_time() ((int64_t)time(NULL) + MOY_CLOCK_EPOCH)

#if defined(MOY_ON_BOARD) || defined(CLOCK_MONOTONIC)
static inline uint64_t moy_now_ms(void) {
    return (uint64_t)(moy_now_us() / 1000);
}
#endif

#if defined(MOY_ON_BOARD)
// THE TICKS. pdMS_TO_TICKS rounds down, and at the boards' 100 Hz tick a
// wait under 10 ms is 0 ticks: a take that returns at once, a delay that is
// a bare yield. A computed wait in native/ goes through one of these two, a
// constant one is a tick or more (tests/test_ticks.py), and a yield is
// taskYIELD(). Both are 32-bit, whole seconds first: a 64-bit divide is a
// helper call in a hot loop (tools/hot64.py). 0 stays 0, a poll.
//
// moy_ticks(ms): at least `ms`, rounded up -- a hardware step's delay, a
// timeout, a sleep that must not end early.
static inline TickType_t moy_ticks(uint32_t ms) {
    return (TickType_t)((ms / 1000u) * configTICK_RATE_HZ + ((ms % 1000u) * configTICK_RATE_HZ + 999u) / 1000u);
}

// moy_ticks_by(ms): by `ms` where a whole tick fits in it, else one tick --
// rounded down, never 0 for a positive wait. A pace or a deadline whose
// caller reads the clock again on waking (the loop's frame sleep, a radio's
// next step) wakes on time, or one tick late for a wait under a tick.
static inline TickType_t moy_ticks_by(uint32_t ms) {
    TickType_t t = (TickType_t)((ms / 1000u) * configTICK_RATE_HZ + (ms % 1000u) * configTICK_RATE_HZ / 1000u);
    return t > 0 || ms == 0 ? t : 1;
}
#endif

#if defined(MOY_ON_BOARD)
// Out of line (moy_platform.c): its first use makes it under one spinlock.
typedef struct {
    SemaphoreHandle_t h;
#ifndef MOY_HAS_PSRAM
    StaticSemaphore_t buf;
#endif
    bool recursive;
} moy_mutex_t;
#define MOY_MUTEX_INIT {.h = NULL}
#define MOY_RMUTEX_INIT {.h = NULL, .recursive = true}

typedef struct {
    SemaphoreHandle_t h;
    TaskHandle_t owner;
    uint32_t depth;
    StaticSemaphore_t buf;
} moy_turn_t;
static inline void moy_turn_init(moy_turn_t *t) {
    t->owner = NULL;
    t->depth = 0;
    t->h = xSemaphoreCreateBinaryStatic(&t->buf);
    xSemaphoreGive(t->h);
}
static inline void moy_turn_take(moy_turn_t *t) {
    TaskHandle_t me = xTaskGetCurrentTaskHandle();
    if (__atomic_load_n(&t->owner, __ATOMIC_ACQUIRE) != me) {
        xSemaphoreTake(t->h, portMAX_DELAY);
        __atomic_store_n(&t->owner, me, __ATOMIC_RELEASE);
    }
    t->depth++;
}
static inline void moy_turn_give(moy_turn_t *t) {
    if (--t->depth == 0) {
        __atomic_store_n(&t->owner, NULL, __ATOMIC_RELEASE);
        xSemaphoreGive(t->h);
    }
}

void moy_mutex_init(moy_mutex_t *m, bool recursive);
void moy_mutex_lock(moy_mutex_t *m);
bool moy_mutex_trylock(moy_mutex_t *m);
bool moy_mutex_lock_ms(moy_mutex_t *m, uint32_t ms);    // false: not had in `ms`
void moy_mutex_unlock(moy_mutex_t *m);
void moy_mutex_destroy(moy_mutex_t *m);
#elif defined(MOY_THREADS)
#include <pthread.h>

// A recursive one is the plain one with its holder and depth beside it.
typedef struct {
    pthread_mutex_t mu;
    pthread_t owner;
    uint32_t depth;
    bool recursive;
} moy_mutex_t;
#define MOY_MUTEX_INIT {PTHREAD_MUTEX_INITIALIZER, 0, 0, false}
#define MOY_RMUTEX_INIT {PTHREAD_MUTEX_INITIALIZER, 0, 0, true}

static inline void moy_mutex_init(moy_mutex_t *m, bool recursive) {
    pthread_mutex_init(&m->mu, NULL);
    m->depth = 0;
    m->recursive = recursive;
}

static inline bool moy_mutex__mine(moy_mutex_t *m) {
    return __atomic_load_n(&m->depth, __ATOMIC_ACQUIRE) != 0
        && pthread_equal(m->owner, pthread_self());
}

static inline void moy_mutex_lock(moy_mutex_t *m) {
    if (m->recursive && moy_mutex__mine(m)) {
        __atomic_add_fetch(&m->depth, 1u, __ATOMIC_RELAXED);
        return;
    }
    pthread_mutex_lock(&m->mu);
    m->owner = pthread_self();
    __atomic_store_n(&m->depth, 1u, __ATOMIC_RELEASE);
}

static inline bool moy_mutex_trylock(moy_mutex_t *m) {
    if (m->recursive && moy_mutex__mine(m)) {
        __atomic_add_fetch(&m->depth, 1u, __ATOMIC_RELAXED);
        return true;
    }
    if (pthread_mutex_trylock(&m->mu) != 0) {
        return false;
    }
    m->owner = pthread_self();
    __atomic_store_n(&m->depth, 1u, __ATOMIC_RELEASE);
    return true;
}

static inline void moy_mutex_unlock(moy_mutex_t *m) {
    if (__atomic_sub_fetch(&m->depth, 1u, __ATOMIC_RELEASE) == 0) {
        pthread_mutex_unlock(&m->mu);
    }
}

static inline void moy_mutex_destroy(moy_mutex_t *m) {
    pthread_mutex_destroy(&m->mu);
}
#else
typedef struct {
    bool recursive;
} moy_mutex_t;
#define MOY_MUTEX_INIT {false}
#define MOY_RMUTEX_INIT {true}

static inline void moy_mutex_init(moy_mutex_t *m, bool recursive) {
    m->recursive = recursive;
}

static inline void moy_mutex_lock(moy_mutex_t *m) {
    (void)m;
}

static inline bool moy_mutex_trylock(moy_mutex_t *m) {
    (void)m;
    return true;
}

static inline void moy_mutex_unlock(moy_mutex_t *m) {
    (void)m;
}

static inline void moy_mutex_destroy(moy_mutex_t *m) {
    (void)m;
}
#endif

#if !defined(MOY_ON_BOARD)
// No priorities to lend off a board.
typedef moy_mutex_t moy_turn_t;
#define moy_turn_init(t) moy_mutex_init(t, true)
#define moy_turn_take(t) moy_mutex_lock(t)
#define moy_turn_give(t) moy_mutex_unlock(t)
#endif

#endif // MOY_PLATFORM_H
