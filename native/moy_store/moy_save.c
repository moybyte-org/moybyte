// THE SAVER (moy_save.h has the contract).

#include "moy_cold.h"
#include "moy_platform.h"

#include <string.h>

#include "moy_fs.h"
#include "moy_pmem.h"
#include "moy_save.h"
#include "moy_vol.h"

#if defined(MOY_ON_BOARD)
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "moy_tasks.h"
#pragma weak moy_task_spawn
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
static moy_mutex_t s_mu = MOY_MUTEX_INIT;
static moy_save_stats_t s_stats;

// THE FILE: one file's text at a time, in two buffers kept from the first
// file on (moy_store_keep, grown in whole KB as the text grows): `next` the
// text queued, `cur` the one the saver writes. A queue copies into `next`; the
// saver swaps the two under the lock and writes `cur` outside it. The slot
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
} file_t;
static file_t *s_file;      // the file's slot, kept with s_slots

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
static int publish(const char *path, const char *data, size_t n) {
    int gate = moy_vol_gate_enter(path);
    if (gate < 0) {
        return MOY_ENODEV;
    }
    int rc = moy_fs_publish(path, data, n);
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

// Whether the saver writes `path`: a card, or POSIX,
// as the saver's task resolves the path (the volume table: internal flash
// and the VM's own mounts are not among them).
static int saveable(const char *path) {
    moy_vol_t v;
    const char *rest;
    int rc = moy_vol_table_at(path, &v, &rest);
    return rc == 0 && (v.kind == MOY_VOL_KIND_FAT || v.kind == MOY_VOL_KIND_POSIX);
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

// THE IDLE END: a saver that has had nothing to write for SAVE_IDLE_MS goes
// (its stack and control block given back) and the next queued record starts
// another. The check and the clearing of s_task are under the lock a queue
// takes, and a queue marks its slot before it lets go of it, so a saver that
// finds a slot queued stays for the notification that follows.
#define SAVE_IDLE_MS 2000

static bool idle_end(void) {
    bool idle = true;
    moy_mutex_lock(&s_mu);
    for (int i = 0; i < MOY_SAVE_SLOTS; i++) {
        if (s_slots[i].queued || s_slots[i].writing) {
            idle = false;
        }
    }
    if (s_file->queued || s_file->writing) {
        idle = false;
    }
    if (idle) {
        s_task = NULL;
    }
    moy_mutex_unlock(&s_mu);
    return idle;
}

// The queued file's text swapped into `cur`: its length, or 0 with none.
static size_t take_file(uint32_t *at) {
    size_t n = 0;
    moy_mutex_lock(&s_mu);
    if (s_file->queued && !s_file->writing) {
        char *p = s_file->cur;
        size_t cap = s_file->cur_cap;
        s_file->cur = s_file->next;
        s_file->cur_cap = s_file->next_cap;
        s_file->next = p;
        s_file->next_cap = cap;
        n = s_file->next_n;
        *at = s_file->at;
        s_file->queued = 0;
        s_file->writing = 1;
    }
    moy_mutex_unlock(&s_mu);
    return n;
}

static void write_file(void) {
    uint32_t at;
    size_t n;
    while ((n = take_file(&at)) != 0) {
        int rc = publish(s_file->path, s_file->cur, n);
        moy_mutex_lock(&s_mu);
        stat_save(at, rc, 0);
        s_file->failed = rc != 0;
        s_file->writing = 0;
        if (!s_file->queued && !s_file->failed) {
            s_file->path[0] = 0;
        }
        moy_mutex_unlock(&s_mu);
    }
}

static void saver(void *arg) {
    (void)arg;
    for (;;) {
        if (ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(SAVE_IDLE_MS)) == 0) {
            if (idle_end()) {
                moy_task_delete(MOY_TASK_SAVE, NULL);
                return;
            }
            continue;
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
        file_t *f = moy_store_keep(n);
        if (f == NULL) {
            return 0;
        }
        memset(f, 0, n);
        s_file = f;
        s_slots = (slot_t *)(f + 1);
    }
    return moy_task_spawn(MOY_TASK_SAVE, saver, NULL, &s_task) && s_task != NULL;
}

// 0: queued; else the caller writes it.
static int queue(const char *path, const int32_t *cells) {
    if (!saveable(path)) {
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


// 0: queued; else the caller writes it. Under s_mu, the task started.
static int queue_file(const char *path, const char *data, size_t n) {
    if (s_file->path[0] != 0 && strcmp(s_file->path, path) != 0) {
        return MOY_EBUSY;               // the slot holds another file
    }
    if (n > s_file->next_cap) {
        size_t cap = (n + 1023u) & ~(size_t)1023u;
        char *p = moy_store_keep(cap);
        if (p == NULL) {
            return MOY_ENOMEM;
        }
        if (s_file->next != NULL) {
            moy_store_free(s_file->next, s_file->next_cap);
        }
        s_file->next = p;
        s_file->next_cap = cap;
    }
    if (s_file->queued) {
        s_stats.replaced++;
    }
    memcpy(s_file->next, data, n);
    s_file->next_n = n;
    strcpy(s_file->path, path);
    s_file->queued = 1;
    s_file->failed = 0;
    s_file->at = (uint32_t)moy_now_us();
    return 0;
}

static int queue_text(const char *path, const char *data, size_t n) {
    if (n == 0 || !saveable(path)) {
        return MOY_ENODEV;
    }
    moy_mutex_lock(&s_mu);
    int rc = start() ? queue_file(path, data, n) : MOY_EBUSY;
    moy_mutex_unlock(&s_mu);
    if (rc == 0) {
        xTaskNotifyGive(s_task);
    }
    return rc;
}

#else

static int queue(const char *path, const int32_t *cells) {
    (void)path;
    (void)cells;
    return MOY_ENODEV;
}

static int queue_text(const char *path, const char *data, size_t n) {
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
    if (strlen(path) >= MOY_SAVE_PATH) {
        return MOY_EINVAL;
    }
    if (queue_text(path, data, n) == 0) {
        return 0;
    }
    uint32_t at = (uint32_t)moy_now_us();
    int rc = publish(path, data, n);
    moy_mutex_lock(&s_mu);
    stat_save(at, rc, 1);
    moy_mutex_unlock(&s_mu);
    return rc;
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
    while (moy_save_busy(path)) {
        vTaskDelay(1);
    }
    #else
    (void)path;
    #endif
}

void moy_save_stats(moy_save_stats_t *out, int reset) {
    moy_mutex_lock(&s_mu);
    *out = s_stats;
    uint32_t busy = 0;
    for (int i = 0; s_slots != NULL && i < MOY_SAVE_SLOTS; i++) {
        busy += s_slots[i].path[0] != 0 && (s_slots[i].queued || s_slots[i].writing);
    }
    busy += s_file != NULL && s_file->path[0] != 0 && (s_file->queued || s_file->writing);
    out->busy = busy;
    if (reset) {
        memset(&s_stats, 0, sizeof s_stats);
    }
    moy_mutex_unlock(&s_mu);
}
