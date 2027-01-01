// moy_os: a native module's process and the OS table's rows (moy_os.h).
#include "moy_os_int.h"

// -- the platform: memory, clocks, semaphores, tasks, timers -------------------------

void *moy_os_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
}

void moy_os_free(void *p) {
    moy_kfree(p);
}



void moy_os_sem_init(sem_t_ *s, bool mutex) {
#ifdef MOY_ON_BOARD
    s->h = mutex ? xSemaphoreCreateMutexStatic(&s->buf) : xSemaphoreCreateBinaryStatic(&s->buf);
#else
    pthread_mutex_init(&s->m, NULL);
    pthread_cond_init(&s->c, NULL);
    s->n = mutex ? 1 : 0;
    s->mutex = mutex;
#endif
}

void moy_os_sem_fini(sem_t_ *s) {
#ifdef MOY_ON_BOARD
    vSemaphoreDelete(s->h);
#else
    pthread_cond_destroy(&s->c);
    pthread_mutex_destroy(&s->m);
#endif
}

void moy_os_sem_give(sem_t_ *s) {
#ifdef MOY_ON_BOARD
    xSemaphoreGive(s->h);
#else
    pthread_mutex_lock(&s->m);
    s->n = 1;
    pthread_cond_signal(&s->c);
    pthread_mutex_unlock(&s->m);
#endif
}

// Taken within `us` (<0: forever): true.
bool moy_os_sem_take(sem_t_ *s, int64_t us) {
#ifdef MOY_ON_BOARD
    TickType_t t = us < 0 ? portMAX_DELAY : (TickType_t)((us + 999) / 1000 / portTICK_PERIOD_MS + 1);
    return xSemaphoreTake(s->h, t) == pdTRUE;
#else
    pthread_mutex_lock(&s->m);
    if (us < 0) {
        while (!s->n) {
            pthread_cond_wait(&s->c, &s->m);
        }
    } else {
        struct timespec at;
        clock_gettime(CLOCK_REALTIME, &at);
        int64_t ns = (int64_t)at.tv_nsec + us * 1000;
        at.tv_sec += (time_t)(ns / 1000000000);
        at.tv_nsec = (long)(ns % 1000000000);
        while (!s->n && pthread_cond_timedwait(&s->c, &s->m, &at) == 0) {
        }
    }
    bool got = s->n != 0;
    s->n = 0;
    pthread_mutex_unlock(&s->m);
    return got;
#endif
}

// The table's one lock: the processes, their threads and handles.
static sem_t_ g_lock;
static bool g_lock_made;

void moy_os_lock(void) {
    if (!g_lock_made) {
        moy_os_sem_init(&g_lock, true);
        g_lock_made = true;
    }
    moy_os_sem_take(&g_lock, -1);
}

void moy_os_unlock(void) {
    moy_os_sem_give(&g_lock);
}


static task_t task_self(void) {
#ifdef MOY_ON_BOARD
    return xTaskGetCurrentTaskHandle();
#else
    return pthread_self();
#endif
}

// The task watchdog fed for a task that waits on a module (a background
// command's door): a no-op where the task is not watched.
void moy_os_task_feed(void) {
#ifdef MOY_ON_BOARD
    if (esp_task_wdt_status(NULL) == ESP_OK) {
        esp_task_wdt_reset();
    }
#endif
}

static bool task_is(task_t a, task_t b) {
#ifdef MOY_ON_BOARD
    return a == b;
#else
    return pthread_equal(a, b);
#endif
}

moy_os_proc_t *moy_os_g_proc[MOY_OS_PROCS];
moy_os_stats_t moy_os_g_stats;
moy_os_net_fn moy_os_g_net;
void *moy_os_g_net_ctx;
int moy_os_g_err_none;              // errno for a thread no process owns

void moy_os_log_line(moy_os_proc_t *p, int level, const char *text) {
    moy_log_write(level, p != NULL ? p->pid : MOY_LOG_KERNEL, text, strlen(text));
}

// A text of the module's length, `cap` at most, read only inside the region
// of its process it starts in: another of its threads may take its NUL away
// after the row's check, and a read past the region could run off the end of
// PSRAM. `cap` or more: no NUL inside both.
size_t moy_os_text_len(thr_t *t, const char *p, size_t cap) {
    size_t bound = cap < PTRDIFF_MAX ? cap : PTRDIFF_MAX;
#ifdef MOY_OS_UMODE
    if (t != NULL && t->u != NULL) {
        size_t room = moy_u_room(t->u, p);
        if (room < bound) {
            size_t n = strnlen(p, room);
            return n < room ? n : cap;
        }
    }
#endif
    (void)t;
    size_t n = strnlen(p, bound);
    return n < bound ? n : cap;
}

// Which task is which thread: static, so a lookup never reads a record
// another task's proc_end may be freeing. A thread's entry is set before its
// first row and cleared before its record goes; a running thread's record
// outlives its entry.
static struct {
    volatile task_t task;
    thr_t *volatile thr;
} g_self[MOY_OS_PROCS * MOY_OS_THREADS];

static void self_set(thr_t *t) {
    for (uint32_t i = 0; i < MOY_OS_PROCS * MOY_OS_THREADS; i++) {
        if (g_self[i].thr == NULL) {
            g_self[i].thr = t;
            g_self[i].task = task_self();
            return;
        }
    }
}

void moy_os_self_clear(thr_t *t) {
    for (uint32_t i = 0; i < MOY_OS_PROCS * MOY_OS_THREADS; i++) {
        if (g_self[i].thr == t) {
            memset((void *)&g_self[i].task, 0, sizeof g_self[i].task);
            g_self[i].thr = NULL;
        }
    }
}

// The calling thread's record, or NULL: a thread no process owns.
static thr_t *self_thr(void) {
    task_t me = task_self();
    for (uint32_t i = 0; i < MOY_OS_PROCS * MOY_OS_THREADS; i++) {
        thr_t *t = g_self[i].thr;
        if (t != NULL && task_is(g_self[i].task, me)) {
            return t;
        }
    }
    return NULL;
}

void moy_os_errno_set(int e) {
    thr_t *t = self_thr();
    if (t != NULL) {
        *t->errp = e;
    } else {
        moy_os_g_err_none = e;
    }
}

// -- a thread's life --------------------------------------------------------------

static void thr_end(thr_t *t) __attribute__((noreturn));

// A joiner and the process's waiters woken, then the record DONE: its last
// touch of the record and the process, which a reaper that sees it frees.
static void thr_done(thr_t *t) {
    moy_os_lock();
    moy_os_self_clear(t);
    moy_os_sem_give(&t->done);
    moy_os_sem_give(&t->p->wake);
    moy_os_sem_give(&t->p->stopped);
#ifdef MOY_OS_UMODE
    if (t->p->computes == t) {
        t->p->computes = NULL;
    }
#endif
    t->state = T_DONE;
    moy_os_unlock();
}

// The thread stops where it stands: DONE and parked for its reaper (a board),
// or back in thr_main's frame by longjmp (a host), which ends it there.
// Never pthread_exit: its unwinding walks the module's frames, whose code
// and unwind tables the module's unload takes away.
static void thr_end(thr_t *t) {
#ifdef MOY_ON_BOARD
    thr_done(t);
    for (;;) {
        vTaskSuspend(NULL);
    }
#else
    longjmp(t->home, 1);
#endif
}

// A row's start and end. `in_row` counts the kernel code a thread is in: a
// thread inside some is never deleted where it stands (proc_end), and one
// whose process is ending leaves at the row's end instead, still counted, so
// its end is DONE and never a delete of kernel code.
thr_t *moy_os_enter(void) {
    thr_t *t = self_thr();
    if (t != NULL) {
        t->in_row++;
    }
    return t;
}

void moy_os_leave(thr_t *t) {
    if (t == NULL) {
        return;
    }
    if (t->in_row == 1 && t->p->ending) {
        thr_end(t);
    }
    t->in_row--;
}

bool moy_os_ending(thr_t *t) {
    return t != NULL && t->p->ending;
}

typedef struct {
    thr_t *t;
    int op;
} go_t;

#ifdef MOY_OS_UMODE
u_area_t *moy_os_u_area(const thr_t *t) {
    return (u_area_t *)t->u->shi - 1;
}

// The module's code at `fn` in U-mode on thread t (moy_umode.h): a0..a4 = a.
static int u_call(thr_t *t, uint32_t fn, const uint32_t a[5]) {
    return moy_u_run(t->u, fn, t->p->mod.uret, t->usp, a);
}
#endif

// The module's entry for `op` on thread t: its own code, in U-mode where the
// module runs there.
static int mod_call(thr_t *t, int op, int argc, char **argv) {
    moy_os_proc_t *p = t->p;
#ifdef MOY_OS_UMODE
    if (p->u != NULL) {
        uint32_t a[5] = { p->mod.utable, (uint32_t)op, (uint32_t)argc, (uint32_t)argv, 0 };
        return u_call(t, (uint32_t)p->mod.entry, a);
    }
#endif
    return p->mod.entry(&moy_os_table, op, argc, argv, NULL);
}

#ifdef MOY_ON_BOARD
static void thr_main(void *arg)
#else
static void *thr_main(void *arg)
#endif
{
    thr_t *t = arg;
    moy_os_proc_t *p = t->p;
    const bool service = p->service;
    const uint32_t pid = p->pid;
    t->task = task_self();
    moy_os_lock();
    self_set(t);
    moy_os_unlock();
    if (service && t == &p->thr[0]) {
        moy_evq_mine(pid);
    }
    if (service && !p->game) {
        moy_behind_join();
    }
#ifndef MOY_ON_BOARD
    if (setjmp(t->home) != 0) {
        thr_done(t);
        return NULL;
    }
#endif
#ifdef MOY_OS_UMODE
    // A U-mode module's constructors run on its first thread (on a board's S3
    // the loader runs them).
    if (t == &p->thr[0] && p->u != NULL) {
        for (uint32_t i = 0; i < p->mod.uinits; i++) {
            uint32_t a[5] = { 0 };
            t->in_row = 0;
            u_call(t, p->mod.uinit[i], a);
            t->in_row = 1;
        }
    }
#endif
    if (t == &p->thr[0]) {
        // A command's main, or a service's loop.
#ifdef MOY_OS_UMODE
        char **argv = p->u != NULL ? p->uargv : p->argv;
#else
        char **argv = p->argv;
#endif
        t->in_row = 0;
        int code = mod_call(t, MOY_ELF_OP_MAIN, p->argc, argv);
        t->in_row = 1;
        moy_os_lock();
        if (!p->main_done) {
            p->code = code;
            p->main_done = 1;
        }
        moy_os_unlock();
        if (service) {
            moy_evq_want(pid, MOY_EVQ_WANT_POLL);    // its reap is the VM's
        }
    } else {
        t->in_row = 0;
#ifdef MOY_OS_UMODE
        if (p->u != NULL) {
            uint32_t a[5] = { (uint32_t)t->arg };
            t->out = (void *)(uintptr_t)u_call(t, (uint32_t)t->start, a);
        } else
#endif
        t->out = t->start(t->arg);
        t->in_row = 1;
    }
    thr_end(t);
#ifndef MOY_ON_BOARD
    return NULL;
#endif
}

// A task for record `t` with the process's caps: 0, or an errno value.
#ifdef MOY_OS_UMODE
static size_t u_strings(char **v, size_t *count) {
    size_t n = 0;
    *count = 0;
    for (; v != NULL && *v != NULL; v++) {
        n += strlen(*v) + 1;
        (*count)++;
    }
    return n;
}

static size_t env_len(const char *e) {
    size_t n = 1;
    for (; e != NULL && *e; e += strlen(e) + 1) {
        n += strlen(e) + 1;
    }
    return n;
}

// A U-mode process's memory -- its stacks and its maps -- is a block of the
// PSRAM ledger's PROCS row (moy_mem.h), so the run's reservation sees it
// taken (THE RUNS). One no free block of PSRAM holds is made of its pages
// (moy_kmem.h, MOY_KMEM_SPILL), so a game that fits what is free starts
// however many pieces it is in.
void *moy_os_u_take(size_t len) {
    return moy_mem_take(moy_mem_kind_row(MOY_MEM_PROCS), len, MOY_U_ALIGN,
                        MOY_KMEM_PSRAM | MOY_KMEM_SPILL);
}

// Memory a process could read, zeroed and freed: what a dead process held
// never reaches the next holder of the heap's block.
void moy_os_u_scrub_free(void *mem) {
    if (mem != NULL) {
        moy_kmem_scrub(mem);
        (void)moy_mem_give(mem);
    }
}

// Thread t's U stack and windows: its u_area_t at the top and, for the first
// thread, argv and the environment below it. 0, or an errno value.
static int u_thread(thr_t *t) {
    moy_os_proc_t *p = t->p;
    bool first = t == &p->thr[0];
    size_t argc = 0;
    size_t extra = first ? u_strings(p->argv, &argc) + (argc + 1) * sizeof(char *)
                           + env_len(p->env) + 16 : 0;
    uint32_t len = MOY_U_UP(p->caps.stack + sizeof(u_area_t) + extra);
    uint8_t *mem = moy_os_u_take(len);
    moy_u_space_t *u = moy_os_alloc(sizeof *u);
    if (mem == NULL || u == NULL || moy_u_add(p->u, (uint32_t)mem, (uint32_t)mem + len,
                                              MOY_U_R | MOY_U_W) != 0) {
        (void)moy_mem_give(mem);
        moy_os_free(u);
        return ENOMEM;
    }
    memset(mem, 0, len);        // nothing of the heap's last holder shows
    u->proc = p->u;
    u->id = moy_u_new_id();
    u->slo = (uint32_t)mem;
    u->shi = (uint32_t)mem + len;
    u->ending = &p->ending;
    u->thr = t;
    t->u = u;
    t->ustack = mem;
    u_area_t *area = moy_os_u_area(t);
    memset(area, 0, sizeof *area);
    t->errp = &area->err;
    uint8_t *at = (uint8_t *)area;
    if (first) {
        size_t n = env_len(p->env);
        at -= n;
        p->uenv = (char *)at;
        if (p->env != NULL) {
            memcpy(at, p->env, n - 1);
        }
        at[n - 1] = 0;
        size_t sn = u_strings(p->argv, &argc);
        at -= sn;
        char *str = (char *)at;
        at = (uint8_t *)(((uint32_t)at - (argc + 1) * sizeof(char *)) & ~3u);
        p->uargv = (char **)at;
        for (size_t i = 0; i < argc; i++) {
            size_t k = strlen(p->argv[i]) + 1;
            memcpy(str, p->argv[i], k);
            p->uargv[i] = str;
            str += k;
        }
        p->uargv[argc] = NULL;
    }
    t->usp = (uint32_t)at & ~15u;
    return 0;
}


// Memory a U-mode process held, freed now when no other thread of it can be
// inside a row or running on another core, else at the process's end.
static void u_free(moy_os_proc_t *p, void *mem) {
    bool busy = p->caps.core < 0
                || (p->caps.lane_core != MOY_OS_LANE_SAME && p->caps.lane_core != p->caps.core);
    thr_t *me = self_thr();
    for (uint32_t k = 0; k < MOY_OS_THREADS; k++) {
        busy |= &p->thr[k] != me && p->thr[k].state == T_LIVE && p->thr[k].in_row > 0;
    }
    retired_t *r = busy ? moy_os_alloc(sizeof *r) : NULL;
    if (r == NULL) {
        moy_os_u_scrub_free(mem);
        return;
    }
    r->mem = mem;
    r->next = __atomic_load_n(&p->retired, __ATOMIC_RELAXED);
    while (!__atomic_compare_exchange_n(&p->retired, &r->next, r, false, __ATOMIC_ACQ_REL,
                                        __ATOMIC_RELAXED)) {
    }
}

// A thread's U stack and windows let go, its task gone.
void moy_os_u_thread_end(thr_t *t) {
    if (t->u == NULL) {
        return;
    }
    moy_u_drop(t->p->u, t->u->slo);
    u_free(t->p, t->ustack);
    moy_os_free(t->u);
    t->u = NULL;
    t->ustack = NULL;
}
#endif

int moy_os_thr_spawn(thr_t *t) {
    moy_os_proc_t *p = t->p;
    t->errp = &t->err;
#ifdef MOY_OS_UMODE
    if (p->u != NULL) {
        int e = u_thread(t);
        if (e != 0) {
            t->state = T_FREE;
            return e;
        }
    }
#endif
    moy_os_sem_init(&t->done, false);
    t->in_row = 1;              // thr_main's own code until the module's runs
    t->state = T_LIVE;
#ifdef MOY_ON_BOARD
    TaskHandle_t h = NULL;
    bool lane = t != &p->thr[0] && p->caps.lane_core != MOY_OS_LANE_SAME;
    int want = lane ? p->caps.lane_core : p->caps.core;
    int prio = lane ? p->caps.lane_prio : p->caps.prio;
    BaseType_t core = want < 0 ? tskNO_AFFINITY : (BaseType_t)want;
    // The record is LIVE before the task can run, so its first row finds it.
    if (!moy_task_spawn_as(MOY_TASK_ELF, NULL, p->caps.stack, prio, (int)core,
                           thr_main, t, &h)) {
        t->state = T_FREE;
        moy_os_sem_fini(&t->done);
#ifdef MOY_OS_UMODE
        moy_os_u_thread_end(t);
#endif
        return EAGAIN;
    }
    t->task = h;
    return 0;
#else
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    pthread_attr_setstacksize(&a, p->caps.stack < 65536 ? 65536 : p->caps.stack);
    moy_os_lock();
    int r = pthread_create(&t->task, &a, thr_main, t);
    moy_os_unlock();
    pthread_attr_destroy(&a);
    if (r != 0) {
        t->state = T_FREE;
        moy_os_sem_fini(&t->done);
        return r;
    }
    return 0;
#endif
}

// A DONE thread's task deleted (a board) and its record freed.
void moy_os_thr_reap(thr_t *t) {
    moy_os_self_clear(t);
#ifdef MOY_ON_BOARD
    moy_task_delete(MOY_TASK_ELF, t->task);
#endif
#ifdef MOY_OS_UMODE
    moy_os_u_thread_end(t);
#endif
    moy_os_sem_fini(&t->done);
    memset(t, 0, sizeof *t);
}

// -- handles -----------------------------------------------------------------------

int moy_os_handle_new(moy_os_proc_t *p, uint8_t kind, void *ptr, int fd) {
    for (uint32_t i = 0; i < MOY_OS_HANDLES; i++) {
        if (p->h[i].kind == H_FREE) {
            p->h[i].kind = kind;
            p->h[i].gen = (uint16_t)(p->h[i].gen + 1u);
            p->h[i].users = 0;
            p->h[i].closing = 0;
            p->h[i].ptr = ptr;
            p->h[i].fd = fd;
            return (int)i;
        }
    }
    return -1;
}

// Handle `i` given back: what it holds let go.
void moy_os_handle_drop(moy_os_proc_t *p, uint32_t i) {
    handle_t *h = &p->h[i];
    switch (h->kind) {
    case H_MUTEX:
        moy_os_sem_fini(h->ptr);
        moy_os_free(h->ptr);
        break;
    case H_DIR:
        moy_os_free(((dir_t *)h->ptr)->names);
        moy_os_free(h->ptr);
        break;
    case H_FD:
        if (p->s != NULL) {
            moy_sh_fd_close(p->s, h->fd);
        }
        break;
    case H_SOCK:
        SK(close)(h->fd);
        break;
    case H_ADDR:
#ifdef MOY_OS_UMODE
        if (p->u != NULL) {
            moy_os_u_unmap(p, h->ptr, true);
            break;
        }
#endif
        SK(freeaddrinfo)(h->ptr);
        break;
    default:
        return;
    }
    h->kind = H_FREE;
    h->ptr = NULL;
    h->users = 0;
    h->closing = 0;
}

// A module's id for handle `i`: its slot and its slot's generation, so a
// stale id never names the slot's next holder; never 0 nor all ones
// (PTHREAD_MUTEX_INITIALIZER's).
uint32_t moy_os_handle_id(const moy_os_proc_t *p, int i) {
    return (uint32_t)p->h[i].gen << 8 | (uint32_t)(i + 1);
}

int moy_os_handle_of(const moy_os_proc_t *p, uint32_t id, uint8_t kind) {
    uint32_t i = (id & 0xffu) - 1u;
    if (i >= MOY_OS_HANDLES || p->h[i].kind != kind || moy_os_handle_id(p, (int)i) != id) {
        return -1;
    }
    return (int)i;
}

// -- the session's calls ------------------------------------------------------------

// fn(arg) on the task that may touch the session (the command's waiting
// task): 0, or -1 when the process has none or is ending.
int moy_os_on_session(thr_t *t, void (*fn)(void *arg), void *arg) {
    moy_os_proc_t *p = t->p;
    if (p->s == NULL) {
        return -1;
    }
    moy_os_sem_take(&p->hop_lock, -1);
    if (p->ending) {
        moy_os_sem_give(&p->hop_lock);
        return -1;
    }
    p->hop_arg = arg;
    p->hop_fn = fn;
    moy_os_sem_give(&p->wake);
    while (!moy_os_sem_take(&p->hop_done, MOY_OS_SLICE_US)) {
        if (p->ending && p->hop_fn == fn) {
            p->hop_fn = NULL;
            moy_os_sem_give(&p->hop_lock);
            return -1;
        }
    }
    moy_os_sem_give(&p->hop_lock);
    return 0;
}

// -- the rows the role door serves -------------------------------------------------
//
// An app call (docs/api_reference.md) is the role table's row for the
// process's app run, its fields packed as the door takes them
// (native/moy_app/moy_app.h's moy_app_role): run on the VM's task -- a
// command's through the task that serves its session, a service's as a hop
// on the VM's queue (moy_vmq.h), which the scheduler's poll serves -- a
// read of what the look and the clipboard write where it is called, under the
// state's seqlock, or a row over the kernel's own locked state (its queues,
// timers and log, the store and the settings: the how "here") run where it is
// called, and hopped only where it answers that it needs the VM. Neither a
// hop's wait nor a here row's time is its wake's cost; a queue that is full
// answers EAGAIN.

#if MOY_OS_APP
typedef struct {
    const moy_app_run_t *run;
    uint32_t row;
    const uint8_t *arg;
    size_t n;
    void *out;
    size_t cap;
    int32_t r;
} role_call_t;
#endif // MOY_OS_APP

// fn(arg) on the VM's task for service `p`, the calling thread waiting until
// it has run (moy_vmq_hop): its wait is moved out of the wake that made it.
// False when the queue is full, fn not run.
static bool vm_hop(moy_os_proc_t *p, void (*fn)(void *), void *arg) {
    int64_t t0 = moy_os_now(p);
    moy_os_lock();
    p->hopping++;
    moy_os_unlock();
    int rc = moy_vmq_hop(p->pid, fn, arg, NULL);
    int64_t waited = moy_os_now(p) - t0;
    moy_os_lock();
    p->hopping--;
    if (p->woke_us != 0) {
        p->woke_us += waited;
    } else {
        p->started_us += waited;
    }
    moy_os_unlock();
    return rc == MOY_VMQ_OK;
}

#if MOY_OS_APP
// A row answered on the module's own thread: its time is the console's (the
// store's lock and its medium), moved out of the wake that made it as a
// hop's wait is.
static void here_role(moy_os_proc_t *p, role_call_t *c) {
    moy_os_lock();
    p->here++;
    moy_os_unlock();
    int64_t t0 = moy_os_now(p);
    c->r = moy_app_role_here(c->run->a, c->run->g, c->row, c->arg, c->n, c->out, c->cap);
    int64_t took = moy_os_now(p) - t0;
    moy_os_lock();
    p->here--;
    if (p->woke_us != 0) {
        p->woke_us += took;
    } else {
        p->started_us += took;
    }
    moy_os_unlock();
}

// A row the door serves, hopped while no VM runs, waits for the VM.
static void role_body(void *arg) {
    role_call_t *c = arg;
    c->r = moy_app_role(c->run->a, c->run->g, c->row, c->arg, c->n, c->out, c->cap);
    if (c->r == -MOY_APP_NEEDS_VM) {
        moy_vmq_defer();
    }
}
#endif // MOY_OS_APP

static void put32(uint8_t *q, uint32_t v) {
    q[0] = (uint8_t)v;
    q[1] = (uint8_t)(v >> 8);
    q[2] = (uint8_t)(v >> 16);
    q[3] = (uint8_t)(v >> 24);
}

#if MOY_OS_APP
// The errno of a door's negative answer (native/os_calls.json's errors).
static int role_errno(int32_t r) {
    switch (-r) {
#define X(code, eno) case MOY_APP_##code: return E##eno;
        MOY_APP_ERRNO(X)
#undef X
        default:
            return role_errno(-MOY_APP_FALLBACK);
    }
}
#endif // MOY_OS_APP

// The errno of an event queue's code (native/os_calls.json's evq_errors).
static int evq_errno(int rc) {
    switch (rc) {
#define X(code, eno, app) case MOY_EVQ_##code: return E##eno;
        MOY_EVQ_CODES(X)
#undef X
        default:
            return EINVAL;
    }
}

#define MOY_OS_CALL_ARGS 8u          // a row's registers bound its fields

#if !MOY_OS_APP
int32_t moy_os_call(uint32_t row, int how, const moy_os_arg_t *a, int n, void *out, size_t cap) {
    (void)row;
    (void)how;
    (void)a;
    (void)n;
    (void)out;
    (void)cap;
    moy_os_errno_set(ENOSYS);
    return -1;
}
#else
int32_t moy_os_call(uint32_t row, int how, const moy_os_arg_t *a, int n, void *out, size_t cap) {
    thr_t *t = moy_os_enter();
    moy_os_proc_t *p = t != NULL ? t->p : NULL;
    int32_t r = -MOY_APP_STALE;
    uint8_t stack[256];
    uint8_t *buf = stack;
    size_t len = 0;
    // Each length is measured once: the text is the module's memory, which
    // another of its threads may change between a measure and the copy.
    size_t lens[MOY_OS_CALL_ARGS];
    if (n < 0 || n > (int)MOY_OS_CALL_ARGS) {
        p = NULL;
    }
    if (p != NULL && moy_app_run_live(&p->run)) {
        for (int i = 0; i < n; i++) {
            size_t k = a[i].kind == MOY_OS_ARG_INT ? 4u
                       : a[i].kind == MOY_OS_ARG_BYTES ? a[i].n
                       : a[i].p != NULL ? moy_os_text_len(t, a[i].p, SIZE_MAX) : 0u;
            if (k == SIZE_MAX) {
                k = 0;
                len = SIZE_MAX / 2;     // no end inside its memory: refused
            }
            lens[i] = k;
            len += 4u + k;
        }
        if (len >= SIZE_MAX / 2) {
            buf = NULL;
        } else if (len > sizeof stack) {
            buf = moy_os_alloc(len);
        }
        if (buf == NULL) {
            r = -MOY_APP_NOMEM;
        } else {
            size_t at = 0;
            for (int i = 0; i < n; i++) {
                if (a[i].kind == MOY_OS_ARG_INT) {
                    put32(buf + at, 4u);
                    put32(buf + at + 4, (uint32_t)a[i].v);
                    at += 8u;
                    continue;
                }
                size_t k = lens[i];
                put32(buf + at, (uint32_t)k);
                if (k) {
                    memcpy(buf + at + 4, a[i].p, k);
                }
                at += 4u + k;
            }
            role_call_t c = { &p->run, row, buf, len, out, out != NULL ? cap : 0u,
                              -MOY_APP_NEEDS_VM };
            if (how == MOY_OS_HERE) {
                here_role(p, &c);
            }
            if (how == MOY_OS_HERE && c.r != -MOY_APP_NEEDS_VM) {
                // answered on the module's own thread
            } else if (how == MOY_OS_SEQ) {
                for (;;) {
                    uint32_t q = moy_app_seq_begin(p->run.a);
                    if (!(q & 1u)) {
                        role_body(&c);
                        if (moy_app_seq_end(p->run.a, q)) {
                            break;
                        }
                    }
                }
            } else if (p->s == NULL) {
                vm_hop(p, role_body, &c);
            } else if (moy_os_on_session(t, role_body, &c) != 0) {
                c.r = -MOY_APP_NEEDS_VM;
            }
            r = c.r;
            if (buf != stack) {
                moy_os_free(buf);
            }
        }
    }
    moy_os_leave(t);
    if (r < 0) {
        moy_os_errno_set(role_errno(r));
        return -1;
    }
    return r;
}
#endif // MOY_OS_APP

// -- the rows: the process ---------------------------------------------------------

void moy_os_exit(int code) {
    moy_os__exit(code);
}

void moy_os__exit(int code) {
    thr_t *t = moy_os_enter();
    if (t == NULL) {
        abort();
    }
    moy_os_proc_t *p = t->p;
    const bool service = p->service;
    const uint32_t pid = p->pid;
    moy_os_lock();
    if (!p->main_done) {
        p->code = code & 0xff;
        p->main_done = 1;
    }
    p->ending = 1;
    moy_os_unlock();
    if (service) {
        moy_evq_want(pid, MOY_EVQ_WANT_POLL);
    }
    thr_end(t);
}

int *moy_os___errno(void) {
    thr_t *t = self_thr();
    return t != NULL ? t->errp : &moy_os_g_err_none;
}

// -- the rows: time ------------------------------------------------------------------
// The wall clock counts from 1970, as POSIX has it and as a file's stamp does (moy_os_stat).

time_t moy_os_time(time_t *out) {
    time_t now = (time_t)moy_unix_time();
    if (out != NULL) {
        *out = now;
    }
    return now;
}

int moy_os_clock_gettime(clockid_t clock, struct timespec *ts) {
    if (ts == NULL) {
        moy_os_errno_set(EFAULT);
        return -1;
    }
    if (clock_gettime(clock, ts) != 0) {
        moy_os_errno_set(errno);
        return -1;
    }
    if (clock == CLOCK_REALTIME) {
        ts->tv_sec += MOY_CLOCK_EPOCH;
    }
    return 0;
}

int moy_os_gettimeofday(struct timeval *tv, void *tz) {
    (void)tz;
    if (tv == NULL) {
        return 0;
    }
    if (gettimeofday(tv, NULL) != 0) {
        moy_os_errno_set(errno);
        return -1;
    }
    tv->tv_sec += MOY_CLOCK_EPOCH;
    return 0;
}

// Sleep `us` in slices, leaving early when the process ends: 0, or EINTR.
int moy_os_doze(thr_t *t, int64_t us) {
    int64_t end = moy_now_us() + us;
    for (int64_t left = us; left > 0; left = end - moy_now_us()) {
        if (moy_os_ending(t)) {
            return EINTR;
        }
        int64_t d = left < MOY_OS_SLICE_US ? left : MOY_OS_SLICE_US;
#ifdef MOY_ON_BOARD
        vTaskDelay((TickType_t)((d + 999) / 1000 / portTICK_PERIOD_MS + 1));
#else
        struct timespec ts = { (time_t)(d / 1000000), (long)(d % 1000000) * 1000 };
        nanosleep(&ts, NULL);
#endif
    }
    return 0;
}

int moy_os_nanosleep(const struct timespec *req, struct timespec *rem) {
    thr_t *t = moy_os_enter();
    int r = 0;
    if (req == NULL || req->tv_nsec < 0 || req->tv_nsec >= 1000000000) {
        moy_os_errno_set(EINVAL);
        r = -1;
    } else if (moy_os_doze(t, (int64_t)req->tv_sec * 1000000 + req->tv_nsec / 1000) != 0) {
        if (rem != NULL) {
            rem->tv_sec = 0;
            rem->tv_nsec = 0;
        }
        moy_os_errno_set(EINTR);
        r = -1;
    }
    moy_os_leave(t);
    return r;
}

int moy_os_usleep(useconds_t us) {
    thr_t *t = moy_os_enter();
    int r = moy_os_doze(t, (int64_t)us);
    if (r) {
        moy_os_errno_set(r);
    }
    moy_os_leave(t);
    return r ? -1 : 0;
}

unsigned moy_os_sleep(unsigned s) {
    thr_t *t = moy_os_enter();
    int r = moy_os_doze(t, (int64_t)s * 1000000);
    moy_os_leave(t);
    return r ? s : 0;
}

// -- the rows: threads -----------------------------------------------------------------

// pthread_t is the thread's slot and the slot's generation, never 0: a stale
// one never names the slot's next thread.
static uint32_t thr_id(const moy_os_proc_t *p, const thr_t *t) {
    return (uint32_t)t->gen << 8 | (uint32_t)(t - p->thr + 1);
}

static thr_t *thr_of(moy_os_proc_t *p, uint32_t id) {
    uint32_t i = (id & 0xffu) - 1u;
    if (i >= MOY_OS_THREADS || (p->thr[i].state != T_LIVE && p->thr[i].state != T_DONE)
        || p->thr[i].gen != (id >> 8)) {
        return NULL;
    }
    return &p->thr[i];
}

int moy_os_pthread_create(pthread_t *thread, const pthread_attr_t *attr,
                          void *(*start)(void *), void *arg) {
    (void)attr;
    thr_t *t = moy_os_enter();
    int r = EPERM;
    if (t != NULL && start != NULL && !t->p->ending) {
        moy_os_proc_t *p = t->p;
        moy_os_lock();
        // A finished detached thread's slot is reused.
        for (uint32_t i = 1; i < MOY_OS_THREADS; i++) {
            if (p->thr[i].state == T_DONE && p->thr[i].detached && !p->thr[i].joined) {
                uint16_t gen = p->thr[i].gen;
                moy_os_thr_reap(&p->thr[i]);
                p->thr[i].gen = gen;
            }
        }
        thr_t *n = NULL;
        for (uint32_t i = 1; n == NULL && i < MOY_OS_THREADS; i++) {
            if (p->thr[i].state == T_FREE) {
                n = &p->thr[i];
            }
        }
        r = EAGAIN;
        if (n != NULL) {
            uint16_t gen = (uint16_t)(n->gen + 1u);
            memset(n, 0, sizeof *n);
            n->gen = gen ? gen : 1;
            n->p = p;
            n->start = start;
            n->arg = arg;
            n->state = T_NEW;           // no other create takes the slot while it spawns
            moy_os_unlock();
            r = moy_os_thr_spawn(n);
            moy_os_lock();
            if (r == 0 && thread != NULL) {
                *thread = (pthread_t)thr_id(p, n);
            }
        }
        moy_os_unlock();
    }
    moy_os_leave(t);
    return r;
}

// A join claims its thread under the lock: no second join, detach or reap
// can take the record it waits on.
int moy_os_pthread_join(pthread_t thread, void **out) {
    thr_t *t = moy_os_enter();
    int r = ESRCH;
    bool mine = false;
    thr_t *o = NULL;
    if (t != NULL) {
        moy_os_lock();
        o = thr_of(t->p, (uint32_t)thread);
        if (o == t && o != NULL) {
            r = EDEADLK;
        } else if (o != NULL && (o == &t->p->thr[0] || o->detached || o->joined)) {
            r = EINVAL;
        } else if (o != NULL) {
            o->joined = 1;
            mine = true;
        }
        moy_os_unlock();
    }
    if (mine) {
        while (o->state != T_DONE) {
            if (moy_os_ending(t)) {
                break;
            }
            moy_os_sem_take(&o->done, MOY_OS_SLICE_US);
        }
        if (o->state == T_DONE) {
            if (out != NULL) {
                *out = o->out;
            }
            moy_os_lock();
            uint16_t gen = o->gen;
            moy_os_thr_reap(o);
            o->gen = gen;
            moy_os_unlock();
            r = 0;
        } else {
            r = EINTR;
        }
    }
    moy_os_leave(t);
    return r;
}

int moy_os_pthread_detach(pthread_t thread) {
    thr_t *t = moy_os_enter();
    int r = ESRCH;
    if (t != NULL) {
        moy_os_lock();
        thr_t *o = thr_of(t->p, (uint32_t)thread);
        if (o != NULL && (o->joined || o->detached)) {
            r = EINVAL;
        } else if (o != NULL) {
            o->detached = 1;
            r = 0;
        }
        moy_os_unlock();
    }
    moy_os_leave(t);
    return r;
}

pthread_t moy_os_pthread_self(void) {
    thr_t *t = self_thr();
    return t != NULL ? (pthread_t)thr_id(t->p, t) : (pthread_t)0;
}

void moy_os_pthread_exit(void *out) {
    thr_t *t = moy_os_enter();
    if (t == NULL) {
        abort();
    }
    if (t == &t->p->thr[0]) {
        moy_os__exit(0);
    }
    t->out = out;
    thr_end(t);
}

// A mutex the module holds is its handle's id in the type's first word, made
// at its first use when the module used the static initializer.
static uint32_t *mutex_word(pthread_mutex_t *m) {
    return (uint32_t *)(void *)m;
}

// A module's mutex is a binary semaphore, given at its making: any thread may
// give what another took, which is a module's one way to wait for a wake
// (sdk/src/moycart.c's par lane holds two empty between calls). Never a FreeRTOS
// mutex: that has an owner, an owner of any keeps every priority lent to it,
// and a row's own lock lends one (moy_game_snd takes the audio feeder's).
// The mutex `m` names, held for the row (mutex_let) so no destroy frees it
// under a wait: its slot in *k.
static sem_t_ *mutex_of(thr_t *t, pthread_mutex_t *m, bool make, int *k) {
    *k = -1;
    if (t == NULL || m == NULL) {
        return NULL;
    }
    moy_os_lock();
    int h = moy_os_handle_of(t->p, *mutex_word(m), H_MUTEX);
    if (h < 0 && make) {
        sem_t_ *s = moy_os_alloc(sizeof *s);
        if (s != NULL) {
            moy_os_sem_init(s, false);
            moy_os_sem_give(s);
            h = moy_os_handle_new(t->p, H_MUTEX, s, -1);
            if (h < 0) {
                moy_os_sem_fini(s);
                moy_os_free(s);
            } else {
                *mutex_word(m) = moy_os_handle_id(t->p, h);
            }
        }
    }
    sem_t_ *out = NULL;
    if (h >= 0) {
        out = t->p->h[h].ptr;
        t->p->h[h].users++;
        *k = h;
    }
    moy_os_unlock();
    return out;
}

static void mutex_let(thr_t *t, int k) {
    if (k >= 0) {
        moy_os_lock();
        t->p->h[k].users--;
        moy_os_unlock();
    }
}

int moy_os_pthread_mutex_init(pthread_mutex_t *m, const pthread_mutexattr_t *attr) {
    (void)attr;
    thr_t *t = moy_os_enter();
    if (m != NULL) {
        memset(m, 0, sizeof *m);
    }
    int k;
    sem_t_ *s = mutex_of(t, m, true, &k);
    mutex_let(t, k);
    moy_os_leave(t);
    return s != NULL ? 0 : EAGAIN;
}

int moy_os_pthread_mutex_destroy(pthread_mutex_t *m) {
    thr_t *t = moy_os_enter();
    int r = EINVAL;
    if (t != NULL && m != NULL) {
        moy_os_lock();
        int h = moy_os_handle_of(t->p, *mutex_word(m), H_MUTEX);
        if (h >= 0 && t->p->h[h].users != 0) {
            r = EBUSY;
        } else if (h >= 0) {
            moy_os_handle_drop(t->p, (uint32_t)h);
            *mutex_word(m) = 0;
            r = 0;
        }
        moy_os_unlock();
    }
    moy_os_leave(t);
    return r;
}

int moy_os_pthread_mutex_lock(pthread_mutex_t *m) {
    thr_t *t = moy_os_enter();
    int k;
    sem_t_ *s = mutex_of(t, m, true, &k);
    int r = s != NULL ? 0 : EINVAL;
    while (s != NULL && !moy_os_sem_take(s, MOY_OS_SLICE_US)) {
        if (moy_os_ending(t)) {
            r = EINTR;
            break;
        }
    }
    mutex_let(t, k);
    moy_os_leave(t);
    return r;
}

int moy_os_pthread_mutex_trylock(pthread_mutex_t *m) {
    thr_t *t = moy_os_enter();
    int k;
    sem_t_ *s = mutex_of(t, m, true, &k);
    int r = s == NULL ? EINVAL : moy_os_sem_take(s, 0) ? 0 : EBUSY;
    mutex_let(t, k);
    moy_os_leave(t);
    return r;
}

int moy_os_pthread_mutex_unlock(pthread_mutex_t *m) {
    thr_t *t = moy_os_enter();
    int k;
    sem_t_ *s = mutex_of(t, m, false, &k);
    if (s != NULL) {
        moy_os_sem_give(s);
    }
    mutex_let(t, k);
    moy_os_leave(t);
    return s != NULL ? 0 : EINVAL;
}

// -- the rows: Moybyte's -------------------------------------------------------------

int moy_os_moy_log(int level, const char *text) {
    thr_t *t = moy_os_enter();
    if (text != NULL) {
        size_t n = moy_os_text_len(t, text, MOY_LOG_TEXT_MAX);
        moy_log_write(level < 0 || level >= MOY_LOG_LEVELS ? MOY_LOG_INFO : level,
                      t != NULL ? t->p->pid : MOY_LOG_KERNEL, text,
                      n < MOY_LOG_TEXT_MAX ? n : MOY_LOG_TEXT_MAX);
    }
    moy_os_leave(t);
    return text != NULL ? 0 : -1;
}

int moy_os_moy_term_size(int *cols, int *rows) {
    thr_t *t = moy_os_enter();
    fcall_t c = { .op = F_TERM };
    long r = moy_os_fcall(t, &c);
    if (r >= 0) {
        if (cols != NULL) {
            *cols = (int)(r >> 16);
        }
        if (rows != NULL) {
            *rows = (int)(r & 0xffff);
        }
    }
    moy_os_leave(t);
    return r >= 0 ? 0 : -1;
}

// -- the rows: a game's screen -------------------------------------------------------
//
// A game's screen is its pid's slot (native/moy_kernel/moy_screen_slot.h),
// opened with the game and closed at its stop: moy_present hands the
// module's pixels over, waiting while the console holds the last frame
// (moy_screen_slot.h: copied in, or lent while the front shows them).

int moy_os_moy_screen(int *w, int *h) {
    thr_t *t = moy_os_enter();
    int sw = 0, sh = 0, depth = 0;
    int r = -1;
    if (t == NULL || !t->p->game || moy_screen_slot_size(t->p->pid, &sw, &sh, &depth) != 0) {
        moy_os_errno_set(ENODEV);
    } else {
        if (w != NULL) {
            *w = sw;
        }
        if (h != NULL) {
            *h = sh;
        }
        r = 0;
    }
    moy_os_leave(t);
    return r;
}

// A game's first frame handed over: its start is over, so what it had still to
// take of its run's reservation goes back to the heap and the caches (moy_mem.h,
// THE RUNS). Until then its memory, asked for on its own task, is held for it.
static void begun(moy_os_proc_t *p, int r) {
    if (r == 0 && !p->begun) {
        p->begun = 1;
        (void)moy_mem_need(moy_mem_kind_row(MOY_MEM_PROCS), 0u, 0u);
    }
}

int moy_os_moy_present(const void *px, size_t n) {
    thr_t *t = moy_os_enter();
    if (t == NULL || !t->p->game) {
        moy_os_errno_set(ENODEV);
        moy_os_leave(t);
        return -1;
    }
    int r = moy_screen_slot_present(t->p->pid, px, n);
    begun(t->p, r);
    if (r != 0) {
        // a game's slot gone is its stop
        moy_os_errno_set(r == -ENODEV ? EINTR : -r);
        r = -1;
    }
    moy_os_leave(t);
    return r;
}

// A game's frames from its next present on: `w` x `h` RGB565 words shown in
// the rectangle (x, y, rw, rh) of its screen (moy_screen_slot.h, A SIZED
// FRAME); w and h 0: the screen's own size again.
int moy_os_moy_present_size(int w, int h, int x, int y, int rw, int rh) {
    thr_t *t = moy_os_enter();
    if (t == NULL || !t->p->game) {
        moy_os_errno_set(ENODEV);
        moy_os_leave(t);
        return -1;
    }
    int r = moy_screen_slot_sized(t->p->pid, w, h, x, y, rw, rh);
    if (r != 0) {
        moy_os_errno_set(-r);
        r = -1;
    }
    moy_os_leave(t);
    return r;
}

// A game that leaves each frame it presents as it is until its next present
// has returned says so (moy_screen_slot.h, THE HOLD), from its next one on.
int moy_os_moy_present_hold(int on) {
    thr_t *t = moy_os_enter();
    int r = t != NULL && t->p->game ? moy_screen_slot_hold(t->p->pid, on) : -ENODEV;
    if (r != 0) {
        moy_os_errno_set(-r);
        r = -1;
    }
    moy_os_leave(t);
    return r;
}

// 15-bit pixels, red low, into RGB565 words, by hand.
static void rows_555_565(uint16_t *dst, const uint8_t *src, size_t pitch, size_t w, size_t h) {
    for (; h > 0; h--, src += pitch) {
        const uint16_t *s = (const uint16_t *)(const void *)src;
        for (size_t x = 0; x < w; x++) {
            uint32_t c = s[x];
            *dst++ = (uint16_t)((c & 31u) << 11 | (c & 0x3e0u) << 1 | (c >> 10 & 31u));
        }
    }
}

// Rows of pixels in another format, one after another at `dst`. The rows are
// those that `n` bytes hold whole. A P4's chip makes them where it can
// (moy_rows565.h), the thread asleep meanwhile; elsewhere, and what the chip
// does not take or is at for another, the thread itself.
#define ROWS_ENGINE 4096u               // pixels: fewer are done before the chip is asked
int moy_os_moy_rows_convert(int how, void *dst, size_t room, const void *src, size_t n, int pitch, int w) {
    thr_t *t = moy_os_enter();
    int r = -1;
    size_t row = w > 0 && w <= INT16_MAX ? (size_t)w * 2u : 0, step = pitch > 0 ? (size_t)pitch : 0;
    size_t h = row != 0 && step >= row && n >= row ? (n - row) / step + 1u : 0;
    uintptr_t to = (uintptr_t)dst, from = (uintptr_t)src;
    if (t == NULL || how != MOY_ROWS_555_565 || h == 0 || h > room / row || ((to | from | step) & 1u) != 0
        || (to < from + n && from < to + room)) {
        moy_os_errno_set(EINVAL);
    } else {
#ifdef MOY_OS_UMODE
        if (h * (size_t)w < ROWS_ENGINE || h > INT16_MAX
            || moy_rows565(t->p->pid, dst, room, src, step, w, (int)h) != 0)
#endif
        {
            rows_555_565(dst, src, step, (size_t)w, h);
        }
        r = (int)h;
    }
    moy_os_leave(t);
    return r;
}

// A palette frame whose 256 colours lie apart from its indices
// (moy_screen_slot_present_lut): `lut_n` is their 512 bytes.
int moy_os_moy_present_lut(const void *px, size_t n, const void *lut, size_t lut_n) {
    thr_t *t = moy_os_enter();
    if (t == NULL || !t->p->game) {
        moy_os_errno_set(ENODEV);
        moy_os_leave(t);
        return -1;
    }
    int r = lut_n == MOY_SCREEN_SLOT_PAL_BYTES
            ? moy_screen_slot_present_lut(t->p->pid, px, n, (const uint16_t *)lut) : -EINVAL;
    begun(t->p, r);
    if (r != 0) {
        moy_os_errno_set(r == -ENODEV ? EINTR : -r);
        r = -1;
    }
    moy_os_leave(t);
    return r;
}

// Up to n bytes of the data the console handed the game at its start
// (moy_os_game), from offset off into dst: how many, 0 past its end.
int moy_os_moy_game_data(size_t off, void *dst, size_t n) {
    thr_t *t = moy_os_enter();
    int r = -1;
    if (t == NULL || !t->p->game) {
        moy_os_errno_set(ENODEV);
    } else if (dst == NULL && n > 0) {
        moy_os_errno_set(EFAULT);
    } else {
        size_t have = t->p->data_n;
        size_t k = off < have ? have - off : 0;
        if (k > n) {
            k = n;
        }
        if (k > 0) {
            memcpy(dst, t->p->data + off, k);
        }
        r = (int)k;
    }
    moy_os_leave(t);
    return r;
}

// -- the rows: a game's channels (moy_os.h, A GAME'S CHANNELS) ------------------------

static game_ch_t *ch_of(thr_t *t) {
    return t != NULL && t->p->game ? t->p->ch : NULL;
}

// One verb onto the game's sound queue, a row of MOY_OS_SOUND_ROW words.
static int sound_push(const int32_t row[MOY_OS_SOUND_ROW]) {
    thr_t *t = moy_os_enter();
    game_ch_t *ch = ch_of(t);
    int r = -1;
    if (ch == NULL) {
        moy_os_errno_set(ENODEV);
    } else if (row[0] < MOY_OS_SOUND_SFX || row[0] > MOY_OS_SOUND_VOLUME) {
        moy_os_errno_set(EINVAL);
    } else {
        moy_os_lock();
        if (ch->sounds < MOY_OS_SOUND_MAX) {
            memcpy(ch->sound + MOY_OS_SOUND_ROW * ch->sounds++, row,
                   MOY_OS_SOUND_ROW * sizeof(int32_t));
        }
        moy_os_unlock();
        r = 0;
    }
    moy_os_leave(t);
    return r;
}

int moy_os_moy_game_sound(int op, int a, int b) {
    const int32_t row[MOY_OS_SOUND_ROW] = {op, a, b, 0, 0};
    return sound_push(row);
}

int moy_os_moy_game_sfx(int n, int chan, int offset, int length) {
    const int32_t row[MOY_OS_SOUND_ROW] = {MOY_OS_SOUND_SFX, n, chan, offset, length};
    return sound_push(row);
}

int moy_os_moy_game_snd(const int16_t *pcm, size_t n) {
    thr_t *t = moy_os_enter();
    game_ch_t *ch = ch_of(t);
    moy_os_snd_fn sink = NULL;
    int s = 0;
    if (ch != NULL) {
        moy_os_lock();
        sink = ch->snd;
        s = ch->snd_s;
        moy_os_unlock();
    }
    int r = -1;
    if (sink == NULL) {
        moy_os_errno_set(ENODEV);
    } else {
        uint32_t k = n > 0x7FFFFFFFu ? 0x7FFFFFFFu : (uint32_t)n;
        uint32_t got = sink(s, k ? (const uint8_t *)pcm : NULL, k);
        r = (int)(k && got > k ? k : got);
    }
    moy_os_leave(t);
    return r;
}

int moy_os_moy_game_pmem(const int32_t *cells, size_t n) {
    thr_t *t = moy_os_enter();
    game_ch_t *ch = ch_of(t);
    int r = -1;
    if (ch == NULL) {
        moy_os_errno_set(ENODEV);
    } else {
        int32_t img[256];
        size_t k = n < 256u ? n : 256u;
        memcpy(img, cells, k * sizeof(int32_t));    // read once: its memory is its own
        moy_os_lock();
        memcpy(ch->pmem, img, k * sizeof(int32_t));
        ch->pmem_moved = PMEM_MOVED;
        moy_os_unlock();
        r = 0;
    }
    moy_os_leave(t);
    return r;
}

enum { GF_READ, GF_WRITE, GF_ERASE, GF_LIST };

typedef struct {
    game_ch_t *ch;
    int op;
    const char *name;               // the kernel's copy, NUL-ended
    size_t n;
    uint32_t arg;                   // read's offset, list's index
    void *buf;
    size_t len;
    int32_t r;
} gfile_t;

// On the VM's task (the hop): the cart's file verb, moycore_files' answer; a
// run past its end has no files left (moy_os_late), and the verb's `none`.
static void gfile_body(void *arg) {
    gfile_t *c = arg;
    if (c->ch->over) {
        return;
    }
    uint32_t len = c->len > 0x7FFFFFFFu ? 0x7FFFFFFFu : (uint32_t)c->len;
    switch (c->op) {
    case GF_READ:
        c->r = moycore_files_read(c->ch->files, c->name, c->n, c->arg, c->buf, len);
        break;
    case GF_WRITE:
        c->r = moycore_files_write(c->ch->files, c->name, c->n, c->buf, len);
        break;
    case GF_ERASE:
        c->r = moycore_files_erase(c->ch->files, c->name, c->n);
        break;
    default:
        c->r = moycore_files_list(c->ch->files, c->name, c->n, c->arg, c->buf, len);
        break;
    }
}

// THE WRITE OFF THE FRAME. A write's work on the medium is the calling
// thread's, under the store's lock, so the console's frame does not wait for
// it: a hop readies the folder and names the staging file, the thread writes
// it and makes it the file (its time the console's, as a here row's is), and
// a second hop puts it in the session's list (moycore_files.h). Where the
// thread cannot write the file's volume (internal flash) the second hop is the
// whole write, in the console's frame. The
// thread is inside a row from the first hop to the last, so a stop waits for
// it and never deletes it with the lock held (moy_os.h, ENDING). The medium's
// part runs at the idle priority, below every frame: the card's driver polls,
// and at the frame's priority its turns are whole ticks of the core the frame
// is on. Whoever waits for the store's lock lends its holder its own. A game
// that is being stopped has no frame to keep and two seconds in all, so its
// write, begun or not, has its thread's own priority.
typedef struct {
    gfile_t *c;
    char *part;
    int32_t wrote;
} gwrite_t;

static void gwrite_begin(void *arg) {
    gwrite_t *w = arg;
    gfile_t *c = w->c;
    if (c->ch->over) {
        c->r = -3;
        return;
    }
    c->r = moycore_files_write_begin(c->ch->files, c->name, c->n, (uint32_t)c->len, w->part,
                                     MOYCORE_FILES_PART);
}

static void gwrite_end(void *arg) {
    gwrite_t *w = arg;
    gfile_t *c = w->c;
    if (c->ch->over) {
        // on the medium, with no list to be in; one the VM had to make is not made
        c->r = w->wrote == MOYCORE_FILES_NEEDS_VM ? -3 : w->wrote;
        return;
    }
    int32_t r = moycore_files_write_end(c->ch->files, c->name, c->n, w->wrote);
    if (w->wrote == MOYCORE_FILES_NEEDS_VM) {
        gfile_body(c);
    } else {
        c->r = r;
    }
}

static void write_calm(thr_t *t, bool calm) {
#ifdef MOY_ON_BOARD
    UBaseType_t own = uxTaskPriorityGet(NULL);  // ahead of the lock, whose waiter lends its own
    moy_os_lock();
    if (calm && !t->p->hup) {
        t->prio = own;
        t->calm = 1;
        vTaskPrioritySet(NULL, tskIDLE_PRIORITY);
    } else if (!calm && t->calm) {
        t->calm = 0;
        vTaskPrioritySet(NULL, t->prio);
    }
    moy_os_unlock();
#else
    (void)t;
    (void)calm;
#endif
}

void moy_os_write_hurry(moy_os_proc_t *p) {
#ifdef MOY_ON_BOARD
    moy_os_lock();
    for (uint32_t k = 0; k < MOY_OS_THREADS; k++) {
        thr_t *t = &p->thr[k];
        if (t->state == T_LIVE && t->calm) {
            t->calm = 0;
            vTaskPrioritySet(t->task, t->prio);
        }
    }
    moy_os_unlock();
#else
    (void)p;
#endif
}

static bool game_write(thr_t *t, gfile_t *c) {
    moy_os_proc_t *p = t->p;
    if (moycore_files_write_begin == NULL || c->len > 0x7FFFFFFFu) {
        return vm_hop(p, gfile_body, c);
    }
    gwrite_t w = { c, moy_os_alloc(MOYCORE_FILES_PART), 0 };
    if (w.part == NULL) {
        return vm_hop(p, gfile_body, c);
    }
    bool ok = vm_hop(p, gwrite_begin, &w);
    if (ok && c->r == 0) {
        moy_os_lock();
        p->here++;
        moy_os_unlock();
        int64_t t0 = moy_os_now(p);
        write_calm(t, true);
        w.wrote = moycore_files_write_bytes(w.part, c->buf, (uint32_t)c->len);
        write_calm(t, false);
        int64_t took = moy_os_now(p) - t0;
        moy_os_lock();
        p->here--;
        if (p->woke_us != 0) {
            p->woke_us += took;
        } else {
            p->started_us += took;
        }
        moy_os_unlock();
        ok = vm_hop(p, gwrite_end, &w);
    }
    moy_os_free(w.part);
    return ok;
}

// A file verb's row: its name copied, the verb hopped to the VM's task.
static int game_file(int op, const char *name, size_t n, uint32_t arg, void *buf, size_t len) {
    static const int32_t none[] = { 0, -3, -1, -1 };    // a host with no files
    thr_t *t = moy_os_enter();
    game_ch_t *ch = ch_of(t);
    int32_t r = none[op];
    char stack[128];
    char *copy = stack;
    if (ch != NULL && ch->files != NULL && moycore_files_read != NULL) {
        if (n >= sizeof stack) {
            copy = moy_os_alloc(n + 1u);
        }
        if (copy != NULL) {
            if (n > 0) {
                memcpy(copy, name, n);
            }
            copy[n] = 0;
            gfile_t c = { ch, op, copy, n, arg, buf, len, r };
            if (op == GF_WRITE ? game_write(t, &c) : vm_hop(t->p, gfile_body, &c)) {
                r = c.r;
            }
            if (op == GF_WRITE) {
                ch->refused = r == -2 || r == -3;   // moy_files.h's answers
            }
            if (copy != stack) {
                moy_os_free(copy);
            }
        }
    }
    moy_os_leave(t);
    return (int)r;
}

int moy_os_moy_game_read(const char *name, size_t n, uint32_t off, void *dst, size_t len) {
    return game_file(GF_READ, name, n, off, dst, len);
}

int moy_os_moy_game_write(const char *path, size_t n, const void *data, size_t len) {
    return game_file(GF_WRITE, path, n, 0u, (void *)data, len);
}

int moy_os_moy_game_erase(const char *path, size_t n) {
    return game_file(GF_ERASE, path, n, 0u, NULL, 0u);
}

int moy_os_moy_game_list(const char *prefix, size_t n, uint32_t index, void *dst, size_t cap) {
    return game_file(GF_LIST, prefix, n, index, dst, cap);
}

// THE SEAL. HMAC-SHA256 of a module's bytes under a key the console keeps for
// the cart, 32 random bytes made the first time, in a file of its folder no
// name of the cart's reaches (SEAL is not among its "writable"). So a module
// that reads back what it wrote tells it from what somebody else made, and
// the key goes where the cart's files go: into a backup, onto another console
// with its card. Whoever is handed a stranger's whole backup has the
// stranger's key with it, and what that sealed is believed.
#define SEAL "~seal"

typedef struct {
    game_ch_t *ch;
    bool ok;
} seal_t;

static void seal_key(void *arg) {
    seal_t *s = arg;
    game_ch_t *ch = s->ch;
    if (ch->over || ch->dir[0] == 0) {
        return;
    }
    struct moycore_files *f = moycore_files_open(ch->dir, SEAL, sizeof SEAL);
    if (f == NULL) {
        return;
    }
    uint8_t key[sizeof ch->seal];
    // Another key in its place would close every file sealed under it: one is
    // made only where the medium says there is none.
    int there = moycore_files_there(f, SEAL, sizeof SEAL - 1u);
    if (there == 0 && moy_seal_random != NULL) {
        moy_seal_random(key, sizeof key);
        s->ok = moycore_files_write(f, SEAL, sizeof SEAL - 1u, key, sizeof key) == 0;
    } else if (there > 0) {
        s->ok = moycore_files_read(f, SEAL, sizeof SEAL - 1u, 0u, key, sizeof key) == (int32_t)sizeof key;
    }
    moycore_files_close(f);
    if (s->ok) {
        moy_os_lock();
        memcpy(ch->seal, key, sizeof key);
        ch->sealed = true;
        moy_os_unlock();
    }
}

int moy_os_moy_game_seal(const void *data, size_t n, void *mac, size_t cap) {
    thr_t *t = moy_os_enter();
    game_ch_t *ch = ch_of(t);
    seal_t s = {ch, ch != NULL && ch->sealed};
    uint8_t out[32];
    if (ch != NULL && !s.ok && moycore_files_open != NULL && moy_crypto_hmac_sha256 != NULL &&
        !vm_hop(t->p, seal_key, &s)) {
        s.ok = false;
    }
    if (s.ok && cap >= sizeof out) {
        moy_os_proc_t *p = t->p;
        moy_os_lock();
        p->here++;
        moy_os_unlock();
        s.ok = moy_crypto_hmac_sha256(ch->seal, sizeof ch->seal, data, n, out, sizeof out) == (int32_t)sizeof out;
        moy_os_lock();
        p->here--;
        moy_os_unlock();
    }
    if (cap < sizeof out) {
        s.ok = false;
        moy_os_errno_set(EINVAL);
    } else if (s.ok) {
        memcpy(mac, out, sizeof out);
    } else {
        moy_os_errno_set(EIO);
    }
    moy_os_leave(t);
    return s.ok ? 0 : -1;
}

// -- the rows: the event descriptor ------------------------------------------------
//
// The process's event queue (moy_evq.h), read as descriptor MOY_EVQ_FD: by
// read (evq_read), poll and select (poll_in), on the calling thread.

bool moy_os_evq_over(const moy_os_proc_t *p) {
    return p->hup || (p->service && !moy_evq_has(p->pid));
}

// A record of `p`'s queue into buf: its bytes, 0 once its stop hung the
// descriptor up, or -1 with errno.
long moy_os_evq_read(moy_os_proc_t *p, void *buf, size_t n) {
    if (moy_os_evq_over(p)) {
        return 0;
    }
    size_t len = 0;
    int rc = moy_evq_read(p->pid, buf, n, &len);
    if (rc != MOY_EVQ_OK) {
        moy_os_errno_set(evq_errno(rc));
        return -1;
    }
    p->events++;
    return (long)len;
}

int moy_os_moy_send(const char *app, const char *name, const char *args) {
    thr_t *t = moy_os_enter();
    int r = -1;
    // The texts are measured inside the module's region and the kernel copies
    // them: the module's other threads may rewrite them meanwhile.
    size_t an = app != NULL ? moy_os_text_len(t, app, MOY_EVQ_APP) : MOY_EVQ_APP;
    size_t nn = name != NULL ? moy_os_text_len(t, name, MOY_EVQ_NAME) : MOY_EVQ_NAME;
    size_t n = args != NULL ? moy_os_text_len(t, args, SIZE_MAX) : 0;
    if (n == SIZE_MAX) {
        an = MOY_EVQ_APP;           // no end inside its memory: refused
        n = 0;
    }
    uint32_t took = 0;
    int rc = t == NULL ? MOY_EVQ_OK
             : moy_evq_send_text(t->p->pid, app, an, name, nn, args, n, &took);
    if (t == NULL) {
        moy_os_errno_set(EPERM);
    } else if (rc != MOY_EVQ_OK) {
        moy_os_errno_set(evq_errno(rc));
    } else {
        r = (int)took;
    }
    moy_os_leave(t);
    return r;
}

int moy_os_moy_on(const char *name, int on) {
    thr_t *t = moy_os_enter();
    int r = -1;
    if (t == NULL) {
        moy_os_errno_set(EPERM);
    } else if (name == NULL || moy_os_text_len(t, name, MOY_EVQ_NAME) - 1u >= MOY_EVQ_NAME - 1u) {
        moy_os_errno_set(EINVAL);
    } else {
        char name_in[MOY_EVQ_NAME];
        size_t n = moy_os_text_len(t, name, MOY_EVQ_NAME);
        n = n < MOY_EVQ_NAME ? n : MOY_EVQ_NAME - 1u;
        memcpy(name_in, name, n);
        name_in[n] = 0;
        int rc = moy_evq_listen(t->p->pid, name_in, on != 0);
        if (rc == MOY_EVQ_OK) {
            r = 0;
        } else {
            moy_os_errno_set(evq_errno(rc));
        }
    }
    moy_os_leave(t);
    return r;
}

// -- the rows: memory -----------------------------------------------------------------

#ifdef MOY_OS_UMODE
// A mapping of a U-mode process: zeroed, 128-aligned, a window of its own.
void *moy_os_u_map(moy_os_proc_t *p, size_t len) {
    if (len > 0x7fffff80u) {
        return NULL;
    }
    uint32_t n = MOY_U_UP(len);
    map_t *m = moy_os_alloc(sizeof *m);
    void *mem = moy_os_u_take(n);
    if (m == NULL || mem == NULL
        || moy_u_add(p->u, (uint32_t)mem, (uint32_t)mem + n, MOY_U_R | MOY_U_W) != 0) {
        moy_os_free(m);
        (void)moy_mem_give(mem);
        return NULL;
    }
    memset(mem, 0, n);
    m->len = len;
    m->mem = mem;
    moy_os_lock();
    m->next = p->maps;
    p->maps = m;
    p->mapped += len;
    moy_os_unlock();
    return mem;
}

// Mapping `addr` let go; `locked` when the caller holds the table's lock.
bool moy_os_u_unmap(moy_os_proc_t *p, void *addr, bool locked) {
    map_t *m = NULL;
    if (!locked) {
        moy_os_lock();
    }
    for (map_t **at = &p->maps; *at != NULL; at = &(*at)->next) {
        if ((*at)->mem == addr) {
            m = *at;
            *at = m->next;
            p->mapped -= m->len;
            break;
        }
    }
    if (!locked) {
        moy_os_unlock();
    }
    if (m == NULL) {
        return false;
    }
    moy_u_drop(p->u, (uint32_t)m->mem);
    u_free(p, m->mem);
    moy_os_free(m);
    return true;
}
#endif

void *moy_os_mmap(void *addr, size_t len, int prot, int flags, int fd, off_t off) {
    (void)addr;
    (void)prot;
    (void)off;
    thr_t *t = moy_os_enter();
    void *out = MAP_FAILED;
    if (t == NULL) {
        moy_os_errno_set(EPERM);
    } else if (len == 0 || fd != -1 || !(flags & MAP_ANONYMOUS) || (flags & MAP_SHARED)) {
        moy_os_errno_set(len == 0 ? EINVAL : ENODEV);
#ifdef MOY_OS_UMODE
    } else if (t->p->u != NULL) {
        out = moy_os_u_map(t->p, len);
        if (out == NULL) {
            out = MAP_FAILED;
            moy_os_errno_set(ENOMEM);
        }
#endif
    } else {
        map_t *m = len < (size_t)-1 - MAP_HDR ? moy_os_alloc(MAP_HDR + len) : NULL;
        if (m == NULL) {
            moy_os_errno_set(ENOMEM);
        } else {
            m->len = len;
            moy_os_lock();
            m->next = t->p->maps;
            t->p->maps = m;
            t->p->mapped += len;
            moy_os_unlock();
            out = (char *)m + MAP_HDR;
        }
    }
    moy_os_leave(t);
    return out;
}

// A mapping's memory given back, no line of code it held left in the I-cache
// for whoever takes the memory next.
void moy_os_map_free(map_t *m) {
#if defined(MOY_OS_EXEC) && !defined(MOY_OS_UMODE)
    if (m->code) {
        moy_exec_drop((uint32_t)((uintptr_t)m + MAP_HDR), m->len);
    }
#endif
    moy_os_free(m);
}

int moy_os_munmap(void *addr, size_t len) {
    (void)len;
    thr_t *t = moy_os_enter();
    map_t *m = NULL;
#ifdef MOY_OS_UMODE
    if (t != NULL && t->p->u != NULL) {
        int r = moy_os_u_unmap(t->p, addr, false) ? 0 : -1;
        if (r != 0) {
            moy_os_errno_set(EINVAL);
        }
        moy_os_leave(t);
        return r;
    }
#endif
    if (t != NULL) {
        moy_os_lock();
        for (map_t **at = &t->p->maps; *at != NULL; at = &(*at)->next) {
            if ((char *)*at + MAP_HDR == (char *)addr) {
                m = *at;
                *at = m->next;
                t->p->mapped -= m->len;
                break;
            }
        }
        moy_os_unlock();
    }
    if (m != NULL) {
        moy_os_map_free(m);
    } else {
        moy_os_errno_set(EINVAL);
    }
    moy_os_leave(t);
    return m != NULL ? 0 : -1;
}

// THE CODE (moy_umode.h; native/moy_exec, the boards that take it): the
// mapping holding [code, code+n) whole, made visible to instruction fetch
// over that range, and in U-mode turned RX. On an ESP32-S3 it stays writable,
// and its lines leave the I-cache before its memory is freed (moy_os_map_free).
// Anything else: EINVAL; a board without moy_exec, or a process outside
// U-mode on a chip that has it: ENOTSUP.
#ifdef MOY_OS_EXEC
#ifdef MOY_OS_UMODE
#define CODE_IN(p) ((p)->u != NULL)
#define MAP_AT(m) ((uintptr_t)(m)->mem)
#else
#define CODE_IN(p) true
#define MAP_AT(m) ((uintptr_t)(m) + MAP_HDR)
#endif

// The process's mapping that holds [a, a+n), under the table's lock, or NULL.
static map_t *map_holding(const moy_os_proc_t *p, uintptr_t a, size_t n) {
    map_t *m = p->maps;
    while (m != NULL && !(a >= MAP_AT(m) && a - MAP_AT(m) <= m->len && n <= m->len - (a - MAP_AT(m)))) {
        m = m->next;
    }
    return m;
}

static int code_publish(thr_t *t, uintptr_t a, size_t n) {
#ifdef MOY_OS_UMODE
    // A JIT publishes each range it writes, a hundred a frame: a mapping
    // that is code already is found without the table's lock.
    if (moy_u_publish(t->u, (uint32_t)a, n, 0) != 0) {
        moy_os_lock();
        const map_t *m = map_holding(t->p, a, n);
        const uint32_t lo = m != NULL ? (uint32_t)MAP_AT(m) : 0;
        moy_os_unlock();
        if (lo == 0 || moy_u_publish(t->u, (uint32_t)a, n, lo) != 0) {
            return EINVAL;
        }
    }
#else
    moy_os_lock();
    map_t *m = map_holding(t->p, a, n);
    if (m != NULL) {
        m->code = true;
    }
    moy_os_unlock();
    if (m == NULL) {
        return EINVAL;
    }
#endif
    return moy_exec_sync((uint32_t)a, n) == 0 ? 0 : EIO;
}
#endif

int moy_os_moy_code_publish(void *code, size_t n) {
    thr_t *t = moy_os_enter();
    int e = t == NULL ? EPERM : ENOTSUP;
#ifdef MOY_OS_EXEC
    if (t != NULL && CODE_IN(t->p)) {
        e = code_publish(t, (uintptr_t)code, n);
    }
#endif
    (void)code;
    (void)n;
    if (e != 0) {
        moy_os_errno_set(e);
    }
    moy_os_leave(t);
    return e == 0 ? 0 : -1;
}

// Where code published at `code` runs: a mapping's own address on a P4, its
// alias on the instruction bus on an ESP32-S3.
void *moy_os_moy_code_entry(const void *code) {
    thr_t *t = moy_os_enter();
    int e = t == NULL ? EPERM : ENOTSUP;
    uintptr_t at = 0;
#ifdef MOY_OS_EXEC
    if (t != NULL && CODE_IN(t->p)) {
        moy_os_lock();
        const map_t *m = map_holding(t->p, (uintptr_t)code, 1);
        moy_os_unlock();
        at = m != NULL ? moy_exec_at((uint32_t)(uintptr_t)code) : 0;
        e = at != 0 ? 0 : EINVAL;
    }
#endif
    (void)code;
    if (e != 0) {
        moy_os_errno_set(e);
    }
    moy_os_leave(t);
    return (void *)at;
}

// -- a game -----------------------------------------------------------------------------
//
// A game's record is freed only on the console's task (moy_os_game_stop, a
// failed start), the task every call below runs on, so it stays readable
// past the lock there.

static moy_os_proc_t *game_of(uint32_t pid) {
    moy_os_proc_t *p = moy_os_proc_of(pid);
    return p != NULL && p->game ? p : NULL;
}

_Static_assert(MOY_SCREEN_SLOT_IN_SEED == MOY_OS_FRAME_IN_SEED
               && MOY_SCREEN_SLOT_IN >= MOY_OS_FRAME_WORDS, "the slot reads the frame's words");

int moy_os_game_frame(uint32_t pid, uint32_t held, uint32_t pressed, uint32_t ms,
                      uint32_t max_us, const int32_t *in, int n_in) {
    moy_os_proc_t *p = game_of(pid);
    if (p == NULL) {
        return -1;
    }
    bool done = p->main_done;
    int r = moy_screen_slot_frame(pid, held, pressed, ms, in, n_in,
                                  done ? 0u : (max_us + 999u) / 1000u);
    if (r < 0) {
        return -1;
    }
    if (r & MOY_SCREEN_SLOT_SHOWN) {
        return r;
    }
    return p->main_done ? MOY_OS_ENDED : r;
}

int moy_os_game_await(uint32_t pid, uint32_t max_us) {
    moy_os_proc_t *p = game_of(pid);
    if (p == NULL) {
        return -1;
    }
    bool done = p->main_done;
    int r = moy_screen_slot_await(pid, done ? 0u : (max_us + 999u) / 1000u);
    if (r < 0) {
        return -1;
    }
    if (r & MOY_SCREEN_SLOT_SHOWN) {
        return r;
    }
    return p->main_done ? MOY_OS_ENDED : r;
}

int moy_os_game_serve(uint32_t pid, uint32_t max_us) {
    return moy_os_game_frame(pid, 0u, 0u, 0u, max_us, NULL, -1);
}

int moy_os_game_sound(uint32_t pid, int32_t *out, int max) {
    moy_os_proc_t *p = game_of(pid);
    if (p == NULL || p->ch == NULL) {
        return p == NULL ? -1 : 0;
    }
    moy_os_lock();
    uint32_t k = p->ch->sounds;
    if (max < 0 || out == NULL) {
        k = 0;
    } else if (k > (uint32_t)max) {
        k = (uint32_t)max;
    }
    memcpy(out, p->ch->sound, MOY_OS_SOUND_ROW * k * sizeof(int32_t));
    p->ch->sounds = 0;
    moy_os_unlock();
    return (int)k;
}

int moy_os_game_snd(uint32_t pid, moy_os_snd_fn sink, int s) {
    moy_os_proc_t *p = game_of(pid);
    if (p == NULL || p->ch == NULL) {
        return -1;
    }
    moy_os_lock();
    p->ch->snd = sink;
    p->ch->snd_s = s;
    moy_os_unlock();
    return 0;
}

int moy_os_game_pmem(uint32_t pid, int32_t out[256]) {
    moy_os_proc_t *p = game_of(pid);
    if (p == NULL || p->ch == NULL) {
        return -1;
    }
    moy_os_lock();
    int moved = p->ch->pmem_moved;
    if (moved != PMEM_NONE) {
        memcpy(out, p->ch->pmem, sizeof p->ch->pmem);
        p->ch->pmem_moved = PMEM_READ;
    }
    moy_os_unlock();
    return moved == PMEM_NONE ? -1 : moved == PMEM_MOVED;
}

const uint8_t *moy_os_game_screen(uint32_t pid, int *w, int *h, int *depth) {
    return game_of(pid) != NULL ? moy_screen_slot_pixels(pid, w, h, depth) : NULL;
}

int moy_os_game_stop(uint32_t pid) {
    moy_os_proc_t *p = game_of(pid);
    return p != NULL ? moy_os_loop_stop(p) : -1;
}

// -- faults ---------------------------------------------------------------------------

static moy_os_fault_t g_faults[MOY_OS_FAULTS];
static uint32_t g_nfaults;

uint32_t moy_os_faults(moy_os_fault_t *out, uint32_t n) {
    uint32_t have = g_nfaults < MOY_OS_FAULTS ? g_nfaults : MOY_OS_FAULTS;
    uint32_t k = 0;
    for (; k < n && k < have; k++) {
        out[k] = g_faults[(g_nfaults - 1u - k) % MOY_OS_FAULTS];
    }
    return k;
}

#ifdef MOY_OS_UMODE
void moy_u_bail(uint32_t *frame) __attribute__((noreturn));

static const char *u_why(uint32_t cause, int *sig) {
    *sig = 11;
    switch (cause) {
    case 1: return "jumped outside its memory";
    case 5: return "read outside its memory";
    case 7: return "wrote outside its memory";
    case 0: case 4: case 6: *sig = 7; return "made a misaligned access";
    case 2: case MOY_U_BAD_VEC: *sig = 4; return "ran an illegal instruction";
    case 3: *sig = 5; return "hit a breakpoint";
    case MOY_U_BAD_ROW: *sig = 31; return "called no such row";
    default: break;
    }
    if (cause & MOY_U_BAD_ARG) {
        return "passed a row memory outside it";
    }
    *sig = 4;
    return "trapped";
}

// The thread's process ends where it stands: the fault recorded and logged,
// told on the command's stderr, its code 128 + the signal a POSIX shell would
// name, the thread parked for proc_end. A fault in a call no thread owns
// (BIND, on the loading task) returns to that call instead.
void moy_os_u_fault(moy_u_space_t *s, uint32_t *f, uint32_t cause, uint32_t pc, uint32_t addr) {
    if (s->thr == NULL) {
        s->fault = cause + 1u;
        moy_u_bail(f);
    }
    thr_t *t = s->thr;
    t->in_row++;
    moy_os_proc_t *p = t->p;
    const moy_u_proc_t *u = p->u;
    bool mine = u->thi != 0 ? pc >= u->tlo && pc < u->thi : pc >= u->lo && pc < u->hi;
    uint32_t at = mine ? pc - u->vbase : pc;
    int sig;
    const char *why = u_why(cause, &sig);
    const char *name = (!p->service || p->game) && p->argv != NULL && p->argv[0] != NULL
                            ? p->argv[0] : "service";
    char text[160];
    if (cause & MOY_U_BAD_ARG) {
        snprintf(text, sizeof text, "%s (pid %u) killed: %s (%s) at pc 0x%x\n", name,
                 (unsigned)p->pid, why, moy_os_row_names[cause & 0xffu], (unsigned)at);
    } else {
        snprintf(text, sizeof text, "%s (pid %u) killed: %s at pc 0x%x, address 0x%08x\n", name,
                 (unsigned)p->pid, why, (unsigned)at, (unsigned)addr);
    }
    moy_os_lock();
    moy_os_fault_t *r = &g_faults[g_nfaults++ % MOY_OS_FAULTS];
    r->pid = p->pid;
    r->cause = cause;
    r->pc = at;
    r->addr = addr;
    snprintf(r->name, sizeof r->name, "%s", name);
    moy_os_unlock();
    moy_os_log_line(p, MOY_LOG_ERR, text);
    if (!p->service) {
        moy_os_write(2, text, strlen(text));
    }
    moy_os_lock();
    if (!p->main_done) {
        p->code = 128 + sig;
        p->main_done = 1;
    }
    p->ending = 1;
    moy_os_unlock();
    thr_end(t);
}

void moy_os_u_park(moy_u_space_t *s) {
    thr_t *t = s->thr;
    t->in_row++;
    thr_end(t);
}

// A row from a U-mode module's ecall: its ordinal in t0, its arguments in
// a0..a7, each pointer checked by the row's rule (moy_os_check.c), and the
// row called as any of its prototypes is, through the integer registers.
typedef uint64_t u_row_fn(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t,
                          uint32_t);

// The thread counts as in a row from before the check, so memory the check
// passed is never freed under the row by another thread (u_free), and the
// thread is never deleted in kernel code (proc_end). A call no thread owns
// (BIND) has no rows: its ecall is its fault.
void moy_os_u_row(moy_u_space_t *s, uint32_t *f) {
    uint32_t row = f[5];
    const uint32_t *a = &f[10];
    thr_t *t = s->thr;
    if (t == NULL) {
        moy_os_u_fault(s, f, MOY_U_BAD_ROW, f[0], row);
    }
    t->in_row++;
    if (row >= MOY_OS_ROWS) {
        moy_os_u_fault(s, f, MOY_U_BAD_ROW, f[0], row);
    }
    if (!moy_os_check(s, row, a)) {
        moy_os_u_fault(s, f, MOY_U_BAD_ARG | row, f[0], 0);
    }
    uint64_t r = ((u_row_fn *)(void *)moy_os_table.fn[row])(a[0], a[1], a[2], a[3], a[4], a[5],
                                                             a[6], a[7]);
    f[10] = (uint32_t)r;
    f[11] = (uint32_t)(r >> 32);
    f[0] += 4;
    t->in_row--;
}
#endif

#if defined(MOY_OS_UMODE) && defined(MOY_ON_BOARD)
// THE LANE THAT COMPUTES (moy_umode.h). Interrupts off, so the claim and the
// core it is made on hold to the pin.
int moy_os_u_lane_to(moy_u_space_t *s, int at) {
    thr_t *t = s->thr;
    moy_os_proc_t *p = t->p;
    bool lane = t != &p->thr[0] && p->caps.lane_core == -1
                && xTaskGetCoreID(t->task) == tskNO_AFFINITY;
    thr_t *none = NULL;
    bool first = lane && __atomic_compare_exchange_n(&p->computes, &none, t, false,
                                                     __ATOMIC_ACQ_REL, __ATOMIC_RELAXED);
    return moy_u_lane_to(lane, first, p->caps.core, at);
}

// The calling task, which holds no coprocessor's state yet, pinned to `core`
// as ESP-IDF pins one, and run there: it sleeps to the next tick, and only
// that core takes it from the ready list then.
void moy_os_u_move(int core) {
    extern void vPortTaskPinToCore(StaticTask_t *task, int coreid);
    vPortTaskPinToCore((StaticTask_t *)xTaskGetCurrentTaskHandle(), core);
    vTaskDelay(1);
}
#endif

// A live thread's core as moy_os_info_t's `cores` has it.
static uint32_t core_of(const thr_t *t) {
#ifdef MOY_ON_BOARD
    BaseType_t core = xTaskGetCoreID(t->task);
    return core == tskNO_AFFINITY ? MOY_OS_CORE_ANY : MOY_OS_CORE_0 + (uint32_t)core;
#else
    (void)t;
    return MOY_OS_CORE_ANY;
#endif
}

int moy_os_info(uint32_t pid, moy_os_info_t *out) {
    moy_os_proc_t *p = NULL;
    moy_os_lock();
    for (uint32_t i = 0; i < MOY_OS_PROCS; i++) {
        if (moy_os_g_proc[i] != NULL && moy_os_g_proc[i]->pid == pid) {
            p = moy_os_g_proc[i];
        }
    }
    if (p == NULL) {
        moy_os_unlock();
        return -1;
    }
    memset(out, 0, sizeof *out);
    out->pid = p->pid;
    out->threads = (uint32_t)moy_os_live_threads(p);
    for (uint32_t k = 0; k < MOY_OS_THREADS; k++) {
        if (p->thr[k].state == T_LIVE && p->thr[k].task != 0) {
            out->cores |= core_of(&p->thr[k]) << (2u * k);
        }
    }
    for (uint32_t i = 0; i < MOY_OS_HANDLES; i++) {
        out->handles += p->h[i].kind != H_FREE;
    }
    out->wakes = p->wakes;
    out->events = p->events;
    out->service = p->service;
    out->ending = p->ending;
    out->net = p->net_held;
    for (uint32_t i = 0; i < MOY_OS_HANDLES; i++) {
        out->sockets += p->h[i].kind == H_SOCK;
    }
    out->mapped = (uint32_t)p->mapped;
    out->cpu_us = p->cpu_us;
#ifdef MOY_OS_UMODE
    if (p->u != NULL) {
        out->to_rx = p->u->turns[0];
        out->to_rw = p->u->turns[1];
        out->cross = p->u->turns[2];
    }
#endif
    moy_os_unlock();
    return 0;
}

void moy_os_stats(moy_os_stats_t *out) {
    *out = moy_os_g_stats;
}

uint32_t moy_os_stack_low(void) {
    uint32_t low = UINT32_MAX;
#ifdef MOY_ON_BOARD
    moy_os_lock();
    for (uint32_t i = 0; i < MOY_OS_PROCS; i++) {
        moy_os_proc_t *p = moy_os_g_proc[i];
        for (uint32_t k = 0; p != NULL && k < MOY_OS_THREADS; k++) {
            if (p->thr[k].state == T_LIVE && p->thr[k].task != NULL) {
                uint32_t w = (uint32_t)uxTaskGetStackHighWaterMark(p->thr[k].task);
                low = w < low ? w : low;
            }
        }
    }
    moy_os_unlock();
#endif
    return low;
}
