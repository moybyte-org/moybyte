// Code Race: a game's two lanes turning one code mapping at once
// (native/moy_elf/README.md, Code a module makes). A command's threads all
// run on one core; a game's lanes run on either, so here both cores store
// into the mapping and publish it at once, each turn waiting on the other
// core. Each lane rewrites its own function in the mapping, publishes it,
// and (past a barrier, since a store turns the whole mapping writable) calls
// it, ROUNDS times. pmem 0 is 1 when every call answered its round's value,
// 2 when one did not or a publish was refused; pmem 1 counts the rounds done.
// Its race is the P4 module's alone (the publish row answers ENOTSUP
// elsewhere); its wasm module, which a compiled cart carries, draws only.
#include <stdint.h>

#include "moybyte/cart.h"

#if defined(__riscv)
#include <pthread.h>
#include <sys/mman.h>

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

static void race(void) {
    void *m = mmap(NULL, CODE_LEN, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (m == MAP_FAILED) {
        moy_pmem(0, 2, 1);
        return;
    }
    g_code = (volatile uint32_t *)m;
    pthread_t t;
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
