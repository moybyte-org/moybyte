// Code Race: a game's two lanes turning one code mapping at once
// (native/moy_elf/README.md, Code a module makes). A command's threads all
// run on one core; a game's lanes run on either, so here both cores store
// into the mapping and publish it at once, each turn waiting on the other
// core. Each lane rewrites its own function in the mapping, publishes it,
// and (past a barrier, since a store turns the whole mapping writable) calls
// it, ROUNDS times. pmem 0 is 1 when every call answered its round's value,
// 2 when one did not or a publish was refused; pmem 1 counts the rounds done.
// Before the race the first thread times a turn: pmem 2 and 3 are a store's
// into published code and a publish's in ns with no other thread, 4 and 5
// the same while a second thread spins in the mapping's process, on the
// other core when the scheduler puts it there (moy_elf.info's count says).
// An ESP32-S3 has no turns: a store and a publish cost there what the cache
// does. Its wasm module, which a compiled cart carries, draws only.
#include <stdint.h>

#include "moybyte/cart.h"

#if defined(__riscv) || defined(__xtensa__)
#include <pthread.h>
#include <sys/mman.h>
#include <time.h>

#include "moybyte/os.h"

#define ROUNDS 2000u
#define CODE_LEN 4096u
// A function that answers v, 0 to 2047, in two words.
#if defined(__xtensa__)
#define CODE_0(v) 0x22004136u                       // entry a1, 32; movi a2, v; retw.n
#define CODE_1(v) (0xf01d00a0u | (uint32_t)(v) >> 8 | ((uint32_t)(v) & 255u) << 8)
#else
#define CODE_0(v) (((uint32_t)(v) << 20) | 0x513u)  // addi a0, zero, v
#define CODE_1(v) 0x00008067u                       // ret
#endif

typedef int code_fn(void);
#define CODE_CALL(at) (((code_fn *)moy_code_entry((const void *)(at)))())

static volatile uint32_t *g_code;
static volatile int g_bad;
static volatile unsigned g_at[2];       // the barriers each lane has come to: one writer a word
static volatile unsigned g_done;        // rounds both lanes finished

static void barrier(unsigned me, unsigned *k) {
    ++*k;
    __atomic_store_n(&g_at[me], *k, __ATOMIC_RELEASE);
    while (__atomic_load_n(&g_at[!me], __ATOMIC_ACQUIRE) < *k) {
    }
}

static void *lane(void *arg) {
    volatile uint32_t *at = g_code + (uintptr_t)arg;
    unsigned k = 0;
    for (unsigned i = 0; i < ROUNDS; i++) {
        int v = (int)((i + (uintptr_t)arg) % 2000u);
        at[0] = CODE_0(v);
        at[1] = CODE_1(v);
        if (moy_code_publish((void *)at, 8) != 0) {
            g_bad = 1;
        }
        barrier(arg != 0, &k);
        if (CODE_CALL(at) != v) {
            g_bad = 1;
        }
        barrier(arg != 0, &k);
        if (arg == 0) {
            g_done = i + 1;
        }
    }
    return NULL;
}

#define TIMED 500u

static int64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static int32_t g_ns[4];

// TIMED turns each way, less what reading the clock costs.
static void time_turns(int32_t *ns) {
    int64_t store = 0, publish = 0, a = now_ns(), clock;
    for (unsigned i = 0; i < TIMED; i++) {
        (void)now_ns();
    }
    clock = now_ns() - a;
    for (unsigned i = 0; i < TIMED; i++) {
        moy_code_publish((void *)g_code, 8);
        int64_t t0 = now_ns();
        g_code[0] = CODE_0(1);
        int64_t t1 = now_ns();
        moy_code_publish((void *)g_code, 8);
        publish += now_ns() - t1;
        store += t1 - t0;
    }
    ns[0] = (int32_t)((store - clock) / TIMED);
    ns[1] = (int32_t)((publish - clock) / TIMED);
}

static volatile int g_spin = 1;

static void *spinner(void *arg) {
    while (g_spin) {
    }
    return arg;
}

static void race(void) {
    void *m = mmap(NULL, CODE_LEN, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (m == MAP_FAILED) {
        moy_pmem(0, 2, 1);
        return;
    }
    g_code = (volatile uint32_t *)m;
    pthread_t t;
    time_turns(g_ns);
    if (pthread_create(&t, NULL, spinner, NULL) == 0) {
        struct timespec settle = {0, 50000000};
        nanosleep(&settle, NULL);
        time_turns(g_ns + 2);
        g_spin = 0;
        pthread_join(t, NULL);
    }
    for (int i = 0; i < 4; i++) {
        moy_pmem(2 + i, g_ns[i], 1);
    }
    for (uintptr_t slot = 0; slot < 2; slot++) {
        if (pthread_create(&t, NULL, lane, (void *)(slot * 256u)) != 0) {
            moy_pmem(0, 2, 1);
            return;
        }
        pthread_detach(t);
    }
}
#else
static volatile int g_bad;
static volatile unsigned g_done;
#define ROUNDS 2000u
static void race(void) {
}
#endif

void init(void) {
    moy_pmem(0, 0, 1);          // the run before left its answer in the save
    moy_pmem(1, 0, 1);
    race();
}

void update(float dt) {
    (void)dt;
    moy_pmem(1, (int32_t)g_done, 1);
    if (g_bad) {
        moy_pmem(0, 2, 1);
    } else if (g_done == ROUNDS) {
        moy_pmem(0, 1, 1);
    }
}

void draw(void) {
    moy_cls(g_done == ROUNDS ? 11 : 1);
}
