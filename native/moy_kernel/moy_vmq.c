// moy_vmq: the one queue of calls into the VM's task (moy_vmq.h has the
// design).

#include "moy_platform.h"

#include "moy_vmq.h"

#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#include "moy_evq.h"
#include "moy_screen_slot.h"
#include "moy_sync.h"

enum { FREE, HOP, HOP_RUN, HOP_DONE, CALL, ANSWERED };

typedef struct {
    uint8_t kind;               // FREE .. ANSWERED
    bool vm;                    // a hop deferred: it runs once the VM is up
    uint16_t gen;
    uint32_t pid;
    uint32_t order;             // when it was posted, to serve the oldest first
    void (*fn)(void *);
    void *arg;
    char name[MOY_VMQ_NAME];
    char *args;
    size_t n;
    char *ans;                  // NULL: refused
    size_t ans_n;
} slot_t;

static slot_t s_slot[MOY_VMQ_SLOTS];
static volatile uint32_t s_done[MOY_VMQ_SLOTS];     // a hop's wait word
static moy_sync_who_t s_who[MOY_VMQ_SLOTS];
static uint16_t s_gen;
static uint32_t s_order;
static MOY_SYNC_LOCK_T s_lock = MOY_SYNC_LOCK_INIT;
static volatile bool s_up = true;       // the VM runs
static bool s_defer;                    // the hop being served asked to wait for it

// The kernel's frame (moy_loop.h's jobs): weak, for an image or a harness
// without the loop, where whoever stands in for the frame serves.
#include "moy_loop.h"
#pragma weak moy_loop_job


static char *copy(const char *p, size_t n) {
    char *c = moy_kalloc(n + 1u, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
    if (c != NULL) {
        if (n) {
            memcpy(c, p, n);
        }
        c[n] = 0;
    }
    return c;
}

// A free slot claimed as `kind` for `pid`: its index, or -1. Under the lock.
static int claim(uint8_t kind, uint32_t pid) {
    for (uint32_t i = 0; i < MOY_VMQ_SLOTS; i++) {
        if (s_slot[i].kind == FREE) {
            slot_t *s = &s_slot[i];
            if (++s_gen == 0) {
                s_gen = 1;
            }
            s->kind = kind;
            s->vm = false;
            s->gen = s_gen;
            s->pid = pid;
            s->order = ++s_order;
            return (int)i;
        }
    }
    return -1;
}

static int slot_of(uint32_t ticket) {
    uint32_t i = (ticket & 0xFFu) - 1u;
    if (ticket == 0 || i >= MOY_VMQ_SLOTS || s_slot[i].kind == FREE
        || s_slot[i].gen != (uint16_t)(ticket >> 8)) {
        return -1;
    }
    return (int)i;
}

#define HOP_LOOK_MS 20u         // how often a hop with a limit looks at it

static int hop(uint32_t pid, void (*fn)(void *), void *arg, uint32_t *waited_us,
               uint32_t ms, const int *quit) {
    int64_t t = moy_now_us();
    MOY_SYNC_LOCK(&s_lock);
    int i = claim(HOP, pid);
    uint32_t seen = 0;
    if (i >= 0) {
        s_slot[i].fn = fn;
        s_slot[i].arg = arg;
        s_who[i] = moy_sync_me();
        seen = s_done[i];
    }
    MOY_SYNC_UNLOCK(&s_lock);
    if (i < 0) {
        return MOY_VMQ_FULL;
    }
    moy_evq_want(pid, MOY_EVQ_WANT_POLL);
    moy_screen_slot_kick(pid);
    while (__atomic_load_n(&s_slot[i].kind, __ATOMIC_ACQUIRE) != HOP_DONE) {
        moy_sync_wait(&s_done[i], seen, ms ? HOP_LOOK_MS : 1000u);
        seen = __atomic_load_n(&s_done[i], __ATOMIC_ACQUIRE);
        if (ms && (moy_now_us() - t >= (int64_t)ms * 1000
                   || (quit != NULL && __atomic_load_n(quit, __ATOMIC_ACQUIRE)))) {
            MOY_SYNC_LOCK(&s_lock);
            bool late = s_slot[i].kind == HOP;      // nobody began it: taken back
            if (late) {
                s_slot[i].kind = FREE;
                s_who[i] = NULL;
            }
            MOY_SYNC_UNLOCK(&s_lock);
            if (late) {
                return MOY_VMQ_LATE;
            }
        }
    }
    MOY_SYNC_LOCK(&s_lock);
    s_slot[i].kind = FREE;
    s_who[i] = NULL;
    MOY_SYNC_UNLOCK(&s_lock);
    if (waited_us != NULL) {
        *waited_us = (uint32_t)(moy_now_us() - t);
    }
    // A kick the wait took is its event queue's again.
    moy_evq_kick(pid);
    return MOY_VMQ_OK;
}

int moy_vmq_hop(uint32_t pid, void (*fn)(void *), void *arg, uint32_t *waited_us) {
    return hop(pid, fn, arg, waited_us, 0u, NULL);
}

int moy_vmq_hop_for(uint32_t pid, void (*fn)(void *), void *arg, uint32_t ms, const int *quit) {
    return hop(pid, fn, arg, NULL, ms ? ms : 1u, quit);
}

int moy_vmq_post(uint32_t pid, const char *name, const char *args, size_t n, uint32_t *ticket) {
    char *a = copy(args, n);
    if (a == NULL) {
        return MOY_VMQ_NOMEM;
    }
    MOY_SYNC_LOCK(&s_lock);
    int i = claim(CALL, pid);
    if (i >= 0) {
        slot_t *s = &s_slot[i];
        size_t k = strlen(name);
        k = k < MOY_VMQ_NAME - 1u ? k : MOY_VMQ_NAME - 1u;
        memcpy(s->name, name, k);
        s->name[k] = 0;
        s->args = a;
        s->n = n;
        s->ans = NULL;
        s->ans_n = 0;
        *ticket = ((uint32_t)s->gen << 8) | ((uint32_t)i + 1u);
    }
    MOY_SYNC_UNLOCK(&s_lock);
    if (i < 0) {
        moy_kfree(a);
        return MOY_VMQ_FULL;
    }
    moy_evq_want(pid, MOY_EVQ_WANT_POLL);
    return MOY_VMQ_OK;
}

int moy_vmq_result(uint32_t ticket, char **ans, size_t *n) {
    char *args = NULL;
    int rc = MOY_VMQ_OK;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(ticket);
    if (i < 0 || (s_slot[i].kind != CALL && s_slot[i].kind != ANSWERED)) {
        rc = MOY_VMQ_STALE;
    } else if (s_slot[i].kind == CALL) {
        rc = MOY_VMQ_WAITING;
    } else {
        slot_t *s = &s_slot[i];
        *ans = s->ans;
        *n = s->ans_n;
        args = s->args;
        s->args = s->ans = NULL;
        s->kind = FREE;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    moy_kfree(args);
    return rc;
}

void moy_vmq_drop(uint32_t pid) {
    for (uint32_t i = 0; i < MOY_VMQ_SLOTS; i++) {
        char *a = NULL, *b = NULL;
        MOY_SYNC_LOCK(&s_lock);
        slot_t *s = &s_slot[i];
        if (s->pid == pid && (s->kind == CALL || s->kind == ANSWERED)) {
            a = s->args;
            b = s->ans;
            s->args = s->ans = NULL;
            s->kind = FREE;
        }
        MOY_SYNC_UNLOCK(&s_lock);
        moy_kfree(a);
        moy_kfree(b);
    }
}

bool moy_vmq_waiting(uint32_t pid) {
    bool waiting = false;
    MOY_SYNC_LOCK(&s_lock);
    for (uint32_t i = 0; i < MOY_VMQ_SLOTS && !waiting; i++) {
        waiting = s_slot[i].kind == CALL && s_slot[i].pid == pid;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return waiting;
}

uint32_t moy_vmq_serve(void) {
    uint32_t calls = 0;
    for (;;) {
        int pick = -1;
        MOY_SYNC_LOCK(&s_lock);
        calls = 0;
        bool up = s_up;
        for (uint32_t i = 0; i < MOY_VMQ_SLOTS; i++) {
            if (s_slot[i].kind == HOP && (up || !s_slot[i].vm)
                && (pick < 0 || s_slot[i].order < s_slot[pick].order)) {
                pick = (int)i;
            }
            calls += s_slot[i].kind == CALL;
        }
        if (pick >= 0) {
            s_slot[pick].kind = HOP_RUN;
        }
        MOY_SYNC_UNLOCK(&s_lock);
        if (pick < 0) {
            return calls;
        }
        s_defer = false;
        s_slot[pick].fn(s_slot[pick].arg);
        MOY_SYNC_LOCK(&s_lock);
        if (s_defer) {
            s_slot[pick].vm = true;     // the VM's to run: its poster waits on
            s_slot[pick].kind = HOP;
            MOY_SYNC_UNLOCK(&s_lock);
            continue;
        }
        moy_sync_who_t who = s_who[pick];
        __atomic_store_n(&s_slot[pick].kind, (uint8_t)HOP_DONE, __ATOMIC_RELEASE);
        MOY_SYNC_UNLOCK(&s_lock);
        moy_sync_wake(&s_done[pick], who);
    }
}

bool moy_vmq_defer(void) {
    if (s_up) {
        return false;
    }
    s_defer = true;
    return true;
}

// The kernel's frame with no VM: the hops served, until the VM is up.
static bool down_job(void *arg) {
    (void)arg;
    moy_vmq_serve();
    return !s_up;
}

void moy_vmq_vm(bool up) {
    s_up = up;
    if (!up && moy_loop_job != NULL) {
        moy_loop_job(down_job, NULL);
    }
    if (up) {
        moy_evq_want(0u, MOY_EVQ_WANT_POLL);   // what waited for it is the poll's
    }
}

bool moy_vmq_vm_up(void) {
    return s_up;
}

int moy_vmq_next(uint32_t *ticket, uint32_t *pid, const char **name, const char **args, size_t *n) {
    int pick = -1;
    MOY_SYNC_LOCK(&s_lock);
    for (uint32_t i = 0; i < MOY_VMQ_SLOTS; i++) {
        if (s_slot[i].kind == CALL && (pick < 0 || s_slot[i].order < s_slot[pick].order)) {
            pick = (int)i;
        }
    }
    if (pick >= 0) {
        slot_t *s = &s_slot[pick];
        *ticket = ((uint32_t)s->gen << 8) | ((uint32_t)pick + 1u);
        *pid = s->pid;
        *name = s->name;
        *args = s->args;
        *n = s->n;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return pick >= 0 ? MOY_VMQ_OK : MOY_VMQ_EMPTY;
}

int moy_vmq_answer(uint32_t ticket, const char *ans, size_t n) {
    char *a = NULL;
    if (ans != NULL && (a = copy(ans, n)) == NULL) {
        return MOY_VMQ_NOMEM;
    }
    uint32_t pid = 0;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(ticket);
    if (i >= 0 && s_slot[i].kind == CALL) {
        s_slot[i].ans = a;
        s_slot[i].ans_n = a != NULL ? n : 0;
        s_slot[i].kind = ANSWERED;
        pid = s_slot[i].pid;
        a = NULL;
    } else {
        i = -1;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    moy_kfree(a);
    if (i < 0) {
        return MOY_VMQ_STALE;
    }
    moy_evq_kick(pid);
    return MOY_VMQ_OK;
}

void moy_vmq_reset(void) {
    for (uint32_t i = 0; i < MOY_VMQ_SLOTS; i++) {
        if (s_slot[i].kind != HOP && s_slot[i].kind != HOP_RUN) {
            moy_kfree(s_slot[i].args);
            moy_kfree(s_slot[i].ans);
            memset(&s_slot[i], 0, sizeof s_slot[i]);
        }
    }
}
