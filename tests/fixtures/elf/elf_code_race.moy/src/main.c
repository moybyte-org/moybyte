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
// Its race is the P4 module's alone (the publish row answers ENOTSUP
// elsewhere); its wasm module, which a compiled cart carries, draws only.
#include <stdint.h>

#include "moybyte/cart.h"

#if defined(__riscv)
#include <pthread.h>
#include <sys/mman.h>
#include <time.h>

#include "moybyte/os.h"

#define ROUNDS 2000u
#define CODE_LEN 4096u
#define LI_A0(v) (((uint32_t)(v) << 20) | 0x513u)   // addi a0, zero, v
#define RET 0x00008067u

typedef int code_fn(void);

static volatile uint32_t *g_code;
static volatile int g_bad;
static volatile unsigned g_at;          // lanes past the barrier, summed
static volatile unsigned g_done;        // rounds both lanes finished

static void barrier(unsigned *k) {
    *k += 2u;
    __atomic_add_fetch(&g_at, 1u, __ATOMIC_ACQ_REL);
    while (__atomic_load_n(&g_at, __ATOMIC_ACQUIRE) < *k) {
    }
}

static void *lane(void *arg) {
    volatile uint32_t *at = g_code + (uintptr_t)arg;
    unsigned k = 0;
    for (unsigned i = 0; i < ROUNDS; i++) {
        int v = (int)((i + (uintptr_t)arg) % 2000u);
        at[0] = LI_A0(v);
        at[1] = RET;
        if (moy_code_publish((void *)at, 8) != 0) {
            g_bad = 1;
        }
        barrier(&k);
        if (((code_fn *)at)() != v) {
            g_bad = 1;
        }
        barrier(&k);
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
        g_code[0] = LI_A0(1);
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
