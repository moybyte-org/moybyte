// moy_evq: every process's event queue and the one wait (moy_evq.h has the
// design).

#include "moy_platform.h"

#include "moy_evq.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "moy_super.h"
#include "moy_vmq.h"
#include "moy_sync.h"

// The kernel's frame (moy_loop.h's jobs): weak, for an image or a harness
// without the loop, where whoever stands in for the frame runs the timers.
#include "moy_loop.h"
#pragma weak moy_loop_job

#ifdef MOY_THREADS
pthread_mutex_t moy_sync_mu = PTHREAD_MUTEX_INITIALIZER;
pthread_cond_t moy_sync_cv = PTHREAD_COND_INITIALIZER;
#endif

typedef struct {
    moy_evq_ev_t h;
    uint32_t room;              // the bytes of arguments it may come to hold
    char args[];                // h.n bytes and a NUL
} ev_t;

typedef struct {
    char name[MOY_EVQ_NAME];
    uint16_t n;                 // its `on`s, 0: a free row
} listen_t;

typedef struct {
    uint32_t who;               // a sender (who_of)
    uint32_t at;                // the take that last served it, 0: none
} peer_t;

typedef struct {
    uint32_t id;                // 0: a free row
    uint32_t rang;              // ms, the timers' clock: when it went off, where `fired`
    uint64_t due;               // ms, the timers' clock (now_ms); an alarm's
                                // moves with the wall clock (moy_evq_clock)
    uint32_t every;             // 0: once
    bool alarm;                 // posts MOY_EVQ_AT
    bool wakes;                 // an alarm that wakes the screen (moy_evq_woke)
    bool fired;                 // gone off and not yet taken (moy_evq_fired, moy_evq_take)
} evq_timer_t;

typedef struct {
    uint32_t flags;
    evq_timer_t tm[MOY_EVQ_TIMERS];
    char app[MOY_EVQ_APP];
    char *receives;             // one name a line, NUL ended; NULL: none
    listen_t on[MOY_EVQ_LISTEN];
    ev_t *ev[MOY_EVQ_DEPTH];    // oldest first
    uint8_t count;
    int8_t left;                // takes this step leaves; -1: never stepped
    uint32_t takes;
    peer_t peer[MOY_EVQ_PEERS];
} q_t;

_Static_assert(MOY_EVQ_DEPTH <= 255u && MOY_EVQ_BATCH <= 127u, "a queue's counts fit");
_Static_assert(MOY_EVQ_PROCS <= 32u, "a queue a bit (moy_evq_timers_run)");

// A slot's pid, wait word and waiter live outside its queue, so a waiter
// blocked on a slot outlives the queue's close.
static q_t *s_q[MOY_EVQ_PROCS];
static uint32_t s_pid[MOY_EVQ_PROCS];
static volatile uint32_t s_seq[MOY_EVQ_PROCS];
static moy_sync_who_t s_who[MOY_EVQ_PROCS];
static uint32_t s_turn;
static volatile uint32_t s_want;    // THE VM'S WAKE's bits
#if !defined(MOY_ON_BOARD) || defined(MOY_HAS_PSRAM)
static uint32_t s_asked[MOY_EVQ_PROCS + 1u];    // moy_evq_asked's counts, the console's last
#define ASKED_KEPT 1
#endif
static uint32_t s_id;               // the last wake id handed out (EVERY WAKE'S ID)
static uint64_t (*s_clock)(void);   // the timers' clock, NULL: moy_now_ms (moy_evq_clock_source)
static uint32_t s_timers;           // timers held, every queue's
static uint32_t s_woke[8];          // the pids whose alarms went off, oldest first
static uint32_t s_woke_n;
static uint32_t s_term[MOY_EVQ_PROCS];  // THE STOPS ASKED, oldest first
static uint32_t s_term_n;
static MOY_SYNC_LOCK_T s_lock = MOY_SYNC_LOCK_INIT;

static void *mem(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
}

static bool system_pid(uint32_t pid) {
    return pid <= 1u;
}

// A message's sender as BACKPRESSURE and IN TURN count it: pid 0 and 1 are
// one, the system (0).
static uint32_t who_of(uint32_t pid) {
    return system_pid(pid) ? 0u : pid;
}

// The slot of `pid`'s queue, or -1. Under the lock.
static int slot_of(uint32_t pid) {
    for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
        if (s_q[i] != NULL && s_pid[i] == pid) {
            return (int)i;
        }
    }
    return -1;
}

static void copy_name(char *dst, size_t cap, const char *src) {
    size_t n = src != NULL ? strlen(src) : 0;
    if (n >= cap) {
        n = cap - 1;
    }
    memcpy(dst, src != NULL ? src : "", n);
    dst[n] = 0;
}

static bool listens(const q_t *q, const char *name) {
    for (uint32_t i = 0; i < MOY_EVQ_LISTEN; i++) {
        if (q->on[i].n != 0 && strcmp(q->on[i].name, name) == 0) {
            return true;
        }
    }
    return false;
}

static bool receives(const q_t *q, const char *name) {
    const char *p = q->receives;
    size_t n = strlen(name);
    while (p != NULL && *p) {
        const char *e = strchr(p, '\n');
        size_t k = e != NULL ? (size_t)(e - p) : strlen(p);
        if (k == n && memcmp(p, name, n) == 0) {
            return true;
        }
        p = e != NULL ? e + 1 : NULL;
    }
    return false;
}

// Whether the rule lets a message `name` from app `app` (the system where
// `sys`) reach queue `q`.
static bool allowed(const q_t *q, bool sys, const char *app, const char *name) {
    return sys || strcmp(q->app, app) == 0 || receives(q, name);
}

// Event `k` of `q` out of its queue. Under the lock.
static ev_t *unlink_at(q_t *q, uint32_t k) {
    ev_t *e = q->ev[k];
    memmove(&q->ev[k], &q->ev[k + 1u], (q->count - k - 1u) * sizeof q->ev[0]);
    q->count--;
    q->ev[q->count] = NULL;
    return e;
}

// Whether events `a` and `b` have one name and, with `arg`, one first argument.
static bool alike(const ev_t *a, const ev_t *b, bool arg) {
    size_t n = strcspn(a->args, ",]");
    return who_of(a->h.from) == who_of(b->h.from) && strcmp(a->h.name, b->h.name) == 0
           && (!arg || (n == strcspn(b->args, ",]") && memcmp(a->args, b->args, n) == 0));
}

// What the system's post pushes out of a queue with no room for it: its
// oldest event that `e` or a later one repeats, by name and first argument
// and else by name, so a notice goes and the one of its kind stays. Its
// oldest at `first` where none is repeated. Under the lock.
static uint32_t repeated(const q_t *q, const ev_t *e, uint32_t first) {
    for (int arg = 1; arg >= 0; arg--) {
        for (uint32_t k = first; k < q->count; k++) {
            bool again = alike(q->ev[k], e, arg);
            for (uint32_t j = k + 1u; !again && j < q->count; j++) {
                again = alike(q->ev[k], q->ev[j], arg);
            }
            if (again) {
                return k;
            }
        }
    }
    return first;
}

// Event `e` queued on slot `i` under BACKPRESSURE: OK, or FULL with nothing
// queued; *old an event the system's post pushed out, to free. Under the lock.
static int push(uint32_t i, ev_t *e, ev_t **old) {
    q_t *q = s_q[i];
    uint32_t me = who_of(e->h.from);
    uint32_t mine = 0, first = MOY_EVQ_DEPTH;
    *old = NULL;
    for (uint32_t k = 0; k < q->count; k++) {
        if (who_of(q->ev[k]->h.from) == me) {
            first = mine++ == 0 ? k : first;
        }
    }
    if (mine >= MOY_EVQ_SENDER || q->count == MOY_EVQ_DEPTH) {
        if (me != 0u) {
            return MOY_EVQ_FULL;
        }
        *old = unlink_at(q, repeated(q, e, first < MOY_EVQ_DEPTH ? first : 0u));
    }
    q->ev[q->count++] = e;
    return MOY_EVQ_OK;
}

// The take that last served sender `who` of `q`, 0 for none. Under the lock.
static uint32_t served(const q_t *q, uint32_t who) {
    for (uint32_t k = 0; k < MOY_EVQ_PEERS; k++) {
        if (q->peer[k].at != 0u && q->peer[k].who == who) {
            return q->peer[k].at;
        }
    }
    return 0u;
}

// Sender `who` of `q` served now: its row, else the row served longest ago.
// Under the lock.
static void serve(q_t *q, uint32_t who) {
    if (++q->takes == 0u) {
        memset(q->peer, 0, sizeof q->peer);
        q->takes = 1u;
    }
    peer_t *row = &q->peer[0];
    for (uint32_t k = 0; k < MOY_EVQ_PEERS; k++) {
        peer_t *p = &q->peer[k];
        if (p->at != 0u && p->who == who) {
            row = p;
            break;
        }
        if (p->at < row->at) {
            row = p;
        }
    }
    row->who = who;
    row->at = q->takes;
}

// The sender a queue's timers are IN TURN: no process's pid.
#define TIMERS UINT32_MAX

// The timer of `q` that went off first and its take hands (a VM queue's is
// moy_evq_fired's), NULL for none, and how many wait. Under the lock.
static evq_timer_t *rung(q_t *q, uint32_t *n) {
    evq_timer_t *first = NULL;
    uint32_t got = 0;
    for (uint32_t k = 0; !(q->flags & MOY_EVQ_VM) && k < MOY_EVQ_TIMERS; k++) {
        evq_timer_t *t = &q->tm[k];
        if (t->id != 0u && t->fired) {
            got++;
            first = first == NULL || (int32_t)(t->rang - first->rang) < 0 ? t : first;
        }
    }
    if (n != NULL) {
        *n = got;
    }
    return first;
}

// What waits on `q`: its events and its due timers. Under the lock.
static uint32_t waits(q_t *q) {
    uint32_t n;
    rung(q, &n);
    return q->count + n;
}

// Due timer `t` handed over: its id. Under the lock.
static uint32_t timer_taken(evq_timer_t *t) {
    uint32_t id = t->id;
    t->fired = false;
    if (t->every == 0u) {
        t->id = 0u;
        s_timers--;
    }
    return id;
}

// IN TURN: the index of the oldest event of the sender `q` served longest
// ago, q->count where that is its timers' turn (`due`: one is). Under the
// lock; `q` holds one of either.
static uint32_t next_of(const q_t *q, bool due) {
    uint32_t best = q->count, best_at = due ? served(q, TIMERS) : UINT32_MAX;
    for (uint32_t k = 0; k < q->count && best_at != 0u; k++) {
        uint32_t at = served(q, who_of(q->ev[k]->h.from));
        if (at < best_at) {
            best = k;
            best_at = at;
        }
    }
    return best;
}

static ev_t *make(uint32_t from, const char *app, const char *name, const char *args, size_t n,
                  size_t room) {
    room = room > n ? room : n;
    ev_t *e = mem(sizeof(ev_t) + room + 1u);
    if (e == NULL) {
        return NULL;
    }
    e->h.from = from;
    e->h.n = (uint32_t)n;
    e->room = (uint32_t)room;
    copy_name(e->h.app, sizeof e->h.app, app);
    copy_name(e->h.name, sizeof e->h.name, name);
    if (n) {
        memcpy(e->args, args, n);
    }
    e->args[n] = 0;
    return e;
}

static void wake(uint32_t i) {
    moy_sync_wake(&s_seq[i], s_who[i]);
}

int moy_evq_open(uint32_t pid, const char *app, const char *recv, uint32_t flags) {
    char *r = NULL;
    if (recv != NULL && *recv) {
        size_t n = strlen(recv);
        r = mem(n + 1u);
        if (r == NULL) {
            return MOY_EVQ_NOMEM;
        }
        memcpy(r, recv, n);
    }
    q_t *fresh = mem(sizeof(q_t));
    if (fresh == NULL) {
        moy_kfree(r);
        return MOY_EVQ_NOMEM;
    }
    char *old_r = NULL;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    if (i >= 0) {
        q_t *q = s_q[i];
        old_r = q->receives;
        q->receives = r;
        q->flags = flags;
        copy_name(q->app, sizeof q->app, app);
        MOY_SYNC_UNLOCK(&s_lock);
        moy_kfree(old_r);
        moy_kfree(fresh);
        return MOY_EVQ_OK;
    }
    for (uint32_t k = 0; k < MOY_EVQ_PROCS; k++) {
        if (s_q[k] == NULL) {
            i = (int)k;
            break;
        }
    }
    if (i < 0) {
        MOY_SYNC_UNLOCK(&s_lock);
        moy_kfree(r);
        moy_kfree(fresh);
        return MOY_EVQ_FULL;
    }
    fresh->receives = r;
    fresh->flags = flags;
    fresh->left = -1;
    copy_name(fresh->app, sizeof fresh->app, app);
    s_pid[i] = pid;
#ifdef ASKED_KEPT
    s_asked[i] = 0;
#endif
    s_who[i] = NULL;
    s_q[i] = fresh;
    MOY_SYNC_UNLOCK(&s_lock);
    return MOY_EVQ_OK;
}

static uint32_t held_timers(const q_t *q) {
    uint32_t n = 0;
    for (uint32_t k = 0; k < MOY_EVQ_TIMERS; k++) {
        n += q->tm[k].id != 0u;
    }
    return n;
}

// A process's device handles (moy_dev.h): weak, for an image without them.
#include "moy_dev.h"
#pragma weak moy_dev_sweep

int moy_evq_close(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    if (i < 0) {
        MOY_SYNC_UNLOCK(&s_lock);
        return MOY_EVQ_STALE;
    }
    q_t *q = s_q[i];
    s_timers -= held_timers(q);
    s_q[i] = NULL;
    s_pid[i] = 0;
    moy_sync_who_t who = s_who[i];
    s_who[i] = NULL;
    MOY_SYNC_UNLOCK(&s_lock);
    moy_sync_wake(&s_seq[i], who);
    for (uint32_t k = 0; k < q->count; k++) {
        moy_kfree(q->ev[k]);
    }
    moy_kfree(q->receives);
    moy_kfree(q);
    if (moy_dev_sweep != NULL) {
        moy_dev_sweep(pid);         // the process ended: its device handles with it
    }
    return MOY_EVQ_OK;
}

bool moy_evq_has(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    bool got = slot_of(pid) >= 0;
    MOY_SYNC_UNLOCK(&s_lock);
    return got;
}

uint32_t moy_evq_flags(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    uint32_t f = i >= 0 ? s_q[i]->flags : 0u;
    MOY_SYNC_UNLOCK(&s_lock);
    return f;
}

const char *moy_evq_app(uint32_t pid) {
    if (system_pid(pid)) {
        return MOY_EVQ_SYSTEM;
    }
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    const char *app = i >= 0 ? s_q[i]->app : NULL;
    MOY_SYNC_UNLOCK(&s_lock);
    return app;
}

int moy_evq_listen(uint32_t pid, const char *name, bool on) {
    int rc = MOY_EVQ_OK;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    if (i < 0) {
        rc = MOY_EVQ_STALE;
    } else {
        q_t *q = s_q[i];
        listen_t *free_row = NULL;
        listen_t *row = NULL;
        for (uint32_t k = 0; k < MOY_EVQ_LISTEN; k++) {
            if (q->on[k].n == 0) {
                free_row = free_row != NULL ? free_row : &q->on[k];
            } else if (strncmp(q->on[k].name, name, MOY_EVQ_NAME) == 0) {
                row = &q->on[k];
            }
        }
        if (on) {
            if (row == NULL && free_row == NULL) {
                rc = MOY_EVQ_FULL;
            } else {
                if (row == NULL) {
                    row = free_row;
                    copy_name(row->name, sizeof row->name, name);
                }
                row->n++;
            }
        } else if (row != NULL) {
            row->n--;
        }
        if (rc == MOY_EVQ_OK && !(q->flags & MOY_EVQ_VM)) {
            moy_evq_want(pid, MOY_EVQ_WANT_POLL);
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return rc;
}

bool moy_evq_hears(uint32_t pid, const char *name) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    bool got = i >= 0 && listens(s_q[i], name);
    MOY_SYNC_UNLOCK(&s_lock);
    return got;
}

// The sender's app copied into `app` under the lock: false where a process
// that is not the system has no queue.
static bool sender(uint32_t from, char *app) {
    if (system_pid(from)) {
        copy_name(app, MOY_EVQ_APP, MOY_EVQ_SYSTEM);
        return true;
    }
    int i = slot_of(from);
    if (i < 0) {
        return false;
    }
    copy_name(app, MOY_EVQ_APP, s_q[i]->app);
    return true;
}

int moy_evq_post(uint32_t to, uint32_t from, const char *name, const char *args, size_t n) {
    return moy_evq_post_room(to, from, name, args, n, n);
}

int moy_evq_post_room(uint32_t to, uint32_t from, const char *name, const char *args, size_t n,
                      size_t room) {
    char app[MOY_EVQ_APP];
    MOY_SYNC_LOCK(&s_lock);
    bool ok = sender(from, app);
    MOY_SYNC_UNLOCK(&s_lock);
    if (!ok) {
        return MOY_EVQ_STALE;
    }
    ev_t *e = make(from, app, name, args, n, room);
    if (e == NULL) {
        return MOY_EVQ_NOMEM;
    }
    ev_t *old = NULL;
    int rc = MOY_EVQ_OK;
    bool vm = false;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(to);
    if (i < 0) {
        rc = MOY_EVQ_STALE;
    } else if (!listens(s_q[i], name)) {
        rc = MOY_EVQ_DEAF;
    } else if (!allowed(s_q[i], system_pid(from), app, name)) {
        rc = MOY_EVQ_DENIED;
    } else {
        rc = push((uint32_t)i, e, &old);
        if (rc == MOY_EVQ_OK) {
            e = NULL;
            vm = (s_q[i]->flags & MOY_EVQ_VM) != 0u;
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    moy_kfree(e);
    moy_kfree(old);
    if (rc == MOY_EVQ_OK) {
        wake((uint32_t)i);
        if (vm) {
            moy_evq_want(from, MOY_EVQ_WANT_MAIL);
        }
    }
    return rc;
}

int moy_evq_renew(uint32_t to, const char *name, const char *args, size_t n) {
    int rc = MOY_EVQ_EMPTY;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(to);
    if (i < 0) {
        rc = MOY_EVQ_STALE;
    }
    for (uint32_t k = i < 0 ? 0u : s_q[i]->count; rc == MOY_EVQ_EMPTY && k > 0u; k--) {
        ev_t *e = s_q[i]->ev[k - 1u];
        if (e->h.from != 0u || strcmp(e->h.name, name) != 0) {
            continue;
        }
        rc = MOY_EVQ_RANGE;
        if (n <= e->room) {
            memcpy(e->args, args, n);
            e->args[n] = 0;
            e->h.n = (uint32_t)n;
            rc = MOY_EVQ_OK;
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return rc;
}

void moy_evq_tell(uint32_t to, const char *name) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(to);
    bool want = i >= 0 && listens(s_q[i], name);
    for (uint32_t k = 0; want && k < s_q[i]->count; k++) {
        const ev_t *e = s_q[i]->ev[k];
        want = e->h.from != 0u || strcmp(e->h.name, name) != 0;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    if (want) {
        moy_evq_post(to, 0u, name, "[]", 2u);
    }
}

// Message `name` to every listening queue of app `to_app` (NULL: every
// one), one copy each: how many took it; *full counts the queues that were.
static int fan(uint32_t from, const char *app, const char *to_app, const char *name,
               const char *args, size_t n, uint32_t *denied, uint32_t *full) {
    int took = 0;
    uint32_t refused = 0, fulls = 0;
    bool sys = system_pid(from);
    for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
        ev_t *e = make(from, app, name, args, n, n);
        if (e == NULL) {
            break;
        }
        ev_t *old = NULL;
        bool sent = false, vm = false;
        MOY_SYNC_LOCK(&s_lock);
        q_t *q = s_q[i];
        if (q != NULL && s_pid[i] != from
            && (listens(q, name) || (to_app != NULL && (q->flags & MOY_EVQ_ANY)))
            && (to_app == NULL || strcmp(q->app, to_app) == 0)) {
            if (!allowed(q, sys, app, name)) {
                refused++;
            } else if (push(i, e, &old) == MOY_EVQ_OK) {
                e = NULL;
                sent = true;
                vm = (q->flags & MOY_EVQ_VM) != 0u;
            } else {
                fulls++;
            }
        }
        MOY_SYNC_UNLOCK(&s_lock);
        moy_kfree(e);
        moy_kfree(old);
        if (sent) {
            wake(i);
            took++;
            if (vm) {
                moy_evq_want(from, MOY_EVQ_WANT_MAIL);
            }
        }
    }
    if (denied != NULL) {
        *denied = refused;
    }
    if (full != NULL) {
        *full = fulls;
    }
    return took;
}

int moy_evq_send(uint32_t from, const char *app, const char *name, const char *args, size_t n,
                 uint32_t *took, uint32_t *denied) {
    char me[MOY_EVQ_APP];
    if (took != NULL) {
        *took = 0;
    }
    MOY_SYNC_LOCK(&s_lock);
    bool ok = sender(from, me);
    MOY_SYNC_UNLOCK(&s_lock);
    if (!ok) {
        if (denied != NULL) {
            *denied = 0;
        }
        return MOY_EVQ_STALE;
    }
    uint32_t full = 0;
    int got = fan(from, me, app != NULL ? app : "", name, args, n, denied, &full);
    if (took != NULL) {
        *took = (uint32_t)got;
    }
    return got == 0 && full != 0u ? MOY_EVQ_FULL : MOY_EVQ_OK;
}

static bool is_ws(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r';
}

int moy_evq_send_text(uint32_t from, const char *app, size_t an, const char *name, size_t nn,
                      const char *args, size_t n, uint32_t *took) {
    char a[MOY_EVQ_APP], nm[MOY_EVQ_NAME];
    if (took != NULL) {
        *took = 0;
    }
    if (an >= sizeof a || nn == 0u || nn >= sizeof nm || (an && memchr(app, 0, an) != NULL)
        || memchr(name, 0, nn) != NULL || (n && args == NULL)) {
        return MOY_EVQ_BAD;
    }
    memcpy(a, app, an);
    a[an] = 0;
    memcpy(nm, name, nn);
    nm[nn] = 0;
    if (n == 0u) {
        args = "[]";
        n = 2u;
    }
    while (n && is_ws(*args)) {
        args++;
        n--;
    }
    if (n == 0u || *args != '[') {
        return MOY_EVQ_BAD;
    }
    int rc = moy_evq_send(from, a, nm, args, n, took, NULL);
    return rc == MOY_EVQ_FULL ? MOY_EVQ_AGAIN : rc;
}

int moy_evq_route(const char *name, const char *args, size_t n) {
    return fan(0u, MOY_EVQ_SYSTEM, NULL, name, args, n, NULL, NULL);
}

int moy_evq_take(uint32_t pid, moy_evq_ev_t *ev, char *args, size_t cap) {
    ev_t *e = NULL;
    int rc = MOY_EVQ_OK;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    if (i < 0) {
        rc = MOY_EVQ_STALE;
    } else if (waits(s_q[i]) == 0 || s_q[i]->left == 0) {
        rc = MOY_EVQ_EMPTY;
    } else {
        q_t *q = s_q[i];
        evq_timer_t *t = rung(q, NULL);
        uint32_t k = next_of(q, t != NULL);
        if (k == q->count) {
            char id[16];
            memset(ev, 0, sizeof *ev);
            ev->n = (uint32_t)snprintf(id, sizeof id, "[%lu]", (unsigned long)t->id);
            copy_name(ev->app, sizeof ev->app, MOY_EVQ_SYSTEM);
            copy_name(ev->name, sizeof ev->name, t->alarm ? MOY_EVQ_AT : MOY_EVQ_TIMER);
            if (ev->n + 1u > cap) {
                rc = MOY_EVQ_RANGE;
            } else {
                memcpy(args, id, ev->n + 1u);
                timer_taken(t);
                serve(q, TIMERS);
                q->left -= q->left > 0;
            }
            MOY_SYNC_UNLOCK(&s_lock);
            return rc;
        }
        e = q->ev[k];
        *ev = e->h;
        if ((size_t)e->h.n + 1u > cap) {
            rc = MOY_EVQ_RANGE;
            e = NULL;
        } else {
            unlink_at(q, k);
            serve(q, who_of(e->h.from));
            if (q->left > 0) {
                q->left--;
            }
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    if (e != NULL) {
        memcpy(args, e->args, (size_t)e->h.n + 1u);
        moy_kfree(e);
    }
    return rc;
}

_Static_assert(sizeof(moy_evq_ev_t) == 8u + MOY_EVQ_APP + MOY_EVQ_NAME,
               "the record a compiled program reads has no padding");

int moy_evq_read(uint32_t pid, void *buf, size_t cap, size_t *len) {
    moy_evq_ev_t ev;
    size_t head = sizeof ev;
    int rc = moy_evq_take(pid, &ev, cap > head ? (char *)buf + head : NULL,
                          cap > head ? cap - head : 0u);
    if ((rc == MOY_EVQ_OK || rc == MOY_EVQ_RANGE) && cap >= head) {
        memcpy(buf, &ev, head);
    }
    if (rc == MOY_EVQ_OK) {
        *len = head + ev.n;
    }
    return rc;
}

uint32_t moy_evq_queued(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    uint32_t n = i >= 0 ? waits(s_q[i]) : 0u;
    MOY_SYNC_UNLOCK(&s_lock);
    return n;
}

uint32_t moy_evq_ready(void) {
    uint32_t pid = 0;
    MOY_SYNC_LOCK(&s_lock);
    for (uint32_t k = 0; k < MOY_EVQ_PROCS; k++) {
        uint32_t i = (s_turn + k) % MOY_EVQ_PROCS;
        q_t *q = s_q[i];
        if (q != NULL && (q->flags & MOY_EVQ_VM) && q->count != 0 && q->left != 0
            && !moy_super_held(s_pid[i])) {
            pid = s_pid[i];
            s_turn = i + 1u;
            break;
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return pid;
}

uint32_t moy_evq_step(uint32_t pid) {
    uint32_t n = 0;
    MOY_SYNC_LOCK(&s_lock);
    if (pid != 0u) {
        int i = slot_of(pid);
        if (i >= 0) {
            s_q[i]->left = (int8_t)MOY_EVQ_BATCH;
            n = waits(s_q[i]);
        }
    } else {
        for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
            q_t *q = s_q[i];
            if (q != NULL && (q->flags & MOY_EVQ_VM)) {
                q->left = (int8_t)MOY_EVQ_BATCH;
                n += q->count != 0 && !moy_super_held(s_pid[i]);
            }
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return n;
}

uint32_t moy_evq_wait(uint32_t pid, uint32_t ms) {
    static volatile uint32_t gone;      // a word nothing moves: a gone queue's wait
    bool held = moy_super_held(pid) || moy_vmq_waiting(pid);
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    uint32_t n = 0, seen = 0;
    if (i >= 0) {
        n = waits(s_q[i]);
        seen = s_seq[i];
        s_who[i] = moy_sync_me();
    }
    MOY_SYNC_UNLOCK(&s_lock);
    if (i < 0) {
        moy_sync_wait(&gone, 0u, ms);
        return 0;
    }
    if (n != 0 && !held) {
        return n;
    }
    moy_sync_wait(&s_seq[i], seen, ms);
    return moy_evq_queued(pid);
}

void moy_evq_kick(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    MOY_SYNC_UNLOCK(&s_lock);
    if (i >= 0) {
        wake((uint32_t)i);
    }
}

static void set_who(uint32_t pid, moy_sync_who_t who) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    if (i >= 0) {
        s_who[i] = who;
    }
    MOY_SYNC_UNLOCK(&s_lock);
}

void moy_evq_unwait(uint32_t pid) {
    set_who(pid, NULL);
}

void moy_evq_mine(uint32_t pid) {
    set_who(pid, moy_sync_me());
}

uint32_t moy_evq_pid_of(const void *task) {
    for (uint32_t i = 0; i < MOY_EVQ_PROCS && task != NULL; i++) {
        if (s_q[i] != NULL && (const void *)s_who[i] == task) {
            return s_pid[i];
        }
    }
    return 0;
}

// Every queue whose flags hold `mask` closed (0: every queue).
static uint32_t close_all(uint32_t mask) {
    uint32_t n = 0;
    for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
        MOY_SYNC_LOCK(&s_lock);
        bool live = s_q[i] != NULL && (mask == 0u || (s_q[i]->flags & mask) != 0u);
        uint32_t pid = live ? s_pid[i] : 0u;
        MOY_SYNC_UNLOCK(&s_lock);
        if (live && moy_evq_close(pid) == MOY_EVQ_OK) {
            n++;
        }
    }
    return n;
}

uint32_t moy_evq_vm_stop(void) {
    return close_all(MOY_EVQ_VM);
}

uint32_t moy_evq_live(void) {
    uint32_t n = 0;
    MOY_SYNC_LOCK(&s_lock);
    for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
        n += s_q[i] != NULL;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return n;
}

#ifdef ASKED_KEPT
// The slot a process's wants are counted in, the console's where it has no
// queue. Without the lock, which some of moy_evq_want's callers hold: the
// words are read whole, and a queue closing under it miscounts one want.
static uint32_t asked_slot(uint32_t pid) {
    uint32_t i = 0;
    while (i < MOY_EVQ_PROCS && (pid == 0u || s_q[i] == NULL || s_pid[i] != pid)) {
        i++;
    }
    return i;
}
#endif

void moy_evq_want(uint32_t pid, uint32_t bits) {
#ifdef ASKED_KEPT
    __atomic_fetch_add(&s_asked[asked_slot(pid)], 1u, __ATOMIC_RELAXED);
#else
    (void)pid;
#endif
    __atomic_fetch_or(&s_want, bits, __ATOMIC_RELEASE);
}

uint32_t moy_evq_wants(void) {
    return __atomic_load_n(&s_want, __ATOMIC_ACQUIRE);
}

uint32_t moy_evq_asked(uint32_t pid) {
#ifdef ASKED_KEPT
    return __atomic_load_n(&s_asked[asked_slot(pid)], __ATOMIC_RELAXED);
#else
    (void)pid;
    return 0;
#endif
}

uint32_t moy_evq_wanted(uint32_t mask) {
    return __atomic_fetch_and(&s_want, ~mask, __ATOMIC_ACQ_REL) & mask;
}

uint32_t moy_evq_listening(const char *name) {
    uint32_t n = 0;
    MOY_SYNC_LOCK(&s_lock);
    for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
        q_t *q = s_q[i];
        n += q != NULL && !(q->flags & MOY_EVQ_VM) && listens(q, name);
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return n;
}

void moy_evq_term(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    bool kept = false;
    for (uint32_t i = 0; i < s_term_n && !kept; i++) {
        kept = s_term[i] == pid;
    }
    if (!kept && s_term_n < MOY_EVQ_PROCS) {
        s_term[s_term_n++] = pid;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    moy_evq_want(pid, MOY_EVQ_WANT_POLL);
}

uint32_t moy_evq_termed(void) {
    MOY_SYNC_LOCK(&s_lock);
    uint32_t pid = 0;
    if (s_term_n != 0u) {
        pid = s_term[0];
        memmove(s_term, s_term + 1, (size_t)(--s_term_n) * sizeof s_term[0]);
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return pid;
}

void moy_evq_reset(void) {
    close_all(0u);
    MOY_SYNC_LOCK(&s_lock);
    s_term_n = 0;
    MOY_SYNC_UNLOCK(&s_lock);
    s_turn = 0;
    __atomic_store_n(&s_want, 0u, __ATOMIC_RELEASE);
}

// -- the timers --------------------------------------------------------------------


static bool timers_job(void *arg) {
    (void)arg;
    moy_evq_timers_run();
    MOY_SYNC_LOCK(&s_lock);
    bool any = s_timers != 0u;
    MOY_SYNC_UNLOCK(&s_lock);
    return any;
}

void moy_evq_clock_source(uint64_t (*now_ms)(void)) {
    s_clock = now_ms;
}

static uint64_t timers_ms(void) {
    uint64_t (*fn)(void) = s_clock;
    return fn != NULL ? fn() : moy_now_ms();
}

static uint32_t next_id(void) {
    s_id = (s_id + 1u) & MOY_EVQ_ID_MAX;
    if (s_id == 0u) {
        s_id = 1u;
    }
    return s_id;
}

uint32_t moy_evq_id(void) {
    MOY_SYNC_LOCK(&s_lock);
    uint32_t id = next_id();
    MOY_SYNC_UNLOCK(&s_lock);
    return id;
}

static int timer_add(uint32_t pid, uint32_t ms, uint32_t every, bool alarm, bool wakes,
                     uint32_t *id) {
    int rc = MOY_EVQ_FULL;
    uint64_t now = timers_ms();
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    if (i < 0) {
        rc = MOY_EVQ_STALE;
    } else {
        for (uint32_t k = 0; k < MOY_EVQ_TIMERS; k++) {
            evq_timer_t *t = &s_q[i]->tm[k];
            if (t->id == 0u) {
                t->id = next_id();
                t->due = now + ms;
                t->every = alarm ? 0u : every;
                t->alarm = alarm;
                t->wakes = alarm && wakes;
                t->fired = false;
                *id = t->id;
                s_timers++;
                rc = MOY_EVQ_OK;
                break;
            }
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    if (rc == MOY_EVQ_OK && moy_loop_job != NULL) {
        moy_loop_job(timers_job, NULL);
    }
    return rc;
}

int moy_evq_timer(uint32_t pid, uint32_t ms, uint32_t every, uint32_t *id) {
    return timer_add(pid, ms, every, false, false, id);
}

int moy_evq_alarm(uint32_t pid, uint32_t ms, bool wakes, uint32_t *id) {
    return timer_add(pid, ms, 0u, true, wakes, id);
}

int moy_evq_at(uint32_t pid, int64_t t, uint32_t *id) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    int rc = i < 0 ? MOY_EVQ_STALE : !(s_q[i]->flags & MOY_EVQ_ALARMS) ? MOY_EVQ_DENIED
                                                                         : MOY_EVQ_OK;
    MOY_SYNC_UNLOCK(&s_lock);
    if (rc != MOY_EVQ_OK) {
        return rc;
    }
    int64_t s = t - (int64_t)time(NULL);
    uint32_t ms = s <= 0 ? 0u : s >= (int64_t)(UINT32_MAX / 1000u) ? UINT32_MAX / 1000u * 1000u
                                                                   : (uint32_t)s * 1000u;
    return moy_evq_alarm(pid, ms, true, id);
}

void moy_evq_clock(int64_t step_ms) {
    MOY_SYNC_LOCK(&s_lock);
    for (uint32_t i = 0; step_ms != 0 && i < MOY_EVQ_PROCS; i++) {
        for (uint32_t k = 0; s_q[i] != NULL && k < MOY_EVQ_TIMERS; k++) {
            evq_timer_t *t = &s_q[i]->tm[k];
            if (t->id != 0u && t->alarm) {
                int64_t due = (int64_t)t->due - step_ms;
                t->due = due > 0 ? (uint64_t)due : 0u;
            }
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
}

uint32_t moy_evq_woke(void) {
    MOY_SYNC_LOCK(&s_lock);
    uint32_t pid = 0;
    if (s_woke_n != 0u) {
        pid = s_woke[0];
        memmove(s_woke, s_woke + 1, (size_t)(--s_woke_n) * sizeof s_woke[0]);
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return pid;
}

bool moy_evq_timer_cancel(uint32_t pid, uint32_t id) {
    bool got = false;
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    for (uint32_t k = 0; i >= 0 && id != 0u && k < MOY_EVQ_TIMERS; k++) {
        if (s_q[i]->tm[k].id == id) {
            s_q[i]->tm[k].id = 0u;
            s_timers--;
            got = true;
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return got;
}

bool moy_evq_timer_set(uint32_t pid, uint32_t id, uint32_t ms) {
    bool got = false;
    uint64_t now = timers_ms();
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    for (uint32_t k = 0; i >= 0 && id != 0u && k < MOY_EVQ_TIMERS; k++) {
        evq_timer_t *t = &s_q[i]->tm[k];
        if (t->id == id && !(t->fired && t->every == 0u)) {
            t->due = now + ms;
            got = true;
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return got;
}

uint32_t moy_evq_timers(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    int i = slot_of(pid);
    uint32_t n = i >= 0 ? held_timers(s_q[i]) : 0u;
    MOY_SYNC_UNLOCK(&s_lock);
    return n;
}

uint32_t moy_evq_timers_run(void) {
    uint32_t next = UINT32_MAX, ring = 0;
    if (__atomic_load_n(&s_timers, __ATOMIC_RELAXED) == 0u) {
        return next;
    }
    uint64_t now = timers_ms();
    MOY_SYNC_LOCK(&s_lock);
    for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
        q_t *q = s_q[i];
        for (uint32_t k = 0; q != NULL && k < MOY_EVQ_TIMERS; k++) {
            evq_timer_t *t = &q->tm[k];
            if (t->id == 0u || (t->fired && t->every == 0u)) {
                continue;
            }
            if (t->due <= now) {
                if (!t->fired) {        // kept so until its process takes it
                    t->fired = true;
                    t->rang = (uint32_t)now;
                }
                ring |= (q->flags & MOY_EVQ_VM) ? 0u : 1u << i;
                if (t->wakes && s_woke_n < sizeof s_woke / sizeof s_woke[0]) {
                    s_woke[s_woke_n++] = s_pid[i];
                }
                if (t->every == 0u) {
                    continue;
                }
                // the next tick from now: one a late frame missed is not owed
                t->due = now - t->due >= t->every ? now + t->every : t->due + t->every;
            }
            uint64_t left = t->due - now;
            next = left < next ? (uint32_t)left : next;
        }
    }
    MOY_SYNC_UNLOCK(&s_lock);
    for (uint32_t i = 0; ring != 0u; i++, ring >>= 1) {
        if (ring & 1u) {
            wake(i);
        }
    }
    return next;
}

// The first timer of a VM queue whose process is not suspended that went off, or
// was due before `now`; NULL for none. Under the lock.
static evq_timer_t *vm_rung(uint64_t now) {
    for (uint32_t i = 0; i < MOY_EVQ_PROCS; i++) {
        q_t *q = s_q[i];
        if (q == NULL || !(q->flags & MOY_EVQ_VM) || moy_super_held(s_pid[i])) {
            continue;
        }
        for (uint32_t k = 0; k < MOY_EVQ_TIMERS; k++) {
            evq_timer_t *t = &q->tm[k];
            if (t->id != 0u && (t->fired || t->due < now)) {
                return t;
            }
        }
    }
    return NULL;
}

uint32_t moy_evq_fired(void) {
    MOY_SYNC_LOCK(&s_lock);
    evq_timer_t *t = vm_rung(0u);
    uint32_t id = t != NULL ? timer_taken(t) : 0u;
    MOY_SYNC_UNLOCK(&s_lock);
    return id;
}

bool moy_evq_rung(void) {
    uint64_t now = timers_ms();
    MOY_SYNC_LOCK(&s_lock);
    bool rung = s_woke_n != 0u || (s_timers != 0u && vm_rung(now) != NULL);
    MOY_SYNC_UNLOCK(&s_lock);
    return rung;
}
