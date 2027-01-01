// THE SAVER (moy_save.h has the contract).

#include "moy_cold.h"
#include "moy_platform.h"

#include <string.h>

#include "moy_files.h"
#include "moy_fs.h"
#include "moy_journal.h"
#include "moy_pmem.h"
#include "moy_save.h"
#include "moy_vol.h"

#if defined(MOY_ON_BOARD)
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "moy_tasks.h"
#pragma weak moy_task_spawn
bool moy_loop_spare(void);
#pragma weak moy_loop_spare
#define SAVE_TASK 1
#else
#define SAVE_TASK 0
#endif

typedef struct {
    char path[MOY_SAVE_PATH];
    int32_t cells[MOY_PMEM_CELLS];
    uint32_t at;            // when it was queued (us)
    uint8_t queued;         // cells holds a record not yet written
    uint8_t writing;        // the saver is writing this path's previous record
} slot_t;

static slot_t *s_slots;      // MOY_SAVE_SLOTS and the record being written, once the task runs
// THE ORDER: the store's lock, then s_mu, never the other way. A caller comes
// with the store's lock already held (modmoy_store.c's GUARD) and then takes
// s_mu, so a task that waited for the store's lock under s_mu would wait for
// that caller, and it for the task, for good. Nothing under s_mu makes or
// gives back a block of moy_store_keep, which takes the store's lock: a text
// to free is taken out (texts_out) and freed after.
static moy_mutex_t s_mu = MOY_MUTEX_INIT;
static moy_save_stats_t s_stats;

// THE FILE: one file's text at a time, in two buffers as long as the saver's
// task (moy_store_keep, grown in whole KB as the text grows; THE IDLE END gives
// them back): `next` the text queued, `cur` the one the saver writes. A queue
// copies into `next`; the saver swaps the two under the lock and writes `cur`
// outside it. The slot
// itself is kept with the records' (`start`), never static: on the C3 every
// static byte is one less in the one heap (its board.toml's static_dram_max).
typedef struct {
    char path[MOY_SAVE_PATH];
    char *next;
    size_t next_n, next_cap;
    char *cur;
    size_t cur_cap;
    uint32_t at;
    uint8_t queued;
    uint8_t writing;
    uint8_t failed;         // the saver's last write of `path` failed
    volatile uint8_t old;   // the caller writes a newer text of `path` itself
    uint32_t rest, done;    // ms: moy_save_file_rest's, and when the last write ended
} file_t;
static file_t *s_file;      // the file's slot, kept with s_slots

// THE STEPS (moy_save_step): each job one block, its strings behind it, in the
// order they came; what became of the last ones waits in `s_done` for
// moy_save_steps. The saver holds the job it writes at the list's head until
// it is written.
typedef struct job {
    struct job *next;
    size_t size;
    const char *cart;
    uint32_t group;
    int how;
    size_t n;
    moy_jstep_t st;
    moy_jfile_t f[MOY_JSAVE_FILES];
} job_t;
static job_t *s_jobs;
static moy_save_done_t *s_done;         // MOY_SAVE_DONE, kept from the first job on
static uint32_t s_ndone, s_njobs;
static uint32_t s_group, s_step;        // the step the group's last job left open
// The walk (MOY_JSAVE_GO) that failed, till moy_save_steps says so: a save after
// it stands on what it did not write, and fails with it.
static uint32_t s_stuck, s_stuck_cart;  // its group, the cart path's checksum
static int s_stuck_rc;

static uint32_t cart_sum(const char *cart) {
    uint32_t chars, crc;
    moy_fs_stamp(cart, strlen(cart), &chars, &crc);
    return crc;
}

static void stat_save(uint32_t at, int rc, int now) {
    uint32_t us = (uint32_t)moy_now_us() - at;
    if (rc != 0) {
        s_stats.errors++;
        return;
    }
    s_stats.saves++;
    s_stats.now += now != 0;
    s_stats.last_us = us;
    if (us > s_stats.max_us) {
        s_stats.max_us = us;
    }
}

// A file's text published under the bus gate and the store's lock (the
// gate's enter takes both).
// The saver's text (`mine`) is not written where its caller has written a newer one.
static int publish(const char *path, const char *data, size_t n, bool mine) {
    int gate = moy_vol_gate_enter(path);
    if (gate < 0) {
        return MOY_ENODEV;
    }
    int rc = mine && s_file->old ? 0 : moy_fs_publish(path, data, n);
    moy_vol_gate_leave(gate);
    return rc;
}

// One record written under the store's lock and the bus gate.
static int put(const char *path, const int32_t *cells) {
    int gate = moy_vol_gate_enter(path);
    if (gate < 0) {
        return MOY_ENODEV;
    }
    int rc = moy_pmem_write(path, cells);
    moy_vol_gate_leave(gate);
    return rc;
}

static void step_run(const job_t *k, moy_save_done_t *out) {
    moy_jstep_t st = k->st;
    if (st.step == 0 && k->group == s_group) {
        st.step = s_step;
    }
    memset(out, 0, sizeof *out);
    out->group = k->group;
    if (s_stuck != 0 && s_stuck_cart == cart_sum(k->cart)) {
        out->rc = s_stuck_rc;
        return;
    }
    int gate = moy_vol_gate_enter(k->cart);
    out->rc = gate < 0 ? MOY_ENODEV
              : moy_journal_save(k->cart, k->f, k->n, k->how, &st, &out->opened);
    moy_vol_gate_leave(gate);
    out->seq = st.seq;
    if (out->rc != 0 && (k->how & MOY_JSAVE_GO)) {
        s_stuck = k->group;
        s_stuck_rc = out->rc;
        s_stuck_cart = cart_sum(k->cart);
    }
    s_group = k->group;
    s_step = st.step;
}

// Under s_mu: the newest are kept. A DONE alone has no answer.
static void step_done(const job_t *k, const moy_save_done_t *d) {
    if (k->n == 0 && !(k->how & MOY_JSAVE_GO)) {
        return;
    }
    if (s_ndone == MOY_SAVE_DONE) {
        memmove(s_done, s_done + 1, (MOY_SAVE_DONE - 1u) * sizeof *s_done);
        s_ndone--;
    }
    s_done[s_ndone++] = *d;
}

static char *put_str(char **at, const char *s, size_t n) {
    char *p = *at;
    memcpy(p, s, n);
    p[n] = 0;
    *at = p + n + 1u;
    return p;
}

// `k` in one block of moy_store_keep.
static job_t *job_copy(const job_t *k) {
    size_t size = sizeof *k + strlen(k->cart) + 1u + k->st.note_n + 1u
                  + k->st.nset * sizeof(char *);
    for (size_t i = 0; i < k->st.nset; i++) {
        size += strlen(k->st.set[i]) + 1u;
    }
    for (size_t i = 0; i < k->n; i++) {
        size += strlen(k->f[i].file) + 1u + k->f[i].n + 1u;
    }
    job_t *j = moy_store_keep(size);
    if (j == NULL) {
        return NULL;
    }
    *j = *k;
    j->next = NULL;
    j->size = size;
    const char **set = (const char **)(j + 1);
    char *at = (char *)(set + k->st.nset);
    j->cart = put_str(&at, k->cart, strlen(k->cart));
    if (k->st.note != NULL) {
        j->st.note = put_str(&at, k->st.note, k->st.note_n);
    }
    for (size_t i = 0; i < k->st.nset; i++) {
        set[i] = put_str(&at, k->st.set[i], strlen(k->st.set[i]));
    }
    j->st.set = k->st.set != NULL ? set : NULL;
    for (size_t i = 0; i < k->n; i++) {
        j->f[i].file = put_str(&at, k->f[i].file, strlen(k->f[i].file));
        if (k->f[i].data != NULL) {
            j->f[i].data = put_str(&at, k->f[i].data, k->f[i].n);
        }
    }
    return j;
}

// Every job written, oldest first, on the calling task: the saver's, or a
// waiter's where no task saves.
static void write_steps(void) {
    for (;;) {
        moy_mutex_lock(&s_mu);
        job_t *j = s_jobs;
        moy_mutex_unlock(&s_mu);
        if (j == NULL) {
            return;
        }
        uint32_t at = (uint32_t)moy_now_us();
        moy_save_done_t d;
        #ifdef MOY_SAVE_HUSH_MS
        moy_store_hush_new();
        #endif
        step_run(j, &d);
        moy_mutex_lock(&s_mu);
        stat_save(at, d.rc, 0);
        step_done(j, &d);
        s_jobs = j->next;
        s_njobs--;
        moy_mutex_unlock(&s_mu);
        moy_store_free(j, j->size);
    }
}

// Under s_mu.
static void job_put(job_t *j) {
    job_t **p = &s_jobs;
    while (*p != NULL) {
        p = &(*p)->next;
    }
    *p = j;
    s_njobs++;
}

// Whether a job is of `path`, its cart or a file in it (NULL: any). Under s_mu.
static int job_of(const char *path) {
    for (const job_t *j = s_jobs; j != NULL; j = j->next) {
        size_t n = strlen(j->cart);
        if (path == NULL
            || (strncmp(path, j->cart, n) == 0 && (path[n] == 0 || path[n] == '/'))) {
            return 1;
        }
    }
    return 0;
}

// On the caller's task. A path the saver refuses has no record queued, and
// one it takes reaches here only when no slot holds it (MOY_EBUSY).
static int write_now(const char *path, const int32_t *cells) {
    uint32_t at = (uint32_t)moy_now_us();
    int rc = put(path, cells);
    moy_mutex_lock(&s_mu);
    stat_save(at, rc, 1);
    moy_mutex_unlock(&s_mu);
    return rc;
}

#if SAVE_TASK

static TaskHandle_t s_task;
static uint32_t s_waits;                // moy_save_waits under way

// Whether the saver writes `path`, as its task resolves it (the volume table:
// the VM's own mounts are not in it): a card, POSIX, and whole files (`file`)
// on the internal flash where its tasks may write.
static int saveable(const char *path, int file) {
    moy_vol_t v;
    const char *rest;
    if (moy_vol_table_at(path, &v, &rest) != 0) {
        return 0;
    }
    return v.kind == MOY_VOL_KIND_FAT || v.kind == MOY_VOL_KIND_POSIX
           || (file && v.kind == MOY_VOL_KIND_LFS2 && moy_kvol_tasks());
}

// The next queued record, copied into the spare slot's cells: its slot, or NULL.
static slot_t *take(uint32_t *at) {
    slot_t *got = NULL;
    moy_mutex_lock(&s_mu);
    for (int i = 0; i < MOY_SAVE_SLOTS; i++) {
        slot_t *s = &s_slots[i];
        if (s->queued && !s->writing) {
            memcpy(s_slots[MOY_SAVE_SLOTS].cells, s->cells, sizeof s->cells);
            *at = s->at;
            s->queued = 0;
            s->writing = 1;
            got = s;
            break;
        }
    }
    moy_mutex_unlock(&s_mu);
    return got;
}

// A text's buffer out of the file's slot, for its holder to free or to put in.
typedef struct {
    char *p;
    size_t cap;
} text_t;

static text_t text_out(char **p, size_t *cap) {
    text_t t = { *p, *cap };
    *p = NULL;
    *cap = 0;
    return t;
}

// THE IDLE END: a saver that has had nothing to write for SAVE_IDLE_MS gives
// back the file's two buffers, as long as the longest text it wrote. With
// PSRAM, which holds its stack, it stays from the boot on (moy_save_ready):
// its control block is internal SRAM's, and one made again by a later save
// stands in the middle of the free space. With none it goes, its stack given
// back, and the next queued record starts another: the check and the clearing of s_task are under the lock a queue
// takes, and a queue marks its slot before it lets go of it, so a saver that
// finds a slot queued stays for the notification that follows.
#define SAVE_IDLE_MS 2000

// The file's texts taken out. Under s_mu, none queued and none being written.
static void texts_out(text_t t[2]) {
    t[0] = text_out(&s_file->next, &s_file->next_cap);
    t[1] = text_out(&s_file->cur, &s_file->cur_cap);
}

// With s_mu let go (THE ORDER).
static void texts_free(const text_t t[2]) {
    moy_store_free(t[0].p, t[0].cap);
    moy_store_free(t[1].p, t[1].cap);
}

static bool idle_end(void) {
    bool idle = true;
    text_t t[2] = { { NULL, 0 }, { NULL, 0 } };
    moy_mutex_lock(&s_mu);
    for (int i = 0; i < MOY_SAVE_SLOTS; i++) {
        if (s_slots[i].queued || s_slots[i].writing) {
            idle = false;
        }
    }
    if (s_file->queued || s_file->writing || s_jobs != NULL) {
        idle = false;
    }
    if (idle) {
        texts_out(t);
        #ifdef MOY_HAS_PSRAM
        idle = false;
        #else
        moy_store_saver(0);
        s_task = NULL;
        #endif
    }
    moy_mutex_unlock(&s_mu);
    texts_free(t);
    return idle;
}

// The ms the queued file's text rests on (moy_save_file_rest), 0 where it is
// to be written or there is none. Under s_mu.
static uint32_t file_rests(void) {
    uint32_t since = (uint32_t)moy_now_ms() - s_file->done;
    return s_file->queued && s_waits == 0 && since < s_file->rest ? s_file->rest - since : 0;
}

// The queued file's text swapped into `cur`: its length, or 0 with none.
static size_t take_file(uint32_t *at) {
    size_t n = 0;
    moy_mutex_lock(&s_mu);
    if (s_file->queued && !s_file->writing && file_rests() == 0) {
        char *p = s_file->cur;
        size_t cap = s_file->cur_cap;
        s_file->cur = s_file->next;
        s_file->cur_cap = s_file->next_cap;
        s_file->next = p;
        s_file->next_cap = cap;
        n = s_file->next_n;
        *at = s_file->rest != 0 ? (uint32_t)moy_now_us() : s_file->at;
        s_file->queued = 0;
        s_file->writing = 1;
        s_file->old = 0;
    }
    moy_mutex_unlock(&s_mu);
    return n;
}

static void write_file(void) {
    uint32_t at;
    size_t n;
    while ((n = take_file(&at)) != 0) {
        int rc = publish(s_file->path, s_file->cur, n, true);
        moy_mutex_lock(&s_mu);
        stat_save(at, rc, 0);
        s_file->failed = rc != 0;
        s_file->done = (uint32_t)moy_now_ms();
        s_file->writing = 0;
        if (!s_file->queued && !s_file->failed) {
            s_file->path[0] = 0;
        }
        moy_mutex_unlock(&s_mu);
    }
}

// THE LAST JOB. Before it ends, the saver erases ahead for the next save into
// the internal volume (moy_kvfs.c, ERASED AHEAD): a block at a time, the lock
// let go and its own queue heard between, for as long as the moment lasts;
// the kernel's loop asks again in the next one (moy_save_ahead).
#define AHEAD_REST_MS 50

static bool ahead(void) {
    if (moy_loop_spare == NULL || !moy_loop_spare() || moy_kvol_ahead() <= 0) {
        return false;
    }
    text_t t[2] = { { NULL, 0 }, { NULL, 0 } };
    moy_mutex_lock(&s_mu);
    if (!s_file->queued && !s_file->writing) {
        texts_out(t);                   // the erasing outlasts the save: it holds no text
    }
    moy_mutex_unlock(&s_mu);
    texts_free(t);
    return true;
}

static void saver(void *arg) {
    (void)arg;
    moy_store_saver(1);
    bool more = false;
    for (;;) {
        moy_mutex_lock(&s_mu);
        uint32_t rest = file_rests();
        moy_mutex_unlock(&s_mu);
        uint32_t idle = more ? AHEAD_REST_MS : SAVE_IDLE_MS;
        uint32_t ms = rest != 0 && rest < idle ? rest : idle;
        if (ulTaskNotifyTake(pdTRUE, moy_ticks_by(ms) + 1) == 0 && !more && idle_end()) {
            moy_task_delete(MOY_TASK_SAVE, NULL);
            return;
        }
        uint32_t at;
        slot_t *s;
        while ((s = take(&at)) != NULL) {
            int rc = put(s->path, s_slots[MOY_SAVE_SLOTS].cells);
            moy_mutex_lock(&s_mu);
            stat_save(at, rc, 0);
            s->writing = 0;
            if (!s->queued) {
                s->path[0] = 0;
            }
            moy_mutex_unlock(&s_mu);
        }
        write_file();
        write_steps();
        more = ahead();
    }
}

static int start(void) {
    if (s_task != NULL) {
        return 1;
    }
    if (moy_task_spawn == NULL) {
        return 0;
    }
    if (s_slots == NULL) {
        size_t n = sizeof(file_t) + (MOY_SAVE_SLOTS + 1) * sizeof(slot_t);
        file_t *f = moy_store_raw_alloc(n);     // made at the first save, never freed
        if (f == NULL) {
            return 0;
        }
        memset(f, 0, n);
        s_file = f;
        s_slots = (slot_t *)(f + 1);
    }
    return moy_task_spawn(MOY_TASK_SAVE, saver, NULL, &s_task) && s_task != NULL;
}

void moy_save_ready(void) {
    moy_mutex_lock(&s_mu);
    (void)start();
    moy_mutex_unlock(&s_mu);
}

void moy_save_ahead(void) {
    if (moy_kvol_wants()) {
        moy_mutex_lock(&s_mu);
        if (start()) {
            xTaskNotifyGive(s_task);
        }
        moy_mutex_unlock(&s_mu);
    }
}

// 0: queued; else the caller writes it.
static int queue(const char *path, const int32_t *cells) {
    if (!saveable(path, 0)) {
        return MOY_ENODEV;
    }
    moy_mutex_lock(&s_mu);
    if (!start()) {
        moy_mutex_unlock(&s_mu);
        return MOY_EBUSY;
    }
    slot_t *s = NULL, *free_slot = NULL;
    for (int i = 0; i < MOY_SAVE_SLOTS; i++) {
        slot_t *k = &s_slots[i];
        if (k->path[0] != 0 && strcmp(k->path, path) == 0) {
            s = k;
            break;
        }
        if (free_slot == NULL && k->path[0] == 0) {
            free_slot = k;
        }
    }
    if (s == NULL && free_slot == NULL) {
        moy_mutex_unlock(&s_mu);
        return MOY_EBUSY;
    }
    if (s == NULL) {
        s = free_slot;
        strcpy(s->path, path);
    } else if (s->queued) {
        s_stats.replaced++;
    }
    memcpy(s->cells, cells, sizeof s->cells);
    s->queued = 1;
    s->at = (uint32_t)moy_now_us();
    moy_mutex_unlock(&s_mu);
    xTaskNotifyGive(s_task);
    return 0;
}

// 0: queued; MOY_ENOMEM: `next` is too short and so is `more`, which takes its
// place where it is long enough; else the caller writes it. Under s_mu.
static int queue_file(const char *path, const char *data, size_t n, uint32_t rest, text_t *more) {
    if (!start()) {
        return MOY_EBUSY;
    }
    if (s_file->path[0] != 0 && strcmp(s_file->path, path) != 0) {
        return MOY_EBUSY;               // the slot holds another file
    }
    if (n > s_file->next_cap) {
        if (n > more->cap) {
            return MOY_ENOMEM;
        }
        text_t was = text_out(&s_file->next, &s_file->next_cap);
        s_file->next = more->p;
        s_file->next_cap = more->cap;
        *more = was;
    }
    if (s_file->queued) {
        s_stats.replaced++;
    }
    memcpy(s_file->next, data, n);
    s_file->next_n = n;
    strcpy(s_file->path, path);
    s_file->queued = 1;
    s_file->rest = rest;
    s_file->failed = 0;
    s_file->at = (uint32_t)moy_now_us();
    return 0;
}

static int queue_text(const char *path, const char *data, size_t n, uint32_t rest) {
    if (n == 0 || !saveable(path, 1)) {
        return MOY_ENODEV;
    }
    text_t more = { NULL, 0 };
    moy_mutex_lock(&s_mu);
    int rc = queue_file(path, data, n, rest, &more);
    if (rc == MOY_ENOMEM) {
        moy_mutex_unlock(&s_mu);
        size_t cap = (n + 1023u) & ~(size_t)1023u;
        more.p = moy_store_keep(cap);
        more.cap = more.p != NULL ? cap : 0;
        moy_mutex_lock(&s_mu);
        rc = queue_file(path, data, n, rest, &more);
        if (rc == MOY_ENOMEM) {         // the caller writes it now: no older text after it
            s_file->old = 1;
            s_file->queued = 0;
            s_file->failed = 0;
        }
    }
    moy_mutex_unlock(&s_mu);
    moy_store_free(more.p, more.cap);
    if (rc == 0) {
        xTaskNotifyGive(s_task);
    }
    return rc;
}

static int queue_job(const job_t *k) {
    if (!saveable(k->cart, 1)) {
        return MOY_ENODEV;
    }
    job_t *j = job_copy(k);
    if (j == NULL) {
        return MOY_ENOMEM;
    }
    moy_mutex_lock(&s_mu);
    int rc = s_njobs < MOY_SAVE_STEPS && start() ? 0 : MOY_EBUSY;
    if (rc == 0) {
        job_put(j);
    }
    moy_mutex_unlock(&s_mu);
    if (rc != 0) {
        moy_store_free(j, j->size);
        return rc;
    }
    xTaskNotifyGive(s_task);
    return 0;
}

#else

static int s_hold;                      // moy_save_hold

static int queue_job(const job_t *k) {
    job_t *j = s_hold && s_njobs < MOY_SAVE_STEPS ? job_copy(k) : NULL;
    if (j == NULL) {
        return MOY_ENODEV;
    }
    job_put(j);
    return 0;
}

void moy_save_hold(int on) {
    s_hold = on;
    if (!on) {
        write_steps();
    }
}

void moy_save_ahead(void) {
}

static int queue(const char *path, const int32_t *cells) {
    (void)path;
    (void)cells;
    return MOY_ENODEV;
}

static int queue_text(const char *path, const char *data, size_t n, uint32_t rest) {
    (void)rest;
    (void)path;
    (void)data;
    (void)n;
    return MOY_ENODEV;
}

#endif

int moy_save_pmem(const char *path, const int32_t *cells) {
    if (strlen(path) >= MOY_SAVE_PATH) {
        return MOY_EINVAL;
    }
    return queue(path, cells) == 0 ? 0 : write_now(path, cells);
}

int moy_save_file(const char *path, const char *data, size_t n) {
    return moy_save_file_rest(path, data, n, 0);
}

int moy_save_file_rest(const char *path, const char *data, size_t n, uint32_t rest) {
    if (strlen(path) >= MOY_SAVE_PATH) {
        return MOY_EINVAL;
    }
    if (queue_text(path, data, n, rest) == 0) {
        return 0;
    }
    uint32_t at = (uint32_t)moy_now_us();
    int rc = publish(path, data, n, false);
    moy_mutex_lock(&s_mu);
    stat_save(at, rc, 1);
    moy_mutex_unlock(&s_mu);
    return rc;
}

int moy_save_step(const char *cart, uint32_t group, const moy_jfile_t *files, size_t n,
                  int how, const moy_jstep_t *st, int now) {
    job_t k = { .cart = cart, .group = group, .how = how, .n = n, .st = *st };
    if (n > MOY_JSAVE_FILES) {
        return MOY_EINVAL;
    }
    if (s_done == NULL && (s_done = moy_store_keep(MOY_SAVE_DONE * sizeof *s_done)) == NULL) {
        return MOY_ENOMEM;
    }
    memcpy(k.f, files, n * sizeof *files);
    if (!now) {
        return queue_job(&k);
    }
    uint32_t at = (uint32_t)moy_now_us();
    moy_save_done_t d;
    step_run(&k, &d);
    moy_mutex_lock(&s_mu);
    stat_save(at, d.rc, 1);
    step_done(&k, &d);
    moy_mutex_unlock(&s_mu);
    return 0;
}

size_t moy_save_steps(moy_save_done_t *out, size_t cap) {
    moy_mutex_lock(&s_mu);
    size_t n = s_ndone < cap ? s_ndone : cap;
    if (n != 0) {
        memcpy(out, s_done, n * sizeof *out);
    }
    for (size_t i = 0; i < n; i++) {
        s_stuck = out[i].group == s_stuck ? 0 : s_stuck;
    }
    if (s_ndone > n) {
        memmove(s_done, s_done + n, (s_ndone - n) * sizeof *out);
    }
    s_ndone -= (uint32_t)n;
    moy_mutex_unlock(&s_mu);
    return n;
}

int moy_save_failed(const char *path) {
    moy_mutex_lock(&s_mu);
    int failed = s_file != NULL && s_file->failed && strcmp(s_file->path, path) == 0;
    if (failed) {
        s_file->failed = 0;
        if (!s_file->queued && !s_file->writing) {
            s_file->path[0] = 0;
        }
    }
    moy_mutex_unlock(&s_mu);
    return failed;
}

int moy_save_busy(const char *path) {
    int busy = 0;
    moy_mutex_lock(&s_mu);
    busy = s_file != NULL && s_file->path[0] != 0 && (s_file->queued || s_file->writing)
           && (path == NULL || strcmp(s_file->path, path) == 0);
    busy = busy || job_of(path);
    for (int i = 0; s_slots != NULL && i < MOY_SAVE_SLOTS && !busy; i++) {
        slot_t *s = &s_slots[i];
        busy = s->path[0] != 0 && (s->queued || s->writing)
               && (path == NULL || strcmp(s->path, path) == 0);
    }
    moy_mutex_unlock(&s_mu);
    return busy;
}

void moy_save_wait(const char *path) {
    #if SAVE_TASK
    moy_store_vm_stands(1);
    moy_mutex_lock(&s_mu);
    s_waits++;
    if (s_task != NULL) {
        xTaskNotifyGive(s_task);        // a text that rests is written now
    }
    moy_mutex_unlock(&s_mu);
    while (moy_save_busy(path)) {
        vTaskDelay(1);
    }
    moy_mutex_lock(&s_mu);
    s_waits--;
    moy_mutex_unlock(&s_mu);
    moy_store_vm_stands(0);
    #else
    write_steps();
    #endif
    if (path == NULL) {
        moy_store_lock();
        moy_files_settle(NULL);
        moy_store_unlock();
    }
}

void moy_save_stats(moy_save_stats_t *out, int reset) {
    moy_mutex_lock(&s_mu);
    *out = s_stats;
    uint32_t busy = 0;
    for (int i = 0; s_slots != NULL && i < MOY_SAVE_SLOTS; i++) {
        busy += s_slots[i].path[0] != 0 && (s_slots[i].queued || s_slots[i].writing);
    }
    busy += s_file != NULL && s_file->path[0] != 0 && (s_file->queued || s_file->writing);
    out->busy = busy + s_njobs;
    if (reset) {
        memset(&s_stats, 0, sizeof s_stats);
    }
    moy_mutex_unlock(&s_mu);
}
