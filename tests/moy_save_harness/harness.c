// The saver beside callers that hold the store's lock (native/moy_store/
// moy_save.c, THE ORDER), for tests/test_saver_order.py: the board's half of
// moy_save.c as it is, its task a thread, and the meeting of the two locks
// made on purpose. Each scene ends 0 with the last text written, 3 in a
// deadlock (stubs/harness.h), 1 with what was wrong.
#include <string.h>
#include <unistd.h>

#include "harness.h"
#include "moy_files.h"
#include "moy_pmem.h"
#include "moy_save.h"
#include "moy_vol.h"

static void fail(const char *why) {
    fprintf(stderr, "%s\n", why);
    _Exit(1);
}

static void until(volatile int *v, const char *what) {
    for (int i = 0; i < HUNG_S * 1000; i++) {
        if (__atomic_load_n(v, __ATOMIC_ACQUIRE) != 0) {
            return;
        }
        usleep(1000);
    }
    fail(what);
}

// The store's lock, as moy_vol.c has it: its owner takes it again.
static pthread_mutex_t g_store;
static __thread int t_depth;
static volatile int g_wanted;           // tasks that wait for it now

void moy_store_lock(void) {
    if (t_depth++ == 0 && pthread_mutex_trylock(&g_store) != 0) {
        __atomic_add_fetch(&g_wanted, 1, __ATOMIC_RELEASE);
        hung_lock(&g_store, "the store's lock");
        __atomic_sub_fetch(&g_wanted, 1, __ATOMIC_RELEASE);
    }
}

void moy_store_unlock(void) {
    if (--t_depth == 0) {
        pthread_mutex_unlock(&g_store);
    }
}

// The store's blocks, which its lock counts (modmoy_store.c, alloc_blk).
static int g_blocks;
static volatile int g_full;             // no memory for another

void *moy_store_keep(size_t n) {
    if (g_full) {
        return NULL;
    }
    moy_store_lock();
    g_blocks++;
    moy_store_unlock();
    return calloc(1, n);
}

void moy_store_free(void *p, size_t n) {
    (void)n;
    if (p != NULL) {
        moy_store_lock();
        g_blocks--;
        moy_store_unlock();
        free(p);
    }
}

void *moy_store_raw_alloc(size_t n) {
    return malloc(n);
}

// The one task.
static pthread_t g_task;
static pthread_mutex_t g_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_cv = PTHREAD_COND_INITIALIZER;
static int g_given, g_passed;           // a notification; a wait that runs out
static volatile int g_idles;            // the waits that did

typedef struct {
    void (*fn)(void *);
} start_t;

static void *body(void *p) {
    ((start_t *)p)->fn(NULL);
    return NULL;
}

bool moy_task_spawn(int id, void (*fn)(void *), void *arg, TaskHandle_t *out) {
    static start_t s;
    (void)id;
    (void)arg;
    s.fn = fn;
    *out = &g_task;
    return pthread_create(&g_task, NULL, body, &s) == 0;
}

void moy_task_delete(int id, TaskHandle_t t) {
    (void)id;
    (void)t;
}

uint32_t ulTaskNotifyTake(int clear, TickType_t ticks) {
    (void)clear;
    (void)ticks;
    pthread_mutex_lock(&g_mu);
    while (!g_given && !g_passed) {
        pthread_cond_wait(&g_cv, &g_mu);
    }
    uint32_t got = (uint32_t)g_given;
    if (!got) {
        __atomic_add_fetch(&g_idles, 1, __ATOMIC_RELEASE);
    }
    g_given = g_passed = 0;
    pthread_mutex_unlock(&g_mu);
    return got;
}

static void wake(int *what) {
    pthread_mutex_lock(&g_mu);
    *what = 1;
    pthread_cond_signal(&g_cv);
    pthread_mutex_unlock(&g_mu);
}

void xTaskNotifyGive(TaskHandle_t t) {
    (void)t;
    wake(&g_given);
}

void vTaskDelay(TickType_t ticks) {
    usleep(ticks * 1000u);
}

// The store's calls moy_save.c makes, the file the last text published.
static char g_file[4096];
static volatile int g_meet;             // a publish lets the saver go idle first
static volatile int g_ahead;            // blocks it may erase ahead

int moy_vol_gate_enter(const char *path) {
    (void)path;
    moy_store_lock();
    return 1;
}

void moy_vol_gate_leave(int in) {
    (void)in;
    moy_store_unlock();
}

int moy_fs_publish(const char *path, const char *data, size_t n) {
    (void)path;
    if (g_meet) {
        g_meet = 0;
        wake(&g_passed);
        until(&g_wanted, "the saver gave no text back at its idle end");
    }
    memcpy(g_file, data, n);
    g_file[n] = 0;
    return 0;
}

bool moy_loop_spare(void) {
    return true;
}

int moy_kvol_ahead(void) {
    return g_ahead > 0 ? g_ahead-- : 0;
}

bool moy_kvol_wants(void) {
    return g_ahead > 0;
}

bool moy_kvol_tasks(void) {
    return true;
}

int moy_vol_table_at(const char *path, moy_vol_t *v, const char **rest) {
    memset(v, 0, sizeof *v);
    v->kind = MOY_VOL_KIND_POSIX;
    *rest = path;
    return 0;
}

int moy_pmem_write(const char *path, const int32_t cells[MOY_PMEM_CELLS]) {
    (void)path;
    (void)cells;
    return 0;
}

int moy_journal_save(const char *cart, const moy_jfile_t *f, size_t n, int how, moy_jstep_t *st,
                     uint32_t *opened) {
    (void)cart, (void)f, (void)n, (void)how, (void)st, (void)opened;
    return 0;
}

void moy_fs_stamp(const char *data, size_t n, uint32_t *chars, uint32_t *crc) {
    (void)data;
    *chars = *crc = (uint32_t)n;
}

void moy_files_settle(const char *dir) {
    (void)dir;
}

void moy_store_saver(int on) {
    (void)on;
}

void moy_store_vm_stands(int on) {
    (void)on;
}

void moy_store_hush_new(void) {
}

// A text of `n` bytes of `c` saved the way modmoy_store.c's save_file saves
// it: under the store's lock.
#define PATH "/s/settings.json"
static char g_text[4096];

static const char *text(char c, size_t n) {
    memset(g_text, c, n);
    g_text[n] = 0;
    return g_text;
}

static void save(char c, size_t n) {
    moy_store_lock();
    if (moy_save_file(PATH, text(c, n), n) != 0) {
        fail("a save failed");
    }
    moy_store_unlock();
}

static void written(char c, size_t n) {
    moy_save_wait(NULL);
    if (strlen(g_file) != n || g_file[0] != c || g_file[n - 1] != c) {
        fail("the file is not the last text saved");
    }
}

// No memory for a longer text: the caller writes it, and the saver's idle end
// falls in that write.
static void refused(void) {
    save('a', 100);
    written('a', 100);
    g_full = g_meet = 1;
    save('b', 3000);
    written('b', 3000);
}

// A caller without the store's lock (moy_app.c's prefs_file, on its own task)
// needs a longer buffer while the VM's holds the lock and saves.
static void *other(void *p) {
    static char t[2001];
    memset(t, 'c', 2000);
    if (moy_save_file(PATH, t, 2000) != 0) {
        fail("the other task's save failed");
    }
    return p;
}

static void longer(void) {
    pthread_t t;
    save('a', 100);
    written('a', 100);
    moy_store_lock();
    pthread_create(&t, NULL, other, NULL);
    until(&g_wanted, "the other task asked for no memory");
    save('b', 1000);
    moy_store_unlock();
    pthread_join(t, NULL);
    written('c', 2000);
}

// The saver erases ahead and gives its texts back first.
static void ahead(void) {
    save('a', 100);
    written('a', 100);
    moy_store_lock();
    g_ahead = 1;
    moy_save_ahead();
    until(&g_wanted, "the saver gave no text back before it erased ahead");
    save('b', 200);
    moy_store_unlock();
    written('b', 200);
}

int main(int argc, char **argv) {
    pthread_mutex_init(&g_store, NULL);
    const char *scene = argc > 1 ? argv[1] : "";
    void (*run)(void) = strcmp(scene, "refused") == 0 ? refused
                        : strcmp(scene, "longer") == 0 ? longer
                        : strcmp(scene, "ahead") == 0 ? ahead : NULL;
    if (run == NULL) {
        fail("no such scene");
    }
    run();
    // Idle again, it keeps no text.
    g_full = 0;
    int was = g_idles;
    for (int i = 0; i < HUNG_S * 1000 && g_idles < was + 2; i++) {
        wake(&g_passed);
        usleep(1000);
    }
    moy_store_lock();
    if (g_blocks != 0) {
        fail("the saver kept a text past its idle end");
    }
    moy_store_unlock();
    puts("ok");
    _Exit(fflush(stdout));
}
